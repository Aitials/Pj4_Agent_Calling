"""常驻通知发送器：扫 PENDING 队列 → 飞书任务 + 卡片 → 状态流转。

用法：
    python scripts/run_notifier.py --once
    python scripts/run_notifier.py --interval 5
    python scripts/run_notifier.py --resend --once
"""

from __future__ import annotations

import argparse
import hashlib
import logging
import pathlib
import sys
import time
from datetime import datetime, timedelta

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.cards.analysis_card import build_analysis_card  # noqa: E402
from app.cards.high_intent_card import (  # noqa: E402
    build_dingtalk_notice_text,
    build_dingtalk_todo_description,
    build_dingtalk_todo_subject,
    build_high_intent_card,
    build_task_description,
    build_task_summary,
    build_wecom_analysis_block,
    build_wecom_analysis_summary,
    build_wecom_notice_text,
    build_wecom_todo_description,
    build_wecom_todo_subject,
)
from app.clients import dingtalk_api, feishu_api, wecom_api, wecom_auth, wecom_todo  # noqa: E402
from app.core.config import CHANNEL  # noqa: E402
from app.core.textfmt import clip_bytes  # noqa: E402
from app.repositories import (  # noqa: E402
    analysis_repo,
    call_record_repo,
    customer_repo,
    dispatch_repo,
)
from app.services import brief  # noqa: E402

log = logging.getLogger("run_notifier")

BACKOFF_SECONDS = (10, 30, 60)


def setup_logging() -> None:
    log_dir = PROJECT_ROOT / "state" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(log_dir / "notify.log", encoding="utf-8"),
        ],
    )


def _dedup_key(record_id: str, open_id: str) -> str:
    digest = hashlib.sha1(f"{record_id}-{open_id}".encode("utf-8")).hexdigest()
    return f"notice-{digest}"


def send_one(notice: dict, max_retry: int) -> bool:
    notice_id = int(notice["id"])
    record_id = str(notice.get("trigger_record_id") or "")
    open_id = str(notice.get("assignee_open_id") or "")
    task_guid = notice.get("feishu_task_guid")
    dedup_key = _dedup_key(record_id, open_id)

    try:
        record = call_record_repo.get_call_record(record_id)
        if not record:
            raise RuntimeError(f"通话记录 {record_id} 不存在")

        # 企业名以通知队列为准，通话表不一定有
        view = {
            **record,
            "company_name": notice.get("company_name"),
            "trigger_phone": notice.get("trigger_phone"),
        }

        if not task_guid:
            task_guid = feishu_api.create_task(
                build_task_summary(view),
                [open_id],
                description=build_task_description(view),
                client_token=dedup_key,
            )
            dispatch_repo.set_task_guid(notice_id, task_guid)

        card = build_high_intent_card(view, notice, task_guid)
        result = feishu_api.send_card(open_id, card, dedup_key=dedup_key)
        dispatch_repo.mark_sent(notice_id, task_guid, result.get("message_id"))
        log.info(
            "通知已发送 notice=%s record=%s assignee=%s task=%s",
            notice_id,
            record_id,
            notice.get("assignee_name") or open_id,
            task_guid,
        )
        return True
    except Exception as exc:  # noqa: BLE001
        return _mark_failed_with_retry(notice, exc, max_retry, task_guid=task_guid)


def send_notice(notice: dict, max_retry: int) -> bool:
    """按通知自带的 channel 分发：切通道后旧队列仍走原渠道。"""
    channel = str(notice.get("channel") or "feishu").strip().lower()
    if channel == "dingtalk":
        return send_dingtalk_one(notice, max_retry)
    if channel == "wecom":
        return send_wecom_one(notice, max_retry)
    return send_one(notice, max_retry)


# 应用消息 markdown 上限 2048 字节，留余量
WECOM_NOTICE_BYTES = 1900


