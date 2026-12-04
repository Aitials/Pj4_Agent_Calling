"""公共黑名单判断：主体级与号码级相互独立，不互相扩大。

判断来源：
    - 主体级：subject_blocklist（is_active=1）
    - 号码级：phone_blocklist（is_active=1）
    - 动态禁拨：customer_contact.block_reason
"""

from __future__ import annotations

import logging

import pymysql

from app.core.phone import normalize_phone
from app.db.mysql import connect

log = logging.getLogger("blocklist")

BLOCK_REASONS = {"EMPTY_NUMBER", "REJECTED", "NOT_OWNER", "DO_NOT_DISTURB"}


def _active_subject_reason(subject_key: str) -> str | None:
    if not subject_key:
        return None
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT `reason` FROM `subject_blocklist` "
                "WHERE `subject_key` = %s AND `is_active` = 1 LIMIT 1",
                (subject_key,),
            )
            row = cur.fetchone()
            if not row:
                return None
            return str(row["reason"]) if row.get("reason") else "主体黑名单"
    except pymysql.MySQLError as exc:
        log.warning("查询主体黑名单失败 subject=%s：%s", subject_key, exc)
        return None
    finally:
        conn.close()


def _active_phone_reason(phone: str) -> str | None:
    normalized = normalize_phone(phone)
    if not normalized:
        return None
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT `reason` FROM `phone_blocklist` "
                "WHERE `phone_normalized` = %s AND `is_active` = 1 LIMIT 1",
                (normalized,),
            )
            row = cur.fetchone()
            if not row:
                return None
            return str(row["reason"]) if row.get("reason") else "号码黑名单"
    except pymysql.MySQLError as exc:
        log.warning("查询号码黑名单失败 phone=%s：%s", normalized, exc)
        return None
    finally:
        conn.close()


def _contact_block_reason(phone: str) -> str | None:
    normalized = normalize_phone(phone)
    if not normalized:
        return None
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT `block_reason` FROM `customer_contact` "
                "WHERE `phone` = %s "
                "   OR REPLACE(REPLACE(REPLACE(`phone`, '-', ''), ' ', ''), '　', '') = %s "
                "LIMIT 1",
                (phone, normalized),
            )
            row = cur.fetchone()
            return str(row["block_reason"]).strip().upper() if row and row.get("block_reason") else None
    except pymysql.MySQLError as exc:
        log.warning("查询动态禁拨原因失败 phone=%s：%s", normalized, exc)
        return None
    finally:
        conn.close()


def check_guard(phone: str, subject_key: str | None = None) -> dict:
    """返回阻断信息；主体级与号码级分别标记，便于排查。"""
    subject_reason = _active_subject_reason(subject_key or "")
    phone_reason = _active_phone_reason(phone)
    contact_reason = _contact_block_reason(phone)

    result = {
        "blocked": False,
        "reason": None,
        "level": None,
        "subject_blocked": bool(subject_reason),
        "phone_blocked": bool(phone_reason),
        "subject_reason": subject_reason,
        "phone_reason": phone_reason,
        "contact_block_reason": contact_reason,
    }
    if subject_reason:
        result.update(blocked=True, reason="BLACKLIST_SUBJECT", level="SUBJECT")
    elif phone_reason:
        result.update(blocked=True, reason="BLACKLIST_PHONE", level="PHONE")
    elif contact_reason in BLOCK_REASONS:
        result.update(blocked=True, reason=contact_reason, level="PHONE")
    return result


def annotate_rows(rows: list[dict]) -> list[dict]:
    """给查询结果补充黑名单展示标记，批量查询避免 N+1。"""
    if not rows:
        return rows
    subject_keys = {
        str(row.get("subject_key") or "") for row in rows if row.get("subject_key")
    }
    phones = {
        str(contact.get("phone") or "")
        for row in rows
        for contact in (row.get("contacts") or [])
        if contact.get("phone")
    }
    blocked_subjects: set[str] = set()
    blocked_phones: set[str] = set()
    conn = connect()
    try:
        with conn.cursor() as cur:
            if subject_keys:
                placeholders = ",".join(["%s"] * len(subject_keys))
                cur.execute(
                    f"SELECT `subject_key` FROM `subject_blocklist` "
                    f"WHERE `is_active` = 1 AND `subject_key` IN ({placeholders})",
                    tuple(subject_keys),
                )
                blocked_subjects = {str(r["subject_key"]) for r in cur.fetchall()}
            if phones:
                normalized = {normalize_phone(p) for p in phones}
                placeholders = ",".join(["%s"] * len(normalized))
                cur.execute(
                    f"SELECT `phone_normalized` FROM `phone_blocklist` "
                    f"WHERE `is_active` = 1 AND `phone_normalized` IN ({placeholders})",
                    tuple(normalized),
                )
                blocked_phones = {str(r["phone_normalized"]) for r in cur.fetchall()}
    except pymysql.MySQLError as exc:
        log.warning("批量查询黑名单失败：%s", exc)
    finally:
        conn.close()

    for row in rows:
        key = str(row.get("subject_key") or "")
        row["is_blacklist"] = 1 if key in blocked_subjects else 0
        for contact in row.get("contacts") or []:
            phone = normalize_phone(str(contact.get("phone") or ""))
            contact["is_blacklist"] = 1 if phone in blocked_phones else contact.get("is_blacklist") or 0
    return rows
