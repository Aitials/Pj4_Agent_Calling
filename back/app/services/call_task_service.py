"""呼叫任务服务：列表、详情、创建、编辑、启动、暂停。

接口来源：
- 列表  GET   /apiEngine/robotCallJob/listForCollection（Cookie）
- 详情  GET   /apiEngine/robotCallJob/getById（Cookie）
- 统计  GET   /apiEngine/callStats/callJobFullStatsInfo（Cookie）
- 创建  POST  /apiEngine/robotCallJob/create（Cookie）
- 编辑  PATCH /apiEngine/robotCallJob/modify（Cookie）
- 启动  POST  /apiOpen/v1/job/start（openapi）
- 暂停  POST  /apiOpen/v1/job/pause（openapi）
"""

from __future__ import annotations

import logging
import time
from datetime import datetime

from app.clients import aicc_options, tanyibot, tanyibot_openapi
from app.core import cache
from app.core.aicc_enums import (
    ACTIVE_TASK_STATUSES,
    CALL_RESULT_LABELS,
    ENDED_TASK_STATUSES,
    PAUSED_TASK_STATUSES,
    STARTABLE_TASK_STATUSES,
    TASK_STATUS_LABELS,
)

log = logging.getLogger("call_task_service")

SYSTEM_TYPE = "CALL_OUT"
LIST_TTL = 30
DETAIL_TTL = 60
PAUSABLE_STATUSES = {"IN_PROCESS", "IN_QUEUE", "RUNNABLE"}
VERSION_KEY = "calltask:version"

DAYS = ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"]
MODES = ("MANUAL", "AUTO")

ORDER_TYPES = {
    "CREATE_TIME": "按创建时间排序",
    "LAST_EDIT_TIME": "按最近更新排序",
    "DRAG_SORT": "按拖拽排序",
}

STATUS_FILTERS = {
    "ALL": ("", "全部（不含已归档）"),
    "NOT_STARTED": ("NOT_STARTED", "未开始"),
    "RUNNING": ("IN_QUEUE,IN_PROCESS,RUNNABLE", "进行中 / 排队"),
    "PAUSED": (
        "USER_PAUSE,SYSTEM_SUSPENDED,MAINTAIN,WAITING_FOR_REDIAL",
        "已暂停 / 系统暂停",
    ),
    "COMPLETED": ("COMPLETED", "已完成"),
    "TERMINATE": ("TERMINATE", "已终止"),
}

_DAY_ALIASES = {
    "周一": "MONDAY", "星期一": "MONDAY", "礼拜一": "MONDAY",
    "周二": "TUESDAY", "星期二": "TUESDAY", "礼拜二": "TUESDAY",
    "周三": "WEDNESDAY", "星期三": "WEDNESDAY", "礼拜三": "WEDNESDAY",
    "周四": "THURSDAY", "星期四": "THURSDAY", "礼拜四": "THURSDAY",
    "周五": "FRIDAY", "星期五": "FRIDAY", "礼拜五": "FRIDAY",
    "周六": "SATURDAY", "星期六": "SATURDAY", "礼拜六": "SATURDAY",
    "周日": "SUNDAY", "周天": "SUNDAY", "星期日": "SUNDAY", "星期天": "SUNDAY",
    "礼拜日": "SUNDAY",
}


def normalize_time(raw: str, label: str) -> str:
    text = (raw or "").strip()
    if not text:
        raise ValueError(f"{label}不能为空")
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            return datetime.strptime(text, fmt).strftime("%H:%M:%S")
        except ValueError:
            continue
    raise ValueError(f"{label}格式不正确（{text}），请用 HH:MM:SS")


