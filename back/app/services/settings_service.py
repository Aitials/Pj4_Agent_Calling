"""通话设置：AI 等待客户时长。

设置项全部透传一知，不在本地落库：
- 读取：GET /apiPlatform/tenant/getTaskWaitingTimeout（返回 int 秒）
- 保存：POST /apiEngine/config/setTaskWaitingTimeout?taskWaitingTimeout=30

只读结果按 10 分钟缓存，保存成功后立即失效对应缓存。
"""

from __future__ import annotations

import logging

from app.clients import tanyibot
from app.core import cache

log = logging.getLogger("settings")

CACHE_KEY = "settings:waiting-timeout"
WAITING_MIN = 1
WAITING_MAX = 60


def _to_int(value) -> int:
    try:
        return int(float(value or 0))
    except (TypeError, ValueError):
        return 0


def load_waiting_timeout() -> dict:
    def loader() -> dict:
        return {"task_waiting_timeout": _to_int(tanyibot.get("/apiPlatform/tenant/getTaskWaitingTimeout"))}

    data, hit = cache.get_or_load(CACHE_KEY, loader, cache.DASHBOARD_TTL)
    if not isinstance(data, dict):
        data = {"task_waiting_timeout": 0}
    data["cached"] = hit
    return data


def save_waiting_timeout(seconds: int) -> dict:
    try:
        value = int(seconds)
    except (TypeError, ValueError) as exc:
        raise ValueError("AI等待客户时长必须是整数") from exc
    if value < WAITING_MIN or value > WAITING_MAX:
        raise ValueError(f"AI等待客户时长取值范围为 {WAITING_MIN}~{WAITING_MAX} 秒")

    # 一知该接口只认 query 参数，放在 body 里会返回「参数类型或数量错误」
    message = tanyibot.post(
        "/apiEngine/config/setTaskWaitingTimeout",
        params={"taskWaitingTimeout": value},
    )
    cache.delete(CACHE_KEY)
    return {
        "task_waiting_timeout": value,
        "message": message if isinstance(message, str) else "设置成功",
    }
