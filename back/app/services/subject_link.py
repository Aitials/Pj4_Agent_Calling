"""通话主体关联：明确 ID → 本地任务映射 → 手机号一对多。

状态：
    LINKED    已关联，可进入分析和派单
    PENDING   号码命中多个主体，待人工关联，禁止随机选择
    UNLINKED  未匹配到主体，通话仍必须入库
"""

from __future__ import annotations

from app.core.ids import is_subject_key
from app.repositories import call_record_repo, job_subject_repo

LINKED = "LINKED"
PENDING = "PENDING"
UNLINKED = "UNLINKED"

_SUBJECT_KEYS = ("subject_key",)


def resolve(
    properties: dict | None,
    phone: str,
    provider_job_id: str | None = None,
) -> tuple[str | None, str, str | None]:
    """返回 (subject_key, status, note)。"""
    values = properties or {}

    candidate = _pick(values, _SUBJECT_KEYS)
    if candidate and is_subject_key(candidate):
        return candidate, LINKED, "回调携带主体 ID"

    mapped = job_subject_repo.find_subject_key(provider_job_id, phone)
    if mapped and is_subject_key(mapped):
        return mapped, LINKED, "本地任务映射"

    keys = call_record_repo.find_subject_keys_by_phone(phone)
    if len(keys) == 1:
        return keys[0], LINKED, "号码唯一匹配"
    if len(keys) > 1:
        return None, PENDING, f"号码命中 {len(keys)} 个主体，待人工关联"
    return None, UNLINKED, "未匹配到主体"


def status_for_record(record: dict) -> tuple[str, str | None]:
    """给没有显式状态的历史/上游记录补默认状态。"""
    status = str(record.get("subject_link_status") or "").strip().upper()
    note = record.get("subject_link_note")
    if status in (LINKED, PENDING, UNLINKED):
        return status, note
    if record.get("subject_key"):
        return LINKED, note or "已关联主体"
    return UNLINKED, note or "未匹配到主体"


def _pick(values: dict, keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = values.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return None
