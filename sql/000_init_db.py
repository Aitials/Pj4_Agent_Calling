"""初始化公共业务库：执行公共建表脚本。

执行内容：
    1. 自动创建业务库（库名取 .env 的 MYSQL_DATABASE，默认 agent_calling，utf8mb4）
    2. 依序执行 sql/ 下的公共建表脚本（0*.sql），每张表建好后终端输出提示
    3. 可重复执行：建表用 IF NOT EXISTS（已存在则跳过）

企业档案与企查查导入属于行业分支私有资源，不在 Core 初始化范围内。

用法：
    .venv\\Scripts\\python.exe sql\\000_init_db.py             # 建表
    .venv\\Scripts\\python.exe sql\\000_init_db.py --recreate  # 先删旧表再重建（旧数据不保留）
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import pymysql  # noqa: E402

from app.core.config import get_env  # noqa: E402

SQL_DIR = PROJECT_ROOT / "sql"


def split_statements(sql_text: str) -> list[str]:
    """去掉整行注释，按换行还原语句后按分号切分（本目录 SQL 无行内注释与字符串分号）。"""
    lines = [ln for ln in sql_text.splitlines() if not ln.lstrip().startswith("--")]
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]


def extract_table(stmt: str) -> str | None:
    """从语句中提取 CREATE TABLE 的表名，非建表语句返回 None。"""
    m = re.search(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?`(\w+)`", stmt, re.I)
    return m.group(1) if m else None


def extract_table_comment(stmt: str) -> str:
    """提取建表语句末尾的表注释，如 企业档案主表。"""
    m = re.search(r"\)\s*ENGINE=.*?COMMENT='([^']*)'", stmt, re.S)
    return m.group(1) if m else ""


def load_ddl(path: Path) -> list[tuple[str, str | None]]:
    """读取建表脚本，返回 (语句, 表名) 列表。

    忽略脚本内硬编码的 USE 语句：目标库统一由 MYSQL_DATABASE 决定，
    避免初始化测试库时被静默重定向到主库 agent_calling。
    """
    text = path.read_text(encoding="utf-8")
    return [
        (stmt, extract_table(stmt))
        for stmt in split_statements(text)
        if not re.match(r"USE\s+", stmt, re.I)
    ]


def build_config(database: str | None) -> dict:
    password = get_env("MYSQL_PASSWORD")
    if not password:
        raise SystemExit(
            "缺少 MYSQL_PASSWORD。请在 .env 中配置：\n"
            "  MYSQL_HOST=127.0.0.1\n"
            "  MYSQL_PORT=3306\n"
            "  MYSQL_USER=root\n"
            "  MYSQL_PASSWORD=***\n"
            "  MYSQL_DATABASE=agent_calling"
        )
    return {
        "host": get_env("MYSQL_HOST", "127.0.0.1").strip() or "127.0.0.1",
        "port": int(get_env("MYSQL_PORT", "3306").strip() or 3306),
        "user": get_env("MYSQL_USER", "root").strip() or "root",
        "password": password,
        "database": database,
        "charset": "utf8mb4",
        "connect_timeout": 8,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="初始化公共业务库：建表")
    parser.add_argument(
        "--recreate", action="store_true",
        help="先删除已存在的业务表再重建（旧数据不保留）",
    )
    args = parser.parse_args()

    database = get_env("MYSQL_DATABASE").strip() or "agent_calling"
    ddl_files = sorted(SQL_DIR.glob("0*.sql"))
    if not ddl_files:
        print(f"[错误] {SQL_DIR} 下未找到建表脚本（002~010）")
        return 1

    try:
        conn = pymysql.connect(**build_config(None))
    except pymysql.MySQLError as exc:
        print(f"[连接失败] {exc}")
        return 1

    try:
        # 1. 确保业务库存在
        with conn.cursor() as cur:
            cur.execute("SELECT VERSION()")
            version = cur.fetchone()[0]
            cur.execute(
                f"CREATE DATABASE IF NOT EXISTS `{database}` "
                "DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"
            )
        conn.select_db(database)
        print(f"=== 初始化业务库 {database}（MySQL {version}） ===")

        # 2. --recreate：逆序删除旧表
        if args.recreate:
            all_tables: list[str] = []
            for path in ddl_files:
                all_tables.extend(t for _, t in load_ddl(path) if t)
            with conn.cursor() as cur:
                for table in reversed(all_tables):
                    cur.execute(f"DROP TABLE IF EXISTS `{table}`")
                    print(f"  - 已删除旧表：{table}")
            print("! --recreate 模式：旧表已清空，开始重建\n")

        # 3. 依序建表，每张表输出提示
        total = len(ddl_files)
        for idx, path in enumerate(ddl_files, 1):
            for stmt, table in load_ddl(path):
                with conn.cursor() as cur:
                    if table:
                        exists = cur.execute("SHOW TABLES LIKE %s", (table,)) > 0
                    cur.execute(stmt)
                    if table:
                        comment = extract_table_comment(stmt)
                        tag = f"（{comment}）" if comment else ""
                        state = "已存在，跳过" if exists else "建表完成"
                        print(f"[{idx}/{total}] {path.name} → 表 {table}{tag} {state}")
        conn.commit()

        # 4. 汇总
        with conn.cursor() as cur:
            cur.execute("SHOW TABLES")
            tables = [row[0] for row in cur.fetchall()]
        print(f"\n=== 完成：业务库 {database} 共 {len(tables)} 张表 ===")
        for name in tables:
            print(f"  - {name}")
        return 0
    except pymysql.MySQLError as exc:
        print(f"\n[执行失败] {exc}")
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
