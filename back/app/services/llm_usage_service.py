"""LLM 用量采集与月度额度控制。

设计约定：
- 一次用户请求 / 一条分析任务记录一行，只记 token 与请求摘要，不记调用内容；
- 聊天与分析共用一个月度额度；
- 额度校验走 Redis 月度计数器，Redis 不可用时放行并只告警一次；
- MySQL 表只做台账，日/月用量通过 created_at 区间聚合。
"""

from __future__ import annotations

import logging
import re
import time
from datetime import date, datetime, timedelta
from typing import Any

import redis
from langchain_core.callbacks import BaseCallbackHandler

from app.core import cache
from app.core.config import LLM_MONTHLY_TOKEN_LIMIT
from app.db.mysql import connect
from app.repositories import lead_brief_repo

log = logging.getLogger("llm_usage")

USAGE_TTL_SECONDS = 40 * 24 * 3600
PREVIEW_LIMIT = 50
SCENES = ("feishu", "wecom", "dingtalk", "cli", "analyzer")
SCENE_LABELS = {
    "feishu": "飞书",
    "wecom": "企业微信",
    "dingtalk": "钉钉",
    "cli": "命令行",
    "analyzer": "客户分析",
}

_PHONE_RE = re.compile(r"(?<!\d)(1[3-9]\d)\d{4}(\d{4})(?!\d)")
# 额度校验必须快：Redis 不可用时不能拖慢聊天，失败后 60 秒内直接跳过
_REDIS_TIMEOUT = 0.6
_REDIS_RETRY_AFTER = 60.0
_redis_client: redis.Redis | None = None
_redis_failed = False
_redis_retry_at = 0.0


class UsageCollector(BaseCallbackHandler):
    """累计一次请求内所有模型调用（工具循环）的 token。"""

    def __init__(self) -> None:
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.total_tokens = 0
        self.calls = 0

    def on_llm_end(self, response, **kwargs) -> None:  # noqa: ANN001
        self.calls += 1
        usage = _extract_usage(response)
        if usage is None:
            log.warning("模型返回未包含 usage，本次调用按 0 计入")
            return
        self.prompt_tokens += usage["prompt_tokens"]
        self.completion_tokens += usage["completion_tokens"]
        self.total_tokens += usage["total_tokens"]


def _extract_usage(response) -> dict[str, int] | None:  # noqa: ANN001
    """兼容 llm_output.token_usage 与 message.usage_metadata 两种返回格式。"""
    llm_output = getattr(response, "llm_output", None) or {}
    if isinstance(llm_output, dict):
        for key in ("token_usage", "usage"):
            value = llm_output.get(key)
            normalized = _normalize_usage(value)
            if normalized:
                return normalized

    for batch in getattr(response, "generations", None) or []:
        for generation in batch or []:
            message = getattr(generation, "message", None)
            normalized = _normalize_usage(getattr(message, "usage_metadata", None))
            if normalized:
                return normalized
    return None


def _normalize_usage(value: Any) -> dict[str, int] | None:
    if not isinstance(value, dict):
        return None
    prompt = value.get("prompt_tokens", value.get("input_tokens"))
    completion = value.get("completion_tokens", value.get("output_tokens"))
    total = value.get("total_tokens")
    if prompt is None and completion is None and total is None:
        return None
    prompt = int(prompt or 0)
    completion = int(completion or 0)
    return {
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": int(total or (prompt + completion)),
    }


def build_preview(text: str) -> str:
    """请求摘要：压缩空白、手机号打码、截断到 50 字。"""
    clean = " ".join(str(text or "").split())
    clean = _PHONE_RE.sub(r"\1****\2", clean)
    return clean[:PREVIEW_LIMIT]


def record(
    scene: str,
    thread_id: str | None,
    model: str,
    preview: str,
    collector: UsageCollector,
) -> None:
    """写入一行用量并按实际消耗累加 Redis 月度计数器；任何失败都不阻断业务。"""
    scene = (scene or "cli").strip().lower()
    if scene not in SCENES:
        scene = "cli"

    total = max(0, int(collector.total_tokens or 0))
    _add_month_usage(total)

    try:
        _insert_log(
            scene=scene,
            thread_id=(thread_id or None),
            model=str(model or ""),
            preview=build_preview(preview),
            prompt_tokens=max(0, int(collector.prompt_tokens or 0)),
            completion_tokens=max(0, int(collector.completion_tokens or 0)),
            total_tokens=total,
        )
    except Exception:  # noqa: BLE001
        log.exception("写入 LLM 用量记录失败 scene=%s thread=%s", scene, thread_id)


def _insert_log(
    scene: str,
    thread_id: str | None,
    model: str,
    preview: str,
    prompt_tokens: int,
    completion_tokens: int,
    total_tokens: int,
) -> None:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO `llm_usage_log` "
                "(`scene`, `thread_id`, `model`, `prompt_preview`, "
                " `prompt_tokens`, `completion_tokens`, `total_tokens`, `created_at`) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    scene,
                    thread_id,
                    model,
                    preview,
                    prompt_tokens,
                    completion_tokens,
                    total_tokens,
                    datetime.now(),
                ),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def month_key(now: datetime | None = None) -> str:
    now = now or datetime.now()
    return now.strftime("%Y-%m")


