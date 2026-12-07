"""BASIC 最小模板档案仓储：basic_profile 专属 SQL 与导入规则。

公共层不得直接 import 本模块；只能通过 app.profiles.registry 获取适配器。
"""

from __future__ import annotations

import pymysql

from app.core.ids import new_subject_key
from app.db.mysql import DatabaseError, connect
from app.profiles.base import SubjectDraft, SubjectStats

PROFILE_COLUMNS = [
    "subject_key",
    "subject_type",
    "subject_name",
    "call_times",
    "last_call_at",
    "best_intent_level",
    "last_intent_level",
    "is_blacklist",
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

_EDITABLE_FIELDS = {
    "subject_name",
    "is_blacklist",
    "best_intent_level",
    "last_intent_level",
}

_FULLWIDTH = str.maketrans("０１２３４５６７８９＋－　", "0123456789+- ")


def normalize_phone(value: object) -> str | None:
    """规范化号码：去空格/全角/分隔符、去 +86 前缀。

    11 位手机号或 7~8 位固话视为有效，其余返回 None。
    """
    text = str(value or "").strip().translate(_FULLWIDTH)
    if not text:
        return None
    compact = text.replace(" ", "").replace("-", "")
    if compact.startswith("+"):
        compact = compact[1:]
    if compact.startswith("86") and len(compact) == 13:
        compact = compact[2:]
    if not compact.isdigit():
        return None
    if len(compact) == 11 and compact.startswith("1"):
        return compact
    if len(compact) in (7, 8):
        return compact
    return None


def display_name(name: object, phone: str | None) -> str:
    """主体名称；为空时用号码后四位兜底。"""
    text = str(name or "").strip()
    if text:
        return text
    return phone[-4:] if phone else "未命名主体"


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _raise_query_error(exc: Exception) -> None:
    if isinstance(exc, pymysql.err.ProgrammingError) and exc.args and exc.args[0] == 1146:
        raise DatabaseError("数据表不存在，请先执行建表脚本") from exc
    raise DatabaseError(f"查询失败：{exc}") from exc


def _query_profiles(where: str, params: tuple, limit: int) -> list[dict]:
    columns = ", ".join(f"`{col}`" for col in PROFILE_COLUMNS)
    sql = (
        f"SELECT {columns} FROM `basic_profile` "
        f"WHERE {where} ORDER BY `created_at` DESC, `id` DESC LIMIT %s"
    )
    conn = connect()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(sql, (*params, limit))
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
        f"SELECT {columns} FROM `customer_contact` "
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


def _query_profiles_by_contact(keyword: str, limit: int) -> list[dict]:
    columns = ", ".join(f"p.`{col}`" for col in PROFILE_COLUMNS)
    like = f"%{_escape_like(keyword)}%"
    sql = (
        f"SELECT {columns} FROM `basic_profile` AS p "
        "WHERE EXISTS ("
        "  SELECT 1 FROM `customer_contact` AS c "
        "  WHERE c.`subject_key` = p.`subject_key` AND c.`contact_name` LIKE %s"
        ") "
        "ORDER BY p.`created_at` DESC, p.`id` DESC LIMIT %s"
    )
    conn = connect()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(sql, (like, limit))
            return list(cur.fetchall())
    except pymysql.MySQLError as exc:
        _raise_query_error(exc)
        return []


def _query_profiles_by_phone(phone: str, limit: int) -> list[dict]:
    columns = ", ".join(f"p.`{col}`" for col in PROFILE_COLUMNS)
    sql = (
        f"SELECT {columns} FROM `basic_profile` AS p "
        "INNER JOIN `customer_contact` AS c ON c.`subject_key` = p.`subject_key` "
        "WHERE c.`phone` = %s ORDER BY p.`created_at` DESC, p.`id` DESC LIMIT %s"
    )
    conn = connect()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(sql, (phone, limit))
            return list(cur.fetchall())
    except pymysql.MySQLError as exc:
        _raise_query_error(exc)
        return []


def search_subjects(keyword: str, limit: int = 10) -> list[dict]:
    keyword = (keyword or "").strip()
    if not keyword:
        raise ValueError("查询关键字不能为空")
    limit = max(1, min(int(limit or 10), 50))
    like = f"%{_escape_like(keyword)}%"

    rows = _query_profiles("`subject_name` LIKE %s", (like,), limit)
    match_type = "subject_name"
    if not rows:
        rows = _query_profiles_by_contact(keyword, limit)
        match_type = "contact_name"
    if not rows:
        phone = normalize_phone(keyword)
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
                "SELECT `subject_name` FROM `basic_profile` WHERE `subject_key`=%s LIMIT 1",
                (key,),
            )
            row = cur.fetchone()
            return str(row["subject_name"]) if row and row.get("subject_name") else None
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


