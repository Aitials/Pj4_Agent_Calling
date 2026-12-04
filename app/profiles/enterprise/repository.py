"""企业档案仓储：企业版专属的 SQL 与字段映射。

公共层不得直接 import 本模块；只能通过 app.profiles.registry 获取适配器。
"""

from __future__ import annotations

import re

import pymysql

from app.core.ids import new_subject_key
from app.db.mysql import DatabaseError, connect

PROFILE_COLUMNS = [
    "subject_key",
    "credit_code",
    "company_name",
    "legal_person",
    "registration_status",
    "industry",
    "econ_kind",
    "region",
    "province",
    "city",
    "address",
    "website",
    "registered_capital",
    "established_at",
    "insured_count",
    "contact_count",
    "call_times",
    "last_call_at",
    "best_intent_level",
    "last_intent_level",
    "is_blacklist",
    "note",
]

CONTACT_COLUMNS = [
    "subject_key",
    "phone",
    "phone_type",
    "phone_source",
    "contact_name",
    "is_primary",
    "is_blacklist",
    "block_reason",
    "call_times",
    "last_call_at",
    "last_call_status",
    "ai_intent_level",
]

# 可通过适配器创建/更新的企业字段白名单
_EDITABLE_FIELDS = {
    "company_name",
    "legal_person",
    "registration_status",
    "industry",
    "econ_kind",
    "region",
    "province",
    "city",
    "county",
    "address",
    "website",
    "registered_capital",
    "established_at",
    "approved_at",
    "insured_count",
    "tax_no",
    "registration_no",
    "org_code",
    "original_name",
    "english_name",
    "business_scope",
    "note",
}

_PHONE_PATTERN = re.compile(r"^[\d\-\s+]+$")


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _normalize_phone(keyword: str) -> str | None:
    text = (keyword or "").strip()
    if not _PHONE_PATTERN.match(text):
        return None
    compact = text.replace(" ", "").replace("\u3000", "")
    if sum(ch.isdigit() for ch in compact) < 6:
        return None
    return compact


def _raise_query_error(exc: Exception) -> None:
    if isinstance(exc, pymysql.err.ProgrammingError) and exc.args and exc.args[0] == 1146:
        raise DatabaseError("数据表不存在，请先执行建表脚本") from exc
    raise DatabaseError(f"查询失败：{exc}") from exc


def _query_profiles(where: str, params: tuple, limit: int) -> list[dict]:
    columns = ", ".join(f"`{col}`" for col in PROFILE_COLUMNS)
    sql = (
        f"SELECT {columns} "
        "FROM `customer_profile` "
        f"WHERE {where} "
        "ORDER BY `created_at` DESC, `id` DESC "
        "LIMIT %s"
    )
    conn = connect()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(sql, (*params, limit))
            return list(cur.fetchall())
    except pymysql.MySQLError as exc:
        _raise_query_error(exc)
        return []


def _query_profiles_by_phone(phone: str, limit: int) -> list[dict]:
    columns = ", ".join(f"p.`{col}`" for col in PROFILE_COLUMNS)
    sql = (
        f"SELECT {columns} "
        "FROM `customer_profile` AS p "
        "INNER JOIN `customer_contact` AS c ON c.`subject_key` = p.`subject_key` "
        "WHERE c.`phone` = %s OR REPLACE(c.`phone`, '-', '') = %s "
        "ORDER BY p.`created_at` DESC, p.`id` DESC "
        "LIMIT %s"
    )
    conn = connect()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(sql, (phone, phone.replace("-", ""), limit))
            return list(cur.fetchall())
    except pymysql.MySQLError as exc:
        _raise_query_error(exc)
        return []


def _fetch_contacts(subject_keys: list[str]) -> dict[str, list[dict]]:
    keys = [key for key in dict.fromkeys(subject_keys) if key]
    if not keys:
        return {}
    columns = ", ".join(f"`{col}`" for col in CONTACT_COLUMNS)
    placeholders = ", ".join(["%s"] * len(keys))
    sql = (
        f"SELECT {columns} "
        "FROM `customer_contact` "
        f"WHERE `subject_key` IN ({placeholders}) "
        "ORDER BY `is_primary` DESC, `id`"
    )
    conn = connect()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(sql, tuple(keys))
            rows = list(cur.fetchall())
    except pymysql.MySQLError as exc:
        _raise_query_error(exc)
        return {}
    grouped: dict[str, list[dict]] = {}
    for row in rows:
        grouped.setdefault(str(row.get("subject_key") or ""), []).append(row)
    return grouped


def search_customers(keyword: str, limit: int = 10) -> list[dict]:
    keyword = (keyword or "").strip()
    if not keyword:
        raise ValueError("查询关键字不能为空")
    limit = max(1, min(int(limit or 10), 50))
    like = f"%{_escape_like(keyword)}%"

    rows = _query_profiles("`company_name` LIKE %s", (like,), limit)
    match_type = "company_name"
    if not rows:
        rows = _query_profiles("`legal_person` LIKE %s", (like,), limit)
        match_type = "legal_person"
    if not rows:
        phone = _normalize_phone(keyword)
        if phone:
            rows = _query_profiles_by_phone(phone, limit)
            match_type = "phone"
    if not rows:
        return []

    contacts = _fetch_contacts([str(row.get("subject_key") or "") for row in rows])
    for row in rows:
        key = str(row.get("subject_key") or "")
        row["contacts"] = contacts.get(key, [])
        row["match_type"] = match_type
    return rows


def get_subject_name(subject_key: str) -> str | None:
    key = (subject_key or "").strip()
    if not key:
        return None
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT `company_name` FROM `customer_profile` WHERE `subject_key` = %s LIMIT 1",
                (key,),
            )
            row = cur.fetchone()
            return str(row["company_name"]) if row and row.get("company_name") else None
    except pymysql.MySQLError as exc:
        _raise_query_error(exc)
        return None
    finally:
        conn.close()


