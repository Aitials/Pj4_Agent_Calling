"""一知主体 ID 传递辅助。

官方文档确认：导入客户接口的 properties 自定义变量会在通话记录回调中完整回传。
仓库当前没有客户导入模块，因此本阶段提供：
    1. 导入侧生成 properties 的统一入口；
    2. 导入侧可调用 remember_job_subject 记录任务 + 号码映射；
    3. 回调侧 subject_link 优先读取 properties.subject_key，再查本地映射，最后按号码匹配。

注意：真实导入链路需要在接入一知客户导入接口时做实机验证，不能仅凭本地模拟宣称已打通。
"""

from __future__ import annotations

from app.repositories import job_subject_repo

SUBJECT_PROPERTY_KEY = "subject_key"


def import_properties(subject_key: str, extra: dict | None = None) -> dict[str, str]:
    """生成导入一知客户时使用的 properties，确保主体 ID 随通话回调返回。"""
    key = str(subject_key or "").strip()
    if not key:
        raise ValueError("subject_key 不能为空")
    properties = {SUBJECT_PROPERTY_KEY: key}
    for name, value in (extra or {}).items():
        if value is not None and str(value).strip():
            properties[str(name)] = str(value)
    return properties


def remember_job_subject(
    provider_job_id: str, phone: str, subject_key: str
) -> str:
    """记录任务 + 号码 → 主体映射，供不支持自定义变量的场景兜底。

    返回 `CREATED` / `EXISTING`；若同一任务同一号码已映射到其他主体，
    会抛 `JobSubjectConflict`。调用方必须捕获并中止该行导入，不能忽略冲突。
    """
    return job_subject_repo.remember(provider_job_id, phone, subject_key)