def send_wecom_one(notice: dict, max_retry: int) -> bool:
    """企微派单：建待办（写简报）→ 发应用消息；待办失败只降级，不拦通知。

    与钉钉的差异：钉钉待办失败会导致整条通知失败重试；企微按已确认的
    「通知必达、待办尽力」，待办失败仍把线索发到人，`error_msg` 留痕待补建。
    """
    notice_id = int(notice["id"])
    record_id = str(notice.get("trigger_record_id") or "")
    user_id = str(notice.get("assignee_open_id") or "")
    todo_id = str(notice.get("todo_id") or "")
    todo_error = ""

    try:
        if not user_id:
            raise RuntimeError("企微通知缺少销售工号（assignee_open_id）")
        record = call_record_repo.get_call_record(record_id)
        if not record:
            raise RuntimeError(f"通话记录 {record_id} 不存在")

        view = {
            **record,
            "company_name": notice.get("company_name"),
            "trigger_phone": notice.get("trigger_phone"),
        }

        if not todo_id:
            try:
                if not wecom_auth.ensure_authorized():
                    raise wecom_auth.WecomAuthError("CLI 未授权且自动重登失败")
                todo_id = wecom_todo.create(
                    build_wecom_todo_subject(view),
                    build_wecom_todo_description(view, notice),
                    [user_id],
                )
            except Exception as exc:  # noqa: BLE001
                todo_error = f"todo_failed: {exc}"
                log.warning(
                    "企微待办创建失败，降级只发通知 notice=%s：%s", notice_id, exc
                )
                todo_id = ""

        text = clip_bytes(
            build_wecom_notice_text(view, notice, todo_created=bool(todo_id)),
            WECOM_NOTICE_BYTES,
        )
        wecom_api.send_app_markdown(user_id, text)
        dispatch_repo.mark_sent(notice_id, None, None, todo_id=todo_id or None)
        if todo_error:
            dispatch_repo.set_notice_error(notice_id, todo_error)
        log.info(
            "企微通知已发送 notice=%s record=%s assignee=%s todo=%s",
            notice_id,
            record_id,
            notice.get("assignee_name") or user_id,
            todo_id or "-",
        )
        return True
    except Exception as exc:  # noqa: BLE001
        return _mark_failed_with_retry(
            notice, exc, max_retry, todo_id=todo_id or None
        )


def send_dingtalk_one(notice: dict, max_retry: int) -> bool:
    """钉钉派单：建待办 + 私聊 markdown；本期不处理附件。"""
    notice_id = int(notice["id"])
    record_id = str(notice.get("trigger_record_id") or "")
    user_id = str(notice.get("assignee_open_id") or "")
    todo_id = str(notice.get("todo_id") or "")

    try:
        if not user_id:
            raise RuntimeError("钉钉通知缺少销售 userId")
        record = call_record_repo.get_call_record(record_id)
        if not record:
            raise RuntimeError(f"通话记录 {record_id} 不存在")

        view = {
            **record,
            "company_name": notice.get("company_name"),
            "trigger_phone": notice.get("trigger_phone"),
        }

        if not todo_id:
            union = dingtalk_api.union_id(user_id)
            if not union:
                raise dingtalk_api.TodoError(
                    f"无法获取销售 {user_id} 的钉钉 unionId，请检查通讯录授权范围"
                )
            result = dingtalk_api.create_todo(
                union,
                build_dingtalk_todo_subject(view),
                description=build_dingtalk_todo_description(view, notice),
                source_id=f"notice-{notice_id}",
            )
            todo_id = str(result.get("id") or "")

        dingtalk_api.send_bot_message(
            [user_id], build_dingtalk_notice_text(view, notice), markdown=True
        )
        dispatch_repo.mark_sent(notice_id, None, None, todo_id=todo_id or None)
        log.info(
            "钉钉通知已发送 notice=%s record=%s assignee=%s todo=%s",
            notice_id,
            record_id,
            notice.get("assignee_name") or user_id,
            todo_id or "-",
        )
        return True
    except dingtalk_api.TodoQuotaExceeded as exc:
        # 当日 100 条上限：重试无意义，直接置 FAILED 等人工处理
        try:
            dispatch_repo.mark_failed(
                notice_id,
                str(exc),
                retry_count=max_retry,
                next_retry_at=None,
                todo_id=todo_id or None,
            )
        except Exception:  # noqa: BLE001
            log.exception("标记钉钉通知失败时又失败 notice=%s", notice_id)
        log.error("钉钉待办达到当日上限 notice=%s：%s", notice_id, exc)
        return False
    except Exception as exc:  # noqa: BLE001
        return _mark_failed_with_retry(
            notice, exc, max_retry, todo_id=todo_id or None
        )


