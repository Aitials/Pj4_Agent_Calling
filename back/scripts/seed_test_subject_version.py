"""阶段 1 测试主体：写入 5 条 DEMO_V1 公共档案，供阶段 2 查询验收。

不进入 sql/0*.sql，不随初始化自动执行。

用法：
    .venv\\Scripts\\python.exe scripts\\seed_test_subject_version.py
    .venv\\Scripts\\python.exe scripts\\seed_test_subject_version.py --reset
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.db.mysql import connect  # noqa: E402

VERSION = "DEMO_V1"

SUBJECTS = (
    {
        "subject_key": "77777777-7777-4777-8777-777777777777",
        "subject_name": "公共档案测试主体",
        "external_id": "DEMO-EXT-001",
        "note": "阶段 1 测试数据 01",
        "phone": "13800000001",
        "contact_name": "测试联系人",
        "fields": {
            "field_01": "公共档案测试主体",
            "field_02": "500万元人民币",
            "field_03": "示例经营范围：技术开发、技术服务",
            "field_04": "2020-01-01",
            "field_05": 120,
        },
    },
    {
        "subject_key": "77777777-7777-4777-8777-777777777778",
        "subject_name": "云启汽车服务有限公司",
        "external_id": "DEMO-EXT-002",
        "note": "阶段 1 测试数据 02",
        "phone": "13800000002",
        "contact_name": "张明",
        "fields": {
            "field_01": "云启汽车服务有限公司",
            "field_02": "300万元人民币",
            "field_03": "汽车销售、汽车维修",
            "field_04": "2021-03-15",
            "field_05": 80,
        },
    },
    {
        "subject_key": "77777777-7777-4777-8777-777777777779",
        "subject_name": "粤海物流有限公司",
        "external_id": "DEMO-EXT-003",
        "note": "阶段 1 测试数据 03",
        "phone": "13800000003",
        "contact_name": "李强",
        "fields": {
            "field_01": "粤海物流有限公司",
            "field_02": "1000万元人民币",
            "field_03": "道路货物运输",
            "field_04": "2019-11-20",
            "field_05": 260,
        },
    },
    {
        "subject_key": "77777777-7777-4777-8777-777777777780",
        "subject_name": "星辰智能科技有限公司",
        "external_id": "DEMO-EXT-004",
        "note": "阶段 1 测试数据 04",
        "phone": "13800000004",
        "contact_name": "王琳",
        "fields": {
            "field_01": "星辰智能科技有限公司",
            "field_02": "800万元人民币",
            "field_03": "软件开发、人工智能应用",
            "field_04": "2022-07-01",
            "field_05": 45,
        },
    },
    {
        "subject_key": "77777777-7777-4777-8777-777777777781",
        "subject_name": "恒信商贸有限公司",
        "external_id": "DEMO-EXT-005",
        "note": "阶段 1 测试数据 05",
        "phone": "13800000005",
        "contact_name": "赵磊",
        "fields": {
            "field_01": "恒信商贸有限公司",
            "field_02": "200万元人民币",
            "field_03": "日用百货批发零售",
            "field_04": "2023-01-10",
            "field_05": 12,
        },
    },
)


def reset() -> None:
    keys = [(item["subject_key"],) for item in SUBJECTS]
    conn = connect()
    try:
        with conn.cursor() as cur:
            for table in ("subject_profile_data", "customer_contact", "subject"):
                cur.executemany(
                    f"DELETE FROM `{table}` WHERE `subject_key` = %s",
                    keys,
                )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def seed() -> None:
    conn = connect()
    try:
        with conn.cursor() as cur:
            for item in SUBJECTS:
                cur.execute(
                    "INSERT INTO `subject` "
                    "(`subject_key`, `version`, `subject_name`, `external_id`, `note`) "
                    "VALUES (%s, %s, %s, %s, %s) "
                    "ON DUPLICATE KEY UPDATE "
                    "`version` = VALUES(`version`), "
                    "`subject_name` = VALUES(`subject_name`), "
                    "`external_id` = VALUES(`external_id`), "
                    "`note` = VALUES(`note`), "
                    "`updated_at` = CURRENT_TIMESTAMP",
                    (
                        item["subject_key"],
                        VERSION,
                        item["subject_name"],
                        item["external_id"],
                        item["note"],
                    ),
                )

                cur.execute(
                    "INSERT INTO `subject_profile_data` (`subject_key`, `custom_fields`) "
                    "VALUES (%s, %s) "
                    "ON DUPLICATE KEY UPDATE "
                    "`custom_fields` = VALUES(`custom_fields`), "
                    "`updated_at` = CURRENT_TIMESTAMP",
                    (
                        item["subject_key"],
                        json.dumps(item["fields"], ensure_ascii=False),
                    ),
                )

                cur.execute(
                    "INSERT INTO `customer_contact` "
                    "(`subject_key`, `phone`, `phone_type`, `phone_source`, "
                    " `contact_name`, `is_primary`, `source_channel`) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s) "
                    "ON DUPLICATE KEY UPDATE "
                    "`phone_type` = VALUES(`phone_type`), "
                    "`phone_source` = VALUES(`phone_source`), "
                    "`contact_name` = VALUES(`contact_name`), "
                    "`is_primary` = VALUES(`is_primary`), "
                    "`source_channel` = VALUES(`source_channel`), "
                    "`updated_at` = CURRENT_TIMESTAMP",
                    (
                        item["subject_key"],
                        item["phone"],
                        "MOBILE",
                        "MANUAL",
                        item["contact_name"],
                        1,
                        "MANUAL",
                    ),
                )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="写入 5 条 DEMO_V1 测试主体")
    parser.add_argument("--reset", action="store_true", help="先删除全部测试主体再写入")
    args = parser.parse_args()

    if args.reset:
        reset()
        print(f"  - 已清理 {len(SUBJECTS)} 条测试主体")

    seed()
    print(f"  + 已写入 {len(SUBJECTS)} 条测试主体（{VERSION}）：")
    for item in SUBJECTS:
        print(f"    - {item['subject_name']} | {item['phone']} | {item['subject_key']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
