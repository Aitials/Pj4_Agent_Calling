"""call_record 数据访问层：回调幂等写入与查询。"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

import pymysql

from app.db.mysql import connect

log = logging.getLogger("aicc_callback.repo")

_COLUMNS = (
    "record_id",
    "subject_key",
    "subject_link_status",
    "subject_link_note",
    "subject_link_source",
    "customer_name",
    "customer_phone",
    "local_job_no",
    "provider_job_id",
    "bot_id",
    "bot_name",
    "call_time",
    "duration",
    "call_status",
    "status_raw",
    "supplier_level",
    "intent_level_tag_id",
    "intent_level_code",
    "hangup_by",
    "chat_round",
    "ring_duration",
    "analysis_basis",
    "customer_concern",
    "record_url",
    "record_expire_at",
    "asr_transcript",
    "first_message",
    "last_message",
    "properties",
    "dynamic_properties",
    "callback_data_type",
    "raw_json",
)

_JSON_COLUMNS = {"properties", "dynamic_properties", "raw_json"}

# 外部报文可能超长，按表结构长度截断，避免严格模式写入失败
_MAX_LENGTHS = {
    "record_id": 64,
    "subject_key": 36,
    "subject_link_status": 16,
    "subject_link_note": 255,
    "subject_link_source": 16,
    "customer_name": 128,
    "customer_phone": 32,
    "local_job_no": 32,
    "provider_job_id": 64,
    "bot_name": 128,
    "call_status": 24,
    "status_raw": 64,
    "supplier_level": 64,
    "hangup_by": 24,
    "analysis_basis": 512,
    "customer_concern": 512,
    "record_url": 512,
    "first_message": 256,
    "last_message": 256,
    "callback_data_type": 64,
}

_UPSERT_SQL = f"""
INSERT INTO `call_record` ({", ".join(f"`{c}`" for c in _COLUMNS)})
VALUES ({", ".join(["%s"] * len(_COLUMNS))})
ON DUPLICATE KEY UPDATE
  `subject_key` = COALESCE(VALUES(`subject_key`), `subject_key`),
  `subject_link_status` = VALUES(`subject_link_status`),
  `subject_link_note` = VALUES(`subject_link_note`),
  `subject_link_source` = VALUES(`subject_link_source`),
  `customer_name` = COALESCE(NULLIF(VALUES(`customer_name`), ''), `customer_name`),
  `customer_phone` = VALUES(`customer_phone`),
  `local_job_no` = COALESCE(NULLIF(VALUES(`local_job_no`), ''), `local_job_no`),
  `provider_job_id` = COALESCE(NULLIF(VALUES(`provider_job_id`), ''), `provider_job_id`),
  `bot_id` = COALESCE(VALUES(`bot_id`), `bot_id`),
  `bot_name` = COALESCE(NULLIF(VALUES(`bot_name`), ''), `bot_name`),
  `call_time` = VALUES(`call_time`),
  `duration` = VALUES(`duration`),
  `call_status` = VALUES(`call_status`),
  `status_raw` = COALESCE(NULLIF(VALUES(`status_raw`), ''), `status_raw`),
  `supplier_level` = COALESCE(NULLIF(VALUES(`supplier_level`), ''), `supplier_level`),
  `intent_level_tag_id` = COALESCE(VALUES(`intent_level_tag_id`), `intent_level_tag_id`),
  `intent_level_code` = COALESCE(VALUES(`intent_level_code`), `intent_level_code`),
  `hangup_by` = COALESCE(NULLIF(VALUES(`hangup_by`), ''), `hangup_by`),
  `chat_round` = COALESCE(VALUES(`chat_round`), `chat_round`),
  `ring_duration` = COALESCE(VALUES(`ring_duration`), `ring_duration`),
  `analysis_basis` = COALESCE(NULLIF(VALUES(`analysis_basis`), ''), `analysis_basis`),
  `customer_concern` = COALESCE(NULLIF(VALUES(`customer_concern`), ''), `customer_concern`),
  `record_url` = COALESCE(NULLIF(VALUES(`record_url`), ''), `record_url`),
  `record_expire_at` = COALESCE(VALUES(`record_expire_at`), `record_expire_at`),
  `asr_transcript` = COALESCE(NULLIF(VALUES(`asr_transcript`), ''), `asr_transcript`),
  `first_message` = COALESCE(NULLIF(VALUES(`first_message`), ''), `first_message`),
  `last_message` = COALESCE(NULLIF(VALUES(`last_message`), ''), `last_message`),
  `properties` = COALESCE(VALUES(`properties`), `properties`),
  `dynamic_properties` = COALESCE(VALUES(`dynamic_properties`), `dynamic_properties`),
  `callback_data_type` = VALUES(`callback_data_type`),
  `raw_json` = VALUES(`raw_json`),
  `synced_at` = CURRENT_TIMESTAMP
