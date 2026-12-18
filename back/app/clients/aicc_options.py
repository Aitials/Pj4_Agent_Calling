"""一知 AICC 表单选项：发卡前实时拉取，短缓存。

飞书卡片的下拉选项是发送那一刻的快照，客户端不会在展开时再请求服务端，
因此所有选项都在「构建卡片之前」拉一次；缓存 5 分钟，避免用户连续刷新打爆接口。

接口实测（2026-11-17）：
- 线路       GET  /apiEngine/tenantPhoneNumber/getActive
- 话术 BOT   POST /apiDialogFlow/dialogFlow/getDialogFlowInfoList  {"pageNum":1,"pageSize":100}
- 短信模板   GET  /apiEngine/smsTemplate/list?pageNum=1&pageSize=100
- 坐席组     GET  /apiEngine/csRobot/staffGroupList?pageNum=1&pageSize=100
- 客户分组   GET  /aiccWeb/rcs/customerBlackGroup/selectCustomerBlackGroupPageList?pageNum=1&pageSize=100
"""

from __future__ import annotations

import logging
from typing import Any

from app.clients import tanyibot, tanyibot_openapi
from app.core import cache
from app.core.aicc_enums import STARTABLE_TASK_STATUSES
from app.core.config import get_env

log = logging.getLogger("aicc_options")

OPTIONS_TTL = 300
PAGE_SIZE = 100
MAX_PAGES = 10


def _paged_post(path: str, body: dict | None = None) -> list[dict]:
    items: list[dict] = []
    for page in range(1, MAX_PAGES + 1):
        payload = dict(body or {})
        payload.update({"pageNum": page, "pageSize": PAGE_SIZE})
        data = tanyibot.post(path, payload) or {}
        rows = data.get("content") or []
        items.extend(row for row in rows if isinstance(row, dict))
        if page >= int(data.get("pages") or 1) or not rows:
            break
    return items


def _paged_get(path: str, params: dict | None = None) -> list[dict]:
    items: list[dict] = []
    for page in range(1, MAX_PAGES + 1):
        query = dict(params or {})
        query.update({"pageNum": page, "pageSize": PAGE_SIZE})
        data = tanyibot.get(path, params=query) or {}
        rows = data.get("content") or []
        items.extend(row for row in rows if isinstance(row, dict))
        if page >= int(data.get("pages") or 1) or not rows:
            break
    return items


def _options(key: str, loader) -> list[dict]:
    try:
        data, _hit = cache.get_or_load(key, loader, OPTIONS_TTL)
        return data or []
    except Exception as exc:  # 外部接口异常时降级为手填，不阻断发卡
        log.warning("拉取选项失败 %s：%s", key, exc)
        return []


def phone_lines() -> dict[str, list[dict]]:
    """按 phoneType 分组的可用线路。"""
    try:
        data, _hit = cache.get_or_load(
            "aicc:opts:lines",
            lambda: tanyibot.get("/apiEngine/tenantPhoneNumber/getActive") or {},
            OPTIONS_TTL,
        )
        return data or {}
    except Exception as exc:
        log.warning("拉取线路失败：%s", exc)
        return {}


def dialog_bot_allowlist() -> list[dict]:
    """从 .env 读取允许使用的话术 BOT 白名单。

    格式：AICC_DIALOG_BOTS=123:11月新客回访,456:续费提醒
    id 用于调用一知接口，name 仅用于卡片展示；本函数不请求一知。
    """
    raw = (get_env("AICC_DIALOG_BOTS") or "").strip()
    if not raw:
        return []

    bots: list[dict] = []
    for part in raw.replace("，", ",").replace("：", ":").split(","):
        item = part.strip()
        if not item:
            continue
        flow_id, _, name = item.partition(":")
        flow_id = flow_id.strip()
        if not flow_id.isdigit() or int(flow_id) <= 0:
            log.warning("话术 BOT 配置格式不合法，已跳过：%s", item)
            continue
        bots.append({"id": int(flow_id), "name": name.strip() or f"BOT-{flow_id}"})
    return bots


def dialog_flows() -> list[dict]:
    """话术/BOT 列表：id 即创建任务用的 dialogFlowId。

    已封存：创建任务改为读取 .env 白名单（见 dialog_bot_allowlist），
    本函数保留备查，不再被创建流程调用。
    """
    return _options(
        "aicc:opts:dialog_flows",
        lambda: [
            {
                "id": int(row.get("id") or 0),
                "name": row.get("name") or f"BOT-{row.get('id')}",
                "status": row.get("status") or "",
            }
            for row in _paged_post("/apiDialogFlow/dialogFlow/getDialogFlowInfoList")
            if row.get("id")
        ],
    )


def sms_templates() -> list[dict]:
    return _options(
        "aicc:opts:sms_templates",
        lambda: [
            {
                "id": int(row.get("smsTemplateId") or 0),
                "name": row.get("name") or f"短信模板-{row.get('smsTemplateId')}",
                "status": row.get("approvalStatus") or "",
            }
            for row in _paged_get("/apiEngine/smsTemplate/list")
            if row.get("smsTemplateId")
        ],
    )