def normalize_days(raw: list[str] | str) -> list[str]:
    if isinstance(raw, str):
        raw = [part for part in raw.replace("，", ",").split(",") if part.strip()]
    if not raw:
        raise ValueError("拨打星期不能为空")
    picked: set[str] = set()
    for item in raw:
        text = str(item or "").strip()
        if not text:
            continue
        upper = text.upper()
        day = upper if upper in DAYS else _DAY_ALIASES.get(text)
        if day:
            picked.add(day)
    if not picked:
        raise ValueError("拨打星期不能为空")
    return [day for day in DAYS if day in picked]


def load_active_lines() -> dict[str, list[dict]]:
    return tanyibot.get("/apiEngine/tenantPhoneNumber/getActive") or {}


def check_lines(
    ids: list[int],
    phone_type: str,
    lines_by_type: dict[str, list[dict]] | None = None,
) -> tuple[list[dict], int]:
    if not ids:
        raise ValueError("主叫线路不能为空")

    data = lines_by_type if lines_by_type is not None else load_active_lines()
    lines = data.get(phone_type) or []
    by_id = {
        int(line["tenantPhoneNumberId"]): line
        for line in lines
        if line.get("tenantPhoneNumberId") is not None
    }

    problems: list[str] = []
    usable: list[dict] = []
    for pid in ids:
        line = by_id.get(int(pid))
        if not line:
            problems.append(f"{pid} 不在 {phone_type} 的可用线路中")
            continue
        if not line.get("supportCallOut"):
            problems.append(f"{pid} 不支持外呼")
            continue
        if line.get("stopStatus"):
            problems.append(f"{pid} 已停机")
            continue
        if line.get("enabledStatus") != 1:
            problems.append(f"{pid} 未启用")
            continue
        usable.append(line)

    if problems:
        raise ValueError("；".join(problems))

    limits = [
        int(line.get("concurrenceLimit") or 0)
        for line in usable
        if int(line.get("concurrenceLimit") or 0) > 0
    ]
    return usable, (min(limits) if limits else 0)


def line_type_of(ids: list[int], lines_by_type: dict[str, list[dict]] | None = None) -> str:
    data = lines_by_type if lines_by_type is not None else load_active_lines()
    for phone_type, lines in data.items():
        for line in lines or []:
            if int(line.get("tenantPhoneNumberId") or 0) in ids:
                return phone_type
    raise ValueError(f"线路 {ids} 不在任何可用分组中")


def _extract_job_id(data) -> int | None:
    if isinstance(data, int):
        return data
    if isinstance(data, dict):
        for key in ("robotCallJobId", "id"):
            value = data.get(key)
            if isinstance(value, int):
                return value
        inner = data.get("robotCallJob")
        if isinstance(inner, dict) and isinstance(inner.get("robotCallJobId"), int):
            return inner["robotCallJobId"]
    return None

DAY_LABELS = {
    "MONDAY": "周一",
    "TUESDAY": "周二",
    "WEDNESDAY": "周三",
    "THURSDAY": "周四",
    "FRIDAY": "周五",
    "SATURDAY": "周六",
    "SUNDAY": "周日",
}


def _int(value) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _float(value) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def status_label(status: str) -> str:
    return TASK_STATUS_LABELS.get((status or "").upper(), status or "-")


def _version() -> str:
    return cache.get(VERSION_KEY) or "0"


def _bump_version() -> None:
    cache.set(VERSION_KEY, str(time.time_ns()), 86400)


def _normalize_folder(row: dict) -> dict:
    children = row.get("children") or row.get("subFolders") or []
    return {
        "id": str(
            row.get("robotCallJobFolderId")
            or row.get("folderId")
            or row.get("id")
            or ""
        ),
        "name": row.get("name") or row.get("folderName") or row.get("title") or "未命名文件夹",
        "children": [
            _normalize_folder(item) for item in children if isinstance(item, dict)
        ],
    }


