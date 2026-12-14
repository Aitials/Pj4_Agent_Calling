"""统一档案公共仓储：公共三表 + 联系人。

只访问 subject / subject_profile_data / profile_field_definition / customer_contact，
不引用任何旧行业档案表。
"""

from __future__ import annotations

import json
import logging
from typing import Any

import pymysql

from app.core.ids import new_subject_key
from app.core.phone import normalize_phone
from app.db.mysql import DatabaseError, connect
from app.profiles.base import Subject, SubjectDraft, SubjectStats

log = logging.getLogger("subject_repo")

_SUBJECT_COLUMNS = (
    "version",
    "subject_name",
    "external_id",
    "note",
    "call_times",
    "last_call_at",
    "best_intent_level",
    "last_intent_level",
)

_CONTACT_COLUMNS = (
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
    "source_channel",
    "import_batch_no",
)


def _raise_query_error(exc: Exception) -> None:
    raise DatabaseError(f"查询统一档案失败：{exc}") from exc


def _escape_like(text: str) -> str:
    return (
        str(text or "")
        .replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
    )


def _loads(value: Any) -> dict:
    if value is None:
        return {}
    if isinstance(value, dict):
        return value
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8")
    try:
        loaded = json.loads(value)
    except (TypeError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _row_to_profile(row: dict, contacts: list[dict]) -> dict:
    return {
        "subject_key": row.get("subject_key"),
        "version": row.get("version"),
        "subject_name": row.get("subject_name"),
        "external_id": row.get("external_id"),
        "note": row.get("note"),
        "call_times": int(row.get("call_times") or 0),
        "last_call_at": row.get("last_call_at"),
        "best_intent_level": row.get("best_intent_level"),
        "last_intent_level": row.get("last_intent_level"),
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
        "contacts": contacts,
    }


def _contact_row(row: dict) -> dict:
    return {key: row.get(key) for key in _CONTACT_COLUMNS}


def _query(sql: str, params: tuple) -> list[dict]:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return list(cur.fetchall())
    except pymysql.MySQLError as exc:
        _raise_query_error(exc)
        return []
    finally:
        conn.close()


def _query_one(sql: str, params: tuple) -> dict | None:
    rows = _query(sql, params)
    return rows[0] if rows else None


def _execute(sql: str, params: tuple) -> int:
    conn = connect()
    try:
        with conn.cursor() as cur:
            affected = cur.execute(sql, params)
        conn.commit()
        return int(affected)
    except pymysql.MySQLError as exc:
        conn.rollback()
        _raise_query_error(exc)
        return 0
    finally:
        conn.close()


def get_contacts(subject_key: str) -> list[dict]:
    key = str(subject_key or "").strip()
    if not key:
        return []
    rows = _query(
        "SELECT " + ", ".join(f"`{c}`" for c in _CONTACT_COLUMNS) +
        " FROM `customer_contact` WHERE `subject_key` = %s "
        "ORDER BY `is_primary` DESC, `id` ASC",
        (key,),
    )
    return [_contact_row(row) for row in rows]


def _fetch_contacts(subject_keys: list[str]) -> dict[str, list[dict]]:
    keys = [key for key in dict.fromkeys(subject_keys) if key]
    if not keys:
        return {}
    placeholders = ", ".join(["%s"] * len(keys))
    rows = _query(
        "SELECT `subject_key`, " + ", ".join(f"`{c}`" for c in _CONTACT_COLUMNS) +
        f" FROM `customer_contact` WHERE `subject_key` IN ({placeholders}) "
        "ORDER BY `is_primary` DESC, `id` ASC",
        tuple(keys),
    )
    result: dict[str, list[dict]] = {key: [] for key in keys}
    for row in rows:
        result.setdefault(str(row.get("subject_key") or ""), []).append(_contact_row(row))
    return result


def get_subject(subject_key: str) -> dict | None:
    key = str(subject_key or "").strip()
    if not key:
        return None
    row = _query_one("SELECT * FROM `subject` WHERE `subject_key` = %s LIMIT 1", (key,))
    if not row:
        return None
    return _row_to_profile(row, get_contacts(key))


def get_version(subject_key: str) -> str | None:
    key = str(subject_key or "").strip()
    if not key:
        return None
    row = _query_one(
        "SELECT `version` FROM `subject` WHERE `subject_key` = %s LIMIT 1", (key,)
    )
    version = str(row.get("version") or "").strip().upper() if row else ""
    return version or None


def get_subject_name(subject_key: str) -> str | None:
    key = str(subject_key or "").strip()
    if not key:
        return None
    row = _query_one(
        "SELECT `subject_name` FROM `subject` WHERE `subject_key` = %s LIMIT 1", (key,)
    )
    name = str(row.get("subject_name") or "").strip() if row else ""
    return name or None


def get_profile_data(subject_key: str) -> dict:
    key = str(subject_key or "").strip()
    if not key:
        return {}
    row = _query_one(
        "SELECT `custom_fields` FROM `subject_profile_data` WHERE `subject_key` = %s LIMIT 1",
        (key,),
    )
    return _loads(row.get("custom_fields")) if row else {}


def get_field_definitions(version: str, agent_visible_only: bool = False) -> list[dict]:
    key = str(version or "").strip().upper()
    if not key:
        return []
    sql = (
        "SELECT `version`, `field_key`, `field_name`, `data_type`, `description`, "
        "       `agent_visible`, `is_searchable`, `is_enabled`, `sort_order` "
        "FROM `profile_field_definition` "
        "WHERE `version` = %s AND `is_enabled` = 1"
    )
    if agent_visible_only:
        sql += " AND `agent_visible` = 1"
    sql += " ORDER BY `sort_order` ASC, `field_key` ASC"
    return _query(sql, (key,))


def _query_subjects(
    where: str, params: tuple, limit: int, version: str | None, offset: int = 0
) -> list[dict]:
    sql = f"SELECT s.* FROM `subject` s WHERE {where}"
    values = list(params)
    if version:
        sql += " AND s.`version` = %s"
        values.append(str(version).strip().upper())
    sql += " ORDER BY s.`updated_at` DESC, s.`id` DESC LIMIT %s OFFSET %s"
    values.extend([limit, max(0, int(offset or 0))])
    return _query(sql, tuple(values))


def _count_subjects(where: str, params: tuple, version: str | None) -> int:
    sql = f"SELECT COUNT(*) AS total FROM `subject` s WHERE {where}"
    values = list(params)
    if version:
        sql += " AND s.`version` = %s"
        values.append(str(version).strip().upper())
    rows = _query(sql, tuple(values))
    return int(rows[0].get("total") or 0) if rows else 0


def _match_condition(
    text: str, version: str | None
) -> tuple[str, tuple, str] | None:
    """按 主体名 → 联系人名 → 号码 的优先级返回第一个有结果的匹配条件。"""
    like = f"%{_escape_like(text)}%"

    name_where = "`subject_name` LIKE %s"
    if _query_subjects(name_where, (like,), 1, version):
        return name_where, (like,), "subject_name"

    contact_where = (
        "`subject_key` IN ("
        "  SELECT `subject_key` FROM `customer_contact` WHERE `contact_name` LIKE %s"
        ")"
    )
    if _query_subjects(contact_where, (like,), 1, version):
        return contact_where, (like,), "contact_name"

    phone = normalize_phone(text)
    if not phone:
        return None
    phone_where = (
        "`subject_key` IN ("
        "  SELECT `subject_key` FROM `customer_contact` "
        "  WHERE `phone` = %s "
        "     OR REPLACE(REPLACE(REPLACE(`phone`, '-', ''), ' ', ''), '　', '') = %s"
        ")"
    )
    params = (text, phone)
    if _query_subjects(phone_where, params, 1, version):
        return phone_where, params, "phone"
    return None


def search_subjects(
    keyword: str, limit: int = 10, version: str | None = None
) -> list[dict]:
    text = str(keyword or "").strip()
    if not text:
        raise ValueError("查询关键字不能为空")
    limit = max(1, min(int(limit or 10), 50))

    match = _match_condition(text, version)
    if not match:
        return []
    where, params, match_type = match

    rows = _query_subjects(where, params, limit, version)
    contacts = _fetch_contacts([str(row.get("subject_key") or "") for row in rows])
    result = []
    for row in rows:
        key = str(row.get("subject_key") or "")
        profile = _row_to_profile(row, contacts.get(key, []))
        profile["match_type"] = match_type
        result.append(profile)
    return result


_INTENT_LEVELS = {"HIGH", "MEDIUM", "LOW", "INVALID"}
_UNRATED = "__UNRATED__"


def _build_filter_conditions(filters: dict) -> tuple[str, list]:
    """主表固定字段筛选：意向、黑名单、外呼次数、最近通话/创建时间。"""
    clauses: list[str] = []
    params: list = []

    for field in ("last_intent_level", "best_intent_level"):
        value = str(filters.get(field) or "").strip().upper()
        if value == _UNRATED:
            clauses.append(f"(s.`{field}` IS NULL OR s.`{field}` = '')")
        elif value in _INTENT_LEVELS:
            clauses.append(f"s.`{field}` = %s")
            params.append(value)

    blacklist = str(filters.get("blacklist") or "").strip()
    if blacklist in ("0", "1"):
        blocked = (
            "(s.`subject_key` IN ("
            "  SELECT `subject_key` FROM `subject_blocklist` WHERE `is_active` = 1"
            ") OR EXISTS ("
            "  SELECT 1 FROM `customer_contact` c "
            "  JOIN `phone_blocklist` p "
            "    ON p.`phone_normalized` = c.`phone` AND p.`is_active` = 1 "
            "  WHERE c.`subject_key` = s.`subject_key`"
            "))"
        )
        clauses.append(blocked if blacklist == "1" else f"NOT {blocked}")

    for field, key, op in (
        ("call_times", "call_times_min", ">="),
        ("call_times", "call_times_max", "<="),
        ("last_call_at", "last_call_start", ">="),
        ("last_call_at", "last_call_end", "<="),
        ("created_at", "created_start", ">="),
        ("created_at", "created_end", "<="),
    ):
        value = filters.get(key)
        if value is None or value == "":
            continue
        if field in ("last_call_at", "created_at") and len(str(value)) == 10:
            # 日期选择器只传 YYYY-MM-DD，结束日补到当天 23:59:59
            value = f"{value} {'23:59:59' if op == '<=' else '00:00:00'}"
        clauses.append(f"s.`{field}` {op} %s")
        params.append(value)

    return " AND ".join(clauses), params


def _build_search_where(
    keyword: str, version: str | None, filters: dict | None
) -> tuple[str, tuple, str | None] | None:
    """组合关键词匹配与固定字段筛选；无匹配条件时返回 None。"""
    text = str(keyword or "").strip()
    match_type = None
    if text:
        match = _match_condition(text, version)
        if not match:
            return None
        where, params, match_type = match
    else:
        where, params = "1=1", ()

    extra_where, extra_params = _build_filter_conditions(filters or {})
    if extra_where:
        where = f"({where}) AND ({extra_where})"
        params = tuple(params) + tuple(extra_params)
    return where, tuple(params), match_type


def search_subjects_page(
    keyword: str = "",
    page: int = 1,
    size: int = 20,
    version: str | None = None,
    filters: dict | None = None,
) -> dict:
    """网页列表分页查询；keyword 为空时返回全部主体。"""
    page = max(1, int(page or 1))
    size = max(1, min(int(size or 20), 100))
    built = _build_search_where(keyword, version, filters)
    if not built:
        return {"items": [], "total": 0, "page": page, "size": size}
    where, params, match_type = built

    total = _count_subjects(where, params, version)
    if total == 0:
        return {"items": [], "total": 0, "page": page, "size": size}

    rows = _query_subjects(where, params, size, version, offset=(page - 1) * size)
    contacts = _fetch_contacts([str(row.get("subject_key") or "") for row in rows])
    items = []
    for row in rows:
        key = str(row.get("subject_key") or "")
        profile = _row_to_profile(row, contacts.get(key, []))
        profile["match_type"] = match_type
        items.append(profile)
    return {"items": items, "total": total, "page": page, "size": size}


def list_subject_keys(
    keyword: str = "",
    version: str | None = None,
    filters: dict | None = None,
    limit: int = 100,
) -> list[str]:
    """按筛选条件取前 N 个主体 ID（更新时间倒序），供批量导入使用。"""
    limit = max(1, int(limit or 1))
    built = _build_search_where(keyword, version, filters)
    if not built:
        return []
    where, params, _ = built

    sql = f"SELECT s.`subject_key` FROM `subject` s WHERE {where}"
    values = list(params)
    if version:
        sql += " AND s.`version` = %s"
        values.append(str(version).strip().upper())
    sql += " ORDER BY s.`updated_at` DESC, s.`id` DESC LIMIT %s"
    values.append(limit)
    rows = _query(sql, tuple(values))
    return [
        str(row.get("subject_key"))
        for row in rows
        if row.get("subject_key")
    ]


def create_subject(draft: SubjectDraft) -> Subject:
    version = str(draft.version or "").strip().upper()
    subject_name = str(draft.subject_name or "").strip()
    if not version:
        raise ValueError("创建主体必须提供 version")
    if not subject_name:
        raise ValueError("创建主体必须提供 subject_name")

    subject_key = new_subject_key()
    external_id = str(draft.external_id or "").strip() or None
    custom_fields = json.dumps(draft.fields or {}, ensure_ascii=False)

    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO `subject` "
                "(`subject_key`, `version`, `subject_name`, `external_id`) "
                "VALUES (%s, %s, %s, %s)",
                (subject_key, version, subject_name, external_id),
            )
            cur.execute(
                "INSERT INTO `subject_profile_data` (`subject_key`, `custom_fields`) "
                "VALUES (%s, %s)",
                (subject_key, custom_fields),
            )
        conn.commit()
    except pymysql.err.IntegrityError as exc:
        conn.rollback()
        raise ValueError(f"主体外部标识冲突：{external_id or '-'}") from exc
    except pymysql.MySQLError as exc:
        conn.rollback()
        _raise_query_error(exc)
    finally:
        conn.close()

    return Subject(
        subject_key=subject_key,
        version=version,
        subject_name=subject_name,
    )


