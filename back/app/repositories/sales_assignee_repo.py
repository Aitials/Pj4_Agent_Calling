"""销售名单数据访问（只读查询）。

sales_assignee 表既被派单轮转逻辑使用，又被管理后台只读查看。
为避免互相影响，查询能力独立在本 repo，写入/轮转逻辑仍保留在
dispatch_repo.py。
"""

from __future__ import annotations

import pymysql

from app.db.mysql import DatabaseError, connect


def _wrap_error(exc: pymysql.MySQLError, action: str) -> DatabaseError:
    if isinstance(exc, pymysql.err.ProgrammingError) and exc.args and exc.args[0] == 1146:
        return DatabaseError(
            "数据表 sales_assignee 不存在，请先执行 sql/021_create_sales_assignee.sql"
        )
    return DatabaseError(f"{action}失败：{exc}")


def list_sales(page: int = 1, size: int = 20, keyword: str = "") -> dict:
    """分页查询销售名单，返回 {total, rows}。keyword 为空时返回全量列表。"""
    page = max(1, int(page or 1))
    size = max(1, min(int(size or 20), 200))
    keyword = (keyword or "").strip()

    columns = (
        "`open_id`, `name`, `enabled`, `sort_order`, "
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
    base_sql = f"FROM `sales_assignee` {where_sql}".strip()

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
        raise _wrap_error(exc, "分页查询销售名单") from exc
