"""公共黑名单判断：主体级与号码级相互独立，不互相扩大。

判断来源：
    - 主体级：subject_blocklist（is_active=1）
    - 号码级：phone_blocklist（is_active=1），命中后该号码所有主体都阻断
    - 主体联系人级：customer_contact.block_reason，必须按 (subject_key, phone) 查询

查询异常与“未命中”严格区分：
    check_status=OK   查询成功，blocked 表示是否命中
    check_status=ERROR 查询失败，blocked=False，调用方必须禁止派单与分析
"""

from __future__ import annotations

import logging

import pymysql

from app.core.phone import normalize_phone
from app.db.mysql import connect

log = logging.getLogger("blocklist")

CHECK_OK = "OK"
CHECK_ERROR = "ERROR"

SCOPE_SUBJECT = "SUBJECT"
SCOPE_UNRESOLVED = "UNRESOLVED"

BLOCK_REASONS = {"EMPTY_NUMBER", "REJECTED", "NOT_OWNER", "DO_NOT_DISTURB"}

_OUTCOME_MISS = "MISS"
_OUTCOME_HIT = "HIT"
_OUTCOME_ERROR = "ERROR"


def _subject_outcome(subject_key: str) -> dict:
    if not subject_key:
        return {"outcome": _OUTCOME_MISS, "reason": None, "error": None}
    conn = None
    try:
        conn = connect()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT `reason` FROM `subject_blocklist` "
                "WHERE `subject_key` = %s AND `is_active` = 1 LIMIT 1",
                (subject_key,),
            )
            row = cur.fetchone()
            if not row:
                return {"outcome": _OUTCOME_MISS, "reason": None, "error": None}
            return {
                "outcome": _OUTCOME_HIT,
                "reason": str(row["reason"]) if row.get("reason") else "主体黑名单",
                "error": None,
            }
    except pymysql.MySQLError as exc:
        log.exception("查询主体黑名单失败 subject=%s", subject_key)
        return {"outcome": _OUTCOME_ERROR, "reason": None, "error": str(exc)}
    finally:
        if conn is not None:
            conn.close()


def _phone_outcome(phone: str) -> dict:
    normalized = normalize_phone(phone)
    if not normalized:
        return {"outcome": _OUTCOME_MISS, "reason": None, "error": None}
    conn = None
    try:
        conn = connect()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT `reason` FROM `phone_blocklist` "
                "WHERE `phone_normalized` = %s AND `is_active` = 1 LIMIT 1",
                (normalized,),
            )
            row = cur.fetchone()
            if not row:
                return {"outcome": _OUTCOME_MISS, "reason": None, "error": None}
            return {
                "outcome": _OUTCOME_HIT,
                "reason": str(row["reason"]) if row.get("reason") else "号码黑名单",
                "error": None,
            }
    except pymysql.MySQLError as exc:
        log.exception("查询号码黑名单失败 phone=%s", normalized)
        return {"outcome": _OUTCOME_ERROR, "reason": None, "error": str(exc)}
    finally:
        if conn is not None:
            conn.close()


def _contact_outcome(phone: str, subject_key: str | None) -> dict:
    """主体联系人级禁拨；subject_key 未确定时不查询，避免随机取一条关系。"""
    if not subject_key:
        return {
            "outcome": _OUTCOME_MISS,
            "reason": None,
            "error": None,
            "scope": SCOPE_UNRESOLVED,
        }
    normalized = normalize_phone(phone)
    if not normalized:
        return {"outcome": _OUTCOME_MISS, "reason": None, "error": None, "scope": SCOPE_SUBJECT}
    conn = None
    try:
        conn = connect()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT `block_reason` FROM `customer_contact` "
                "WHERE `subject_key` = %s AND ("
                "     `phone` = %s "
                "  OR REPLACE(REPLACE(REPLACE(`phone`, '-', ''), ' ', ''), '　', '') = %s"
                ") LIMIT 1",
                (subject_key, phone, normalized),
            )
            row = cur.fetchone()
            reason = (
                str(row["block_reason"]).strip().upper()
                if row and row.get("block_reason")
                else None
            )
            return {
                "outcome": _OUTCOME_HIT if reason else _OUTCOME_MISS,
                "reason": reason,
                "error": None,
                "scope": SCOPE_SUBJECT,
            }
    except pymysql.MySQLError as exc:
        log.exception("查询联系人禁拨原因失败 subject=%s phone=%s", subject_key, normalized)
        return {
            "outcome": _OUTCOME_ERROR,
            "reason": None,
            "error": str(exc),
            "scope": SCOPE_SUBJECT,
        }
    finally:
        if conn is not None:
            conn.close()


