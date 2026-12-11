"""任务名单导入路由：模板下载、上传、进度、确认与取消。"""

from __future__ import annotations

import logging
from urllib.parse import quote

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from app.clients import tanyibot, tanyibot_openapi
from app.core.aicc_enums import ENDED_TASK_STATUSES
from app.services import aicc_list_import, call_task_service, profile_service

log = logging.getLogger("call_task_import_api")

router = APIRouter(prefix="/api/call-task-imports", tags=["call-task-imports"])

TEMPLATE_NAME = "一知名单导入模板.xlsx"


class SubjectImportIn(BaseModel):
    subject_keys: list[str] = []


class BatchFilterIn(BaseModel):
    keyword: str = ""
    version: str = ""
    last_intent_level: str = ""
    best_intent_level: str = ""
    blacklist: str = ""
    call_times_min: int | None = None
    call_times_max: int | None = None
    last_call_start: str = ""
    last_call_end: str = ""
    created_start: str = ""
    created_end: str = ""
    limit: int = 0


def _batch_filters(payload: BatchFilterIn) -> dict:
    return {
        "last_intent_level": payload.last_intent_level,
        "best_intent_level": payload.best_intent_level,
        "blacklist": payload.blacklist,
        "call_times_min": payload.call_times_min,
        "call_times_max": payload.call_times_max,
        "last_call_start": payload.last_call_start,
        "last_call_end": payload.last_call_end,
        "created_start": payload.created_start,
        "created_end": payload.created_end,
    }


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except HTTPException:
        raise
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (tanyibot.AiccError, tanyibot_openapi.OpenApiError) as exc:
        raise HTTPException(
            status_code=400, detail=exc.message or str(exc)
        ) from exc
    except Exception as exc:  # noqa: BLE001
        log.exception("任务名单导入操作失败")
        raise HTTPException(status_code=502, detail="名单导入失败，请稍后重试") from exc


@router.get("/template")
def download_template() -> Response:
    content = aicc_list_import.template_bytes()
    return Response(
        content=content,
        media_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
        headers={
            "Content-Disposition": (
                'attachment; filename="aicc_list_template.xlsx"; '
                "filename*=UTF-8''" + quote(TEMPLATE_NAME)
            )
        },
    )


@router.post("/{task_id}")
async def upload_list(task_id: int, file: UploadFile = File(...)) -> dict:
    content = await file.read()
    task = _call(call_task_service.get_task, task_id, False)["task"]
    if task.get("status") in ENDED_TASK_STATUSES:
        raise HTTPException(status_code=400, detail="任务已结束，不能继续导入名单")
    return _call(
        aicc_list_import.start_import,
        task_id,
        task.get("name") or f"任务-{task_id}",
        file.filename or "",
        content,
    )


@router.post("/{task_id}/subjects")
def import_subjects(task_id: int, payload: SubjectImportIn) -> dict:
    """把网页勾选的客户档案按主号码导入未开始任务。"""
    task = _call(call_task_service.get_task, task_id, False)["task"]
    status = str(task.get("status") or "").upper()
    if status != "NOT_STARTED":
        raise HTTPException(status_code=400, detail="只能导入未开始任务")
    return _call(
        aicc_list_import.start_subject_import,
        task_id,
        task.get("name") or f"任务-{task_id}",
        payload.subject_keys,
    )


@router.post("/batch/preview")
def batch_preview(payload: BatchFilterIn) -> dict:
    """批量导入窗口 1：按筛选条件返回匹配数量与前 2 条样例。"""
    data = _call(
        profile_service.search_subjects_page,
        keyword=payload.keyword,
        page=1,
        size=2,
        version=payload.version or None,
        filters=_batch_filters(payload),
    )
    total = int(data.get("total") or 0)
    return {
        "total": total,
        "limit": min(total, aicc_list_import.MAX_BATCH_IMPORT),
        "max_limit": aicc_list_import.MAX_BATCH_IMPORT,
        "sample": data.get("items") or [],
    }


@router.post("/batch/import/{task_id}")
def batch_import(task_id: int, payload: BatchFilterIn) -> dict:
    """按筛选结果取前 N 个客户导入未开始任务。"""
    task = _call(call_task_service.get_task, task_id, False)["task"]
    status = str(task.get("status") or "").upper()
    if status != "NOT_STARTED":
        raise HTTPException(status_code=400, detail="只能导入未开始任务")

    limit = int(payload.limit or 0)
    if limit < 1:
        raise HTTPException(status_code=400, detail="导入数量必须大于等于 1")
    limit = min(limit, aicc_list_import.MAX_BATCH_IMPORT)

    keys = _call(
        profile_service.list_subject_keys,
        keyword=payload.keyword,
        version=payload.version or None,
        filters=_batch_filters(payload),
        limit=limit,
    )
    if not keys:
        raise HTTPException(status_code=400, detail="筛选结果为空，无法导入")
    return _call(
        aicc_list_import.start_subject_import,
        task_id,
        task.get("name") or f"任务-{task_id}",
        keys,
    )


@router.get("/candidates")
def import_candidates(
    keyword: str = "", page: int = 1, page_size: int = 50
) -> dict:
    """可导入的未开始任务列表。"""
    return _call(
        call_task_service.list_tasks,
        page=page,
        page_size=page_size,
        keyword=keyword,
        status="NOT_STARTED",
        order_type="CREATE_TIME",
        refresh=True,
    )


@router.get("/{token}")
def import_status(token: str) -> dict:
    return _call(aicc_list_import.get_import, token)


@router.post("/{token}/confirm")
def confirm_import(token: str) -> dict:
    return _call(aicc_list_import.confirm_import, token)


@router.post("/{token}/cancel")
def cancel_import(token: str) -> dict:
    return _call(aicc_list_import.cancel_import, token)
