"""通话统计 API 路由。"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException

from app.clients import tanyibot
from app.services import call_stats_service

log = logging.getLogger("call_stats_api")

router = APIRouter(prefix="/api/call-stats", tags=["call-stats"])


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except tanyibot.AiccError as exc:
        log.warning("通话统计查询失败：%s（错误码 %s）", exc.message, exc.code)
        raise HTTPException(status_code=502, detail=exc.message) from exc
    except Exception as exc:  # noqa: BLE001
        log.exception("通话统计查询异常")
        raise HTTPException(status_code=502, detail="通话统计数据获取失败，请稍后重试") from exc


@router.get("/summary")
def summary(
    view: str = "date",
    dimension: str = "customer",
    start_date: str = "",
    end_date: str = "",
    task_id: str = "",
    plan_id: str = "",
    page: int = 1,
    size: int = 20,
    refresh: int = 0,
) -> dict:
    return _call(
        call_stats_service.load_summary,
        view=view,
        dimension=dimension,
        start_date=start_date,
        end_date=end_date,
        task_id=task_id,
        plan_id=plan_id,
        page=page,
        size=size,
        refresh=bool(refresh),
    )


@router.get("/options")
def options(keyword: str = "") -> dict:
    return _call(call_stats_service.load_options, keyword=keyword)


@router.get("/charts")
def charts(
    dimension: str = "customer",
    start_date: str = "",
    end_date: str = "",
    task_id: str = "",
    plan_id: str = "",
    refresh: int = 0,
) -> dict:
    return _call(
        call_stats_service.load_charts,
        dimension=dimension,
        start_date=start_date,
        end_date=end_date,
        task_id=task_id,
        plan_id=plan_id,
        refresh=bool(refresh),
    )
