"""037：公共表主体字段回填与对账。

内容：
    1. 回填 import_batch.subject_type = 'ENTERPRISE'
    2. 收紧 import_batch.subject_type 为 NOT NULL
    3. 对照迁移前指标做行数、非空数、去重数与索引/旧字段检查
    4. 输出对账报告到 state/migrations/20261203_phase2_reconcile.md

脚本可重复执行。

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

import pymysql  # noqa: E402

from app.core.config import get_env  # noqa: E402

PRE_METRICS = PROJECT_ROOT / "state" / "migrations" / "20261203_pre_metrics.json"
REPORT = PROJECT_ROOT / "state" / "migrations" / "20261203_phase2_reconcile.md"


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


def scalar(cur, sql: str, params: tuple = ()) -> int:
    cur.execute(sql, params)
    row = cur.fetchone()
    return int(list(row.values())[0] or 0)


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


def main() -> int:
    if not build_config()["password"]:
        print("缺少 MYSQL_PASSWORD，请在 .env 中配置")
        return 1
    if not PRE_METRICS.exists():
        print(f"缺少迁移前指标文件：{PRE_METRICS}")
        return 1
    pre = json.loads(PRE_METRICS.read_text(encoding="utf-8"))

    conn = pymysql.connect(**build_config(), cursorclass=pymysql.cursors.DictCursor)
    checks: list[tuple[str, bool, str]] = []
    try:
        with conn.cursor() as cur:
            print("=== 037 回填与对账开始 ===")
            cur.execute(
                "UPDATE `import_batch` SET `subject_type` = 'ENTERPRISE' "
                "WHERE `subject_type` IS NULL OR `subject_type` = ''"
            )
            print(f"  ~ 回填 import_batch.subject_type：{cur.rowcount} 行")
            null_types = scalar(
                cur, "SELECT COUNT(*) FROM `import_batch` WHERE `subject_type` IS NULL"
            )
            if null_types == 0:
                cur.execute(
                    "ALTER TABLE `import_batch` MODIFY COLUMN `subject_type` VARCHAR(16) NOT NULL "
                    "COMMENT '主体类型：ENTERPRISE/BASIC/VEHICLE'"
                )
                print("  ~ import_batch.subject_type 收紧为 NOT NULL")
            else:
                checks.append(("import_batch.subject_type 无空值", False, f"仍有 {null_types} 行为空"))
            conn.commit()

            post = {}
            for table in (
                "customer_contact",
                "call_record",
                "lead_brief",
                "agent_analysis",
                "dispatch_notice",
            ):
                post[table] = {
                    "rows": scalar(cur, f"SELECT COUNT(*) FROM `{table}`"),
                    "subject_key_non_null": scalar(
                        cur,
                        f"SELECT COUNT(*) FROM `{table}` WHERE `subject_key` IS NOT NULL AND `subject_key` <> ''",
                    ),
                    "subject_key_distinct": scalar(
                        cur,
                        f"SELECT COUNT(DISTINCT `subject_key`) FROM `{table}` WHERE `subject_key` IS NOT NULL AND `subject_key` <> ''",
                    ),
                }
            post["import_batch"] = {
                "rows": scalar(cur, "SELECT COUNT(*) FROM `import_batch`"),
                "subject_count_total": scalar(
                    cur, "SELECT COALESCE(SUM(`subject_count`), 0) FROM `import_batch`"
                ),
                "subject_type_non_null": scalar(
                    cur,
                    "SELECT COUNT(*) FROM `import_batch` WHERE `subject_type` IS NOT NULL AND `subject_type` <> ''",
                ),
            }

            for table in ("customer_contact", "call_record", "lead_brief", "agent_analysis", "dispatch_notice"):
                before = pre["tables"][table]
                after = post[table]
                checks.append(
                    (f"{table} 行数一致", after["rows"] == before["rows"], f"{before['rows']} → {after['rows']}")
                )
                checks.append(
                    (
                        f"{table} subject_key 非空数一致",
                        after["subject_key_non_null"] == before["credit_code_non_null"],
                        f"{before['credit_code_non_null']} → {after['subject_key_non_null']}",
                    )
                )
                checks.append(
                    (
                        f"{table} subject_key 去重数一致",
                        after["subject_key_distinct"] == before["credit_code_distinct"],
                        f"{before['credit_code_distinct']} → {after['subject_key_distinct']}",
                    )
                )

            before = pre["tables"]["import_batch"]
            after = post["import_batch"]
            checks.append(
                ("import_batch 行数一致", after["rows"] == before["rows"], f"{before['rows']} → {after['rows']}")
            )
            checks.append(
                (
                    "import_batch subject_count 合计一致",
                    after["subject_count_total"] == before["company_count_total"],
                    f"{before['company_count_total']} → {after['subject_count_total']}",
                )
            )
            checks.append(
                (
                    "import_batch subject_type 无空值",
                    after["subject_type_non_null"] == after["rows"],
                    f"{after['subject_type_non_null']}/{after['rows']}",
                )
            )

            dup_phone = scalar(
                cur,
                "SELECT COUNT(*) FROM ("
                "  SELECT `phone` FROM `customer_contact` GROUP BY `phone` HAVING COUNT(*) > 1"
                ") t",
            )
            checks.append(
                (
                    "customer_contact 号码跨主体无重复",
                    dup_phone == 0,
                    f"重复号码 {dup_phone} 个（迁移前 {pre['tables']['customer_contact']['phone_duplicate_across_subject']}）",
                )
            )
            dup_pair = scalar(
                cur,
                "SELECT COUNT(*) FROM ("
                "  SELECT `subject_key`, `phone` FROM `customer_contact` "
                "  GROUP BY `subject_key`, `phone` HAVING COUNT(*) > 1"
                ") t",
            )
            checks.append(("customer_contact (subject_key, phone) 唯一", dup_pair == 0, f"重复组合 {dup_pair} 个"))
            subject_name_non_null = scalar(
                cur,
                "SELECT COUNT(*) FROM `dispatch_notice` WHERE `subject_name` IS NOT NULL AND `subject_name` <> ''",
            )
            checks.append(
                (
                    "dispatch_notice.subject_name 保留原企业名",
                    subject_name_non_null == pre["tables"]["dispatch_notice"]["company_name_non_null"],
                    f"{pre['tables']['dispatch_notice']['company_name_non_null']} → {subject_name_non_null}",
                )
            )

            old_columns = {
                "customer_contact": "credit_code",
                "call_record": "credit_code",
                "lead_brief": "credit_code",
                "agent_analysis": "credit_code",
                "dispatch_notice": "credit_code",
                "import_batch": "company_count",
            }
            for table, old in old_columns.items():
                checks.append((f"{table} 旧字段 {old} 已移除", old not in columns(cur, table), ""))

            expected_indexes = {
                "customer_contact": ("uk_subject_phone", "idx_subject_key"),
                "call_record": ("idx_subject_time",),
                "lead_brief": ("idx_subject_key",),
                "agent_analysis": ("idx_subject",),
            }
            for table, names in expected_indexes.items():
                actual = indexes(cur, table)
                for name in names:
                    checks.append((f"{table} 索引 {name} 存在", name in actual, ""))
            checks.append(
                (
                    "customer_contact 旧唯一键 uk_phone 已移除",
                    "uk_phone" not in indexes(cur, "customer_contact"),
                    "",
                )
            )
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        print(f"\n[037 失败] {type(exc).__name__}: {exc}")
        return 1
    finally:
        conn.close()

    failed = [item for item in checks if not item[1]]
    lines = [
        "# 阶段二 · 036/037 迁移对账",
        "",
        f"- 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"- 迁移前指标：`{PRE_METRICS.name}`",
        f"- 检查项：{len(checks)}，通过：{len(checks) - len(failed)}，失败：{len(failed)}",
        "",
        "| 检查项 | 结果 | 数据 |",
        "|---|---|---|",
    ]
    for name, ok, detail in checks:
        lines.append(f"| {name} | {'PASS' if ok else 'FAIL'} | {detail} |")
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")

    for name, ok, detail in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name} {detail}")
    print(f"\n对账报告：{REPORT}")
    print(f"=== 037 {'完成' if not failed else '存在失败项'} ===")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
