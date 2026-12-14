"""通话设置 API 路由（全部透传一知）。"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.clients import tanyibot
from app.services import settings_service

log = logging.getLogger("settings_api")

router = APIRouter(prefix="/api/settings", tags=["settings"])


class WaitingTimeoutIn(BaseModel):
    task_waiting_timeout: int


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except tanyibot.AiccError as exc:
        log.warning("通话设置操作失败：%s（错误码 %s）", exc.message, exc.code)
        raise HTTPException(status_code=502, detail=exc.message) from exc
    except Exception as exc:  # noqa: BLE001
        log.exception("通话设置操作异常")
        raise HTTPException(status_code=502, detail="设置操作失败，请稍后重试") from exc


@router.get("/waiting-timeout")
def waiting_timeout() -> dict:
    return _call(settings_service.load_waiting_timeout)


@router.post("/waiting-timeout")
def save_waiting_timeout(payload: WaitingTimeoutIn) -> dict:
    return _call(settings_service.save_waiting_timeout, payload.task_waiting_timeout)