def get_profile(subject_key: str) -> dict | None:
    key = (subject_key or "").strip()
    if not key:
        return None
    rows = _query_profiles("`subject_key` = %s", (key,), 1)
    if not rows:
        return None
    row = rows[0]
    row["contacts"] = _fetch_contacts([key]).get(key, [])
    return row


def refresh_call_aggregates(subject_key: str) -> None:
    key = (subject_key or "").strip()
    if not key:
        return
    sql = (
        "UPDATE `customer_profile` AS p "
        "SET p.`call_times` = ("
        "      SELECT COUNT(*) FROM `call_record` AS c WHERE c.`subject_key` = p.`subject_key`"
        "    ), "
        "    p.`last_call_at` = ("
        "      SELECT MAX(c.`call_time`) FROM `call_record` AS c WHERE c.`subject_key` = p.`subject_key`"
        "    ) "
        "WHERE p.`subject_key` = %s"
    )
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, (key,))
        conn.commit()
    except pymysql.MySQLError as exc:
        conn.rollback()
        _raise_query_error(exc)
    finally:
        conn.close()


# ------------------------------------------------------------------ 适配器 CRUD


def _clean_fields(data: dict) -> dict:
    return {key: value for key, value in data.items() if key in _EDITABLE_FIELDS}


def create_subject(
    *,
    subject_key: str,
    credit_code: str,
    company_name: str,
    fields: dict | None = None,
) -> None:
    """创建企业主体；subject_key 由公共层生成，credit_code 仅作为企业外部标识。"""
    if not subject_key or not credit_code or not company_name:
        raise ValueError("创建企业主体需要 subject_key、credit_code、company_name")
    payload = _clean_fields(fields or {})
    payload["company_name"] = company_name
    columns = ["subject_key", "credit_code", "source_channel", *payload.keys()]
    values = [subject_key, credit_code, "MANUAL", *payload.values()]
    sql = (
        f"INSERT INTO `customer_profile` ({', '.join(f'`{c}`' for c in columns)}) "
        f"VALUES ({', '.join(['%s'] * len(columns))})"
    )
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, tuple(values))
        conn.commit()
    except pymysql.MySQLError as exc:
        conn.rollback()
        raise
    finally:
        conn.close()


def update_subject(subject_key: str, data: dict) -> bool:
    """更新企业档案字段，返回是否有可更新字段。"""
    payload = _clean_fields(data)
    if not subject_key or not payload:
        return False
    columns = list(payload.keys())
    sql = (
        "UPDATE `customer_profile` SET "
        + ", ".join(f"`{c}` = %s" for c in columns)
        + " WHERE `subject_key` = %s"
    )
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, (*payload.values(), subject_key))
            affected = cur.rowcount
        conn.commit()
        return affected > 0
    except pymysql.MySQLError:
        conn.rollback()
        raise
    finally:
        conn.close()


def import_subjects(rows: list[dict]) -> dict:
    """批量导入企业主体与联系人（基础字段），供适配器调用。

    rows 每项支持：
        credit_code / company_name / industry / region / address / note / contacts
    contacts 为 [{"phone":..., "phone_type":..., "contact_name":..., "is_primary":...}]
    """
    created = updated = contacts_saved = 0
    conn = connect()
    try:
        with conn.cursor() as cur:
            for row in rows:
                credit_code = str(row.get("credit_code") or "").strip()
                company_name = str(row.get("company_name") or "").strip()
                if not credit_code or not company_name:
                    continue
                cur.execute(
                    "SELECT `subject_key` FROM `customer_profile` WHERE `credit_code` = %s",
                    (credit_code,),
                )
                existing = cur.fetchone()
                if existing and existing.get("subject_key"):
                    subject_key = str(existing["subject_key"])
                    payload = _clean_fields(row)
                    payload["company_name"] = company_name
                    columns = list(payload.keys())
                    cur.execute(
                        "UPDATE `customer_profile` SET "
                        + ", ".join(f"`{c}` = %s" for c in columns)
                        + " WHERE `subject_key` = %s",
                        (*payload.values(), subject_key),
                    )
                    updated += 1
                else:
                    subject_key = new_subject_key()
                    payload = _clean_fields(row)
                    payload["company_name"] = company_name
                    columns = ["subject_key", "credit_code", "source_channel", *payload.keys()]
                    values = [subject_key, credit_code, "IMPORT", *payload.values()]
                    cur.execute(
                        f"INSERT INTO `customer_profile` ({', '.join(f'`{c}`' for c in columns)}) "
                        f"VALUES ({', '.join(['%s'] * len(columns))})",
                        tuple(values),
                    )
                    created += 1

                for contact in row.get("contacts") or []:
                    phone = str(contact.get("phone") or "").strip()
                    if not phone:
                        continue
                    cur.execute(
                        "INSERT INTO `customer_contact` "
                        "(`subject_key`,`phone`,`phone_type`,`phone_source`,`contact_name`,"
                        " `is_primary`,`source_channel`) "
                        "VALUES (%s,%s,%s,%s,%s,%s,'IMPORT') "
                        "ON DUPLICATE KEY UPDATE "
                        "`contact_name` = COALESCE(VALUES(`contact_name`), `contact_name`)",
                        (
                            subject_key,
                            phone,
                            contact.get("phone_type") or "MOBILE",
                            contact.get("phone_source") or "IMPORT",
                            contact.get("contact_name"),
                            1 if contact.get("is_primary") else 0,
                        ),
                    )
                    contacts_saved += 1
        conn.commit()
    except pymysql.MySQLError:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {"created": created, "updated": updated, "contacts": contacts_saved}
