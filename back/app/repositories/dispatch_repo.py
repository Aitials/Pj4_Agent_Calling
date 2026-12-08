"""销售通知队列与轮流分配数据访问。"""

from __future__ import annotations

import logging
from datetime import date, datetime

import pymysql

from app.db.mysql import connect
from app.services import profile_service

log = logging.getLogger("dispatch_repo")

# 各渠道在销售名单里的用户 ID 列；飞书沿用 open_id，钉钉用 dingtalk_userid，
# 企微用 wecom_open_id（机器人维度 wot ID，收发消息与建待办都用它）
_CHANNEL_COLUMNS = {
    "feishu": "open_id",
    "dingtalk": "dingtalk_userid",
    "wecom": "wecom_open_id",
}


def _channel_column(channel: str) -> tuple[str, str]:
    """返回 (规范渠道名, sales_assignee 中对应的用户 ID 列)。"""
    name = (channel or "feishu").strip().lower()
    return name, _CHANNEL_COLUMNS.get(name, "open_id")


def list_enabled_assignees(channel: str = "feishu") -> list[dict]:
    """按渠道列出可参与轮转的销售，字段统一为 user_id / name。"""
    _, column = _channel_column(channel)
    sql = (
        f"SELECT `{column}` AS `user_id`, `name` FROM `sales_assignee` "
        f"WHERE `enabled` = 1 AND `{column}` IS NOT NULL AND `{column}` <> '' "
        f"ORDER BY `sort_order`, `{column}`"
    )
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
            return list(cur.fetchall())
    finally:
        conn.close()


def find_sales_by_name(
    name: str, limit: int = 10, channel: str = "dingtalk"
) -> list[dict]:
    """按姓名查销售名单里的渠道 userId，供 Agent 待办/任务工具使用。

    channel 决定查哪一列：钉钉 dingtalk_userid（默认，保持既有调用不变）、
    企微 wecom_userid、飞书 open_id。
    """
    keyword = (name or "").strip()
    if not keyword:
        return []
    _, column = _channel_column(channel)
    escaped = keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    limit = max(1, min(int(limit or 10), 20))
    sql = (
        f"SELECT `{column}` AS `user_id`, `name` FROM `sales_assignee` "
        f"WHERE `enabled` = 1 AND `{column}` IS NOT NULL "
        f"  AND `{column}` <> '' AND `name` LIKE %s "
        f"ORDER BY `sort_order`, `name` LIMIT %s"
    )
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, (f"%{escaped}%", limit))
            return list(cur.fetchall())
    finally:
        conn.close()


def next_assignee(channel: str = "feishu", conn=None) -> dict | None:
    """按 sort_order 轮转取下一个销售；名单为空返回 None。

    传入 conn 时复用调用方事务（与通知入队同一事务，避免游标已提交但入队失败），
    此时不 begin / commit / close。
    """
    name, column = _channel_column(channel)
    if conn is not None:
        return _next_assignee_locked(conn, name, column)

    own_conn = connect()
    try:
        own_conn.begin()
        chosen = _next_assignee_locked(own_conn, name, column)
        own_conn.commit()
        return chosen
    except pymysql.MySQLError:
        own_conn.rollback()
        raise
    finally:
        own_conn.close()


def _next_assignee_locked(conn, channel: str, column: str) -> dict | None:
    with conn.cursor() as cur:
        # 渠道游标可能还没有行，先保证存在再锁
        cur.execute(
            "INSERT IGNORE INTO `dispatch_assignee_cursor` (`channel`, `last_open_id`) "
            "VALUES (%s, NULL)",
            (channel,),
        )
        cur.execute(
            "SELECT `last_open_id` FROM `dispatch_assignee_cursor` "
            "WHERE `channel` = %s FOR UPDATE",
            (channel,),
        )
        row = cur.fetchone() or {}
        last_user_id = row.get("last_open_id")

        cur.execute(
            f"SELECT `{column}` AS `user_id`, `name` FROM `sales_assignee` "
            f"WHERE `enabled` = 1 AND `{column}` IS NOT NULL AND `{column}` <> '' "
            f"ORDER BY `sort_order`, `{column}`"
        )
        assignees = list(cur.fetchall())
        if not assignees:
            return None

        user_ids = [item["user_id"] for item in assignees]
        index = user_ids.index(last_user_id) if last_user_id in user_ids else -1
        chosen = assignees[(index + 1) % len(assignees)]

        cur.execute(
            "UPDATE `dispatch_assignee_cursor` SET `last_open_id` = %s "
            "WHERE `channel` = %s",
            (chosen["user_id"], channel),
        )
    return chosen


