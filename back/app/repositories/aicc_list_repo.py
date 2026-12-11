"""任务名单导入：按号码批量匹配档案与批量查询黑名单。

导入名单可能达到几十万行，禁止逐行查库；这里统一按 1000 个号码一批查询，
由调用方在批次内完成主体判定。
"""

from __future__ import annotations

import logging

from app.core.phone import normalize_phone
from app.db.mysql import connect

log = logging.getLogger("aicc_list_repo")

CHUNK_SIZE = 1000


def _chunks(items: list[str], size: int = CHUNK_SIZE):
    for start in range(0, len(items), size):
        yield items[start : start + size]


def _dedup(values: list[str]) -> list[str]:
    return [value for value in dict.fromkeys(values or []) if value]


def load_contacts(phones: list[str]) -> dict[str, list[dict]]:
    """按规范化号码批量查联系人，返回 phone -> [联系人行]。

    customer_contact.phone 统一按规范化号码存储（导入时已清洗），这里只做
    精确匹配以命中 idx_phone；查询失败直接抛出，由业务层整批判失败，
    避免把数据库异常当成“未入库”。
    """
    result: dict[str, list[dict]] = {}
    wanted = _dedup([normalize_phone(phone) for phone in (phones or [])])
    if not wanted:
        return result

    conn = connect()
    try:
        with conn.cursor() as cur:
            for chunk in _chunks(wanted):
                placeholders = ",".join(["%s"] * len(chunk))
                sql = (
                    "SELECT c.`subject_key`, c.`phone`, c.`contact_name`, "
                    "       c.`is_primary`, c.`block_reason`, s.`subject_name` "
                    "FROM `customer_contact` c "
                    "LEFT JOIN `subject` s ON s.`subject_key` = c.`subject_key` "
                    f"WHERE c.`phone` IN ({placeholders}) "
                    "ORDER BY c.`is_primary` DESC, c.`id` ASC"
                )
                cur.execute(sql, tuple(chunk))
                for row in cur.fetchall():
                    key = normalize_phone(row.get("phone"))
                    if not key:
                        continue
                    result.setdefault(key, []).append(
                        {
                            "subject_key": str(row.get("subject_key") or ""),
                            "phone": str(row.get("phone") or ""),
                            "contact_name": str(row.get("contact_name") or "").strip(),
                            "is_primary": int(row.get("is_primary") or 0),
                            "block_reason": str(row.get("block_reason") or "").strip().upper(),
                            "subject_name": str(row.get("subject_name") or "").strip(),
                        }
                    )
    finally:
        conn.close()
    return result


def load_contacts_by_subjects(subject_keys: list[str]) -> dict[str, list[dict]]:
    """按主体批量查联系人，返回 subject_key -> [联系人行]。

    行按主号码优先排序，供“选中客户导入任务”选择每个客户的主号码。
    """
    result: dict[str, list[dict]] = {}
    wanted = _dedup([str(key or "").strip() for key in (subject_keys or [])])
    if not wanted:
        return result

    conn = connect()
    try:
        with conn.cursor() as cur:
            for chunk in _chunks(wanted):
                placeholders = ",".join(["%s"] * len(chunk))
                sql = (
                    "SELECT c.`subject_key`, c.`phone`, c.`contact_name`, "
                    "       c.`is_primary`, c.`block_reason`, s.`subject_name` "
                    "FROM `customer_contact` c "
                    "LEFT JOIN `subject` s ON s.`subject_key` = c.`subject_key` "
                    f"WHERE c.`subject_key` IN ({placeholders}) "
                    "ORDER BY c.`is_primary` DESC, c.`id` ASC"
                )
                cur.execute(sql, tuple(chunk))
                for row in cur.fetchall():
                    key = str(row.get("subject_key") or "").strip()
                    if not key:
                        continue
                    result.setdefault(key, []).append(
                        {
                            "subject_key": key,
                            "phone": str(row.get("phone") or "").strip(),
                            "contact_name": str(row.get("contact_name") or "").strip(),
                            "is_primary": int(row.get("is_primary") or 0),
                            "block_reason": str(row.get("block_reason") or "").strip().upper(),
                            "subject_name": str(row.get("subject_name") or "").strip(),
                        }
                    )
    finally:
        conn.close()
    return result


def load_blocked_subjects(subject_keys: list[str]) -> set[str]:
    """批量查询生效中的主体级黑名单。"""
    wanted = _dedup([str(key or "").strip() for key in (subject_keys or [])])
    if not wanted:
        return set()
    blocked: set[str] = set()
    conn = connect()
    try:
        with conn.cursor() as cur:
            for chunk in _chunks(wanted):
                placeholders = ",".join(["%s"] * len(chunk))
                cur.execute(
                    "SELECT `subject_key` FROM `subject_blocklist` "
                    f"WHERE `is_active` = 1 AND `subject_key` IN ({placeholders})",
                    tuple(chunk),
                )
                blocked.update(
                    str(row.get("subject_key"))
                    for row in cur.fetchall()
                    if row.get("subject_key")
                )
    finally:
        conn.close()
    return blocked


def load_blocked_phones(phones: list[str]) -> set[str]:
    """批量查询生效中的号码级黑名单（入参为规范化号码）。"""
    wanted = _dedup([normalize_phone(phone) for phone in (phones or [])])
    if not wanted:
        return set()
    blocked: set[str] = set()
    conn = connect()
    try:
        with conn.cursor() as cur:
            for chunk in _chunks(wanted):
                placeholders = ",".join(["%s"] * len(chunk))
                cur.execute(
                    "SELECT `phone_normalized` FROM `phone_blocklist` "
                    f"WHERE `is_active` = 1 AND `phone_normalized` IN ({placeholders})",
                    tuple(chunk),
                )
                blocked.update(
                    str(row.get("phone_normalized"))
                    for row in cur.fetchall()
                    if row.get("phone_normalized")
                )
    finally:
        conn.close()
    return blocked