def staff_groups() -> list[dict]:
    return _options(
        "aicc:opts:staff_groups",
        lambda: [
            {
                "id": int(row.get("csStaffGroupId") or 0),
                "name": row.get("groupName") or f"坐席组-{row.get('csStaffGroupId')}",
                "status": row.get("enabledStatus") or "",
            }
            for row in _paged_get("/apiEngine/csRobot/staffGroupList")
            if row.get("csStaffGroupId")
        ],
    )


def _paged_openapi_get(path: str, params: dict | None = None) -> list[dict]:
    items: list[dict] = []
    for page in range(1, MAX_PAGES + 1):
        query = dict(params or {})
        query.update({"pageNum": page, "pageSize": PAGE_SIZE})
        data = tanyibot_openapi.get(path, params=query) or {}
        rows = data.get("content") or []
        items.extend(row for row in rows if isinstance(row, dict))
        if page >= int(data.get("pages") or 1) or not rows:
            break
    return items


def filter_reasons() -> list[dict]:
    """过滤客户-过滤原因下拉。"""

    def loader() -> list[dict]:
        rows = tanyibot.get(
            "/apiEngine/customEnum/getFilterType",
            params={"systemType": "CALL_OUT"},
        ) or []
        if not isinstance(rows, list):
            return []
        return [
            {
                "value": str(row.get("name")),
                "label": str(row.get("desc") or row.get("name") or ""),
            }
            for row in rows
            if isinstance(row, dict) and row.get("name")
        ]

    return _options("aicc:opts:filter_reasons", loader)


def operation_log_users() -> list[dict]:
    """操作日志-执行者下拉。"""

    def loader() -> list[dict]:
        rows = tanyibot.get(
            "/apiPlatform/user/listOrganizationManager",
            params={"systemType": "CALL_OUT"},
        ) or []
        if not isinstance(rows, list):
            return []
        users: list[dict] = []
        seen: set[int] = set()
        for row in rows:
            if not isinstance(row, dict):
                continue
            try:
                user_id = int(row.get("userId"))
            except (TypeError, ValueError):
                continue
            if user_id in seen:
                continue
            seen.add(user_id)
            name = (
                row.get("name")
                or row.get("nickname")
                or row.get("phoneNumber")
                or f"用户-{user_id}"
            )
            users.append({"value": user_id, "label": str(name)})
        return users

    return _options("aicc:opts:operation_log_users", loader)


def sms_filter_templates() -> list[dict]:
    """短信明细-短信模板下拉（审核通过且未停用）。"""

    def loader() -> list[dict]:
        data = tanyibot.get(
            "/apiEngine/smsTemplate/list",
            params={
                "status": "APPROVED",
                "pageNum": 1,
                "pageSize": 20,
                "searchWords": "",
                "filterDisabledTemplate": 1,
                "systemType": "CALL_OUT",
            },
        ) or {}
        rows = data.get("content") if isinstance(data, dict) else []
        result: list[dict] = []
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            raw_id = row.get("smsTemplateId")
            try:
                template_id = int(raw_id)
            except (TypeError, ValueError):
                continue
            name = row.get("name") or row.get("templateName") or f"模板-{template_id}"
            result.append({"value": template_id, "label": str(name)})
        return result

    return _options("aicc:opts:sms_filter_templates", loader)


