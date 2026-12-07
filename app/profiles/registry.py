"""适配器注册表：按 PROFILE_TYPE 或显式类型选择行业实现。"""

from __future__ import annotations

from app.core.config import current_profile_type
from app.profiles.base import SubjectAdapter
from app.profiles.basic.adapter import BasicAdapter
from app.profiles.none_adapter import NoProfileAdapter

_NO_PROFILE = NoProfileAdapter()
_BASIC = BasicAdapter()

_ADAPTERS: dict[str, SubjectAdapter] = {
    "NONE": _NO_PROFILE,
    "BASIC": _BASIC,
}


def registered_types() -> tuple[str, ...]:
    return tuple(sorted(_ADAPTERS))


def get_adapter(subject_type: str | None = None) -> SubjectAdapter:
    """返回行业适配器。

    未显式指定时读取 PROFILE_TYPE；其他未知类型直接报错，不隐式回退。
    """
    key = (subject_type or current_profile_type()).strip().upper() or "NONE"
    adapter = _ADAPTERS.get(key)
    if adapter is None:
        raise ValueError(
            f"未注册的主体类型：{key!r}；已注册类型：{list(registered_types())}；"
            "请检查 PROFILE_TYPE 配置或先注册对应适配器"
        )
    return adapter


def validate_profile_type() -> str:
    """启动时校验 PROFILE_TYPE，返回当前类型；未知类型直接抛错。

    未配置时按 DEFAULT_PROFILE_TYPE 处理。
    """
    key = current_profile_type() or "NONE"
    get_adapter(key)
    return key


def register_adapter(adapter: SubjectAdapter) -> None:
    """注册新行业适配器（BASIC / VEHICLE 后续接入）。"""
    _ADAPTERS[adapter.subject_type.upper()] = adapter
