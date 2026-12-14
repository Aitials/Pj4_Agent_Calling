"""档案适配器契约：公共层只依赖这些类型与接口。

设计原则：
    - 公共层只认识 subject_key / version / 通用联系人字段；
    - 版本字段放在 SubjectDraft.fields / get_subject 返回的字典中；
    - 主体级黑名单由公共 subject_blocklist 判断，适配器只提供行业额外限制。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class Subject:
    """已存在的主体。"""

    subject_key: str
    version: str
    subject_name: str


@dataclass
class SubjectDraft:
    """待创建/导入的主体，版本字段放 fields，不要求所有版本一致。"""

    version: str
    subject_name: str
    external_id: str | None = None
    fields: dict[str, Any] = field(default_factory=dict)


@dataclass
class Contact:
    """主体联系人通用字段。"""

    phone: str
    phone_type: str | None = None
    contact_name: str | None = None
    is_primary: bool = False
    is_blocked: bool = False
    block_reason: str | None = None
    call_times: int = 0


@dataclass
class SubjectStats:
    """公共层回写的统计字段。"""

    call_times: int = 0
    last_call_at: datetime | None = None


class SubjectAdapter(ABC):
    """档案版本适配器统一接口。"""

    version: str = "UNKNOWN"

    @abstractmethod
    def get_subject(self, subject_key: str) -> dict | None:
        """按主体 ID 返回档案（含通用字段与版本字段）。"""

    @abstractmethod
    def get_subject_name(self, subject_key: str) -> str | None:
        """返回主体展示名称。"""

    @abstractmethod
    def search_subjects(self, keyword: str, limit: int = 10) -> list[dict]:
        """按可检索字段查询主体。"""

    @abstractmethod
    def create_subject(self, draft: SubjectDraft) -> Subject:
        """创建主体，返回公共主体标识。"""

    @abstractmethod
    def update_subject(self, subject_key: str, data: dict) -> bool:
        """更新档案字段。"""

    @abstractmethod
    def import_subjects(self, rows: list[SubjectDraft]) -> dict:
        """批量导入主体，返回统计结果。"""

    @abstractmethod
    def analyze_context(self, subject_key: str, agent_visible_only: bool = True) -> dict:
        """返回分析上下文（供 AI 分析使用）；网页展示可关闭 Agent 可见性过滤。"""

    @abstractmethod
    def refresh_aggregates(
        self, subject_key: str, stats: SubjectStats | None = None
    ) -> None:
        """回写统计字段。"""

    def record_intent(self, subject_key: str, level: str) -> None:
        """回写主体最近/最高意向；默认空实现，由具体版本适配器覆盖。"""
        return None

    def is_subject_blocked(self, subject_key: str) -> bool:
        """版本额外限制；默认无额外限制，不能替代公共黑名单。"""
        return False