def enqueue_notice(notice: dict, conn=None) -> int | None:
    """写入通知队列，返回新建的 notice_id。

    唯一键是 trigger_record_id（一通电话一条）；已存在时返回 None。
    传入 conn 时复用调用方事务，不提交也不关闭。
    """
    sql = """
    INSERT INTO `dispatch_notice`
      (`subject_key`, `subject_name`, `trigger_record_id`, `trigger_phone`,
       `assignee_open_id`, `assignee_name`, `channel`, `trigger_source`, `status`,
       `analysis_status`, `notice_date`)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'PENDING', 'PENDING', %s)
    ON DUPLICATE KEY UPDATE `id` = LAST_INSERT_ID(`id`)
    """
    values = (
        notice.get("subject_key"),
        notice.get("subject_name"),
        notice.get("trigger_record_id"),
        notice.get("trigger_phone"),
        notice.get("assignee_open_id"),
        notice.get("assignee_name"),
        notice.get("channel") or "feishu",
        notice.get("trigger_source") or "SUPPLIER",
        notice.get("notice_date") or date.today(),
    )
    own_conn = conn is None
    conn = conn or connect()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, values)
            notice_id = cur.lastrowid
            created = cur.rowcount == 1
        if own_conn:
            conn.commit()
        if not created:
            return None
        return int(notice_id) if notice_id else None
    except pymysql.MySQLError as exc:
        if own_conn:
            conn.rollback()
        log.error("写入 dispatch_notice 失败：%s", exc)
        raise
    finally:
        if own_conn:
            conn.close()


def claim_pending(
    limit: int = 20, channel: str = "", exclude_channel: str = ""
) -> list[dict]:
    """抢占待发送通知，置为 SENDING；多进程下用 SKIP LOCKED 避免重复。

    channel / exclude_channel 用于按渠道拆分 worker：
    企微通知只能由 run_wecom 的机器人长连接发送，notifier 必须排除它。
    """
    limit = max(1, min(int(limit or 20), 100))
    where = [
        "`status` = 'PENDING'",
        "(`next_retry_at` IS NULL OR `next_retry_at` <= NOW())",
    ]
    params: list = []
    if channel:
        where.append("`channel` = %s")
        params.append(channel.strip().lower())
    if exclude_channel:
        where.append("`channel` <> %s")
        params.append(exclude_channel.strip().lower())
    conn = connect()
    try:
        conn.begin()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM `dispatch_notice` WHERE " + " AND ".join(where)
                + " ORDER BY `id` LIMIT %s FOR UPDATE SKIP LOCKED",
                (*params, limit),
            )
            rows = list(cur.fetchall())
            if rows:
                ids = [row["id"] for row in rows]
                placeholders = ", ".join(["%s"] * len(ids))
                cur.execute(
                    f"UPDATE `dispatch_notice` SET `status` = 'SENDING', "
                    f"    `sending_at` = NOW() "
                    f"WHERE `id` IN ({placeholders})",
                    tuple(ids),
                )
        conn.commit()
        return rows
    except pymysql.MySQLError:
        conn.rollback()
        raise
    finally:
        conn.close()


def reclaim_sending(minutes: int = 10) -> int:
    """把长时间停留在 SENDING 的记录放回 PENDING（进程异常退出后的恢复）。

    必须按「抢占时间」回收：created_at 是入队时间，用它会把刚被抢占的老记录
    立即放回 PENDING，导致其他 Worker 重复发送。存量行 sending_at 为空时，
    退回 updated_at / created_at 兼容。
    """
    minutes = max(1, int(minutes or 10))
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE `dispatch_notice` SET `status` = 'PENDING', `sending_at` = NULL "
                f"WHERE `status` = 'SENDING' "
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


