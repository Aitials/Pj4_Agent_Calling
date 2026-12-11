"""日志查看服务：白名单、尾部读取与 SSE 增量读取。

只允许读取 state/logs 下预置的日志文件，避免路径穿越读到 .env 等敏感文件。
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path
from typing import AsyncIterator

from app.core.config import STATE_DIR

LOG_DIR = STATE_DIR / "logs"

# (文件名, 展示名)：新增日志源时在这里登记即可
ALLOWED_FILES: tuple[tuple[str, str], ...] = (
    ("api.log", "管理后台 API"),
    ("channel_dingtalk.log", "钉钉渠道"),
    ("channel_feishu.log", "飞书渠道"),
    ("channel_wecom.log", "企业微信渠道"),
    ("sync.log", "通话记录同步"),
    ("analyzer.log", "AI 分析任务"),
    ("notify.log", "派单通知"),
)
_ALLOWED = {name for name, _ in ALLOWED_FILES}

_KEEPALIVE_SECONDS = 15.0
_POLL_SECONDS = 0.5


def resolve_path(name: str) -> Path:
    """校验文件名并返回绝对路径；非白名单文件直接拒绝。"""
    normalized = str(name or "").strip().lower()
    if normalized not in _ALLOWED:
        raise ValueError(
            f"日志文件名不在白名单内：{normalized or '-'}；"
            f"可选：{sorted(_ALLOWED)}"
        )
    return LOG_DIR / normalized


def available_files() -> list[dict]:
    files: list[dict] = []
    for name, label in ALLOWED_FILES:
        path = LOG_DIR / name
        try:
            stat = path.stat()
            exists = True
            size = int(stat.st_size)
            mtime = stat.st_mtime
        except OSError:
            exists = False
            size = 0
            mtime = 0
        files.append(
            {
                "name": name,
                "label": label,
                "exists": exists,
                "size": size,
                "mtime": mtime,
            }
        )
    return files


def read_tail(name: str, lines: int = 200) -> dict:
    """读取文件尾部若干行，并返回后续增量应从哪个字节偏移开始。"""
    path = resolve_path(name)
    limit = max(1, min(int(lines or 200), 2000))
    try:
        with path.open("rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            read_size = min(size, 1024 * 1024)
            fh.seek(size - read_size)
            chunk = fh.read(read_size)
    except FileNotFoundError:
        return {"file": path.name, "exists": False, "lines": [], "offset": 0}

    text = chunk.decode("utf-8", errors="replace")
    parts = text.splitlines()
    selected = parts[-limit:] if limit else parts
    return {
        "file": path.name,
        "exists": True,
        "lines": selected,
        # 从当前文件末尾继续推，避免与首屏尾部内容重复
        "offset": size,
    }


async def stream_lines(name: str, offset: int = 0) -> AsyncIterator[str]:
    """SSE 增量流：只推新增行；文件轮转或截断时从头开始。"""
    path = resolve_path(name)
    pos = max(0, int(offset or 0))
    last_emit = time.monotonic()

    while True:
        emitted = False
        try:
            size = path.stat().st_size
        except OSError:
            size = 0
        if size < pos:
            # 轮转或截断：重置到文件头
            pos = 0

        if size > pos:
            try:
                with path.open("r", encoding="utf-8", errors="replace") as fh:
                    fh.seek(pos)
                    while True:
                        line = fh.readline()
                        if not line:
                            break
                        pos = fh.tell()
                        payload = json.dumps(
                            {"line": line.rstrip("\r\n"), "offset": pos},
                            ensure_ascii=False,
                        )
                        yield f"data: {payload}\n\n"
                        emitted = True
                        last_emit = time.monotonic()
            except OSError:
                pass

        if emitted:
            continue

        if time.monotonic() - last_emit >= _KEEPALIVE_SECONDS:
            yield ": keepalive\n\n"
            last_emit = time.monotonic()
        await asyncio.sleep(_POLL_SECONDS)
