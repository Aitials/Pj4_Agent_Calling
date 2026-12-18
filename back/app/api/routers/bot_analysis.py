"""BOT 维度 AI 分析准入配置路由。"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.services import bot_analysis_service

log = logging.getLogger("bot_analysis_api")

router = APIRouter(prefix="/api/bot-analysis", tags=["bot-analysis"])


class BotAnalysisRuleIn(BaseModel):
    bot_id: int | None = None
    bot_name: str = ""
    intent_level_tag_id: int | None = None
    allowed_intent_codes: list[int] = []
    min_duration_seconds: int = 0


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        log.exception("BOT 分析准入配置操作异常")
        raise HTTPException(status_code=502, detail="BOT 分析准入配置操作失败，请稍后重试") from exc


@router.get("/rules")
def list_rules() -> dict:
    return _call(bot_analysis_service.list_rules_view)


@router.put("/rules/{bot_id}")
def save_rule(bot_id: int, payload: BotAnalysisRuleIn) -> dict:
    data = payload.model_dump()
    data["bot_id"] = bot_id
    return _call(bot_analysis_service.save_rule, data)


@router.delete("/rules/{bot_id}")
def delete_rule(bot_id: int) -> dict:
    return _call(bot_analysis_service.delete_rule, bot_id)
