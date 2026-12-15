"""通讯录查询路由（只读 BFF）。

统一三家渠道的表：feishu_user / dingtalk_user / wecom_user。
前端传 channel 参数，后端按表结构对齐成统一字段返回：
  name / channel_id / department / status / last_seen / source
不存在的字段填 null，前端展示时兜底为「-」。

同步：飞书渠道支持 POST /sync 触发一次拉取 + upsert。
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException

from app.repositories import (
    dingtalk_user_repo,
    feishu_user_repo,
    wecom_user_repo,
)

log = logging.getLogger("contact_api")

router = APIRouter(prefix="/api/contacts", tags=["contacts"])

_VALID_CHANNELS = {"feishu", "dingtalk", "wecom"}


def _normalize_rows(channel: str, rows: list[dict]) -> list[dict]:
    """把各渠道不同字段对齐成统一结构。"""
    normalized = []
    for r in rows:
        if channel == "feishu":
            normalized.append(
                {
                    "name": r.get("name") or r.get("en_name"),
                    "channel_id": r.get("open_id"),
                    "department": r.get("department_names"),
                    "status": "在职" if not r.get("is_deleted") else "离职",
                    "last_seen": r.get("synced_at"),
                    "source": None,
                }
            )
        elif channel == "dingtalk":
            normalized.append(
                {
                    "name": r.get("name"),
                    "channel_id": r.get("user_id"),
                    "department": r.get("department_names"),
                    "status": "在职" if not r.get("is_deleted") else "离职",
                    "last_seen": r.get("synced_at"),
                    "source": r.get("title"),  # 钉钉 title 放到 source 展示
                }
            )
        else:  # wecom
            normalized.append(
                {
                    "name": r.get("name"),
                    "channel_id": r.get("open_user_id"),
                    "department": None,
                    "status": None,
                    "last_seen": r.get("last_seen_at"),
                    "source": r.get("source"),
                }
            )
    return normalized


@router.get("")
def list_contacts(
    channel: str = "",
    keyword: str = "",
    page: int = 1,
    size: int = 20,
) -> dict:
    channel = (channel or "").strip().lower()
    if channel not in _VALID_CHANNELS:
        raise HTTPException(
            status_code=400,
            detail=f"channel 必须是 feishu / dingtalk / wecom，当前值：{channel}",
        )

    try:
        if channel == "feishu":
            result = feishu_user_repo.list_members(page=page, size=size, keyword=keyword)
        elif channel == "dingtalk":
            result = dingtalk_user_repo.list_members(page=page, size=size, keyword=keyword)
        else:
            result = wecom_user_repo.list_members(page=page, size=size, keyword=keyword)
    except Exception as exc:  # noqa: BLE001
        log.exception("通讯录查询失败 channel=%s", channel)
        raise HTTPException(status_code=502, detail="通讯录查询失败，请稍后重试") from exc

    return {
        "channel": channel,
        "total": result["total"],
        "rows": _normalize_rows(channel, result["rows"]),
    }


# 同步名单：仅飞书渠道支持（钉钉/企微暂未实现）
@router.post("/sync")
def sync_contacts(channel: str = "") -> dict:
    channel = (channel or "").strip().lower()
    if channel not in _VALID_CHANNELS:
        raise HTTPException(
            status_code=400,
            detail=f"channel 必须是 feishu / dingtalk / wecom，当前值：{channel}",
        )

    if channel != "feishu":
        raise HTTPException(
            status_code=400,
            detail="当前仅飞书渠道支持同步名单，钉钉 / 企微暂未开放",
        )

    try:
        from app.clients.feishu_api import list_all_users

        log.info("开始同步飞书通讯录…")
        users = list_all_users()
        written = feishu_user_repo.upsert_users(users)
        log.info("飞书通讯录同步完成：拉取 %d，写入/更新 %d", len(users), written)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        log.exception("飞书通讯录同步失败")
        raise HTTPException(status_code=502, detail=f"同步失败：{exc}") from exc

    return {
        "channel": channel,
        "fetched": len(users),
        "written": written,
        "message": f"已拉取 {len(users)} 名成员，写入/更新 {written} 条",
    }
