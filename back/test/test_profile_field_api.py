"""字段定义管理接口与服务测试：只验证契约与校验，不连数据库。"""

from __future__ import annotations

import unittest
from unittest import mock

from fastapi.testclient import TestClient

from app.api.server import app
from app.services import profile_field_service

FIELD_ROW = {
    "id": 6,
    "version": "DEMO_V1",
    "field_key": "field_06",
    "field_name": "法定代表人",
    "data_type": "STRING",
    "description": "工商登记上的法定代表人姓名",
    "agent_visible": 1,
    "is_searchable": 0,
    "is_enabled": 0,
    "sort_order": 6,
}


class ProfileFieldApiTest(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_versions(self) -> None:
        payload = {
            "current": "DEMO_V1",
            "items": [{"version": "DEMO_V1", "registered": True, "field_count": 5}],
        }
        with mock.patch.object(
            profile_field_service, "list_versions", return_value=payload
        ):
            response = self.client.get("/api/profile-fields/versions")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["current"], "DEMO_V1")

    def test_list_fields_passes_version(self) -> None:
        payload = {"version": "DEMO_V1", "items": [FIELD_ROW]}
        with mock.patch.object(
            profile_field_service, "list_fields", return_value=payload
        ) as service:
            response = self.client.get(
                "/api/profile-fields", params={"version": "demo_v1"}
            )
        self.assertEqual(response.status_code, 200)
        service.assert_called_once_with("demo_v1")

    def test_create_field(self) -> None:
        with mock.patch.object(
            profile_field_service, "create_field", return_value=FIELD_ROW
        ) as service:
            response = self.client.post(
                "/api/profile-fields",
                json={
                    "version": "DEMO_V1",
                    "field_name": "法定代表人",
                    "data_type": "STRING",
                    "description": "工商登记上的法定代表人姓名",
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["field_key"], "field_06")
        payload = service.call_args.args[0]
        self.assertEqual(payload["version"], "DEMO_V1")
        self.assertNotIn("sort_order", payload)

    def test_update_rejects_type_change(self) -> None:
        with mock.patch.object(
            profile_field_service,
            "update_field",
            side_effect=ValueError("数据类型创建后不可修改"),
        ):
            response = self.client.put(
                "/api/profile-fields/6", json={"data_type": "INTEGER"}
            )
        self.assertEqual(response.status_code, 400)

    def test_update_missing_field(self) -> None:
        with mock.patch.object(
            profile_field_service, "update_field", side_effect=LookupError("字段不存在")
        ):
            response = self.client.put("/api/profile-fields/6", json={"field_name": "x"})
        self.assertEqual(response.status_code, 404)

    def test_enable_and_disable(self) -> None:
        enabled = {**FIELD_ROW, "is_enabled": 1}
        with mock.patch.object(
            profile_field_service, "enable_field", return_value=enabled
        ) as enable:
            response = self.client.post("/api/profile-fields/6/enable")
        self.assertEqual(response.status_code, 200)
        enable.assert_called_once_with(6)

        with mock.patch.object(
            profile_field_service, "disable_field", return_value=FIELD_ROW
        ) as disable:
            response = self.client.post("/api/profile-fields/6/disable")
        self.assertEqual(response.status_code, 200)
        disable.assert_called_once_with(6)


class ProfileFieldServiceTest(unittest.TestCase):
    def test_create_normalizes_payload(self) -> None:
        with mock.patch.object(
            profile_field_service.profile_field_repo, "create", return_value=FIELD_ROW
        ) as repo:
            profile_field_service.create_field(
                {
                    "version": "demo_v1",
                    "field_name": "  法定代表人 ",
                    "data_type": "string",
                    "agent_visible": True,
                }
            )
        kwargs = repo.call_args.kwargs
        self.assertEqual(kwargs["version"], "DEMO_V1")
        self.assertEqual(kwargs["field_name"], "法定代表人")
        self.assertEqual(kwargs["data_type"], "STRING")
        self.assertEqual(kwargs["agent_visible"], 1)

    def test_create_rejects_unknown_type(self) -> None:
        with self.assertRaises(ValueError):
            profile_field_service.create_field(
                {
                    "version": "DEMO_V1",
                    "field_name": "测试",
                    "data_type": "JSON",
                }
            )

    def test_create_requires_name(self) -> None:
        with self.assertRaises(ValueError):
            profile_field_service.create_field(
                {"version": "DEMO_V1", "field_name": "  ", "data_type": "STRING"}
            )

    def test_update_rejects_key_and_type_change(self) -> None:
        with mock.patch.object(
            profile_field_service.profile_field_repo,
            "get_by_id",
            return_value=FIELD_ROW,
        ):
            with self.assertRaises(ValueError):
                profile_field_service.update_field(6, {"field_key": "field_99"})
            with self.assertRaises(ValueError):
                profile_field_service.update_field(6, {"data_type": "INTEGER"})

    def test_update_allows_display_fields(self) -> None:
        updated = {**FIELD_ROW, "field_name": "法人"}
        with mock.patch.object(
            profile_field_service.profile_field_repo,
            "get_by_id",
            return_value=FIELD_ROW,
        ), mock.patch.object(
            profile_field_service.profile_field_repo, "update", return_value=updated
        ) as repo:
            result = profile_field_service.update_field(6, {"field_name": "法人"})
        repo.assert_called_once_with(6, {"field_name": "法人"})
        self.assertEqual(result["field_name"], "法人")

    def test_enable_is_idempotent(self) -> None:
        enabled = {**FIELD_ROW, "is_enabled": 1}
        with mock.patch.object(
            profile_field_service.profile_field_repo,
            "get_by_id",
            return_value=enabled,
        ), mock.patch.object(
            profile_field_service.profile_field_repo, "set_enabled"
        ) as setter:
            result = profile_field_service.enable_field(6)
        setter.assert_not_called()
        self.assertEqual(result["is_enabled"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