def update_subject(subject_key: str, data: dict) -> bool:
    key = str(subject_key or "").strip()
    if not key:
        return False

    updates = {name: data[name] for name in _SUBJECT_COLUMNS if name in data}
    fields = data.get("fields", data.get("custom_fields"))
    if not updates and fields is None:
        return False

    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM `subject` WHERE `subject_key` = %s LIMIT 1", (key,))
            if not cur.fetchone():
                return False

            if updates:
                set_sql = ", ".join(f"`{name}` = %s" for name in updates)
                cur.execute(
                    f"UPDATE `subject` SET {set_sql}, `updated_at` = CURRENT_TIMESTAMP "
                    "WHERE `subject_key` = %s",
                    (*updates.values(), key),
                )

            if fields is not None:
                cur.execute(
                    "SELECT `custom_fields` FROM `subject_profile_data` "
                    "WHERE `subject_key` = %s LIMIT 1",
                    (key,),
                )
                row = cur.fetchone()
                existing = _loads(row.get("custom_fields")) if row else {}
                merged = {**existing, **(_loads(fields) if not isinstance(fields, dict) else fields)}
                cur.execute(
                    "INSERT INTO `subject_profile_data` (`subject_key`, `custom_fields`) "
                    "VALUES (%s, %s) "
                    "ON DUPLICATE KEY UPDATE "
                    "`custom_fields` = VALUES(`custom_fields`), "
                    "`updated_at` = CURRENT_TIMESTAMP",
                    (key, json.dumps(merged, ensure_ascii=False)),
                )
        conn.commit()
        return True
    except pymysql.MySQLError as exc:
        conn.rollback()
        _raise_query_error(exc)
        return False
    finally:
        conn.close()