def set_task_guid(notice_id: int, task_guid: str) -> None:
    _update("UPDATE `dispatch_notice` SET `feishu_task_guid` = %s WHERE `id` = %s", (task_guid, int(notice_id)))


def set_notice_error(notice_id: int, message: str) -> None:
    """通知已发出后补记降级原因。

    mark_sent 会把 error_msg 置空（表示发送成功），企微「待办没建成但通知发了」
    这种情况需要单独留痕，否则运维查不到当天为什么没有待办。
    """
    _update(
        "UPDATE `dispatch_notice` SET `error_msg` = %s, `updated_at` = NOW() "
        "WHERE `id` = %s",
        (str(message)[:512], int(notice_id)),
    )


def mark_sent(
    notice_id: int,
    task_guid: str | None,
    message_id: str | None,
    todo_id: str | None = None,
) -> None:
    # 只允许 SENDING → SENT：若发送期间被 AI 判定撤销（CANCELLED），不覆盖撤销状态
    affected = _update(
        "UPDATE `dispatch_notice` "
        "SET `status` = 'SENT', `sent_at` = NOW(), `feishu_task_guid` = %s, "
        "    `card_message_id` = %s, `todo_id` = COALESCE(%s, `todo_id`), "
        "    `error_msg` = NULL, `next_retry_at` = NULL, `sending_at` = NULL "
        "WHERE `id` = %s AND `status` = 'SENDING'",
        (task_guid, message_id, todo_id, int(notice_id)),
    )
    if affected == 0:
        # 典型原因：被超时回收或被 AI 撤销；消息可能已经发出，必须显式告警
        log.warning(
            "通知 %s 已不处于 SENDING，mark_sent 未生效（可能被回收或撤销）",
            notice_id,
        )


def mark_failed(
    notice_id: int,
    error_msg: str,
    retry_count: int,
    next_retry_at: datetime | None,
    task_guid: str | None = None,
    todo_id: str | None = None,
) -> None:
    """失败回写：还有重试机会就回到 PENDING，否则置 FAILED。

    之前固定写 FAILED，而 claim_pending 只扫 PENDING，导致自动重试永远不生效。
    """
    status = "PENDING" if next_retry_at else "FAILED"
    affected = _update(
        "UPDATE `dispatch_notice` "
        "SET `status` = %s, `error_msg` = %s, `retry_count` = %s, "
        "    `next_retry_at` = %s, `sending_at` = NULL, "
        "    `feishu_task_guid` = COALESCE(%s, `feishu_task_guid`), "
        "    `todo_id` = COALESCE(%s, `todo_id`) "
        "WHERE `id` = %s AND `status` = 'SENDING'",
        (
            status,
            error_msg[:512],
            int(retry_count),
            next_retry_at,
            task_guid,
            todo_id,
            int(notice_id),
        ),
    )
    if affected == 0:
        log.warning(
            "通知 %s 已不处于 SENDING，mark_failed 未生效（可能被回收或撤销）",
            notice_id,
        )


def reset_failed() -> int:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE `dispatch_notice` "
                "SET `status` = 'PENDING', `retry_count` = 0, "
                "    `next_retry_at` = NULL, `error_msg` = NULL, `sending_at` = NULL "
                "WHERE `status` = 'FAILED'"
            )
            affected = cur.rowcount
        conn.commit()
        return affected
    except pymysql.MySQLError:
        conn.rollback()
        raise
    finally:
        conn.close()