def _normalize_task(row: dict) -> dict:
    status = str(row.get("status") or "")
    return {
        "id": _int(row.get("robotCallJobId")),
        "name": row.get("name") or f"任务-{row.get('robotCallJobId')}",
        "status": status,
        "status_label": status_label(status),
        "dialog_flow_name": row.get("dialogFlowName") or "",
        "task_count": _int(row.get("taskCount")),
        "robot_count": _int(row.get("robotCount")),
        "create_time": row.get("createTime") or "",
        "next_start": row.get("nextStartDatetime") or "",
        "organization": row.get("organizationName") or "",
        "priority": _int(row.get("priority")),
        "folder_id": str(row.get("folderId") or ""),
        "can_start": status in STARTABLE_TASK_STATUSES,
        "can_pause": status in PAUSABLE_STATUSES,
    }


def _intent_rows(stats: dict) -> list[dict]:
    counts = stats.get("intentLevel") or {}
    names = {
        _int(row.get("code")): row.get("name") or f"{row.get('code')} 级"
        for row in (stats.get("intentLevelTagDetailList") or [])
        if isinstance(row, dict)
    }
    total = sum(_int(value) for value in counts.values())
    rows = []
    for key, value in counts.items():
        count = _int(value)
        if count <= 0:
            continue
        code = _int(key)
        rows.append(
            {
                "name": names.get(code, f"{code} 级"),
                "count": count,
                "share": round(count / total * 100, 1) if total else 0.0,
            }
        )
    rows.sort(key=lambda item: item["count"], reverse=True)
    return rows


def _count_rows(counts, labels: dict | None = None) -> list[dict]:
    total = sum(_int(value) for value in (counts or {}).values())
    rows = []
    for key, value in (counts or {}).items():
        count = _int(value)
        if count <= 0:
            continue
        name = (labels or {}).get(str(key).upper(), str(key))
        rows.append(
            {
                "name": name,
                "count": count,
                "share": round(count / total * 100, 1) if total else 0.0,
            }
        )
    rows.sort(key=lambda item: item["count"], reverse=True)
    return rows


def _normalize_detail(data: dict, stats: dict) -> dict:
    job = data.get("robotCallJob") or {}
    status = str(job.get("status") or "")
    lines = [
        {
            "id": _int(item.get("tenantPhoneNumberId") or item.get("phoneNumberId")),
            "name": item.get("phoneName") or "",
            "phone": item.get("phoneNumber") or "",
            "type": item.get("phoneType") or "",
        }
        for item in (data.get("jobPhoneNumberList") or [])
        if isinstance(item, dict)
    ]
    total = _int(stats.get("totalTask"))
    completed = _int(stats.get("taskTotalCompleted"))
    filtered = _int(stats.get("filteredTaskTotalCount"))
    percent = _float(stats.get("taskProgress"))
    if not percent and total:
        percent = completed / total * 100
    answered = _int(stats.get("answeredTask"))
    duration_total = _float(stats.get("chatDurationTotal"))
    intents = _intent_rows(stats)
    return {
        "id": _int(job.get("robotCallJobId") or data.get("robotCallJobId")),
        "name": job.get("name") or "",
        "status": status,
        "status_label": status_label(status),
        "dialog_flow_id": _int(job.get("dialogFlowId")),
        "dialog_flow_name": data.get("dialogFlowName") or job.get("dialogFlowName") or "",
        "phone_number_ids": [line["id"] for line in lines if line["id"]],
        "lines": lines,
        "concurrency": _int(job.get("concurrencyQuota") or job.get("baseConcurrencyQuota")),
        "robot_count": _int(job.get("robotCount") or job.get("baseRobotCount")),
        "daily_start": job.get("dailyStartTime") or "",
        "daily_end": job.get("dailyEndTime") or "",
        "days": [str(item).upper() for item in (job.get("daysOfWeek") or [])],
        "mode": job.get("mode") or "",
        "priority": _int(job.get("priority")),
        "description": job.get("description") or "",
        "created_by": data.get("createdByUserName") or "",
        "create_time": job.get("createTime") or "",
        "next_start": job.get("nextStartDatetime") or "",
        "can_start": status in STARTABLE_TASK_STATUSES,
        "can_pause": status in PAUSABLE_STATUSES,
        "progress": {
            "total": total,
            "completed": completed,
            "filtered": filtered,
            "percent": round(percent, 1),
        },
        "stats": {
            "call_total": _int(stats.get("taskCallTotal")),
            "answered": answered,
            "answer_rate": round(_float(stats.get("answeredRate")), 1),
            "avg_duration": round(duration_total / answered, 1) if answered else 0,
            "last_call_date": stats.get("lastCallOutDate") or "",
            "intent_total": sum(item["count"] for item in intents),
            "filtered_rate": round(_float(stats.get("filteredRate")), 1),
        },
        "intents": intents,
        "dial_result": _count_rows(stats.get("dialResult"), CALL_RESULT_LABELS),
        "customer_concern": _count_rows(stats.get("customerConcern")),
    }