def _find_by_external(version: str, external_id: str | None) -> dict | None:
    key = str(external_id or "").strip()
    if not key:
        return None
    return _query_one(
        "SELECT * FROM `subject` WHERE `version` = %s AND `external_id` = %s LIMIT 1",
        (str(version or "").strip().upper(), key),
    )


def import_subjects(drafts: list[SubjectDraft]) -> dict:
    created = 0
    updated = 0
    for draft in drafts:
        existing = _find_by_external(draft.version, draft.external_id)
        if existing:
            update_subject(
                str(existing.get("subject_key") or ""),
                {
                    "subject_name": draft.subject_name,
                    "external_id": draft.external_id,
                    "fields": draft.fields,
                },
            )
            updated += 1
        else:
            create_subject(draft)
            created += 1
    return {"created": created, "updated": updated}


def refresh_aggregates(subject_key: str, stats: SubjectStats | None = None) -> None:
    key = str(subject_key or "").strip()
    if not key:
        return
    if stats is not None:
        _execute(
            "UPDATE `subject` SET `call_times` = %s, `last_call_at` = %s, "
            "`updated_at` = CURRENT_TIMESTAMP WHERE `subject_key` = %s",
            (int(stats.call_times or 0), stats.last_call_at, key),
        )
        return
    _execute(
        "UPDATE `subject` AS s SET "
        "  s.`call_times` = ("
        "    SELECT COUNT(*) FROM `call_record` AS c WHERE c.`subject_key` = s.`subject_key`"
        "  ), "
        "  s.`last_call_at` = ("
        "    SELECT MAX(c.`call_time`) FROM `call_record` AS c "
        "    WHERE c.`subject_key` = s.`subject_key`"
        "  ), "
        "  s.`updated_at` = CURRENT_TIMESTAMP "
        "WHERE s.`subject_key` = %s",
        (key,),
    )


