"""人员管理数据访问（查询 + 是否销售开关）。

person 表（原 sales_assignee，已升格为人员主表）既被派单轮转逻辑使用，又被管理后台查看。
管理后台只做分页查询与 enabled 开关；轮转逻辑仍保留在 dispatch_repo.py。
"""

from __future__ import annotations

import pymysql

from app.db.mysql import DatabaseError, connect


def _wrap_error(exc: pymysql.MySQLError, action: str) -> DatabaseError:
    if isinstance(exc, pymysql.err.ProgrammingError) and exc.args and exc.args[0] == 1146:
        return DatabaseError(
            "数据表 person 不存在，请先执行 sql/021_create_sales_assignee.sql"
        )
    return DatabaseError(f"{action}失败：{exc}")


def list_sales(page: int = 1, size: int = 20, keyword: str = "") -> dict:
    """分页查询人员列表，返回 {total, rows}。keyword 为空时返回全量列表。"""
    page = max(1, int(page or 1))
    size = max(1, min(int(size or 20), 200))
    keyword = (keyword or "").strip()

    columns = (
        "`id`, `open_id`, `name`, `enabled`, `sort_order`, "
        "`dingtalk_userid`, `wecom_userid`, `wecom_open_id`, "
        "`created_at`, `updated_at`"
    )
    where_parts: list[str] = []
    params: list = []

    if keyword:
        like = f"%{keyword}%"
        where_parts.append(
            "(`name` LIKE %s OR `open_id` LIKE %s "
            "OR `dingtalk_userid` LIKE %s OR `wecom_userid` LIKE %s "
            "OR `wecom_open_id` LIKE %s)"
        )
        params.extend([like, like, like, like, like])

    where_sql = f"WHERE {' AND '.join(where_parts)}" if where_parts else ""
    base_sql = f"FROM `person` {where_sql}".strip()

    conn = connect()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) AS c {base_sql}", params)
            total = int((cur.fetchone() or {}).get("c") or 0)

            cur.execute(
                f"SELECT {columns} {base_sql} "
                "ORDER BY `enabled` DESC, `sort_order`, `name` "
                "LIMIT %s OFFSET %s",
                (*params, size, (page - 1) * size),
            )
            rows = list(cur.fetchall())
        return {"total": total, "rows": rows}
    except pymysql.MySQLError as exc:
        raise _wrap_error(exc, "分页查询人员列表") from exc


def set_enabled(person_id: int, enabled: bool) -> bool:
    """更新人员是否销售（enabled=1 参与派单轮转）；返回记录是否存在。"""
    conn = connect()
    try:
        conn.begin()
        with conn.cursor() as cur:
            affected = cur.execute(
                "UPDATE `person` SET `enabled` = %s WHERE `id` = %s",
                (1 if enabled else 0, int(person_id)),
            )
            if affected:
                conn.commit()
                return True
            cur.execute("SELECT 1 FROM `person` WHERE `id` = %s", (int(person_id),))
            exists = cur.fetchone() is not None
        conn.commit()
        return exists
    except pymysql.MySQLError as exc:
        conn.rollback()
        raise _wrap_error(exc, "更新人员是否销售") from exc
    finally:
        conn.close()
