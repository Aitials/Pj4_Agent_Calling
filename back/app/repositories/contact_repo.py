"""联系人公共数据访问：主体联系人级动态禁拨回写。

customer_contact.block_reason 属于“主体 + 号码”的联系人关系，不是号码全局状态。
回写必须同时指定 subject_key，禁止把某个主体的限制写到同号码的其他主体上。
"""

from __future__ import annotations

import logging

import pymysql

from app.db.mysql import connect

log = logging.getLogger("contact_repo")


def mark_blocked(
    phone: str, reason: str, subject_key: str, conn=None
) -> int:
    """把阻断原因回写到指定主体的联系人关系（已有原因时不覆盖）。

    返回影响行数；subject_key 缺失时返回 0，不修改任何行。
    """
    phone = (phone or "").strip()
    subject_key = (subject_key or "").strip()
    if not phone or not reason or not subject_key:
        log.warning(
            "联系人禁拨回写缺少 subject_key，已拒绝 phone=%s reason=%s",
            phone,
            reason,
        )
        return 0
    sql = (
        "UPDATE `customer_contact` SET `block_reason` = %s "
        "WHERE `subject_key` = %s AND `phone` = %s "
        "  AND (`block_reason` IS NULL OR `block_reason` = '')"
    )
    own_conn = conn is None
    conn = conn or connect()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, (str(reason)[:32], subject_key, phone))
            affected = cur.rowcount
        if own_conn:
            conn.commit()
        return int(affected)
    except pymysql.MySQLError:
        if own_conn:
            conn.rollback()
        raise
    finally:
        if own_conn:
            conn.close()


def refresh_number_stats(subject_key: str, phone: str) -> int:
    """按 call_record 重算该号码在指定主体下的通话统计（幂等）。

    使用重算而非累加：回调与轮询重复投递同一条通话时不会把次数翻倍。
    返回影响行数；主体或号码缺失、联系人关系不存在时返回 0。
    """
    subject_key = (subject_key or "").strip()
    phone = (phone or "").strip()
    if not subject_key or not phone:
        return 0
    sql = (
        "UPDATE `customer_contact` AS cc SET "
        "  cc.`call_times` = ("
        "    SELECT COUNT(*) FROM `call_record` AS c"
        "    WHERE c.`subject_key` = cc.`subject_key`"
        "      AND c.`customer_phone` = cc.`phone`"
        "  ), "
        "  cc.`last_call_at` = ("
        "    SELECT MAX(c.`call_time`) FROM `call_record` AS c"
        "    WHERE c.`subject_key` = cc.`subject_key`"
        "      AND c.`customer_phone` = cc.`phone`"
        "  ), "
        "  cc.`last_call_status` = ("
        "    SELECT c.`call_status` FROM `call_record` AS c"
        "    WHERE c.`subject_key` = cc.`subject_key`"
        "      AND c.`customer_phone` = cc.`phone`"
        "    ORDER BY c.`call_time` DESC, c.`id` DESC LIMIT 1"
        "  ) "
        "WHERE cc.`subject_key` = %s AND cc.`phone` = %s"
    )
    conn = connect()
    try:
        with conn.cursor() as cur:
            affected = cur.execute(sql, (subject_key, phone))
        conn.commit()
        return int(affected or 0)
    except pymysql.MySQLError:
        conn.rollback()
        raise
    finally:
        conn.close()


def set_ai_intent(phone: str, level: str, subject_key: str) -> int:
    """回写号码在该主体下的最近 AI 意向，返回影响行数。"""
    subject_key = (subject_key or "").strip()
    phone = (phone or "").strip()
    level = (level or "").strip().upper()
    if not subject_key or not phone or not level:
        return 0
    sql = (
        "UPDATE `customer_contact` SET `ai_intent_level` = %s, "
        "  `updated_at` = CURRENT_TIMESTAMP "
        "WHERE `subject_key` = %s AND `phone` = %s"
    )
    conn = connect()
    try:
        with conn.cursor() as cur:
            affected = cur.execute(sql, (level, subject_key, phone))
        conn.commit()
        return int(affected or 0)
    except pymysql.MySQLError:
        conn.rollback()
        raise
    finally:
        conn.close()
