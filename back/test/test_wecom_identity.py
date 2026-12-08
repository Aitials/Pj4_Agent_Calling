"""企业微信阶段 3 · 身份解析离线单测。

只验证 resolve_userid / access_token 的分支逻辑：
不访问网络、不需要 WECHAT_CORP_ID / WECHAT_AGENT_SECRET，
用 httpx.MockTransport 打桩平台接口，凭证到位前后都能回归。

    .venv/Scripts/python.exe -m test.run_all --suite fast
"""

from __future__ import annotations

import json
import time
import unittest
from unittest import mock

import httpx

from app.clients import wecom_api


class _FakeApi:
    """按路径返回预设响应；响应为空时使用默认值，元素可以是异常。"""

    TOKEN_OK = {"errcode": 0, "access_token": "TOKEN-A", "expires_in": 7200}
    EMPTY_MAPPING = {"errcode": 0, "userid_list": []}

    def __init__(self, tokens=None, converts=None) -> None:
        self.tokens = list(tokens or [])
        self.converts = list(converts or [])
        self.calls = {"token": 0, "convert": 0}
        self.convert_payloads: list[dict] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/gettoken"):
            self.calls["token"] += 1
            return self._respond(self.tokens, self.TOKEN_OK)
        if request.url.path.endswith("/openuserid_to_userid"):
            self.calls["convert"] += 1
            self.convert_payloads.append(json.loads(request.content or b"{}"))
            return self._respond(self.converts, self.EMPTY_MAPPING)
        raise AssertionError(f"未预期的请求：{request.url.path}")

    @staticmethod
    def _respond(queue: list, default: dict) -> httpx.Response:
        item = queue.pop(0) if queue else default
        if isinstance(item, Exception):
            raise item
        return httpx.Response(200, json=item)


class _IdentityTestBase(unittest.TestCase):
    """统一重置模块级缓存，并默认把自建应用凭证视为已配置。"""

    def setUp(self) -> None:
        wecom_api._token.update({"value": "", "expires_at": 0.0})
        wecom_api._userid_cache.clear()
        patchers = (
            mock.patch.object(wecom_api, "WECHAT_CORP_ID", "corp-test"),
            mock.patch.object(wecom_api, "WECHAT_AGENT_SECRET", "secret-test"),
            mock.patch.object(wecom_api, "WECHAT_AGENT_ID", "1000002"),
        )
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)

    def use(self, api: _FakeApi) -> _FakeApi:
        def client_factory() -> httpx.Client:
            return httpx.Client(
                base_url=wecom_api.API_BASE,
                transport=httpx.MockTransport(api.handler),
                trust_env=False,
            )

        patcher = mock.patch.object(wecom_api, "_http_client", client_factory)
        patcher.start()
        self.addCleanup(patcher.stop)
        return api

    def ttl_left(self, raw: str) -> float:
        _, expires_at = wecom_api._userid_cache[raw]
        return expires_at - time.monotonic()


