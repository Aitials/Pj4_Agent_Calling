"""企业渠道凭证配置读写服务。

只允许修改白名单内的三个渠道（飞书 / 企业微信 / 钉钉）凭证字段，
写回项目根目录 `.env`，保留原有注释与顺序。
写回前备份到 state/env_backups，采用临时文件 + 原子替换；
保存后同步更新当前 API 进程的 os.environ，渠道进程重启后生效。
"""

from __future__ import annotations

import os

from app.core import env_store
from app.core.config import STATE_DIR, get_env

BACKUP_DIR = STATE_DIR / "env_backups"
MAX_BACKUPS = 5
MAX_VALUE_LEN = 500

# 渠道 -> [(环境变量名, 是否必填), ...]，必填仅用于前端状态判定
CHANNEL_FIELDS: dict[str, list[tuple[str, bool]]] = {
    "feishu": [
        ("FEISHU_APP_ID", True),
        ("FEISHU_APP_SECRET", True),
    ],
    "wecom": [
        ("WECHAT_BOT_ID", True),
        ("WECHAT_BOT_SECRET", True),
        ("WECHAT_CORP_ID", False),
        ("WECHAT_AGENT_ID", False),
        ("WECHAT_AGENT_SECRET", False),
    ],
    "dingtalk": [
        ("DINGTALK_CLIENT_ID", True),
        ("DINGTALK_CLIENT_SECRET", True),
        ("DINGTALK_ROBOT_CODE", True),
        ("DINGTALK_CORP_ID", False),
        ("DINGTALK_AGENT_ID", False),
        ("DINGTALK_CARD_TEMPLATE_FORM", False),
    ],
}

ALLOWED_KEYS = {key for fields in CHANNEL_FIELDS.values() for key, _ in fields}


def read_credentials() -> dict[str, str]:
    return {key: get_env(key, "").strip() for key in sorted(ALLOWED_KEYS)}


def _clean_value(key: str, raw: object) -> str:
    if not isinstance(raw, str):
        raise ValueError(f"{key} 的值必须是字符串")
    value = raw.strip()
    if "\n" in value or "\r" in value:
        raise ValueError(f"{key} 不能包含换行符")
    if len(value) > MAX_VALUE_LEN:
        raise ValueError(f"{key} 长度不能超过 {MAX_VALUE_LEN} 个字符")
    return value


def _write_env(updates: dict[str, str]) -> None:
    env_store.update_env_values(
        updates,
        backup=True,
        backup_dir=BACKUP_DIR,
        max_backups=MAX_BACKUPS,
    )


def save_credentials(values: dict[str, object]) -> dict:
    if not values:
        raise ValueError("没有需要保存的凭证字段")

    unknown = [key for key in values if key not in ALLOWED_KEYS]
    if unknown:
        raise ValueError(f"不支持的配置项：{', '.join(sorted(unknown))}")

    updates = {key: _clean_value(key, value) for key, value in values.items()}
    _write_env(updates)

    # 当前 API 进程立即生效；渠道进程需重启后读取新凭证
    for key, value in updates.items():
        os.environ[key] = value

    return {
        "saved": True,
        "restart_required": True,
        "message": "凭证已保存，重启对应渠道进程后生效",
    }
