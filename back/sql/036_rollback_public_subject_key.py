"""036 回滚：撤销主体字段解耦，恢复到 pre-036 旧结构。

适用：由 036 升级的库（公共表同时有 credit_code 与 subject_key）。
执行内容：
    - 删除公共表 subject_key 及新增索引/唯一键
    - 恢复 customer_contact.uk_phone
    - 删除 customer_profile.subject_key
    - import_batch 恢复 company_count、删除 subject_type

注意：
    - 若已出现同号跨主体，无法恢复 uk_phone，脚本会拒绝执行。
    - 若 call_record 等新增了无法映射主体的记录，不回退其 credit_code 数据。
    - 执行前必须先备份。

用法：
    .venv\\Scripts\\python.exe sql\\036_rollback_public_subject_key.py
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

VERSION = "036-rollback"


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


def drop_column(cur, table: str, column: str) -> None:
    if column in columns(cur, table):
        cur.execute(f"ALTER TABLE `{table}` DROP COLUMN `{column}`")
        print(f"  - {table} 删除字段 {column}")


def scalar(cur, sql: str) -> int:
    cur.execute(sql)
    return int(list(cur.fetchone().values())[0] or 0)


def main() -> int:
    if not build_config()["password"]:
        print("缺少 MYSQL_PASSWORD，请在 .env 中配置")
        return 1
    conn = pymysql.connect(**build_config(), cursorclass=pymysql.cursors.DictCursor)
    log_id = 0
    try:
        with conn.cursor() as cur:
            print("=== 036 回滚开始 ===")
            ensure_migration_log(cur)
            conn.commit()
            log_id = log_start(cur, VERSION, "rollback")

            dup_phone = scalar(
                cur,
                "SELECT COUNT(*) FROM ("
                "  SELECT `phone` FROM `customer_contact` GROUP BY `phone` HAVING COUNT(*) > 1"
                ") t",
            )
            if dup_phone:
                raise RuntimeError(
                    f"customer_contact 有 {dup_phone} 个号码跨主体重复，无法恢复 uk_phone"
                )

            for table in ("agent_analysis", "dispatch_notice"):
                if "credit_code" in columns(cur, table):
                    nulls = scalar(
                        cur, f"SELECT COUNT(*) FROM `{table}` WHERE `credit_code` IS NULL"
                    )
                    if nulls:
                        raise RuntimeError(
                            f"{table} 有 {nulls} 条 credit_code 为空，无法恢复 NOT NULL"
                        )

            drop_column(cur, "dispatch_notice", "subject_key")

            drop_index(cur, "agent_analysis", "idx_subject")
            drop_column(cur, "agent_analysis", "subject_key")
            cur.execute(
                "ALTER TABLE `agent_analysis` MODIFY COLUMN `credit_code` VARCHAR(32) NOT NULL "
                "COMMENT '所属企业信用代码'"
            )

            drop_index(cur, "lead_brief", "idx_subject_key")
            drop_column(cur, "lead_brief", "subject_key")

            drop_index(cur, "call_record", "idx_subject_time")
            drop_column(cur, "call_record", "subject_key")

            drop_index(cur, "customer_contact", "uk_subject_phone")
            drop_index(cur, "customer_contact", "idx_subject_key")
            drop_column(cur, "customer_contact", "subject_key")
            if "uk_phone" not in index_columns(cur, "customer_contact"):
                cur.execute(
                    "ALTER TABLE `customer_contact` ADD UNIQUE KEY `uk_phone` (`phone`)"
                )
                print("  + customer_contact 恢复 uk_phone")

            if "subject_type" in columns(cur, "import_batch"):
                cur.execute("ALTER TABLE `import_batch` DROP COLUMN `subject_type`")
                print("  - import_batch 删除 subject_type")
            if (
                "subject_count" in columns(cur, "import_batch")
                and "company_count" not in columns(cur, "import_batch")
            ):
                cur.execute(
                    "ALTER TABLE `import_batch` RENAME COLUMN `subject_count` TO `company_count`"
                )
                print("  - import_batch.subject_count → company_count")

            drop_index(cur, "customer_profile", "uk_customer_subject")
            drop_column(cur, "customer_profile", "subject_key")

            log_done(cur, log_id)
        conn.commit()
        print("=== 036 回滚完成 ===")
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
        print(f"\n[回滚失败] {type(exc).__name__}: {exc}")
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