"""


def normalize_phone(phone: str) -> str:
    """去掉空格、横线与全角空格，便于号码精确匹配。"""
    from app.core.phone import normalize_phone as _normalize

    return _normalize(phone)


def find_subject_keys_by_phone(phone: str) -> list[str]:
    """按号码反查全部主体业务键，保持稳定顺序。

    0 个表示未关联；1 个可自动关联；多个必须进入待关联，禁止随机取第一条。
    """
    compact = normalize_phone(phone)
    if not compact:
        return []
    sql = (
        "SELECT DISTINCT `subject_key` FROM `customer_contact` "
        "WHERE `phone` = %s "
        "   OR REPLACE(REPLACE(REPLACE(`phone`, '-', ''), ' ', ''), '　', '') = %s "
        "ORDER BY `subject_key`"
    )
    conn = connect()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(sql, (phone, compact))
            return [
                str(row["subject_key"])
                for row in cur.fetchall()
                if row.get("subject_key")
            ]
    except pymysql.MySQLError as exc:
        log.warning("按号码反查主体失败：%s", exc)
        return []


def find_subject_key_by_phone(phone: str) -> str | None:
    """兼容旧调用：只返回第一个主体。

    新代码必须使用 find_subject_keys_by_phone，并在多个主体时进入待关联。
    """
    keys = find_subject_keys_by_phone(phone)
    return keys[0] if len(keys) == 1 else None


def list_subject_history(
    subject_key: str, exclude_record_id: str, limit: int = 5
) -> list[dict]:
    """查某主体最近的历史通话（不含指定记录）。"""
    key = str(subject_key or "").strip()
    if not key:
        return []
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT `record_id`, `call_time`, `call_status`, `supplier_level`, "
                "       `intent_level_tag_id`, `intent_level_code`, `last_message` "
                "FROM `call_record` "
                "WHERE `subject_key` = %s AND `record_id` <> %s "
                "ORDER BY `call_time` DESC LIMIT %s",
                (key, exclude_record_id, max(1, min(int(limit or 5), 10))),
            )
            return list(cur.fetchall())
    except pymysql.MySQLError as exc:
        log.warning("查询主体历史通话失败 subject=%s：%s", key, exc)
        return []
    finally:
        conn.close()


def list_subject_calls(subject_key: str, page: int = 1, size: int = 20) -> dict:
    """网页档案页：按主体分页查询历史通话概要（不含 ASR 正文）。"""
    key = str(subject_key or "").strip()
    page = max(1, int(page or 1))
    size = max(1, min(int(size or 20), 100))
    if not key:
        return {"items": [], "total": 0, "page": page, "size": size}

    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) AS total FROM `call_record` WHERE `subject_key` = %s",
                (key,),
            )
            row = cur.fetchone()
            total = int(row.get("total") or 0) if row else 0
            if total == 0:
                return {"items": [], "total": 0, "page": page, "size": size}

            cur.execute(
                "SELECT c.`record_id`, c.`customer_phone`, c.`call_time`, c.`duration`, "
                "       c.`call_status`, c.`status_raw`, c.`supplier_level`, "
                "       c.`intent_level_tag_id`, c.`intent_level_code`, c.`chat_round`, "
                "       c.`hangup_by`, c.`last_message`, c.`local_job_no`, "
                "       c.`record_expire_at`, "
                "       EXISTS("
                "         SELECT 1 FROM `agent_analysis` a WHERE a.`record_id` = c.`record_id`"
                "       ) AS `has_analysis` "
                "FROM `call_record` c "
                "WHERE c.`subject_key` = %s "
                "ORDER BY c.`call_time` DESC, c.`id` DESC LIMIT %s OFFSET %s",
                (key, size, (page - 1) * size),
            )
            items = list(cur.fetchall())
    except pymysql.MySQLError as exc:
        log.warning("查询主体通话列表失败 subject=%s：%s", key, exc)
        return {"items": [], "total": 0, "page": page, "size": size}
    finally:
        conn.close()

    for item in items:
        item["has_analysis"] = 1 if item.get("has_analysis") else 0
    return {"items": items, "total": total, "page": page, "size": size}


_SEARCH_COLUMNS = (
    "record_id",
    "customer_name",
    "customer_phone",
    "local_job_no",
    "provider_job_id",
    "bot_id",
    "bot_name",
    "call_time",
    "duration",
    "call_status",
    "status_raw",
    "supplier_level",
    "intent_level_tag_id",
    "intent_level_code",
    "hangup_by",
    "chat_round",
    "last_message",
    "subject_key",
    "subject_link_status",
)

_DETAIL_COLUMNS = (
    "record_id",
    "subject_key",
    "subject_link_status",
    "subject_link_note",
    "customer_name",
    "customer_phone",
    "local_job_no",
    "provider_job_id",
    "bot_id",
    "bot_name",
    "call_time",
    "duration",
    "call_status",
    "status_raw",
    "supplier_level",
    "intent_level_tag_id",
    "intent_level_code",
    "hangup_by",
    "chat_round",
    "ring_duration",
    "analysis_basis",
    "customer_concern",
    "record_url",
    "record_expire_at",
    "asr_transcript",
    "first_message",
    "last_message",
    "created_at",
)


def _escape_like(text: str) -> str:
    return (
        str(text or "")
        .replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
    )


def search_call_records(
    *,
    record_id: str = "",
    phone: str = "",
    customer_name: str = "",
    local_job_no: str = "",
    call_status: str = "",
    supplier_level: str = "",
    start_time: str = "",
    end_time: str = "",
    min_duration=None,
    max_duration=None,
    page: int = 1,
    size: int = 20,
) -> dict:
    """联系历史：按本地 call_record 分页查询，附带是否已有 AI 分析。"""
    page = max(1, int(page or 1))
    size = max(1, min(int(size or 20), 100))
    conditions: list[str] = []
    params: list = []

    if record_id:
        conditions.append("c.`record_id` = %s")
        params.append(str(record_id).strip())
    if phone:
        compact = normalize_phone(phone)
        conditions.append(
            "(c.`customer_phone` = %s OR "
            "REPLACE(REPLACE(REPLACE(c.`customer_phone`, '-', ''), ' ', ''), '　', '') = %s)"
        )
        params.extend([str(phone).strip(), compact or str(phone).strip()])
    if customer_name:
        conditions.append("c.`customer_name` LIKE %s")
        params.append(f"%{_escape_like(customer_name)}%")
    if local_job_no:
        conditions.append("c.`local_job_no` = %s")
        params.append(str(local_job_no).strip())
    if call_status:
        conditions.append("c.`call_status` = %s")
        params.append(str(call_status).strip())
    if supplier_level:
        conditions.append("c.`supplier_level` LIKE %s")
        params.append(f"%{_escape_like(supplier_level)}%")
    if start_time:
        conditions.append("c.`call_time` >= %s")
        params.append(str(start_time).strip())
    if end_time:
        conditions.append("c.`call_time` < DATE_ADD(%s, INTERVAL 1 DAY)")
        params.append(str(end_time).strip())
    if min_duration not in (None, ""):
        conditions.append("c.`duration` >= %s")
        params.append(max(0, int(min_duration)))
    if max_duration not in (None, ""):
        conditions.append("c.`duration` <= %s")
        params.append(max(0, int(max_duration)))

    where_sql = " WHERE " + " AND ".join(conditions) if conditions else ""

    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) AS total FROM `call_record` c{where_sql}", tuple(params))
            row = cur.fetchone()
            total = int(row.get("total") or 0) if row else 0
            if total == 0:
                return {"items": [], "total": 0, "page": page, "size": size}

            columns = ", ".join(f"c.`{name}`" for name in _SEARCH_COLUMNS)
            cur.execute(
                f"SELECT {columns}, "
                "  EXISTS("
                "    SELECT 1 FROM `agent_analysis` a WHERE a.`record_id` = c.`record_id`"
                "  ) AS `has_analysis` "
                f"FROM `call_record` c{where_sql} "
                "ORDER BY c.`call_time` DESC, c.`id` DESC LIMIT %s OFFSET %s",
                (*params, size, (page - 1) * size),
            )
            items = list(cur.fetchall())
    except pymysql.MySQLError as exc:
        log.warning("查询联系历史失败：%s", exc)
        return {"items": [], "total": 0, "page": page, "size": size}
    finally:
        conn.close()

    for item in items:
        item["has_analysis"] = 1 if item.get("has_analysis") else 0
    return {"items": items, "total": total, "page": page, "size": size}


def get_call_record_detail(record_id: str) -> dict | None:
    """按记录 ID 取联系历史详情（含转写，排除原始报文等大字段）。"""
    key = str(record_id or "").strip()
    if not key:
        return None
    columns = ", ".join(f"`{name}`" for name in _DETAIL_COLUMNS)
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT {columns} FROM `call_record` WHERE `record_id` = %s LIMIT 1",
                (key,),
            )
            return cur.fetchone()
    except pymysql.MySQLError as exc:
        log.warning("查询通话详情失败 record_id=%s：%s", key, exc)
        return None
    finally:
        conn.close()


def _serialize(column: str, value: Any) -> Any:
    if column in _JSON_COLUMNS:
        if value is None:
            return None
        return json.dumps(value, ensure_ascii=False, default=str)
    if column in ("call_time",) and isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if column in ("record_expire_at",) and hasattr(value, "isoformat"):
        return value.isoformat()
    limit = _MAX_LENGTHS.get(column)
    if limit and isinstance(value, str) and len(value) > limit:
        return value[:limit]
    return value


def upsert_call_record(row: dict, conn=None) -> None:
    """按 record_id 幂等写入；重复回调只更新，不新增。

    传入 conn 时复用调用方事务，不提交也不关闭，由调用方统一提交/回滚。
    """
    values = [_serialize(column, row.get(column)) for column in _COLUMNS]
    own_conn = conn is None
    conn = conn or connect()
    try:
        with conn.cursor() as cur:
            cur.execute(_UPSERT_SQL, values)
        # pymysql 的连接上下文只负责关闭，不自动提交，必须显式 commit
        if own_conn:
            conn.commit()
    except pymysql.MySQLError as exc:
        if own_conn:
            conn.rollback()
        log.error("写入 call_record 失败 record_id=%s：%s", row.get("record_id"), exc)
        raise
    finally:
        if own_conn:
            conn.close()


def get_call_record(record_id: str) -> dict | None:
    """按一知通话记录 ID 查询本地记录。"""
    conn = connect()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM `call_record` WHERE `record_id` = %s LIMIT 1",
                (str(record_id),),
            )
            return cur.fetchone()
    except pymysql.MySQLError as exc:
        log.warning("查询 call_record 失败 record_id=%s：%s", record_id, exc)
        return None


def count_call_records(record_id: str) -> int:
    """统计同一 record_id 的行数，用于验证回调幂等。"""
    conn = connect()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) AS total FROM `call_record` WHERE `record_id` = %s",
                (str(record_id),),
            )
            row = cur.fetchone()
            return int(row["total"]) if row else 0
    except pymysql.MySQLError as exc:
        log.warning("统计 call_record 失败 record_id=%s：%s", record_id, exc)
        return 0


def get_local_job_no_by_provider_job(provider_job_id: str | None) -> str | None:
    """按一知任务 ID 反查我方任务编号。"""
    provider_job_id = str(provider_job_id or "").strip()
    if not provider_job_id:
        return None
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT `local_job_no` FROM `outbound_job` "
                "WHERE `provider` = 'YIZHI' AND `provider_job_id` = %s LIMIT 1",
                (provider_job_id,),
            )
            row = cur.fetchone()
            return str(row["local_job_no"]) if row and row.get("local_job_no") else None
    except pymysql.MySQLError as exc:
        log.warning("反查 outbound_job 失败 provider_job_id=%s：%s", provider_job_id, exc)
        return None
    finally:
        conn.close()
