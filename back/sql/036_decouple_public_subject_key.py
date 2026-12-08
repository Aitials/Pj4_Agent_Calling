"""036：公共表主体字段解耦（最终设计）。

原则：
    - subject_key = 本地生成 UUID v4，VARCHAR(36)，不是 credit_code。
    - customer_profile 同时保留 subject_key（内部 ID）与 credit_code（外部业务标识）。
    - 公共表新增 subject_key，按 credit_code 关联企业档案回填；保留 credit_code 作为迁移期历史列。
    - 只填空值，不覆盖已有 subject_key；可重复执行。

适用：尚未执行过旧 036 的库；已执行旧 036 的库由 038 纠偏（两者复用同一套幂等逻辑）。

用法：
    .venv\\Scripts\\python.exe sql\\036_decouple_public_subject_key.py
    .venv\\Scripts\\python.exe sql\\036_decouple_public_subject_key.py --fail-after 4
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "sql"))

import pymysql  # noqa: E402

from app.core.config import get_env  # noqa: E402
from _subject_key_fix_lib import (  # noqa: E402
    audit,
    ensure_dispatch_subject_name,
    ensure_import_batch,
    ensure_migration_log,
    ensure_profile_subject_key,
    relax_legacy_credit,
    rework_public_table,
)

VERSION = "036"
OUT_DIR = PROJECT_ROOT / "state" / "migrations" / "20261204_fix"
TABLES = ("customer_contact", "call_record", "lead_brief", "agent_analysis", "dispatch_notice")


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


def main() -> int:
    parser = argparse.ArgumentParser(description="036 公共表主体字段解耦")
    parser.add_argument("--fail-after", type=int, default=0, help="调试用：完成第 N 步后注入失败")
    args = parser.parse_args()

    if not build_config()["password"]:
        print("缺少 MYSQL_PASSWORD，请在 .env 中配置")
        return 1

    db_name = build_config()["database"]
    conn = pymysql.connect(**build_config(), cursorclass=pymysql.cursors.DictCursor)
    step = 0

    def checkpoint() -> None:
        nonlocal step
        step += 1
        if args.fail_after and step == args.fail_after:
            raise RuntimeError(f"INJECTED_FAILURE after step {step}")

    try:
        with conn.cursor() as cur:
            print("=== 036 公共表主体解耦开始 ===")
            ensure_migration_log(cur)
            conn.commit()

            ensure_profile_subject_key(cur, VERSION)
            conn.commit()
            checkpoint()

            ensure_import_batch(cur, VERSION)
            conn.commit()
            checkpoint()

            rework_public_table(
                cur,
                VERSION,
                "customer_contact",
                nullable=False,
                legacy_index="idx_credit_code",
                subject_index="idx_subject_key",
                unique_index="uk_subject_phone",
            )
            conn.commit()
            checkpoint()

            rework_public_table(
                cur,
                VERSION,
                "call_record",
                nullable=True,
                legacy_index="idx_credit_time",
                legacy_columns_sql="`credit_code`, `call_time`",
                legacy_expected=("credit_code", "call_time"),
                subject_index="idx_subject_time",
                subject_columns_sql="`subject_key`, `call_time`",
                subject_expected=("subject_key", "call_time"),
            )
            conn.commit()
            checkpoint()

            rework_public_table(
                cur,
                VERSION,
                "lead_brief",
                nullable=True,
                legacy_index="idx_credit_code",
                subject_index="idx_subject_key",
            )
            conn.commit()
            checkpoint()

            rework_public_table(
                cur,
                VERSION,
                "agent_analysis",
                nullable=True,
                legacy_index="idx_credit",
                subject_index="idx_subject",
            )
            conn.commit()
            checkpoint()

            ensure_dispatch_subject_name(cur, VERSION)
            rework_public_table(
                cur,
                VERSION,
                "dispatch_notice",
                nullable=True,
            )
            conn.commit()
            checkpoint()

            for table in TABLES:
                relax_legacy_credit(cur, table)
            conn.commit()

            result = audit(cur, TABLES)
            result["captured_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            result["database"] = db_name
            OUT_DIR.mkdir(parents=True, exist_ok=True)
            out = OUT_DIR / f"{VERSION}_audit_{db_name}.json"
            out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            print(json.dumps(result, ensure_ascii=False, indent=2))
            print(f"审计输出：{out}")

            bad = [
                table
                for table, item in result["tables"].items()
                if item["mismatch"]
                or item["pending_backfill"]
                or item["bad_length"]
                or item["unclassified"]
            ]
            warnings = {
                table: item["missing_profile"]
                for table, item in result["tables"].items()
                if item["missing_profile"]
            }
            if warnings:
                print(f"[036 警告] 有信用代码但找不到企业档案的历史记录：{warnings}")
                print("  这些记录保持 subject_key 为空，不计入正常未关联，等待人工补档或阶段三处理。")
            if bad:
                print(f"[036 失败] 主体映射异常：{bad}")
                return 1
            print("=== 036 完成 ===")
            return 0
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        try:
            with conn.cursor() as cur:
                ensure_migration_log(cur)
                cur.execute(
                    "INSERT INTO `schema_migration_log` "
                    "(`version`,`step`,`status`,`finished_at`,`error`) "
                    "VALUES (%s,'migration','FAILED',NOW(),%s)",
                    (VERSION, str(exc)[:4000]),
                )
            conn.commit()
        except Exception:  # noqa: BLE001
            pass
        print(f"\n[036 失败] {type(exc).__name__}: {exc}")
        print("已完成步骤记录在 schema_migration_log；请执行 036_rollback 或用备份恢复。")
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
