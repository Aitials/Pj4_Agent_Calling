"""呼叫任务 API。"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.clients import tanyibot, tanyibot_openapi
from app.services import call_task_service

log = logging.getLogger("call_task_api")

router = APIRouter(prefix="/api/call-tasks", tags=["call-tasks"])


class TaskPayload(BaseModel):
    name: str = ""
    dialog_flow_id: int = 0
    phone_number_ids: list[int] = []
    concurrency_quota: int = 1
    robot_count: int = 1
    daily_start_time: str = "09:00:00"
    daily_end_time: str = "18:00:00"
    days_of_week: list[str] = []
    mode: str = "MANUAL"
    priority: int = 100
    description: str = ""
    # 新建任务高级选项（官方旧版 job/create）
    start_time: str = ""
    is_prior: bool = False
    cs_staff_group_id: int = 0
    sms_template_id: int = 0
    redial_times: int = 0
    redial_interval: int = 0
    redial_condition: list[str] = []
    customer_white_group_ids: list[int] = []


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, (tanyibot.AiccError, tanyibot_openapi.OpenApiError)):
        return HTTPException(status_code=400, detail=exc.message or str(exc))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=400, detail=str(exc))
    log.exception("呼叫任务操作失败")
    return HTTPException(status_code=502, detail="呼叫任务操作失败，请稍后重试")


@router.get("")
def list_tasks(
    page: int = 1,
    page_size: int = 20,
    keyword: str = "",
    status: str = "ALL",
    folder_id: str = "",
    order_type: str = "CREATE_TIME",
    refresh: bool = False,
) -> dict:
    try:
        return call_task_service.list_tasks(
            page=page,
            page_size=page_size,
            keyword=keyword,
            status=status,
            folder_id=folder_id,
            order_type=order_type,
            refresh=refresh,
        )
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc) from exc


@router.get("/options")
def options() -> dict:
    try:
        return call_task_service.options()
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc) from exc


@router.get("/{task_id}")
def get_task(task_id: int, refresh: bool = False) -> dict:
    try:
        return call_task_service.get_task(task_id, refresh=refresh)
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc) from exc


@router.get("/{task_id}/uncalled")
def list_uncalled(
    task_id: int,
    page: int = 1,
    page_size: int = 20,
    refresh: bool = False,
) -> dict:
    try:
        return call_task_service.list_uncalled(task_id, page, page_size, refresh)
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc) from exc


@router.get("/{task_id}/called")
def list_called(
    task_id: int,
    page: int = 1,
    page_size: int = 20,
    refresh: bool = False,
) -> dict:
    try:
        return call_task_service.list_called(task_id, page, page_size, refresh)
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc) from exc


@router.get("/{task_id}/filtered")
def list_filtered(
    task_id: int,
    page: int = 1,
    page_size: int = 20,
    refresh: bool = False,
) -> dict:
    try:
        return call_task_service.list_filtered(task_id, page, page_size, refresh)
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc) from exc


@router.get("/{task_id}/sms")
def list_sms(
    task_id: int,
    page: int = 1,
    page_size: int = 20,
    refresh: bool = False,
) -> dict:
    try:
        return call_task_service.list_sms(task_id, page, page_size, refresh)
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc) from exc


@router.get("/{task_id}/logs")
def list_logs(
    task_id: int,
    page: int = 1,
    page_size: int = 20,
    refresh: bool = False,
) -> dict:
    try:
        return call_task_service.list_logs(task_id, page, page_size, refresh)
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc) from exc


@router.post("")
def create_task(payload: TaskPayload) -> dict:
    try:
        return call_task_service.create_task(payload.model_dump())
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc) from exc


@router.patch("/{task_id}")
def update_task(task_id: int, payload: TaskPayload) -> dict:
    try:
        return call_task_service.update_task(task_id, payload.model_dump())
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc) from exc


@router.post("/{task_id}/start")
def start_task(task_id: int) -> dict:
    try:
        return call_task_service.start_task(task_id)
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc) from exc


@router.post("/{task_id}/pause")
def pause_task(task_id: int) -> dict:
    try:
        return call_task_service.pause_task(task_id)
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc) from exc
