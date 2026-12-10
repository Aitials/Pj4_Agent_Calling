"""导入模块仓储：映射配置、批次记录、主体与联系人的分片写入。"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

import pymysql

from app.core.ids import new_subject_key
from app.db.mysql import connect

log = logging.getLogger("import_repo")

_BATCH_COLUMNS = (
    "id",
    "batch_no",
    "source_channel",
    "file_name",
    "total_rows",
    "subject_count",
    "version",
    "contact_count",
    "duplicated_count",
    "invalid_count",
    "conflict_count",
    "blacklist_count",
    "error_file",
    "operator",
    "status",
    "created_at",
)

_BATCH_UPDATABLE = (
    "total_rows",
    "subject_count",
    "contact_count",
    "duplicated_count",
    "invalid_count",
    "conflict_count",
    "blacklist_count",
    "error_file",
    "status",
)

_CHUNK = 500


def _chunks(items: list[str], size: int = _CHUNK):
    for start in range(0, len(items), size):
        yield items[start : start + size]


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


def get_mapping(version: str) -> dict | None:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT `version`, `mapping`, `operator`, `updated_at` "
                "FROM `import_mapping` WHERE `version` = %s LIMIT 1",
                (version,),
            )
            row = cur.fetchone()
            if not row:
                return None
            return {
                "version": row.get("version"),
                "mapping": _loads(row.get("mapping")),
                "operator": row.get("operator"),
                "updated_at": row.get("updated_at"),
            }
    finally:
        conn.close()


def save_mapping(version: str, mapping: dict, operator: str | None = None) -> dict:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO `import_mapping` (`version`, `mapping`, `operator`) "
                "VALUES (%s, %s, %s) "
                "ON DUPLICATE KEY UPDATE `mapping` = VALUES(`mapping`), "
                "`operator` = VALUES(`operator`), `updated_at` = CURRENT_TIMESTAMP",
                (version, json.dumps(mapping, ensure_ascii=False), operator),
            )
        conn.commit()
    except pymysql.MySQLError:
        conn.rollback()
        raise
    finally:
        conn.close()
    return get_mapping(version) or {"version": version, "mapping": mapping}


def next_batch_no() -> str:
    now = datetime.now()
    return f"IMP{now:%Y%m%d}-{now:%H%M%S}{now.microsecond // 1000:03d}"


def create_batch(
    *,
    batch_no: str,
    file_name: str,
    version: str,
    total_rows: int,
    operator: str | None = None,
    source_channel: str = "MANUAL",
) -> int:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO `import_batch` "
                "(`batch_no`, `source_channel`, `file_name`, `total_rows`, "
                " `version`, `operator`, `status`) "
                "VALUES (%s, %s, %s, %s, %s, %s, 'RUNNING')",
                (
                    batch_no,
                    source_channel,
                    file_name[:255],
                    int(total_rows),
                    version,
                    operator,
                ),
            )
            batch_id = int(cur.lastrowid)
        conn.commit()
        return batch_id
    except pymysql.MySQLError:
        conn.rollback()
        raise
    finally:
        conn.close()


def update_batch(batch_id: int, **fields) -> None:
    updates = {name: fields[name] for name in _BATCH_UPDATABLE if name in fields}
    if not updates:
        return
    sql = ", ".join(f"`{name}` = %s" for name in updates)
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"UPDATE `import_batch` SET {sql} WHERE `id` = %s",
                (*updates.values(), int(batch_id)),
            )
        conn.commit()
    except pymysql.MySQLError:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_batch(batch_id: int) -> dict | None:
    sql = (
        "SELECT " + ", ".join(f"`{name}`" for name in _BATCH_COLUMNS) +
        " FROM `import_batch` WHERE `id` = %s LIMIT 1"
    )
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, (int(batch_id),))
            return cur.fetchone()
    finally:
        conn.close()


def list_batches(page: int, size: int, status: str = "") -> dict:
    page = max(1, int(page or 1))
    size = max(1, min(int(size or 20), 100))
    where = ""
    params: tuple = ()
    if status:
        where = " WHERE `status` = %s"
        params = (status,)

    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) AS total FROM `import_batch`{where}", params)
            row = cur.fetchone()
            total = int(row.get("total") or 0) if row else 0
            if total == 0:
                return {"items": [], "total": 0, "page": page, "size": size}
            columns = ", ".join(f"`{name}`" for name in _BATCH_COLUMNS)
            cur.execute(
                f"SELECT {columns} FROM `import_batch`{where} "
                "ORDER BY `id` DESC LIMIT %s OFFSET %s",
                (*params, size, (page - 1) * size),
            )
            items = list(cur.fetchall())
    finally:
        conn.close()
    return {"items": items, "total": total, "page": page, "size": size}


def reset_running_batches() -> int:
    """服务重启时把遗留 RUNNING 批次置为 FAILED，避免永远转圈。"""
    conn = connect()
    try:
        with conn.cursor() as cur:
            affected = cur.execute(
                "UPDATE `import_batch` SET `status` = 'FAILED' WHERE `status` = 'RUNNING'"
            )
        conn.commit()
        return int(affected)
    except pymysql.MySQLError:
        conn.rollback()
        raise
    finally:
        conn.close()


def fetch_subject_keys(version: str, external_ids: list[str]) -> dict[str, str]:
    """批量取已存在主体：external_id -> subject_key。"""
    result: dict[str, str] = {}
    ids = [item for item in dict.fromkeys(external_ids or []) if item]
    if not ids:
        return result
    conn = connect()
    try:
        with conn.cursor() as cur:
            for chunk in _chunks(ids):
                placeholders = ",".join(["%s"] * len(chunk))
                cur.execute(
                    "SELECT `external_id`, `subject_key` FROM `subject` "
                    "WHERE `version` = %s AND `external_id` IN (" + placeholders + ")",
                    (version, *chunk),
                )
                for row in cur.fetchall():
                    external_id = str(row.get("external_id") or "")
                    if external_id:
                        result[external_id] = str(row.get("subject_key") or "")
    finally:
        conn.close()
    return result


def load_phone_owners(phones: list[str]) -> dict[str, list[str]]:
    """批量取号码归属：phone -> [subject_key, ...]。"""
    result: dict[str, list[str]] = {}
    wanted = [item for item in dict.fromkeys(phones or []) if item]
    if not wanted:
        return result
    conn = connect()
    try:
        with conn.cursor() as cur:
            for chunk in _chunks(wanted):
                placeholders = ",".join(["%s"] * len(chunk))
                cur.execute(
                    "SELECT `phone`, `subject_key` FROM `customer_contact` "
                    "WHERE `phone` IN (" + placeholders + ")",
                    tuple(chunk),
                )
                for row in cur.fetchall():
                    phone = str(row.get("phone") or "")
                    key = str(row.get("subject_key") or "")
                    if phone and key:
                        result.setdefault(phone, []).append(key)
    finally:
        conn.close()
    return result


def load_blocked_phones(phones: list[str]) -> set[str]:
    """批量取号码级黑名单命中集合。"""
    result: set[str] = set()
    wanted = [item for item in dict.fromkeys(phones or []) if item]
    if not wanted:
        return result
    conn = connect()
    try:
        with conn.cursor() as cur:
            for chunk in _chunks(wanted):
                placeholders = ",".join(["%s"] * len(chunk))
                cur.execute(
                    "SELECT `phone_normalized` FROM `phone_blocklist` "
                    "WHERE `is_active` = 1 AND `phone_normalized` IN ("
                    + placeholders + ")",
                    tuple(chunk),
                )
                result.update(
                    str(row.get("phone_normalized")) for row in cur.fetchall()
                )
    finally:
        conn.close()
    return result


def _write_rows(cur, version: str, batch_no: str, rows: list[dict]) -> int:
    """在同一个事务内写入一批主体与联系人，返回写入的联系人行数。"""
    contact_count = 0
    for row in rows:
        external_id = str(row.get("external_id") or "").strip()
        subject_name = str(row.get("subject_name") or "").strip()
        fields = row.get("fields") or {}

        cur.execute(
            "SELECT s.`subject_key`, d.`custom_fields` "
            "FROM `subject` s "
            "LEFT JOIN `subject_profile_data` d ON d.`subject_key` = s.`subject_key` "
            "WHERE s.`version` = %s AND s.`external_id` = %s LIMIT 1",
            (version, external_id),
        )
        existing = cur.fetchone()
        if existing:
            subject_key = str(existing.get("subject_key") or "")
            merged = {**_loads(existing.get("custom_fields")), **fields}
            cur.execute(
                "UPDATE `subject` SET `subject_name` = %s, "
                "`updated_at` = CURRENT_TIMESTAMP WHERE `subject_key` = %s",
                (subject_name, subject_key),
            )
        else:
            subject_key = new_subject_key()
            merged = dict(fields)
            cur.execute(
                "INSERT INTO `subject` "
                "(`subject_key`, `version`, `subject_name`, `external_id`) "
                "VALUES (%s, %s, %s, %s)",
                (subject_key, version, subject_name, external_id),
            )

        cur.execute(
            "INSERT INTO `subject_profile_data` (`subject_key`, `custom_fields`) "
            "VALUES (%s, %s) "
            "ON DUPLICATE KEY UPDATE `custom_fields` = VALUES(`custom_fields`), "
            "`updated_at` = CURRENT_TIMESTAMP",
            (subject_key, json.dumps(merged, ensure_ascii=False)),
        )

        for phone in row.get("phones") or []:
            cur.execute(
                "INSERT INTO `customer_contact` "
                "(`subject_key`, `phone`, `phone_type`, `phone_source`, "
                " `contact_name`, `is_primary`, `source_channel`, `import_batch_no`) "
                "VALUES (%s, %s, %s, 'MANUAL', %s, %s, 'MANUAL', %s) "
                "ON DUPLICATE KEY UPDATE "
                "`phone_type` = VALUES(`phone_type`), "
                "`contact_name` = COALESCE(NULLIF(VALUES(`contact_name`), ''), `contact_name`), "
                "`is_primary` = GREATEST(`is_primary`, VALUES(`is_primary`)), "
                "`import_batch_no` = VALUES(`import_batch_no`), "
                "`updated_at` = CURRENT_TIMESTAMP",
                (
                    subject_key,
                    phone.get("phone"),
                    phone.get("phone_type") or "MOBILE",
                    phone.get("contact_name") or None,
                    1 if phone.get("is_primary") else 0,
                    batch_no,
                ),
            )
            contact_count += 1
    return contact_count


def write_rows(version: str, batch_no: str, rows: list[dict]) -> int:
    """分片写入；每片一个事务。返回写入的联系人行数。"""
    if not rows:
        return 0
    conn = connect()
    total_contacts = 0
    try:
        with conn.cursor() as cur:
            for chunk in (rows[index : index + _CHUNK] for index in range(0, len(rows), _CHUNK)):
                total_contacts += _write_rows(cur, version, batch_no, chunk)
        conn.commit()
    except pymysql.MySQLError:
        conn.rollback()
        raise
    finally:
        conn.close()
    return total_contacts
