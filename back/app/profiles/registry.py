"""适配器注册表：按 PROFILE_VERSION 或显式版本选择档案实现。"""

from __future__ import annotations

from app.core.config import current_profile_version
from app.profiles.base import SubjectAdapter
from app.profiles.none_adapter import NoProfileAdapter

_NO_PROFILE = NoProfileAdapter()

_ADAPTERS: dict[str, SubjectAdapter] = {
    "NONE": _NO_PROFILE,
}


def registered_versions() -> tuple[str, ...]:
    return tuple(sorted(_ADAPTERS))


def get_adapter(version: str | None = None) -> SubjectAdapter:
    """返回档案版本适配器。

    未显式指定时读取 PROFILE_VERSION；为空时使用 NONE（纯公共 Core）。
    其他未知版本直接报错，不隐式回退。
    """
    key = (version or current_profile_version()).strip().upper() or "NONE"
    adapter = _ADAPTERS.get(key)
    if adapter is None:
        raise ValueError(
            f"未注册的档案版本：{key!r}；已注册版本：{list(registered_versions())}；"
            "请检查 PROFILE_VERSION 配置或先注册对应适配器"
        )
    return adapter


def validate_profile_version() -> str:
    """启动时校验 PROFILE_VERSION，返回当前版本；未知版本直接抛错。

    未配置时返回 NONE，表示纯公共 Core，不加载任何行业适配器。
    """
    key = current_profile_version() or "NONE"
    get_adapter(key)
    return key


def register_adapter(adapter: SubjectAdapter) -> None:
    """注册档案版本适配器（DEMO_V1 / QICHACHA_V1 / VEHICLE_V1 等）。"""
    _ADAPTERS[adapter.version.upper()] = adapter
