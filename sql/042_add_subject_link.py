"""042：通话主体关联状态 + 一知任务主体映射表。

改动：
    1. call_record 增加 subject_link_status / subject_link_note
    2. 历史回填：已关联 → LINKED；有信用代码无档案 → PENDING；其余 → UNLINKED
    3. 新建 job_subject_map，供回调无法携带 subject_key 时按任务 + 号码解析
    4. 审计并写入 schema_migration_log

用法：
    .venv\\Scripts\\python.exe sql\\042_add_subject_link.py
    .venv\\Scripts\\python.exe sql\\042_add_subject_link.py --fail-after 2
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
    columns,
    ensure_index,
    ensure_migration_log,
    log_done,
    log_failed,
    log_start,
    table_exists,
)

VERSION = "042"
OUT_DIR = PROJECT_ROOT / "state" / "migrations" / "20261204_fix"
JOB_MAP_SQL = Path(__file__).with_name("043_create_job_subject_map.sql")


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


def ensure_columns(cur) -> dict:
    log_id = log_start(cur, VERSION, "call_record.subject_link_columns")
    try:
        cols = columns(cur, "call_record")
        reinitialized = "subject_link_status" not in cols and "subject_link_note" not in cols
        if "subject_link_status" not in cols:
            cur.execute(
                "ALTER TABLE `call_record` ADD COLUMN `subject_link_status` "
                "VARCHAR(16) NOT NULL DEFAULT 'UNLINKED' "
                "COMMENT '主体关联状态：LINKED/PENDING/UNLINKED' AFTER `subject_key`"
            )
            print("  + call_record 新增 subject_link_status")
        if "subject_link_note" not in cols:
            cur.execute(
                "ALTER TABLE `call_record` ADD COLUMN `subject_link_note` "
                "VARCHAR(255) DEFAULT NULL "
                "COMMENT '主体关联说明：多主体待关联、有信用代码无档案等' "
                "AFTER `subject_link_status`"
            )
            print("  + call_record 新增 subject_link_note")
        if "subject_link_source" not in cols:
            cur.execute(
                "ALTER TABLE `call_record` ADD COLUMN `subject_link_source` "
                "VARCHAR(16) NOT NULL DEFAULT 'UNINITIALIZED' "
                "COMMENT '状态来源：UNINITIALIZED/MIGRATION/SYSTEM/MANUAL' "
                "AFTER `subject_link_note`"
            )
            print("  + call_record 新增 subject_link_source")
        ensure_index(
            cur,
            "call_record",
            "idx_subject_link",
            "`subject_link_status`, `call_time`",
            ("subject_link_status", "call_time"),
        )
        log_done(cur, log_id, {"reinitialized": reinitialized})
        return {"reinitialized": reinitialized}
    except Exception as exc:
        log_failed(cur, log_id, str(exc))
        raise


def backfill(cur, reinitialized: bool = False) -> dict:
    log_id = log_start(cur, VERSION, "call_record.subject_link_backfill")
    try:
        cur.execute(
            "SELECT `id` FROM `schema_migration_log` "
            "WHERE `version`=%s AND `step`='call_record.subject_link_backfill' "
            "  AND `status`='DONE' AND `id`<>%s LIMIT 1",
            (VERSION, log_id),
        )
        already_done = cur.fetchone() is not None
        if already_done and not reinitialized:
            # 旧版 042 已执行过：只补齐 source 标记，不重算人工处理过的状态
            cur.execute(
                "UPDATE `call_record` SET `subject_link_source`='MIGRATION' "
                "WHERE `subject_link_source`='UNINITIALIZED' "
                "  AND (`subject_link_status` <> 'UNLINKED' OR `subject_link_note` IS NOT NULL)"
            )
            marked = cur.rowcount
            print(f"  = 回填步骤已完成，跳过重算；补齐 source 标记 {marked} 行")
            log_done(cur, log_id, {"skipped": True, "marked_source": marked})
            return {"updated": 0, "skipped": True, "marked_source": marked}

        if "credit_code" in columns(cur, "call_record") and table_exists(
            cur, "customer_profile"
        ):
            cur.execute(
                "UPDATE `call_record` t "
                "LEFT JOIN `customer_profile` p ON p.`credit_code` = t.`credit_code` "
                "SET t.`subject_link_status` = CASE "
                "      WHEN t.`subject_key` IS NOT NULL AND t.`subject_key` <> '' THEN 'LINKED' "
                "      WHEN t.`credit_code` IS NOT NULL AND t.`credit_code` <> '' "
                "           AND p.`id` IS NULL THEN 'PENDING' "
                "      ELSE 'UNLINKED' END, "
                "    t.`subject_link_note` = CASE "
                "      WHEN t.`subject_key` IS NOT NULL AND t.`subject_key` <> '' "
                "           THEN COALESCE(t.`subject_link_note`, '已关联主体') "
                "      WHEN t.`credit_code` IS NOT NULL AND t.`credit_code` <> '' "
                "           AND p.`id` IS NULL "
                "           THEN COALESCE(t.`subject_link_note`, '有信用代码但无企业档案，待补档') "
                "      ELSE COALESCE(t.`subject_link_note`, '未匹配到主体') END, "
                "    t.`subject_link_source` = 'MIGRATION' "
                "WHERE t.`subject_link_source` = 'UNINITIALIZED'"
            )
        else:
            # 新装库：006 建表已不含 credit_code 历史列，
            # 不存在“有信用代码无档案”的 PENDING 来源，按 subject_key 直接分类。
            cur.execute(
                "UPDATE `call_record` t "
                "SET t.`subject_link_status` = CASE "
                "      WHEN t.`subject_key` IS NOT NULL AND t.`subject_key` <> '' THEN 'LINKED' "
                "      ELSE 'UNLINKED' END, "
                "    t.`subject_link_note` = CASE "
                "      WHEN t.`subject_key` IS NOT NULL AND t.`subject_key` <> '' "
                "           THEN COALESCE(t.`subject_link_note`, '已关联主体') "
                "      ELSE COALESCE(t.`subject_link_note`, '未匹配到主体') END, "
                "    t.`subject_link_source` = 'MIGRATION' "
                "WHERE t.`subject_link_source` = 'UNINITIALIZED'"
            )
        updated = cur.rowcount
        print(f"  ~ call_record 回填主体关联状态：{updated} 行（仅未初始化）")
        log_done(cur, log_id, {"updated": updated, "skipped": False})
        return {"updated": updated, "skipped": False}
    except Exception as exc:
        log_failed(cur, log_id, str(exc))
        raise


def create_job_map(cur) -> None:
    log_id = log_start(cur, VERSION, "job_subject_map.create")
    try:
        text = JOB_MAP_SQL.read_text(encoding="utf-8")
        lines = [
            line
            for line in text.splitlines()
            if not line.strip().startswith("--")
            and not line.strip().upper().startswith("USE ")
        ]
        for stmt in "\n".join(lines).split(";"):
            if stmt.strip().upper().startswith("CREATE TABLE"):
                cur.execute(stmt)
        print("  + job_subject_map 建表完成")
        log_done(cur, log_id)
    except Exception as exc:
        log_failed(cur, log_id, str(exc))
        raise


def audit(cur) -> dict:
    def scalar(sql: str) -> int:
        cur.execute(sql)
        return int(list(cur.fetchone().values())[0] or 0)

    total = scalar("SELECT COUNT(*) FROM `call_record`")
    linked = scalar(
        "SELECT COUNT(*) FROM `call_record` WHERE `subject_link_status` = 'LINKED'"
    )
    pending = scalar(
        "SELECT COUNT(*) FROM `call_record` WHERE `subject_link_status` = 'PENDING'"
    )
    unlinked = scalar(
        "SELECT COUNT(*) FROM `call_record` WHERE `subject_link_status` = 'UNLINKED'"
    )
    inconsistent = scalar(
        "SELECT COUNT(*) FROM `call_record` "
        "WHERE (`subject_key` IS NOT NULL AND `subject_key` <> '' "
        "       AND `subject_link_status` <> 'LINKED') "
        "   OR (`subject_key` IS NULL OR `subject_key` = '') "
        "      AND `subject_link_status` = 'LINKED'"
    )
    return {
        "rows": total,
        "linked": linked,
        "pending": pending,
        "unlinked": unlinked,
        "inconsistent": inconsistent,
        "classified": linked + pending + unlinked,
        "source": {
            row["subject_link_source"]: int(row["c"])
            for row in _query(
                cur,
                "SELECT `subject_link_source`, COUNT(*) AS c FROM `call_record` "
                "GROUP BY `subject_link_source`",
            )
        },
    }


def _query(cur, sql: str) -> list[dict]:
    cur.execute(sql)
    return list(cur.fetchall())


def main() -> int:
    parser = argparse.ArgumentParser(description="042 通话主体关联状态迁移")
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
            print("=== 042 主体关联状态迁移开始 ===")
            ensure_migration_log(cur)
            conn.commit()

            column_state = ensure_columns(cur)
            conn.commit()
            checkpoint()

            result = backfill(
                cur, reinitialized=bool(column_state.get("reinitialized"))
            )
            conn.commit()
            checkpoint()

            create_job_map(cur)
            conn.commit()
            checkpoint()

            result.update(audit(cur))
            result["captured_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            result["database"] = db_name
            OUT_DIR.mkdir(parents=True, exist_ok=True)
            out = OUT_DIR / f"042_subject_link_{db_name}.json"
            out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            print(json.dumps(result, ensure_ascii=False, indent=2))
            print(f"审计输出：{out}")

            if result["classified"] != result["rows"] or result["inconsistent"]:
                print("[042 失败] 主体关联状态分类不完整")
                return 1
            print("=== 042 完成 ===")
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
        print(f"\n[042 失败] {type(exc).__name__}: {exc}")
        print("请执行 042_rollback 或用备份恢复。")
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