def check_guard(phone: str, subject_key: str | None = None) -> dict:
    """返回阻断信息；查询异常时 check_status=ERROR，调用方必须阻止派单。"""
    subject = _subject_outcome(subject_key or "")
    phone_result = _phone_outcome(phone)
    contact = _contact_outcome(phone, subject_key)

    outcomes = (subject, phone_result, contact)
    errors = [item["error"] for item in outcomes if item["outcome"] == _OUTCOME_ERROR]
    subject_reason = subject["reason"] if subject["outcome"] == _OUTCOME_HIT else None
    phone_reason = phone_result["reason"] if phone_result["outcome"] == _OUTCOME_HIT else None
    contact_reason = contact["reason"] if contact["outcome"] == _OUTCOME_HIT else None

    result = {
        "check_status": CHECK_ERROR if errors else CHECK_OK,
        "blocked": False,
        "reason": None,
        "level": None,
        "error": "; ".join(errors) if errors else None,
        "subject_blocked": bool(subject_reason),
        "phone_blocked": bool(phone_reason),
        "contact_scope": contact.get("scope", SCOPE_SUBJECT),
        "subject_reason": subject_reason,
        "phone_reason": phone_reason,
        "contact_block_reason": contact_reason,
    }
    if errors:
        # 查询失败不伪装成黑名单命中；由 ingest 转成 BLOCKLIST_CHECK_ERROR 阻断
        return result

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
    errors: list[str] = []
    conn = None
    try:
        conn = connect()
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
        log.exception("批量查询黑名单失败")
        errors.append(str(exc))
    finally:
        if conn is not None:
            conn.close()

    for row in rows:
        key = str(row.get("subject_key") or "")
        row["is_blacklist"] = 1 if key in blocked_subjects else 0
        if errors:
            row["blacklist_check_error"] = True
            row["blacklist_check_error_message"] = errors[0]
        for contact in row.get("contacts") or []:
            phone = normalize_phone(str(contact.get("phone") or ""))
            contact["is_blacklist"] = (
                1 if phone in blocked_phones else contact.get("is_blacklist") or 0
            )
    return rows


def lookup_reasons(
    subject_keys: list[str], phones: list[str]
) -> dict:
    """批量返回主体级与号码级黑名单原因，仅供展示。

    返回 {"subjects": {subject_key: reason}, "phones": {normalized: reason},
          "error": None | str}；查询失败时 error 非空，调用方不得当作未命中。
    """
    keys = [str(key) for key in dict.fromkeys(subject_keys or []) if key]
    normalized = {
        normalize_phone(str(phone))
        for phone in (phones or [])
        if normalize_phone(str(phone))
    }
    result: dict = {"subjects": {}, "phones": {}, "error": None}
    if not keys and not normalized:
        return result

    conn = None
    try:
        conn = connect()
        with conn.cursor() as cur:
            if keys:
                placeholders = ",".join(["%s"] * len(keys))
                cur.execute(
                    f"SELECT `subject_key`, `reason` FROM `subject_blocklist` "
                    f"WHERE `is_active` = 1 AND `subject_key` IN ({placeholders})",
                    tuple(keys),
                )
                for row in cur.fetchall():
                    result["subjects"][str(row["subject_key"])] = (
                        str(row.get("reason")) if row.get("reason") else "主体黑名单"
                    )
            if normalized:
                placeholders = ",".join(["%s"] * len(normalized))
                cur.execute(
                    f"SELECT `phone_normalized`, `reason` FROM `phone_blocklist` "
                    f"WHERE `is_active` = 1 AND `phone_normalized` IN ({placeholders})",
                    tuple(normalized),
                )
                for row in cur.fetchall():
                    result["phones"][str(row["phone_normalized"])] = (
                        str(row.get("reason")) if row.get("reason") else "号码黑名单"
                    )
    except pymysql.MySQLError as exc:
        log.exception("批量查询黑名单原因失败")
        result["error"] = str(exc)
    finally:
        if conn is not None:
            conn.close()
    return result
