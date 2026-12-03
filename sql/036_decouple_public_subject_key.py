"""036：公共表主体字段解耦（credit_code → subject_key）。

适用范围：agent_calling 存量库；与《最小模板版》036 对齐。
内容：
    1. customer_contact: credit_code→subject_key；uk_phone→uk_subject_phone；索引改名
    2. call_record: credit_code→subject_key；idx_credit_time→idx_subject_time
    3. lead_brief: credit_code→subject_key；idx_credit_code→idx_subject_key
    4. agent_analysis: credit_code→subject_key；idx_credit→idx_subject；放宽为空
    5. dispatch_notice: credit_code→subject_key；company_name→subject_name；放宽为空
    6. import_batch: company_count→subject_count；新增 subject_type

脚本可重复执行：列/索引已存在时跳过。
企业版 subject_key 直接沿用 credit_code，不做额外映射。

用法：
    .venv\\Scripts\\python.exe sql\\036_decouple_public_subject_key.py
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
        print(f"  = {table}.{new} 已存在，跳过改名")
    else:
        raise RuntimeError(f"{table} 缺少 {old} / {new}，无法改名")


def rename_index(cur, table: str, old: str, new: str) -> None:
    idx = indexes(cur, table)
    if old in idx and new not in idx:
        cur.execute(f"ALTER TABLE `{table}` RENAME INDEX `{old}` TO `{new}`")
        print(f"  - {table} 索引 {old} → {new}")
    elif new in idx:
        print(f"  = {table} 索引 {new} 已存在，跳过")
    else:
        print(f"  ! {table} 索引 {old} 不存在，跳过")


def drop_index(cur, table: str, name: str) -> None:
    if name in indexes(cur, table):
        cur.execute(f"ALTER TABLE `{table}` DROP INDEX `{name}`")
        print(f"  - {table} 删除索引 {name}")


def add_unique_index(cur, table: str, name: str, cols: str) -> None:
    if name not in indexes(cur, table):
        cur.execute(f"ALTER TABLE `{table}` ADD UNIQUE KEY `{name}` ({cols})")
        print(f"  + {table} 新增唯一键 {name} ({cols})")
    else:
        print(f"  = {table} 唯一键 {name} 已存在，跳过")


def modify(cur, table: str, column_def: str) -> None:
    cur.execute(f"ALTER TABLE `{table}` MODIFY COLUMN {column_def}")
    print(f"  ~ {table} 调整字段：{column_def.split()[0]}")


def main() -> int:
    if not build_config()["password"]:
        print("缺少 MYSQL_PASSWORD，请在 .env 中配置")
        return 1
    conn = pymysql.connect(**build_config(), cursorclass=pymysql.cursors.DictCursor)
    try:
        with conn.cursor() as cur:
            print("=== 036 公共表解耦开始 ===")

            print("[1/6] customer_contact")
            rename_column(cur, "customer_contact", "credit_code", "subject_key")
            drop_index(cur, "customer_contact", "uk_phone")
            add_unique_index(cur, "customer_contact", "uk_subject_phone", "`subject_key`, `phone`")
            rename_index(cur, "customer_contact", "idx_credit_code", "idx_subject_key")
            modify(
                cur,
                "customer_contact",
                "`subject_key` VARCHAR(32) NOT NULL COMMENT '所属主体业务键（企业版=统一社会信用代码）'",
            )

            print("[2/6] call_record")
            rename_column(cur, "call_record", "credit_code", "subject_key")
            rename_index(cur, "call_record", "idx_credit_time", "idx_subject_time")
            modify(
                cur,
                "call_record",
                "`subject_key` VARCHAR(32) DEFAULT NULL COMMENT '所属主体业务键（企业版=统一社会信用代码）；未匹配时为空'",
            )

            print("[3/6] lead_brief")
            rename_column(cur, "lead_brief", "credit_code", "subject_key")
            rename_index(cur, "lead_brief", "idx_credit_code", "idx_subject_key")
            modify(
                cur,
                "lead_brief",
                "`subject_key` VARCHAR(32) DEFAULT NULL COMMENT '主体业务键（企业版=统一社会信用代码）'",
            )

            print("[4/6] agent_analysis")
            rename_column(cur, "agent_analysis", "credit_code", "subject_key")
            rename_index(cur, "agent_analysis", "idx_credit", "idx_subject")
            modify(
                cur,
                "agent_analysis",
                "`subject_key` VARCHAR(32) DEFAULT NULL COMMENT '所属主体业务键（企业版=统一社会信用代码）'",
            )

            print("[5/6] dispatch_notice")
            rename_column(cur, "dispatch_notice", "credit_code", "subject_key")
            rename_column(cur, "dispatch_notice", "company_name", "subject_name")
            modify(
                cur,
                "dispatch_notice",
                "`subject_key` VARCHAR(32) DEFAULT NULL COMMENT '主体业务键（企业版=统一社会信用代码）'",
            )
            modify(
                cur,
                "dispatch_notice",
                "`subject_name` VARCHAR(200) DEFAULT NULL COMMENT '主体名称，冗余用于卡片展示'",
            )

            print("[6/6] import_batch")
            rename_column(cur, "import_batch", "company_count", "subject_count")
            if "subject_type" not in columns(cur, "import_batch"):
                cur.execute(
                    "ALTER TABLE `import_batch` ADD COLUMN `subject_type` VARCHAR(16) DEFAULT NULL "
                    "COMMENT '主体类型：ENTERPRISE/BASIC/VEHICLE' AFTER `subject_count`"
                )
                print("  + import_batch 新增 subject_type")
            else:
                print("  = import_batch.subject_type 已存在，跳过")

        conn.commit()
        print("=== 036 完成 ===")
        return 0
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        print(f"\n[036 失败] {type(exc).__name__}: {exc}")
        print("请先执行 036_rollback_public_subject_key.py 恢复，再排查原因。")
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
