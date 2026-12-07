"""039：创建公共黑名单表并迁移历史 is_blacklist 数据。

迁移口径：
    customer_profile.is_blacklist = 1  → subject_blocklist
    customer_contact.is_blacklist = 1  → phone_blocklist
    customer_contact.block_reason      → 不迁移（动态禁拨状态，不是永久黑名单）
    customer_profile.note              → 不迁移（普通企业备注，不是拉黑原因）
    没有真实拉黑原因时统一写“历史黑名单迁移”，原备注仍保留在企业档案。

表结构读取 041_create_blocklists.sql，避免与基础建表脚本分叉。
公共业务调用在阶段三改造，本阶段只做数据库与迁移。

用法：
    .venv\\Scripts\\python.exe sql\\039_create_blocklists.py
    .venv\\Scripts\\python.exe sql\\039_create_blocklists.py --fail-after 2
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
from app.repositories.call_record_repo import normalize_phone  # noqa: E402
from _subject_key_fix_lib import (  # noqa: E402
    ensure_migration_log,
    log_done,
    log_failed,
    log_start,
    table_exists,
)

VERSION = "039"
OUT_DIR = PROJECT_ROOT / "state" / "migrations" / "20261204_fix"
DDL_FILE = Path(__file__).with_name("041_create_blocklists.sql")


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


def create_tables(cur) -> None:
    text = DDL_FILE.read_text(encoding="utf-8")
    for raw in text.split(";"):
        stmt = raw.strip()
        if stmt.upper().startswith("CREATE TABLE"):
            cur.execute(stmt)
            print("  + 建表语句已执行")


def main() -> int:
    parser = argparse.ArgumentParser(description="039 黑名单建表与历史迁移")
    parser.add_argument("--fail-after", type=int, default=0, help="调试用：完成第 N 步后注入失败")
    args = parser.parse_args()

    if not build_config()["password"]:
        print("缺少 MYSQL_PASSWORD，请在 .env 中配置")
        return 1

    db_name = build_config()["database"]
    conn = pymysql.connect(**build_config(), cursorclass=pymysql.cursors.DictCursor)
    step = 0
    log_id = 0

    def checkpoint() -> None:
        nonlocal step
        step += 1
        if args.fail_after and step == args.fail_after:
            raise RuntimeError(f"INJECTED_FAILURE after step {step}")

    try:
        with conn.cursor() as cur:
            print("=== 039 黑名单建表与迁移开始 ===")
            ensure_migration_log(cur)
            conn.commit()

            block_log = log_start(cur, VERSION, "blocklists")
            create_tables(cur)
            log_done(cur, block_log)
            conn.commit()
            checkpoint()

            log_id = log_start(cur, VERSION, "subject_blocklist.migrate")
            profiles: list[dict] = []
            subject_inserted = 0
            if table_exists(cur, "customer_profile"):
                cur.execute(
                    "SELECT `subject_key` FROM `customer_profile` "
                    "WHERE `is_blacklist` = 1 AND `subject_key` IS NOT NULL"
                )
                profiles = cur.fetchall()
                for row in profiles:
                    cur.execute(
                        "SELECT `id` FROM `subject_blocklist` "
                        "WHERE `subject_key`=%s AND `is_active`=1 LIMIT 1",
                        (row["subject_key"],),
                    )
                    if cur.fetchone():
                        continue
                    # note 是企业普通备注，不等于拉黑原因；没有真实原因时统一写迁移标记，
                    # 原备注继续保留在 customer_profile.note，不复制、不覆盖。
                    reason = "历史黑名单迁移"
                    cur.execute(
                        "INSERT INTO `subject_blocklist` (`subject_key`,`reason`,`is_active`,`source`) "
                        "VALUES (%s,%s,1,'MIGRATION')",
                        (row["subject_key"], reason),
                    )
                    subject_inserted += 1
                log_done(cur, log_id, {"source": len(profiles), "inserted": subject_inserted})
            else:
                print("  = customer_profile 不存在（纯公共 Core），跳过主体级黑名单迁移")
                log_done(cur, log_id, {"skipped": True})
            conn.commit()
            checkpoint()

            log_id = log_start(cur, VERSION, "phone_blocklist.migrate")
            cur.execute(
                "SELECT `phone` FROM `customer_contact` WHERE `is_blacklist` = 1"
            )
            phones = [str(row["phone"] or "") for row in cur.fetchall()]
            phone_inserted = 0
            seen: set[str] = set()
            for raw_phone in phones:
                phone = normalize_phone(raw_phone)
                if not phone or phone in seen:
                    continue
                seen.add(phone)
                cur.execute(
                    "SELECT `id` FROM `phone_blocklist` "
                    "WHERE `phone_normalized`=%s AND `is_active`=1 LIMIT 1",
                    (phone,),
                )
                if cur.fetchone():
                    continue
                cur.execute(
                    "INSERT INTO `phone_blocklist` "
                    "(`phone_normalized`,`reason`,`is_active`,`source`) "
                    "VALUES (%s,'历史黑名单迁移',1,'MIGRATION')",
                    (phone,),
                )
                phone_inserted += 1
            conn.commit()
            log_done(
                cur,
                log_id,
                {"source": len(phones), "distinct": len(seen), "inserted": phone_inserted},
            )
            conn.commit()
            checkpoint()

            cur.execute(
                "SELECT `block_reason`, COUNT(*) AS c FROM `customer_contact` "
                "WHERE `block_reason` IS NOT NULL AND `block_reason` <> '' "
                "GROUP BY `block_reason`"
            )
            block_reasons = {str(r["block_reason"]): int(r["c"]) for r in cur.fetchall()}

            result = {
                "captured_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "database": db_name,
                "subject_source": len(profiles),
                "subject_inserted": subject_inserted,
                "phone_source": len(phones),
                "phone_distinct": len(seen),
                "phone_inserted": phone_inserted,
                "block_reason_not_migrated": block_reasons,
            }
            OUT_DIR.mkdir(parents=True, exist_ok=True)
            out = OUT_DIR / f"{VERSION}_blacklist_{db_name}.json"
            out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            print(json.dumps(result, ensure_ascii=False, indent=2))
            print(f"迁移输出：{out}")
            print("=== 039 完成 ===")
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
        print(f"\n[039 失败] {type(exc).__name__}: {exc}")
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
