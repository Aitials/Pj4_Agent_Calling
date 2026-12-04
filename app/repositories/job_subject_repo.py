"""一知任务与主体映射：用于回调无法携带 subject_key 时的本地兜底。"""

from __future__ import annotations

import logging

import pymysql

from app.db.mysql import connect

log = logging.getLogger("job_subject_repo")


def find_subject_key(provider_job_id: str | None, phone: str) -> str | None:
    job_id = str(provider_job_id or "").strip()
    phone = str(phone or "").strip()
    if not job_id or not phone:
        return None
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT `subject_key` FROM `job_subject_map` "
                "WHERE `provider_job_id` = %s AND `phone` = %s LIMIT 1",
                (job_id, phone),
            )
            row = cur.fetchone()
            return str(row["subject_key"]) if row and row.get("subject_key") else None
    except pymysql.MySQLError as exc:
        log.warning("查询任务主体映射失败 job=%s：%s", job_id, exc)
        return None
    finally:
        conn.close()


def remember(provider_job_id: str, phone: str, subject_key: str) -> None:
    """记录任务 + 号码到主体的映射，供后续回调解析。"""
    job_id = str(provider_job_id or "").strip()
    phone = str(phone or "").strip()
    key = str(subject_key or "").strip()
    if not job_id or not phone or not key:
        return
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO `job_subject_map` (`provider_job_id`,`phone`,`subject_key`) "
                "VALUES (%s,%s,%s) "
                "ON DUPLICATE KEY UPDATE `subject_key` = VALUES(`subject_key`)",
                (job_id, phone, key),
            )
        conn.commit()
    except pymysql.MySQLError as exc:
        conn.rollback()
        log.warning("写入任务主体映射失败 job=%s：%s", job_id, exc)
    finally:
        conn.close()
