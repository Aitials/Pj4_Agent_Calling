"""档案字段定义服务：管理页的校验与编排。

规则：
    - field_key 由服务端生成，创建后不可修改；
    - data_type 创建后不可修改，改含义走“停用旧的 + 新建”；
    - 新增先落为未启用草稿，确认启用后才对 Agent 可见。
"""

from __future__ import annotations

from app.core.config import current_profile_version
from app.profiles.registry import registered_versions
from app.repositories import profile_field_repo

DATA_TYPES = ("STRING", "TEXT", "INTEGER", "DECIMAL", "DATE", "BOOLEAN", "ENUM")


def _normalize_version(value) -> str:
    version = str(value or "").strip().upper()
    if not version:
        raise ValueError("version 不能为空")
    return version


def _normalize_name(value) -> str:
    name = str(value or "").strip()
    if not name:
        raise ValueError("字段名称不能为空")
    if len(name) > 100:
        raise ValueError("字段名称不能超过 100 个字符")
    return name


def _normalize_data_type(value) -> str:
    data_type = str(value or "").strip().upper()
    if not data_type:
        raise ValueError("数据类型不能为空")
    if data_type not in DATA_TYPES:
        raise ValueError(f"数据类型不支持：{data_type}；可选：{list(DATA_TYPES)}")
    return data_type


def _normalize_flag(value) -> int:
    return 1 if int(value) else 0


def _normalize_sort(value) -> int | None:
    if value is None or value == "":
        return None
    number = int(value)
    if number < 0:
        raise ValueError("排序值不能为负数")
    return number


def list_versions() -> dict:
    """合并已注册适配器与已有字段定义的版本。"""
    registered = {
        version.upper()
        for version in registered_versions()
        if version.upper() != "NONE"
    }
    counts = profile_field_repo.version_counts()
    versions = sorted(registered | set(counts))
    return {
        "current": current_profile_version(),
        "items": [
            {
                "version": version,
                "registered": version in registered,
                "field_count": counts.get(version, 0),
            }
            for version in versions
        ],
    }


def list_fields(version) -> dict:
    normalized = _normalize_version(version)
    return {
        "version": normalized,
        "items": profile_field_repo.list_by_version(normalized),
    }


def create_field(payload: dict) -> dict:
    version = _normalize_version(payload.get("version"))
    field_name = _normalize_name(payload.get("field_name"))
    data_type = _normalize_data_type(payload.get("data_type"))
    description = str(payload.get("description") or "").strip()
    agent_visible = _normalize_flag(payload.get("agent_visible", 1))
    sort_order = _normalize_sort(payload.get("sort_order"))

    return profile_field_repo.create(
        version=version,
        field_name=field_name,
        data_type=data_type,
        description=description,
        agent_visible=agent_visible,
        sort_order=sort_order,
    )


def update_field(field_id: int, payload: dict) -> dict:
    current = profile_field_repo.get_by_id(field_id)
    if not current:
        raise LookupError("字段不存在")

    if "field_key" in payload:
        key = str(payload.get("field_key") or "").strip()
        if key and key != str(current.get("field_key")):
            raise ValueError("字段键创建后不可修改")
    if "data_type" in payload:
        data_type = str(payload.get("data_type") or "").strip().upper()
        if data_type and data_type != str(current.get("data_type")):
            raise ValueError("数据类型创建后不可修改")

    updates: dict = {}
    if "field_name" in payload:
        updates["field_name"] = _normalize_name(payload.get("field_name"))
    if "description" in payload:
        updates["description"] = str(payload.get("description") or "").strip()
    if "agent_visible" in payload:
        updates["agent_visible"] = _normalize_flag(payload.get("agent_visible"))
    if "sort_order" in payload:
        sort_order = _normalize_sort(payload.get("sort_order"))
        updates["sort_order"] = 0 if sort_order is None else sort_order

    if not updates:
        return current

    updated = profile_field_repo.update(field_id, updates)
    if not updated:
        raise LookupError("字段不存在")
    return updated


def enable_field(field_id: int) -> dict:
    current = profile_field_repo.get_by_id(field_id)
    if not current:
        raise LookupError("字段不存在")
    if int(current.get("is_enabled") or 0) == 1:
        return current
    updated = profile_field_repo.set_enabled(field_id, True)
    if not updated:
        raise LookupError("字段不存在")
    return updated


def disable_field(field_id: int) -> dict:
    current = profile_field_repo.get_by_id(field_id)
    if not current:
        raise LookupError("字段不存在")
    if int(current.get("is_enabled") or 0) == 0:
        return current
    updated = profile_field_repo.set_enabled(field_id, False)
    if not updated:
        raise LookupError("字段不存在")
    return updated
