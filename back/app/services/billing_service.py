"""计费汇总数据服务。

对应页面：`/active-callout-center/billing`
- 通话费用（线路维度）：/apiEngine/callStats/callCostStatsInfo
- 通话费用（任务维度）：callCostChatByTask + callCostListByTask
- 话单详情：/apiEngine/callCost/infoList
- 短信费用：/apiEngine/smsStats/smsStats
- 线路余量：/apiEngine/costList/getAccountFare

所有只读结果统一走 Redis（`app.core.cache`）缓存 10 分钟，
同一筛选条件重复打开页面不会重复打一知接口。
"""

from __future__ import annotations

from datetime import date
from typing import Any

from app.clients import tanyibot
from app.core import cache
from app.core.aicc_enums import CALL_RESULT_LABELS

SYSTEM_TYPE = "CALL_OUT"
DATE_FMT = "%Y-%m-%d"
BILLING_TTL = cache.DASHBOARD_TTL

CHART_KEYS = {0: "answeredCallList", 1: "billChatTimeList", 2: "callCostList"}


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
    return date.fromisoformat(raw)


def _load(key: str, loader, ttl: int = BILLING_TTL):
    data, _hit = cache.get_or_load(key, loader, ttl)
    return data


def _date_params(start: date, end: date, type_: int, task_id: str, phone_id: str, user_id: str) -> dict:
    return {
        "userId": user_id or "",
        "type": type_,
        "robotCallTaskId": task_id or "",
        "phoneNumberId": phone_id or "",
        "startDate": start.strftime(DATE_FMT),
        "endDate": end.strftime(DATE_FMT),
        "systemType": SYSTEM_TYPE,
    }


def load_stats(start: date, end: date, type_: int, task_id: str, phone_id: str, user_id: str) -> dict:
    key = f"billing:stats:{start}:{end}:{type_}:{task_id}:{phone_id}:{user_id}"
    return _load(
        key,
        lambda: tanyibot.get(
            "/apiEngine/callStats/callCostStatsInfo",
            params=_date_params(start, end, type_, task_id, phone_id, user_id),
        )
        or {},
    )


def load_task_chart(start: date, end: date, type_: int, task_id: str, phone_id: str, user_id: str) -> dict:
    key = f"billing:task-chart:{start}:{end}:{type_}:{task_id}:{phone_id}:{user_id}"
    return _load(
        key,
        lambda: tanyibot.get(
            "/apiEngine/callStats/callCostChatByTask",
            params=_date_params(start, end, type_, task_id, phone_id, user_id),
        )
        or {},
    )


def load_task_list(
    page: int, page_size: int, start: date, end: date, type_: int, task_id: str, user_id: str
) -> dict:
    key = f"billing:task-list:{page}:{page_size}:{start}:{end}:{type_}:{task_id}:{user_id}"
    params = _date_params(start, end, type_, task_id, "", user_id)
    params.update({"pageNum": page, "pageSize": page_size})
    return _load(
        key,
        lambda: tanyibot.get("/apiEngine/callStats/callCostListByTask", params=params) or {},
    )


def _sum_items(items: Any, key: str) -> float:
    if not isinstance(items, list):
        return 0.0
    return sum(to_float(item.get(key)) for item in items if isinstance(item, dict))


def _chart_from_map(raw: dict, type_: int) -> list[dict]:
    chart_key = CHART_KEYS.get(type_, "answeredCallList")
    if not isinstance(raw, dict):
        return []
    scale = 1000 if type_ == 2 else 1
    return [
        {"date": day, "value": round(_sum_items(raw.get(day), chart_key) / scale, 2)}
        for day in sorted(raw.keys())
    ]


def _local_label(local: Any) -> str:
    if local is True:
        return "外呼本地"
    if local is False:
        return "外呼外地"
    return "-"


def _line_row(row: dict) -> dict:
    name = row.get("phoneNumberName") or ""
    number = row.get("phoneNumber") or ""
    line = f"{name}-{number}" if name and number else (number or name or "-")
    return {
        "date": row.get("localDate") or "-",
        "line": line,
        "type": _local_label(row.get("local")),
        "answered": to_int(row.get("answeredCall")),
        "line_price": round(to_float(row.get("aiFare")) / 1000, 4),
        "bill_price": round(to_float(row.get("extensionFare")) / 1000, 4),
        "bill_count": to_int(row.get("billRingDuration")),
        "duration": round(to_float(row.get("billChatTimeList")), 2),
        "cost": round(to_float(row.get("callCostList")) / 1000, 2),
    }


def _task_row(row: dict) -> dict:
    return {
        "date": row.get("localDate") or row.get("date") or "-",
        "task": row.get("taskName") or "-",
        "answered": to_int(row.get("answeredCall")),
        "duration": round(to_float(row.get("billChatTimeList")), 2),
        "cost": round(to_float(row.get("callCostList")) / 1000, 2),
    }