# 意向等级权重，用于最高意向只升不降的比较
_INTENT_WEIGHTS = {"INVALID": 1, "LOW": 2, "MEDIUM": 3, "HIGH": 4}


def update_intent_levels(subject_key: str, level: str) -> None:
    """回写主体最近意向，并按权重抬升最高意向（重复调用幂等）。

    INVALID 只更新最近意向，不参与最高意向比较。
    """
    key = str(subject_key or "").strip()
    level = str(level or "").strip().upper()
    if not key:
        return
    if level not in _INTENT_WEIGHTS:
        log.warning("忽略非法意向等级 subject=%s level=%r", key, level)
        return
    if level == "INVALID":
        _execute(
            "UPDATE `subject` SET `last_intent_level` = %s, "
            "`updated_at` = CURRENT_TIMESTAMP WHERE `subject_key` = %s",
            (level, key),
        )
        return
    _execute(
        "UPDATE `subject` SET `last_intent_level` = %s, "
        "  `best_intent_level` = CASE "
        "    WHEN `best_intent_level` IS NULL OR `best_intent_level` = '' THEN %s "
        "    WHEN FIELD(`best_intent_level`, 'INVALID', 'LOW', 'MEDIUM', 'HIGH') "
        "         < FIELD(%s, 'INVALID', 'LOW', 'MEDIUM', 'HIGH') THEN %s "
        "    ELSE `best_intent_level` END, "
        "  `updated_at` = CURRENT_TIMESTAMP "
        "WHERE `subject_key` = %s",
        (level, level, level, level, key),
    )
