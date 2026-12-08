"""v3.5：派单表增加企微工号列（可重复执行）。

字段用途：
    sales_assignee.wecom_userid   企微明文工号（userid），仅派单轮转与待办分派使用
                                  与对话记忆无关；未授权通讯录时由人工维护

说明：
    dispatch_notice.channel / todo_id 已在 032 建好，企微复用同一套列：
    channel='wecom'，todo_id 存企微待办 ID。
    dispatch_assignee_cursor 主键已是 channel，企微首次派单由
    next_assignee() 里的 INSERT IGNORE 自动建行，无需迁移。

用法：
    .venv\\Scripts\\python.exe sql\\034_alter_wecom_dispatch.py
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import pymysql  # noqa: E402

from app.core.config import get_env  # noqa: E402

SALES_TABLE = "sales_assignee"

SALES_COLUMNS: dict[str, str] = {
    "wecom_userid": (
        "VARCHAR(64) DEFAULT NULL COMMENT '企微明文工号，仅派单用'"
    ),
}

NEW_INDEXES: list[tuple[str, str, str]] = [
    (SALES_TABLE, "idx_wecom_userid", "(`wecom_userid`)"),
]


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


def _add_columns(cur, database: str, table: str, columns: dict[str, str]) -> int:
    existing = _columns(cur, database, table)
    added = 0
    for name, ddl in columns.items():
        if name in existing:
            continue
        cur.execute(f"ALTER TABLE `{table}` ADD COLUMN `{name}` {ddl}")
        print(f"  + {table}.{name}")
        added += 1
    return added


def _add_indexes(cur) -> int:
    indexed = 0
    for table, name, columns in NEW_INDEXES:
        cur.execute(f"SHOW INDEX FROM `{table}` WHERE Key_name = %s", (name,))
        if cur.fetchone():
            continue
        cur.execute(f"ALTER TABLE `{table}` ADD INDEX `{name}` {columns}")
        print(f"  + {table}.{name}")
        indexed += 1
    return indexed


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
            if not _table_exists(cur, database, SALES_TABLE):
                print(f"[跳过] {database}.{SALES_TABLE} 不存在，请先执行 021 建表")
                return 0
            added = _add_columns(cur, database, SALES_TABLE, SALES_COLUMNS)
            indexed = _add_indexes(cur)
        conn.commit()
        print(f"\n=== 完成：{database} 新增 {added} 个字段、{indexed} 个索引 ===")
        return 0
    except pymysql.MySQLError as exc:
        conn.rollback()
        print(f"\n[执行失败] {exc}")
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
