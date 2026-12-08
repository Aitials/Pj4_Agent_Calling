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
