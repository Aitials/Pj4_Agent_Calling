"""企业版适配器：把企业档案仓储适配为公共 SubjectAdapter 接口。"""

from __future__ import annotations

from app.core.ids import new_subject_key
from app.profiles.base import (
    Subject,
    SubjectAdapter,
    SubjectDraft,
    SubjectStats,
)
from app.profiles.enterprise import repository as repo


class EnterpriseAdapter(SubjectAdapter):
    subject_type = "ENTERPRISE"

    def get_subject(self, subject_key: str) -> dict | None:
        return repo.get_profile(subject_key)

    def get_subject_name(self, subject_key: str) -> str | None:
        return repo.get_subject_name(subject_key)

    def search_subjects(self, keyword: str, limit: int = 10) -> list[dict]:
        return repo.search_customers(keyword, limit)

    def create_subject(self, draft: SubjectDraft) -> Subject:
        fields = draft.fields or {}
        credit_code = str(draft.external_id or fields.get("credit_code") or "").strip()
        if not credit_code:
            raise ValueError("企业主体必须提供 credit_code（外部业务标识）")
        subject_key = new_subject_key()
        repo.create_subject(
            subject_key=subject_key,
            credit_code=credit_code,
            company_name=draft.subject_name,
            fields=fields,
        )
        return Subject(
            subject_key=subject_key,
            subject_type=self.subject_type,
            subject_name=draft.subject_name,
        )

    def update_subject(self, subject_key: str, data: dict) -> bool:
        return repo.update_subject(subject_key, data)

    def import_subjects(self, rows: list[SubjectDraft]) -> dict:
        payload = []
        for draft in rows:
            fields = dict(draft.fields or {})
            fields.setdefault("credit_code", draft.external_id)
            fields.setdefault("company_name", draft.subject_name)
            payload.append(fields)
        return repo.import_subjects(payload)

    def analyze_context(self, subject_key: str) -> dict:
        return repo.get_profile(subject_key) or {}

    def refresh_aggregates(
        self, subject_key: str, stats: SubjectStats | None = None
    ) -> None:
        # 企业版统计直接按 call_record 重算；stats 预留给其他行业
        repo.refresh_call_aggregates(subject_key)

    def is_subject_blocked(self, subject_key: str) -> bool:
        # 企业版没有额外行业限制；主体级黑名单由公共 subject_blocklist 判断
        return False
