"""主体 ID 工具：UUID v4 生成与格式校验。"""

from __future__ import annotations

import uuid


def new_subject_key() -> str:
    """生成新的本地主体 ID（UUID v4 文本）。"""
    return str(uuid.uuid4())


def is_subject_key(value: object) -> bool:
    """判断值是否为 36 位 UUID 文本，用于拒绝把 credit_code 当主体 ID。"""
    text = str(value or "").strip()
    if len(text) != 36:
        return False
    try:
        return str(uuid.UUID(text)) == text.lower()
    except ValueError:
        return False