def month_start(now: datetime | None = None) -> datetime:
    now = now or datetime.now()
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def today_start(now: datetime | None = None) -> datetime:
    now = now or datetime.now()
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def _redis_key(now: datetime | None = None) -> str:
    return f"llm:usage:{month_key(now)}"


def _redis_ready() -> bool:
    return time.monotonic() >= _redis_retry_at


def _redis() -> redis.Redis:
    """独立客户端：短超时、不重试，避免 Redis 故障时拖慢聊天。"""
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.Redis(
            host=cache.REDIS_HOST,
            port=cache.REDIS_PORT,
            db=cache.REDIS_DB,
            password=cache.REDIS_PASSWORD,
            socket_connect_timeout=_REDIS_TIMEOUT,
            socket_timeout=_REDIS_TIMEOUT,
            retry=None,
            decode_responses=True,
        )
    return _redis_client


def _month_used_redis() -> int | None:
    """读取 Redis 月度计数；键不存在时用 MySQL 台账初始化，避免 Redis 重启归零。"""
    if not _redis_ready():
        return None
    try:
        client = _redis()
        key = _redis_key()
        raw = client.get(key)
        if raw is None:
            used = _sum_month_tokens()
            client.set(key, used, nx=True, ex=USAGE_TTL_SECONDS)
            raw = client.get(key)
        _redis_ok()
        return int(raw or 0)
    except Exception as exc:  # noqa: BLE001
        _warn_redis(exc)
        return None


def _add_month_usage(tokens: int) -> None:
    if tokens <= 0 or not _redis_ready():
        return
    try:
        client = _redis()
        key = _redis_key()
        if client.get(key) is None:
            client.set(key, _sum_month_tokens(), nx=True, ex=USAGE_TTL_SECONDS)
        client.incrby(key, tokens)
        client.expire(key, USAGE_TTL_SECONDS)
        _redis_ok()
    except Exception as exc:  # noqa: BLE001
        _warn_redis(exc)


def _redis_ok() -> None:
    global _redis_failed
    _redis_failed = False


def _warn_redis(exc: Exception) -> None:
    global _redis_failed, _redis_retry_at, _redis_client
    _redis_client = None
    _redis_retry_at = time.monotonic() + _REDIS_RETRY_AFTER
    if not _redis_failed:
        _redis_failed = True
        log.warning("Redis 不可用，Token 额度校验放行 %ss：%s", _REDIS_RETRY_AFTER, exc)


def quota_exceeded() -> bool:
    """是否达到月度上限；限额 <= 0 视为不限制，Redis 异常时放行。"""
    limit = int(LLM_MONTHLY_TOKEN_LIMIT or 0)
    if limit <= 0:
        return False
    used = _month_used_redis()
    if used is None:
        return False
    return used >= limit


def chat_quota_exceeded() -> tuple[bool, str]:
    """聊天入口的额度判断，返回 (是否超限, 固定提示文案)。"""
    if not quota_exceeded():
        return False, ""
    limit_wan = max(1, int(LLM_MONTHLY_TOKEN_LIMIT or 0) // 10000)
    return True, (
        f"本月 Token 额度已用完（上限 {limit_wan} 万），"
        "聊天暂时不可用，下月 1 日自动恢复。"
    )


def overview() -> dict:
    """用量概览：本月上限/已用/剩余、今日用量、分析积压。"""
    limit = max(0, int(LLM_MONTHLY_TOKEN_LIMIT or 0))
    used = _sum_month_tokens()
    today = _sum_today_tokens()
    remaining = max(0, limit - used)
    percent = round(min(100.0, used * 100 / limit), 1) if limit > 0 else 0.0
    try:
        pending = lead_brief_repo.count_pending()
    except Exception:  # noqa: BLE001
        log.warning("统计分析积压失败", exc_info=True)
        pending = 0
    return {
        "month": month_key(),
        "limit_tokens": limit,
        "used_tokens": used,
        "remaining_tokens": remaining,
        "today_tokens": today,
        "percent": percent,
        "pending_analysis": pending,
    }


def list_logs(
    page: int = 1,
    size: int = 20,
    scene: str = "",
    thread_id: str = "",
) -> dict:
    """分页查询请求记录，并尽量补上员工姓名。"""
    page = max(1, int(page or 1))
    size = min(100, max(1, int(size or 20)))
    scene = (scene or "").strip().lower()
    thread_id = (thread_id or "").strip()

    where: list[str] = []
    params: list[Any] = []
    if scene in SCENES:
        where.append("`scene` = %s")
        params.append(scene)
    if thread_id:
        where.append("`thread_id` = %s")
        params.append(thread_id)
    where_sql = f"WHERE {' AND '.join(where)}" if where else ""

    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) AS cnt FROM `llm_usage_log` {where_sql}", tuple(params))
            row = cur.fetchone()
            total = int(row.get("cnt") or 0) if row else 0

            cur.execute(
                "SELECT `id`, `scene`, `thread_id`, `model`, `prompt_preview`, "
                "       `prompt_tokens`, `completion_tokens`, `total_tokens`, `created_at` "
                f"FROM `llm_usage_log` {where_sql} "
                "ORDER BY `created_at` DESC, `id` DESC LIMIT %s OFFSET %s",
                tuple(params + [size, (page - 1) * size]),
            )
            items = list(cur.fetchall())
    finally:
        conn.close()

    _attach_thread_names(items)
    for item in items:
        item["created_at"] = _format_time(item.get("created_at"))
        item["scene_label"] = SCENE_LABELS.get(str(item.get("scene") or ""), "")
    return {"items": items, "total": total, "page": page, "size": size}


