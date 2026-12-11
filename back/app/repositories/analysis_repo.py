"""agent_analysis（客户分析结果）数据访问：版本化写入与查询。"""

from __future__ import annotations

import json
import logging
from typing import Any

import pymysql

from app.db.mysql import connect

log = logging.getLogger("analysis_repo")

_JSON_FIELDS = (
    "customer_needs",
    "concerns",
    "objections",
    "intent_evidence",
    "value_points",
    "objection_handling",
    "raw_json",
)


def save_analysis(
    *,
    lead_brief_id: int | None,
    record_id: str,
    subject_key: str,
    customer_phone: str,
    intent_level: str,
    reason: str = "",
    quote: str = "",
    demand: str = "",
    budget: str = "",
    objection: str = "",
    blocked: int = 0,
    block_reason: str = "",
    suggestion: str = "",
    best_follow_at: str = "",
    supplier_level: str = "",
    level_consistent: int | None = None,
    customer_needs: list[str] | None = None,
    concerns: list[str] | None = None,
    objections: list[str] | None = None,
    intent_evidence: list[str] | None = None,
    opening: str = "",
    value_points: list[str] | None = None,
    objection_handling: list[str] | None = None,
    next_action: str = "",
    model: str = "",
    raw_json: dict | None = None,
) -> int:
    """写入一条分析结果，自动分配 version，返回 analysis_id。

    同一 record_id 重新分析会追加新版本，不覆盖历史结果。
    """
    conn = connect()
    try:
        conn.begin()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COALESCE(MAX(`version`), 0) + 1 AS next_version "
                "FROM `agent_analysis` WHERE `record_id` = %s",
                (str(record_id),),
            )
            version = int((cur.fetchone() or {}).get("next_version") or 1)

            columns = [
                "lead_brief_id",
                "version",
                "record_id",
                "subject_key",
                "customer_phone",
                "intent_level",
                "reason",
                "quote",
                "demand",
                "budget",
                "objection",
                "blocked",
                "block_reason",
                "suggestion",
                "best_follow_at",
                "supplier_level",
                "level_consistent",
                "customer_needs",
                "concerns",
                "objections",
                "intent_evidence",
                "opening",
                "value_points",
                "objection_handling",
                "next_action",
                "model",
                "raw_json",
            ]
            values: list[Any] = [
                lead_brief_id,
                version,
                str(record_id),
                subject_key,
                customer_phone,
                intent_level,
                _text(reason, 512),
                _text(quote, 512),
                _text(demand, 512),
                _text(budget, 128),
                _text(objection, 512),
                int(blocked or 0),
                _text(block_reason, 64),
                _text(suggestion, 512),
                _text(best_follow_at, 64),
                _text(supplier_level, 16),
                level_consistent,
                _json(customer_needs),
                _json(concerns),
                _json(objections),
                _json(intent_evidence),
                opening or None,
                _json(value_points),
                _json(objection_handling),
                next_action or None,
                model or None,
                _json(raw_json),
            ]
            placeholders = ", ".join(["%s"] * len(columns))
            cur.execute(
                "INSERT INTO `agent_analysis` "
                f"({', '.join(f'`{c}`' for c in columns)}) VALUES ({placeholders})",
                values,
            )
            analysis_id = cur.lastrowid
        conn.commit()
        return int(analysis_id)
    except pymysql.MySQLError:
        conn.rollback()
        raise
    finally:
        conn.close()


def set_level_consistent(analysis_id: int, consistent: int | None) -> None:
    """回写与供应商标签的一致性：0 不一致 / 1 一致 / None 无法比较。"""
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE `agent_analysis` SET `level_consistent` = %s WHERE `id` = %s",
                (consistent, int(analysis_id)),
            )
        conn.commit()
    except pymysql.MySQLError:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_current(record_id: str) -> dict | None:
    """取该通话的最新版本分析结果。"""
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM `agent_analysis` WHERE `record_id` = %s "
                "ORDER BY `version` DESC LIMIT 1",
                (str(record_id),),
            )
            return cur.fetchone()
    finally:
        conn.close()


def get_by_id(analysis_id: int) -> dict | None:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM `agent_analysis` WHERE `id` = %s LIMIT 1", (int(analysis_id),))
            return cur.fetchone()
    finally:
        conn.close()


