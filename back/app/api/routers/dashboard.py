"""首页看板 API 路由。"""

from __future__ import annotations

import logging
from datetime import date

from fastapi import APIRouter, HTTPException

from app.clients import tanyibot
from app.services import dashboard_service

log = logging.getLogger("dashboard_api")

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/summary")
def summary(
    start_date: str = "",
    end_date: str = "",
    trend_start_date: str = "",
    trend_end_date: str = "",
) -> dict:
    """返回首页看板聚合数据；日期缺省为今天，格式 YYYY-MM-DD。

    trend_* 为「通话状态」图表区间，留空时与 KPI 区间一致。
    """
    today = date.today()
    try:
        start = dashboard_service.parse_date(start_date, today)
        end = dashboard_service.parse_date(end_date, today)
        trend_start = dashboard_service.parse_date(trend_start_date, start)
        trend_end = dashboard_service.parse_date(trend_end_date, end)
    except ValueError as exc:
        raise HTTPException(
            status_code=400, detail="日期格式不正确，请使用 YYYY-MM-DD"
        ) from exc

    if start > end:
        start, end = end, start
    if trend_start > trend_end:
        trend_start, trend_end = trend_end, trend_start

    try:
        return dashboard_service.build_summary(start, end, trend_start, trend_end)
    except tanyibot.AiccError as exc:
        log.warning("看板查询失败：%s（错误码 %s）", exc.message, exc.code)
        raise HTTPException(status_code=502, detail=exc.message) from exc
    except Exception as exc:  # 网络抖动等非业务异常
        log.exception("看板查询异常")
        raise HTTPException(status_code=502, detail="看板数据获取失败，请稍后重试") from exc
