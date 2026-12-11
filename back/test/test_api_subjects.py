"""客户档案 API 路由测试：只验证路由契约，不连数据库。"""

from __future__ import annotations

import unittest
from unittest import mock

from fastapi.testclient import TestClient

from app.api.server import app
from app.repositories import analysis_repo, call_record_repo
from app.services import profile_service

SUBJECT_KEY = "77777777-7777-4777-8777-777777777777"


class SubjectApiTest(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_list_subjects_passes_query(self) -> None:
        payload = {
            "items": [{"subject_key": SUBJECT_KEY, "subject_name": "测试主体"}],
            "total": 1,
            "page": 2,
            "size": 10,
        }
        with mock.patch.object(
            profile_service, "search_subjects_page", return_value=payload
        ) as search:
            response = self.client.get(
                "/api/subjects",
                params={"keyword": "测试", "page": 2, "size": 10, "version": "demo_v1"},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 1)
        search.assert_called_once_with(
            keyword="测试",
            page=2,
            size=10,
            version="demo_v1",
            filters={
                "last_intent_level": "",
                "best_intent_level": "",
                "blacklist": "",
                "call_times_min": None,
                "call_times_max": None,
                "last_call_start": "",
                "last_call_end": "",
                "created_start": "",
                "created_end": "",
            },
        )

    def test_list_subjects_passes_fixed_filters(self) -> None:
        payload = {"items": [], "total": 0, "page": 1, "size": 20}
        with mock.patch.object(
            profile_service, "search_subjects_page", return_value=payload
        ) as search:
            response = self.client.get(
                "/api/subjects",
                params={
                    "last_intent_level": "HIGH",
                    "best_intent_level": "__UNRATED__",
                    "blacklist": "1",
                    "call_times_min": 2,
                    "call_times_max": 10,
                    "last_call_start": "2026-01-01",
                    "last_call_end": "2026-12-31",
                    "created_start": "2026-01-01",
                    "created_end": "2026-12-31",
                },
            )
        self.assertEqual(response.status_code, 200)
        filters = search.call_args.kwargs["filters"]
        self.assertEqual(filters["last_intent_level"], "HIGH")
        self.assertEqual(filters["best_intent_level"], "__UNRATED__")
        self.assertEqual(filters["blacklist"], "1")
        self.assertEqual(filters["call_times_min"], 2)
        self.assertEqual(filters["call_times_max"], 10)
        self.assertEqual(filters["last_call_start"], "2026-01-01")
        self.assertEqual(filters["created_end"], "2026-12-31")

    def test_detail_found(self) -> None:
        detail = {
            "subject": {"subject_key": SUBJECT_KEY, "subject_name": "测试主体"},
            "profile_attributes": [],
            "contacts": [],
            "call_statistics": {"call_times": 0},
        }
        with mock.patch.object(
            profile_service, "build_detail", return_value=detail
        ) as build:
            response = self.client.get(f"/api/subjects/{SUBJECT_KEY}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["subject"]["subject_key"], SUBJECT_KEY)
        build.assert_called_once_with(SUBJECT_KEY)

    def test_detail_not_found(self) -> None:
        with mock.patch.object(profile_service, "build_detail", return_value=None):
            response = self.client.get(f"/api/subjects/{SUBJECT_KEY}")
        self.assertEqual(response.status_code, 404)

    def test_calls_returns_page(self) -> None:
        payload = {"items": [], "total": 0, "page": 1, "size": 20}
        with mock.patch.object(
            profile_service, "get_subject_name", return_value="测试主体"
        ), mock.patch.object(
            call_record_repo, "list_subject_calls", return_value=payload
        ) as calls:
            response = self.client.get(f"/api/subjects/{SUBJECT_KEY}/calls")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 0)
        calls.assert_called_once_with(SUBJECT_KEY, page=1, size=20)

    def test_calls_subject_missing(self) -> None:
        with mock.patch.object(
            profile_service, "get_subject_name", return_value=None
        ), mock.patch.object(call_record_repo, "list_subject_calls") as calls:
            response = self.client.get(f"/api/subjects/{SUBJECT_KEY}/calls")
        self.assertEqual(response.status_code, 404)
        calls.assert_not_called()

    def test_analyses_forward_latest_only(self) -> None:
        payload = {"items": [], "total": 0, "page": 1, "size": 20}
        with mock.patch.object(
            profile_service, "get_subject_name", return_value="测试主体"
        ), mock.patch.object(
            analysis_repo, "list_by_subject", return_value=payload
        ) as analyses:
            response = self.client.get(
                f"/api/subjects/{SUBJECT_KEY}/analyses", params={"latest_only": 1}
            )
        self.assertEqual(response.status_code, 200)
        analyses.assert_called_once_with(
            SUBJECT_KEY, page=1, size=20, latest_only=True
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
