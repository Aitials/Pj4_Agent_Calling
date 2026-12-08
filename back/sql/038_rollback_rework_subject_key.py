"""038 回滚：恢复到旧 036 中间状态（subject_key = credit_code）。

注意：该状态本身不符合 v3，仅用于证明 038 可回滚。
正式修复应回到 038 完成后结构，或使用迁移前全量备份恢复。

用法：
    .venv\\Scripts\\python.exe sql\\038_rollback_rework_subject_key.py
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "sql"))

import pymysql  # noqa: E402

from app.core.config import get_env  # noqa: E402
from _subject_key_fix_lib import (  # noqa: E402
    columns,
    drop_index,
    ensure_migration_log,
    index_columns,
    log_done,
    log_failed,
    log_start,
)

VERSION = "038-rollback"


def build_config() -> dict:
    return {
        "host": get_env("MYSQL_HOST", "127.0.0.1").strip() or "127.0.0.1",
        "port": int(get_env("MYSQL_PORT", "3306").strip() or 3306),
        "user": get_env("MYSQL_USER", "root").strip() or "root",
        "password": get_env("MYSQL_PASSWORD"),
        "database": get_env("MYSQL_DATABASE").strip(),
        "charset": "utf8mb4",
        "connect_timeout": 10,
    }


def rename_column(cur, table: str, old: str, new: str) -> None:
    cols = columns(cur, table)
    if old in cols and new not in cols:
        cur.execute(f"ALTER TABLE `{table}` RENAME COLUMN `{old}` TO `{new}`")
        print(f"  - {table}.{old} → {new}")
    elif new in cols:
        print(f"  = {table}.{new} 已存在，跳过")


def drop_column(cur, table: str, column: str) -> None:
    if column in columns(cur, table):
        cur.execute(f"ALTER TABLE `{table}` DROP COLUMN `{column}`")
        print(f"  - {table} 删除字段 {column}")


def add_index_once(cur, table: str, name: str, sql_columns: str, unique: bool = False) -> None:
    if name in index_columns(cur, table):
        print(f"  = {table} 索引 {name} 已存在，跳过")
        return
    kind = "UNIQUE KEY" if unique else "KEY"
    cur.execute(f"ALTER TABLE `{table}` ADD {kind} `{name}` ({sql_columns})")
    print(f"  + {table} 新增 {kind} {name}")


def main() -> int:
    if not build_config()["password"]:
        print("缺少 MYSQL_PASSWORD，请在 .env 中配置")
        return 1
    conn = pymysql.connect(**build_config(), cursorclass=pymysql.cursors.DictCursor)
    log_id = 0
    try:
        with conn.cursor() as cur:
            print("=== 038 回滚开始 ===")
            ensure_migration_log(cur)
            conn.commit()
            log_id = log_start(cur, VERSION, "rollback")

            drop_column(cur, "dispatch_notice", "subject_key")
            rename_column(cur, "dispatch_notice", "credit_code", "subject_key")

            drop_index(cur, "agent_analysis", "idx_subject")
            drop_column(cur, "agent_analysis", "subject_key")
            drop_index(cur, "agent_analysis", "idx_credit")
            rename_column(cur, "agent_analysis", "credit_code", "subject_key")
            add_index_once(cur, "agent_analysis", "idx_subject", "`subject_key`")

            drop_index(cur, "lead_brief", "idx_subject_key")
            drop_column(cur, "lead_brief", "subject_key")
            drop_index(cur, "lead_brief", "idx_credit_code")
            rename_column(cur, "lead_brief", "credit_code", "subject_key")
            add_index_once(cur, "lead_brief", "idx_subject_key", "`subject_key`")

            drop_index(cur, "call_record", "idx_subject_time")
            drop_column(cur, "call_record", "subject_key")
            drop_index(cur, "call_record", "idx_credit_time")
            rename_column(cur, "call_record", "credit_code", "subject_key")
            add_index_once(cur, "call_record", "idx_subject_time", "`subject_key`, `call_time`")

            drop_index(cur, "customer_contact", "uk_subject_phone")
            drop_index(cur, "customer_contact", "idx_subject_key")
            drop_column(cur, "customer_contact", "subject_key")
            drop_index(cur, "customer_contact", "idx_credit_code")
            rename_column(cur, "customer_contact", "credit_code", "subject_key")
            add_index_once(
                cur,
                "customer_contact",
                "uk_subject_phone",
                "`subject_key`, `phone`",
                unique=True,
            )
            add_index_once(cur, "customer_contact", "idx_subject_key", "`subject_key`")

            drop_index(cur, "customer_profile", "uk_customer_subject")
            drop_column(cur, "customer_profile", "subject_key")

            log_done(cur, log_id)
        conn.commit()
        print("=== 038 回滚完成（已回到旧 036 中间状态）===")
        return 0
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        try:
            with conn.cursor() as cur:
                if log_id:
                    log_failed(cur, log_id, str(exc))
            conn.commit()
        except Exception:  # noqa: BLE001
            pass
        print(f"\n[038 回滚失败] {type(exc).__name__}: {exc}")
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
