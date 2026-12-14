"""通话统计服务。

对应一知「通话统计 / 通话情况汇总」页面，三个视图：
- 按日期：/apiEngine/callStats/callStatsInfo
- 按任务：/apiEngine/callStats/callStatsInfoByTask + /callStatsInfoTotalByTask(type=0)
- 按话术：/apiEngine/callStats/callStatsInfoByDialogFlow + /callStatsInfoTotalByTask(type=1)

所有只读结果按筛选条件组合走 Redis，默认 10 分钟；Redis 不可用时自动直连。
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Any

from app.clients import tanyibot
from app.core import cache

log = logging.getLogger("call_stats")

SYSTEM_TYPE = "CALL_OUT"
DATE_FMT = "%Y-%m-%d"
CALL_STATS_TTL = cache.DASHBOARD_TTL
MAX_RANGE_DAYS = 90

VIEWS = ("date", "task", "script")
DIMENSIONS = {"customer": "CUSTOMER_DIM", "call": "CALL_JOB_DIM"}
TASK_AUTH_BODY = {
    "companyAuth": "crm_out_call_platform_statisticsDial_data_permission_company",
    "groupAuth": "crm_out_call_platform_statisticsDial_data_permission_organization",
    "systemType": SYSTEM_TYPE,
}

# 基础指标，来源字段与类型（count/rate/duration）
BASE_METRICS: tuple[tuple[str, str, str], ...] = (
    ("outbound_total", "callTaskCompleted", "count"),
    ("answered_total", "answeredCall", "count"),
    ("answer_rate", "answeredTaskRate", "rate"),
    ("filtered_total", "filteredTask", "count"),
    ("filter_rate", "totalFilterTaskRate", "rate"),
    ("total_duration", "chatTime", "duration"),
    ("avg_duration", "averageChatTime", "duration"),
    ("hangup_total", "chatRoundIsOne", "count"),
    ("hangup_rate", "chatRoundIsOneRate", "rate"),
    ("valid_number_total", "availableNumberCount", "count"),
    ("valid_number_rate", "availableNumberRate", "rate"),
)

# 意向分层指标：A/B 类直接取字段，D 类取自 customisedIntentInfoBO
INTENT_METRICS: tuple[tuple[str, str, str], ...] = (
    ("ab_total", "abCount", "count"),
    ("ab_rate", "abRate", "rate"),
    ("d_total", "", "count"),
    ("d_rate", "", "rate"),
)

SMS_METRICS: tuple[tuple[str, str, str], ...] = (
    ("sms_sent_total", "smsSendSuccCount", "count"),
    ("sms_sent_rate", "smsSendSuccRate", "rate"),
    ("sms_received_total", "smsSendRecvCount", "count"),
    ("sms_received_rate", "smsSendRecvRate", "rate"),
)

# 通话状态与对话轮次的图表维度
STATUS_FIELDS: tuple[tuple[str, str], ...] = (
    ("vacantNumberCount", "空号"),
    ("outOfServiceCount", "停机"),
    ("powerOffCount", "关机"),
    ("busyCount", "忙线"),
    ("noAnswerCount", "无应答"),
    ("refusedCount", "拒绝接听"),
    ("canNotConnectCount", "无法接通"),
)

CHAT_ROUND_FIELDS: tuple[tuple[str, str], ...] = (
    ("chatRoundIsOne", "1轮"),
    ("answeredCallSecond", "2轮"),
    ("answeredCallMore", "3轮及以上"),
)


def _to_int(value: Any) -> int:
    try:
        return int(float(value or 0))
    except (TypeError, ValueError):
        return 0


def _to_rate(value: Any) -> float:
    try:
        return round(float(value or 0), 2)
    except (TypeError, ValueError):
        return 0.0


def _view_metrics(view: str) -> tuple[tuple[str, str, str], ...]:
    """按视图返回指标列：任务视图带意向分层+短信，话术视图带意向分层但不带过滤比例、短信。"""
    if view == "task":
        return BASE_METRICS + INTENT_METRICS + SMS_METRICS
    if view == "script":
        return (
            tuple(item for item in BASE_METRICS if item[0] != "filter_rate")
            + INTENT_METRICS
        )
    return BASE_METRICS + SMS_METRICS


def _d_level_values(row: Any) -> tuple[int, float]:
    """D 类总量与占比：groupNameIndexMap 里找 D 组的下标，再取对应计数。"""
    box = row.get("customisedIntentInfoBO") if isinstance(row, dict) else None
    if not isinstance(box, dict):
        return 0, 0.0
    name_map = box.get("groupNameIndexMap") or {}
    index = next(
        (key for key, name in name_map.items() if str(name).upper().startswith("D")),
        "1",
    )
    counts = box.get("customisedIntentMap") or {}
    rates = box.get("customisedIntentRateMap") or {}
    return _to_int(counts.get(str(index))), _to_rate(rates.get(str(index)))


def _metric_values(row: Any, view: str = "date") -> dict:
    d_total, d_rate = _d_level_values(row)
    result = {}
    for key, source, kind in _view_metrics(view):
        if key == "d_total":
            result[key] = d_total
            continue
        if key == "d_rate":
            result[key] = d_rate
            continue
        value = row.get(source) if isinstance(row, dict) else None
        result[key] = _to_rate(value) if kind == "rate" else _to_int(value)
    return result


def _parse_date(raw: str, default: date) -> date:
    text = (raw or "").strip()
    if not text:
        return default
    return datetime.strptime(text, DATE_FMT).date()


def _short_date(raw: Any) -> str:
    """一知返回 2026/12/08，图表横轴统一成 12/08。"""
    text = str(raw or "").replace("-", "/")
    parts = text.split("/")
    return f"{parts[1]}/{parts[2]}" if len(parts) == 3 else text


def _resolve_range(start: str, end: str) -> tuple[date, date]:
    end_date = _parse_date(end, date.today())
    start_date = _parse_date(start, end_date - timedelta(days=6))
    if start_date > end_date:
        start_date, end_date = end_date, start_date
    # 与一知页面一致：最多查看 90 天
    if (end_date - start_date).days > MAX_RANGE_DAYS:
        start_date = end_date - timedelta(days=MAX_RANGE_DAYS)
    return start_date, end_date


def _normalize_row(row: dict, view: str) -> dict:
    if view == "date":
        label = str(row.get("date") or "")
        key = f"date:{label}"
    elif view == "task":
        label = str(row.get("taskName") or "")
        key = f"task:{row.get('taskId')}:{row.get('dialogFlowName')}"
    else:
        label = str(row.get("taskName") or row.get("dialogFlowName") or "")
        key = f"flow:{label}:{row.get('taskId')}"

    return {
        "key": key,
        "label": label,
        "date": row.get("date"),
        "task_name": row.get("taskName") or "",
        "task_id": row.get("taskId") or "",
        "dialog_flow_name": row.get("dialogFlowName") or "",
        **_metric_values(row, view),
    }


def _normalize_total(row: dict, view: str) -> dict:
    return {
        "label": "总计",
        "task_name": "总计",
        **_metric_values(row if isinstance(row, dict) else {}, view),
    }


def _response(
    view: str,
    dimension: str,
    start: date,
    end: date,
    rows_raw: list,
    total_raw: dict,
    page: int,
    size: int,
    total_count: int,
    pages: int,
) -> dict:
    rows = [
        _normalize_row(item, view)
        for item in rows_raw
        if isinstance(item, dict)
    ]
    return {
        "view": view,
        "dimension": dimension,
        "unit": "位" if dimension == "customer" else "通",
        "start": start.strftime(DATE_FMT),
        "end": end.strftime(DATE_FMT),
        "rows": rows,
        "total": _normalize_total(total_raw, view),
        "page": page,
        "size": size,
        "total_count": total_count,
        "pages": pages,
        "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def _base_params(start: date, end: date, global_param: str) -> dict:
    return {
        "startDate": start.strftime(DATE_FMT),
        "endDate": end.strftime(DATE_FMT),
        "globalParam": global_param,
        "systemType": SYSTEM_TYPE,
        # 一知要求这些字段即使为空也要出现，否则返回「参数类型或数量错误」
        "userId": "",
        "orgId": "",
    }


def _filter_params(task_id: str, plan_id: str) -> dict:
    # statsId 即使为空也要传，缺失会被一知判为参数数量错误
    params = {"statsId": task_id}
    if plan_id:
        params["callOutPlanId"] = plan_id
    return params


def _load_date(start: date, end: date, global_param: str, task_id: str, plan_id: str) -> dict:
    params = {
        **_base_params(start, end, global_param),
        "statsDim": "STATS_CALL_JOB",
        "order": "false",
        **_filter_params(task_id, plan_id),
    }
    raw = tanyibot.get("/apiEngine/callStats/callStatsInfo", params=params) or {}
    if not isinstance(raw, dict):
        raw = {}
    rows = raw.get("statsTable") or []
    total = raw.get("statsTotal") or {}
    return _response(
        view="date",
        dimension="",
        start=start,
        end=end,
        rows_raw=rows,
        total_raw=total,
        page=1,
        size=len(rows),
        total_count=len(rows),
        pages=1,
    )


def _load_paged(
    view: str,
    path: str,
    total_type: int,
    start: date,
    end: date,
    global_param: str,
    task_id: str,
    plan_id: str,
    page: int,
    size: int,
) -> dict:
    params = {
        **_base_params(start, end, global_param),
        "pageNum": page,
        "pageSize": size,
        **_filter_params(task_id, plan_id),
    }
    raw = tanyibot.get(path, params=params) or {}
    if not isinstance(raw, dict):
        raw = {}

    total_params = {
        **_base_params(start, end, global_param),
        "type": total_type,
        **_filter_params(task_id, plan_id),
    }
    try:
        total = tanyibot.get("/apiEngine/callStats/callStatsInfoTotalByTask", params=total_params) or {}
    except Exception:  # noqa: BLE001
        log.warning("通话统计总计查询失败 view=%s", view, exc_info=True)
        total = {}

    rows = raw.get("content") or []
    return _response(
        view=view,
        dimension="",
        start=start,
        end=end,
        rows_raw=rows,
        total_raw=total if isinstance(total, dict) else {},
        page=int(raw.get("number") or page),
        size=int(raw.get("pageSize") or size),
        total_count=int(raw.get("totalElements") or len(rows)),
        pages=int(raw.get("pages") or 1),
    )


def load_summary(
    view: str = "date",
    dimension: str = "customer",
    start_date: str = "",
    end_date: str = "",
    task_id: str = "",
    plan_id: str = "",
    page: int = 1,
    size: int = 20,
    refresh: bool = False,
) -> dict:
    view = view if view in VIEWS else "date"
    dimension = dimension if dimension in DIMENSIONS else "customer"
    global_param = DIMENSIONS[dimension]
    start, end = _resolve_range(start_date, end_date)
    task_id = (task_id or "").strip()
    plan_id = (plan_id or "").strip()
    page = max(1, int(page or 1))
    size = min(100, max(1, int(size or 20)))
    if view == "date":
        page, size = 1, 20

    key = (
        f"callstats:v2:{view}:{dimension}:{start}:{end}:"
        f"{task_id}:{plan_id}:{page}:{size}"
    )
    if refresh:
        cache.delete(key)

    def loader() -> dict:
        if view == "date":
            data = _load_date(start, end, global_param, task_id, plan_id)
        elif view == "task":
            data = _load_paged(
                "task",
                "/apiEngine/callStats/callStatsInfoByTask",
                0,
                start,
                end,
                global_param,
                task_id,
                plan_id,
                page,
                size,
            )
        else:
            data = _load_paged(
                "script",
                "/apiEngine/callStats/callStatsInfoByDialogFlow",
                1,
                start,
                end,
                global_param,
                task_id,
                plan_id,
                page,
                size,
            )
        data["dimension"] = dimension
        data["unit"] = "位" if dimension == "customer" else "通"
        return data

    data, hit = cache.get_or_load(key, loader, CALL_STATS_TTL)
    if not isinstance(data, dict):
        data = {}
    data["cached"] = hit
    return data


def load_charts(
    dimension: str = "customer",
    start_date: str = "",
    end_date: str = "",
    task_id: str = "",
    plan_id: str = "",
    refresh: bool = False,
) -> dict:
    """通话数据统计的图表数据：一次拉日期明细，在服务端聚合成 5 张图。"""
    dimension = dimension if dimension in DIMENSIONS else "customer"
    global_param = DIMENSIONS[dimension]
    start, end = _resolve_range(start_date, end_date)
    task_id = (task_id or "").strip()
    plan_id = (plan_id or "").strip()

    key = f"callstats:v3:charts:{dimension}:{start}:{end}:{task_id}:{plan_id}"
    if refresh:
        cache.delete(key)

    def loader() -> dict:
        params = {
            **_base_params(start, end, global_param),
            "statsDim": "STATS_CALL_JOB",
            "order": "false",
            **_filter_params(task_id, plan_id),
        }
        raw = tanyibot.get("/apiEngine/callStats/callStatsInfo", params=params) or {}
        rows = raw.get("statsTable") if isinstance(raw, dict) else []
        return _build_charts(rows or [], dimension, start, end)

    data, hit = cache.get_or_load(key, loader, CALL_STATS_TTL)
    if not isinstance(data, dict):
        data = {}
    data["cached"] = hit
    return data


def _build_charts(rows: list, dimension: str, start: date, end: date) -> dict:
    rows = [item for item in rows if isinstance(item, dict)]
    # 一知按日期倒序返回，图表横轴需要正序
    rows.sort(key=lambda item: str(item.get("date") or ""))
    dates = [_short_date(item.get("date")) for item in rows]
    return {
        "dimension": dimension,
        "unit": "位" if dimension == "customer" else "通",
        "start": start.strftime(DATE_FMT),
        "end": end.strftime(DATE_FMT),
        "charts": {
            "outbound": {
                "dates": dates,
                "series": [
                    {"name": "外呼总量", "data": [_to_int(i.get("callTaskCompleted")) for i in rows]},
                    {"name": "接听总量", "data": [_to_int(i.get("answeredCall")) for i in rows]},
                ],
            },
            "answer_rate": {
                "dates": dates,
                "data": [_to_rate(i.get("answeredTaskRate")) for i in rows],
            },
            "duration": {
                "dates": dates,
                "total": [_to_int(i.get("chatTime")) for i in rows],
                "average": [_to_rate(i.get("averageChatTime")) for i in rows],
            },
            "call_status": {
                "items": [
                    {
                        "name": label,
                        "value": sum(_to_int(i.get(key)) for i in rows),
                    }
                    for key, label in STATUS_FIELDS
                ]
            },
            "chat_round": {
                "items": [
                    {
                        "name": label,
                        "value": sum(_to_int(i.get(key)) for i in rows),
                    }
                    for key, label in CHAT_ROUND_FIELDS
                ]
            },
        },
        "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def _safe_options(key: str, loader) -> list[dict]:
    try:
        data, _hit = cache.get_or_load(key, loader, CALL_STATS_TTL)
    except Exception:  # noqa: BLE001
        log.warning("通话统计下拉选项加载失败 key=%s", key, exc_info=True)
        return []
    return data if isinstance(data, list) else []


def _load_task_options(keyword: str) -> list[dict]:
    body = {**TASK_AUTH_BODY, "searchWords": keyword}
    raw = tanyibot.post("/apiEngine/robotCallJob/getSimpleInfoList", json_body=body) or []
    if not isinstance(raw, list):
        return []
    return [
        {
            "id": str(item.get("robotCallJobId") or ""),
            "name": str(item.get("name") or ""),
        }
        for item in raw
        if isinstance(item, dict) and item.get("robotCallJobId")
    ]


def _load_plan_options() -> list[dict]:
    raw = tanyibot.get(
        "/apiEngine/callOutPlan/get",
        params={"pageNum": 1, "pageSize": 50, "systemType": SYSTEM_TYPE},
    ) or {}
    content = raw.get("content") if isinstance(raw, dict) else []
    return [
        {
            "id": str(item.get("callOutPlanId") or ""),
            "name": str(item.get("callOutPlanName") or ""),
        }
        for item in (content or [])
        if isinstance(item, dict) and item.get("callOutPlanId")
    ]


def load_options(keyword: str = "") -> dict:
    keyword = (keyword or "").strip()
    return {
        "tasks": _safe_options(
            f"callstats:options:tasks:{keyword}", lambda: _load_task_options(keyword)
        ),
        "plans": _safe_options("callstats:options:plans", _load_plan_options),
    }
