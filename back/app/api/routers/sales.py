"""销售名单查询路由（只读 BFF）。

直接查 sales_assignee 表，支持按姓名/各渠道 ID 模糊搜索，分页返回。
不涉及写入和轮转逻辑——那些保留在 dispatch_repo.py / routes 侧。
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException

from app.repositories import sales_assignee_repo

log = logging.getLogger("sales_api")

router = APIRouter(prefix="/api/sales", tags=["sales"])


@router.get("")
def list_sales(keyword: str = "", page: int = 1, size: int = 20) -> dict:
    try:
        result = sales_assignee_repo.list_sales(page=page, size=size, keyword=keyword)
    except Exception as exc:  # noqa: BLE001
        log.exception("销售名单查询失败")
        raise HTTPException(status_code=502, detail="销售名单查询失败，请稍后重试") from exc

    return result