def daily_usage(start: str = "", end: str = "") -> dict:
    """按天返回各场景 token 用量，供堆叠柱状图使用；缺数据的日期补 0。"""
    end_date = _parse_day(end) or date.today()
    start_date = _parse_day(start) or (end_date - timedelta(days=6))
    if start_date > end_date:
        raise ValueError("开始日期不能晚于结束日期")
    # 最多展示 93 天，避免区间过大导致图表拥挤
    if (end_date - start_date).days > 92:
        start_date = end_date - timedelta(days=92)

    start_at = datetime.combine(start_date, datetime.min.time())
    end_at = datetime.combine(end_date + timedelta(days=1), datetime.min.time())

    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT DATE_FORMAT(`created_at`, '%%Y-%%m-%%d') AS day, "
                "       `scene`, SUM(`total_tokens`) AS total "
                "FROM `llm_usage_log` "
                "WHERE `created_at` >= %s AND `created_at` < %s "
                "GROUP BY day, `scene`",
                (start_at, end_at),
            )
            rows = list(cur.fetchall())
    finally:
        conn.close()

    buckets: dict[str, dict[str, int]] = {}
    cursor = start_date
    while cursor <= end_date:
        buckets[cursor.strftime("%Y-%m-%d")] = {scene: 0 for scene in SCENES}
        cursor += timedelta(days=1)

    for row in rows:
        day = str(row.get("day") or "")
        scene = str(row.get("scene") or "")
        if day not in buckets or scene not in buckets[day]:
            continue
        buckets[day][scene] += int(row.get("total") or 0)

    days = [
        {"date": day, "scenes": values, "total": sum(values.values())}
        for day, values in buckets.items()
    ]
    scene_totals = {
        scene: sum(item["scenes"][scene] for item in days) for scene in SCENES
    }
    return {
        "start": start_date.strftime("%Y-%m-%d"),
        "end": end_date.strftime("%Y-%m-%d"),
        "days": days,
        "scene_totals": scene_totals,
    }


def _parse_day(value: str) -> date | None:
    text = (value or "").strip()
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError("日期格式应为 YYYY-MM-DD") from exc


def _attach_thread_names(items: list[dict]) -> None:
    """按渠道分别查通讯录表补姓名；失败不影响列表返回。"""
    grouped: dict[str, set[str]] = {}
    for item in items:
        scene = str(item.get("scene") or "")
        thread = str(item.get("thread_id") or "")
        if thread and scene in ("feishu", "dingtalk", "wecom"):
            grouped.setdefault(scene, set()).add(thread)
    if not grouped:
        return

    names: dict[tuple[str, str], str] = {}
    try:
        conn = connect()
        try:
            with conn.cursor() as cur:
                queries = {
                    "feishu": ("feishu_user", "open_id"),
                    "dingtalk": ("dingtalk_user", "user_id"),
                    "wecom": ("wecom_user", "open_user_id"),
                }
                for scene, ids in grouped.items():
                    table, column = queries[scene]
                    placeholders = ", ".join(["%s"] * len(ids))
                    cur.execute(
                        f"SELECT `{column}` AS uid, `name` FROM `{table}` "
                        f"WHERE `{column}` IN ({placeholders})",
                        tuple(ids),
                    )
                    for row in cur.fetchall():
                        names[(scene, str(row.get("uid")))] = str(row.get("name") or "")
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        log.warning("补员工姓名失败", exc_info=True)
        return

    for item in items:
        scene = str(item.get("scene") or "")
        thread = str(item.get("thread_id") or "")
        item["thread_name"] = names.get((scene, thread), "")


def _sum_month_tokens() -> int:
    return _sum_tokens_from(month_start())


def _sum_today_tokens() -> int:
    return _sum_tokens_from(today_start())


def _sum_tokens_from(start: datetime) -> int:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COALESCE(SUM(`total_tokens`), 0) AS total "
                "FROM `llm_usage_log` WHERE `created_at` >= %s",
                (start,),
            )
            row = cur.fetchone()
            return int(row.get("total") or 0) if row else 0
    finally:
        conn.close()


def _format_time(value: Any) -> str:
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, date):
        return value.strftime("%Y-%m-%d")
    return str(value or "")
