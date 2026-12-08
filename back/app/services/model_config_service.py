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
import shutil
from datetime import datetime
from pathlib import Path

from app.core.config import REPO_ROOT, STATE_DIR, get_env
from app.services.balance_service import detect_provider, mask_key

ENV_PATH = REPO_ROOT / ".env"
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


def _write_env(updates: dict) -> None:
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