def _mark_failed_with_retry(
    notice: dict,
    exc: Exception,
    max_retry: int,
    task_guid: str | None = None,
    todo_id: str | None = None,
) -> bool:
    """失败回写：未超限回到 PENDING 并按退避重试。"""
    notice_id = int(notice["id"])
    record_id = str(notice.get("trigger_record_id") or "")
    retry_count = int(notice.get("retry_count") or 0) + 1
    next_retry_at = None
    if retry_count < max_retry:
        delay = BACKOFF_SECONDS[min(retry_count - 1, len(BACKOFF_SECONDS) - 1)]
        next_retry_at = datetime.now() + timedelta(seconds=delay)
    try:
        dispatch_repo.mark_failed(
            notice_id,
            str(exc),
            retry_count=retry_count,
            next_retry_at=next_retry_at,
            task_guid=task_guid,
            todo_id=todo_id,
        )
    except Exception:  # noqa: BLE001
        log.exception("标记通知失败时又失败 notice=%s", notice_id)
    log.warning(
        "通知发送失败 notice=%s record=%s retry=%s next=%s：%s",
        notice_id,
        record_id,
        retry_count,
        next_retry_at,
        exc,
    )
    return False


def send_analysis_one(notice: dict, max_retry: int) -> bool:
    """发送分析结果通知：优先原地更新基础卡片，失败或消息不存在则补发。"""
    notice_id = int(notice["id"])
    record_id = str(notice.get("trigger_record_id") or "")
    if str(notice.get("channel") or "feishu").strip().lower() == "dingtalk":
        return _send_dingtalk_analysis(notice, max_retry)
    if str(notice.get("channel") or "feishu").strip().lower() == "wecom":
        return _send_wecom_analysis(notice, max_retry)
    try:
        record = call_record_repo.get_call_record(record_id)
        if not record:
            raise RuntimeError(f"通话记录 {record_id} 不存在")
        analysis = analysis_repo.get_current(record_id)
        if not analysis:
            raise RuntimeError(f"通话 {record_id} 暂无分析结果")

        view = {
            **record,
            "company_name": notice.get("company_name"),
            "trigger_phone": notice.get("trigger_phone"),
        }
        card = build_analysis_card(view, analysis, notice)

        message_id = notice.get("card_message_id")
        new_message_id = None
        if message_id:
            try:
                feishu_api.update_card(message_id, card)
            except Exception as exc:  # noqa: BLE001
                log.warning("原卡片更新失败，改为补发新卡片 notice=%s：%s", notice_id, exc)
                result = feishu_api.send_card(notice["assignee_open_id"], card)
                new_message_id = result.get("message_id")
        else:
            result = feishu_api.send_card(notice["assignee_open_id"], card)
            new_message_id = result.get("message_id")

        dispatch_repo.mark_analysis_sent(notice_id, new_message_id)
        if notice.get("feishu_task_guid"):
            dispatch_repo.mark_attachment_pending(notice_id)
        else:
            dispatch_repo.mark_attachment_skipped(notice_id, "未创建飞书任务，跳过附件")
        log.info(
            "分析结果已通知 notice=%s record=%s analysis=%s",
            notice_id,
            record_id,
            analysis.get("id"),
        )
        return True
    except Exception as exc:  # noqa: BLE001
        retry_count = int(notice.get("analysis_retry_count") or 0) + 1
        try:
            dispatch_repo.mark_analysis_failed(notice_id, str(exc), retry_count, max_retry)
        except Exception:  # noqa: BLE001
            log.exception("标记分析通知失败时又失败 notice=%s", notice_id)
        log.warning(
            "分析通知失败 notice=%s record=%s retry=%s：%s",
            notice_id,
            record_id,
            retry_count,
            exc,
        )
        return False