def list_tasks(
    *,
    page: int = 1,
    page_size: int = 20,
    keyword: str = "",
    status: str = "ALL",
    folder_id: str = "",
    order_type: str = "CREATE_TIME",
    refresh: bool = False,
) -> dict:
    page = max(1, int(page or 1))
    page_size = max(1, min(100, int(page_size or 20)))
    status_key = (status or "ALL").upper()
    status_set = (STATUS_FILTERS.get(status_key) or ("", ""))[0]
    order = order_type if order_type in ORDER_TYPES else "CREATE_TIME"

    key = (
        f"calltask:list:{_version()}:{page}:{page_size}:{status_key}:"
        f"{folder_id or ''}:{order}:{(keyword or '').strip()}"
    )
    if refresh:
        cache.delete(key)

    def loader() -> dict:
        data = tanyibot.get(
            "/apiEngine/robotCallJob/listForCollection",
            params={
                "enableTop": "false",
                "folderId": folder_id or "",
                "name": (keyword or "").strip(),
                "statusSet": status_set,
                "orderType": order,
                "jobIds": "",
                "systemType": SYSTEM_TYPE,
                "pageNum": page,
                "pageSize": page_size,
            },
        ) or {}
        info = data.get("simplePageInfo") or {}
        items = [
            _normalize_task(row)
            for row in (info.get("content") or [])
            if isinstance(row, dict) and row.get("robotCallJobId")
        ]
        items = [item for item in items if item["status"] != "ARCHIVED"]
        return {
            "items": items,
            "page": page,
            "page_size": page_size,
            "total": _int(info.get("totalElements")),
            "pages": _int(info.get("pages")),
            "folders": [
                _normalize_folder(row)
                for row in (data.get("folders") or [])
                if isinstance(row, dict)
            ],
            "job_count": _int(data.get("jobCnt")),
        }

    data, hit = cache.get_or_load(key, loader, LIST_TTL)
    return {**(data or {}), "cached": hit}


def _fetch_raw(job_id: int) -> dict:
    data = tanyibot.get(
        "/apiEngine/robotCallJob/getById",
        params={"robotCallJobId": int(job_id), "systemType": SYSTEM_TYPE},
    ) or {}
    if not data.get("robotCallJob"):
        raise ValueError(f"任务 {job_id} 不存在或无权访问")
    return data


def get_task(job_id: int, refresh: bool = False) -> dict:
    job_id = int(job_id)
    key = f"calltask:detail:{job_id}"
    if refresh:
        cache.delete(key)

    def loader() -> dict:
        data = _fetch_raw(job_id)
        stats = tanyibot.get(
            "/apiEngine/callStats/callJobFullStatsInfo",
            params={"robotCallJobId": job_id, "systemType": SYSTEM_TYPE},
        ) or {}
        return {"task": _normalize_detail(data, stats)}

    data, hit = cache.get_or_load(key, loader, DETAIL_TTL)
    return {**(data or {}), "cached": hit}


