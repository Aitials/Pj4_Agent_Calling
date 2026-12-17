"""商机分析服务。

对应一知「商机分析」页面，三个 Tab：
- 意向分析：/apiEngine/callStats/businessAnalysisInfo
- 时段分析：/apiEngine/callStats/duringAnalysisInfo
- 归属地分析：/apiEngine/callStats/businessLocationAnalysisInfo + getProvinceList

OpenAPI 通道没有对应接口，全部走 Cookie 通道，并按「接口 + 全部查询参数」
生成 Redis 缓存键，默认 10 分钟；Redis 不可用时自动降级直连。
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Any

from app.clients import tanyibot
from app.core import cache

log = logging.getLogger("business_analysis")

SYSTEM_TYPE = "CALL_OUT"
DATE_FMT = "%Y-%m-%d"
BUSINESS_TTL = cache.DASHBOARD_TTL
OPTIONS_TTL = 300

# 与一知页面一致：意向/归属地最大跨度 89 天，时段分析最大跨度 29 天
MAX_RANGE_DAYS = 89
MAX_HOUR_RANGE_DAYS = 29

JOB_DIMS = ("STATS_CALL_JOB", "STATS_DIALOG_FLOW")
HOURLY_DIMS = JOB_DIMS + ("STATS_CALL_LINE",)
ANALYSIS_TYPES = ("CALL", "CUSTOMER")
SCOPES = ("province", "city")

TASK_AUTH_BODY = {
    "companyAuth": "crm_out_call_platform_statisticsBusi_data_permission_company",
    "groupAuth": "crm_out_call_platform_statisticsBusi_data_permission_organization",
    "systemType": SYSTEM_TYPE,
}


def _to_int(value: Any) -> int:
    try:
        return int(float(value or 0))
    except (TypeError, ValueError):
        return 0


def _to_float(value: Any) -> float:
    try:
        return round(float(value or 0), 2)
    except (TypeError, ValueError):
        return 0.0


def _parse_date(raw: str, default: date) -> date:
    text = (raw or "").strip()
    if not text:
        return default
    try:
        return datetime.strptime(text, DATE_FMT).date()
    except ValueError as exc:
        raise ValueError(f"日期格式不正确（应为 YYYY-MM-DD）：{text}") from exc


def _resolve_range(start: str, end: str, max_days: int) -> tuple[date, date]:
    end_date = _parse_date(end, date.today())
    start_date = _parse_date(start, end_date - timedelta(days=6))
    if start_date > end_date:
        start_date, end_date = end_date, start_date
    if (end_date - start_date).days > max_days:
        start_date = end_date - timedelta(days=max_days)
    return start_date, end_date


def _now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _normalize_dim(raw: str, allowed: tuple[str, ...]) -> str:
    dim = (raw or "STATS_CALL_JOB").strip().upper()
    if dim not in allowed:
        raise ValueError(f"不支持的统计维度：{dim}")
    return dim


def _normalize_tags(raw: Any) -> list[dict]:
    tags: list[dict] = []
    for item in raw or []:
        if not isinstance(item, dict):
            continue
        code = item.get("code")
        try:
            code = int(code)
        except (TypeError, ValueError):
            pass
        tags.append({"code": code, "name": str(item.get("name") or "")})
    return tags


def _build_intent(raw: Any, stats_dim: str, stats_id: str, start: date, end: date) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    tags = _normalize_tags(raw.get("intentLevelTagDetailList"))

    intent_rows = [row for row in (raw.get("intentLevel") or []) if isinstance(row, dict)]
    dates = [str(row.get("date") or "") for row in intent_rows]
    intent_series = []
    for tag in tags:
        code_key = str(tag["code"])
        values = [
            _to_int((row.get("column") or {}).get(code_key))
            for row in intent_rows
        ]
        # 与一知一致：全为 0 的意向级别不画线，但保留图例
        if not any(values):
            values = []
        intent_series.append({"code": tag["code"], "name": tag["name"], "data": values})

    rate_rows = [row for row in (raw.get("intentLevelRate") or []) if isinstance(row, dict)]
    ab_series = []
    for tag in tags[:2]:
        code_key = str(tag["code"])
        values = [
            _to_float((row.get("column") or {}).get(code_key))
            for row in rate_rows
        ]
        ab_series.append(
            {"code": tag["code"], "name": f"{tag['name']}客户占比", "data": values}
        )

    concern_raw = raw.get("customerConcern")
    concerns: list[dict] = []
    if isinstance(concern_raw, dict):
        concerns = [
            {"name": str(key), "value": _to_int(value)}
            for key, value in concern_raw.items()
        ]
        concerns.sort(key=lambda item: item["value"], reverse=True)

    return {
        "stats_dim": stats_dim,
        "stats_id": stats_id,
        "start": start.strftime(DATE_FMT),
        "end": end.strftime(DATE_FMT),
        "tags": tags,
        "dates": dates,
        "intent_series": intent_series,
        "ab_series": ab_series,
        "concerns": concerns,
        "fetched_at": _now_text(),
    }


def load_intent(
    stats_dim: str = "STATS_CALL_JOB",
    stats_id: str = "",
    start_date: str = "",
    end_date: str = "",
) -> dict:
    """意向分析：客户意向分布、客户关注点、A/B 类客户占比。"""
    dim = _normalize_dim(stats_dim, JOB_DIMS)
    sid = str(stats_id or "").strip()
    start, end = _resolve_range(start_date, end_date, MAX_RANGE_DAYS)

    key = f"business:v1:intent:{dim}:{sid}:{start}:{end}"

    def loader() -> dict:
        params = {
            "statsDim": dim,
            "statsId": sid,
            "startDate": start.strftime(DATE_FMT),
            "endDate": end.strftime(DATE_FMT),
            "systemType": SYSTEM_TYPE,
        }
        raw = tanyibot.get("/apiEngine/callStats/businessAnalysisInfo", params=params) or {}
        return _build_intent(raw, dim, sid, start, end)

    data, hit = cache.get_or_load(key, loader, BUSINESS_TTL)
    if not isinstance(data, dict):
        data = {}
    data["cached"] = hit
    return data


def _pick(values: list, index: int) -> Any:
    return values[index] if 0 <= index < len(values) and values[index] is not None else 0


def _build_hourly(
    raw: Any,
    stats_dim: str,
    stats_id: str,
    analysis_type: str,
    start: date,
    end: date,
) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    active = raw.get("activeHour") or []
    try:
        start_hour = max(0, min(23, int(active[0])))
        end_hour = max(0, min(23, int(active[1])))
    except (TypeError, ValueError, IndexError):
        start_hour, end_hour = 0, 23
    if end_hour < start_hour:
        start_hour, end_hour = end_hour, start_hour

    def seq(name: str) -> list:
        value = raw.get(name)
        return value if isinstance(value, list) else []

    calls = seq("taskCallTotalTimeList")
    answers = seq("answerCallTimeList")
    answer_rates = seq("answeredTaskRateTimeList")
    durations = seq("averageDurationTimeList")
    ab_rates = seq("customerABPercentTimeList")

    rows = []
    for hour in range(start_hour, end_hour + 1):
        rows.append(
            {
                "hour": hour,
                "label": f"{hour}:00-{hour + 1}:00",
                "call": _to_int(_pick(calls, hour)),
                "answer_call": _to_int(_pick(answers, hour)),
                "answer_rate": _to_float(_pick(answer_rates, hour)),
                "avg_duration": _to_float(_pick(durations, hour)),
                "ab_rate": _to_float(_pick(ab_rates, hour)),
            }
        )

    tags = _normalize_tags(raw.get("intentLevelTagDetailList"))
    fields = ("call", "answer_call", "answer_rate", "avg_duration", "ab_rate")
    maxes = {
        field: max((row[field] for row in rows), default=0)
        for field in fields
    }
    return {
        "stats_dim": stats_dim,
        "stats_id": stats_id,
        "analysis_info_type": analysis_type,
        "unit": "位" if analysis_type == "CUSTOMER" else "通",
        "start": start.strftime(DATE_FMT),
        "end": end.strftime(DATE_FMT),
        "rows": rows,
        "tags": tags,
        "first_tag": tags[0]["name"] if len(tags) > 0 else "--",
        "second_tag": tags[1]["name"] if len(tags) > 1 else "--",
        "maxes": maxes,
        "fetched_at": _now_text(),
    }


def load_hourly(
    stats_dim: str = "STATS_CALL_JOB",
    stats_id: str = "",
    start_date: str = "",
    end_date: str = "",
    analysis_info_type: str = "CALL",
) -> dict:
    """时段分析：按小时的外呼/接听/接听率/平均时长/重点占比。"""
    dim = _normalize_dim(stats_dim, HOURLY_DIMS)
    sid = str(stats_id or "").strip()
    if not sid:
        raise ValueError("请先选择任务、BOT 或线路")
    info_type = (analysis_info_type or "CALL").strip().upper()
    if info_type not in ANALYSIS_TYPES:
        raise ValueError(f"不支持的统计维度类型：{info_type}")
    start, end = _resolve_range(start_date, end_date, MAX_HOUR_RANGE_DAYS)

    key = f"business:v1:hourly:{dim}:{sid}:{start}:{end}:{info_type}"

    def loader() -> dict:
        params = {
            "statsDim": dim,
            "statsId": sid,
            "startDate": start.strftime(DATE_FMT),
            "endDate": end.strftime(DATE_FMT),
            "analysisInfoType": info_type,
            "systemType": SYSTEM_TYPE,
        }
        raw = tanyibot.get("/apiEngine/callStats/duringAnalysisInfo", params=params) or {}
        return _build_hourly(raw, dim, sid, info_type, start, end)

    data, hit = cache.get_or_load(key, loader, BUSINESS_TTL)
    if not isinstance(data, dict):
        data = {}
    data["cached"] = hit
    return data


def _load_provinces() -> list[dict]:
    raw = tanyibot.get(
        "/apiEngine/callStats/getProvinceList", params={"systemType": SYSTEM_TYPE}
    ) or []
    items = []
    for row in raw if isinstance(raw, list) else []:
        if not isinstance(row, dict) or not row.get("province"):
            continue
        items.append(
            {
                "province": str(row.get("province") or ""),
                "name": str(row.get("provinceName") or row.get("province") or ""),
            }
        )
    return items


def _cached_provinces() -> list[dict]:
    data, _hit = cache.get_or_load(
        "business:v1:provinces", _load_provinces, BUSINESS_TTL
    )
    return data if isinstance(data, list) else []


def load_provinces() -> dict:
    """归属地分析-按城市分析的所属省份下拉。"""
    return {"items": _cached_provinces(), "fetched_at": _now_text()}


def _build_location(
    raw: Any,
    scope: str,
    stats_dim: str,
    stats_id: str,
    province: str,
    start: date,
    end: date,
) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    rows = []
    for row in raw.get("locationAnalysis") or []:
        if not isinstance(row, dict):
            continue
        rows.append(
            {
                "province": str(row.get("province") or ""),
                "city": str(row.get("city") or ""),
                "location_rate": _to_float(row.get("locationRate")),
                "task_total_completed": _to_int(row.get("taskTotalCompleted")),
                "answered_call": _to_int(row.get("answeredCall")),
                "answered_call_rate": _to_float(row.get("answeredCallRate")),
                "intent_level_ab_rate": _to_float(row.get("intentLevelABRate")),
            }
        )
    return {
        "scope": scope,
        "stats_dim": stats_dim,
        "stats_id": stats_id,
        "province": province,
        "start": start.strftime(DATE_FMT),
        "end": end.strftime(DATE_FMT),
        "rows": rows,
        "fetched_at": _now_text(),
    }


def load_location(
    stats_dim: str = "STATS_CALL_JOB",
    stats_id: str = "",
    start_date: str = "",
    end_date: str = "",
    scope: str = "province",
    province: str = "",
) -> dict:
    """归属地分析：按省份 / 按城市。"""
    dim = _normalize_dim(stats_dim, JOB_DIMS)
    sid = str(stats_id or "").strip()
    mode = (scope or "province").strip().lower()
    if mode not in SCOPES:
        raise ValueError(f"不支持的归属地分析方式：{mode}")
    start, end = _resolve_range(start_date, end_date, MAX_RANGE_DAYS)

    province_enum = ""
    if mode == "city":
        province_enum = str(province or "").strip()
        if not province_enum:
            # 与一知一致：默认选中省份列表第一项
            items = _cached_provinces()
            if items:
                province_enum = items[0]["province"]

    cache_province = province_enum if mode == "city" else ""
    key = f"business:v1:location:{mode}:{dim}:{sid}:{start}:{end}:{cache_province}"

    def loader() -> dict:
        params = {
            "statsDim": dim,
            "startDate": start.strftime(DATE_FMT),
            "endDate": end.strftime(DATE_FMT),
            "systemType": SYSTEM_TYPE,
        }
        if sid:
            params["statsId"] = sid
        if province_enum:
            params["provinceEnum"] = province_enum
        raw = tanyibot.get(
            "/apiEngine/callStats/businessLocationAnalysisInfo", params=params
        ) or {}
        return _build_location(raw, mode, dim, sid, province_enum, start, end)

    data, hit = cache.get_or_load(key, loader, BUSINESS_TTL)
    if not isinstance(data, dict):
        data = {}
    data["cached"] = hit
    return data


def _safe_options(key: str, loader) -> list[dict]:
    try:
        data, _hit = cache.get_or_load(key, loader, OPTIONS_TTL)
    except Exception:  # noqa: BLE001
        log.warning("商机分析下拉选项加载失败 key=%s", key, exc_info=True)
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


def _load_bot_options() -> list[dict]:
    raw = tanyibot.post(
        "/apiDialogFlow/dialogFlow/getDialogFlowInfoList",
        json_body={"pageNum": 1, "pageSize": 100, "published": True},
    ) or {}
    content = raw.get("content") if isinstance(raw, dict) else []
    items = []
    for row in content or []:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        items.append(
            {
                "id": str(row.get("id")),
                "name": str(row.get("name") or f"BOT-{row.get('id')}"),
            }
        )
    return items


def _load_line_options() -> list[dict]:
    raw = tanyibot.get(
        "/apiEngine/tenantPhoneNumber/list", params={"enabledStatus": 1}
    ) or []
    items = []
    for row in raw if isinstance(raw, list) else []:
        if not isinstance(row, dict) or row.get("phoneNumberId") is None:
            continue
        line_id = str(row.get("phoneNumberId"))
        name = row.get("phoneShowName") or row.get("phoneNumber") or f"线路-{line_id}"
        items.append({"id": line_id, "name": str(name)})
    return items


def load_options(keyword: str = "") -> dict:
    """筛选区下拉：任务名 / BOT名 / 线路名（任务支持按名称远程搜索）。"""
    keyword = (keyword or "").strip()
    return {
        "tasks": _safe_options(
            f"business:options:tasks:{keyword}",
            lambda: _load_task_options(keyword),
        ),
        "bots": _safe_options("business:options:bots", _load_bot_options),
        "lines": _safe_options("business:options:lines", _load_line_options),
    }
