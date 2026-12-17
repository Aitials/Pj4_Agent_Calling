"""导入服务单元测试：映射、类型转换、校验统计、批次状态。"""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

from app.services import excel_import

HEADERS = ["信用代码", "企业名称", "手机号", "注册资本"]
DEFINITIONS = [
    {
        "field_key": "field_01",
        "field_name": "注册资本",
        "data_type": "STRING",
        "is_enabled": 1,
    }
]
MAPPING = {
    "header_row": 1,
    "external_id": 0,
    "subject_name": 1,
    "phone_primary": 2,
    "phone_extra": None,
    "custom_fields": {"field_01": 3},
    "empty_tokens": ["-", ""],
}


class MappingTest(unittest.TestCase):
    def test_suggest_mapping_by_header(self) -> None:
        with mock.patch.object(
            excel_import.subject_repo, "get_field_definitions", return_value=DEFINITIONS
        ):
            mapping = excel_import._suggest_mapping("DEMO_V1", HEADERS)
        self.assertEqual(mapping["external_id"], 0)
        self.assertEqual(mapping["subject_name"], 1)
        self.assertEqual(mapping["phone_primary"], 2)
        self.assertEqual(mapping["custom_fields"], {"field_01": 3})

    def test_normalize_requires_key_columns(self) -> None:
        with mock.patch.object(
            excel_import.subject_repo, "get_field_definitions", return_value=DEFINITIONS
        ):
            with self.assertRaises(ValueError):
                excel_import.normalize_mapping(
                    "DEMO_V1", {"subject_name": 1, "phone_primary": 2}
                )

    def test_normalize_rejects_unknown_field(self) -> None:
        with mock.patch.object(
            excel_import.subject_repo, "get_field_definitions", return_value=DEFINITIONS
        ):
            with self.assertRaises(ValueError):
                excel_import.normalize_mapping(
                    "DEMO_V1",
                    {**MAPPING, "custom_fields": {"field_99": 3}},
                )


class ConvertTest(unittest.TestCase):
    def test_convert_values(self) -> None:
        self.assertEqual(excel_import._convert_value("INTEGER", "1,200"), 1200)
        self.assertEqual(excel_import._convert_value("DECIMAL", "3.5"), 3.5)
        self.assertEqual(excel_import._convert_value("DATE", "2024/05/06"), "2024-05-06")
        self.assertIs(excel_import._convert_value("BOOLEAN", "是"), True)
        with self.assertRaises(ValueError):
            excel_import._convert_value("INTEGER", "abc")

    def test_split_phones(self) -> None:
        self.assertEqual(
            excel_import._split_phones("13800000001,13800000002；13800000003"),
            ["13800000001", "13800000002", "13800000003"],
        )


