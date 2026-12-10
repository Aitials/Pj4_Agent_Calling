"""档案字段定义仓储：管理页所需的读写操作。

与 subject_repo.get_field_definitions 的区别：
    本模块面向管理页，返回包含停用字段的全量定义，并负责 field_key 生成与启停。
"""

from __future__ import annotations

import logging
import re

import pymysql

from app.db.mysql import connect

log = logging.getLogger("profile_field_repo")

_COLUMNS = (
    "id",
    "version",
    "field_key",
    "field_name",
    "data_type",
    "description",
    "agent_visible",
    "is_searchable",
    "is_enabled",
    "sort_order",
    "created_at",
    "updated_at",
)

_KEY_RE = re.compile(r"field_(\d+)")
_KEY_MAX_RETRY = 3


def _row(row: dict | None) -> dict | None:
    if not row:
        return None
    return {key: row.get(key) for key in _COLUMNS}


def list_by_version(version: str) -> list[dict]:
    """列出该版本全部字段（含停用），按展示顺序排列。"""
    sql = (
        "SELECT " + ", ".join(f"`{name}`" for name in _COLUMNS) +
        " FROM `profile_field_definition` WHERE `version` = %s "
        "ORDER BY `sort_order` ASC, `field_key` ASC, `id` ASC"
    )
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, (version,))
            return [_row(item) for item in cur.fetchall()]
    finally:
        conn.close()


def get_by_id(field_id: int) -> dict | None:
    sql = (
        "SELECT " + ", ".join(f"`{name}`" for name in _COLUMNS) +
        " FROM `profile_field_definition` WHERE `id` = %s LIMIT 1"
    )
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, (int(field_id),))
            return _row(cur.fetchone())
    finally:
        conn.close()


def version_counts() -> dict[str, int]:
    """各版本已有字段数量（含停用）。"""
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT `version`, COUNT(*) AS total "
                "FROM `profile_field_definition` GROUP BY `version`"
            )
            return {
                str(row["version"]): int(row.get("total") or 0)
                for row in cur.fetchall()
            }
    finally:
        conn.close()


def _next_field_key(cur, version: str) -> str:
    cur.execute(
        "SELECT `field_key` FROM `profile_field_definition` WHERE `version` = %s",
        (version,),
    )
    max_no = 0
    for row in cur.fetchall():
        match = _KEY_RE.fullmatch(str(row.get("field_key") or ""))
        if match:
            max_no = max(max_no, int(match.group(1)))
    return f"field_{max_no + 1:02d}"


def create(
    *,
    version: str,
    field_name: str,
    data_type: str,
    description: str = "",
    agent_visible: int = 1,
    sort_order: int | None = None,
) -> dict:
    """创建未启用草稿；field_key 服务端生成，并发冲突时重试。"""
    last_error: Exception | None = None
    for _ in range(_KEY_MAX_RETRY):
        conn = connect()
        try:
            with conn.cursor() as cur:
                field_key = _next_field_key(cur, version)
                if sort_order is None:
                    cur.execute(
                        "SELECT COALESCE(MAX(`sort_order`), 0) AS max_sort "
                        "FROM `profile_field_definition` WHERE `version` = %s",
                        (version,),
                    )
                    row = cur.fetchone()
                    next_sort = int(row.get("max_sort") or 0) + 1 if row else 1
                else:
                    next_sort = int(sort_order)
                cur.execute(
                    "INSERT INTO `profile_field_definition` "
                    "(`version`, `field_key`, `field_name`, `data_type`, "
                    " `description`, `agent_visible`, `is_searchable`, "
                    " `is_enabled`, `sort_order`) "
                    "VALUES (%s, %s, %s, %s, %s, %s, 0, 0, %s)",
                    (
                        version,
                        field_key,
                        field_name,
                        data_type,
                        description or None,
                        int(agent_visible),
                        next_sort,
                    ),
                )
                field_id = int(cur.lastrowid)
            conn.commit()
        except pymysql.err.IntegrityError as exc:
            conn.rollback()
            last_error = exc
            continue
        except pymysql.MySQLError:
            conn.rollback()
            raise
        finally:
            conn.close()
        return get_by_id(field_id) or {}
    log.warning("字段键生成冲突，重试耗尽：%s", last_error)
    raise ValueError("字段键生成冲突，请重试")


def update(field_id: int, data: dict) -> dict | None:
    """更新展示信息；field_key / data_type 不在允许范围内。"""
    allowed = ("field_name", "description", "agent_visible", "sort_order")
    updates = {name: data[name] for name in allowed if name in data}
    if not updates:
        return get_by_id(field_id)

    sql = ", ".join(f"`{name}` = %s" for name in updates)
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"UPDATE `profile_field_definition` SET {sql}, "
                "`updated_at` = CURRENT_TIMESTAMP WHERE `id` = %s",
                (*updates.values(), int(field_id)),
            )
        conn.commit()
    except pymysql.MySQLError:
        conn.rollback()
        raise
    finally:
        conn.close()
    return get_by_id(field_id)


def set_enabled(field_id: int, enabled: bool) -> dict | None:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE `profile_field_definition` SET `is_enabled` = %s, "
                "`updated_at` = CURRENT_TIMESTAMP WHERE `id` = %s",
                (1 if enabled else 0, int(field_id)),
            )
        conn.commit()
    except pymysql.MySQLError:
        conn.rollback()
        raise
    finally:
        conn.close()
    return get_by_id(field_id)
