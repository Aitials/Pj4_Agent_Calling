"""阶段三单元测试：适配器契约、主体关联解析、黑名单与主体 ID 传递。"""

from __future__ import annotations

import os
import unittest
from unittest import mock

from app.core.ids import is_subject_key
from app.profiles.base import SubjectAdapter, SubjectDraft
from app.profiles.registry import get_adapter, validate_profile_type
from app.services import subject_link, subject_propagation


class AdapterContractTest(unittest.TestCase):
    def test_core_none_adapter_registered(self) -> None:
        with mock.patch.dict(os.environ, {"PROFILE_TYPE": "NONE"}):
            adapter = get_adapter()
        self.assertIsInstance(adapter, SubjectAdapter)
        self.assertEqual(adapter.subject_type, "NONE")
        self.assertIs(get_adapter("NONE"), adapter)

    def test_basic_adapter_registered(self) -> None:
        with mock.patch.dict(os.environ, {"PROFILE_TYPE": "BASIC"}):
            adapter = get_adapter()
        self.assertIsInstance(adapter, SubjectAdapter)
        self.assertEqual(adapter.subject_type, "BASIC")
        self.assertIs(get_adapter("BASIC"), adapter)

    def test_unknown_subject_type_rejected(self) -> None:
        with self.assertRaises(ValueError):
            get_adapter("VEHICLE")

    def test_unknown_profile_type_rejected_at_startup(self) -> None:
        with mock.patch.dict(os.environ, {"PROFILE_TYPE": "VEHICLE"}):
            with self.assertRaises(ValueError):
                validate_profile_type()
            with self.assertRaises(ValueError):
                get_adapter()

    def test_empty_profile_type_defaults_to_basic(self) -> None:
        with mock.patch.dict(os.environ, {"PROFILE_TYPE": ""}):
            self.assertEqual(validate_profile_type(), "BASIC")

    def test_none_adapter_is_safe_noop(self) -> None:
        adapter = get_adapter("NONE")
        self.assertIsNone(adapter.get_subject("any"))
        self.assertIsNone(adapter.get_subject_name("any"))
        self.assertEqual(adapter.search_subjects("any"), [])
        self.assertEqual(adapter.analyze_context("any"), {})
        self.assertIsNone(adapter.refresh_aggregates("any"))
        self.assertFalse(adapter.is_subject_blocked("any"))

    def test_interface_methods_exist(self) -> None:
        adapter = get_adapter("BASIC")
        for name in (
            "get_subject",
            "get_subject_name",
            "search_subjects",
            "create_subject",
            "update_subject",
            "import_subjects",
            "analyze_context",
            "refresh_aggregates",
            "is_subject_blocked",
        ):
            self.assertTrue(hasattr(adapter, name), f"适配器缺少 {name}")

    def test_subject_draft_keeps_industry_fields(self) -> None:
        draft = SubjectDraft(
            subject_type="BASIC",
            subject_name="测试主体",
            external_id="EXT-TEST",
            fields={"industry": "软件", "region": "杭州"},
        )
        self.assertEqual(draft.fields["industry"], "软件")


class SubjectLinkTest(unittest.TestCase):
    def test_explicit_subject_key_wins(self) -> None:
        key = "11111111-1111-4111-8111-111111111111"
        with mock.patch.object(
            subject_link.job_subject_repo, "find_subject_key", return_value="other"
        ):
            result = subject_link.resolve({"subject_key": key}, "13800000000", "job-1")
        self.assertEqual(result, (key, subject_link.LINKED, "回调携带主体 ID"))

    def test_invalid_explicit_id_falls_back(self) -> None:
        key = "22222222-2222-4222-8222-222222222222"
        with mock.patch.object(
            subject_link.job_subject_repo, "find_subject_key", return_value=key
        ), mock.patch.object(
            subject_link.call_record_repo,
            "find_subject_keys_by_phone",
            return_value=[key],
        ):
            result = subject_link.resolve(
                {"subject_key": "91330100MA2TEST"}, "13800000000", "job-1"
            )
        self.assertEqual(result[0], key)
        self.assertEqual(result[1], subject_link.LINKED)
        self.assertEqual(result[2], "本地任务映射")

    def test_single_phone_match_links(self) -> None:
        key = "33333333-3333-4333-8333-333333333333"
        with mock.patch.object(
            subject_link.job_subject_repo, "find_subject_key", return_value=None
        ), mock.patch.object(
            subject_link.call_record_repo,
            "find_subject_keys_by_phone",
            return_value=[key],
        ):
            result = subject_link.resolve({}, "13800000000")
        self.assertEqual(result, (key, subject_link.LINKED, "号码唯一匹配"))

    def test_multiple_phone_matches_pending(self) -> None:
        keys = [
            "44444444-4444-4444-8444-444444444444",
            "55555555-5555-4555-8555-555555555555",
        ]
        with mock.patch.object(
            subject_link.job_subject_repo, "find_subject_key", return_value=None
        ), mock.patch.object(
            subject_link.call_record_repo,
            "find_subject_keys_by_phone",
            return_value=keys,
        ):
            result = subject_link.resolve({}, "13800000000")
        self.assertIsNone(result[0], "多主体时不能随机选一个")
        self.assertEqual(result[1], subject_link.PENDING)
        self.assertIn("2 个主体", result[2] or "")

    def test_no_match_unlinked(self) -> None:
        with mock.patch.object(
            subject_link.job_subject_repo, "find_subject_key", return_value=None
        ), mock.patch.object(
            subject_link.call_record_repo,
            "find_subject_keys_by_phone",
            return_value=[],
        ):
            result = subject_link.resolve({}, "13800000000")
        self.assertEqual(result, (None, subject_link.UNLINKED, "未匹配到主体"))

    def test_status_for_record_defaults(self) -> None:
        self.assertEqual(
            subject_link.status_for_record({"subject_key": "k"})[0],
            subject_link.LINKED,
        )
        self.assertEqual(
            subject_link.status_for_record({})[0], subject_link.UNLINKED
        )
        self.assertEqual(
            subject_link.status_for_record({"subject_link_status": "PENDING"})[0],
            subject_link.PENDING,
        )


class SubjectPropagationTest(unittest.TestCase):
    def test_import_properties_contains_subject_key(self) -> None:
        key = "66666666-6666-4666-8666-666666666666"
        props = subject_propagation.import_properties(key, {"local_job_no": "JOB-1"})
        self.assertEqual(props["subject_key"], key)
        self.assertEqual(props["local_job_no"], "JOB-1")
        self.assertTrue(is_subject_key(props["subject_key"]))

    def test_empty_subject_key_rejected(self) -> None:
        with self.assertRaises(ValueError):
            subject_propagation.import_properties("")


if __name__ == "__main__":
    unittest.main(verbosity=2)