def load_overview(
    dim: str, type_: int, start: date, end: date, task_id: str, phone_id: str, user_id: str
) -> dict:
    """dim=line 走线路汇总；dim=task 走任务维度。

    `type_` 是外呼业务类型（0=AI外呼），不是图表指标；
    接听数/计费时长/费用三个指标由同一份响应在本地拆出，切指标不再重复请求。
    """
    if dim == "task":
        chart_raw = load_task_chart(start, end, type_, task_id, phone_id, user_id)
        page = load_task_list(1, 100, start, end, type_, task_id, user_id)
        rows = [_task_row(row) for row in (page.get("content") or []) if isinstance(row, dict)]
        raw_map = chart_raw.get("callCostStatsPhoneNumberChat") or {}
        total = to_int(page.get("totalElements"))
    else:
        stats = load_stats(start, end, type_, task_id, phone_id, user_id)
        raw_map = stats.get("callCostStatsPhoneNumberChat") or {}
        rows = [
            _line_row(row)
            for row in (stats.get("callCostStatsPhoneNumberList") or [])
            if isinstance(row, dict)
        ]
        total = len(rows)

    charts = {
        "answered": _chart_from_map(raw_map, 0),
        "duration": _chart_from_map(raw_map, 1),
        "cost": _chart_from_map(raw_map, 2),
    }
    return {
        "dim": dim,
        "type": type_,
        "chart": charts["answered"],
        "charts": charts,
        "rows": rows,
        "total": total,
        "summaries": {
            key: round(sum(item["value"] for item in series), 2)
            for key, series in charts.items()
        },
    }


def load_call_details(
    page: int,
    page_size: int,
    begin: date,
    end: date,
    phone: str,
    task_id: str,
    user_id: str,
    model: str,
) -> dict:
    key = f"billing:details:v2:{page}:{page_size}:{begin}:{end}:{phone}:{task_id}:{user_id}:{model}"
    params = {
        "pageNum": page,
        "pageSize": page_size,
        "callOutModel": model or "ALL",
        "robotCallJobId": task_id or "",
        "tenantPhoneNumberId": "",
        "type": 0,
        "beginDate": begin.strftime(DATE_FMT),
        "endDate": end.strftime(DATE_FMT),
        "systemType": SYSTEM_TYPE,
    }
    if phone:
        params["calledPhoneNumber"] = phone
    if user_id:
        params["userId"] = user_id

    data = _load(
        key,
        lambda: tanyibot.get("/apiEngine/callCost/infoList", params=params) or {},
    )
    rows = []
    for row in data.get("content") or []:
        if not isinstance(row, dict):
            continue
        status = str(row.get("resultStatus") or "")
        rows.append(
            {
                "record_id": row.get("callRecordId") or "-",
                "customer": row.get("customerPersonName") or "-",
                "phone": row.get("calledPhoneNumber") or "-",
                "task": row.get("taskName") or row.get("robotCallJobName") or "-",
                "call_time": row.get("callTime") or row.get("createTime") or "-",
                "line": row.get("phoneNumberName") or row.get("callingPhoneNumberName") or "-",
                "status": CALL_RESULT_LABELS.get(status, status or "-"),
                "chat_duration": to_int(row.get("chatDuration")),
                "ring_duration": to_int(row.get("ringDuration")),
                "bill_duration": round(to_float(row.get("billChatDuration")), 2),
                "cost": round(to_float(row.get("callCost")) / 1000, 2),
            }
        )
    return {"rows": rows, "total": to_int(data.get("totalElements"))}


def load_sms(start: date, end: date, task_ids: str) -> list[dict]:
    key = f"billing:sms:{start}:{end}:{task_ids}"
    data = _load(
        key,
        lambda: tanyibot.get(
            "/apiEngine/smsStats/smsStats",
            params={
                "type": "INTENT",
                "startDate": start.strftime(DATE_FMT),
                "endDate": end.strftime(DATE_FMT),
                "robotCallJobIds": task_ids or "",
                "smsType": "SMS",
                "systemType": SYSTEM_TYPE,
            },
        )
        or [],
    )
    rows: list[dict] = []
    source = data if isinstance(data, list) else (data.get("smsCostInfoList") or [])
    for row in source:
        if not isinstance(row, dict):
            continue
        rows.append(
            {
                "date": row.get("date") or "-",
                "bill_count": to_int(row.get("smsBillCount")),
                "refund_count": to_int(row.get("smsRefundCount")),
                "cost": round(to_float(row.get("smsCost2")) / 1000, 4),
                "refund": round(to_float(row.get("smsRefund")) / 1000, 4),
            }
        )
    return rows


def load_fare() -> dict:
    def loader():
        data = tanyibot.get("/apiEngine/costList/getAccountFare", params={"systemType": SYSTEM_TYPE}) or {}
        lines = []
        for row in (data.get("phoneNumberAccountFareList") or []):
            if not isinstance(row, dict):
                continue
            name = row.get("phoneNumberName") or ""
            number = row.get("phoneNumber") or ""
            lines.append(
                {
                    "line": f"{name}-{number}" if name and number else (number or name or "-"),
                    "balance": round(to_float(row.get("phoneNumberAccountFare")), 2),
                }
            )
        return {
            "lines": lines,
            "message_balance": round(to_float(data.get("messageAccountFare")), 2),
            "total": round(to_float(data.get("total")), 2),
        }

    return _load("billing:fare", loader)


def load_options() -> dict:
    def loader():
        lines_raw = tanyibot.get(
            "/apiEngine/tenantPhoneNumber/list", params={"systemType": SYSTEM_TYPE}
        ) or []
        jobs_raw = tanyibot.get(
            "/apiEngine/robotCallJob/list",
            params={"pageSize": 99, "systemType": SYSTEM_TYPE},
        ) or []
        jobs = jobs_raw.get("content") if isinstance(jobs_raw, dict) else jobs_raw
        return {
            "lines": [
                {
                    "id": row.get("phoneNumberId"),
                    "name": row.get("phoneName") or row.get("phoneNumber") or "-",
                }
                for row in (lines_raw or [])
                if isinstance(row, dict)
            ],
            "tasks": [
                {"id": row.get("robotCallJobId"), "name": row.get("name") or "-"}
                for row in (jobs or [])
                if isinstance(row, dict)
            ],
        }

    return _load("billing:options", loader)
