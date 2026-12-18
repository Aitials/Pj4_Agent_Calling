"""统一入库服务：通话记录与高意向双任务在同一事务内落库。

轮询（run_sync / sync_call_records）与实时回调（app.callback.service）共用本模块，
保证「call_record + dispatch_notice + lead_brief」原子写入。
"""

from __future__ import annotations

import logging
from datetime import date

from app.core import blocklist
from app.core.config import CHANNEL
from app.db.mysql import connect
from app.repositories import (
    call_record_repo,
    contact_repo,
    dispatch_repo,
    lead_brief_repo,
)
from app.services import bot_analysis_service, intent, judge, profile_service, subject_link

log = logging.getLogger("ingest")


def persist_record(
    record: dict,
    *,
    notify: bool = True,
    with_profile: bool = True,
) -> dict:
    """写入单条通话记录；命中高意向且未被阻断时同时创建通知与分析任务。

    返回 {"saved": bool, "notice_id": int|None}。
    """
    record_id = str(record.get("record_id") or "")
    if not record_id or not record.get("customer_phone"):
        log.warning("跳过缺少 record_id / 号码的记录：%s", record_id or record)
        return {"saved": False, "notice_id": None}

    subject_key = record.get("subject_key")
    link_status, link_note = subject_link.status_for_record(record)
    trigger_source = "SUPPLIER"

    # 派单硬闸门：空号/拒接/黑名单/勿扰不通知销售，但通话记录仍要入库留档
    guard = blocklist.check_guard(record.get("customer_phone"), subject_key)
    block_reason = intent.check_block(record, guard)
    if guard.get("check_status") == blocklist.CHECK_ERROR:
        log.error(
            "通话 %s 黑名单检查失败，已禁止派单与分析：%s",
            record_id,
            guard.get("error"),
        )
    elif block_reason:
        log.info("通话 %s 命中阻断(%s)，跳过派单", record_id, block_reason)
    if link_status != subject_link.LINKED:
        log.info("通话 %s 主体状态 %s（%s），跳过派单与分析", record_id, link_status, link_note)

    bot_id = record.get("bot_id")
    bot_name = str(record.get("bot_name") or "")
    if not bot_id and record.get("provider_job_id"):
        resolved_id, resolved_name = bot_analysis_service.resolve_bot(
            record.get("provider_job_id")
        )
        bot_id = resolved_id
        if not bot_name:
            bot_name = resolved_name
    try:
        bot_id_num = int(bot_id) if bot_id not in (None, "") else None
    except (TypeError, ValueError):
        bot_id_num = None

    base_eligible = bool(
        record.get("asr_transcript")
        and not block_reason
        and link_status == subject_link.LINKED
        and subject_key
        and int(record.get("chat_round") or 0) > 0
    )
    enter_analysis = False
    analysis_reason = ""
    if base_eligible:
        enter_analysis, analysis_reason = bot_analysis_service.should_enter_analysis(
            record, bot_id=bot_id_num
        )
        if not enter_analysis:
            log.info(
                "通话 %s 未通过 AI 分析准入(%s)，跳过分析与派单",
                record_id,
                analysis_reason,
            )

    should_notify = False
    if notify and enter_analysis:
        should_notify, _rule = intent.evaluate(record)
        should_notify = bool(should_notify and subject_key)

    # 主体名称在事务外读取：它只读、且不属于本次入库要修改的行
    subject_name = profile_service.get_subject_name(subject_key) if should_notify else None

    conn = connect()
    payload = dict(record)
    payload["bot_id"] = bot_id_num
    payload["bot_name"] = bot_name or None
    payload["subject_link_status"] = link_status
    payload["subject_link_note"] = link_note
    payload["subject_link_source"] = "SYSTEM"
    notice_id: int | None = None
    assignee = None
    try:
        conn.begin()
        call_record_repo.upsert_call_record(payload, conn=conn)

        writeback_reason = intent.contact_block_reason(block_reason or "")
        if writeback_reason and subject_key:
            contact_repo.mark_blocked(
                record.get("customer_phone"),
                writeback_reason,
                subject_key,
                conn=conn,
            )

        if should_notify:
            # 判重与轮转必须在同一事务内：否则「游标已提交、入队失败」会让分配与记录不一致
            if dispatch_repo.get_notice_by_record(record_id, conn=conn, for_update=True):
                log.info("通话 %s 已存在通知记录，跳过派单", record_id)
            else:
                assignee = dispatch_repo.next_assignee(channel=CHANNEL, conn=conn)
                if not assignee:
                    log.warning(
                        "销售名单为空，通话 %s 无法派单（channel=%s）",
                        record_id,
                        CHANNEL,
                    )

        if assignee:
            notice = {
                "subject_key": subject_key,
                "subject_name": subject_name,
                "trigger_record_id": record_id,
                "trigger_phone": record.get("customer_phone"),
                "assignee_open_id": assignee["user_id"],
                "assignee_name": assignee.get("name"),
                "channel": CHANNEL,
                "trigger_source": trigger_source,
                "notice_date": date.today(),
            }
            notice_id = dispatch_repo.enqueue_notice(notice, conn=conn)

        # 只有满足硬门槛且通过 BOT 准入规则的通话才进分析队列
        if enter_analysis:
            lead_brief_repo.enqueue(
                record_id,
                subject_key,
                record.get("intent_level_code"),
                conn=conn,
            )
        conn.commit()
    except Exception:
        conn.rollback()
        log.exception("入库失败 record_id=%s", record_id)
        raise
    finally:
        conn.close()

    if with_profile and subject_key and link_status == subject_link.LINKED:
        try:
            profile_service.refresh_aggregates(subject_key)
        except Exception as exc:  # noqa: BLE001
            log.warning("刷新主体聚合失败 subject=%s：%s", subject_key, exc)

        # 号码级通话统计按 call_record 重算，重复投递不会翻倍
        try:
            contact_repo.refresh_number_stats(
                subject_key, record.get("customer_phone") or ""
            )
        except Exception as exc:  # noqa: BLE001
            log.warning(
                "刷新号码统计失败 subject=%s phone=%s：%s",
                subject_key,
                record.get("customer_phone"),
                exc,
            )

        # 供应商意向兜底：AI 分析完成后会用 AI 结果覆盖
        supplier_level = judge.supplier_local_level(record)
        if supplier_level:
            try:
                profile_service.record_intent(subject_key, supplier_level)
            except Exception as exc:  # noqa: BLE001
                log.warning("回写主体意向失败 subject=%s：%s", subject_key, exc)

    if notice_id:
        log.info(
            "高意向入库并派单 record=%s intent=%s/%s assignee=%s notice_id=%s",
            record_id,
            record.get("intent_level_tag_id"),
            record.get("intent_level_code"),
            assignee.get("name") or assignee.get("open_id") if assignee else "-",
            notice_id,
        )
    return {"saved": True, "notice_id": notice_id}


def persist_records(
    records: list[dict],
    *,
    notify: bool = True,
    with_profile: bool = True,
) -> list[dict]:
    """批量写入，返回每条记录的入库结果。"""
    results: list[dict] = []
    for record in records:
        results.append(
            persist_record(record, notify=notify, with_profile=with_profile)
        )
    return results
