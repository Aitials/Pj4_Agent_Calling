"""回填号码级通话统计与主体/号码意向字段（可重复执行）。

用途：
    ingest / analysis 新增回写之前的历史数据，需要把
    customer_contact.call_times / last_call_at / last_call_status / ai_intent_level
    和 subject.last_intent_level / best_intent_level 补齐。

口径：
    - 通话统计（call_times / last_call_at / last_call_status）按 call_record 重算，
      重复执行不会累加。
    - 意向只取 agent_analysis（AI 结果）；没有分析结果的通话不猜测供应商等级。
    - last_intent_level 取最近一次通话的分析结果；best_intent_level 取历史最高，
      INVALID 不参与最高比较。

用法：
    python scripts/backfill_intent_writeback.py --dry-run
    python scripts/backfill_intent_writeback.py --limit 200
    python scripts/backfill_intent_writeback.py --subject <subject_key>
"""

from __future__ import annotations

import argparse
import logging
import pathlib
import sys

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.db.mysql import connect  # noqa: E402
from app.repositories import contact_repo  # noqa: E402

log = logging.getLogger("backfill_intent")

LEVEL_WEIGHT = {"INVALID": 1, "LOW": 2, "MEDIUM": 3, "HIGH": 4}
BATCH_SIZE = 200


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        handlers=[logging.StreamHandler()],
    )


def list_subjects(conn, subject_key: str, limit: int) -> list[str]:
    with conn.cursor() as cur:
        if subject_key:
            cur.execute(
                "SELECT `subject_key` FROM `subject` WHERE `subject_key` = %s",
                (subject_key,),
            )
        else:
            sql = "SELECT `subject_key` FROM `subject` ORDER BY `id`"
            params: tuple = ()
            if limit:
                sql += " LIMIT %s"
                params = (int(limit),)
            cur.execute(sql, params)
        return [str(row["subject_key"]) for row in cur.fetchall()]


def list_contacts(conn, subject_key: str) -> list[str]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT `phone` FROM `customer_contact` WHERE `subject_key` = %s",
            (subject_key,),
        )
        return [str(row["phone"]) for row in cur.fetchall()]


def list_ai_intents(conn, subject_key: str) -> list[dict]:
    """按通话时间升序返回该主体的 AI 意向序列。"""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT c.`customer_phone` AS `phone`, a.`intent_level` AS `level` "
            "FROM `agent_analysis` AS a "
            "JOIN `call_record` AS c ON c.`record_id` = a.`record_id` "
            "WHERE c.`subject_key` = %s "
            "ORDER BY c.`call_time` ASC, c.`id` ASC, a.`version` ASC",
            (subject_key,),
        )
        return list(cur.fetchall())


def compute_levels(rows: list[dict]) -> tuple[str | None, str | None]:
    """返回 (最近意向, 最高意向)；无有效数据时对应位置为 None。"""
    last: str | None = None
    best: str | None = None
    best_weight = 0
    for row in rows:
        level = str(row.get("level") or "").strip().upper()
        if level not in LEVEL_WEIGHT:
            continue
        last = level
        weight = LEVEL_WEIGHT[level]
        if level != "INVALID" and weight > best_weight:
            best, best_weight = level, weight
    return last, best


def backfill_subject(conn, subject_key: str, dry_run: bool) -> dict:
    contacts = list_contacts(conn, subject_key)
    rows = list_ai_intents(conn, subject_key)
    last, best = compute_levels(rows)

    phone_levels: dict[str, str] = {}
    for row in rows:
        level = str(row.get("level") or "").strip().upper()
        phone = str(row.get("phone") or "").strip()
        if phone and level in LEVEL_WEIGHT:
            phone_levels[phone] = level

    if dry_run:
        log.info(
            "[dry-run] subject=%s 联系人=%s 分析通话=%s last=%s best=%s 号码意向=%s",
            subject_key,
            len(contacts),
            len(rows),
            last or "-",
            best or "-",
            len(phone_levels),
        )
        return {"subject": 1, "contacts": 0, "intents": 0}

    if last or best:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE `subject` SET `last_intent_level` = %s, "
                "  `best_intent_level` = %s, `updated_at` = CURRENT_TIMESTAMP "
                "WHERE `subject_key` = %s",
                (last, best, subject_key),
            )
        conn.commit()

    refreshed = 0
    intents = 0
    for phone in contacts:
        try:
            contact_repo.refresh_number_stats(subject_key, phone)
            refreshed += 1
        except Exception as exc:  # noqa: BLE001
            log.warning("刷新号码统计失败 subject=%s phone=%s：%s", subject_key, phone, exc)
        level = phone_levels.get(phone)
        if level:
            try:
                contact_repo.set_ai_intent(phone, level, subject_key)
                intents += 1
            except Exception as exc:  # noqa: BLE001
                log.warning(
                    "回写号码意向失败 subject=%s phone=%s：%s", subject_key, phone, exc
                )
    return {"subject": 1, "contacts": refreshed, "intents": intents}


def main() -> int:
    parser = argparse.ArgumentParser(description="回填通话统计与意向字段")
    parser.add_argument("--subject", default="", help="只处理指定 subject_key")
    parser.add_argument("--limit", type=int, default=0, help="最多处理多少个主体，0 表示全部")
    parser.add_argument("--dry-run", action="store_true", help="只统计将要变更的数量")
    args = parser.parse_args()

    setup_logging()
    conn = connect()
    try:
        subjects = list_subjects(conn, args.subject.strip(), args.limit)
        log.info("待处理主体 %s 个（dry_run=%s）", len(subjects), args.dry_run)
        total = {"subject": 0, "contacts": 0, "intents": 0}
        for index, subject_key in enumerate(subjects, 1):
            result = backfill_subject(conn, subject_key, args.dry_run)
            for key, value in result.items():
                total[key] += value
            if index % BATCH_SIZE == 0:
                log.info("已处理 %s/%s", index, len(subjects))
        log.info(
            "完成：主体 %s，号码统计 %s，号码意向 %s",
            total["subject"],
            total["contacts"],
            total["intents"],
        )
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
