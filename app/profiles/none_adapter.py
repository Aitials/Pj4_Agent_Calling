"""纯公共 Core 的空行业适配器。

Core 不包含任何行业档案表；本适配器用于未接入行业版本时，让公共流程
（通话入库、分析、派单、飞书通知）安全降级，行业档案能力显式报错。
"""

from __future__ import annotations

from app.profiles.base import Subject, SubjectAdapter, SubjectDraft, SubjectStats


class NoProfileAdapter(SubjectAdapter):
    """无行业档案适配器：查询返回空，写入直接拒绝。"""

    subject_type = "NONE"

    def get_subject(self, subject_key: str) -> dict | None:
        return None

    def get_subject_name(self, subject_key: str) -> str | None:
        return None

    def search_subjects(self, keyword: str, limit: int = 10) -> list[dict]:
        return []

    def create_subject(self, draft: SubjectDraft) -> Subject:
        raise ValueError("纯公共 Core 未接入行业适配器，不能创建行业主体档案")

    def update_subject(self, subject_key: str, data: dict) -> bool:
        raise ValueError("纯公共 Core 未接入行业适配器，不能更新行业主体档案")

    def import_subjects(self, rows: list[SubjectDraft]) -> dict:
        raise ValueError("纯公共 Core 未接入行业适配器，不能导入行业主体档案")

    def analyze_context(self, subject_key: str) -> dict:
        return {}

    def refresh_aggregates(
        self, subject_key: str, stats: SubjectStats | None = None
    ) -> None:
        return None
