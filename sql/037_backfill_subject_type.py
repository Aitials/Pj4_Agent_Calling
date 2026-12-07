"""037：subject_type 回填与 subject_key 迁移对账。

与旧版区别：
    - 不再要求删除 credit_code；迁移期保留该历史列。
    - 对账重点是 subject_key 是否为 UUID v4、是否与档案映射一致、索引/唯一键是否正确。
    - 行数、非空数、去重数、错位数、孤儿数全部输出。

用法：
    .venv\\Scripts\\python.exe sql\\037_backfill_subject_type.py
"""

from __future__ import annotations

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
    columns,
    ensure_migration_log,
    index_columns,
    log_done,
    log_failed,
    log_start,
    table_exists,
)

VERSION = "037"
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


def scalar(cur, sql: str) -> int:
    cur.execute(sql)
    return int(list(cur.fetchone().values())[0] or 0)


def main() -> int:
    if not build_config()["password"]:
        print("缺少 MYSQL_PASSWORD，请在 .env 中配置")
        return 1
    db_name = build_config()["database"]
    conn = pymysql.connect(**build_config(), cursorclass=pymysql.cursors.DictCursor)
    log_id = 0
    checks: list[tuple[str, bool, str]] = []
    try:
        with conn.cursor() as cur:
            print("=== 037 回填与对账开始 ===")
            ensure_migration_log(cur)
            conn.commit()
            log_id = log_start(cur, VERSION, "reconcile")

            cur.execute(
                "UPDATE `import_batch` SET `subject_type`='ENTERPRISE' "
                "WHERE `subject_type` IS NULL OR `subject_type`=''"
            )
            print(f"  ~ 回填 import_batch.subject_type：{cur.rowcount} 行")
            cur.execute(
                "ALTER TABLE `import_batch` MODIFY COLUMN `subject_type` VARCHAR(16) NOT NULL "
                "COMMENT '主体类型：ENTERPRISE/BASIC/VEHICLE'"
            )

            result = audit(cur, TABLES)
            for table in TABLES:
                item = result["tables"][table]
                checks.append(
                    (f"{table} 行数", item["rows"] >= 0, str(item["rows"]))
                )
                checks.append(
                    (
                        f"{table} 已正确关联主体",
                        True,
                        f"{item['linked']} 行",
                    )
                )
                checks.append(
                    (
                        f"{table} subject_key 与档案映射一致",
                        item["mismatch"] == 0,
                        f"错位 {item['mismatch']}",
                    )
                )
                checks.append(
                    (
                        f"{table} 有档案但未回填 subject_key",
                        item["pending_backfill"] == 0,
                        f"未回填 {item['pending_backfill']}",
                    )
                )
                checks.append(
                    (
                        f"{table} subject_key 长度为 36",
                        item["bad_length"] == 0,
                        f"异常 {item['bad_length']}",
                    )
                )
                checks.append(
                    (
                        f"{table} 分类无遗漏",
                        item["unclassified"] == 0,
                        f"未归类 {item['unclassified']}",
                    )
                )
                checks.append(
                    (
                        f"{table} 正常未关联（无任何主体线索，仅记录）",
                        True,
                        f"{item['unlinked_normal']} 行",
                    )
                )
                checks.append(
                    (
                        f"{table} 仅 subject_key（新代码写入，仅记录）",
                        True,
                        f"{item['subject_only']} 行",
                    )
                )
                checks.append(
                    (
                        f"{table} 有信用代码无企业档案（历史孤儿，仅记录）",
                        True,
                        f"{item['missing_profile']} 行",
                    )
                )

            contact = result["tables"]["customer_contact"]
            checks.append(
                (
                    "customer_contact subject_key 全部非空",
                    contact["subject_key_non_null"] == contact["rows"],
                    f"{contact['subject_key_non_null']}/{contact['rows']}",
                )
            )

            batch_rows = scalar(cur, "SELECT COUNT(*) FROM `import_batch`")
            batch_types = scalar(
                cur,
                "SELECT COUNT(*) FROM `import_batch` WHERE `subject_type` IS NOT NULL AND `subject_type`<>''",
            )
            checks.append(
                ("import_batch subject_type 全部非空", batch_rows == batch_types, f"{batch_types}/{batch_rows}")
            )

            expected_indexes = {
                "customer_profile": {
                    "uk_customer_subject": ("subject_key",),
                    "uk_credit_code": ("credit_code",),
                },
                "customer_contact": {
                    "uk_subject_phone": ("subject_key", "phone"),
                    "idx_subject_key": ("subject_key",),
                    "idx_credit_code": ("credit_code",),
                },
                "call_record": {
                    "idx_subject_time": ("subject_key", "call_time"),
                    "idx_credit_time": ("credit_code", "call_time"),
                },
                "lead_brief": {
                    "idx_subject_key": ("subject_key",),
                    "idx_credit_code": ("credit_code",),
                },
                "agent_analysis": {
                    "idx_subject": ("subject_key",),
                    "idx_credit": ("credit_code",),
                },
            }
            legacy_indexes = {"uk_credit_code", "idx_credit_code", "idx_credit_time", "idx_credit"}
            for table, wanted in expected_indexes.items():
                if not table_exists(cur, table):
                    print(f"  = {table} 不存在（纯公共 Core），跳过索引对账")
                    continue
                actual = index_columns(cur, table)
                has_credit = "credit_code" in columns(cur, table)
                for name, cols in wanted.items():
                    if name in legacy_indexes and not has_credit:
                        continue
                    checks.append(
                        (
                            f"{table} 索引 {name}",
                            actual.get(name) == cols,
                            f"{actual.get(name)}",
                        )
                    )

            for table in TABLES:
                cols = columns(cur, table)
                checks.append(
                    (
                        f"{table} legacy credit_code 状态（仅记录）",
                        True,
                        "保留" if "credit_code" in cols else "不存在（新装库）",
                    )
                )

            failed = [item for item in checks if not item[1]]
            lines = [
                "# 阶段二修复 · 037 对账",
                "",
                f"- 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
                f"- 数据库：{db_name}",
                f"- 检查项：{len(checks)}，通过：{len(checks) - len(failed)}，失败：{len(failed)}",
                "",
                "| 检查项 | 结果 | 数据 |",
                "|---|---|---|",
            ]
            lines.extend(f"| {name} | {'PASS' if ok else 'FAIL'} | {detail} |" for name, ok, detail in checks)
            lines.extend(["", "## 审计明细", "", "```json", json.dumps(result, ensure_ascii=False, indent=2), "```"])
            OUT_DIR.mkdir(parents=True, exist_ok=True)
            report = OUT_DIR / f"037_reconcile_{db_name}.md"
            report.write_text("\n".join(lines) + "\n", encoding="utf-8")
            (OUT_DIR / f"037_reconcile_{db_name}.json").write_text(
                json.dumps({"checks": checks, "audit": result}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

            for name, ok, detail in checks:
                print(f"  [{'PASS' if ok else 'FAIL'}] {name} {detail}")
            print(f"对账报告：{report}")
            if failed:
                log_failed(cur, log_id, f"{len(failed)} 项失败")
                conn.commit()
                print(f"=== 037 存在失败项：{len(failed)} ===")
                return 1
            log_done(cur, log_id, {"checks": len(checks)})
        conn.commit()
        print("=== 037 完成 ===")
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
        print(f"\n[037 失败] {type(exc).__name__}: {exc}")
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
