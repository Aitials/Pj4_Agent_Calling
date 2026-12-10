"""导入接口测试：只验证路由契约，不写数据库。"""

from __future__ import annotations

import unittest
from unittest import mock

from fastapi.testclient import TestClient

from app.api.server import app
from app.services import excel_import

MAPPING = {
    "header_row": 1,
    "external_id": 0,
    "subject_name": 1,
    "phone_primary": 2,
    "phone_extra": None,
    "custom_fields": {},
    "empty_tokens": ["-", ""],
}

UPLOAD_RESULT = {
    "token": "a" * 32,
    "version": "DEMO_V1",
    "file_name": "demo.xlsx",
    "headers": ["信用代码", "企业名称", "手机号"],
    "row_count": 3,
    "sample_rows": [["A1", "甲公司", "13800000001"]],
    "suggested_mapping": MAPPING,
}

PREVIEW_RESULT = {
    "total_rows": 3,
    "valid_count": 2,
    "invalid_count": 1,
    "duplicated_count": 0,
    "conflict_count": 0,
    "blacklist_count": 0,
    "sample": [],
    "errors": [],
}


class ImportApiTest(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_upload(self) -> None:
        with mock.patch.object(
            excel_import, "stage_upload", return_value=UPLOAD_RESULT
        ) as stage:
            response = self.client.post(
                "/api/imports/upload",
                files={"file": ("demo.xlsx", b"fake-bytes", "application/vnd.ms-excel")},
                data={"version": "DEMO_V1"},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["token"], "a" * 32)
        self.assertEqual(stage.call_args.args[0], "DEMO_V1")

    def test_preview(self) -> None:
        with mock.patch.object(
            excel_import, "preview", return_value=PREVIEW_RESULT
        ) as preview:
            response = self.client.post(
                "/api/imports/preview",
                json={"token": "a" * 32, "version": "DEMO_V1", "mapping": MAPPING},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["valid_count"], 2)
        preview.assert_called_once()

    def test_run_schedules_background(self) -> None:
        with mock.patch.object(
            excel_import,
            "prepare_batch",
            return_value={"id": 9, "batch_no": "IMP20261210-000000001", "total_rows": 3},
        ), mock.patch.object(
            excel_import, "execute_import"
        ) as execute, mock.patch.object(
            excel_import, "get_running_batch", return_value=None
        ):
            response = self.client.post(
                "/api/imports/run",
                json={
                    "token": "a" * 32,
                    "version": "DEMO_V1",
                    "mapping": MAPPING,
                    "file_name": "demo.xlsx",
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["batch_id"], 9)
        execute.assert_called_once()

    def test_run_rejects_when_busy(self) -> None:
        with mock.patch.object(excel_import, "get_running_batch", return_value=3):
            response = self.client.post(
                "/api/imports/run",
                json={
                    "token": "a" * 32,
                    "version": "DEMO_V1",
                    "mapping": MAPPING,
                },
            )
        self.assertEqual(response.status_code, 409)

    def test_batches_and_detail(self) -> None:
        listing = {"items": [], "total": 0, "page": 1, "size": 20}
        with mock.patch.object(excel_import, "list_batches", return_value=listing):
            response = self.client.get("/api/imports/batches")
        self.assertEqual(response.status_code, 200)

        with mock.patch.object(excel_import, "batch_detail", return_value=None):
            response = self.client.get("/api/imports/batches/9")
        self.assertEqual(response.status_code, 404)

    def test_mapping_get_and_save(self) -> None:
        with mock.patch.object(excel_import, "get_mapping", return_value=None):
            response = self.client.get("/api/imports/mappings/DEMO_V1")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["mapping"])

        with mock.patch.object(
            excel_import,
            "save_mapping",
            return_value={"version": "DEMO_V1", "mapping": MAPPING},
        ) as save:
            response = self.client.put(
                "/api/imports/mappings/DEMO_V1", json={"mapping": MAPPING}
            )
        self.assertEqual(response.status_code, 200)
        save.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
