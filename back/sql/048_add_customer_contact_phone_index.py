"""048：任务名单导入按号码反查档案所需的 phone 索引（可重复执行）。

背景：
    customer_contact 的唯一键是 (subject_key, phone)，只按 phone 查询会全表扫描，
    50 万行名单导入无法接受，需要单列 idx_phone。
    新建库的 003_create_customer_contact.sql 已内建该索引，所以本脚本只用于把
    早期缺索引的存量库补齐。必须写成 .py 而不是 .sql：ALTER TABLE ADD KEY 不是
    幂等语句，放在 0*.sql 里会让 000_init_db.py 在全新库上以 1061 失败。

用法：
    .venv\\Scripts\\python.exe sql\\048_add_customer_contact_phone_index.py
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import pymysql  # noqa: E402

from app.core.config import get_env  # noqa: E402

TABLE = "customer_contact"
INDEX_NAME = "idx_phone"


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
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM information_schema.tables "
                "WHERE table_schema = %s AND table_name = %s",
                (database, TABLE),
            )
            if not cur.fetchone()[0]:
                print(f"[跳过] {database}.{TABLE} 不存在，请先执行 sql/000_init_db.py")
                return 0

            cur.execute(
                "SELECT COUNT(*) FROM information_schema.statistics "
                "WHERE table_schema = %s AND table_name = %s AND index_name = %s",
                (database, TABLE, INDEX_NAME),
            )
            if cur.fetchone()[0]:
                print(f"[跳过] {TABLE}.{INDEX_NAME} 已存在")
                return 0

            cur.execute(f"ALTER TABLE `{TABLE}` ADD KEY `{INDEX_NAME}` (`phone`)")
            print(f"  + {TABLE}.{INDEX_NAME}")

        conn.commit()
        print(f"\n=== 完成：{database}.{TABLE} 新增索引 {INDEX_NAME} ===")
        return 0
    except pymysql.MySQLError as exc:
        conn.rollback()
        print(f"\n[执行失败] {exc}")
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
