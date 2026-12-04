"""兼容层：历史代码仍可 import 本模块。

新代码请使用：
    - app.services.profile_service（行业档案）
    - app.core.blocklist（公共黑名单）
    - app.repositories.contact_repo（联系人回写）
    - app.db.mysql（公共连接）
"""

from __future__ import annotations

from app.core import blocklist
from app.db.mysql import DatabaseError, connect
from app.profiles.enterprise.repository import (
    CONTACT_COLUMNS,
    PROFILE_COLUMNS,
    get_profile,
    get_subject_name,
    refresh_call_aggregates,
    search_customers,
)
from app.repositories import contact_repo


def get_contact_guard(phone: str) -> dict | None:
    if not (phone or "").strip():
        return None
    return blocklist.check_guard(phone)


def mark_contact_blocked(
    phone: str, reason: str, subject_key: str | None = None, conn=None
) -> int:
    return contact_repo.mark_blocked(phone, reason, subject_key or "", conn=conn)


__all__ = [
    "CONTACT_COLUMNS",
    "DatabaseError",
    "PROFILE_COLUMNS",
    "connect",
    "get_contact_guard",
    "get_profile",
    "get_subject_name",
    "mark_contact_blocked",
    "refresh_call_aggregates",
    "search_customers",
]
