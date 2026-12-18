"""BOT 维度 AI 分析准入配置数据访问。"""

from __future__ import annotations

import json
import logging

import pymysql

from app.db.mysql import connect

log = logging.getLogger("bot_analysis_rule_repo")


def _normalize(row: dict) -> dict:
    raw_codes = row.get("allowed_intent_codes")
    if isinstance(raw_codes, str):
        try:
            raw_codes = json.loads(raw_codes)
        except (TypeError, ValueError):
            raw_codes = []
    codes: list[int] = []
    for value in raw_codes or []:
        try:
            code = int(value)
        except (TypeError, ValueError):
            continue
        if code not in codes:
            codes.append(code)
    return {
        "bot_id": int(row.get("bot_id") or 0),
        "bot_name": str(row.get("bot_name") or ""),
        "intent_level_tag_id": (
            int(row["intent_level_tag_id"])
            if row.get("intent_level_tag_id") is not None
            else None
        ),
        "allowed_intent_codes": codes,
        "min_duration_seconds": int(row.get("min_duration_seconds") or 0),
        "updated_at": row.get("updated_at"),
    }


def list_rules() -> dict[int, dict]:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT `bot_id`, `bot_name`, `intent_level_tag_id`, "
                "`allowed_intent_codes`, `min_duration_seconds`, `updated_at` "
                "FROM `bot_analysis_rule` ORDER BY `bot_id`"
            )
            rows = cur.fetchall()
        return {int(row["bot_id"]): _normalize(row) for row in rows}
    finally:
        conn.close()


def get_rule(bot_id: int | None) -> dict | None:
    if bot_id in (None, ""):
        return None
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT `bot_id`, `bot_name`, `intent_level_tag_id`, "
                "`allowed_intent_codes`, `min_duration_seconds`, `updated_at` "
                "FROM `bot_analysis_rule` WHERE `bot_id` = %s LIMIT 1",
                (int(bot_id),),
            )
            row = cur.fetchone()
        return _normalize(row) if row else None
    finally:
        conn.close()


def save_rule(
    bot_id: int,
    bot_name: str,
    intent_level_tag_id: int | None,
    allowed_intent_codes: list[int],
    min_duration_seconds: int,
) -> None:
    sql = """
    INSERT INTO `bot_analysis_rule`
      (`bot_id`, `bot_name`, `intent_level_tag_id`, `allowed_intent_codes`, `min_duration_seconds`)
    VALUES (%s, %s, %s, %s, %s)
    ON DUPLICATE KEY UPDATE
      `bot_name` = VALUES(`bot_name`),
      `intent_level_tag_id` = VALUES(`intent_level_tag_id`),
      `allowed_intent_codes` = VALUES(`allowed_intent_codes`),
      `min_duration_seconds` = VALUES(`min_duration_seconds`)
    """
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                sql,
                (
                    int(bot_id),
                    str(bot_name or "")[:128],
                    int(intent_level_tag_id) if intent_level_tag_id is not None else None,
                    json.dumps([int(code) for code in allowed_intent_codes]),
                    max(0, int(min_duration_seconds or 0)),
                ),
            )
        conn.commit()
    except pymysql.MySQLError as exc:
        conn.rollback()
        log.error("保存 BOT 分析规则失败 bot=%s：%s", bot_id, exc)
        raise
    finally:
        conn.close()


def delete_rule(bot_id: int) -> None:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM `bot_analysis_rule` WHERE `bot_id` = %s", (int(bot_id),))
        conn.commit()
    except pymysql.MySQLError as exc:
        conn.rollback()
        log.error("删除 BOT 分析规则失败 bot=%s：%s", bot_id, exc)
        raise
    finally:
        conn.close()
