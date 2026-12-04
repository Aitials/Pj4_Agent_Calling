"""一知任务与主体映射：用于回调无法携带 subject_key 时的本地兜底。

映射规则：同一 (provider_job_id, phone) 只允许一个主体。
- 相同主体重复写入 → 幂等；
- 不同主体写入 → 抛 JobSubjectConflict，禁止覆盖。
"""

from __future__ import annotations

import logging

import pymysql

from app.db.mysql import connect

log = logging.getLogger("job_subject_repo")

MAPPING_CREATED = "CREATED"
MAPPING_EXISTING = "EXISTING"


class JobSubjectConflict(RuntimeError):
    """同一任务同一号码被映射到不同主体。"""

    def __init__(
        self,
        provider_job_id: str,
        phone: str,
        existing_subject_key: str,
        incoming_subject_key: str,
    ) -> None:
        self.provider_job_id = provider_job_id
        self.phone = phone
        self.existing_subject_key = existing_subject_key
        self.incoming_subject_key = incoming_subject_key
        super().__init__(
            "任务主体映射冲突："
            f"provider_job_id={provider_job_id} phone={phone} "
            f"已映射={existing_subject_key} 新映射={incoming_subject_key}"
        )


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


def remember(provider_job_id: str, phone: str, subject_key: str) -> str:
    """记录任务 + 号码到主体的映射。

    返回 `CREATED` 或 `EXISTING`；已有映射且主体不同时抛 `JobSubjectConflict`。
    SQL 使用 ON DUPLICATE KEY UPDATE updated_at=updated_at，不修改 subject_key，
    从数据库层保证后写不会覆盖先写。
    """
    job_id = str(provider_job_id or "").strip()
    phone = str(phone or "").strip()
    key = str(subject_key or "").strip()
    if not job_id or not phone or not key:
        raise ValueError("provider_job_id / phone / subject_key 均不能为空")

    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO `job_subject_map` (`provider_job_id`,`phone`,`subject_key`) "
                "VALUES (%s,%s,%s) "
                "ON DUPLICATE KEY UPDATE `updated_at` = `updated_at`",
                (job_id, phone, key),
            )
            created = cur.rowcount == 1
            cur.execute(
                "SELECT `subject_key` FROM `job_subject_map` "
                "WHERE `provider_job_id` = %s AND `phone` = %s LIMIT 1",
                (job_id, phone),
            )
            row = cur.fetchone()
        conn.commit()
        existing = str(row["subject_key"]) if row and row.get("subject_key") else ""
        if existing != key:
            raise JobSubjectConflict(job_id, phone, existing, key)
        return MAPPING_CREATED if created else MAPPING_EXISTING
    except JobSubjectConflict:
        raise
    except pymysql.MySQLError:
        conn.rollback()
        raise
    finally:
        conn.close()
