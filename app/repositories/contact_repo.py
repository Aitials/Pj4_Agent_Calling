"""联系人公共数据访问：号码级动态禁拨回写与查询。"""

from __future__ import annotations

import pymysql

from app.db.mysql import connect


def mark_blocked(phone: str, reason: str, conn=None) -> int:
    """把阻断原因回写到号码表（已有原因时不覆盖），返回影响行数。"""
    phone = (phone or "").strip()
    if not phone or not reason:
        return 0
    sql = (
        "UPDATE `customer_contact` SET `block_reason` = %s "
        "WHERE `phone` = %s AND (`block_reason` IS NULL OR `block_reason` = '')"
    )
    own_conn = conn is None
    conn = conn or connect()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, (str(reason)[:32], phone))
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