def claim_analysis_pending(
    limit: int = 20, max_retry: int = 3, channel: str = "", exclude_channel: str = ""
) -> list[dict]:
    """抢占待发送的分析结果通知（基础通知必须已 SENT）。"""
    limit = max(1, min(int(limit or 20), 100))
    max_retry = max(1, int(max_retry or 3))
    where = [
        "`analysis_status` = 'PENDING'",
        "`status` = 'SENT'",
        "`analysis_retry_count` < %s",
    ]
    params: list = [max_retry]
    if channel:
        where.append("`channel` = %s")
        params.append(channel.strip().lower())
    if exclude_channel:
        where.append("`channel` <> %s")
        params.append(exclude_channel.strip().lower())
    conn = connect()
    try:
        conn.begin()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM `dispatch_notice` WHERE " + " AND ".join(where)
                + " ORDER BY `id` LIMIT %s FOR UPDATE SKIP LOCKED",
                (*params, limit),
            )
            rows = list(cur.fetchall())
            if rows:
                ids = [row["id"] for row in rows]
                placeholders = ", ".join(["%s"] * len(ids))
                cur.execute(
                    f"UPDATE `dispatch_notice` SET `analysis_status` = 'SENDING', "
                    f"    `updated_at` = NOW() "
                    f"WHERE `id` IN ({placeholders})",
                    tuple(ids),
                )
        conn.commit()
        return rows
    except pymysql.MySQLError:
        conn.rollback()
        raise
    finally:
        conn.close()


def reclaim_analysis_sending(minutes: int = 10) -> int:
    """把长时间停留在 SENDING 的分析通知放回 PENDING。

    必须按「抢占时间」回收：claim_analysis_pending 会显式把 updated_at 置为 NOW()，
    因此这里用 updated_at 就是抢占时刻。若用 created_at / 旧 updated_at，
    刚被抢占的老记录会被立即放回 PENDING，导致重复发送分析卡片。
    """
    minutes = max(1, int(minutes or 10))
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE `dispatch_notice` SET `analysis_status` = 'PENDING', "
                "  `updated_at` = NOW() "
                f"WHERE `analysis_status` = 'SENDING' "
                f"  AND `updated_at` < NOW() - INTERVAL {minutes} MINUTE"
            )
            affected = cur.rowcount
        conn.commit()
        return affected
    except pymysql.MySQLError:
        conn.rollback()
        raise
    finally:
        conn.close()


def mark_analysis_pending(record_id: str) -> None:
    """分析完成后把对应通知置为待发送；已发送的不回退。"""
    record_id = (record_id or "").strip()
    if not record_id:
        return
    _update(
        "UPDATE `dispatch_notice` SET `analysis_status` = 'PENDING' "
        "WHERE `trigger_record_id` = %s AND `analysis_status` IS NULL",
        (record_id,),
    )


def mark_analysis_sending(notice_id: int) -> None:
    # 只允许 PENDING/FAILED → SENDING：已 SENT 或已被撤销的不可被重新抢占
    affected = _update(
        "UPDATE `dispatch_notice` SET `analysis_status` = 'SENDING', `updated_at` = NOW() "
        "WHERE `id` = %s AND `analysis_status` IN ('PENDING', 'FAILED')",
        (int(notice_id),),
    )
    if affected == 0:
        log.warning("通知 %s 不在 PENDING/FAILED，mark_analysis_sending 未生效", notice_id)


def mark_analysis_sent(notice_id: int, card_message_id: str | None = None) -> None:
    # 只允许 SENDING → SENT：被超时回收或撤销后不回退覆盖
    if card_message_id:
        affected = _update(
            "UPDATE `dispatch_notice` "
            "SET `analysis_status` = 'SENT', `card_message_id` = %s, `updated_at` = NOW() "
            "WHERE `id` = %s AND `analysis_status` = 'SENDING'",
            (card_message_id, int(notice_id)),
        )
    else:
        affected = _update(
            "UPDATE `dispatch_notice` "
            "SET `analysis_status` = 'SENT', `updated_at` = NOW() "
            "WHERE `id` = %s AND `analysis_status` = 'SENDING'",
            (int(notice_id),),
        )
    if affected == 0:
        log.warning(
            "通知 %s 已不处于 SENDING，mark_analysis_sent 未生效（可能被回收或撤销）",
            notice_id,
        )


def mark_analysis_failed(
    notice_id: int,
    error_msg: str,
    retry_count: int,
    max_retry: int = 3,
) -> None:
    """分析通知失败：未超限回到 PENDING，超限置 FAILED。"""
    status = "PENDING" if int(retry_count) < max(1, int(max_retry)) else "FAILED"
    affected = _update(
        "UPDATE `dispatch_notice` "
        "SET `analysis_status` = %s, `analysis_retry_count` = %s, `error_msg` = %s, "
        "    `updated_at` = NOW() "
        "WHERE `id` = %s AND `analysis_status` = 'SENDING'",
        (status, int(retry_count), str(error_msg)[:512], int(notice_id)),
    )
    if affected == 0:
        log.warning(
            "通知 %s 已不处于 SENDING，mark_analysis_failed 未生效（可能被回收或撤销）",
            notice_id,
        )


