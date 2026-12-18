"""呼叫任务服务：列表、详情、创建、编辑、启动、暂停。

接口来源：
- 列表  GET   /apiOpen/v1/job/getJobs（openapi）
- 进度  POST  /apiOpen/v1/job/getJobStatsInfoList（openapi）
- 详情  GET   /apiOpen/v1/job/getJobDetail（openapi）
- 统计  GET   /apiOpen/v1/job/getJobStats（openapi）
- 查重  GET   /apiOpen/v1/job/getJobs?name=（openapi）
- 创建  POST  /apiOpen/v1/job/create（openapi）
- 启动  POST  /apiOpen/v1/job/start（openapi）
- 暂停  POST  /apiOpen/v1/job/pause（openapi）
- 编辑  PATCH /apiEngine/robotCallJob/modify（Cookie，暂保留）
- 未呼/已呼/过滤/短信明细/操作日志等其他标签页暂保留 Cookie
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from datetime import datetime

from app.clients import aicc_options, tanyibot, tanyibot_openapi
from app.core import cache
from app.core.aicc_enums import (
    ACTIVE_TASK_STATUSES,
    CALL_RESULT_LABELS,
    ENDED_TASK_STATUSES,
    LOG_OPERATION_TYPE_LABELS,
    PAUSED_TASK_STATUSES,
    SMS_REPORT_STATUS_LABELS,
    SMS_SEND_STATUS_LABELS,
    STARTABLE_TASK_STATUSES,
    TASK_STATUS_LABELS,
    UNCALLED_TASK_STATUS_LABELS,
)

log = logging.getLogger("call_task_service")

SYSTEM_TYPE = "CALL_OUT"
LIST_TTL = 30
DETAIL_TTL = 60
PAUSABLE_STATUSES = {"IN_PROCESS", "IN_QUEUE", "RUNNABLE"}
VERSION_KEY = "calltask:version"
LIST_CACHE_VERSION = "v3"
DETAIL_CACHE_VERSION = "v4"
OPENAPI_SCAN_MAX_PAGES = 10

# 一知 statusSet 是“包含”语义，不传会连已归档一起返回；
# 这里显式列出除 ARCHIVED 外的全部有效状态，让 totalElements 也不含归档。
# WAIT_FOR_QUEUE 传进去会被平台判为“系统未知错误”，实际由 IN_QUEUE 覆盖。
NON_ARCHIVED_STATUS_SET = (
    "NOT_STARTED,IN_PROCESS,COMPLETED,RUNNABLE,USER_PAUSE,"
    "SYSTEM_SUSPENDED,TERMINATE,IN_QUEUE,SYSTEM_HANG_UP,"
    "WAITING_FOR_REDIAL,EXPIRED,ACCOUNT_DISABLE,MAINTAIN"
)

DAYS = ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"]
MODES = ("MANUAL", "AUTO")

# 官方旧版创建任务接口支持的重拨条件（与现有飞书创建流程保持一致）
REDIAL_CONDITION_LABELS = {
    "CALL_LOSS": "呼损客户",
    "NO_ANSWER": "无应答",
    "BUSY": "忙线中",
    "REFUSED": "拒接",
    "POWER_OFF": "关机",
    "OUT_OF_SERVICE": "停机",
    "CAN_NOT_CONNECT": "无法接通",
    "FROM_PHONE_ERROR": "主叫欠费",
    "SYSTEM_ERROR": "外呼失败",
}

ORDER_TYPES = {
    "CREATE_TIME": "按创建时间排序",
    "LAST_EDIT_TIME": "按最近更新排序",
    "DRAG_SORT": "按拖拽排序",
}

STATUS_FILTERS = {
    "ALL": (NON_ARCHIVED_STATUS_SET, "全部（不含已归档）"),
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


def normalize_start_time(raw: str) -> str:
    """AUTO 任务的自动开始日期，统一成 YYYY-MM-DD HH:MM:SS。"""
    text = (raw or "").strip()
    if not text:
        raise ValueError("自动开始日期不能为空")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
    raise ValueError("自动开始日期格式不正确，请用 YYYY-MM-DD HH:MM:SS")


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


def _text(value, default: str = "无") -> str:
    if value is None:
        return default
    text = str(value).strip()
    return text or default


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
    task_count = row.get("taskCount")
    if isinstance(task_count, dict):
        total_tasks = _int(task_count.get("taskTotal"))
        completed_tasks = _int(task_count.get("taskCompleted"))
        filtered_tasks = _int(task_count.get("filteredTask"))
    else:
        total_tasks = _int(task_count)
        completed_tasks = 0
        filtered_tasks = 0
    return {
        "id": _int(row.get("robotCallJobId")),
        "name": row.get("name") or f"任务-{row.get('robotCallJobId')}",
        "status": status,
        "status_label": status_label(status),
        "dialog_flow_name": row.get("dialogFlowName") or "",
        "task_count": total_tasks,
        "robot_count": _int(row.get("robotCount")),
        "create_time": row.get("createTime") or "",
        "next_start": row.get("nextStartDatetime") or "",
        "organization": row.get("organizationName") or "",
        "creator": row.get("createUserName") or "",
        "priority": _int(row.get("priority")),
        "folder_id": str(row.get("folderId") or ""),
        "task_total": total_tasks,
        "task_completed": completed_tasks,
        "task_filtered": filtered_tasks,
        "progress_text": (
            f"{completed_tasks}/{total_tasks}" if total_tasks else ""
        ),
        "can_start": status in STARTABLE_TASK_STATUSES,
        "can_pause": status in PAUSABLE_STATUSES,
    }


def _intent_code(key) -> int | None:
    """意向等级键归一化：OpenAPI 返回字母 A-N，Cookie 返回数字 0-13。"""
    text = str(key).strip().upper()
    if text.isdigit():
        return int(text)
    if len(text) == 1 and "A" <= text <= "Z":
        return ord(text) - ord("A")
    return None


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
        code = _intent_code(key)
        rows.append(
            {
                "name": names.get(code, f"{key} 级"),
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
    dial_counts = stats.get("dialResult") or {}
    dial_answered = _int(dial_counts.get("ANSWERED"))
    dial_total = sum(_int(value) for value in dial_counts.values())
    sms_sent = _int(stats.get("smsSendCount"))
    sms_sent_fail = _int(stats.get("smsSendFailCount"))
    sms_receive = _int(stats.get("smsReceiveCount"))
    sms_receive_fail = _int(stats.get("smsReceiveFailCount"))
    intents = _intent_rows(stats)
    intent_options = sorted(
        (
            {
                "code": _int(row.get("code")),
                "name": row.get("name") or f"{row.get('code')} 级",
            }
            for row in (stats.get("intentLevelTagDetailList") or [])
            if isinstance(row, dict) and row.get("code") is not None
        ),
        key=lambda item: item["code"],
    )
    concern_map = stats.get("customerConcern") or {}
    customer_concern_options = (
        [str(key) for key in concern_map.keys()]
        if isinstance(concern_map, dict)
        else []
    )
    intent_total = sum(item["count"] for item in intents)
    intent_a_count = sum(
        item["count"]
        for item in intents
        if str(item["name"]).strip().upper().startswith("A")
    )
    intent_b_count = sum(
        item["count"]
        for item in intents
        if str(item["name"]).strip().upper().startswith("B")
    )
    day_values = [str(item).upper() for item in (job.get("daysOfWeek") or [])]
    day_values = [day for day in DAYS if day in set(day_values)]
    days_text = "、".join(DAY_LABELS.get(day, day) for day in day_values) or "无"
    mode_text = "自动" if str(job.get("mode") or "").upper() == "AUTO" else "手动"
    redial_times = _int(job.get("redialTimes"))
    redial_interval = _int(job.get("redialInterval"))
    redial_text = (
        f"{redial_times}次 / {redial_interval}分钟"
        if redial_times or redial_interval
        else "无"
    )
    intent_tag = "-"
    tag = data.get("intentLevelTag")
    if isinstance(tag, dict):
        intent_tag = tag.get("name") or "-"
    lines_text = (
        "、".join(line["phone"] or line["name"] for line in lines if line["phone"] or line["name"])
        or "-"
    )
    detail_fields = [
        {"label": "创建日期", "value": _text(job.get("createTime"))},
        {"label": "BOT名称", "value": _text(data.get("dialogFlowName") or job.get("dialogFlowName"))},
        {"label": "任务标签", "value": intent_tag},
        {"label": "任务id", "value": _text(job.get("robotCallJobId") or data.get("robotCallJobId"))},
        {"label": "启动方式", "value": mode_text},
        {
            "label": "拨打时间段",
            "value": f"{_text(job.get('dailyStartTime'), '-')} - {_text(job.get('dailyEndTime'), '-')} {days_text}",
        },
        {"label": "外呼线路", "value": lines_text},
        {
            "label": "BOT数量",
            "value": f"{_int(job.get('robotCount') or job.get('baseRobotCount'))}个",
        },
        {"label": "风控策略", "value": _text(data.get("tenantCallInterceptName"))},
        {"label": "自动重拨设置", "value": redial_text},
        {"label": "意向微信推送", "value": "开启" if job.get("addWechatType") else "无"},
        {"label": "加微推送", "value": "开启" if job.get("addWechatStatus") else "无"},
        {"label": "多并发", "value": "开启" if job.get("enableConcurrency") else "关闭"},
        {"label": "外呼前推送闪信", "value": _text(data.get("flashMessageTemplateName"))},
        {"label": "挂机短信推送", "value": _text(data.get("smsTemplateName"))},
        {"label": "短信自动补发", "value": "开启" if job.get("conditionCancelSend") else "关闭"},
        {"label": "短信自动群发", "value": "开启" if job.get("autoImport") else "关闭"},
        {"label": "内置预警", "value": "无"},
        {"label": "任务描述", "value": _text(job.get("description"))},
    ]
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
            "customer_number": _int(stats.get("customerNumber")),
            "called_customers": _int(stats.get("taskTotalCompleted")),
            "answered": answered,
            "answered_customers": _int(stats.get("totalAnsweredCall")) or answered,
            "answer_rate": round(_float(stats.get("answeredRate")), 1),
            "avg_duration": round(duration_total / answered, 1) if answered else 0,
            "last_call_date": stats.get("lastCallOutDate") or "",
            "filtered_rate": round(_float(stats.get("filteredRate")), 1),
            "hangup_rate": round(_float(stats.get("customerHangupPercent")), 1),
            "hangup_count": _int(stats.get("customerHangupNumber")),
            "conversion_rate_wc": round(_float(stats.get("conversionRateWC")), 1),
            "passive_add_wechat": _int(stats.get("addWechatPassive"))
            + _int(stats.get("addWechatPassiveManual")),
            "link_click_count": _int(stats.get("linkClickCount"))
            + _int(stats.get("linkClickCountManual")),
            "link_click_rate": round(_float(stats.get("linkClickRate")), 1),
            "intent_total": intent_total,
            "intent_a_count": intent_a_count,
            "intent_b_count": intent_b_count,
            "intent_ab_count": intent_a_count + intent_b_count,
            "intent_a_rate": round(intent_a_count / intent_total * 100, 1)
            if intent_total
            else 0,
            "intent_b_rate": round(intent_b_count / intent_total * 100, 1)
            if intent_total
            else 0,
            "intent_ab_rate": round(
                (intent_a_count + intent_b_count) / intent_total * 100, 1
            )
            if intent_total
            else 0,
            "sms": {
                "send_success": max(0, sms_sent - sms_sent_fail),
                "send_fail": sms_sent_fail,
                "receive_success": max(0, sms_receive - sms_receive_fail),
                "receive_fail": sms_receive_fail,
                "receiving": _int(stats.get("smsReceivingCount")),
            },
            "dial_status": [
                {"name": "已接听", "count": dial_answered},
                {"name": "未接通", "count": max(0, dial_total - dial_answered)},
                {"name": "接听后挂断", "count": _int(stats.get("customerHangupNumber"))},
            ],
        },
        "detail_fields": detail_fields,
        "intents": intents,
        "intent_options": intent_options,
        "customer_concern_options": customer_concern_options,
        "dial_result": _count_rows(stats.get("dialResult"), CALL_RESULT_LABELS),
        "customer_concern": _count_rows(stats.get("customerConcern")),
    }


def _openapi_status_values(status_key: str) -> list[str]:
    raw = (STATUS_FILTERS.get(status_key) or ("", ""))[0]
    return [item.strip() for item in raw.split(",") if item.strip()]


def _openapi_scan_jobs(
    keyword: str, allowed_statuses: set[str] | None
) -> list[dict]:
    """逐页扫描 OpenAPI 任务列表，供多状态/文件夹过滤的本地分页使用。"""
    rows: list[dict] = []
    for page in range(1, OPENAPI_SCAN_MAX_PAGES + 1):
        params: dict = {"pageNum": page, "pageSize": 100}
        if keyword:
            params["name"] = keyword
        data = tanyibot_openapi.get("/apiOpen/v1/job/getJobs", params=params) or {}
        content = data.get("content") or []
        for row in content:
            if not isinstance(row, dict) or not row.get("robotCallJobId"):
                continue
            status = str(row.get("status") or "")
            if status == "ARCHIVED":
                continue
            if allowed_statuses is not None and status not in allowed_statuses:
                continue
            rows.append(row)
        if page >= _int(data.get("pages") or 1) or not content:
            break
    return rows


def _sort_jobs(rows: list[dict], order_type: str) -> None:
    if order_type == "LAST_EDIT_TIME":
        rows.sort(
            key=lambda row: str(row.get("lastEditTime") or row.get("createTime") or ""),
            reverse=True,
        )
    else:
        rows.sort(key=lambda row: str(row.get("createTime") or ""), reverse=True)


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
    order = order_type if order_type in ORDER_TYPES else "CREATE_TIME"
    keyword_clean = (keyword or "").strip()

    key = (
        f"calltask:list:{LIST_CACHE_VERSION}:{_version()}:{page}:{page_size}:{status_key}:"
        f"{folder_id or ''}:{order}:{keyword_clean}"
    )
    if refresh:
        cache.delete(key)

    def loader() -> dict:
        status_values = _openapi_status_values(status_key)
        # 多状态分组或按文件夹筛选时，OpenAPI 旧版 getJobs 无对应参数：
        # 逐页扫描后本地过滤并分页；其他情况直接服务端分页。
        use_local_page = bool(folder_id) or (
            status_key != "ALL" and len(status_values) > 1
        )
        if use_local_page:
            allowed = None if status_key == "ALL" else set(status_values)
            rows = _openapi_scan_jobs(keyword_clean, allowed)
            if folder_id:
                rows = [
                    row for row in rows if str(row.get("folderId") or "") == str(folder_id)
                ]
            _sort_jobs(rows, order)
            total_items = len(rows)
            total_pages = (
                (total_items + page_size - 1) // page_size if total_items else 0
            )
            page_rows = rows[(page - 1) * page_size : page * page_size]
        else:
            params: dict = {"pageNum": page, "pageSize": page_size}
            if keyword_clean:
                params["name"] = keyword_clean
            if status_key != "ALL" and len(status_values) == 1:
                params["status"] = status_values[0]
            data = tanyibot_openapi.get("/apiOpen/v1/job/getJobs", params=params) or {}
            page_rows = [
                row
                for row in (data.get("content") or [])
                if isinstance(row, dict) and row.get("robotCallJobId")
            ]
            total_items = _int(data.get("totalElements"))
            total_pages = _int(data.get("pages"))

        items = [
            _normalize_task(row)
            for row in page_rows
            if str(row.get("status") or "") != "ARCHIVED"
        ]

        stats_map = {}
        if items:
            try:
                stats_map = tanyibot_openapi.post(
                    "/apiOpen/v1/job/getJobStatsInfoList",
                    json_body=[str(item["id"]) for item in items],
                ) or {}
            except Exception as exc:  # noqa: BLE001 进度失败不阻断列表
                log.warning("拉取任务进度失败：%s", exc)
        for item in items:
            stats = stats_map.get(str(item["id"])) or {}
            if stats:
                total_tasks = _int(stats.get("taskTotal"))
                completed = _int(stats.get("taskCompleted"))
                item["task_total"] = total_tasks
                item["task_completed"] = completed
                item["task_filtered"] = _int(stats.get("filteredTask"))
                item["progress_text"] = (
                    f"{completed}/{total_tasks}" if total_tasks else ""
                )

        return {
            "items": items,
            "page": page,
            "page_size": page_size,
            "total": total_items,
            "pages": total_pages,
            "folders": [],
            "job_count": total_items,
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


def _detail_cache_key(job_id: int) -> str:
    return f"calltask:detail:{DETAIL_CACHE_VERSION}:{job_id}"


def get_task(job_id: int, refresh: bool = False) -> dict:
    job_id = int(job_id)
    key = _detail_cache_key(job_id)
    if refresh:
        cache.delete(key)

    def loader() -> dict:
        data = tanyibot_openapi.get(
            "/apiOpen/v1/job/getJobDetail",
            params={"robotCallJobId": job_id},
        ) or {}
        if not data.get("robotCallJob"):
            raise ValueError(f"任务 {job_id} 不存在或无权访问")
        stats = tanyibot_openapi.get(
            "/apiOpen/v1/job/getJobStats",
            params={"robotCallJobId": job_id},
        ) or {}
        return {"task": _normalize_detail(data, stats)}

    data, hit = cache.get_or_load(key, loader, DETAIL_TTL)
    return {**(data or {}), "cached": hit}


def _gender_label(value) -> str:
    return {"MALE": "男", "FEMALE": "女"}.get(str(value or "").upper(), "未知")


def _join_sources(value) -> str:
    if isinstance(value, list):
        return "、".join(str(item) for item in value if item) or "-"
    return str(value or "-")


def _format_vars(value) -> str:
    """自定义变量/动态变量把 {key: value} 拼成「键：值、键：值」。"""
    if not isinstance(value, dict):
        return "-"
    parts = [
        f"{key}：{'、'.join(str(v) for v in item) if isinstance(item, list) else item}"
        for key, item in value.items()
        if item not in (None, "", [], {})
    ]
    return "；".join(parts) or "-"


def _paged(data: dict, page: int, page_size: int, normalizer) -> dict:
    rows = [
        normalizer(row) for row in (data.get("content") or []) if isinstance(row, dict)
    ]
    return {
        "items": rows,
        "total": _int(data.get("totalElements")),
        "page": page,
        "page_size": page_size,
        "pages": _int(data.get("pages")),
    }


def _cached_list(key: str, loader, refresh: bool) -> dict:
    if refresh:
        cache.delete(key)
    data, hit = cache.get_or_load(key, loader, LIST_TTL)
    return {**(data or {}), "cached": hit}


def _cache_sig(data: dict) -> str:
    return hashlib.md5(
        json.dumps(data, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()


def _normalize_uncalled(row: dict) -> dict:
    return {
        "id": _int(row.get("robotCallTaskId")),
        "customer_name": row.get("customerPersonName") or "-",
        "gender": _gender_label(row.get("gender")),
        "phone": row.get("calledPhoneNumber") or "-",
        "location": row.get("location") or "-",
        "source": _join_sources(row.get("createSources")),
        "first_import": row.get("createTime") or "",
        "last_import": row.get("lastImportTime") or "",
        "status": row.get("status") or "",
        "runnable_status": row.get("runnableStatus") or "",
    }


def list_uncalled(
    job_id: int,
    page: int = 1,
    page_size: int = 20,
    refresh: bool = False,
    *,
    called_phone_number: str = "",
    customer_person_name: str = "",
    task_status: str = "",
    import_time_start: str = "",
    import_time_end: str = "",
    last_import_time_start: str = "",
    last_import_time_end: str = "",
    add_wechat_account_ids: list[str] | None = None,
) -> dict:
    """未呼客户：筛选条件按一知 toBeCalledList 同名 query 参数透传。"""
    job_id = int(job_id)
    page = max(1, int(page or 1))
    page_size = max(1, min(100, int(page_size or 20)))
    params: dict = {
        "pageNum": page,
        "pageSize": page_size,
        "robotCallJobId": job_id,
        "systemType": SYSTEM_TYPE,
    }
    for key, value in (
        ("calledPhoneNumber", (called_phone_number or "").strip()),
        ("customerPersonName", (customer_person_name or "").strip()),
        ("taskStatus", (task_status or "").strip()),
        ("importTimeStart", (import_time_start or "").strip()),
        ("importTimeEnd", (import_time_end or "").strip()),
        ("lastImportTimeStart", (last_import_time_start or "").strip()),
        ("lastImportTimeEnd", (last_import_time_end or "").strip()),
    ):
        if value:
            params[key] = value
    wechat_ids = _clean_str_list(add_wechat_account_ids)
    if wechat_ids:
        params["addWechatAccountIds"] = ",".join(wechat_ids)
    key = f"calltask:uncalled:{_version()}:{job_id}:{page}:{page_size}:{_cache_sig(params)}"

    def loader() -> dict:
        data = tanyibot.get("/apiEngine/robotCallTask/toBeCalledList", params=params) or {}
        return _paged(data, page, page_size, _normalize_uncalled)

    return _cached_list(key, loader, refresh)


def _normalize_called(row: dict) -> dict:
    status = str(row.get("resultStatus") or "")
    return {
        "id": row.get("callRecordId"),
        "customer_name": row.get("customerPersonName") or "-",
        "gender": _gender_label(row.get("customerPersonGender")),
        "phone": row.get("calledPhoneNumber") or "-",
        "location": row.get("location") or "-",
        "source": _join_sources(row.get("createSources")),
        "custom_vars": _format_vars(row.get("properties")),
        "dynamic_vars": _format_vars(row.get("dynamicVariables")),
        "job_name": row.get("robotCallJobName") or "-",
        "bot_name": row.get("dialogFlowName") or "-",
        "first_import": row.get("importTime") or "",
        "intent": row.get("aiIntentLevelName") or row.get("realIntentLevelName") or "-",
        "ai_category": row.get("realIntentLevelName") or "-",
        "call_status": status,
        "call_status_label": CALL_RESULT_LABELS.get(status.upper(), status or "-"),
        "chat_duration": _int(row.get("chatDuration")),
        "chat_round": _int(row.get("chatRound")),
        "redial_times": _int(row.get("redialTimes")),
        "call_count": _int(row.get("callCount")),
        "caller_number": row.get("tenantPhoneNumber") or "-",
        "create_time": row.get("createTime") or "",
        "call_type": row.get("callType") or "",
        "audio_url": row.get("customerAudioUrl") or row.get("fullAudioUrl") or "",
    }


def _clean_int_list(values) -> list[int]:
    result: list[int] = []
    for value in values or []:
        try:
            num = int(value)
        except (TypeError, ValueError):
            continue
        if num not in result:
            result.append(num)
    return result


def _clean_str_list(values) -> list[str]:
    result: list[str] = []
    for value in values or []:
        text = str(value or "").strip()
        if text and text not in result:
            result.append(text)
    return result


def _optional_nonneg_int(value) -> int | None:
    if value is None or value == "":
        return None
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return None


def list_called(
    job_id: int,
    page: int = 1,
    page_size: int = 20,
    refresh: bool = False,
    *,
    called_phone_number: str = "",
    call_record_id: str = "",
    customer_person_name: str = "",
    result_statuses: list[str] | None = None,
    intent_level_codes: list[int] | None = None,
    customer_concern: list[str] | None = None,
    redial_times: int | None = None,
    import_time_start: str = "",
    import_time_end: str = "",
    earliest_creation_time: str = "",
    latest_creation_time: str = "",
    chat_duration_min: int | None = None,
    chat_duration_max: int | None = None,
    chat_round_min: int | None = None,
    chat_round_max: int | None = None,
    call_count_min: int | None = None,
    call_count_max: int | None = None,
    last_call_record: bool = True,
    real_intent: bool = False,
) -> dict:
    """已呼客户：按一知「已呼客户」页同款请求体透传全部筛选条件。

    筛选字段与一知前端一致，见 2026-12-18 抓包：
    - 搜索：calledPhoneNumber / callRecordId / customerPersonName
    - 通话状态 resultStatuses、意向等级 intentLevelCodes、客户关注点 customerConcern
    - 自动重拨次数 redialTimes
    - 首次导入 importTimeStart/End、呼叫时间 earliestCreationTime/latestCreationTime
    - 通话时长/对话轮次/呼叫次数 各自 Min/Max
    - 客户信息去重 lastCallRecord、人工意向分类 realIntent
    """
    job_id = int(job_id)
    page = max(1, int(page or 1))
    page_size = max(1, min(100, int(page_size or 20)))
    body: dict = {
        "pageNum": page,
        "pageSize": page_size,
        "robotCallJobId": job_id,
        "earliestCreationTime": (earliest_creation_time or "").strip(),
        "latestCreationTime": (latest_creation_time or "").strip(),
        "lastCallRecord": bool(last_call_record),
        "tagAndQuery": False,
        "uid": "",
        "systemType": SYSTEM_TYPE,
    }
    for key, value in (
        ("calledPhoneNumber", (called_phone_number or "").strip()),
        ("callRecordId", (call_record_id or "").strip()),
        ("customerPersonName", (customer_person_name or "").strip()),
        ("importTimeStart", (import_time_start or "").strip()),
        ("importTimeEnd", (import_time_end or "").strip()),
    ):
        if value:
            body[key] = value
    statuses = [item.upper() for item in _clean_str_list(result_statuses)]
    if statuses:
        body["resultStatuses"] = statuses
    codes = _clean_int_list(intent_level_codes)
    if codes:
        body["intentLevelCodes"] = codes
    concerns = _clean_str_list(customer_concern)
    if concerns:
        body["customerConcern"] = concerns
    redial = _optional_nonneg_int(redial_times)
    if redial is not None:
        body["redialTimes"] = redial
    for key, value in (
        ("chatDurationMin", _optional_nonneg_int(chat_duration_min)),
        ("chatDurationMax", _optional_nonneg_int(chat_duration_max)),
        ("chatRoundMin", _optional_nonneg_int(chat_round_min)),
        ("chatRoundMax", _optional_nonneg_int(chat_round_max)),
        ("callCountMin", _optional_nonneg_int(call_count_min)),
        ("callCountMax", _optional_nonneg_int(call_count_max)),
    ):
        if value is not None:
            body[key] = value
    if real_intent:
        body["realIntent"] = True

    key = f"calltask:called:{_version()}:{job_id}:{page}:{page_size}:{_cache_sig(body)}"

    def loader() -> dict:
        data = tanyibot.post("/apiEngine/callRecord/getInfoList", body) or {}
        result = _paged(data, page, page_size, _normalize_called)
        # 一知 getInfoList 的 totalElements 只等于当前页条数，真实总数需另调 Count
        total = _called_count(body)
        if total is not None:
            result["total"] = total
            result["pages"] = (total + page_size - 1) // page_size if total else 0
        return result

    return _cached_list(key, loader, refresh)


def _extract_count(data) -> int | None:
    if isinstance(data, dict):
        for key in ("total", "totalElements", "count"):
            if data.get(key) is not None:
                return _int(data.get(key))
        return None
    if isinstance(data, (int, float)) and not isinstance(data, bool):
        return max(0, int(data))
    try:
        return max(0, int(str(data).strip()))
    except (TypeError, ValueError):
        return None


def _called_count(body: dict) -> int | None:
    """调用一知 getInfoListCount 取真实总数；失败返回 None 由列表响应兜底。"""
    try:
        data = tanyibot.post("/apiEngine/callRecord/getInfoListCount", body)
    except Exception as exc:  # noqa: BLE001
        log.warning("查询已呼客户总数失败：%s", exc)
        return None
    return _extract_count(data)


def _intent_message_count(params: dict) -> int | None:
    """调用一知 intentMessage/count 取短信明细真实总数。"""
    try:
        data = tanyibot.get("/apiEngine/intentMessage/count", params=params)
    except Exception as exc:  # noqa: BLE001
        log.warning("查询短信明细总数失败：%s", exc)
        return None
    return _extract_count(data)


def _normalize_filtered(row: dict) -> dict:
    return {
        "customer_name": row.get("customerPersonName") or row.get("customerName") or "-",
        "gender": _gender_label(row.get("gender") or row.get("customerPersonGender")),
        "phone": row.get("calledPhoneNumber") or row.get("phoneNumber") or "-",
        "location": row.get("location") or "-",
        "source": _join_sources(row.get("createSources") or row.get("source")),
        "call_count": _int(row.get("callCount")),
        "filter_reason": (
            row.get("filterReason")
            or row.get("filteredType")
            or row.get("filterType")
            or "-"
        ),
        "filter_time": row.get("filterTime") or row.get("createTime") or "",
    }


def list_filtered(
    job_id: int,
    page: int = 1,
    page_size: int = 20,
    refresh: bool = False,
    *,
    called_phone_number: str = "",
    customer_person_name: str = "",
    filter_type_list: list[str] | None = None,
    earliest_creation_time: str = "",
    latest_creation_time: str = "",
    exclude_called: bool = True,
    last_filter: bool = True,
    called_min: int | None = None,
    called_max: int | None = None,
) -> dict:
    """过滤客户：按一知 filtertask/list 的 JSON body 透传筛选条件。"""
    job_id = int(job_id)
    page = max(1, int(page or 1))
    page_size = max(1, min(100, int(page_size or 20)))
    body: dict = {
        "pageNum": page,
        "pageSize": page_size,
        "robotCallJobIdList": [job_id],
        # 一知页面：客户信息去重勾选传 true，取消传 null；过滤已呼客户勾选时 called 反写为 false
        "lastFilter": True if last_filter else None,
        "called": not bool(exclude_called),
        "systemType": SYSTEM_TYPE,
    }
    for key, value in (
        ("calledPhoneNumber", (called_phone_number or "").strip()),
        ("customerPersonName", (customer_person_name or "").strip()),
        ("earliestCreationTime", (earliest_creation_time or "").strip()),
        ("latestCreationTime", (latest_creation_time or "").strip()),
    ):
        if value:
            body[key] = value
    filter_types = _clean_str_list(filter_type_list)
    if filter_types:
        body["filterTypeList"] = filter_types
    for key, value in (
        ("calledMin", _optional_nonneg_int(called_min)),
        ("calledMax", _optional_nonneg_int(called_max)),
    ):
        if value is not None:
            body[key] = value
    key = f"calltask:filtered:{_version()}:{job_id}:{page}:{page_size}:{_cache_sig(body)}"

    def loader() -> dict:
        data = tanyibot.post("/apiEngine/filtertask/list", body) or {}
        return _paged(data, page, page_size, _normalize_filtered)

    return _cached_list(key, loader, refresh)


def _normalize_sms(row: dict) -> dict:
    return {
        "call_record_id": row.get("callRecordId") or row.get("recordId") or "",
        "customer_name": row.get("customerPersonName") or row.get("customerName") or "-",
        "phone": row.get("calledPhoneNumber") or row.get("phoneNumber") or "-",
        "send_status": row.get("sendStatus") or row.get("status") or "-",
        "receive_status": row.get("receiveStatus") or "-",
        "template": row.get("templateName") or row.get("smsTemplateName") or "-",
        "send_time": row.get("sendTime") or row.get("createTime") or "",
    }


def list_sms(
    job_id: int,
    page: int = 1,
    page_size: int = 20,
    refresh: bool = False,
    *,
    phone_number: str = "",
    record_id: str = "",
    sms_template_id: int | None = None,
    send_status: str = "",
    report_status: str = "",
    send_start_time: str = "",
    send_end_time: str = "",
) -> dict:
    """短信明细：按一知 intentMessage/list query 透传筛选，总数走 intentMessage/count。"""
    job_id = int(job_id)
    page = max(1, int(page or 1))
    page_size = max(1, min(100, int(page_size or 20)))
    params: dict = {
        "pageNum": page,
        "pageSize": page_size,
        "robotCallJobId": job_id,
        "systemType": SYSTEM_TYPE,
    }
    for key, value in (
        ("phoneNumber", (phone_number or "").strip()),
        ("recordId", (record_id or "").strip()),
        ("sendStatus", (send_status or "").strip()),
        ("reportStatus", (report_status or "").strip()),
        ("sendStartTime", (send_start_time or "").strip()),
        ("sendEndTime", (send_end_time or "").strip()),
    ):
        if value:
            params[key] = value
    template_id = _optional_nonneg_int(sms_template_id)
    if template_id is not None and template_id > 0:
        params["smsTemplateId"] = template_id
    key = f"calltask:sms:{_version()}:{job_id}:{page}:{page_size}:{_cache_sig(params)}"

    def loader() -> dict:
        data = tanyibot.get("/apiEngine/intentMessage/list", params=params) or {}
        result = _paged(data, page, page_size, _normalize_sms)
        total = _intent_message_count(params)
        if total is not None:
            result["total"] = total
            result["pages"] = (total + page_size - 1) // page_size if total else 0
        return result

    return _cached_list(key, loader, refresh)


def _normalize_log(row: dict) -> dict:
    content = row.get("operationContent") or []
    if isinstance(content, list):
        text = "、".join(str(item) for item in content if item)
    else:
        text = str(content)
    return {
        "operation_type": row.get("operationType") or "-",
        "operation_content": text or row.get("description") or "-",
        "operator": row.get("createdByUserName") or "-",
        "time": row.get("createTime") or "",
    }


def list_logs(
    job_id: int,
    page: int = 1,
    page_size: int = 20,
    refresh: bool = False,
    *,
    operation_type: str = "",
    create_user_id: int | None = None,
    start_date: str = "",
    end_date: str = "",
) -> dict:
    """操作日志：按一知 jobLogList query 透传筛选条件。"""
    job_id = int(job_id)
    page = max(1, int(page or 1))
    page_size = max(1, min(100, int(page_size or 20)))
    params: dict = {
        "pageNum": page,
        "pageSize": page_size,
        "refId": job_id,
        "systemType": SYSTEM_TYPE,
    }
    for key, value in (
        ("operationType", (operation_type or "").strip()),
        ("startDate", (start_date or "").strip()),
        ("endDate", (end_date or "").strip()),
    ):
        if value:
            params[key] = value
    user_id = _optional_nonneg_int(create_user_id)
    if user_id is not None and user_id > 0:
        params["createUserId"] = user_id
    key = f"calltask:logs:{_version()}:{job_id}:{page}:{page_size}:{_cache_sig(params)}"

    def loader() -> dict:
        data = tanyibot.get("/apiEngine/operationLog/jobLogList", params=params) or {}
        return _paged(data, page, page_size, _normalize_log)

    return _cached_list(key, loader, refresh)


def filter_options(job_id: int) -> dict:
    """任务详情各 tab 筛选栏下拉选项集合。"""
    job_id = int(job_id)
    task: dict = {}
    try:
        task = get_task(job_id).get("task") or {}
    except Exception as exc:  # noqa: BLE001
        log.warning("筛选选项读取任务详情失败 job=%s：%s", job_id, exc)
    return {
        "uncalled_statuses": [
            {"value": key, "label": label}
            for key, label in UNCALLED_TASK_STATUS_LABELS.items()
        ],
        "filter_reasons": aicc_options.filter_reasons(),
        "sms_send_statuses": [
            {"value": key, "label": label}
            for key, label in SMS_SEND_STATUS_LABELS.items()
        ],
        "sms_report_statuses": [
            {"value": key, "label": label}
            for key, label in SMS_REPORT_STATUS_LABELS.items()
        ],
        "operation_types": [
            {"value": key, "label": label}
            for key, label in LOG_OPERATION_TYPE_LABELS.items()
        ],
        "log_users": aicc_options.operation_log_users(),
        "sms_templates": aicc_options.sms_filter_templates(),
        "add_wechat_accounts": aicc_options.add_wechat_accounts(job_id),
        "redial_limit": aicc_options.redial_limit(),
        "customer_concerns": [
            {"value": name, "label": name}
            for name in (task.get("customer_concern_options") or [])
        ],
    }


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
                    "concurrency_limit": _int(row.get("concurrenceLimit")),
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
        "staff_groups": aicc_options.staff_groups(),
        "sms_templates": aicc_options.sms_templates(),
        "white_groups": aicc_options.white_groups(),
        "redial_conditions": [
            {"value": key, "label": label}
            for key, label in REDIAL_CONDITION_LABELS.items()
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


def _prepare_create_payload(payload: dict) -> dict:
    """创建任务走官方开放接口前的完整校验（与网页表单字段对应）。"""
    name = (payload.get("name") or "").strip()
    if not name:
        raise ValueError("任务名称不能为空")
    if len(name) > 50:
        raise ValueError("任务名称不能超过 50 个字符")

    dialog_flow_id = _int(payload.get("dialog_flow_id"))
    bots = {
        int(bot.get("id") or 0)
        for bot in aicc_options.dialog_bot_allowlist()
        if int(bot.get("id") or 0) > 0
    }
    if not bots:
        raise ValueError("未配置话术 BOT 白名单（AICC_DIALOG_BOTS），请联系管理员")
    if dialog_flow_id not in bots:
        raise ValueError("话术 BOT 不在允许列表中，请重新选择")

    ids = [_int(item) for item in (payload.get("phone_number_ids") or [])]
    ids = [item for item in ids if item > 0]
    if not ids:
        raise ValueError("请选择主叫线路")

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
    auto_start_time = normalize_start_time(payload.get("start_time") or "") if mode == "AUTO" else ""

    lines_by_type = load_active_lines()
    phone_type = line_type_of(ids, lines_by_type)
    _usable, limit = check_lines(ids, phone_type, lines_by_type)
    if limit and concurrency > limit:
        raise ValueError(f"并发数 {concurrency} 超过线路并发上限 {limit}")

    description = str(payload.get("description") or "").strip()
    if len(description) > 500:
        raise ValueError("任务描述不能超过 500 个字符")

    redial_times = _int(payload.get("redial_times") or 0)
    redial_interval = _int(payload.get("redial_interval") or 0)
    if redial_times < 0 or redial_interval < 0:
        raise ValueError("重拨次数与重拨间隔不能为负数")
    if redial_times > 10:
        raise ValueError("重拨次数取值范围为 1-10")
    if redial_interval > 10000:
        raise ValueError("重拨间隔最大 10000 分钟")
    if bool(redial_times) != bool(redial_interval):
        raise ValueError("重拨次数与重拨间隔必须同时填写")

    conditions = [
        str(item).strip().upper()
        for item in (payload.get("redial_condition") or [])
        if str(item).strip()
    ]
    invalid = [item for item in conditions if item not in REDIAL_CONDITION_LABELS]
    if invalid:
        raise ValueError(f"不支持的重拨条件：{'、'.join(invalid)}")
    if conditions and not redial_times:
        raise ValueError("设置重拨条件前需先填写重拨次数与重拨间隔")

    white_ids = []
    for item in payload.get("customer_white_group_ids") or []:
        value = _int(item)
        if value > 0:
            white_ids.append(value)

    return {
        "name": name,
        "dialog_flow_id": dialog_flow_id,
        "ids": ids,
        "concurrency": concurrency,
        "robots": robots,
        "start_time": start_time,
        "end_time": end_time,
        "days": days,
        "mode": mode,
        "auto_start_time": auto_start_time,
        "phone_type": phone_type,
        "description": description,
        "is_prior": bool(payload.get("is_prior")),
        "cs_staff_group_id": max(0, _int(payload.get("cs_staff_group_id") or 0)),
        "sms_template_id": max(0, _int(payload.get("sms_template_id") or 0)),
        "redial_times": redial_times,
        "redial_interval": redial_interval,
        "redial_condition": conditions,
        "customer_white_group_ids": white_ids,
    }


def _openapi_job_name_exists(name: str) -> bool:
    """OpenAPI 名称查重：getJobs 支持 name 模糊搜索，这里做精确比对。"""
    target = (name or "").strip()
    if not target:
        return False
    for page in range(1, 6):
        data = tanyibot_openapi.get(
            "/apiOpen/v1/job/getJobs",
            params={"name": target, "pageNum": page, "pageSize": 100},
        ) or {}
        rows = data.get("content") or []
        for row in rows:
            if isinstance(row, dict) and str(row.get("name") or "").strip() == target:
                return True
        if page >= _int(data.get("pages") or 1) or not rows:
            break
    return False


def create_task(payload: dict) -> dict:
    """网页端创建任务：走官方开放接口 /apiOpen/v1/job/create。"""
    values = _prepare_create_payload(payload)
    try:
        name_exists = _openapi_job_name_exists(values["name"])
    except Exception as exc:  # noqa: BLE001
        # 查重失败不阻断创建，官方创建接口仍会校验名称唯一性
        log.warning("任务名称查重失败，继续创建：%s", exc)
        name_exists = False
    if name_exists:
        raise ValueError(f"任务名「{values['name']}」已存在，请换一个名称")

    robot = {
        "name": values["name"],
        "dialogFlowId": values["dialog_flow_id"],
        "mode": values["mode"],
        "dailyStartTime": values["start_time"],
        "dailyEndTime": values["end_time"],
        "phoneType": values["phone_type"],
        "robotCount": values["robots"],
        "baseRobotCount": values["robots"],
        "baseConcurrencyQuota": values["concurrency"],
        "concurrencyQuota": values["concurrency"],
        "daysOfWeek": values["days"],
        "isPrior": values["is_prior"],
        "robotCallJobType": "COMMON",
    }
    if values["mode"] == "AUTO":
        robot["startTime"] = values["auto_start_time"]
    if values["description"]:
        robot["description"] = values["description"]
    if values["cs_staff_group_id"]:
        robot["csStaffGroupId"] = values["cs_staff_group_id"]
    if values["sms_template_id"]:
        robot["smsTemplateId"] = values["sms_template_id"]
        robot["smsPushType"] = "EVERY_PUSH"
        robot["smsPushAnswered"] = False
    if values["redial_times"]:
        robot["redialSettingList"] = [
            {
                "redialCondition": values["redial_condition"],
                "redialInterval": values["redial_interval"],
                "redialTimes": values["redial_times"],
            }
        ]
    if values["customer_white_group_ids"]:
        robot["customerWhiteGroupIds"] = values["customer_white_group_ids"]

    data = tanyibot_openapi.post(
        "/apiOpen/v1/job/create",
        json_body={
            "robotCallJob": robot,
            "jobPhoneNumberIdList": values["ids"],
            "concurrencyQuota": values["concurrency"],
        },
    )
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
    cache.delete(_detail_cache_key(job_id))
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
    cache.delete(_detail_cache_key(job_id))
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
    cache.delete(_detail_cache_key(job_id))
    latest = get_task(job_id, refresh=True)["task"]
    return {"changed": True, "status": latest["status"], "message": "暂停指令已提交"}
