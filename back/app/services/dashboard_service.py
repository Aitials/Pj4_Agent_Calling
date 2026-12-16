"""首页看板数据服务。

同一份取数与归一化逻辑同时服务两处，避免接口口径分叉：
- HTTP 接口 `GET /api/dashboard/summary`（网页版看板）
- Agent 工具 `query_aicc_dashboard`（聊天渠道文本报表）

数据来源：
- 最近任务列表已切换到 OpenAPI `job/getJobs`；
- KPI / 意向分布 / 状态趋势 / 坐席统计暂保留 Cookie 接口，
  各块独立容错，单个数据块失败时返回空默认值，不影响其他块展示。
缓存沿用 `app.core.cache`，默认 10 分钟。
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Any

from app.clients import tanyibot, tanyibot_openapi
from app.core import cache
from app.core.aicc_enums import TASK_STATUS_LABELS

log = logging.getLogger("dashboard_service")

SYSTEM_TYPE = "CALL_OUT"
DATE_FMT = "%Y-%m-%d"


def to_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def to_float(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def parse_date(raw: str, default: date) -> date:
    raw = (raw or "").strip()
    if not raw:
        return default
    return datetime.strptime(raw, DATE_FMT).date()


def _load(key: str, loader):
    """每个接口独立缓存；命中即为旧数据，未命中调用 loader 并回写。"""
    data, _hit = cache.get_or_load(key, loader)
    return data


def load_stats(start: date, end: date) -> dict:
    return _load(
        f"aicc:dash:stats:{start}:{end}",
        lambda: tanyibot.get(
            "/apiEngine/callStatsIndex/indexStatsInfo",
            params={
                "statsDim": "STATS_CALL_JOB",
                "statsIds": "",
                "startDate": start.strftime(DATE_FMT),
                "endDate": end.strftime(DATE_FMT),
                "userId": "",
                "intentLevelTagId": 0,
                "systemType": SYSTEM_TYPE,
            },
        )
        or {},
    )


def load_intent(start: date, end: date) -> dict:
    return _load(
        f"aicc:dash:intent:{start}:{end}",
        lambda: tanyibot.get(
            "/apiEngine/callStatsIndex/intentLevelPieChart",
            params={
                "intentLevelTagId": 0,
                "startDate": start.strftime(DATE_FMT),
                "endDate": end.strftime(DATE_FMT),
                "systemType": SYSTEM_TYPE,
            },
        )
        or {},
    )


def load_trend(start: date, end: date) -> list[dict]:
    data = _load(
        f"aicc:dash:trend:{start}:{end}",
        lambda: tanyibot.get(
            "/apiEngine/callStatsIndex/callStatusLineChart",
            params={
                "startDate": start.strftime(DATE_FMT),
                "endDate": end.strftime(DATE_FMT),
                "systemType": SYSTEM_TYPE,
            },
        )
        or [],
    )
    return data if isinstance(data, list) else []


def load_robots() -> dict:
    return _load(
        "aicc:dash:robots",
        lambda: tanyibot.get(
            "/apiEngine/robotCount/robotInfo", params={"systemType": SYSTEM_TYPE}
        )
        or {},
    )


def load_jobs(page_size: int = 20) -> dict:
    """最近任务列表：已切 OpenAPI `job/getJobs`。"""
    return _load(
        "aicc:dash:jobs:v2",
        lambda: tanyibot_openapi.get(
            "/apiOpen/v1/job/getJobs",
            params={"pageNum": 1, "pageSize": page_size},
        )
        or {},
    )


def _job_row(row: dict) -> dict:
    status = str(row.get("status") or "")
    progress = row.get("taskProgress")
    if progress is None:
        task_count = row.get("taskCount")
        if isinstance(task_count, dict):
            total = to_int(task_count.get("taskTotal"))
            done = to_int(task_count.get("taskCompleted"))
        else:
            total = to_int(row.get("taskTotal") or row.get("totalTask"))
            done = to_int(row.get("taskTotalCompleted") or row.get("completedTask"))
        progress = (done / total * 100) if total else 0
    return {
        "id": to_int(row.get("robotCallJobId") or row.get("id")),
        "name": row.get("name") or "-",
        "status": status,
        "status_label": TASK_STATUS_LABELS.get(status.upper(), status or "-"),
        "progress": round(to_float(progress), 1),
        "robot_count": to_int(row.get("robotCount") or row.get("robotNum")),
        "creator": row.get("createdByUserName")
        or row.get("createUserName")
        or row.get("creatorName")
        or "-",
        "create_time": row.get("createTime") or row.get("gmtCreate") or "-",
    }


def _safe_block(name: str, loader, default, degraded: list[str]):
    """单块数据独立容错：失败时记录降级并返回空默认值。"""
    try:
        data = loader()
        return data if isinstance(data, type(default)) else default
    except Exception as exc:  # noqa: BLE001
        log.warning("看板数据块降级 %s：%s", name, exc)
        degraded.append(name)
        return default


def build_summary(
    start: date,
    end: date,
    trend_start: date | None = None,
    trend_end: date | None = None,
) -> dict:
    """按页面口径汇总看板数据；KPI 与趋势可以各自使用不同日期区间。

    各数据块独立容错：最近任务走 OpenAPI，其余暂保留 Cookie；
    Cookie 不可用时对应块返回空默认值，整体接口不再直接 502。
    """
    trend_start = trend_start or start
    trend_end = trend_end or end
    degraded: list[str] = []

    stats = _safe_block("kpi", lambda: load_stats(start, end), {}, degraded)
    intent = _safe_block("intent", lambda: load_intent(start, end), {}, degraded)
    trend = _safe_block(
        "trend", lambda: load_trend(trend_start, trend_end), [], degraded
    )
    robots = _safe_block("robots", load_robots, {}, degraded)
    jobs_page = _safe_block("jobs", load_jobs, {}, degraded)

    free = to_int(robots.get("freeRobotCount"))
    used = to_int(robots.get("usedRobotCount"))
    peak = stats.get("highestCallTimeBO") or {}

    return {
        "period": {"start": start.strftime(DATE_FMT), "end": end.strftime(DATE_FMT)},
        "trend_period": {
            "start": trend_start.strftime(DATE_FMT),
            "end": trend_end.strftime(DATE_FMT),
        },
        "kpi": {
            "answered_rate": to_float(stats.get("answeredTaskRate")),
            "answered_total": to_int(stats.get("answeredTaskTotal")),
            "call_total": to_int(stats.get("taskCallTotal")),
            "ab_percent": to_float(stats.get("customerABPercent")),
            "ab_total": to_int(stats.get("customerABTotal")),
            "average_duration": to_float(stats.get("averageDuration")),
            "total_duration": to_float(stats.get("totalDuration")),
            "hangup_percent": to_float(stats.get("customerHangupPercent")),
            "peak_answered_hour": peak.get("hour"),
        },
        "intent": [
            {"name": name, "value": to_int(value)}
            for name, value in (intent or {}).items()
        ],
        "trend": [
            {
                "date": row.get("statsDate") or "",
                "completed": to_int(row.get("taskTotalCompleted")),
                "answered": to_int(row.get("answeredCall")),
                "rate": to_float(row.get("answeredRate")),
                "line_issue": to_int(row.get("lineCaused")),
                "called_issue": to_int(row.get("calledCaused")),
            }
            for row in trend
            if isinstance(row, dict)
        ],
        "robots": {"free": free, "used": used, "total": free + used},
        "jobs": [
            _job_row(row)
            for row in (jobs_page.get("content") or [])
            if isinstance(row, dict)
        ],
        "job_total": to_int(jobs_page.get("totalElements")),
        "degraded_blocks": degraded,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def trend_window(start: date, end: date) -> date:
    """趋势图固定至少看 8 天，避免单日口径下只有一个点。"""
    return min(start, end - timedelta(days=7))
