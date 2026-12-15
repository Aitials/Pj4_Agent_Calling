"""企业微信成员本地缓存（机器人维度 ID）。

为什么按 `wot...` 存：
    机器人收发消息、CLI 建待办用的都是同一个 `wot...` ID，与飞书的 open_id
    地位相同；明文工号在未配置自建应用时拿不到，只作为可选字段补录。

采集方式：
    首次对话时由 `WecomChannel` 调用 `remember()` 落库（主键 upsert），
    不改消息处理链路，DB 失败只告警不影响聊天。
"""

from __future__ import annotations

import logging

import pymysql

from app.db.mysql import DatabaseError, connect

log = logging.getLogger("wecom_user_repo")

_UPSERT_SQL = """
INSERT INTO `wecom_user` (`open_user_id`, `userid`, `name`, `source`)
VALUES (%s, NULLIF(%s, ''), NULLIF(%s, ''), %s)
ON DUPLICATE KEY UPDATE
  `userid` = COALESCE(NULLIF(VALUES(`userid`), ''), `userid`),
  `name`   = COALESCE(NULLIF(VALUES(`name`), ''), `name`),
  `last_seen_at` = NOW()
"""


def _wrap_error(exc: pymysql.MySQLError, action: str) -> DatabaseError:
    if isinstance(exc, pymysql.err.ProgrammingError) and exc.args and exc.args[0] == 1146:
        return DatabaseError(
            "数据表 wecom_user 不存在，请先执行 sql/035_create_wecom_user.py"
        )
    return DatabaseError(f"{action}失败：{exc}")


def remember(open_user_id: str, userid: str = "", name: str = "", source: str = "callback") -> None:
    """首次对话落库：主键冲突时只刷新 last_seen，不覆盖已有非空字段。"""
    open_user_id = str(open_user_id or "").strip()
    if not open_user_id:
        return
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                _UPSERT_SQL,
                (open_user_id, str(userid or "").strip(), str(name or "").strip(), source),
            )
        # PyMySQL 2.x 的 with conn 只关闭连接、不提交，必须显式 commit
        conn.commit()
    except pymysql.MySQLError as exc:
        conn.rollback()
        raise _wrap_error(exc, "写入企微成员") from exc
    finally:
        conn.close()


def get_member(open_user_id: str) -> dict | None:
    open_user_id = str(open_user_id or "").strip()
    if not open_user_id:
        return None
    conn = connect()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "SELECT `open_user_id`, `userid`, `name`, `first_seen_at`, `last_seen_at` "
                "FROM `wecom_user` WHERE `open_user_id` = %s",
                (open_user_id,),
            )
            return cur.fetchone()
    except pymysql.MySQLError as exc:
        raise _wrap_error(exc, "查询企微成员") from exc


def search_members(keyword: str, limit: int = 10) -> list[dict]:
    """按姓名模糊或 wot ID 精确查询。"""
    keyword = str(keyword or "").strip()
    if not keyword:
        return []
    limit = max(1, min(int(limit or 10), 20))
    if keyword.startswith("wot"):
        where, params = "`open_user_id` = %s", (keyword,)
    else:
        where, params = "`name` LIKE %s", (f"%{keyword}%",)
    conn = connect()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "SELECT `open_user_id`, `userid`, `name`, `last_seen_at` "
                f"FROM `wecom_user` WHERE {where} ORDER BY `last_seen_at` DESC LIMIT %s",
                (*params, limit),
            )
            return list(cur.fetchall())
    except pymysql.MySQLError as exc:
        raise _wrap_error(exc, "查询企微成员") from exc


def count_members() -> int:
    conn = connect()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS c FROM `wecom_user`")
            row = cur.fetchone() or {}
            return int(row.get("c") or 0)
    except pymysql.MySQLError as exc:
        raise _wrap_error(exc, "统计企微成员") from exc


