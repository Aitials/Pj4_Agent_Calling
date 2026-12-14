"""version 分支干净数据库初始化脚本。

用途：
    为统一档案核心创建一套干净的业务库，避免与 master / qichacha 旧表混用。
    只执行 version_schema.sql（24 张表），建表后校验必需表与关键列。

默认不插入任何测试数据（DEMO_V1 字段定义默认跳过），
本地联调确实需要种子时显式加 --seed。

用法：
    .venv\\Scripts\\python.exe sql\\init_version_db.py
    .venv\\Scripts\\python.exe sql\\init_version_db.py --database agent_calling_version
    .venv\\Scripts\\python.exe sql\\init_version_db.py --allow-existing
    .venv\\Scripts\\python.exe sql\\init_version_db.py --recreate --yes
    .venv\\Scripts\\python.exe sql\\init_version_db.py --seed

默认读取 .env 的 MYSQL_DATABASE。目标库非空时默认拒绝执行，防止误混库。
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import pymysql  # noqa: E402
from pymysql.cursors import DictCursor  # noqa: E402

from app.core.config import get_env  # noqa: E402

SCHEMA_FILE = Path(__file__).with_name("version_schema.sql")
if str(SCHEMA_FILE.parent) not in sys.path:
    sys.path.insert(0, str(SCHEMA_FILE.parent))

from _schema_check import REQUIRED_TABLES, validate_schema  # noqa: E402


def build_config(database: str | None = None) -> dict:
    return {
        "host": get_env("MYSQL_HOST", "127.0.0.1").strip() or "127.0.0.1",
        "port": int(get_env("MYSQL_PORT", "3306").strip() or 3306),
        "user": get_env("MYSQL_USER", "root").strip() or "root",
        "password": get_env("MYSQL_PASSWORD"),
        "database": database,
        "charset": "utf8mb4",
        "connect_timeout": 10,
        "cursorclass": DictCursor,
    }


def split_statements(sql_text: str) -> list[str]:
    """去掉整行注释后按分号切分；schema 文件内没有字符串分号。"""
    lines = [line for line in sql_text.splitlines() if not line.lstrip().startswith("--")]
    return [stmt.strip() for stmt in "\n".join(lines).split(";") if stmt.strip()]


def database_exists(cur, database: str) -> bool:
    cur.execute(
        "SELECT COUNT(*) AS c FROM information_schema.SCHEMATA "
        "WHERE SCHEMA_NAME = %s",
        (database,),
    )
    return int(cur.fetchone()["c"] or 0) > 0


def table_count(cur, database: str) -> int:
    cur.execute(
        "SELECT COUNT(*) AS c FROM information_schema.TABLES "
        "WHERE TABLE_SCHEMA = %s",
        (database,),
    )
    return int(cur.fetchone()["c"] or 0)


def create_database(cur, database: str) -> None:
    cur.execute(
        f"CREATE DATABASE IF NOT EXISTS `{database}` "
        "DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"
    )


def print_tables(cur, database: str) -> list[str]:
    cur.execute(
        "SELECT TABLE_NAME FROM information_schema.TABLES "
        "WHERE TABLE_SCHEMA = %s ORDER BY TABLE_NAME",
        (database,),
    )
    return [str(row["TABLE_NAME"]) for row in cur.fetchall()]


def main() -> int:
    parser = argparse.ArgumentParser(description="version 分支干净数据库初始化")
    parser.add_argument("--database", help="目标库名，默认读取 .env 的 MYSQL_DATABASE")
    parser.add_argument("--recreate", action="store_true", help="删除目标库后重建")
    parser.add_argument("--yes", action="store_true", help="--recreate 时跳过确认")
    parser.add_argument(
        "--allow-existing",
        action="store_true",
        help="目标库非空时仍执行（仅补建缺失表，不修旧表结构）",
    )
    parser.add_argument(
        "--seed", action="store_true",
        help="额外插入 DEMO_V1 字段定义等种子；默认不插入任何测试数据",
    )
    args = parser.parse_args()

    target = (
        (args.database or get_env("MYSQL_DATABASE")).strip()
        or "agent_calling_version"
    )
    if not re.fullmatch(r"[A-Za-z0-9_]+", target):
        print(f"库名不合法：{target!r}，只允许字母、数字和下划线")
        return 1

    config = build_config()
    if not config["password"]:
        print("缺少 MYSQL_PASSWORD，请在 .env 中配置")
        return 1

    if not SCHEMA_FILE.exists():
        print(f"缺少结构文件：{SCHEMA_FILE}")
        return 1

    conn = pymysql.connect(**config)
    conn.autocommit(False)
    try:
        with conn.cursor() as cur:
            exists = database_exists(cur, target)
            if exists:
                count = table_count(cur, target)
                if count > 0 and args.recreate:
                    if not args.yes:
                        answer = input(
                            f"目标库 {target} 已有 {count} 张表，"
                            "输入 yes 确认删除并重建："
                        ).strip().lower()
                        if answer != "yes":
                            print("已取消")
                            return 1
                    cur.execute(f"DROP DATABASE `{target}`")
                    print(f"  - 已删除旧库：{target}")
                    exists = False
                elif count > 0 and not args.allow_existing:
                    print(
                        f"[拒绝] 目标库 {target} 已有 {count} 张表。\n"
                        "为防止和旧表混用，请换一个新的库名，或：\n"
                        f"  - 确认要复用：加 --allow-existing\n"
                        f"  - 确认要清空重建：加 --recreate --yes"
                    )
                    return 1

            create_database(cur, target)
            conn.select_db(target)
            print(f"=== 初始化 version 分支库：{target} ===")

            statements = split_statements(SCHEMA_FILE.read_text(encoding="utf-8"))
            skipped_seed = 0
            for statement in statements:
                if not args.seed and statement.lstrip().upper().startswith("INSERT"):
                    skipped_seed += 1
                    continue
                cur.execute(statement)

            cur.execute(
                "SELECT COUNT(*) AS c FROM `profile_field_definition` "
                "WHERE `version` = 'DEMO_V1' AND `is_enabled` = 1"
            )
            demo_fields = int(cur.fetchone()["c"] or 0)

            tables = print_tables(cur, target)
            problems = validate_schema(cur)

        conn.commit()

        print(f"\n=== 完成：{target} 共 {len(tables)} 张表 ===")
        for name in tables:
            print(f"  - {name}")
        if args.seed:
            print(f"\nDEMO_V1 字段定义：{demo_fields} 条")
        else:
            print(f"\n已跳过种子语句 {skipped_seed} 条（未插入 DEMO_V1 字段定义）")
        if problems:
            print("\n[校验失败] 初始化结果不完整：")
            for item in problems:
                print(f"  - {item}")
            return 1
        print(
            f"\n[校验通过] 必需表 {len(REQUIRED_TABLES)} 张、关键列齐全\n"
            f"下一步：确认 .env 的 MYSQL_DATABASE={target}"
        )
        return 0
    except pymysql.MySQLError as exc:
        conn.rollback()
        print(f"\n[执行失败] {exc}")
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