def _send_dingtalk_analysis(notice: dict, max_retry: int) -> bool:
    """钉钉分析：把纯文字客户简报异步写入待办简介，不再补发第二条消息。"""
    notice_id = int(notice["id"])
    record_id = str(notice.get("trigger_record_id") or "")
    user_id = str(notice.get("assignee_open_id") or "")
    todo_id = str(notice.get("todo_id") or "").strip()

    if not user_id or not todo_id:
        reason = (
            "钉钉分析无法写入：缺少销售 userId"
            if not user_id
            else "钉钉分析无法写入：待办 ID 缺失"
        )
        _fail_analysis_permanently(notice_id, reason, max_retry)
        return False

    try:
        record = call_record_repo.get_call_record(record_id)
        if not record:
            raise RuntimeError(f"通话记录 {record_id} 不存在")
        analysis = analysis_repo.get_current(record_id)
        if not analysis:
            raise RuntimeError(f"通话 {record_id} 暂无分析结果")

        view = {
            **record,
            "company_name": notice.get("company_name"),
            "trigger_phone": notice.get("trigger_phone"),
        }
        profile = customer_repo.get_profile(str(record.get("credit_code") or ""))
        description = _clip_description(
            f"{build_dingtalk_todo_description(view, notice)}\n\n"
            f"【AI 分析报告】\n"
            f"{brief.build_plain_text(record, analysis, profile)}"
        )

        union = dingtalk_api.union_id(user_id)
        if not union:
            raise dingtalk_api.TodoError(
                f"无法获取销售 {user_id} 的钉钉 unionId，请检查通讯录授权范围"
            )
        dingtalk_api.update_todo(union, todo_id, description=description)

        dispatch_repo.mark_analysis_sent(notice_id)
        dispatch_repo.mark_attachment_skipped(
            notice_id, "分析已写入待办简介，不生成附件"
        )
        log.info(
            "钉钉分析已写入待办 notice=%s record=%s todo=%s analysis=%s len=%s",
            notice_id,
            record_id,
            todo_id,
            analysis.get("id"),
            len(description),
        )
        return True
    except Exception as exc:  # noqa: BLE001
        retry_count = int(notice.get("analysis_retry_count") or 0) + 1
        try:
            dispatch_repo.mark_analysis_failed(
                notice_id,
                str(exc),
                retry_count=retry_count,
                max_retry=max_retry,
            )
        except Exception:  # noqa: BLE001
            log.exception("标记钉钉分析通知失败时又失败 notice=%s", notice_id)
        log.warning(
            "钉钉分析写入待办失败 notice=%s record=%s retry=%s：%s",
            notice_id,
            record_id,
            retry_count,
            exc,
        )
        return False


def _send_wecom_analysis(notice: dict, max_retry: int) -> bool:
    """企微分析：有待办就把简报写进描述，没待办就降级发一条摘要消息。

    与钉钉的区别：钉钉把简报写待办简介后不再发消息；企微在待办缺失时
    必须补一条摘要，否则销售拿不到分析结论。
    """
    notice_id = int(notice["id"])
    record_id = str(notice.get("trigger_record_id") or "")
    user_id = str(notice.get("assignee_open_id") or "")
    todo_id = str(notice.get("todo_id") or "").strip()

    if not user_id:
        _fail_analysis_permanently(
            notice_id, "企微分析无法写入：缺少销售工号", max_retry
        )
        return False

    try:
        record = call_record_repo.get_call_record(record_id)
        if not record:
            raise RuntimeError(f"通话记录 {record_id} 不存在")
        analysis = analysis_repo.get_current(record_id)
        if not analysis:
            raise RuntimeError(f"通话 {record_id} 暂无分析结果")

        view = {
            **record,
            "company_name": notice.get("company_name"),
            "trigger_phone": notice.get("trigger_phone"),
        }
        profile = customer_repo.get_profile(str(record.get("credit_code") or ""))
        plain = brief.build_plain_text(record, analysis, profile)

        if todo_id:
            block = build_wecom_analysis_block(plain)
            description = build_wecom_todo_description(view, notice)
            if block:
                description = f"{description}\n\n{block}"
            wecom_todo.update(todo_id, description=description, followers=[user_id])
            dispatch_repo.mark_analysis_sent(notice_id)
            dispatch_repo.mark_attachment_skipped(notice_id, "企微以待办描述承载简报")
            log.info(
                "企微分析已写入待办 notice=%s record=%s todo=%s 字节=%s",
                notice_id,
                record_id,
                todo_id,
                len(description.encode("utf-8")),
            )
            return True

        text = clip_bytes(
            build_wecom_analysis_summary(view, analysis, notice), WECOM_NOTICE_BYTES
        )
        wecom_api.send_app_markdown(user_id, text)
        dispatch_repo.mark_analysis_sent(notice_id)
        dispatch_repo.mark_attachment_skipped(notice_id, "无待办，降级为摘要消息")
        log.info("企微分析降级为摘要消息 notice=%s record=%s", notice_id, record_id)
        return True
    except Exception as exc:  # noqa: BLE001
        retry_count = int(notice.get("analysis_retry_count") or 0) + 1
        try:
            dispatch_repo.mark_analysis_failed(
                notice_id, str(exc), retry_count, max_retry
            )
        except Exception:  # noqa: BLE001
            log.exception("标记企微分析失败时又失败 notice=%s", notice_id)
        log.warning(
            "企微分析写入失败 notice=%s record=%s retry=%s：%s",
            notice_id,
            record_id,
            retry_count,
            exc,
        )
        return False


