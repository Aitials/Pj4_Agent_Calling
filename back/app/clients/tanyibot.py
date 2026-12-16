"""一知 AICC 客户端：Cookie 自动登录续期 + 统一请求封装。

鉴权事实（2026-11-17 实测）：
- 业务接口只认 Cookie，没有自定义认证头；Cookie 需包含 token / refresh_token / SERVERID；
- 没有 refresh 接口，refresh_token 无法换票，只能重新走登录接口；
- 登录接口 `POST /apiPlatform/entry/login`（表单），密码用 AES-192-ECB + PKCS7 加密后 base64，
  密钥是前端硬编码字符串，按 UTF-8 取 24 字节（不能 base64 解码后再当 key）。
"""

from __future__ import annotations

import base64
import logging
import threading
import time
from typing import Any

import httpx
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

from app.core import env_store
from app.core.config import get_env

log = logging.getLogger("aicc")

BASE_URL = get_env("AICC_BASE_URL", "https://aicc.tanyibot.com").strip().rstrip("/")
# CryptoJS 里是 enc.Utf8.parse(key)，因此 key 是这串字符的 UTF-8 字节，共 24 字节 → AES-192
_AES_KEY = b"tiihtNczf5v6AKRyjwEUhQ=="
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36"
)


def _env_int(name: str, default: int) -> int:
    try:
        return max(0, int(get_env(name, str(default)).strip() or default))
    except (TypeError, ValueError):
        return default


# Cookie 有效期较长：本地 .env 检查限频（纯本地读盘，不发平台请求）
COOKIE_CHECK_SECONDS = _env_int("AICC_COOKIE_CHECK_SECONDS", 60)
# 登录失败后的冷却时间，避免反复打登录接口
LOGIN_COOLDOWN_SECONDS = _env_int("AICC_LOGIN_COOLDOWN_SECONDS", 1800)

_cookie: str = env_store.read_env_value("AICC_COOKIE", "").strip()
_cookie_checked_at: float = time.monotonic()
_cookie_lock = threading.Lock()
_login_lock = threading.Lock()
_login_blocked_until: float = 0.0
_login_failed_cookie: str = ""

# 平台对批量并发敏感：全局限制同时在途的请求数（登录重试不占用递归名额）
AICC_MAX_CONCURRENCY = max(
    1, int(get_env("AICC_MAX_CONCURRENCY", "2").strip() or 2)
)
_call_slots = threading.BoundedSemaphore(AICC_MAX_CONCURRENCY)


