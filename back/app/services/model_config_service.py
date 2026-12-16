"""模型配置读写服务。

只允许修改三个白名单字段：
- LLM_BASE_URL
- LLM_MODEL
- LLM_API_KEY

写回 `.env` 前会备份到 `state/env_backups`，并采用临时文件 + 原子替换；
保存后同时更新当前进程的 os.environ，因此余额页可以立即生效，
但聊天模型仍需要重启进程。
"""

from __future__ import annotations

import os
import re

from app.core import env_store
from app.core.config import STATE_DIR, get_env
from app.services.balance_service import detect_provider, mask_key

BACKUP_DIR = STATE_DIR / "env_backups"
MAX_BACKUPS = 5

_URL_RE = re.compile(r"^https://\S+$")
_MODEL_RE = re.compile(r"^[A-Za-z0-9._:/-]{1,100}$")


def _validate(base_url: str, model: str, api_key: str) -> tuple[str, str, str]:
    base_url = (base_url or "").strip()
    model = (model or "").strip()
    api_key = (api_key or "").strip()

    if not _URL_RE.match(base_url) or len(base_url) > 300:
        raise ValueError("Base URL 必须是 https:// 开头的地址")
    if not _MODEL_RE.match(model):
        raise ValueError("模型名只能包含字母、数字、点、冒号、斜杠、下划线和短横线")
    if api_key:
        if len(api_key) < 8 or len(api_key) > 300:
            raise ValueError("API Key 长度不正确")
        if any(ch.isspace() for ch in api_key):
            raise ValueError("API Key 不能包含空格或换行")
    return base_url, model, api_key


def read_config() -> dict:
    key = get_env("LLM_API_KEY", "").strip()
    base_url = get_env("LLM_BASE_URL", "").strip()
    model = get_env("LLM_MODEL", "").strip()
    return {
        "base_url": base_url,
        "model": model,
        "key_masked": mask_key(key),
        "provider": detect_provider(model, base_url),
    }


def _write_env(updates: dict) -> None:
    env_store.update_env_values(
        updates,
        backup=True,
        backup_dir=BACKUP_DIR,
        max_backups=MAX_BACKUPS,
    )


def save_config(base_url: str, model: str, api_key: str) -> dict:
    base_url, model, api_key = _validate(base_url, model, api_key)

    updates = {"LLM_BASE_URL": base_url, "LLM_MODEL": model}
    if api_key:
        updates["LLM_API_KEY"] = api_key

    _write_env(updates)

    # 当前 API 进程立即生效（余额页可用）；聊天进程仍需重启
    for key, value in updates.items():
        os.environ[key] = value

    return {
        "saved": True,
        "restart_required": True,
        "provider": detect_provider(model, base_url),
        "message": "配置已保存，余额查询已生效；聊天模型需重启服务后生效",
    }