class EvaluateTest(unittest.TestCase):
    def test_counts_conflict_duplicate_invalid_blacklist(self) -> None:
        rows = [
            ["A1", "甲公司", "13800000001", "100万"],
            ["", "乙公司", "13800000002", ""],
            ["A1", "甲公司", "13800000003", ""],
            ["A3", "丙公司", "13800000004", ""],
            ["A4", "丁公司", "13800000005", ""],
        ]
        with mock.patch.object(
            excel_import, "_path_by_token", return_value=Path("demo.xlsx")
        ), mock.patch.object(
            excel_import, "_read_sheet", return_value=(HEADERS, rows)
        ), mock.patch.object(
            excel_import.subject_repo,
            "get_field_definitions",
            return_value=DEFINITIONS,
        ), mock.patch.object(
            excel_import.import_repo,
            "fetch_subject_keys",
            return_value={"A1": "key-1"},
        ), mock.patch.object(
            excel_import.import_repo,
            "load_phone_owners",
            return_value={"13800000001": ["key-1"], "13800000004": ["key-other"]},
        ), mock.patch.object(
            excel_import.import_repo,
            "load_blocked_phones",
            return_value={"13800000005"},
        ):
            result = excel_import.evaluate("DEMO_V1", "a" * 32, MAPPING)

        self.assertEqual(result["total_rows"], 5)
        self.assertEqual(len(result["valid_rows"]), 2)
        self.assertEqual(result["invalid_count"], 1)
        self.assertEqual(result["duplicated_count"], 1)
        self.assertEqual(result["conflict_count"], 1)
        self.assertEqual(result["blacklist_count"], 1)
        self.assertEqual(result["sample"][0]["external_id"], "A1")

    def test_multi_phone_columns_and_landline_ignored(self) -> None:
        headers = ["信用代码", "企业名称", "有效手机号", "更多电话"]
        mapping = {
            "header_row": 1,
            "external_id": 0,
            "subject_name": 1,
            "phone_primary": 2,
            "phone_extra": 3,
            "custom_fields": {},
            "empty_tokens": ["-", ""],
        }
        rows = [
            ["B1", "甲公司", "13800000001;13900000002", "13900000002;13700000003;0668-1234567"],
            ["B2", "乙公司", "-", "13600000004;06681234567"],
            ["B3", "丙公司", "-", "0668-1234567"],
            ["B4", "丁公司", "0668-7654321", "13500000005"],
        ]
        with mock.patch.object(
            excel_import, "_path_by_token", return_value=Path("demo.xlsx")
        ), mock.patch.object(
            excel_import, "_read_sheet", return_value=(headers, rows)
        ), mock.patch.object(
            excel_import.subject_repo, "get_field_definitions", return_value=[]
        ), mock.patch.object(
            excel_import.import_repo, "fetch_subject_keys", return_value={}
        ), mock.patch.object(
            excel_import.import_repo, "load_phone_owners", return_value={}
        ), mock.patch.object(
            excel_import.import_repo, "load_blocked_phones", return_value=set()
        ):
            result = excel_import.evaluate("DEMO_V1", "a" * 32, mapping)

        valid = {row["external_id"]: row["phones"] for row in result["valid_rows"]}
        self.assertEqual(
            [phone["phone"] for phone in valid["B1"]],
            ["13800000001", "13900000002", "13700000003"],
        )
        self.assertEqual(
            [phone["phone"] for phone in valid["B2"]], ["13600000004"]
        )
        self.assertEqual(
            [phone["phone"] for phone in valid["B4"]], ["13500000005"]
        )
        self.assertTrue(valid["B1"][0]["is_primary"])
        self.assertFalse(valid["B1"][1]["is_primary"])
        self.assertTrue(valid["B2"][0]["is_primary"])
        self.assertNotIn("B3", valid)
        self.assertEqual(result["invalid_count"], 1)


class ExecuteTest(unittest.TestCase):
    def test_partial_status_and_lock_release(self) -> None:
        result = {
            "total_rows": 3,
            "valid_rows": [{"external_id": "A1"}, {"external_id": "A2"}],
            "sample": [],
            "invalid_count": 1,
            "duplicated_count": 0,
            "conflict_count": 0,
            "blacklist_count": 0,
            "errors": [{"row": 3, "reason": "缺少外部标识"}],
        }
        with mock.patch.object(
            excel_import, "evaluate", return_value=result
        ), mock.patch.object(
            excel_import.import_repo, "get_batch", return_value={"batch_no": "IMP-1"}
        ), mock.patch.object(
            excel_import.import_repo, "write_rows", return_value=2
        ), mock.patch.object(
            excel_import.import_repo, "update_batch"
        ) as update, mock.patch.object(
            excel_import, "_write_errors", return_value=None
        ), mock.patch.object(
            excel_import, "_path_by_token_silent"
        ):
            excel_import.execute_import(
                1, "DEMO_V1", "a" * 32, MAPPING, "demo.xlsx", None
            )
        self.assertEqual(update.call_args.kwargs["status"], "PARTIAL")
        self.assertEqual(update.call_args.kwargs["subject_count"], 2)
        self.assertEqual(excel_import.get_running_batch(), None)
        # 锁已释放：第二次执行不应被直接判定为失败
        with mock.patch.object(
            excel_import, "evaluate", return_value=result
        ), mock.patch.object(
            excel_import.import_repo, "get_batch", return_value={"batch_no": "IMP-1"}
        ), mock.patch.object(
            excel_import.import_repo, "write_rows", return_value=2
        ), mock.patch.object(
            excel_import.import_repo, "update_batch"
        ), mock.patch.object(
            excel_import, "_write_errors", return_value=None
        ), mock.patch.object(
            excel_import, "_path_by_token_silent"
        ):
            excel_import.execute_import(
                2, "DEMO_V1", "a" * 32, MAPPING, "demo.xlsx", None
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
