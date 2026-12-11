"""客户档案 API 路由（只读）。

列表 / 详情复用档案公共服务，通话历史与分析记录走公共仓储。
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException

from app.repositories import analysis_repo, call_record_repo
from app.services import profile_service

log = logging.getLogger("subjects_api")

router = APIRouter(prefix="/api/subjects", tags=["subjects"])


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        log.exception("客户档案查询异常")
        raise HTTPException(
            status_code=502, detail="客户档案数据获取失败，请稍后重试"
        ) from exc


def _ensure_subject(subject_key: str) -> None:
    name = profile_service.get_subject_name(subject_key)
    if not name:
        raise HTTPException(status_code=404, detail="未找到该主体档案")


@router.get("")
def list_subjects(
    keyword: str = "",
    page: int = 1,
    size: int = 20,
    version: str = "",
    last_intent_level: str = "",
    best_intent_level: str = "",
    blacklist: str = "",
    call_times_min: int | None = None,
    call_times_max: int | None = None,
    last_call_start: str = "",
    last_call_end: str = "",
    created_start: str = "",
    created_end: str = "",
) -> dict:
    filters = {
        "last_intent_level": last_intent_level,
        "best_intent_level": best_intent_level,
        "blacklist": blacklist,
        "call_times_min": call_times_min,
        "call_times_max": call_times_max,
        "last_call_start": last_call_start,
        "last_call_end": last_call_end,
        "created_start": created_start,
        "created_end": created_end,
    }
    return _call(
        profile_service.search_subjects_page,
        keyword=keyword,
        page=page,
        size=size,
        version=version or None,
        filters=filters,
    )


@router.get("/{subject_key}")
def subject_detail(subject_key: str) -> dict:
    detail = _call(profile_service.build_detail, subject_key)
    if not detail:
        raise HTTPException(status_code=404, detail="未找到该主体档案")
    return detail


@router.get("/{subject_key}/calls")
def subject_calls(subject_key: str, page: int = 1, size: int = 20) -> dict:
    _call(_ensure_subject, subject_key)
    return _call(call_record_repo.list_subject_calls, subject_key, page=page, size=size)


@router.get("/{subject_key}/analyses")
def subject_analyses(
    subject_key: str, page: int = 1, size: int = 20, latest_only: int = 0
) -> dict:
    _call(_ensure_subject, subject_key)
    return _call(
        analysis_repo.list_by_subject,
        subject_key,
        page=page,
        size=size,
        latest_only=bool(latest_only),
    )
