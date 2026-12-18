"""呼叫任务 API。"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Query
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


@router.get("/{task_id}/filter-options")
def filter_options(task_id: int) -> dict:
    try:
        return call_task_service.filter_options(task_id)
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc) from exc


@router.get("/{task_id}/uncalled")
def list_uncalled(
    task_id: int,
    page: int = 1,
    page_size: int = 20,
    refresh: bool = False,
    called_phone_number: str = "",
    customer_person_name: str = "",
    task_status: str = "",
    import_time_start: str = "",
    import_time_end: str = "",
    last_import_time_start: str = "",
    last_import_time_end: str = "",
    add_wechat_account_ids: list[str] | None = Query(default=None),
) -> dict:
    try:
        return call_task_service.list_uncalled(
            task_id,
            page,
            page_size,
            refresh,
            called_phone_number=called_phone_number,
            customer_person_name=customer_person_name,
            task_status=task_status,
            import_time_start=import_time_start,
            import_time_end=import_time_end,
            last_import_time_start=last_import_time_start,
            last_import_time_end=last_import_time_end,
            add_wechat_account_ids=add_wechat_account_ids,
        )
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc) from exc


@router.get("/{task_id}/called")
def list_called(
    task_id: int,
    page: int = 1,
    page_size: int = 20,
    refresh: bool = False,
    called_phone_number: str = "",
    call_record_id: str = "",
    customer_person_name: str = "",
    result_statuses: list[str] | None = Query(default=None),
    intent_level_codes: list[int] | None = Query(default=None),
    customer_concern: list[str] | None = Query(default=None),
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
    try:
        return call_task_service.list_called(
            task_id,
            page,
            page_size,
            refresh,
            called_phone_number=called_phone_number,
            call_record_id=call_record_id,
            customer_person_name=customer_person_name,
            result_statuses=result_statuses,
            intent_level_codes=intent_level_codes,
            customer_concern=customer_concern,
            redial_times=redial_times,
            import_time_start=import_time_start,
            import_time_end=import_time_end,
            earliest_creation_time=earliest_creation_time,
            latest_creation_time=latest_creation_time,
            chat_duration_min=chat_duration_min,
            chat_duration_max=chat_duration_max,
            chat_round_min=chat_round_min,
            chat_round_max=chat_round_max,
            call_count_min=call_count_min,
            call_count_max=call_count_max,
            last_call_record=last_call_record,
            real_intent=real_intent,
        )
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc) from exc


@router.get("/{task_id}/filtered")
def list_filtered(
    task_id: int,
    page: int = 1,
    page_size: int = 20,
    refresh: bool = False,
    called_phone_number: str = "",
    customer_person_name: str = "",
    filter_type_list: list[str] | None = Query(default=None),
    earliest_creation_time: str = "",
    latest_creation_time: str = "",
    exclude_called: bool = True,
    last_filter: bool = True,
    called_min: int | None = None,
    called_max: int | None = None,
) -> dict:
    try:
        return call_task_service.list_filtered(
            task_id,
            page,
            page_size,
            refresh,
            called_phone_number=called_phone_number,
            customer_person_name=customer_person_name,
            filter_type_list=filter_type_list,
            earliest_creation_time=earliest_creation_time,
            latest_creation_time=latest_creation_time,
            exclude_called=exclude_called,
            last_filter=last_filter,
            called_min=called_min,
            called_max=called_max,
        )
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc) from exc


@router.get("/{task_id}/sms")
def list_sms(
    task_id: int,
    page: int = 1,
    page_size: int = 20,
    refresh: bool = False,
    phone_number: str = "",
    record_id: str = "",
    sms_template_id: int | None = None,
    send_status: str = "",
    report_status: str = "",
    send_start_time: str = "",
    send_end_time: str = "",
) -> dict:
    try:
        return call_task_service.list_sms(
            task_id,
            page,
            page_size,
            refresh,
            phone_number=phone_number,
            record_id=record_id,
            sms_template_id=sms_template_id,
            send_status=send_status,
            report_status=report_status,
            send_start_time=send_start_time,
            send_end_time=send_end_time,
        )
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc) from exc


@router.get("/{task_id}/logs")
def list_logs(
    task_id: int,
    page: int = 1,
    page_size: int = 20,
    refresh: bool = False,
    operation_type: str = "",
    create_user_id: int | None = None,
    start_date: str = "",
    end_date: str = "",
) -> dict:
    try:
        return call_task_service.list_logs(
            task_id,
            page,
            page_size,
            refresh,
            operation_type=operation_type,
            create_user_id=create_user_id,
            start_date=start_date,
            end_date=end_date,
        )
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