def list_members(page: int = 1, size: int = 20, keyword: str = "") -> dict:
    """分页查询企微成员，返回 {total, rows}。keyword 为空时返回全量列表。"""
    page = max(1, int(page or 1))
    size = max(1, min(int(size or 20), 200))
    keyword = str(keyword or "").strip()

    columns = "`open_user_id`, `userid`, `name`, `source`, `last_seen_at`"
    where_parts: list[str] = []
    params: list = []

    if keyword:
        where_parts.append("(`name` LIKE %s OR `open_user_id` LIKE %s OR `userid` LIKE %s)")
        like = f"%{keyword}%"
        params.extend([like, like, like])

    where_sql = f"WHERE {' AND '.join(where_parts)}" if where_parts else ""
    base_sql = f"FROM `wecom_user` {where_sql}".strip()

    conn = connect()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) AS c {base_sql}", params)
            total = int((cur.fetchone() or {}).get("c") or 0)

            cur.execute(
                f"SELECT {columns} {base_sql} ORDER BY `last_seen_at` DESC LIMIT %s OFFSET %s",
                (*params, size, (page - 1) * size),
            )
            rows = list(cur.fetchall())
        return {"total": total, "rows": rows}
    except pymysql.MySQLError as exc:
        raise _wrap_error(exc, "分页查询企微成员") from exc


# ---------------------------------------------------------------------------
# 出站队列：给「没有长连接」的进程（分析、脚本）投递零散消息
# ---------------------------------------------------------------------------


def enqueue_outbox(open_user_id: str, content: str) -> int | None:
    open_user_id = str(open_user_id or "").strip()
    text = str(content or "").strip()
    if not open_user_id or not text:
        return None
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO `wecom_notify_outbox` (`open_user_id`, `content`) "
                "VALUES (%s, %s)",
                (open_user_id, text),
            )
            notice_id = int(cur.lastrowid)
        conn.commit()
        return notice_id
    except pymysql.MySQLError as exc:
        conn.rollback()
        raise _wrap_error(exc, "写入企微通知队列") from exc
    finally:
        conn.close()


def claim_outbox(limit: int = 20) -> list[dict]:
    limit = max(1, min(int(limit or 20), 100))
    conn = connect()
    try:
        conn.begin()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM `wecom_notify_outbox` "
                "WHERE `status` = 'PENDING' ORDER BY `id` LIMIT %s FOR UPDATE SKIP LOCKED",
                (limit,),
            )
            rows = list(cur.fetchall())
            if rows:
                ids = [row["id"] for row in rows]
                placeholders = ", ".join(["%s"] * len(ids))
                cur.execute(
                    f"UPDATE `wecom_notify_outbox` SET `status` = 'SENDING', "
                    f"    `sending_at` = NOW() WHERE `id` IN ({placeholders})",
                    tuple(ids),
                )
        conn.commit()
        return rows
    except pymysql.MySQLError:
        conn.rollback()
        raise
    finally:
        conn.close()


def mark_outbox_sent(notice_id: int) -> None:
    _update(
        "UPDATE `wecom_notify_outbox` SET `status` = 'SENT', `sent_at` = NOW(), "
        "    `error_msg` = NULL, `sending_at` = NULL "
        "WHERE `id` = %s AND `status` = 'SENDING'",
        (int(notice_id),),
    )


def mark_outbox_failed(notice_id: int, error: str, retry_count: int, retry: bool) -> None:
    _update(
        "UPDATE `wecom_notify_outbox` SET `status` = %s, `error_msg` = %s, "
        "    `retry_count` = %s, `sending_at` = NULL WHERE `id` = %s",
        ("PENDING" if retry else "FAILED", str(error)[:512], int(retry_count), int(notice_id)),
    )


def reclaim_outbox(minutes: int = 10) -> int:
    minutes = max(1, int(minutes or 10))
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE `wecom_notify_outbox` SET `status` = 'PENDING', `sending_at` = NULL "
                "WHERE `status` = 'SENDING' "
                f"  AND COALESCE(`sending_at`, `updated_at`, `created_at`) "
                f"      < NOW() - INTERVAL {minutes} MINUTE"
            )
            affected = cur.rowcount
        conn.commit()
        return affected
    except pymysql.MySQLError:
        conn.rollback()
        raise
    finally:
        conn.close()


def _update(sql: str, params: tuple) -> None:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
        conn.commit()
    except pymysql.MySQLError as exc:
        conn.rollback()
        raise _wrap_error(exc, "更新企微通知队列") from exc
    finally:
        conn.close()