def mark_attachment_pending(notice_id: int) -> None:
    _update(
        "UPDATE `dispatch_notice` SET `attachment_status` = 'PENDING', "
        "  `attachment_updated_at` = NOW() WHERE `id` = %s",
        (int(notice_id),),
    )


def mark_attachment_skipped(notice_id: int, reason: str = "") -> None:
    _update(
        "UPDATE `dispatch_notice` SET `attachment_status` = 'SKIPPED', "
        "  `attachment_error` = %s, `attachment_updated_at` = NOW() WHERE `id` = %s",
        (str(reason)[:512] or None, int(notice_id)),
    )


def claim_attachment_pending(limit: int = 10, max_retry: int = 3) -> list[dict]:
    """抢占待上传附件的通知；要求卡片已发送且飞书任务已创建。"""
    limit = max(1, min(int(limit or 10), 100))
    max_retry = max(1, int(max_retry or 3))
    conn = connect()
    try:
        conn.begin()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM `dispatch_notice` "
                "WHERE `attachment_status` IN ('PENDING', 'FAILED') "
                "  AND `attachment_retry_count` < %s "
                "  AND `analysis_status` = 'SENT' "
                "  AND `feishu_task_guid` IS NOT NULL "
                "ORDER BY `id` LIMIT %s FOR UPDATE SKIP LOCKED",
                (max_retry, limit),
            )
            rows = list(cur.fetchall())
            if rows:
                ids = [row["id"] for row in rows]
                placeholders = ", ".join(["%s"] * len(ids))
                cur.execute(
                    "UPDATE `dispatch_notice` SET `attachment_status` = 'UPLOADING', "
                    "  `attachment_updated_at` = NOW() "
                    f"WHERE `id` IN ({placeholders})",
                    tuple(ids),
                )
        conn.commit()
        return rows
    except pymysql.MySQLError:
        conn.rollback()
        raise
    finally:
        conn.close()


def reclaim_attachment_uploading(minutes: int = 10) -> int:
    """把长时间停留在 UPLOADING 的附件任务放回 PENDING。"""
    minutes = max(1, int(minutes or 10))
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE `dispatch_notice` SET `attachment_status` = 'PENDING' "
                "WHERE `attachment_status` = 'UPLOADING' "
                f"  AND `attachment_updated_at` < NOW() - INTERVAL {minutes} MINUTE"
            )
            affected = cur.rowcount
        conn.commit()
        return affected
    except pymysql.MySQLError:
        conn.rollback()
        raise
    finally:
        conn.close()


def set_attachment_guid(
    notice_id: int,
    guid: str,
    url: str | None,
    local_path: str | None,
) -> None:
    """上传成功后立即记录 GUID，后续重试据此跳过重复上传。"""
    _update(
        "UPDATE `dispatch_notice` SET `attachment_guid` = %s, `attachment_url` = %s, "
        "  `attachment_local_path` = %s, `attachment_updated_at` = NOW() WHERE `id` = %s",
        (guid, url, local_path, int(notice_id)),
    )


def mark_attachment_done(notice_id: int) -> None:
    _update(
        "UPDATE `dispatch_notice` SET `attachment_status` = 'DONE', "
        "  `attachment_error` = NULL, `attachment_updated_at` = NOW() WHERE `id` = %s",
        (int(notice_id),),
    )


def mark_attachment_failed(
    notice_id: int,
    error_msg: str,
    retry_count: int,
    max_retry: int = 3,
) -> None:
    """附件失败只影响附件状态，卡片状态保持不变。"""
    status = "FAILED" if int(retry_count) >= max(1, int(max_retry)) else "PENDING"
    _update(
        "UPDATE `dispatch_notice` SET `attachment_status` = %s, "
        "  `attachment_retry_count` = %s, `attachment_error` = %s, "
        "  `attachment_updated_at` = NOW() WHERE `id` = %s",
        (status, int(retry_count), str(error_msg)[:512], int(notice_id)),
    )


