"""商机分析 API 路由。"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException

from app.clients import tanyibot
from app.services import business_analysis_service

log = logging.getLogger("business_analysis_api")

router = APIRouter(prefix="/api/business-analysis", tags=["business-analysis"])


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except tanyibot.AiccError as exc:
        log.warning("商机分析查询失败：%s（错误码 %s）", exc.message, exc.code)
        raise HTTPException(status_code=502, detail=exc.message) from exc
    except Exception as exc:  # noqa: BLE001
        log.exception("商机分析查询异常")
        raise HTTPException(status_code=502, detail="商机分析数据获取失败，请稍后重试") from exc


@router.get("/intent")
def intent(
    stats_dim: str = "STATS_CALL_JOB",
    stats_id: str = "",
    start_date: str = "",
    end_date: str = "",
) -> dict:
    return _call(
        business_analysis_service.load_intent,
        stats_dim=stats_dim,
        stats_id=stats_id,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/hourly")
def hourly(
    stats_dim: str = "STATS_CALL_JOB",
    stats_id: str = "",
    start_date: str = "",
    end_date: str = "",
    analysis_info_type: str = "CALL",
) -> dict:
    return _call(
        business_analysis_service.load_hourly,
        stats_dim=stats_dim,
        stats_id=stats_id,
        start_date=start_date,
        end_date=end_date,
        analysis_info_type=analysis_info_type,
    )


@router.get("/location")
def location(
    stats_dim: str = "STATS_CALL_JOB",
    stats_id: str = "",
    start_date: str = "",
    end_date: str = "",
    scope: str = "province",
    province: str = "",
) -> dict:
    return _call(
        business_analysis_service.load_location,
        stats_dim=stats_dim,
        stats_id=stats_id,
        start_date=start_date,
        end_date=end_date,
        scope=scope,
        province=province,
    )


@router.get("/provinces")
def provinces() -> dict:
    return _call(business_analysis_service.load_provinces)


@router.get("/options")
def options(keyword: str = "") -> dict:
    return _call(business_analysis_service.load_options, keyword=keyword)
