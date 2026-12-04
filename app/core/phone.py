"""号码公共工具：归一化与判断，供黑名单、回调、同步共用。"""

from __future__ import annotations

from app.core.ids import is_subject_key


def normalize_phone(phone: str) -> str:
    """去掉空格、横线与全角空格，便于号码精确匹配。"""
    text = str(phone or "")
    for ch in (" ", "\t", "\u3000", "-", "－"):
        text = text.replace(ch, "")
    return text.strip()


__all__ = ["normalize_phone", "is_subject_key"]
