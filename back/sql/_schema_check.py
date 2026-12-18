"""初始化脚本共用的表结构校验清单。

000_init_db.py 与 init_version_db.py 共用，保证“建表后必须齐全”的判定一致。
"""

from __future__ import annotations

# 初始化完成后必须存在的表（缺一即视为初始化失败）
REQUIRED_TABLES = (
    "feishu_user",
    "customer_contact",
    "import_batch",
    "import_mapping",
    "outbound_job",
    "call_record",
    "agent_analysis",
    "dispatch_notice",
    "sync_log",
    "intent_level_rule",
    "bot_analysis_rule",
    "person",
    "dispatch_assignee_cursor",
    "lead_brief",
    "schema_migration_log",
    "subject_blocklist",
    "phone_blocklist",
    "job_subject_map",
    "llm_usage_log",
    "subject",
    "subject_profile_data",
    "profile_field_definition",
    "dingtalk_user",
    "wecom_user",
    "wecom_notify_outbox",
)

# 关键列校验：这些列由 .py 迁移或后续版本引入，最容易在存量库/漏跑迁移时缺失
REQUIRED_COLUMNS = {
    "dispatch_notice": (
        "channel", "sending_at", "todo_id", "analysis_status", "attachment_status",
    ),
    "dispatch_assignee_cursor": ("channel",),
    "person": ("id", "dingtalk_userid", "wecom_userid", "wecom_open_id"),
    "feishu_user": ("person_id",),
    "dingtalk_user": ("person_id",),
    "wecom_user": ("person_id",),
    "customer_contact": (
        "subject_key", "call_times", "last_call_at", "last_call_status", "ai_intent_level",
    ),
    "call_record": (
        "record_id", "subject_key", "subject_link_status", "chat_round", "asr_transcript",
        "bot_id", "bot_name",
    ),
    "agent_analysis": ("record_id", "version", "intent_level"),
    "subject": (
        "subject_key", "call_times", "last_call_at", "last_intent_level", "best_intent_level",
    ),
    "import_mapping": ("version", "mapping"),
}


def _first(row):
    """兼容元组游标（row[0]）与字典游标（首个值）。"""
    if isinstance(row, dict):
        return next(iter(row.values()))
    return row[0]


def validate_schema(cur) -> list[str]:
    """校验必需表与关键列，返回问题清单（空列表表示通过）。"""
    problems: list[str] = []
    cur.execute("SHOW TABLES")
    existing = {str(_first(row)) for row in cur.fetchall()}

    for table in REQUIRED_TABLES:
        if table not in existing:
            problems.append(f"缺表 {table}")

    for table, columns in REQUIRED_COLUMNS.items():
        if table not in existing:
            continue
        cur.execute(
            "SELECT COLUMN_NAME FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s",
            (table,),
        )
        have = {str(_first(row)) for row in cur.fetchall()}
        for column in columns:
            if column not in have:
                problems.append(f"缺列 {table}.{column}")
    return problems
