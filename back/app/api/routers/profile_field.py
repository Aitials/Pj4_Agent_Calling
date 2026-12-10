"""档案字段定义管理路由（增删改查中的“查、增、改、启停”，不提供物理删除）。"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.services import profile_field_service

log = logging.getLogger("profile_field_api")

router = APIRouter(prefix="/api/profile-fields", tags=["profile-fields"])


class FieldCreateIn(BaseModel):
    version: str
    field_name: str
    data_type: str
    description: str = ""
    agent_visible: int = 1
    sort_order: int | None = None


class FieldUpdateIn(BaseModel):
    field_key: str | None = None
    field_name: str | None = None
    data_type: str | None = None
    description: str | None = None
    agent_visible: int | None = None
    sort_order: int | None = None


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except HTTPException:
        raise
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        log.exception("字段定义操作异常")
        raise HTTPException(
            status_code=502, detail="字段定义操作失败，请稍后重试"
        ) from exc


@router.get("/versions")
def versions() -> dict:
    return _call(profile_field_service.list_versions)


@router.get("")
def list_fields(version: str = "") -> dict:
    return _call(profile_field_service.list_fields, version)


@router.post("")
def create_field(payload: FieldCreateIn) -> dict:
    return _call(
        profile_field_service.create_field,
        payload.model_dump(exclude_unset=True),
    )


@router.put("/{field_id}")
def update_field(field_id: int, payload: FieldUpdateIn) -> dict:
    return _call(
        profile_field_service.update_field,
        field_id,
        payload.model_dump(exclude_unset=True),
    )


@router.post("/{field_id}/enable")
def enable_field(field_id: int) -> dict:
    return _call(profile_field_service.enable_field, field_id)


@router.post("/{field_id}/disable")
def disable_field(field_id: int) -> dict:
    return _call(profile_field_service.disable_field, field_id)