def list_versions(record_id: str) -> list[dict]:
    """列出某通通话的全部分析版本，新版本在前。"""
    key = str(record_id or "").strip()
    if not key:
        return []
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT `version`, `analyzed_at` FROM `agent_analysis` "
                "WHERE `record_id` = %s ORDER BY `version` DESC",
                (key,),
            )
            return list(cur.fetchall())
    finally:
        conn.close()


def get_report(record_id: str, version: int | None = None) -> dict | None:
    """取某通通话的分析报告；不传版本时取最新，JSON 字段已反序列化。"""
    key = str(record_id or "").strip()
    if not key:
        return None
    conn = connect()
    try:
        with conn.cursor() as cur:
            if version:
                cur.execute(
                    "SELECT * FROM `agent_analysis` "
                    "WHERE `record_id` = %s AND `version` = %s LIMIT 1",
                    (key, int(version)),
                )
            else:
                cur.execute(
                    "SELECT * FROM `agent_analysis` WHERE `record_id` = %s "
                    "ORDER BY `version` DESC LIMIT 1",
                    (key,),
                )
            row = cur.fetchone()
    finally:
        conn.close()
    return _decode_json_fields(row) if row else None


_LIST_COLUMNS = (
    "id",
    "lead_brief_id",
    "version",
    "record_id",
    "subject_key",
    "customer_phone",
    "intent_level",
    "reason",
    "quote",
    "demand",
    "budget",
    "objection",
    "blocked",
    "block_reason",
    "suggestion",
    "best_follow_at",
    "supplier_level",
    "level_consistent",
    "customer_needs",
    "concerns",
    "objections",
    "intent_evidence",
    "opening",
    "value_points",
    "objection_handling",
    "next_action",
    "model",
    "analyzed_at",
)


def _decode_json_fields(row: dict) -> dict:
    for field in _JSON_FIELDS:
        value = row.get(field)
        if isinstance(value, (bytes, bytearray)):
            value = value.decode("utf-8")
        if isinstance(value, str):
            try:
                row[field] = json.loads(value)
            except ValueError:
                pass
    return row


def list_by_subject(
    subject_key: str, page: int = 1, size: int = 20, latest_only: bool = False
) -> dict:
    """网页档案页：按主体分页查询 AI 分析记录。"""
    key = str(subject_key or "").strip()
    page = max(1, int(page or 1))
    size = max(1, min(int(size or 20), 100))
    if not key:
        return {"items": [], "total": 0, "page": page, "size": size}

    latest_condition = (
        " AND a.`id` IN ("
        "  SELECT MAX(x.`id`) FROM `agent_analysis` x "
        "  WHERE x.`subject_key` = %s GROUP BY x.`record_id`"
        ")"
    )

    conn = connect()
    try:
        with conn.cursor() as cur:
            count_sql = "SELECT COUNT(*) AS total FROM `agent_analysis` a WHERE a.`subject_key` = %s"
            count_params: tuple = (key,)
            if latest_only:
                count_sql += latest_condition
                count_params = (key, key)
            cur.execute(count_sql, count_params)
            row = cur.fetchone()
            total = int(row.get("total") or 0) if row else 0
            if total == 0:
                return {"items": [], "total": 0, "page": page, "size": size}

            columns = ", ".join(f"a.`{name}`" for name in _LIST_COLUMNS)
            sql = (
                f"SELECT {columns}, c.`call_time` AS `call_time` "
                "FROM `agent_analysis` a "
                "LEFT JOIN `call_record` c ON c.`record_id` = a.`record_id` "
                "WHERE a.`subject_key` = %s"
            )
            params: tuple = (key,)
            if latest_only:
                sql += latest_condition
                params = (key, key)
            sql += " ORDER BY a.`analyzed_at` DESC, a.`id` DESC LIMIT %s OFFSET %s"
            cur.execute(sql, (*params, size, (page - 1) * size))
            items = [_decode_json_fields(item) for item in cur.fetchall()]
    except pymysql.MySQLError as exc:
        log.warning("查询主体分析记录失败 subject=%s：%s", key, exc)
        return {"items": [], "total": 0, "page": page, "size": size}
    finally:
        conn.close()

    return {"items": items, "total": total, "page": page, "size": size}


def _json(value: Any) -> str | None:
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False, default=str)


def _text(value: str, limit: int) -> str | None:
    text = str(value or "").strip()
    return text[:limit] if text else None
