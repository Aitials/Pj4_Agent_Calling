"""企微通知 worker：跑在 run_wecom 进程里，复用机器人长连接发送。

为什么内嵌：
    同一 BotID 只允许一条长连接，独立 notifier 自己连会把聊天进程踢下线。
    所以企微的通知队列只能由持有长连接的进程消费。

职责：
    1. 消费 `dispatch_notice` 中 channel='wecom' 的基础通知（建待办 + 发消息）；
    2. 消费同渠道的分析结果通知（写待办描述，或降级发摘要）；
    3. 消费 `wecom_notify_outbox` 的零散消息（撤回提醒等）。

与 notifier 的分工：
    `run_notifier.py` 必须排除 wecom（claim 时带 exclude_channel），
    否则会把企微通知领走却发不出去。
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from app.cards.high_intent_card import (
    build_wecom_analysis_summary,
    build_wecom_notice_text,
    build_wecom_todo_description,
    build_wecom_todo_subject,
)
from app.clients import wecom_todo
from app.core.textfmt import clip_bytes
from app.repositories import (
    analysis_repo,
    call_record_repo,
    customer_repo,
    dispatch_repo,
    wecom_user_repo,
)
from app.services import brief

log = logging.getLogger("wecom_notify")

BACKOFF_SECONDS = (10, 30, 60)
# 与应用消息保持一致：通知文案上限按字节截断
NOTICE_BYTES = 3500
SCAN_INTERVAL = 5.0


def _retry_at(retry_count: int, max_retry: int) -> datetime | None:
    if retry_count >= max(1, int(max_retry)):
        return None
    offset = BACKOFF_SECONDS[min(retry_count - 1, len(BACKOFF_SECONDS) - 1)]
    return datetime.now() + timedelta(seconds=offset)


async def _load_record(notice: dict) -> dict:
    record = await asyncio.to_thread(
        call_record_repo.get_call_record, str(notice.get("trigger_record_id") or "")
    )
    if not record:
        raise RuntimeError(f"通话记录 {notice.get('trigger_record_id')} 不存在")
    return {
        **record,
        "subject_name": notice.get("subject_name"),
        "trigger_phone": notice.get("trigger_phone"),
    }


async def _create_todo(view: dict, notice: dict, open_user_id: str) -> str:
    return await asyncio.to_thread(
        wecom_todo.create,
        build_wecom_todo_subject(view),
        build_wecom_todo_description(view, notice),
        [open_user_id],
    )


async def send_one(channel, notice: dict, max_retry: int) -> bool:
    """基础通知：建待办（失败降级）→ 发机器人私聊消息。"""
    notice_id = int(notice["id"])
    open_user_id = str(notice.get("assignee_open_id") or "").strip()
    todo_id = str(notice.get("todo_id") or "").strip()
    todo_error = ""

    try:
        if not open_user_id:
            raise RuntimeError("企微通知缺少销售 ID（assignee_open_id）")

        view = await _load_record(notice)

        if not todo_id:
            try:
                todo_id = await _create_todo(view, notice, open_user_id)
            except Exception as exc:  # noqa: BLE001
                todo_error = f"todo_failed: {exc}"
                log.warning("企微待办创建失败，降级只发通知 notice=%s：%s", notice_id, exc)
                todo_id = ""

        text = clip_bytes(
            build_wecom_notice_text(view, notice, todo_created=bool(todo_id)),
            NOTICE_BYTES,
        )
        await channel.send_text_to_chat(open_user_id, text)
        await asyncio.to_thread(
            dispatch_repo.mark_sent, notice_id, None, None, todo_id or None
        )
        # 企微没有飞书任务附件，统一置 SKIPPED，避免附件 worker 空转
        await asyncio.to_thread(
            dispatch_repo.mark_attachment_skipped, notice_id, "企微渠道无任务附件"
        )
        if todo_error:
            await asyncio.to_thread(dispatch_repo.set_notice_error, notice_id, todo_error)
        log.info(
            "企微通知已发送 notice=%s record=%s assignee=%s todo=%s",
            notice_id,
            notice.get("trigger_record_id"),
            notice.get("assignee_name") or open_user_id,
            todo_id or "-",
        )
        return True
    except Exception as exc:  # noqa: BLE001
        retry_count = int(notice.get("retry_count") or 0) + 1
        try:
            await asyncio.to_thread(
                dispatch_repo.mark_failed,
                notice_id,
                str(exc),
                retry_count,
                _retry_at(retry_count, max_retry),
                None,
                todo_id or None,
            )
        except Exception:  # noqa: BLE001
            log.exception("标记企微通知失败时又失败 notice=%s", notice_id)
        log.warning("企微通知失败 notice=%s retry=%s：%s", notice_id, retry_count, exc)
        return False


async def send_analysis(channel, notice: dict, max_retry: int) -> bool:
    """分析结果：有待办写进描述，否则补发一条摘要。"""
    notice_id = int(notice["id"])
    open_user_id = str(notice.get("assignee_open_id") or "").strip()
    todo_id = str(notice.get("todo_id") or "").strip()

    try:
        if not open_user_id:
            raise RuntimeError("企微分析缺少销售 ID")

        view = await _load_record(notice)
        analysis = await asyncio.to_thread(
            analysis_repo.get_current, str(notice.get("trigger_record_id") or "")
        )
        if not analysis:
            raise RuntimeError("通话暂无分析结果")

        profile = await asyncio.to_thread(
            customer_repo.get_profile, str(view.get("subject_key") or "")
        )
        plain = await asyncio.to_thread(brief.build_plain_text, view, analysis, profile)
        block = build_wecom_analysis_summary(view, analysis, notice)

        if todo_id:
            description = build_wecom_todo_description(view, notice)
            if plain:
                description = f"{description}\n\n{plain}"
            try:
                await asyncio.to_thread(
                    wecom_todo.update,
                    todo_id,
                    description=description,
                    followers=[open_user_id],
                )
                await asyncio.to_thread(dispatch_repo.mark_analysis_sent, notice_id)
                await asyncio.to_thread(
                    dispatch_repo.mark_attachment_skipped, notice_id, "企微以待办描述承载简报"
                )
                return True
            except Exception as exc:  # noqa: BLE001
                # 待办写不进就降级发摘要，不让分析结果丢失
                log.warning("企微分析写待办失败，降级发摘要 notice=%s：%s", notice_id, exc)

        await channel.send_text_to_chat(open_user_id, clip_bytes(block, NOTICE_BYTES))
        await asyncio.to_thread(dispatch_repo.mark_analysis_sent, notice_id)
        await asyncio.to_thread(
            dispatch_repo.mark_attachment_skipped, notice_id, "企微无待办，降级为摘要消息"
        )
        return True
    except Exception as exc:  # noqa: BLE001
        retry_count = int(notice.get("analysis_retry_count") or 0) + 1
        try:
            await asyncio.to_thread(
                dispatch_repo.mark_analysis_failed,
                notice_id,
                str(exc),
                retry_count,
                max_retry,
            )
        except Exception:  # noqa: BLE001
            log.exception("标记企微分析失败时又失败 notice=%s", notice_id)
        log.warning("企微分析失败 notice=%s retry=%s：%s", notice_id, retry_count, exc)
        return False


async def _send_outbox(channel, row: dict, max_retry: int) -> None:
    outbox_id = int(row["id"])
    target = str(row.get("open_user_id") or "")
    try:
        await channel.send_text_to_chat(target, str(row.get("content") or ""))
        await asyncio.to_thread(wecom_user_repo.mark_outbox_sent, outbox_id)
        log.info("企微零散通知已发送 id=%s target=%s", outbox_id, target)
    except Exception as exc:  # noqa: BLE001
        retry_count = int(row.get("retry_count") or 0) + 1
        await asyncio.to_thread(
            wecom_user_repo.mark_outbox_failed,
            outbox_id,
            str(exc),
            retry_count,
            retry_count < max_retry,
        )
        log.warning("企微零散通知失败 id=%s retry=%s：%s", outbox_id, retry_count, exc)


async def run_worker(channel, interval: float = SCAN_INTERVAL, max_retry: int = 3) -> None:
    """常驻循环：消费企微通知、分析结果与零散消息。"""
    log.info("企微通知 worker 已启动（interval=%.0fs）", interval)
    reclaimed = await asyncio.to_thread(wecom_user_repo.reclaim_outbox)
    if reclaimed:
        log.info("回收企微零散通知 SENDING %s 条", reclaimed)

    while True:
        try:
            notices = await asyncio.to_thread(dispatch_repo.claim_pending, 20, "wecom")
            for notice in notices:
                await send_one(channel, notice, max_retry)

            analysis = await asyncio.to_thread(
                dispatch_repo.claim_analysis_pending, 20, max_retry, "wecom"
            )
            for notice in analysis:
                await send_analysis(channel, notice, max_retry)

            rows = await asyncio.to_thread(wecom_user_repo.claim_outbox, 20)
            for row in rows:
                await _send_outbox(channel, row, max_retry)
        except asyncio.CancelledError:
            log.info("企微通知 worker 已停止")
            raise
        except Exception:  # noqa: BLE001
            log.exception("企微通知 worker 本轮异常，稍后重试")
        await asyncio.sleep(max(1.0, float(interval)))