def get_notice(notice_id: int) -> dict | None:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM `dispatch_notice` WHERE `id` = %s LIMIT 1", (int(notice_id),))
            return cur.fetchone()
    finally:
        conn.close()


def get_notice_by_record(record_id: str, conn=None, for_update: bool = False) -> dict | None:
    """同一通电话是否已经入过队，避免重复轮转销售。

    传入 conn 时复用调用方事务，不提交也不关闭。
    for_update=True 时用加锁读：在入库事务里先锁住该 record_id 的索引间隙，
    并发回调只能有一个走到轮转与入队。
    """
    record_id = (record_id or "").strip()
    if not record_id:
        return None
    own_conn = conn is None
    conn = conn or connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM `dispatch_notice` "
                "WHERE `trigger_record_id` = %s ORDER BY `id` LIMIT 1"
                + (" FOR UPDATE" if for_update else ""),
                (record_id,),
            )
            return cur.fetchone()
    finally:
        if own_conn:
            conn.close()


def cancel_notice(record_id: str, reason: str = "") -> str | None:
    """AI 否决派单时把通知置为 CANCELLED，返回撤销前的状态；无通知返回 None。

    撤销后基础通知不会被 claim_pending 再发送，分析卡片与附件也一并停发。
    """
    record_id = (record_id or "").strip()
    if not record_id:
        return None
    conn = connect()
    try:
        conn.begin()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT `id`, `status` FROM `dispatch_notice` "
                "WHERE `trigger_record_id` = %s ORDER BY `id` LIMIT 1 FOR UPDATE",
                (record_id,),
            )
            row = cur.fetchone()
            if not row:
                conn.commit()
                return None
            cur.execute(
                "UPDATE `dispatch_notice` "
                "SET `status` = 'CANCELLED', `error_msg` = %s, "
                "    `analysis_status` = CASE WHEN `analysis_status` IN ('PENDING', 'SENDING') "
                "                             THEN NULL ELSE `analysis_status` END, "
                "    `attachment_status` = CASE WHEN `attachment_status` IN ('PENDING', 'UPLOADING', 'FAILED') "
                "                               THEN 'SKIPPED' ELSE `attachment_status` END, "
                "    `updated_at` = NOW() "
                "WHERE `id` = %s",
                (str(reason)[:512] or None, int(row["id"])),
            )
        conn.commit()
        return str(row.get("status") or "")
    except pymysql.MySQLError:
        conn.rollback()
        raise
    finally:
        conn.close()


def enqueue_ai_notice(record: dict, channel: str = "feishu") -> int | None:
    """供应商未触发但 AI 判为高意向时补派单，trigger_source 记为 AI。"""
    record_id = str(record.get("record_id") or "").strip()
    subject_key = str(record.get("subject_key") or "").strip()
    if not record_id or not subject_key:
        log.warning("通话 %s 缺少主体业务键，无法补派单", record_id)
        return None
    if get_notice_by_record(record_id):
        return None
    channel, _ = _channel_column(channel)
    assignee = next_assignee(channel)
    if not assignee:
        log.warning("销售名单为空，通话 %s 无法补派单（channel=%s）", record_id, channel)
        return None

    notice = {
        "subject_key": subject_key,
        "subject_name": record.get("customer_name") or profile_service.get_subject_name(subject_key),
        "trigger_record_id": record_id,
        "trigger_phone": record.get("customer_phone"),
        "assignee_open_id": assignee["user_id"],
        "assignee_name": assignee.get("name"),
        "channel": channel,
        "trigger_source": "AI",
        "notice_date": date.today(),
    }
    return enqueue_notice(notice)


def _update(sql: str, params: tuple) -> int:
    """执行单条 UPDATE，返回受影响行数（0 表示状态前置条件不满足）。"""
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            affected = cur.rowcount
        conn.commit()
        return int(affected or 0)
    except pymysql.MySQLError:
        conn.rollback()
        raise
    finally:
        conn.close()
