"""终端文本对齐工具：中文按 2 个字符宽度计算。"""

from __future__ import annotations

import unicodedata


def display_width(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in text)


def truncate(text: str, max_width: int) -> str:
    result = ""
    used = 0
    for ch in text:
        w = 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
        if used + w > max_width:
            break
        result += ch
        used += w
    return result


def pad(text: str, width: int) -> str:
    text = truncate(text, width)
    return text + " " * max(0, width - display_width(text))


def clip_bytes(text: str, limit_bytes: int, suffix: str = "…") -> str:
    """按 UTF-8 **字节** 截断，不切坏多字节字符。

    企微接口的长度限制按字节计（待办描述 4000、应用消息 markdown 2048），
    中文 1 字 = 3 字节，所以不能直接用字符数判断。
    """
    raw = str(text or "")
    limit = int(limit_bytes or 0)
    if limit <= 0:
        return ""
    data = raw.encode("utf-8")
    if len(data) <= limit:
        return raw
    tail = suffix.encode("utf-8")
    budget = max(0, limit - len(tail))
    return data[:budget].decode("utf-8", errors="ignore") + suffix
