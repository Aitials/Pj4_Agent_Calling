"""人员管理查询与开关路由。

直接查 person 表（销售是 enabled=1 的子集），支持按姓名/各渠道 ID 模糊搜索，分页返回。
管理后台只提供 enabled 开关，不涉及写入其他人员字段与轮转逻辑——
那些保留在 dispatch_repo.py / routes 侧。
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.repositories import sales_assignee_repo

log = logging.getLogger("sales_api")

router = APIRouter(prefix="/api/sales", tags=["sales"])


class EnabledIn(BaseModel):
    enabled: bool


@router.get("")
def list_sales(keyword: str = "", page: int = 1, size: int = 20) -> dict:
    try:
        result = sales_assignee_repo.list_sales(page=page, size=size, keyword=keyword)
    except Exception as exc:  # noqa: BLE001
        log.exception("人员列表查询失败")
        raise HTTPException(status_code=502, detail="人员列表查询失败，请稍后重试") from exc

    return result


@router.patch("/{person_id}/enabled")
def update_enabled(person_id: int, payload: EnabledIn) -> dict:
    try:
        exists = sales_assignee_repo.set_enabled(person_id, payload.enabled)
    except Exception as exc:  # noqa: BLE001
        log.exception("人员是否销售更新失败 person_id=%s", person_id)
        raise HTTPException(status_code=502, detail="保存失败，请稍后重试") from exc

    if not exists:
        raise HTTPException(status_code=404, detail="人员不存在")

    return {"id": person_id, "enabled": 1 if payload.enabled else 0}
