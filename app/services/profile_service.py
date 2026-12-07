"""主体公共服务：公共层访问行业档案的唯一入口。

公共代码只调用本模块，不直接 import 任何行业档案仓储。
"""

from __future__ import annotations

from app.core import blocklist
from app.profiles.base import SubjectDraft, SubjectStats
from app.profiles.registry import get_adapter, registered_types, validate_profile_type


def validate_current_type() -> str:
    """启动时校验当前行业类型；未知类型抛 ValueError。"""
    return validate_profile_type()


def current_type() -> str:
    """返回当前配置的行业类型，便于日志与排查。"""
    from app.core.config import current_profile_type

    return current_profile_type()


def registered_subject_types() -> tuple[str, ...]:
    return registered_types()


def get_profile(subject_key: str, subject_type: str | None = None) -> dict | None:
    """按主体 ID 取档案，并补充公共黑名单展示标记。"""
    profile = get_adapter(subject_type).get_subject(subject_key)
    if not profile:
        return None
    blocklist.annotate_rows([profile])
    return profile


def get_subject_name(subject_key: str, subject_type: str | None = None) -> str | None:
    return get_adapter(subject_type).get_subject_name(subject_key)


def search_subjects(
    keyword: str, limit: int = 10, subject_type: str | None = None
) -> list[dict]:
    rows = get_adapter(subject_type).search_subjects(keyword, limit)
    return blocklist.annotate_rows(rows)


def analyze_context(subject_key: str, subject_type: str | None = None) -> dict:
    return get_adapter(subject_type).analyze_context(subject_key)


def refresh_aggregates(
    subject_key: str,
    stats: SubjectStats | None = None,
    subject_type: str | None = None,
) -> None:
    get_adapter(subject_type).refresh_aggregates(subject_key, stats)


def is_subject_blocked(subject_key: str, subject_type: str | None = None) -> bool:
    """行业额外限制；主体级公共黑名单由 app.core.blocklist 判断。"""
    return get_adapter(subject_type).is_subject_blocked(subject_key)


def create_subject(draft: SubjectDraft):
    return get_adapter(draft.subject_type).create_subject(draft)


def update_subject(subject_key: str, data: dict, subject_type: str | None = None) -> bool:
    return get_adapter(subject_type).update_subject(subject_key, data)


def import_subjects(drafts: list[SubjectDraft], subject_type: str | None = None) -> dict:
    return get_adapter(subject_type).import_subjects(drafts)
