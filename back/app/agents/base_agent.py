"""最小 Agent：LangChain create_agent + 工具层。

LLM 用 ChatOpenAI 兼容写法，换模型只改 .env；工具在 app.tools 登记后自动注入。
短期记忆由 checkpoint（PostgreSQL）负责：每轮只传本轮 user 消息，历史由图状态加载。
"""

from __future__ import annotations

import logging

from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware, ModelRequest
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, trim_messages
from langchain_core.messages.utils import count_tokens_approximately
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.errors import GraphRecursionError

from app.core.config import Settings, get_env
from app.core.think_filter import ThinkingFilter, strip_thinking
from app.services import llm_usage_service
from app.tools import ALL_TOOLS, tools_for

log = logging.getLogger("agent")

SYSTEM_PROMPT = (
    "你是一个简洁高效的助手，请用简体中文回答。"
    "按手机号或姓名查某个客户的档案时，调用 query_customer_profile 工具。"
    "问整体外呼情况、看板数据、接通率、在跑多少任务时，调用 query_aicc_dashboard 工具。"
    "问某个具体任务的运行状态、进度、意向分布时，调用 query_aicc_task_status；"
    "用户提到任务名或任务 ID，就把它作为 task_keyword 传入；没提到具体任务就留空，"
    "工具会先发筛选卡片。不要自己编造任务 ID、状态或进度数据。"
    "只有用户明确说“创建/新建外呼任务”时才调用 open_create_task_form；"
    "只有用户明确说“启动/开始跑某个任务”时才调用 open_start_task_form。"
    "数字、寒暄、追问、上下文不完整等含糊输入，一律不要调用这些工具，先用一句话反问确认。"
    "历史对话只用于理解指代和补充参数（例如“那就启动它”中的“它”指哪个任务），"
    "当前这句话决定用户此刻要做的动作；涉及创建/启动等真实操作时必须先发卡片让用户确认。"
    "用户明确说“启动任务/开始任务/暂停任务/查任务状态”时，必须实际调用对应工具把卡片发出去，"
    "不要只回一句话；在工具返回成功之前，不要声称卡片已发送。"
    "任务的参数由用户在卡片里填写，你只需要提示用户去填写/确认，"
    "不要声称任务已经创建或启动，也不要自己编造参数。"
    "不要编造客户信息，工具返回的是纯文本，直接转述或复述即可。"
    "如果工具提示客户不存在或数据库未就绪，如实告知用户对应原因。"
)

# 企微渠道暂不支持创建任务：只追加提示词，工具本身不注册
WECOM_PROMPT_SUFFIX = (
    "当前渠道暂不支持创建外呼任务：用户要求创建/新建任务时，不要调用任何创建工具，"
    "直接说明企业微信暂不支持创建任务，请改用飞书或钉钉办理；"
    "查询、启动、暂停任务仍可正常发卡片。"
)

# 上下文裁剪：只把最近 N 轮送给模型，再用 token 上限兜底，防止单轮超长
HISTORY_MAX_ROUNDS = max(1, int(get_env("HISTORY_MAX_ROUNDS", "10").strip() or 10))
HISTORY_MAX_TOKENS = max(500, int(get_env("HISTORY_MAX_TOKENS", "6000").strip() or 6000))
# 单轮最多执行步数：防止模型反复调工具刷屏（默认 25 太高）
AGENT_RECURSION_LIMIT = max(4, int(get_env("AGENT_RECURSION_LIMIT", "12").strip() or 12))


def _message_text(content) -> str:
    """兼容字符串与分段内容两种返回格式。"""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text") or ""))
            elif isinstance(item, str):
                parts.append(item)
        return "".join(parts)
    return str(content)


def _clean_message(message: AnyMessage) -> AnyMessage:
    """清洗历史里的思考段：老会话已经存下污染内容，送入模型前必须再洗一遍。"""
    if not isinstance(message, AIMessage):
        return message
    content = message.content
    if isinstance(content, str):
        cleaned = strip_thinking(content)
        if cleaned != content:
            return message.model_copy(update={"content": cleaned})
        return message
    if isinstance(content, list):
        blocks = []
        changed = False
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                text = str(block.get("text") or "")
                cleaned = strip_thinking(text)
                if cleaned != text:
                    block = {**block, "text": cleaned}
                    changed = True
            blocks.append(block)
        if changed:
            return message.model_copy(update={"content": blocks})
    return message


def _slice_recent_rounds(messages: list[AnyMessage], max_rounds: int) -> list[AnyMessage]:
    """从后往前保留最近 max_rounds 个用户轮次。

    必须以 HumanMessage 为边界，否则会把 AIMessage(tool_calls) 与
    ToolMessage 拆开，模型会报工具调用未配对。
    """
    human_positions = [
        idx for idx, msg in enumerate(messages) if isinstance(msg, HumanMessage)
    ]
    if len(human_positions) <= max_rounds:
        return messages
    return messages[human_positions[-max_rounds]:]


def trim_history_messages(messages: list[AnyMessage]) -> list[AnyMessage]:
    """先按轮数切，再用 token 上限兜底。"""
    recent = _slice_recent_rounds(messages, HISTORY_MAX_ROUNDS)
    trimmed = trim_messages(
        recent,
        max_tokens=HISTORY_MAX_TOKENS,
        token_counter=count_tokens_approximately,
        strategy="last",
        allow_partial=False,
        include_system=True,
        start_on="human",
    )
    if not trimmed:
        # 单条消息就超过 token 上限时，至少保留最后一条用户消息，避免空上下文
        for msg in reversed(recent):
            if isinstance(msg, HumanMessage):
                return [msg]
        return recent[-1:]
    return trimmed


