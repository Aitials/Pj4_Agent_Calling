"""联系历史接口测试：列表、详情与 AI 报告契约，不连数据库。"""

from __future__ import annotations

import unittest
from unittest import mock

from fastapi.testclient import TestClient

from app.api.server import app
from app.repositories import analysis_repo, call_record_repo

RECORD_ROW = {
    "record_id": "DEMO-CALL-0001",
    "customer_name": "张先生",
    "customer_phone": "13700000001",
    "local_job_no": "DEMO-JOB-01",
    "call_status": "ANSWERED",
    "call_time": "2026-12-09T10:15:00",
    "duration": 186,
    "has_analysis": 1,
}

REPORT_ROW = {
    "id": 1,
    "record_id": "DEMO-CALL-0001",
    "version": 2,
    "intent_level": "HIGH",
    "reason": "客户主动询问价格",
    "customer_needs": ["采购设备"],
}


class CallHistoryApiTest(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_list_passes_filters(self) -> None:
        payload = {"items": [RECORD_ROW], "total": 1, "page": 2, "size": 10}
        with mock.patch.object(
            call_record_repo, "search_call_records", return_value=payload
        ) as search:
            response = self.client.get(
                "/api/call-history",
                params={
                    "record_id": "DEMO-CALL-0001",
                    "phone": "13700000001",
                    "call_status": "ANSWERED",
                    "start_time": "2026-12-01",
                    "end_time": "2026-12-10",
                    "min_duration": 10,
                    "page": 2,
                    "size": 10,
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 1)
        kwargs = search.call_args.kwargs
        self.assertEqual(kwargs["record_id"], "DEMO-CALL-0001")
        self.assertEqual(kwargs["call_status"], "ANSWERED")
        self.assertEqual(kwargs["min_duration"], 10)
        self.assertEqual(kwargs["page"], 2)

    def test_detail_found(self) -> None:
        with mock.patch.object(
            call_record_repo,
            "get_call_record_detail",
            return_value={"record_id": "DEMO-CALL-0001", "asr_transcript": "[客户] 你好"},
        ):
            response = self.client.get("/api/call-history/DEMO-CALL-0001")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["record_id"], "DEMO-CALL-0001")

    def test_detail_not_found(self) -> None:
        with mock.patch.object(
            call_record_repo, "get_call_record_detail", return_value=None
        ):
            response = self.client.get("/api/call-history/NOT-EXIST")
        self.assertEqual(response.status_code, 404)

    def test_ai_report_with_versions(self) -> None:
        versions = [
            {"version": 2, "analyzed_at": "2026-12-09T11:00:00"},
            {"version": 1, "analyzed_at": "2026-12-09T10:30:00"},
        ]
        with mock.patch.object(
            analysis_repo, "list_versions", return_value=versions
        ), mock.patch.object(
            analysis_repo, "get_report", return_value=REPORT_ROW
        ) as get_report:
            response = self.client.get("/api/call-history/DEMO-CALL-0001/ai-report")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["current"]["version"], 2)
        self.assertEqual(len(response.json()["versions"]), 2)
        get_report.assert_called_once_with("DEMO-CALL-0001", 2)

    def test_ai_report_specific_version(self) -> None:
        versions = [{"version": 2, "analyzed_at": None}]
        with mock.patch.object(
            analysis_repo, "list_versions", return_value=versions
        ), mock.patch.object(
            analysis_repo, "get_report", return_value=REPORT_ROW
        ) as get_report:
            response = self.client.get(
                "/api/call-history/DEMO-CALL-0001/ai-report", params={"version": 1}
            )
        self.assertEqual(response.status_code, 200)
        get_report.assert_called_once_with("DEMO-CALL-0001", 1)

    def test_ai_report_empty(self) -> None:
        with mock.patch.object(analysis_repo, "list_versions", return_value=[]):
            response = self.client.get("/api/call-history/DEMO-CALL-0004/ai-report")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["current"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
