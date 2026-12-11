"""任务名单导入核心规则单测（不依赖数据库与网络）。"""

from __future__ import annotations

import io
import unittest

from openpyxl import load_workbook

from app.services import aicc_list_import as service


class PhoneNormalizeTest(unittest.TestCase):
    def test_mobile(self) -> None:
        self.assertEqual(
            service.normalize_contact_phone("13800000000"), ("13800000000", True)
        )
        self.assertEqual(
            service.normalize_contact_phone("+86 13800000000"), ("13800000000", True)
        )
        self.assertEqual(
            service.normalize_contact_phone("+86-13800000000"),
            ("13800000000", True),
        )
        self.assertEqual(
            service.normalize_contact_phone("１３８００００００００"),
            ("13800000000", True),
        )

    def test_landline(self) -> None:
        self.assertEqual(
            service.normalize_contact_phone("057188888888"), ("057188888888", True)
        )
        self.assertEqual(
            service.normalize_contact_phone("88888888"), ("88888888", True)
        )

    def test_extension(self) -> None:
        self.assertEqual(
            service.normalize_contact_phone("13800000000-123"),
            ("13800000000-123", True),
        )
        self.assertFalse(service.normalize_contact_phone("13800000000-1234567")[1])
        self.assertFalse(service.normalize_contact_phone("13800000000-12-3")[1])

    def test_privacy_and_invalid(self) -> None:
        self.assertTrue(service.normalize_contact_phone("123456789")[1])
        self.assertFalse(service.normalize_contact_phone("abc")[1])
        self.assertFalse(service.normalize_contact_phone("")[1])

    def test_lookup_keys_fallback_for_landline_zero(self) -> None:
        self.assertEqual(
            service._lookup_keys("57188888888"),
            ["57188888888", "057188888888"],
        )
        self.assertEqual(service._lookup_keys("13800000000"), ["13800000000"])


class TemplateTest(unittest.TestCase):
    def test_template_header(self) -> None:
        workbook = load_workbook(io.BytesIO(service.template_bytes()))
        try:
            sheet = workbook.active
            self.assertEqual(sheet.title, service.SHEET_NAME)
            self.assertEqual(sheet["A1"].value, service.HEADER_PHONE)
            self.assertEqual(sheet["B1"].value, service.HEADER_NAME)
        finally:
            workbook.close()

    def test_wrong_header_rejected(self) -> None:
        with self.assertRaises(ValueError):
            service._check_header(("手机号", "姓名"))
        service._check_header(("联系电话", "客户名"))


class SubjectResolveTest(unittest.TestCase):
    def _rows(self) -> list[dict]:
        return [
            {
                "subject_key": "key-a",
                "contact_name": "张三",
                "subject_name": "A公司",
            },
            {
                "subject_key": "key-b",
                "contact_name": "李四",
                "subject_name": "B公司",
            },
        ]

    def test_unique_subject(self) -> None:
        key, outcome = service._resolve_subject(self._rows()[:1], "")
        self.assertEqual((key, outcome), ("key-a", "ok"))

    def test_name_resolves_multi_subject(self) -> None:
        key, outcome = service._resolve_subject(self._rows(), "张三")
        self.assertEqual((key, outcome), ("key-a", "ok"))
        key, outcome = service._resolve_subject(self._rows(), "B公司")
        self.assertEqual((key, outcome), ("key-b", "ok"))

    def test_ambiguous_or_unknown_name(self) -> None:
        self.assertEqual(service._resolve_subject(self._rows(), ""), (None, "multi"))
        self.assertEqual(service._resolve_subject(self._rows(), "王五"), (None, "multi"))


class BlockReasonTest(unittest.TestCase):
    def test_block_sources(self) -> None:
        rows = [
            {
                "subject_key": "key-a",
                "contact_name": "张三",
                "subject_name": "A公司",
                "block_reason": "DO_NOT_DISTURB",
            }
        ]
        self.assertEqual(
            service._block_reason("key-a", ["13800000000"], rows, set(), set()),
            "联系人禁拨（DO_NOT_DISTURB）",
        )
        self.assertEqual(
            service._block_reason("key-a", ["13800000000"], rows, {"key-a"}, set()),
            "主体黑名单",
        )
        self.assertEqual(
            service._block_reason(
                "key-a", ["13800000000"], rows, set(), {"13800000000"}
            ),
            "号码黑名单",
        )
        self.assertEqual(
            service._block_reason(
                "key-a",
                "13800000000",
                [
                    {
                        "subject_key": "key-a",
                        "contact_name": "张三",
                        "subject_name": "A公司",
                        "block_reason": "",
                    }
                ],
                set(),
                set(),
            ),
            "",
        )


if __name__ == "__main__":
    unittest.main()
