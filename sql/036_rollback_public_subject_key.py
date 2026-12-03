"""036 回滚：公共表主体字段还原（subject_key → credit_code）。

用途：036 执行失败或阶段二验收不通过时恢复原结构。
注意：
    1. 回滚前必须先备份。
    2. agent_analysis / dispatch_notice 若已产生 subject_key 为空的记录，
       无法恢复原 NOT NULL 约束，脚本会拒绝执行并提示先人工处理。
    3. customer_contact 若已出现同号跨主体，无法恢复 uk_phone，脚本会拒绝执行。

用法：
    .venv\\Scripts\\python.exe sql\\036_rollback_public_subject_key.py
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import pymysql  # noqa: E402

from app.core.config import get_env  # noqa: E402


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


def columns(cur, table: str) -> set[str]:
    cur.execute(
        "SELECT COLUMN_NAME FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s",
        (table,),
    )
    return {row["COLUMN_NAME"] for row in cur.fetchall()}


def indexes(cur, table: str) -> set[str]:
    cur.execute(
        "SELECT DISTINCT INDEX_NAME FROM information_schema.STATISTICS "
        "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s",
        (table,),
    )
    return {row["INDEX_NAME"] for row in cur.fetchall()}


def rename_column(cur, table: str, old: str, new: str) -> None:
    cols = columns(cur, table)
    if old in cols and new not in cols:
        cur.execute(f"ALTER TABLE `{table}` RENAME COLUMN `{old}` TO `{new}`")
        print(f"  - {table}.{old} → {new}")
    elif new in cols:
        print(f"  = {table}.{new} 已存在，跳过")
    else:
        raise RuntimeError(f"{table} 缺少 {old} / {new}")


def rename_index(cur, table: str, old: str, new: str) -> None:
    idx = indexes(cur, table)
    if old in idx and new not in idx:
        cur.execute(f"ALTER TABLE `{table}` RENAME INDEX `{old}` TO `{new}`")
        print(f"  - {table} 索引 {old} → {new}")
    elif new in idx:
        print(f"  = {table} 索引 {new} 已存在，跳过")


def drop_index(cur, table: str, name: str) -> None:
    if name in indexes(cur, table):
        cur.execute(f"ALTER TABLE `{table}` DROP INDEX `{name}`")
        print(f"  - {table} 删除索引 {name}")


def add_unique_index(cur, table: str, name: str, cols: str) -> None:
    if name not in indexes(cur, table):
        cur.execute(f"ALTER TABLE `{table}` ADD UNIQUE KEY `{name}` ({cols})")
        print(f"  + {table} 新增唯一键 {name} ({cols})")


def scalar(cur, sql: str) -> int:
    cur.execute(sql)
    row = cur.fetchone()
    return int(list(row.values())[0] or 0)


def main() -> int:
    if not build_config()["password"]:
        print("缺少 MYSQL_PASSWORD，请在 .env 中配置")
        return 1
    conn = pymysql.connect(**build_config(), cursorclass=pymysql.cursors.DictCursor)
    try:
        with conn.cursor() as cur:
            print("=== 036 回滚开始 ===")

            dup_phone = scalar(
                cur,
                "SELECT COUNT(*) FROM ("
                "  SELECT `phone` FROM `customer_contact` GROUP BY `phone` HAVING COUNT(*) > 1"
                ") t",
            )
            if dup_phone:
                raise RuntimeError(
                    f"customer_contact 有 {dup_phone} 个号码跨主体重复，无法恢复 uk_phone；"
                    "请先人工合并后再回滚"
                )

            for table in ("agent_analysis", "dispatch_notice"):
                if "subject_key" in columns(cur, table):
                    nulls = scalar(cur, f"SELECT COUNT(*) FROM `{table}` WHERE `subject_key` IS NULL")
                    if nulls:
                        raise RuntimeError(
                            f"{table} 有 {nulls} 条 subject_key 为空，无法恢复 NOT NULL；"
                            "请先人工补值后再回滚"
                        )

            print("[6/6] import_batch")
            if "subject_type" in columns(cur, "import_batch"):
                cur.execute("ALTER TABLE `import_batch` DROP COLUMN `subject_type`")
                print("  - import_batch 删除 subject_type")
            rename_column(cur, "import_batch", "subject_count", "company_count")

            print("[5/6] dispatch_notice")
            rename_column(cur, "dispatch_notice", "subject_name", "company_name")
            rename_column(cur, "dispatch_notice", "subject_key", "credit_code")
            cur.execute(
                "ALTER TABLE `dispatch_notice` MODIFY COLUMN `credit_code` VARCHAR(32) NOT NULL "
                "COMMENT '企业信用代码'"
            )

            print("[4/6] agent_analysis")
            rename_column(cur, "agent_analysis", "subject_key", "credit_code")
            rename_index(cur, "agent_analysis", "idx_subject", "idx_credit")
            cur.execute(
                "ALTER TABLE `agent_analysis` MODIFY COLUMN `credit_code` VARCHAR(32) NOT NULL "
                "COMMENT '所属企业信用代码'"
            )

            print("[3/6] lead_brief")
            rename_column(cur, "lead_brief", "subject_key", "credit_code")
            rename_index(cur, "lead_brief", "idx_subject_key", "idx_credit_code")

            print("[2/6] call_record")
            rename_column(cur, "call_record", "subject_key", "credit_code")
            rename_index(cur, "call_record", "idx_subject_time", "idx_credit_time")

            print("[1/6] customer_contact")
            drop_index(cur, "customer_contact", "uk_subject_phone")
            rename_index(cur, "customer_contact", "idx_subject_key", "idx_credit_code")
            rename_column(cur, "customer_contact", "subject_key", "credit_code")
            add_unique_index(cur, "customer_contact", "uk_phone", "`phone`")

        conn.commit()
        print("=== 036 回滚完成 ===")
        return 0
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        print(f"\n[回滚失败] {type(exc).__name__}: {exc}")
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