def _fail_analysis_permanently(notice_id: int, reason: str, max_retry: int) -> None:
    """不可重试的分析失败：直接置 FAILED 并告警，避免无意义重试。"""
    try:
        dispatch_repo.mark_analysis_failed(
            notice_id,
            reason,
            retry_count=max_retry,
            max_retry=max_retry,
        )
    except Exception:  # noqa: BLE001
        log.exception("标记钉钉分析永久失败时又失败 notice=%s", notice_id)
    log.error("钉钉分析永久失败 notice=%s：%s", notice_id, reason)


DESCRIPTION_LIMIT = 4096


def _clip_description(text: str, limit: int = DESCRIPTION_LIMIT) -> str:
    """按钉钉待办描述上限截断，优先保留前面的基础信息与分析结论。"""
    text = str(text or "")
    if len(text) <= limit:
        return text
    suffix = "\n\n（内容过长，已截断）"
    return text[: max(0, limit - len(suffix))] + suffix


def attach_brief_one(notice: dict, max_retry: int) -> bool:
    """生成简报 → 本地留档 → 上传附件 → 更新任务描述。

    附件失败只影响 attachment_status，不影响已发送的卡片。
    """
    notice_id = int(notice["id"])
    record_id = str(notice.get("trigger_record_id") or "")
    if str(notice.get("channel") or "feishu").strip().lower() == "dingtalk":
        dispatch_repo.mark_attachment_skipped(notice_id, "钉钉通道本期不支持附件")
        return True
    if str(notice.get("channel") or "feishu").strip().lower() == "wecom":
        dispatch_repo.mark_attachment_skipped(
            notice_id, "企微以待办描述承载简报，不上传附件"
        )
        return True
    task_guid = str(notice.get("feishu_task_guid") or "").strip()
    try:
        if not task_guid:
            raise RuntimeError("飞书任务不存在，无法上传附件")
        record = call_record_repo.get_call_record(record_id)
        if not record:
            raise RuntimeError(f"通话记录 {record_id} 不存在")
        analysis = analysis_repo.get_current(record_id)
        if not analysis:
            raise RuntimeError(f"通话 {record_id} 暂无分析结果")

        profile = customer_repo.get_profile(str(record.get("credit_code") or ""))
        content = brief.build_markdown(record, analysis, profile)
        paths = brief.save_local(
            record_id,
            int(analysis.get("version") or 1),
            content,
            brief.company_of(record, profile),
        )

        guid = notice.get("attachment_guid")
        if guid:
            log.info("附件已存在，跳过上传 notice=%s guid=%s", notice_id, guid)
        else:
            result = feishu_api.upload_task_attachment(
                task_guid, paths["filename"], content.encode("utf-8")
            )
            guid = result.get("guid")
            if not guid:
                raise RuntimeError("上传附件成功但缺少 GUID")
            dispatch_repo.set_attachment_guid(
                notice_id, guid, result.get("url"), paths["version_path"]
            )

        description = brief.build_task_description_with_attachment(
            record, paths["filename"]
        )
        feishu_api.update_task_description(task_guid, description)
        dispatch_repo.mark_attachment_done(notice_id)
        log.info(
            "简报附件完成 notice=%s record=%s guid=%s path=%s",
            notice_id,
            record_id,
            guid,
            paths["version_path"],
        )
        return True
    except Exception as exc:  # noqa: BLE001
        retry_count = int(notice.get("attachment_retry_count") or 0) + 1
        try:
            dispatch_repo.mark_attachment_failed(notice_id, str(exc), retry_count, max_retry)
        except Exception:  # noqa: BLE001
            log.exception("标记附件失败时又失败 notice=%s", notice_id)
        log.warning(
            "简报附件失败 notice=%s record=%s retry=%s：%s",
            notice_id,
            record_id,
            retry_count,
            exc,
        )
        return False