class AiccError(RuntimeError):
    """平台返回的业务错误（HTTP 200 + code != 200）。"""

    def __init__(self, code: int | None, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def encrypt_password(raw: str) -> str:
    cipher = AES.new(_AES_KEY, AES.MODE_ECB)
    return base64.b64encode(cipher.encrypt(pad(raw.encode("utf-8"), 16))).decode()


def _skip_proxy() -> dict[str, Any]:
    """企业内网代理不一定放行平台域名，直连更稳。"""
    return {"trust_env": False}


def _persist_cookie(cookie: str) -> None:
    """把新 Cookie 原子写回 .env 的 AICC_COOKIE 行，供其他进程复用。"""
    try:
        env_store.update_env_values({"AICC_COOKIE": cookie})
    except Exception as exc:  # noqa: BLE001 写回失败不阻断当前进程使用
        log.warning("Cookie 写回 .env 失败，仅保留在当前进程内存：%s", exc)


def _refresh_cookie_from_env(force: bool = False) -> str:
    """按限频从 .env 读取最新 Cookie（纯本地文件操作，不请求平台）。"""
    global _cookie, _cookie_checked_at
    now = time.monotonic()
    if not force and COOKIE_CHECK_SECONDS > 0 and now - _cookie_checked_at < COOKIE_CHECK_SECONDS:
        return _cookie
    with _cookie_lock:
        now = time.monotonic()
        if not force and COOKIE_CHECK_SECONDS > 0 and now - _cookie_checked_at < COOKIE_CHECK_SECONDS:
            return _cookie
        value = env_store.read_env_value("AICC_COOKIE", "").strip()
        _cookie_checked_at = now
        if value != _cookie:
            _cookie = value
            log.info("一知 Cookie 已从 .env 刷新（长度 %s）", len(value))
        return _cookie


def reload_cookie_from_env() -> str:
    """强制从 .env 重新加载 Cookie（业务接口报未登录时调用）。"""
    return _refresh_cookie_from_env(force=True)


def cookie_configured() -> bool:
    """当前是否有可用 Cookie（只检查本地，不发平台请求）。"""
    return bool(_refresh_cookie_from_env(force=False))


def login() -> str:
    """用账号密码换取新 Cookie；失败后进入冷却，避免频繁请求登录接口。"""
    global _cookie, _cookie_checked_at
    global _login_blocked_until, _login_failed_cookie

    with _login_lock:
        env_cookie_now = env_store.read_env_value("AICC_COOKIE", "").strip()
        # 手动更新过 Cookie：解除冷却，优先由调用方使用新 Cookie
        if _login_failed_cookie != env_cookie_now:
            _login_blocked_until = 0.0

        remaining = _login_blocked_until - time.monotonic()
        if remaining > 0:
            raise AiccError(
                428,
                "一知自动登录冷却中，请手动更新 .env 中的 AICC_COOKIE"
                f"（约 {int(remaining)} 秒后才会再次尝试自动登录）",
            )

        phone = (
            env_store.read_env_value("AICC_PHONE", "").strip()
            or get_env("AICC_PHONE", "").strip()
        )
        password = (
            env_store.read_env_value("AICC_PASSWORD", "").strip()
            or get_env("AICC_PASSWORD", "").strip()
        )
        if not phone or not password:
            raise AiccError(
                None,
                "Cookie 已失效，且未配置 AICC_PHONE / AICC_PASSWORD，无法自动重新登录。"
                "请在 .env 里补齐账号密码，或从浏览器重新复制 Cookie 到 AICC_COOKIE。",
            )

        with _call_slots:
            with httpx.Client(base_url=BASE_URL, timeout=30, follow_redirects=False, **_skip_proxy()) as client:
                resp = client.post(
                    "/apiPlatform/entry/login",
                    data={"phoneNumber": phone, "password": encrypt_password(password)},
                    headers={
                        "Content-Type": "application/x-www-form-urlencoded",
                        "Accept": "application/json, text/plain, */*",
                        "User-Agent": UA,
                    },
                )
                client.cookies  # 触发 cookie 收集

        try:
            payload = resp.json()
        except ValueError as exc:
            _login_blocked_until = time.monotonic() + LOGIN_COOLDOWN_SECONDS
            _login_failed_cookie = env_cookie_now
            raise AiccError(None, f"登录响应不是 JSON：{resp.text[:200]}") from exc

        if payload.get("code") != 200:
            code = payload.get("code")
            message = payload.get("resultMsg") or "登录失败"
            _login_blocked_until = time.monotonic() + LOGIN_COOLDOWN_SECONDS
            _login_failed_cookie = env_cookie_now
            hint = (
                "（自动登录被平台拒绝，请手动更新 .env 中的 AICC_COOKIE）"
                if code == 428
                else "（请检查账号密码，或手动更新 AICC_COOKIE）"
            )
            log.warning(
                "一知自动登录失败 code=%s：%s；%s 秒内不再重试自动登录",
                code,
                message,
                LOGIN_COOLDOWN_SECONDS,
            )
            raise AiccError(code, f"{message}{hint}")

        jars = resp.history[-1].cookies if resp.history else resp.cookies
        cookie = "; ".join(f"{k}={v}" for k, v in jars.items())
        if "token=" not in cookie:
            # 登录成功但拿不到 token 时，保留原 Cookie，让后续请求暴露真实错误
            _login_blocked_until = time.monotonic() + LOGIN_COOLDOWN_SECONDS
            _login_failed_cookie = env_cookie_now
            raise AiccError(None, f"登录成功但未拿到 token Cookie：{cookie[:120]}")

        _cookie = cookie
        _cookie_checked_at = time.monotonic()
        _login_blocked_until = 0.0
        _login_failed_cookie = ""
        _persist_cookie(cookie)
        log.info("一知登录成功，Cookie 已更新并写回 .env")
        return cookie


def current_cookie(refresh: bool = False) -> str:
    cookie = _refresh_cookie_from_env(force=refresh)
    if not cookie:
        return login()
    return cookie


def request(
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    json_body: Any = None,
    retry_login: bool = True,
) -> Any:
    """调用平台接口并解包 `data`。

    遇到「未登录」会自动重新登录并重试一次，其余业务错误抛 AiccError。
    """
    cookie = current_cookie()
    headers = {
        "Accept": "application/json, text/plain, */*",
        "X-Requested-With": "XMLHttpRequest",
        "User-Agent": UA,
        "Cookie": cookie,
    }
    with _call_slots:
        with httpx.Client(base_url=BASE_URL, timeout=30, follow_redirects=False, **_skip_proxy()) as client:
            resp = client.request(method.upper(), path, params=params, json=json_body, headers=headers)

    try:
        payload = resp.json()
    except ValueError as exc:
        raise AiccError(None, f"响应不是 JSON（HTTP {resp.status_code}）：{resp.text[:200]}") from exc

    code = payload.get("code")
    message = payload.get("resultMsg") or payload.get("message") or ""

    if code == 200:
        return payload.get("data")

    if retry_login and code == 400 and "未登录" in message:
        new_cookie = reload_cookie_from_env()
        if new_cookie and new_cookie != cookie:
            log.info("Cookie 已失效，检测到 .env 新 Cookie，直接重试一次")
            return request(method, path, params=params, json_body=json_body, retry_login=False)
        log.info("Cookie 已失效，尝试自动重新登录")
        login()
        return request(method, path, params=params, json_body=json_body, retry_login=False)

    raise AiccError(code, message or f"接口返回异常（HTTP {resp.status_code}）")


def get(path: str, params: dict[str, Any] | None = None) -> Any:
    return request("GET", path, params=params)


def post(
    path: str,
    json_body: Any = None,
    params: dict[str, Any] | None = None,
) -> Any:
    """POST 请求；部分接口（如 execute）参数走 query 而非 body。"""
    return request("POST", path, params=params, json_body=json_body)