def refresh_aggregates(
    subject_key: str, stats: SubjectStats | None = None
) -> None:
    """回写 basic_profile 的通话统计；有 stats 时直接使用，否则按 call_record 重算。"""
    key = (subject_key or "").strip()
    if not key:
        return
    conn = connect()
    try:
        with conn.cursor() as cur:
            if stats is not None:
                cur.execute(
                    "UPDATE `basic_profile` SET `call_times`=%s, `last_call_at`=%s "
                    "WHERE `subject_key`=%s",
                    (int(stats.call_times or 0), stats.last_call_at, key),
                )
            else:
                cur.execute(
                    "UPDATE `basic_profile` AS p SET "
                    "  p.`call_times` = (SELECT COUNT(*) FROM `call_record` c "
                    "                     WHERE c.`subject_key` = p.`subject_key`), "
                    "  p.`last_call_at` = (SELECT MAX(c.`call_time`) FROM `call_record` c "
                    "                       WHERE c.`subject_key` = p.`subject_key`) "
                    "WHERE p.`subject_key` = %s",
                    (key,),
                )
        conn.commit()
    except pymysql.MySQLError as exc:
        conn.rollback()
        _raise_query_error(exc)
    finally:
        conn.close()


def create_subject(subject_name: str, fields: dict | None = None) -> tuple[str, str]:
    """创建 BASIC 主体，返回 (subject_key, subject_name)。

    号码已属于某个主体时复用原主体，保证 BASIC「一号一主体」。
    """
    fields = fields or {}
    phone = normalize_phone(fields.get("phone"))
    name = display_name(subject_name, phone)

    conn = connect()
    try:
        with conn.cursor() as cur:
            if phone:
                cur.execute(
                    "SELECT DISTINCT `subject_key` FROM `customer_contact` WHERE `phone`=%s",
                    (phone,),
                )
                keys = [str(row["subject_key"]) for row in cur.fetchall()]
                if len(keys) > 1:
                    raise ValueError(f"号码 {phone} 已关联多个主体，无法自动创建")
                if keys:
                    subject_key = keys[0]
                    cur.execute(
                        "UPDATE `basic_profile` SET `subject_name`=%s WHERE `subject_key`=%s",
                        (name, subject_key),
                    )
                    conn.commit()
                    return subject_key, name

            subject_key = new_subject_key()
            cur.execute(
                "INSERT INTO `basic_profile` (`subject_key`,`subject_type`,`subject_name`) "
                "VALUES (%s,'BASIC',%s)",
                (subject_key, name),
            )
            if phone:
                _upsert_contact(cur, subject_key, phone, fields)
            conn.commit()
            return subject_key, name
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def update_subject(subject_key: str, data: dict) -> bool:
    payload = {
        key: value
        for key, value in (data or {}).items()
        if key in _EDITABLE_FIELDS and value is not None
    }
    if not subject_key or not payload:
        return False
    columns = list(payload.keys())
    sql = (
        "UPDATE `basic_profile` SET "
        + ", ".join(f"`{column}` = %s" for column in columns)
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


def _upsert_contact(cur, subject_key: str, phone: str, fields: dict) -> None:
    cur.execute(
        "INSERT INTO `customer_contact` "
        "(`subject_key`,`phone`,`phone_type`,`phone_source`,`contact_name`,"
        " `is_primary`,`source_channel`,`import_batch_no`) "
        "VALUES (%s,%s,%s,%s,%s,1,%s,%s) "
        "ON DUPLICATE KEY UPDATE "
        "`contact_name` = COALESCE(VALUES(`contact_name`), `contact_name`), "
        "`is_primary` = 1",
        (
            subject_key,
            phone,
            fields.get("phone_type") or "MOBILE",
            fields.get("phone_source") or "IMPORT",
            fields.get("contact_name"),
            fields.get("source_channel") or "IMPORT",
            fields.get("import_batch_no"),
        ),
    )


def import_subjects(drafts: list[SubjectDraft]) -> dict:
    """按号码导入 BASIC 主体：同号合并、异号新建、无效拒收。"""
    grouped: dict[str, dict] = {}
    invalid = 0
    duplicated = 0
    errors: list[dict] = []

    for index, draft in enumerate(drafts, start=1):
        fields = draft.fields or {}
        raw_phone = fields.get("phone")
        phone = normalize_phone(raw_phone)
        if not phone:
            invalid += 1
            errors.append({"row": index, "phone": raw_phone, "reason": "INVALID_PHONE"})
            continue

        name = str(draft.subject_name or fields.get("contact_name") or "").strip()
        contact_name = str(fields.get("contact_name") or name or "").strip()
        item = grouped.get(phone)
        if item is not None:
            duplicated += 1
            if not item["name"] and name:
                item["name"] = name
            if not item["contact_name"] and contact_name:
                item["contact_name"] = contact_name
            continue
        grouped[phone] = {
            "name": name,
            "contact_name": contact_name,
            "phone_type": fields.get("phone_type") or "MOBILE",
            "batch_no": fields.get("import_batch_no"),
        }

    created = updated = conflict = contacts_saved = 0
    conn = connect()
    try:
        with conn.cursor() as cur:
            for phone, item in grouped.items():
                cur.execute(
                    "SELECT DISTINCT `subject_key` FROM `customer_contact` WHERE `phone`=%s",
                    (phone,),
                )
                keys = [str(row["subject_key"]) for row in cur.fetchall()]
                if len(keys) > 1:
                    conflict += 1
                    errors.append(
                        {"phone": phone, "reason": "PHONE_CONFLICT", "subjects": sorted(keys)}
                    )
                    continue

                if keys:
                    subject_key = keys[0]
                    if item["name"]:
                        cur.execute(
                            "UPDATE `basic_profile` SET `subject_name`=%s "
                            "WHERE `subject_key`=%s",
                            (item["name"], subject_key),
                        )
                    updated += 1
                else:
                    subject_key = new_subject_key()
                    cur.execute(
                        "INSERT INTO `basic_profile` "
                        "(`subject_key`,`subject_type`,`subject_name`) VALUES (%s,'BASIC',%s)",
                        (subject_key, display_name(item["name"], phone)),
                    )
                    created += 1

                _upsert_contact(
                    cur,
                    subject_key,
                    phone,
                    {
                        "phone_type": item["phone_type"],
                        "contact_name": item["contact_name"],
                        "source_channel": "IMPORT",
                        "import_batch_no": item["batch_no"],
                    },
                )
                contacts_saved += 1
        conn.commit()
    except pymysql.MySQLError as exc:
        conn.rollback()
        _raise_query_error(exc)
    finally:
        conn.close()

    return {
        "created": created,
        "updated": updated,
        "contacts": contacts_saved,
        "duplicated_count": duplicated,
        "invalid_count": invalid,
        "conflict_count": conflict,
        "errors": errors,
    }