def check_assignees() -> None:
    """启动时打印各渠道可派人数；当前渠道为 0 时显式告警。"""
    for channel in ("feishu", "dingtalk", "wecom"):
        try:
            count = len(dispatch_repo.list_enabled_assignees(channel))
        except Exception as exc:  # noqa: BLE001
            log.warning("检查 %s 可派销售失败：%s", channel, exc)
            continue
        log.info("%s 可派销售 %s 人", channel, count)
        if channel == CHANNEL and count == 0:
            log.error(
                "当前 CHANNEL=%s 但没有可派销售，请先维护 sales_assignee", channel
            )


def main() -> int:
    parser = argparse.ArgumentParser(description="发送高意向通知队列")
    parser.add_argument("--interval", type=int, default=5, help="扫描间隔（秒）")
    parser.add_argument("--batch", type=int, default=20, help="每轮最多发送条数")
    parser.add_argument("--max-retry", type=int, default=3, help="最大尝试次数")
    parser.add_argument("--resend", action="store_true", help="把 FAILED 重置为 PENDING 后重发")
    parser.add_argument("--notice-id", type=int, default=0, help="只补跑指定通知的附件")
    parser.add_argument("--record-id", default="", help="只补跑指定通话的附件")
    parser.add_argument("--once", action="store_true", help="只跑一轮后退出")
    args = parser.parse_args()

    setup_logging()
    check_assignees()
    reclaimed = dispatch_repo.reclaim_sending()
    if reclaimed:
        log.info("回收 SENDING 超时记录 %s 条", reclaimed)
    reclaimed_analysis = dispatch_repo.reclaim_analysis_sending()
    if reclaimed_analysis:
        log.info("回收分析通知 SENDING 超时记录 %s 条", reclaimed_analysis)
    reclaimed_attachment = dispatch_repo.reclaim_attachment_uploading()
    if reclaimed_attachment:
        log.info("回收附件 UPLOADING 超时记录 %s 条", reclaimed_attachment)
    if args.resend:
        reset = dispatch_repo.reset_failed()
        log.info("重置 FAILED 记录 %s 条", reset)

    if args.notice_id or args.record_id:
        notice = (
            dispatch_repo.get_notice(args.notice_id)
            if args.notice_id
            else dispatch_repo.get_notice_by_record(args.record_id)
        )
        if not notice:
            log.error("未找到指定通知 notice_id=%s record_id=%s", args.notice_id, args.record_id)
            return 1
        dispatch_repo.mark_attachment_pending(notice["id"])
        notice = dispatch_repo.get_notice(notice["id"]) or notice
        attach_brief_one(notice, max(1, int(args.max_retry or 3)))
        return 0

    while True:
        notices = dispatch_repo.claim_pending(args.batch)
        if notices:
            log.info("本轮抢占 %s 条通知", len(notices))
        for notice in notices:
            send_notice(notice, max(1, int(args.max_retry or 3)))

        analysis_notices = dispatch_repo.claim_analysis_pending(
            args.batch, max(1, int(args.max_retry or 3))
        )
        if analysis_notices:
            log.info("本轮抢占 %s 条分析通知", len(analysis_notices))
        for notice in analysis_notices:
            send_analysis_one(notice, max(1, int(args.max_retry or 3)))

        attachment_notices = dispatch_repo.claim_attachment_pending(
            args.batch, max(1, int(args.max_retry or 3))
        )
        if attachment_notices:
            log.info("本轮抢占 %s 条附件任务", len(attachment_notices))
        for notice in attachment_notices:
            attach_brief_one(notice, max(1, int(args.max_retry or 3)))

        if args.once:
            break
        time.sleep(max(1, int(args.interval or 5)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
