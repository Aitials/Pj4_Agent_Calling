"""联系历史路由：本地通话记录列表、详情与按需 AI 分析报告。"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException

from app.repositories import analysis_repo, call_record_repo

log = logging.getLogger("call_history_api")

router = APIRouter(prefix="/api/call-history", tags=["call-history"])


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        log.exception("联系历史查询异常")
        raise HTTPException(
            status_code=502, detail="通话记录获取失败，请稍后重试"
        ) from exc


@router.get("")
def list_records(
    record_id: str = "",
    phone: str = "",
    customer_name: str = "",
    local_job_no: str = "",
    call_status: str = "",
    supplier_level: str = "",
    start_time: str = "",
    end_time: str = "",
    min_duration: int | None = None,
    max_duration: int | None = None,
    page: int = 1,
    size: int = 20,
) -> dict:
    return _call(
        call_record_repo.search_call_records,
        record_id=record_id,
        phone=phone,
        customer_name=customer_name,
        local_job_no=local_job_no,
        call_status=call_status,
        supplier_level=supplier_level,
        start_time=start_time,
        end_time=end_time,
        min_duration=min_duration,
        max_duration=max_duration,
        page=page,
        size=size,
    )


@router.get("/{record_id}")
def record_detail(record_id: str) -> dict:
    detail = _call(call_record_repo.get_call_record_detail, record_id)
    if not detail:
        raise HTTPException(status_code=404, detail="未找到该通话记录")
    return detail


@router.get("/{record_id}/ai-report")
def ai_report(record_id: str, version: int = 0) -> dict:
    versions = _call(analysis_repo.list_versions, record_id)
    current = None
    if versions:
        chosen = version or int(versions[0].get("version") or 0)
        if chosen:
            current = _call(analysis_repo.get_report, record_id, chosen)
        if not current:
            current = _call(analysis_repo.get_report, record_id, None)
    return {"record_id": record_id, "versions": versions, "current": current}
