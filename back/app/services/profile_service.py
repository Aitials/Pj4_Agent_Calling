"""主体公共服务：公共层访问档案版本的唯一入口。

公共代码只调用本模块，不直接 import 任何版本仓储。
"""

from __future__ import annotations

import logging

from app.core import blocklist
from app.core.phone import normalize_phone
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


def analyze_context(
    subject_key: str, version: str | None = None, *, agent_visible_only: bool = True
) -> dict:
    resolved = resolve_version(subject_key, version)
    context = get_adapter(resolved).analyze_context(
        subject_key, agent_visible_only=agent_visible_only
    )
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


def build_detail(subject_key: str, version: str | None = None) -> dict | None:
    """网页档案详情：全部已启用字段 + 黑名单原因；不存在返回 None。"""
    context = analyze_context(subject_key, version, agent_visible_only=False)
    if not context:
        return None

    subject = context.get("subject") or {}
    contacts = context.get("contacts") or []
    reasons = blocklist.lookup_reasons(
        [str(subject.get("subject_key") or "")],
        [str(contact.get("phone") or "") for contact in contacts],
    )

    subject_reason = reasons["subjects"].get(
        str(subject.get("subject_key") or "")
    )
    if subject_reason:
        subject["is_blacklist"] = 1
    subject["block_reason"] = subject_reason

    for contact in contacts:
        phone_reason = reasons["phones"].get(
            normalize_phone(str(contact.get("phone") or ""))
        )
        if phone_reason:
            contact["is_blacklist"] = 1
            contact["phone_block_reason"] = phone_reason

    if reasons.get("error"):
        subject["blacklist_check_error"] = True
        subject["blacklist_check_error_message"] = reasons["error"]
    return context


def search_subjects_page(
    keyword: str = "",
    page: int = 1,
    size: int = 20,
    version: str | None = None,
    filters: dict | None = None,
) -> dict:
    """网页列表分页查询，keyword 为空时返回全部主体。"""
    result = subject_repo.search_subjects_page(
        keyword=keyword,
        page=page,
        size=size,
        version=version,
        filters=filters,
    )
    if result.get("items"):
        blocklist.annotate_rows(result["items"])
    return result


def list_subject_keys(
    keyword: str = "",
    version: str | None = None,
    filters: dict | None = None,
    limit: int = 100,
) -> list[str]:
    """按筛选条件取前 N 个主体 ID，供批量导入使用。"""
    return subject_repo.list_subject_keys(
        keyword=keyword,
        version=version,
        filters=filters,
        limit=limit,
    )


def refresh_aggregates(
    subject_key: str,
    stats: SubjectStats | None = None,
    version: str | None = None,
) -> None:
    resolved = resolve_version(subject_key, version)
    get_adapter(resolved).refresh_aggregates(subject_key, stats)


def record_intent(
    subject_key: str,
    level: str,
    version: str | None = None,
) -> None:
    """回写主体最近/最高意向；无档案版本（NONE）时为空操作。"""
    resolved = resolve_version(subject_key, version)
    get_adapter(resolved).record_intent(subject_key, level)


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
