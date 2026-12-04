"""适配器注册表：按 subject_type 选择行业实现。"""

from __future__ import annotations

from app.profiles.base import SubjectAdapter
from app.profiles.enterprise.adapter import EnterpriseAdapter

_ENTERPRISE = EnterpriseAdapter()

_ADAPTERS: dict[str, SubjectAdapter] = {
    "ENTERPRISE": _ENTERPRISE,
}


def get_adapter(subject_type: str | None = None) -> SubjectAdapter:
    """返回行业适配器；未指定时默认企业版。"""
    key = (subject_type or "ENTERPRISE").strip().upper() or "ENTERPRISE"
    adapter = _ADAPTERS.get(key)
    if adapter is None:
        raise ValueError(f"未注册的主体类型：{key}")
    return adapter


def register_adapter(adapter: SubjectAdapter) -> None:
    """注册新行业适配器（BASIC / VEHICLE 后续接入）。"""
    _ADAPTERS[adapter.subject_type.upper()] = adapter
