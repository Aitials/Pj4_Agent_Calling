"""钉钉成员通讯录本地缓存数据访问层。

与 feishu_user / wecom_user 同构：按 user_id 主键 upsert，支持关键字搜索与分页列表。
当前仅用于管理后台通讯录查看，不涉及实时钉钉接口调用。
"""

from __future__ import annotations

import pymysql

from app.db.mysql import DatabaseError, connect


def _wrap_error(exc: pymysql.MySQLError, action: str) -> DatabaseError:
    if isinstance(exc, pymysql.err.ProgrammingError) and exc.args and exc.args[0] == 1146:
        return DatabaseError(
            "数据表 dingtalk_user 不存在，请先执行 sql/033_create_dingtalk_user.py"
        )
    return DatabaseError(f"{action}失败：{exc}")


def search_members(keyword: str, limit: int = 10) -> list[dict]:
    """按姓名模糊或 user_id 精确查询在职成员。"""
    keyword = (keyword or "").strip()
    if not keyword:
        raise ValueError("查询关键字不能为空")

    limit = max(1, min(int(limit or 10), 20))

    if keyword.isdigit():
        where, params = "`user_id` = %s", (keyword,)
    else:
        where, params = "`name` LIKE %s", (f"%{keyword}%",)

    sql = (
        f"SELECT `user_id`, `union_id`, `name`, `title`, `department_names` "
        f"FROM `dingtalk_user` WHERE `is_deleted` = 0 AND {where} "
        "ORDER BY `name` LIMIT %s"
    )

    conn = connect()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(sql, (*params, limit))
            return list(cur.fetchall())
    except pymysql.MySQLError as exc:
        raise _wrap_error(exc, "查询钉钉通讯录") from exc


def count_members() -> int:
    conn = connect()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS c FROM `dingtalk_user` WHERE `is_deleted` = 0")
            row = cur.fetchone() or {}
            return int(row.get("c") or 0)
    except pymysql.MySQLError as exc:
        raise _wrap_error(exc, "统计钉钉成员") from exc


def list_members(page: int = 1, size: int = 20, keyword: str = "") -> dict:
    """分页查询在职钉钉成员，返回 {total, rows}。keyword 为空时返回全量列表。"""
    page = max(1, int(page or 1))
    size = max(1, min(int(size or 20), 200))
    keyword = (keyword or "").strip()

    columns = "`user_id`, `name`, `title`, `department_names`, `is_deleted`, `synced_at`"
    where_parts = ["`is_deleted` = 0"]
    params: list = []

    if keyword:
        where_parts.append("(`name` LIKE %s OR `user_id` LIKE %s)")
        like = f"%{keyword}%"
        params.extend([like, like])

    where_sql = " AND ".join(where_parts)
    base_sql = f"FROM `dingtalk_user` WHERE {where_sql}"

    conn = connect()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) AS c {base_sql}", params)
            total = int((cur.fetchone() or {}).get("c") or 0)

            cur.execute(
                f"SELECT {columns} {base_sql} ORDER BY `name` LIMIT %s OFFSET %s",
                (*params, size, (page - 1) * size),
            )
            rows = list(cur.fetchall())
        return {"total": total, "rows": rows}
    except pymysql.MySQLError as exc:
        raise _wrap_error(exc, "分页查询钉钉通讯录") from exc
