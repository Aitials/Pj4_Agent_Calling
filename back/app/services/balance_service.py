"""Token 余额查询服务。

当前支持两家：
- DeepSeek：GET https://api.deepseek.com/user/balance
- 智谱 GLM：GET https://open.bigmodel.cn/api/biz/account/query-customer-account-report

约定：
- Key 复用 `LLM_API_KEY`，当前聊天用哪个平台就查哪个平台；
- 当前平台由 `LLM_MODEL` 前缀 + `LLM_BASE_URL` 域名识别；
- 未使用的平台只返回静态卡片信息，不发起余额请求；
- 结果按平台写 Redis，默认缓存 60 秒，手动刷新可跳过缓存。
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Callable

import httpx

from app.core import cache
from app.core.config import get_env

log = logging.getLogger("token_balance")

BALANCE_TTL = max(1, int(get_env("TOKEN_BALANCE_TTL", "60").strip() or 60))
DEEPSEEK_BASE_URL = (
    get_env("DEEPSEEK_BASE_URL", "https://api.deepseek.com").strip().rstrip("/")
    or "https://api.deepseek.com"
)
ZHIPU_BASE_URL = (
    get_env("ZHIPU_BASE_URL", "https://open.bigmodel.cn").strip().rstrip("/")
    or "https://open.bigmodel.cn"
)


def _kimi_host() -> str:
    raw = (
        get_env("KIMI_BASE_URL", "").strip()
        or get_env("LLM_BASE_URL", "").strip()
    )
    if "moonshot.ai" in raw:
        return "https://api.moonshot.ai"
    return "https://api.moonshot.cn"


def mask_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "****"
    return f"{key[:5]}****{key[-4:]}"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _to_float(value: Any) -> float:
    try:
        return round(float(value or 0), 2)
    except (TypeError, ValueError):
        return 0.0


def detect_provider(model: str, base_url: str) -> str:
    """前缀优先，BaseURL 兜底。"""
    text = (model or "").strip().lower()
    if text.startswith("glm"):
        return "zhipu"
    if text.startswith("deepseek"):
        return "deepseek"
    if text.startswith(("kimi", "moonshot")):
        return "kimi"
    url = (base_url or "").strip().lower()
    if "bigmodel.cn" in url:
        return "zhipu"
    if "deepseek.com" in url:
        return "deepseek"
    if "moonshot.cn" in url or "moonshot.ai" in url:
        return "kimi"
    return "unknown"


def _base(provider_id: str, name: str, key: str) -> dict:
    return {
        "provider_id": provider_id,
        "name": name,
        "key_masked": mask_key(key),
        "balances": [],
        "is_available": None,
        "status": "ok",
        "error": "",
        "updated_at": _now(),
    }


def _load_deepseek() -> dict:
    key = get_env("LLM_API_KEY", "").strip()
    data = _base("deepseek", "DeepSeek", key)
    if not key:
        data.update(status="unconfigured", error="未配置 LLM_API_KEY")
        return data

    try:
        with httpx.Client(
            base_url=DEEPSEEK_BASE_URL,
            timeout=15,
            trust_env=False,
            follow_redirects=True,
        ) as client:
            resp = client.get(
                "/user/balance",
                headers={
                    "Authorization": f"Bearer {key}",
                    "Accept": "application/json",
                },
            )
    except Exception as exc:
        log.warning("DeepSeek 余额请求失败：%s", exc)
        data.update(status="error", error="网络请求失败，请稍后重试")
        return data

    if resp.status_code in (401, 403):
        data.update(status="invalid_key", error="API Key 无效或无权限")
        return data
    if resp.status_code != 200:
        data.update(status="error", error=f"平台返回 HTTP {resp.status_code}")
        return data

    try:
        payload = resp.json()
    except ValueError:
        data.update(status="error", error="平台返回内容不是合法 JSON")
        return data

    balances = []
    for item in payload.get("balance_infos") or []:
        if not isinstance(item, dict):
            continue
        balances.append(
            {
                "currency": str(item.get("currency") or "CNY"),
                "total": _to_float(item.get("total_balance")),
                "granted": _to_float(item.get("granted_balance")),
                "topped_up": _to_float(item.get("topped_up_balance")),
                "spend": None,
                "frozen": None,
            }
        )

    data["balances"] = balances
    data["is_available"] = bool(payload.get("is_available"))
    if not balances:
        data.update(status="empty", error="平台未返回余额信息")
    return data


def _load_zhipu() -> dict:
    key = get_env("LLM_API_KEY", "").strip()
    data = _base("zhipu", "智谱 GLM", key)
    if not key:
        data.update(status="unconfigured", error="未配置 LLM_API_KEY")
        return data

    try:
        with httpx.Client(timeout=15, trust_env=False, follow_redirects=True) as client:
            resp = client.get(
                f"{ZHIPU_BASE_URL}/api/biz/account/query-customer-account-report",
                headers={
                    "Authorization": f"Bearer {key}",
                    "Accept": "application/json",
                },
            )
    except Exception as exc:
        log.warning("智谱余额请求失败：%s", exc)
        data.update(status="error", error="网络请求失败，请稍后重试")
        return data

    if resp.status_code in (401, 403):
        data.update(status="invalid_key", error="API Key 无效或无权限")
        return data
    if resp.status_code == 404:
        data.update(status="unsupported", error="平台余额接口不可用")
        return data
    if resp.status_code != 200:
        data.update(status="error", error=f"平台返回 HTTP {resp.status_code}")
        return data

    try:
        payload = resp.json()
    except ValueError:
        data.update(status="error", error="平台返回内容不是合法 JSON")
        return data

    if isinstance(payload, dict) and payload.get("code") not in (None, 200):
        data.update(status="error", error=str(payload.get("msg") or "平台返回业务错误"))
        return data

    body = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(body, dict):
        body = payload if isinstance(payload, dict) else {}

    def pick(*names):
        for name in names:
            if body.get(name) is not None:
                return _to_float(body.get(name))
        return None

    total = pick("availableBalance", "balance")
    if total is None:
        data.update(status="empty", error="平台未返回余额信息")
        return data

    data["balances"] = [
        {
            "currency": "CNY",
            "total": total,
            "granted": pick("giveAmount") or 0.0,
            "topped_up": pick("rechargeAmount") or 0.0,
            "spend": pick("totalSpendAmount"),
            "frozen": pick("frozenBalance"),
        }
    ]
    data["is_available"] = total > 0
    return data


def _load_kimi() -> dict:
    key = get_env("LLM_API_KEY", "").strip()
    data = _base("kimi", "Kimi / Moonshot", key)
    if not key:
        data.update(status="unconfigured", error="未配置 LLM_API_KEY")
        return data

    host = _kimi_host()
    currency = "USD" if "moonshot.ai" in host else "CNY"
    try:
        with httpx.Client(timeout=15, trust_env=False, follow_redirects=True) as client:
            resp = client.get(
                f"{host}/v1/users/me/balance",
                headers={
                    "Authorization": f"Bearer {key}",
                    "Accept": "application/json",
                },
            )
    except Exception as exc:
        log.warning("Kimi 余额请求失败：%s", exc)
        data.update(status="error", error="网络请求失败，请稍后重试")
        return data

    if resp.status_code in (401, 403):
        data.update(status="invalid_key", error="API Key 无效或无权限")
        return data
    if resp.status_code != 200:
        data.update(status="error", error=f"平台返回 HTTP {resp.status_code}")
        return data

    try:
        payload = resp.json()
    except ValueError:
        data.update(status="error", error="平台返回内容不是合法 JSON")
        return data

    if isinstance(payload, dict) and payload.get("code") not in (None, 0):
        message = payload.get("message") or payload.get("msg") or "平台返回业务错误"
        data.update(status="error", error=str(message))
        return data

    body = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(body, dict):
        body = payload if isinstance(payload, dict) else {}

    if body.get("available_balance") is None:
        data.update(status="empty", error="平台未返回余额信息")
        return data

    total = _to_float(body.get("available_balance"))
    data["balances"] = [
        {
            "currency": currency,
            "total": total,
            "granted": _to_float(body.get("voucher_balance")),
            "topped_up": _to_float(body.get("cash_balance")),
            "spend": None,
            "frozen": None,
        }
    ]
    data["is_available"] = total > 0
    return data


PROVIDERS: list[dict] = [
    {
        "provider_id": "deepseek",
        "name": "DeepSeek",
        "console_url": "https://platform.deepseek.com/api_keys",
        "balance_supported": True,
        "loader": _load_deepseek,
    },
    {
        "provider_id": "zhipu",
        "name": "智谱 GLM",
        "console_url": "https://bigmodel.cn/usercenter/proj-mgmt/apikeys",
        "balance_supported": True,
        "loader": _load_zhipu,
    },
    {
        "provider_id": "kimi",
        "name": "Kimi / Moonshot",
        "console_url": "https://platform.moonshot.cn/console/info",
        "balance_supported": True,
        "loader": _load_kimi,
    },
]


def get_balances(refresh: bool = False) -> dict:
    """查询当前使用平台的余额，其余平台只返回静态卡片信息。"""
    model = get_env("LLM_MODEL", "").strip()
    base_url = get_env("LLM_BASE_URL", "").strip()
    active_id = detect_provider(model, base_url)

    providers = []
    for meta in PROVIDERS:
        item = {
            "provider_id": meta["provider_id"],
            "name": meta["name"],
            "console_url": meta["console_url"],
            "balance_supported": meta["balance_supported"],
            "active": meta["provider_id"] == active_id,
            "key_masked": "",
            "balances": [],
            "is_available": None,
            "status": "inactive",
            "error": "",
            "updated_at": "",
            "cached": False,
        }
        if item["active"]:
            cache_key = f"token:balance:{meta['provider_id']}"
            if refresh:
                cache.delete(cache_key)
            data, hit = cache.get_or_load(cache_key, meta["loader"], BALANCE_TTL)
            item.update(dict(data or {}))
            item["active"] = True
            item["cached"] = hit
        providers.append(item)

    return {
        "active_provider": active_id if active_id in {m["provider_id"] for m in PROVIDERS} else None,
        "model": model,
        "base_url": base_url,
        "providers": providers,
        "fetched_at": _now(),
        "ttl": BALANCE_TTL,
    }
