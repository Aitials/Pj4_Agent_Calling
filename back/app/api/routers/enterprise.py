"""企业渠道凭证配置路由。"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.services import enterprise_credentials_service

log = logging.getLogger("enterprise_api")

router = APIRouter(prefix="/api/enterprise", tags=["enterprise"])


class CredentialsIn(BaseModel):
    values: dict[str, str]


@router.get("/credentials")
def read_credentials() -> dict:
    return {"values": enterprise_credentials_service.read_credentials()}


@router.put("/credentials")
def save_credentials(payload: CredentialsIn) -> dict:
    try:
        return enterprise_credentials_service.save_credentials(payload.values)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        log.exception("企业渠道凭证保存失败")
        raise HTTPException(status_code=502, detail="凭证保存失败，请稍后重试") from exc
