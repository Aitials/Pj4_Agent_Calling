"""通道无关的消息处理与启动调度。"""

from __future__ import annotations

import asyncio
import logging
from functools import partial
from logging.handlers import RotatingFileHandler

from app.agents.base_agent import BaseAgent
from app.channels.base import Channel, IncomingMessage
from app.core.config import STATE_DIR, Settings
from app.repositories import memory
from app.services import llm_usage_service

log = logging.getLogger("router")

_AGENT: BaseAgent | None = None
_LOCKS: dict[str, asyncio.Lock] = {}


def setup_logging(channel: str = "") -> None:
    """配置根日志：终端 + 按渠道分文件，文件轮转避免无限增长。"""
    log_dir = STATE_DIR / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    safe_channel = "".join(
        ch for ch in str(channel or "unknown").lower()
        if ch.isalnum() or ch in ("-", "_")
    ) or "unknown"
    handlers = [
        logging.StreamHandler(),
        RotatingFileHandler(
            log_dir / f"channel_{safe_channel}.log",
            maxBytes=5 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        ),
    ]
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        handlers=handlers,
    )
    # httpx 每次请求都会打 INFO，长连接下过于嘈杂
    logging.getLogger("httpx").setLevel(logging.WARNING)


async def init_agent(channel: str = "") -> BaseAgent:
    """初始化 Agent：连 PG checkpoint 连接池，全进程复用一个实例。

    channel 决定可用工具集：仅飞书可用的工具不会暴露给其他渠道。
    """
    global _AGENT
    if _AGENT is None:
        checkpointer = await memory.init_memory()
        _AGENT = BaseAgent(Settings.load(), checkpointer=checkpointer, channel=channel)
    return _AGENT


def _lock_for(conversation_id: str) -> asyncio.Lock:
    """同一会话串行处理，避免同一 thread 并发写 checkpoint 互相覆盖。"""
    lock = _LOCKS.get(conversation_id)
    if lock is None:
        lock = asyncio.Lock()
        _LOCKS[conversation_id] = lock
    return lock


async def handle_message(channel: Channel, message: IncomingMessage) -> None:
    """把一条入站消息交给 Agent，并交回通道回复。

    短期记忆由 LangGraph checkpointer 负责：
    1. thread_id = 会话标识，历史状态自动从 PG 加载
    2. Agent 只接收本轮 user 消息
    3. 回复完成后无需手工写库

    创建/启动任务的参数由卡片收集，Agent 只负责发卡。
    """
    conv_id = message.conversation_id or message.user_id
    log.info("收到 [%s] conversation=%s user=%s: %s",
             channel.name, conv_id, message.user_id, message.text[:200])

    agent = _AGENT
    if agent is None:
        log.error("Agent 未初始化，丢弃消息 conversation=%s", conv_id)
        return

    async with _lock_for(conv_id):
        exceeded, quota_message = llm_usage_service.chat_quota_exceeded()
        if exceeded:
            log.warning(
                "Token 额度不足，拒绝聊天 channel=%s conversation=%s",
                channel.name,
                conv_id,
            )
            try:
                await channel.reply_text(message, quota_message)
            except Exception:  # noqa: BLE001
                log.exception("发送额度不足提示失败")
            return

        try:
            await channel.send_typing(message, True)

            answer = await channel.reply_stream(
                message,
                agent.astream(text=message.text, thread_id=conv_id),
            )
            log.info("回复完成 conversation=%s 长度=%d", conv_id, len(answer or ""))

        except Exception:  # noqa: BLE001
            log.exception("处理消息失败")
            try:
                await channel.reply_text(message, "抱歉，处理失败了，请稍后再试。")
            except Exception:  # noqa: BLE001
                log.exception("发送失败提示也失败")
        finally:
            try:
                await channel.send_typing(message, False)
            except Exception:  # noqa: BLE001
                log.debug("关闭 typing 状态失败", exc_info=True)


async def handle_task_card_action(
    channel: Channel,
    action: str,
    value: dict,
    form_value: dict,
    operator: str,
    chat_id: str,
    message_id: str,
) -> None:
    """飞书任务卡片回调：转交给流程编排层。"""
    from app.flows import aicc_task_flow

    await aicc_task_flow.handle_action(
        channel, action, value, form_value, operator, chat_id, message_id
    )


def create_channel(name: str) -> Channel:
    if name == "feishu":
        from app.channels.feishu import FeishuChannel

        channel: Channel = FeishuChannel()
    elif name == "wecom":
        from app.channels.wecom import WecomChannel

        channel = WecomChannel()
    elif name == "dingtalk":
        from app.channels.dingtalk import DingtalkChannel

        channel = DingtalkChannel()
    else:
        raise SystemExit(f"未知通道：{name}（当前支持 feishu / wecom / dingtalk）")

    from app.channels import register_channel

    register_channel(channel)
    return channel


async def run_channel(name: str) -> None:
    global _AGENT
    channel = create_channel(name)

    # 按通道绑定卡片构造模块：流程层只认 app.cards.cards 代理
    from app.cards import configure_cards

    if channel.name == "dingtalk":
        from app.cards import aicc_task_cards_dingtalk as card_module
    elif channel.name == "wecom":
        from app.cards import aicc_task_cards_wecom as card_module
    else:
        from app.cards import aicc_task_cards as card_module
    configure_cards(card_module)

    await init_agent(channel.name)
    setter = getattr(channel, "set_form_handler", None)
    if setter is not None:
        setter(partial(handle_task_card_action, channel))
    log.info("通道已启动：%s", channel.name)
    try:
        await channel.start(partial(handle_message, channel))
    finally:
        await memory.close_memory()
        _AGENT = None
