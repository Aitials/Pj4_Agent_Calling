"""公共档案服务测试：版本解析、NONE 降级、动态字段组装（不写数据库）。"""

from __future__ import annotations

import unittest
from unittest import mock

from app.profiles.registry import register_adapter
from app.profiles.versions.demo_v1.adapter import DemoV1Adapter
from app.services import profile_context, profile_service

SUBJECT_KEY = "77777777-7777-4777-8777-777777777777"


def _subject_row() -> dict:
    return {
        "subject_key": SUBJECT_KEY,
        "version": "DEMO_V1",
        "subject_name": "公共档案测试主体",
        "external_id": "DEMO-EXT-001",
        "note": "阶段 1 测试数据",
        "call_times": 2,
        "last_call_at": None,
        "best_intent_level": "HIGH",
        "last_intent_level": "MEDIUM",
        "contacts": [{"phone": "13800000001", "is_primary": 1}],
    }


class ProfileServiceTest(unittest.TestCase):
    def setUp(self) -> None:
        register_adapter(DemoV1Adapter())

    def test_resolve_version_explicit(self) -> None:
        self.assertEqual(profile_service.resolve_version("any", "demo_v1"), "DEMO_V1")

    def test_resolve_version_from_subject(self) -> None:
        with mock.patch.object(
            profile_service.subject_repo, "get_version", return_value="DEMO_V1"
        ):
            self.assertEqual(profile_service.resolve_version("any"), "DEMO_V1")

    def test_resolve_version_falls_back_to_config(self) -> None:
        with mock.patch.object(
            profile_service.subject_repo, "get_version", return_value=None
        ), mock.patch.object(
            profile_service, "current_version", return_value="NONE"
        ):
            self.assertEqual(profile_service.resolve_version("any"), "NONE")

    def test_analyze_context_none_adapter_returns_empty(self) -> None:
        with mock.patch.object(
            profile_service, "resolve_version", return_value="NONE"
        ):
            self.assertEqual(profile_service.analyze_context("any"), {})

    def test_get_profile_none_adapter_returns_none(self) -> None:
        with mock.patch.object(
            profile_service, "resolve_version", return_value="NONE"
        ):
            self.assertIsNone(profile_service.get_profile("any"))

    def test_analyze_context_builds_dynamic_attributes(self) -> None:
        definitions = [
            {
                "version": "DEMO_V1",
                "field_key": "field_01",
                "field_name": "示例名称",
                "data_type": "STRING",
                "description": "测试字段",
                "agent_visible": 1,
                "is_searchable": 0,
                "is_enabled": 1,
                "sort_order": 1,
            },
            {
                "version": "DEMO_V1",
                "field_key": "field_05",
                "field_name": "员工人数",
                "data_type": "INTEGER",
                "description": "测试字段",
                "agent_visible": 1,
                "is_searchable": 0,
                "is_enabled": 1,
                "sort_order": 5,
            },
        ]
        with mock.patch.object(
            profile_service, "resolve_version", return_value="DEMO_V1"
        ), mock.patch.object(
            profile_context.subject_repo, "get_subject", return_value=_subject_row()
        ), mock.patch.object(
            profile_context.subject_repo,
            "get_profile_data",
            return_value={"field_01": "公共档案测试主体", "field_05": 120},
        ), mock.patch.object(
            profile_context.subject_repo,
            "get_field_definitions",
            return_value=definitions,
        ), mock.patch.object(
            profile_service.blocklist,
            "annotate_rows",
            side_effect=lambda rows: rows,
        ):
            context = profile_service.analyze_context(SUBJECT_KEY)

        self.assertEqual(context["subject"]["version"], "DEMO_V1")
        self.assertEqual(len(context["profile_attributes"]), 2)
        self.assertEqual(context["profile_attributes"][1]["value"], 120)
        self.assertEqual(context["call_statistics"]["call_times"], 2)

    def test_search_without_version_uses_common_repo(self) -> None:
        row = {
            "subject_key": SUBJECT_KEY,
            "version": "DEMO_V1",
            "subject_name": "公共档案测试主体",
            "contacts": [],
        }
        with mock.patch.object(
            profile_service.subject_repo, "search_subjects", return_value=[row]
        ), mock.patch.object(
            profile_service.blocklist, "annotate_rows", side_effect=lambda rows: rows
        ):
            rows = profile_service.search_subjects("公共档案")
        self.assertEqual(rows[0]["version"], "DEMO_V1")


if __name__ == "__main__":
    unittest.main(verbosity=2)