def options() -> dict:
    lines = []
    for phone_type, rows in (aicc_options.phone_lines() or {}).items():
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            line_id = _int(row.get("tenantPhoneNumberId"))
            if not line_id:
                continue
            lines.append(
                {
                    "id": line_id,
                    "name": row.get("phoneName") or row.get("phoneNumber") or str(line_id),
                    "phone": row.get("phoneNumber") or "",
                    "type": phone_type,
                    "enabled": row.get("enabledStatus") == 1,
                    "support_out": bool(row.get("supportCallOut")),
                    "stopped": bool(row.get("stopStatus")),
                }
            )
    return {
        "statuses": [
            {"value": key, "label": value[1]} for key, value in STATUS_FILTERS.items()
        ],
        "orders": [{"value": key, "label": label} for key, label in ORDER_TYPES.items()],
        "dialog_bots": aicc_options.dialog_bot_allowlist(),
        "lines": lines,
        "days": [{"value": day, "label": DAY_LABELS[day]} for day in DAYS],
        "modes": [
            {"value": "MANUAL", "label": "手动启动"},
            {"value": "AUTO", "label": "自动启动"},
        ],
    }


def _prepare_payload(payload: dict) -> dict:
    name = (payload.get("name") or "").strip()
    if not name:
        raise ValueError("任务名称不能为空")

    dialog_flow_id = _int(payload.get("dialog_flow_id"))
    if dialog_flow_id <= 0:
        raise ValueError("请选择话术 BOT")

    concurrency = _int(payload.get("concurrency_quota"))
    if concurrency < 1:
        raise ValueError("并发数必须大于等于 1")

    robots = _int(payload.get("robot_count"))
    if robots < 1:
        raise ValueError("BOT 数量必须大于等于 1")

    start_time = normalize_time(payload.get("daily_start_time") or "", "每日开始时间")
    end_time = normalize_time(payload.get("daily_end_time") or "", "每日结束时间")
    if start_time >= end_time:
        raise ValueError("每日开始时间必须早于结束时间")

    days = normalize_days(payload.get("days_of_week") or [])
    mode = (payload.get("mode") or "MANUAL").strip().upper()
    if mode not in MODES:
        raise ValueError("启动方式只能是 MANUAL 或 AUTO")

    ids = [_int(item) for item in (payload.get("phone_number_ids") or [])]
    ids = [item for item in ids if item > 0]
    if not ids:
        raise ValueError("请选择主叫线路")

    lines_by_type = load_active_lines()
    phone_type = line_type_of(ids, lines_by_type)
    _usable, limit = check_lines(ids, phone_type, lines_by_type)
    if limit and concurrency > limit:
        raise ValueError(f"并发数 {concurrency} 超过线路并发上限 {limit}")

    return {
        "name": name,
        "dialog_flow_id": dialog_flow_id,
        "concurrency": concurrency,
        "robots": robots,
        "start_time": start_time,
        "end_time": end_time,
        "days": days,
        "mode": mode,
        "phone_type": phone_type,
        "ids": ids,
        "priority": _int(payload.get("priority") or 100),
        "description": (payload.get("description") or "").strip(),
    }