class ResolveUseridTest(_IdentityTestBase):
    def test_empty_raw_returns_empty(self) -> None:
        self.assertEqual(wecom_api.resolve_userid(""), "")
        self.assertEqual(wecom_api.resolve_userid(None), "")

    def test_not_configured_returns_raw_without_http(self) -> None:
        with mock.patch.object(wecom_api, "WECHAT_CORP_ID", ""):
            with mock.patch.object(
                wecom_api, "_http_client", side_effect=AssertionError("不应发起 HTTP")
            ):
                self.assertEqual(wecom_api.resolve_userid("wot-abc"), "wot-abc")
        # 降级结果只缓存较短时间，凭证补齐后能自动恢复
        self.assertLessEqual(self.ttl_left("wot-abc"), wecom_api.USERID_FAIL_TTL + 1)

    def test_convert_success_and_cache(self) -> None:
        api = self.use(
            _FakeApi(
                converts=[
                    {
                        "errcode": 0,
                        "userid_list": [{"open_userid": "wot-abc", "userid": "zhangsan"}],
                    }
                ]
            )
        )
        self.assertEqual(wecom_api.resolve_userid("wot-abc"), "zhangsan")
        self.assertEqual(wecom_api.resolve_userid("wot-abc"), "zhangsan")
        # 第二次命中进程内缓存，不应再请求平台
        self.assertEqual(api.calls["token"], 1)
        self.assertEqual(api.calls["convert"], 1)
        self.assertEqual(api.convert_payloads[0]["source_agentid"], 1000002)
        self.assertGreater(self.ttl_left("wot-abc"), 3600)

    def test_empty_mapping_is_treated_as_plaintext(self) -> None:
        self.use(_FakeApi())
        self.assertEqual(wecom_api.resolve_userid("zhangsan"), "zhangsan")
        # 平台明确无映射，按明文 userid 长缓存
        self.assertGreater(self.ttl_left("zhangsan"), 3600)

    def test_permission_error_returns_raw_with_short_ttl(self) -> None:
        self.use(_FakeApi(converts=[{"errcode": 60011, "errmsg": "no privilege"}]))
        self.assertEqual(wecom_api.resolve_userid("wot-abc"), "wot-abc")
        self.assertLessEqual(self.ttl_left("wot-abc"), wecom_api.USERID_FAIL_TTL + 1)

    def test_network_error_returns_raw(self) -> None:
        self.use(_FakeApi(converts=[httpx.ConnectError("boom")]))
        self.assertEqual(wecom_api.resolve_userid("wot-abc"), "wot-abc")

    def test_invalid_token_refreshes_and_retries(self) -> None:
        api = self.use(
            _FakeApi(
                converts=[
                    {"errcode": 40014, "errmsg": "invalid token"},
                    {
                        "errcode": 0,
                        "userid_list": [{"open_userid": "wot-abc", "userid": "zhangsan"}],
                    },
                ]
            )
        )
        self.assertEqual(wecom_api.resolve_userid("wot-abc"), "zhangsan")
        self.assertEqual(api.calls["token"], 2)
        self.assertEqual(api.calls["convert"], 2)

    def test_token_failure_returns_raw_without_conversion(self) -> None:
        api = self.use(_FakeApi(tokens=[{"errcode": 40013, "errmsg": "invalid corpid"}]))
        self.assertEqual(wecom_api.resolve_userid("wot-abc"), "wot-abc")
        self.assertEqual(api.calls["convert"], 0)

    def test_invalid_raw_ids_skipped(self) -> None:
        # 空 id 列表不应触发任何平台请求
        api = self.use(_FakeApi())
        self.assertEqual(wecom_api.openuserid_to_userid([]), {})
        self.assertEqual(wecom_api.openuserid_to_userid(["  ", ""]), {})
        self.assertEqual(api.calls["token"], 0)


class AccessTokenTest(_IdentityTestBase):
    def test_cached_between_calls(self) -> None:
        api = self.use(_FakeApi())
        self.assertEqual(wecom_api.access_token(), "TOKEN-A")
        self.assertEqual(wecom_api.access_token(), "TOKEN-A")
        self.assertEqual(api.calls["token"], 1)

    def test_force_refresh(self) -> None:
        api = self.use(
            _FakeApi(
                tokens=[
                    {"errcode": 0, "access_token": "T1", "expires_in": 7200},
                    {"errcode": 0, "access_token": "T2", "expires_in": 7200},
                ]
            )
        )
        self.assertEqual(wecom_api.access_token(), "T1")
        self.assertEqual(wecom_api.access_token(force=True), "T2")
        self.assertEqual(api.calls["token"], 2)

    def test_not_configured_returns_empty_without_http(self) -> None:
        with mock.patch.object(wecom_api, "WECHAT_CORP_ID", ""):
            with mock.patch.object(
                wecom_api, "_http_client", side_effect=AssertionError("不应发起 HTTP")
            ):
                self.assertEqual(wecom_api.access_token(), "")


if __name__ == "__main__":
    unittest.main()
