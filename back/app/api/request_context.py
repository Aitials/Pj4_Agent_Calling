"""请求上下文：request_id 的生成、传递与日志注入。

为什么需要：
    加上全局异常兜底后，前端只会看到一句「服务内部错误」。若没有 request_id，
    api.log 里的 traceback 就无法与用户实际点击的那一次操作对上号，
    排障时依然只能靠时间戳猜。响应头回写同一个值，调用方/网关也能自行串联。

日志注入方式：
    Formatter 里用 %(request_id)s，由 RequestIdFilter 给每条 record 补属性。
    过滤器挂在 handler 上——这是唯一能覆盖「子 logger 向 root 传播」记录的
    位置，因此既有 300 多处 log.info / log.exception 无需改动一行。

非 HTTP 上下文（进程启动、后台线程、常驻 Worker）统一显示 "-"，不影响既有格式。
"""

from __future__ import annotations

import logging
import uuid
from contextvars import ContextVar

DEFAULT_REQUEST_ID = "-"

_REQUEST_ID: ContextVar[str] = ContextVar("request_id", default=DEFAULT_REQUEST_ID)


def new_request_id() -> str:
    """12 位短 id：足够区分同一秒内的并发请求，又不至于把日志行撑长。"""
    return uuid.uuid4().hex[:12]


def get_request_id() -> str:
    """当前上下文里的 request_id；不在 HTTP 请求内时返回 "-"。"""
    return _REQUEST_ID.get()


def set_request_id(value: str) -> str:
    """设置当前上下文的 request_id，返回旧值。

    返回旧值只是为了便于显式恢复；HTTP 请求内不需要恢复，见下面说明。
    """
    return _REQUEST_ID.set(str(value or "").strip() or DEFAULT_REQUEST_ID)


class RequestIdFilter(logging.Filter):
    """给每条日志记录补上 request_id 属性。

    幂等：记录上已有非空值时不再覆盖，避免同一个 handler 被挂两次时
    把异常处理器手工设置的值冲掉。
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if not getattr(record, "request_id", None):
            record.request_id = get_request_id()
        return True
