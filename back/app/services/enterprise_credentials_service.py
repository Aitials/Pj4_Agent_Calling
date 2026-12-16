"""企业渠道凭证配置读写服务。

只允许修改白名单内的三个渠道（飞书 / 企业微信 / 钉钉）凭证字段，
写回项目根目录 `.env`，保留原有注释与顺序。
写回前备份到 state/env_backups，采用临时文件 + 原子替换；
保存后同步更新当前 API 进程的 os.environ，渠道进程重启后生效。
"""

from __future__ import annotations

import os
import shutil
from datetime import datetime

from app.core.config import REPO_ROOT, STATE_DIR, get_env

ENV_PATH = REPO_ROOT / ".env"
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


def _backup_env() -> None:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    shutil.copy2(ENV_PATH, BACKUP_DIR / f".env.{stamp}.bak")
    backups = sorted(BACKUP_DIR.glob(".env.*.bak"))
    for old in backups[:-MAX_BACKUPS]:
        try:
            old.unlink()
        except OSError:
            pass


def _write_env(updates: dict[str, str]) -> None:
    if not ENV_PATH.exists():
        raise ValueError("未找到 .env 文件")

    with open(ENV_PATH, "r", encoding="utf-8", newline="") as handle:
        content = handle.read()

    eol = "\r\n" if "\r\n" in content else "\n"
    lines = content.splitlines()
    remaining = dict(updates)
    output: list[str] = []

    for line in lines:
        matched = None
        for key in updates:
            if line.startswith(f"{key}="):
                matched = key
                break
        if matched:
            output.append(f"{matched}={updates[matched]}")
            remaining.pop(matched, None)
        else:
            output.append(line)

    for key, value in remaining.items():
        output.append(f"{key}={value}")

    new_content = eol.join(output).rstrip(eol) + eol
    _backup_env()

    tmp_path = ENV_PATH.parent / ".env.tmp"
    with open(tmp_path, "w", encoding="utf-8", newline="") as handle:
        handle.write(new_content)
    os.replace(tmp_path, ENV_PATH)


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
