"""计费汇总 API 路由。"""

from __future__ import annotations

import logging
from datetime import date, timedelta

from fastapi import APIRouter, HTTPException

from app.clients import tanyibot
from app.services import billing_service

log = logging.getLogger("billing_api")

router = APIRouter(prefix="/api/billing", tags=["billing"])


def _dates(start_date: str, end_date: str) -> tuple[date, date]:
    today = date.today()
    try:
        end = billing_service.parse_date(end_date, today)
        start = billing_service.parse_date(start_date, end - timedelta(days=30))
    except ValueError as exc:
        raise HTTPException(
            status_code=400, detail="日期格式不正确，请使用 YYYY-MM-DD"
        ) from exc
    if start > end:
        start, end = end, start
    return start, end


def _call(fn, *args):
    try:
        return fn(*args)
    except tanyibot.AiccError as exc:
        log.warning("计费查询失败：%s（错误码 %s）", exc.message, exc.code)
        raise HTTPException(status_code=502, detail=exc.message) from exc
    except Exception as exc:
        log.exception("计费查询异常")
        raise HTTPException(status_code=502, detail="计费数据获取失败，请稍后重试") from exc


@router.get("/overview")
def overview(
    dim: str = "line",
    type: int = 0,
    start_date: str = "",
    end_date: str = "",
    task_id: str = "",
    phone_id: str = "",
    user_id: str = "",
) -> dict:
    start, end = _dates(start_date, end_date)
    dim = "task" if dim == "task" else "line"
    return _call(
        billing_service.load_overview, dim, type, start, end, task_id, phone_id, user_id
    )


@router.get("/call-details")
def call_details(
    page: int = 1,
    page_size: int = 20,
    begin_date: str = "",
    end_date: str = "",
    phone: str = "",
    task_id: str = "",
    user_id: str = "",
    model: str = "ALL",
) -> dict:
    begin, end = _dates(begin_date, end_date)
    page = max(1, page)
    page_size = min(200, max(1, page_size))
    return _call(
        billing_service.load_call_details,
        page,
        page_size,
        begin,
        end,
        phone,
        task_id,
        user_id,
        model,
    )


@router.get("/sms")
def sms(start_date: str = "", end_date: str = "", task_ids: str = "") -> dict:
    start, end = _dates(start_date, end_date)
    rows = _call(billing_service.load_sms, start, end, task_ids)
    return {"rows": rows, "total": len(rows)}


@router.get("/fare")
def fare() -> dict:
    return _call(billing_service.load_fare)


@router.get("/options")
def options() -> dict:
    return _call(billing_service.load_options)