class _TrimHistoryMiddleware(AgentMiddleware):
    """只裁剪送给模型的消息，checkpoint 里仍保留完整对话。

    同步与异步两套钩子都要实现：飞书通道走 awrap（astream_events），
    命令行 main.py 走 wrap（invoke）。
    """

    @staticmethod
    def _prepare(request: ModelRequest) -> ModelRequest:
        original = list(request.messages)
        cleaned = [_clean_message(msg) for msg in original]
        trimmed = trim_history_messages(cleaned)
        if len(trimmed) != len(original):
            log.info(
                "上下文裁剪：%d → %d 条（上限 %d 轮 / %d tokens）",
                len(original), len(trimmed), HISTORY_MAX_ROUNDS, HISTORY_MAX_TOKENS,
            )
        return request.override(messages=trimmed)

    def wrap_model_call(self, request: ModelRequest, handler):
        return handler(self._prepare(request))

    async def awrap_model_call(self, request: ModelRequest, handler):
        return await handler(self._prepare(request))


def _run_config(thread_id: str | None) -> dict:
    config: dict = {"recursion_limit": AGENT_RECURSION_LIMIT}
    if thread_id:
        config["configurable"] = {"thread_id": thread_id}
    return config


class BaseAgent:
    """通用 Agent，持有 LLM、工具集与（可选的）checkpointer。"""

    def __init__(
        self,
        settings: Settings,
        checkpointer: BaseCheckpointSaver | None = None,
        channel: str = "",
    ) -> None:
        self.settings = settings
        self.channel = (channel or "").strip().lower()
        # 只暴露当前渠道真正可用的工具：飞书专属工具不注入其他渠道
        self.tools = tools_for(self.channel) or ALL_TOOLS
        # ChatOpenAI 兼容写法：任何兼容 OpenAI 协议的服务只需换 base_url / model
        self.llm = ChatOpenAI(
            api_key=settings.llm_api_key,
            base_url=settings.llm_base_url,
            model=settings.llm_model,
            temperature=settings.llm_temperature,
            # 流式回复默认不带 usage，显式开启后才能在群聊/单聊里统计 token
            stream_usage=True,
        )
        self.agent = create_agent(
            self.llm,
            tools=self.tools,
            system_prompt=SYSTEM_PROMPT
            + (WECOM_PROMPT_SUFFIX if self.channel == "wecom" else ""),
            middleware=[_TrimHistoryMiddleware()],
            checkpointer=checkpointer,
        )

    def invoke(self, text: str, thread_id: str | None = None) -> str:
        """同步调用，返回最终文本结果。

        传 thread_id 时使用 checkpoint 中的历史；不传则为无记忆单轮。
        """
        collector, config = self._usage_config(text, thread_id)
        try:
            result = self.agent.invoke(
                {"messages": [{"role": "user", "content": text}]},
                config=config,
            )
            if isinstance(result, dict) and result.get("messages"):
                return strip_thinking(_message_text(result["messages"][-1].content))
            return str(result)
        finally:
            self._record_usage(collector, text, thread_id)

    async def astream(self, text: str, thread_id: str | None = None):
        """流式产出文本增量，供聊天通道做打字机效果。"""
        collector, config = self._usage_config(text, thread_id)
        thinking_filter = ThinkingFilter()
        try:
            async for event in self.agent.astream_events(
                {"messages": [{"role": "user", "content": text}]},
                config=config,
                version="v2",
            ):
                if event["event"] == "on_tool_start":
                    # 工具是否被调用只有这一层能看到；排查「卡片没发」时靠它定位
                    log.info(
                        "工具调用：%s args=%s",
                        event.get("name"),
                        (event.get("data") or {}).get("input"),
                    )
                    continue
                if event["event"] != "on_chat_model_stream":
                    continue
                content = event["data"]["chunk"].content
                if isinstance(content, str) and content:
                    cleaned = thinking_filter.feed(content)
                    if cleaned:
                        yield cleaned
        except GraphRecursionError:
            log.warning("达到递归上限 %d，已中止本轮", AGENT_RECURSION_LIMIT)
            yield "处理步骤过多，已中止本轮。请补充任务名或任务 ID 后再发我一次，我重新查。"
        finally:
            self._record_usage(collector, text, thread_id)
        tail = thinking_filter.flush()
        if tail:
            yield tail

    def _usage_config(self, text: str, thread_id: str | None):
        """为一次请求创建 collector，并挂到本轮 Agent 的 callbacks 上。"""
        collector = llm_usage_service.UsageCollector()
        config = _run_config(thread_id)
        config["callbacks"] = [collector]
        return collector, config

    def _record_usage(
        self, collector: llm_usage_service.UsageCollector, text: str, thread_id: str | None
    ) -> None:
        try:
            llm_usage_service.record(
                scene=self.channel or "cli",
                thread_id=thread_id,
                model=self.settings.llm_model,
                preview=text,
                collector=collector,
            )
        except Exception:  # noqa: BLE001
            log.exception("LLM 用量记录失败 thread=%s", thread_id)
