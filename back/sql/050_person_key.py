"""人员主表关联列迁移（可重复执行）。

背景：
    sales_assignee 已升格为人员主表 person，三张渠道通讯录表
    （feishu_user / dingtalk_user / wecom_user）各补 person_id 回指主表。

本脚本只做一件事：
    检查三张渠道表是否缺 person_id 列与 idx_person_id 索引，缺则补齐；
    表不存在时打印跳过提示，不报错。不删表、不改数据。

用法：
    .venv\\Scripts\\python.exe sql\\050_person_key.py
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import pymysql  # noqa: E402

from app.core.config import get_env  # noqa: E402

TABLES = ("feishu_user", "dingtalk_user", "wecom_user")
COLUMN_NAME = "person_id"
COLUMN_DDL = (
    "BIGINT UNSIGNED DEFAULT NULL COMMENT '人员主表 person.id'"
)
INDEX_NAME = "idx_person_id"


def build_config(database: str) -> dict:
    return {
        "host": get_env("MYSQL_HOST", "127.0.0.1").strip() or "127.0.0.1",
        "port": int(get_env("MYSQL_PORT", "3306").strip() or 3306),
        "user": get_env("MYSQL_USER", "root").strip() or "root",
        "password": get_env("MYSQL_PASSWORD"),
        "database": database,
        "charset": "utf8mb4",
        "connect_timeout": 8,
    }


def _table_exists(cur, database: str, table: str) -> bool:
    cur.execute(
        "SELECT COUNT(*) FROM information_schema.tables "
        "WHERE table_schema = %s AND table_name = %s",
        (database, table),
    )
    return bool(cur.fetchone()[0])


def _columns(cur, database: str, table: str) -> set[str]:
    cur.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = %s AND table_name = %s",
        (database, table),
    )
    return {row[0] for row in cur.fetchall()}


def _ensure_column(cur, database: str, table: str) -> int:
    if COLUMN_NAME in _columns(cur, database, table):
        return 0
    cur.execute(f"ALTER TABLE `{table}` ADD COLUMN `{COLUMN_NAME}` {COLUMN_DDL}")
    print(f"  + {table}.{COLUMN_NAME}")
    return 1


def _ensure_index(cur, table: str) -> int:
    cur.execute(f"SHOW INDEX FROM `{table}` WHERE Key_name = %s", (INDEX_NAME,))
    if cur.fetchone():
        return 0
    cur.execute(f"ALTER TABLE `{table}` ADD INDEX `{INDEX_NAME}` (`{COLUMN_NAME}`)")
    print(f"  + {table}.{INDEX_NAME}")
    return 1


def main() -> int:
    database = get_env("MYSQL_DATABASE").strip() or "agent_calling"
    password = get_env("MYSQL_PASSWORD")
    if not password:
        print("缺少 MYSQL_PASSWORD，请在 .env 中配置后重试")
        return 1

    try:
        conn = pymysql.connect(**build_config(database))
    except pymysql.MySQLError as exc:
        print(f"[连接失败] {exc}")
        return 1

    try:
        added_columns = 0
        added_indexes = 0
        with conn.cursor() as cur:
            for table in TABLES:
                if not _table_exists(cur, database, table):
                    print(f"[跳过] {database}.{table} 不存在")
                    continue
                added_columns += _ensure_column(cur, database, table)
                added_indexes += _ensure_index(cur, table)

            missing = [
                table
                for table in TABLES
                if not _table_exists(cur, database, table)
                or COLUMN_NAME not in _columns(cur, database, table)
            ]
        conn.commit()
        print(
            f"\n=== 完成：{database} 新增 {added_columns} 个字段、"
            f"{added_indexes} 个索引 ==="
        )
        if missing:
            print("[校验] 以下表仍缺 person_id：" + "、".join(missing))
            return 1
        print("[校验] 三张渠道表 person_id 齐全")
        return 0
    except pymysql.MySQLError as exc:
        conn.rollback()
        print(f"\n[执行失败] {exc}")
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