def redial_limit() -> int:
    """已呼客户-自动重拨次数上限（0..N）。"""
    try:
        data, _hit = cache.get_or_load(
            "aicc:opts:redial_limit",
            lambda: tanyibot.get(
                "/apiEngine/robotCallJob/getRedialLimit",
                params={"systemType": "CALL_OUT"},
            ),
            OPTIONS_TTL,
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("拉取自动重拨上限失败：%s", exc)
        return 0
    if isinstance(data, dict):
        data = data.get("data")
    try:
        return max(0, int(data))
    except (TypeError, ValueError):
        return 0


def add_wechat_accounts(job_id: int) -> list[dict]:
    """未呼客户-加微账号下拉：按任务加微配置取可选项。"""
    job_id = int(job_id)

    def loader() -> list[dict]:
        raw = tanyibot.get(
            "/apiEngine/robotCallJob/getById",
            params={"robotCallJobId": job_id, "systemType": "CALL_OUT"},
        ) or {}
        job = raw.get("robotCallJob") if isinstance(raw, dict) else None
        if not isinstance(job, dict):
            return []
        if str(job.get("addFriendStatus") or "").upper() == "NOT_SEND":
            return []
        method = str(job.get("wechatCpAddFriend") or "").upper()
        if method == "YIWISE_SCRM_AUTO":
            data = tanyibot.get(
                "/apiEngine/robotCallJob/scrmWechatList",
                params={
                    "searchWords": "",
                    "addWechatType": job.get("addWechatType") or "",
                },
            ) or []
            rows = data if isinstance(data, list) else (
                data.get("data") if isinstance(data, dict) else []
            )
            result: list[dict] = []
            for row in rows or []:
                if not isinstance(row, dict):
                    continue
                value = row.get("wxworkUserId") or row.get("userId")
                if not value:
                    continue
                name = str(row.get("userName") or "").strip()
                phone = str(row.get("bindPhoneNumber") or "").strip()
                label = f"{name} {phone}".strip() or str(value)
                result.append({"value": str(value), "label": label})
            return result
        if method == "YIWISE_SCRM_MANUAL":
            data = tanyibot.get(
                "/apiEngine/robotCallJob/scrmManualWechatList",
                params={"searchWords": ""},
            ) or []
            rows = data if isinstance(data, list) else (
                data.get("data") if isinstance(data, dict) else []
            )
            result = []
            for row in rows or []:
                if not isinstance(row, dict):
                    continue
                value = row.get("wxworkUserId") or row.get("userId")
                if not value:
                    continue
                label = str(row.get("userName") or "").strip() or str(value)
                result.append({"value": str(value), "label": label})
            return result
        return []

    return _options(f"aicc:opts:add_wechat_accounts:{job_id}", loader)


def white_groups() -> list[dict]:
    """客户白名单组：已切 OpenAPI customerWhiteGroup 接口。"""
    return _options(
        "aicc:opts:white_groups",
        lambda: [
            {
                "id": int(
                    row.get("customerWhiteGroupId")
                    or row.get("customerBlackGroupId")
                    or 0
                ),
                "name": row.get("name")
                or f"客户分组-{row.get('customerWhiteGroupId') or row.get('customerBlackGroupId')}",
                "status": row.get("type") or "",
            }
            for row in _paged_openapi_get(
                "/apiOpen/v1/customerWhiteGroup/selectCustomerWhiteGroupPageList"
            )
            if row.get("customerWhiteGroupId") or row.get("customerBlackGroupId")
        ],
    )


def task_folders() -> list[dict]:
    try:
        rows = tanyibot.get(
            "/apiEngine/robotCallJobFolder/treeFolder",
            params={"systemType": "CALL_OUT"},
        ) or []
    except Exception as exc:
        log.warning("拉取任务文件夹失败：%s", exc)
        return []
    return _flatten_folders(rows)


def _flatten_folders(rows: list[Any], depth: int = 0) -> list[dict]:
    result: list[dict] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        folder_id = row.get("folderId") or row.get("id")
        if folder_id:
            name = row.get("name") or row.get("folderName") or f"文件夹-{folder_id}"
            result.append({"id": int(folder_id), "name": f"{'　' * depth}{name}"})
        children = row.get("children") or row.get("subFolders") or []
        if children:
            result.extend(_flatten_folders(children, depth + 1))
    return result


# 允许发起启动的任务状态；与 aicc_enums.STARTABLE_TASK_STATUSES 对齐，
# 避免出现「能启动但下拉里选不到」的漏项
STARTABLE_STATUSES = STARTABLE_TASK_STATUSES

# openapi 按状态检索只接受官方枚举；PAUSED / STOPPED 是后台历史别名，
# 传进 status 会返回 500「系统未知错误」，因此不参与逐状态拉取
OPENAPI_STARTABLE_STATUSES = tuple(
    status for status in sorted(STARTABLE_STATUSES) if status not in ("PAUSED", "STOPPED")
)


def _startable_jobs_openapi() -> list[dict]:
    """OpenAPI 通道：按可启动状态逐个查询，避免全量翻页与条数上限。

    getJobs 的 status 只支持单状态筛选；PAUSED / STOPPED 会 500，已从状态集合剔除。
    """
    jobs: dict[int, dict] = {}
    for status in OPENAPI_STARTABLE_STATUSES:
        for page in range(1, MAX_PAGES + 1):
            data = tanyibot_openapi.get(
                "/apiOpen/v1/job/getJobs",
                params={"status": status, "pageNum": page, "pageSize": PAGE_SIZE},
            ) or {}
            rows = data.get("content") or []
            for row in rows:
                job_id = row.get("robotCallJobId")
                row_status = str(row.get("status") or "")
                if not job_id or row_status not in STARTABLE_STATUSES:
                    continue
                jobs[int(job_id)] = {
                    "id": int(job_id),
                    "name": row.get("name") or f"任务-{job_id}",
                    "status": row_status,
                    "dialogFlowName": row.get("dialogFlowName") or "",
                }
            if page >= int(data.get("pages") or 1) or not rows:
                break
    return sorted(jobs.values(), key=lambda item: -item["id"])


def startable_jobs() -> list[dict]:
    """可启动状态的任务，供启动表单下拉。"""
    return _options("aicc:opts:startable_jobs", _startable_jobs_openapi)
