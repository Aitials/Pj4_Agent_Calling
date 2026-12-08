"""模型配置读写路由。"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.services import model_config_service

log = logging.getLogger("model_config_api")

router = APIRouter(prefix="/api/model-config", tags=["model-config"])


class ModelConfigIn(BaseModel):
    base_url: str = ""
    model: str = ""
    api_key: str = ""


@router.get("")
def read_config() -> dict:
    return model_config_service.read_config()


@router.post("")
def save_config(payload: ModelConfigIn) -> dict:
    try:
        return model_config_service.save_config(
            payload.base_url, payload.model, payload.api_key
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        log.exception("模型配置保存失败")
        raise HTTPException(status_code=502, detail="配置保存失败，请稍后重试") from exc
