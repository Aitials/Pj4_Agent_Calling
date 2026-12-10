"""组装 analyze_context 的统一返回结构。"""

from __future__ import annotations

from app.repositories import subject_repo


def build(
    subject_key: str, version: str | None = None, *, agent_visible_only: bool = True
) -> dict:
    subject = subject_repo.get_subject(subject_key)
    if not subject:
        return {}

    actual_version = str(subject.get("version") or version or "").strip().upper()
    data = subject_repo.get_profile_data(subject_key)
    definitions = subject_repo.get_field_definitions(
        actual_version, agent_visible_only=agent_visible_only
    )

    attributes: list[dict] = []
    for definition in definitions:
        field_key = str(definition.get("field_key") or "")
        if not field_key or field_key not in data:
            continue
        value = data[field_key]
        if value is None:
            continue
        attributes.append(
            {
                "key": field_key,
                "name": definition.get("field_name") or field_key,
                "type": definition.get("data_type") or "STRING",
                "description": definition.get("description") or "",
                "value": value,
            }
        )

    return {
        "subject": {
            "subject_key": subject.get("subject_key"),
            "version": actual_version,
            "subject_name": subject.get("subject_name"),
            "external_id": subject.get("external_id"),
            "note": subject.get("note"),
            "created_at": subject.get("created_at"),
            "updated_at": subject.get("updated_at"),
        },
        "profile_attributes": attributes,
        "contacts": subject.get("contacts") or [],
        "call_statistics": {
            "call_times": int(subject.get("call_times") or 0),
            "best_intent_level": subject.get("best_intent_level"),
            "last_intent_level": subject.get("last_intent_level"),
        },
    }
