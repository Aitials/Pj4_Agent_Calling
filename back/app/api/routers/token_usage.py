"""Token 用量与月度额度查询路由。"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException

from app.services import llm_usage_service

log = logging.getLogger("token_usage_api")

router = APIRouter(prefix="/api/token-usage", tags=["token-usage"])


@router.get("/overview")
def overview() -> dict:
    try:
        return llm_usage_service.overview()
    except Exception as exc:  # noqa: BLE001
        log.exception("Token 用量概览查询失败")
        raise HTTPException(status_code=502, detail="用量查询失败，请稍后重试") from exc


@router.get("/daily")
def daily(start: str = "", end: str = "") -> dict:
    try:
        return llm_usage_service.daily_usage(start=start, end=end)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        log.exception("Token 每日用量查询失败")
        raise HTTPException(status_code=502, detail="每日用量查询失败，请稍后重试") from exc


@router.get("/logs")
def logs(page: int = 1, size: int = 20, scene: str = "", thread_id: str = "") -> dict:
    try:
        return llm_usage_service.list_logs(
            page=page, size=size, scene=scene, thread_id=thread_id
        )
    except Exception as exc:  # noqa: BLE001
        log.exception("Token 用量明细查询失败")
        raise HTTPException(status_code=502, detail="用量明细查询失败，请稍后重试") from exc
