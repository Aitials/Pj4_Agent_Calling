"""BASIC 最小模板适配器：basic_profile + 公共联系人。"""

from __future__ import annotations

from app.profiles.base import Subject, SubjectAdapter, SubjectDraft, SubjectStats
from app.profiles.basic import repository as repo


class BasicAdapter(SubjectAdapter):
    subject_type = "BASIC"

    def get_subject(self, subject_key: str) -> dict | None:
        return repo.get_profile(subject_key)

    def get_subject_name(self, subject_key: str) -> str | None:
        return repo.get_subject_name(subject_key)

    def search_subjects(self, keyword: str, limit: int = 10) -> list[dict]:
        return repo.search_subjects(keyword, limit)

    def create_subject(self, draft: SubjectDraft) -> Subject:
        subject_key, subject_name = repo.create_subject(draft.subject_name, draft.fields)
        return Subject(
            subject_key=subject_key,
            subject_type=self.subject_type,
            subject_name=subject_name,
        )

    def update_subject(self, subject_key: str, data: dict) -> bool:
        return repo.update_subject(subject_key, data)

    def import_subjects(self, rows: list[SubjectDraft]) -> dict:
        return repo.import_subjects(rows)

    def analyze_context(self, subject_key: str) -> dict:
        return repo.get_profile(subject_key) or {}

    def refresh_aggregates(
        self, subject_key: str, stats: SubjectStats | None = None
    ) -> None:
        repo.refresh_aggregates(subject_key, stats)

    def is_subject_blocked(self, subject_key: str) -> bool:
        # BASIC 无行业额外限制；主体级黑名单由公共 subject_blocklist 判断
        return False