def create_task(payload: dict) -> dict:
    values = _prepare_payload(payload)
    if tanyibot.get(
        "/apiEngine/robotCallJob/checkName",
        params={"name": values["name"], "systemType": SYSTEM_TYPE},
    ):
        raise ValueError(f"任务名「{values['name']}」已存在，请换一个名称")

    body = {
        "concurrencyQuota": values["concurrency"],
        "jobPhoneNumberIdList": values["ids"],
        "robotCallJob": {
            "name": values["name"],
            "dialogFlowId": values["dialog_flow_id"],
            "phoneType": values["phone_type"],
            "mode": values["mode"],
            "robotCount": values["robots"],
            "baseRobotCount": values["robots"],
            "baseConcurrencyQuota": values["concurrency"],
            "concurrencyQuota": values["concurrency"],
            "dailyStartTime": values["start_time"],
            "dailyEndTime": values["end_time"],
            "daysOfWeek": values["days"],
            "onWorkingDays": False,
            "priority": values["priority"],
            "description": values["description"],
            "robotCallJobType": "COMMON",
            "redialTimes": 0,
            "redialInterval": 0,
            "redialCondition": [],
            "csStaffGroupId": 0,
            "transferPhoneChooseType": "POLLING",
            "csDistributionMethod": "FREE",
            "smsTemplateId": 0,
            "smsPushType": "EVERY_PUSH",
            "enableElasticRobot": False,
            "customerWhiteGroupIds": [],
        },
    }
    data = tanyibot.post("/apiEngine/robotCallJob/create", body)
    job_id = _extract_job_id(data)
    _bump_version()
    return {"id": job_id, "message": "任务已创建", "name": values["name"]}


def update_task(job_id: int, payload: dict) -> dict:
    job_id = int(job_id)
    values = _prepare_payload(payload)
    data = _fetch_raw(job_id)
    job = dict(data.get("robotCallJob") or {})
    job.update(
        {
            "robotCallJobId": job_id,
            "name": values["name"],
            "dialogFlowId": values["dialog_flow_id"],
            "phoneType": values["phone_type"],
            "mode": values["mode"],
            "robotCount": values["robots"],
            "baseRobotCount": values["robots"],
            "concurrencyQuota": values["concurrency"],
            "baseConcurrencyQuota": values["concurrency"],
            "dailyStartTime": values["start_time"],
            "dailyEndTime": values["end_time"],
            "daysOfWeek": values["days"],
            "priority": values["priority"],
            "description": values["description"],
        }
    )
    body = {
        "concurrencyQuota": values["concurrency"],
        "jobPhoneNumberIdList": values["ids"],
        "robotCallJob": job,
    }
    tanyibot.request("PATCH", "/apiEngine/robotCallJob/modify", json_body=body)
    _bump_version()
    cache.delete(f"calltask:detail:{job_id}")
    return {"id": job_id, "message": "任务已更新", "name": values["name"]}


def start_task(job_id: int) -> dict:
    job_id = int(job_id)
    task = get_task(job_id, refresh=True)["task"]
    status = task["status"]
    if status in ACTIVE_TASK_STATUSES or status == "RUNNABLE":
        return {"changed": False, "status": status, "message": "任务已经在运行中"}
    if status in ENDED_TASK_STATUSES:
        raise ValueError(f"任务状态为 {status_label(status)}，不能再次启动")
    if status not in STARTABLE_TASK_STATUSES:
        raise ValueError(f"任务状态为 {status_label(status)}，暂时不能启动")

    tanyibot_openapi.post("/apiOpen/v1/job/start", json_body={"robotCallJobId": job_id})
    _bump_version()
    cache.delete(f"calltask:detail:{job_id}")
    latest = get_task(job_id, refresh=True)["task"]
    return {"changed": True, "status": latest["status"], "message": "启动指令已提交"}


def pause_task(job_id: int) -> dict:
    job_id = int(job_id)
    task = get_task(job_id, refresh=True)["task"]
    status = task["status"]
    if status in PAUSED_TASK_STATUSES:
        return {"changed": False, "status": status, "message": "任务已经是暂停状态"}
    if status not in PAUSABLE_STATUSES:
        raise ValueError(f"任务状态为 {status_label(status)}，当前不可暂停")

    tanyibot_openapi.post("/apiOpen/v1/job/pause", json_body={"robotCallJobId": job_id})
    _bump_version()
    cache.delete(f"calltask:detail:{job_id}")
    latest = get_task(job_id, refresh=True)["task"]
    return {"changed": True, "status": latest["status"], "message": "暂停指令已提交"}
