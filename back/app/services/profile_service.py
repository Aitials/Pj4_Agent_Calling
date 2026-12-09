"""主体公共服务：公共层访问档案版本的唯一入口。

公共代码只调用本模块，不直接 import 任何版本仓储。
"""

from __future__ import annotations

import logging

from app.core import blocklist
from app.profiles.base import SubjectDraft, SubjectStats
from app.profiles.registry import (
    get_adapter,
    registered_versions,
    validate_profile_version,
)
from app.repositories import subject_repo

log = logging.getLogger("profile_service")


def validate_current_version() -> str:
    """启动时校验当前档案版本；未知版本抛 ValueError。"""
    return validate_profile_version()


def current_version() -> str:
    """返回当前配置的档案版本，便于日志与排查。"""
    from app.core.config import current_profile_version

    return current_profile_version()


def registered_profile_versions() -> tuple[str, ...]:
    return registered_versions()


def resolve_version(subject_key: str, version: str | None = None) -> str:
    """确定主体使用的档案版本：显式传入 → subject.version → 当前配置 → NONE。"""
    explicit = str(version or "").strip().upper()
    if explicit:
        return explicit

    key = str(subject_key or "").strip()
    if key:
        try:
            found = subject_repo.get_version(key)
        except Exception as exc:  # noqa: BLE001
            log.warning("读取主体版本失败 subject=%s：%s", key, exc)
            found = None
        if found:
            return found

    return current_version() or "NONE"


def get_profile(subject_key: str, version: str | None = None) -> dict | None:
    """按主体 ID 取档案，并补充公共黑名单展示标记。"""
    resolved = resolve_version(subject_key, version)
    profile = get_adapter(resolved).get_subject(subject_key)
    if not profile:
        return None
    blocklist.annotate_rows([profile])
    return profile


def get_subject_name(subject_key: str, version: str | None = None) -> str | None:
    resolved = resolve_version(subject_key, version)
    return get_adapter(resolved).get_subject_name(subject_key)


def search_subjects(
    keyword: str, limit: int = 10, version: str | None = None
) -> list[dict]:
    """按名称 / 联系人姓名 / 号码查询主体。

    未指定版本时直接查公共 subject 表，支持跨版本检索；
    指定版本时走对应适配器。
    """
    if version:
        rows = get_adapter(version).search_subjects(keyword, limit)
    else:
        rows = subject_repo.search_subjects(keyword, limit)
    return blocklist.annotate_rows(rows)


def analyze_context(subject_key: str, version: str | None = None) -> dict:
    resolved = resolve_version(subject_key, version)
    context = get_adapter(resolved).analyze_context(subject_key)
    if not context:
        return {}

    subject = context.get("subject") or {}
    if subject:
        blocklist.annotate_rows([subject])

    contacts = context.get("contacts") or []
    if contacts:
        blocklist.annotate_rows(
            [
                {
                    "subject_key": subject.get("subject_key") or subject_key,
                    "contacts": contacts,
                }
            ]
        )
    return context


def refresh_aggregates(
    subject_key: str,
    stats: SubjectStats | None = None,
    version: str | None = None,
) -> None:
    resolved = resolve_version(subject_key, version)
    get_adapter(resolved).refresh_aggregates(subject_key, stats)


def is_subject_blocked(subject_key: str, version: str | None = None) -> bool:
    """版本额外限制；主体级公共黑名单由 app.core.blocklist 判断。"""
    resolved = resolve_version(subject_key, version)
    return get_adapter(resolved).is_subject_blocked(subject_key)


def create_subject(draft: SubjectDraft):
    return get_adapter(draft.version).create_subject(draft)


def update_subject(
    subject_key: str, data: dict, version: str | None = None
) -> bool:
    resolved = resolve_version(subject_key, version)
    return get_adapter(resolved).update_subject(subject_key, data)


def import_subjects(
    drafts: list[SubjectDraft], version: str | None = None
) -> dict:
    explicit = str(version or "").strip().upper()
    if explicit:
        return get_adapter(explicit).import_subjects(drafts)

    groups: dict[str, list[SubjectDraft]] = {}
    for draft in drafts:
        key = str(draft.version or "").strip().upper()
        groups.setdefault(key, []).append(draft)

    result: dict = {}
    for version_key, group in groups.items():
        result[version_key] = get_adapter(version_key).import_subjects(group)
    return result
