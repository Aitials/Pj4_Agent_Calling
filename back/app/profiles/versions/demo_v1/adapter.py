"""DEMO_V1 测试适配器：验证公共档案链路，不绑定任何真实数据源。"""

from __future__ import annotations

from app.profiles.base import Subject, SubjectAdapter, SubjectDraft, SubjectStats
from app.repositories import subject_repo
from app.services import profile_context


class DemoV1Adapter(SubjectAdapter):
    version = "DEMO_V1"

    def get_subject(self, subject_key: str) -> dict | None:
        return subject_repo.get_subject(subject_key)

    def get_subject_name(self, subject_key: str) -> str | None:
        return subject_repo.get_subject_name(subject_key)

    def search_subjects(self, keyword: str, limit: int = 10) -> list[dict]:
        return subject_repo.search_subjects(keyword, limit, version=self.version)

    def create_subject(self, draft: SubjectDraft) -> Subject:
        return subject_repo.create_subject(draft)

    def update_subject(self, subject_key: str, data: dict) -> bool:
        return subject_repo.update_subject(subject_key, data)

    def import_subjects(self, rows: list[SubjectDraft]) -> dict:
        return subject_repo.import_subjects(rows)

    def analyze_context(self, subject_key: str, agent_visible_only: bool = True) -> dict:
        return profile_context.build(
            subject_key, self.version, agent_visible_only=agent_visible_only
        )

    def refresh_aggregates(
        self, subject_key: str, stats: SubjectStats | None = None
    ) -> None:
        subject_repo.refresh_aggregates(subject_key, stats)

    def record_intent(self, subject_key: str, level: str) -> None:
        subject_repo.update_intent_levels(subject_key, level)

    def is_subject_blocked(self, subject_key: str) -> bool:
        return False
