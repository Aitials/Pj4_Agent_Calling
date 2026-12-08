"""Token 余额查询路由。"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException

from app.services import balance_service

log = logging.getLogger("token_balance_api")

router = APIRouter(prefix="/api/token-balance", tags=["token-balance"])


@router.get("")
def balance(refresh: int = 0) -> dict:
    try:
        return balance_service.get_balances(refresh=bool(refresh))
    except Exception as exc:
        log.exception("余额查询异常")
        raise HTTPException(status_code=502, detail="余额查询失败，请稍后重试") from exc
