"""企业微信智能机器人通道（文本对话 + 流式输出 + 身份解析 + 任务卡片）。

长连接模式下，收到 aibot_msg_callback 后用同一帧的 req_id 回复；
流式回复通过同一个 stream_id 反复推送，最后以 finish=True 收尾。
发送人 ID 先经 wecom_api.resolve_userid 解析成明文 userid，
会话标识（thread_id）直接取解析结果，按工号隔离记忆。

卡片能力（阶段 4A）：收 template_card_event 后 5 秒内把原卡更新成
同类型「已收到」卡，再把动作交给 flow；创建任务暂不支持。
飞书 / 钉钉通道保持独立，互不影响。
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import AsyncIterator

from aibot import WSClient, generate_req_id

from app.channels import reset_current_message, set_current_message
from app.channels.base import Channel, IncomingMessage, MessageHandler
from app.clients import wecom_api
from app.core import forms

log = logging.getLogger("wecom")

STREAM_INTERVAL_SECONDS = 0.6
MAX_SEEN_IDS = 500
_SEEN_TTL_SECONDS = 600.0
# 卡片回调的 5 秒窗口，留 1 秒余量
CARD_ACK_TIMEOUT = 4.0


def _frame_body(frame: dict) -> dict:
    body = frame.get("body")
    return body if isinstance(body, dict) else {}


def _sender_userid(body: dict) -> str:
    sender = body.get("from")
    if isinstance(sender, dict):
        # 部分场景平台把加密 ID 放在 open_userid 字段，逐个兜底
        for key in ("userid", "user_id", "open_userid"):
            value = str(sender.get(key) or "").strip()
            if value:
                return value
    return ""


# 卡片按钮/提交键格式：action|token|extra；只放行本期真正用到的动作
_ALLOWED_CARD_ACTIONS = frozenset({
    "task_status_query",
    "task_status_pick",
    "task_status_page",
    "task_status_filter",
    "task_status_back",
    "task_status_refresh",
    "task_start_step1",
    "task_start_confirm",
    "task_pause_step1",
    "task_pause_confirm",
    "task_form_refresh",
    "task_form_cancel",
})
ACK_ACTION = "ack_noop"


def _card_payload(frame: dict) -> dict:
    """卡片事件数据在 body.event.template_card_event（真机确认）。"""
    event = _frame_body(frame).get("event")
    if not isinstance(event, dict):
        return {}
    inner = event.get("template_card_event")
    return inner if isinstance(inner, dict) else event


def _selected_items(payload: dict) -> dict[str, list[str]]:
    """selected_items.selected_item[].option_ids.option_id → {问题: [选项]}。"""
    selected = payload.get("selected_items")
    if not isinstance(selected, dict):
        return {}
    rows = selected.get("selected_item")
    if isinstance(rows, dict):
        rows = [rows]
    result: dict[str, list[str]] = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        key = str(row.get("question_key") or "").strip()
        ids = row.get("option_ids")
        if isinstance(ids, dict):
            ids = ids.get("option_id")
        if isinstance(ids, str):
            ids = [ids]
        if key:
            result[key] = [str(item) for item in ids or []]
    return result


def _parse_action_key(event_key: str) -> tuple[str, str, str]:
    parts = [part.strip() for part in str(event_key or "").split("|")]
    action = parts[0] if parts else ""
    token = parts[1] if len(parts) > 1 else ""
    extra = parts[2] if len(parts) > 2 else ""
    return action, token, extra


def _single(ids: list[str]):
    """单选组返回标量，多选组保留列表，对齐 flow 的取参方式。"""
    return ids[0] if len(ids) == 1 else ids


def _build_action_payload(
    action: str, token: str, extra: str, selected: dict[str, list[str]]
) -> tuple[dict, dict]:
    """把企微的选择结果翻译成 flow 需要的 (value, form_value)。"""
    value: dict = {"token": token}
    form_value: dict = {}

    if action == "task_status_query":
        for key in ("status_filter", "order_type", "days"):
            if key in selected:
                form_value[key] = _single(selected[key])
    elif action in ("task_start_step1", "task_pause_step1"):
        if "robot_call_job_id_select" in selected:
            form_value["robot_call_job_id_select"] = _single(
                selected["robot_call_job_id_select"]
            )
    elif action == "task_status_pick":
        ids = selected.get("job_pick") or []
        if ids:
            value["job_id"] = ids[0]
    elif action == "task_status_page":
        value["page"] = extra or "1"
    elif action == "task_form_refresh":
        value["kind"] = extra or "start"
    elif action == "task_status_back":
        value["to"] = extra or "list"

    return value, form_value


class WecomChannel(Channel):
    name = "wecom"
    # 本期已支持状态查询 / 启动 / 暂停卡片（创建任务暂不支持）
    supports_cards = True

    def __init__(self) -> None:
        self._client: WSClient | None = None
        self._handler: MessageHandler | None = None
        self._seen: dict[str, float] = {}
        self._loop: asyncio.AbstractEventLoop | None = None
        self._form_handler = None
        self._tasks: set[asyncio.Task] = set()
        self._notify_task: asyncio.Task | None = None

    def set_form_handler(self, handler) -> None:
        """注入卡片动作处理器（router 绑定 flow）。"""
        self._form_handler = handler

    def _chat_id(self, message: IncomingMessage) -> str:
        return message.conversation_id or message.user_id

    # ------------------------------------------------------------------ 启动

    async def start(self, on_message: MessageHandler) -> None:
        self._handler = on_message
        self._loop = asyncio.get_running_loop()
        client = wecom_api.build_ws_client()
        self._client = client

        client.on("authenticated", lambda: log.info("企微长连接认证成功"))
        client.on("disconnected", lambda reason: log.warning("企微长连接断开：%s", reason))
        client.on("error", lambda exc: log.error("企微长连接异常：%s", exc))
        client.on("message", self._on_message_frame)
        client.on("event.template_card_event", self._on_card_event)

        await client.connect()
        log.info("企微长连接已启动，等待消息")

        # 企微通知只能由持有长连接的进程发送，worker 内嵌在这里
        from app.services import wecom_notify

        self._notify_task = asyncio.create_task(wecom_notify.run_worker(self))
        await asyncio.Event().wait()

    # ------------------------------------------------------------------ 收消息

    async def _on_message_frame(self, frame: dict) -> None:
        try:
            body = _frame_body(frame)
            msgtype = str(body.get("msgtype") or "")
            msgid = str(
                body.get("msgid") or (frame.get("headers") or {}).get("req_id") or ""
            )
            if msgid and self._is_duplicate(msgid):
                log.info("重复消息已忽略 msgid=%s", msgid)
                return

            user_id = await self._resolve_user(_sender_userid(body))
            if not user_id:
                log.warning("企微消息缺少发送人，已忽略 frame=%s", str(frame)[:300])
                return

            # 首次对话落库：机器人维度 ID（wot...）是派单寻址的唯一可靠来源
            await self._remember_user(_sender_userid(body), user_id)

            text, prompt = self._extract_text(body, msgtype)
            if prompt:
                await self._reply_prompt(frame, prompt, user_id)
                return
            if not text:
                return

            message = IncomingMessage(
                channel=self.name,
                message_id=msgid,
                user_id=user_id,
                # 单聊下 chatid 未必等于 userid，直接收敛到解析后的身份，
                # 保证 router 的 thread_id 就是（转明文后的）userid
                conversation_id=user_id,
                text=text,
                raw=frame,
                reply_handle=frame,
            )
            if self._handler is not None:
                token = set_current_message(message)
                try:
                    await self._handler(message)
                finally:
                    reset_current_message(token)
        except Exception:  # noqa: BLE001
            log.exception("处理企微消息失败")

    @staticmethod
    def _extract_text(body: dict, msgtype: str) -> tuple[str, str]:
        """返回 (文本, 提示语)；提示语非空表示该消息不进入 Agent。"""
        if msgtype == "text":
            return str((body.get("text") or {}).get("content") or "").strip(), ""
        if msgtype == "voice":
            # 企微智能机器人已在 voice.content 中给出转写文本
            content = str((body.get("voice") or {}).get("content") or "").strip()
            if content:
                return content, ""
            return "", "没有识别到语音内容，请重发或改用文字。"
        if msgtype in ("image", "file", "video", "mixed"):
            return "", "暂不支持图片/文件消息，请发送文字。"
        if not msgtype:
            return "", ""
        return "", "暂不支持该类型消息，请发送文字。"

    async def _reply_prompt(self, frame: dict, text: str, user_id: str) -> None:
        """用同一帧回一条提示；失败时降级为主动推送。"""
        client = self._client
        if client is None:
            return
        try:
            await client.reply_stream(frame, generate_req_id("stream"), text, True)
            return
        except Exception:  # noqa: BLE001
            log.exception("企微提示回复失败，尝试主动推送")

        if not user_id:
            return
        try:
            await self.send_text_to_chat(user_id, text)
        except Exception:  # noqa: BLE001
            log.exception("企微主动推送提示也失败")

    @staticmethod
    async def _resolve_user(raw_user: str) -> str:
        """解析发送人身份；任何异常都退回原始 ID，保证消息不丢。"""
        if not raw_user:
            return ""
        try:
            return await asyncio.to_thread(wecom_api.resolve_userid, raw_user)
        except Exception:  # noqa: BLE001
            log.exception("解析企微身份失败，使用原始 ID user=%s", raw_user)
            return raw_user

    @staticmethod
    async def _remember_user(raw_user: str, resolved: str) -> None:
        """采集「机器人维度 ID ↔ 明文工号」；落库失败只告警，不影响聊天。"""
        raw_user = str(raw_user or "").strip()
        if not raw_user:
            return
        plain = str(resolved or "").strip()
        # 未配置自建应用时 resolved 就是原始 ID，此时不当作明文工号
        userid = plain if plain and plain != raw_user else ""
        try:
            from app.repositories import wecom_user_repo

            await asyncio.to_thread(wecom_user_repo.remember, raw_user, userid)
        except Exception:  # noqa: BLE001
            log.warning("企微成员落库失败 raw=%s（不影响聊天）", raw_user, exc_info=True)

    def _is_duplicate(self, msgid: str) -> bool:
        now = time.monotonic()
        for key, ts in list(self._seen.items()):
            if now - ts > _SEEN_TTL_SECONDS:
                self._seen.pop(key, None)
        if msgid in self._seen:
            return True
        self._seen[msgid] = now
        if len(self._seen) > MAX_SEEN_IDS:
            oldest = min(self._seen, key=self._seen.get)
            self._seen.pop(oldest, None)
        return False

    # ------------------------------------------------------------------ 卡片回调

    async def _on_card_event(self, frame: dict) -> None:
        try:
            body = _frame_body(frame)
            payload = _card_payload(frame)
            msgid = str(
                body.get("msgid") or (frame.get("headers") or {}).get("req_id") or ""
            )
            if msgid and self._is_duplicate(f"card:{msgid}"):
                log.info("重复卡片回调已忽略 msgid=%s", msgid)
                return

            card_type = str(payload.get("card_type") or "")
            task_id = str(payload.get("task_id") or "")
            event_key = str(payload.get("event_key") or "")
            selected = _selected_items(payload)
            log.info(
                "企微卡片回调 card_type=%s task_id=%s event_key=%s selected=%s",
                card_type or "-",
                task_id or "-",
                event_key or "-",
                json.dumps(selected, ensure_ascii=False),
            )

            action, token, extra = _parse_action_key(event_key)
            if not action:
                log.warning("卡片回调缺少 event_key，已忽略 task_id=%s", task_id)
                return

            # 1) 5 秒窗口内先回声；失败不影响后续业务
            if card_type and task_id:
                ack_desc = "已取消" if action == "task_form_cancel" else "正在处理，请稍候…"
                await self._ack_card(frame, card_type, task_id, ack_desc)

            if action == ACK_ACTION:
                return
            if action not in _ALLOWED_CARD_ACTIONS:
                log.warning("未放行的卡片动作：%s", action)
                return

            operator = await self._resolve_user(_sender_userid(body))
            if not operator:
                log.warning("卡片回调缺少操作人，已忽略 task_id=%s", task_id)
                return

            if action == "task_form_cancel":
                forms.pop_for(token, operator)
                log.info("任务卡片已取消 token=%s operator=%s", token, operator)
                return
            if not token:
                log.warning("卡片回调缺少 token，已忽略 action=%s", action)
                return

            value, form_value = _build_action_payload(action, token, extra, selected)
            handler = self._form_handler
            if handler is None:
                log.warning("企微卡片处理器未注入，忽略 action=%s", action)
                return

            # 2) 业务放后台执行，不占用 5 秒窗口
            task = asyncio.create_task(
                handler(action, value, form_value, operator, operator, msgid)
            )
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
        except Exception:  # noqa: BLE001
            log.exception("处理企微卡片回调失败")

    async def _ack_card(
        self, frame: dict, card_type: str, task_id: str, desc: str = "正在处理，请稍候…"
    ) -> None:
        """把被点的卡更新成同类型「已收到」，避免 5 秒窗口超时。"""
        client = self._client
        if client is None:
            return
        from app.cards import aicc_task_cards_wecom as cards

        try:
            card = cards.build_action_ack(card_type, desc)
            card["task_id"] = task_id
            await asyncio.wait_for(
                client.update_template_card(frame, card), timeout=CARD_ACK_TIMEOUT
            )
        except asyncio.TimeoutError:
            log.warning("企微卡片回声超时（>%.0f 秒），继续处理业务", CARD_ACK_TIMEOUT)
        except Exception:  # noqa: BLE001
            log.warning("企微卡片回声失败（不影响业务）", exc_info=True)

    # ------------------------------------------------------------------ 回复

    async def reply_text(self, message: IncomingMessage, text: str) -> None:
        frame = message.reply_handle
        client = self._client
        if not isinstance(frame, dict) or client is None:
            await self.send_text_to_chat(message.conversation_id, text)
            return
        await client.reply_stream(
            frame,
            generate_req_id("stream"),
            text or "（没有生成内容）",
            True,
        )

    async def reply_stream(
        self, message: IncomingMessage, chunks: AsyncIterator[str]
    ) -> str:
        answer = ""
        frame = message.reply_handle
        client = self._client

        # 通道尚未就绪时退化为收集后主动推送
        if not isinstance(frame, dict) or client is None:
            async for delta in chunks:
                answer += delta
            if answer:
                await self.send_text_to_chat(message.conversation_id, answer)
            return answer

        stream_id = generate_req_id("stream")
        last_push = 0.0
        pushed = False
        try:
            async for delta in chunks:
                answer += delta
                now = time.monotonic()
                # 首包立刻发，避免超过企微 5 秒首响窗口；之后节流推送
                if not pushed or now - last_push >= STREAM_INTERVAL_SECONDS:
                    await client.reply_stream(frame, stream_id, answer, False)
                    pushed = True
                    last_push = now
        except Exception:  # noqa: BLE001
            log.exception("企微流式回复中断")

        if not answer:
            return ""

        try:
            await client.reply_stream(frame, stream_id, answer, True)
        except Exception:  # noqa: BLE001
            log.exception("企微流式回复收尾失败，降级为普通消息")
            await self.send_text_to_chat(message.conversation_id, answer)
        return answer

    async def send_typing(self, message: IncomingMessage, on: bool = True) -> None:
        """企微智能机器人没有 typing 接口，保持无操作。"""
        return None

    async def send_text_to_chat(self, chat_id: str, text: str) -> None:
        """按会话 ID 主动推送 Markdown 文本；平台报错一律抛异常交给上层重试。"""
        if self._client is None:
            raise RuntimeError("企微通道尚未启动")
        if not chat_id:
            raise RuntimeError("企微发送失败：缺少 chat_id")
        ack = await self._client.send_message(
            chat_id,
            {"msgtype": "markdown", "markdown": {"content": text or "（空消息）"}},
        )
        errcode = ack.get("errcode") if isinstance(ack, dict) else None
        if errcode not in (0, None):
            raise RuntimeError(
                f"企微发送消息失败：errcode={errcode} errmsg={ack.get('errmsg') or ''}"
            )

    async def send_card_to_chat(self, chat_id: str, card: dict) -> None:
        """按会话 ID 主动发送模板卡片（企微 template_card）。"""
        if self._client is None:
            raise RuntimeError("企微通道尚未启动")
        if not chat_id:
            raise RuntimeError("企微发送卡片失败：缺少 chat_id")
        if not isinstance(card, dict) or not card.get("card_type"):
            raise ValueError("企微模板卡片缺少 card_type")

        payload = {"msgtype": "template_card", "template_card": card}
        items = card.get("horizontal_content_list") or []
        # 卡片参数问题只有平台侧能判定，出错时日志必须带上完整报文才能定位
        log.info(
            "企微发送卡片 card_type=%s task_id=%s items=%d payload=%s",
            card.get("card_type"),
            card.get("task_id"),
            len(items),
            json.dumps(payload, ensure_ascii=False),
        )
        try:
            ack = await self._client.send_message(chat_id, payload)
        except Exception as exc:  # noqa: BLE001
            log.error(
                "企微发送卡片异常 card_type=%s items=%d err=%s payload=%s",
                card.get("card_type"),
                len(items),
                exc,
                json.dumps(payload, ensure_ascii=False),
            )
            raise
        errcode = ack.get("errcode") if isinstance(ack, dict) else None
        if errcode not in (0, None):
            log.error(
                "企微发送卡片被拒 card_type=%s items=%d ack=%s payload=%s",
                card.get("card_type"),
                len(items),
                json.dumps(ack, ensure_ascii=False, default=str),
                json.dumps(payload, ensure_ascii=False),
            )
            raise RuntimeError(
                f"企微发送卡片失败：errcode={errcode} errmsg={ack.get('errmsg') or ''}"
            )
        log.info(
            "企微卡片回执 card_type=%s ack=%s",
            card.get("card_type"),
            json.dumps(ack, ensure_ascii=False, default=str)
            if isinstance(ack, dict)
            else ack,
        )
