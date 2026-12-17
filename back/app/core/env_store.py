"""项目根 `.env` 统一读写工具。

- `read_env_value`：直接从 `.env` 文件解析最新值（按 mtime_ns + size 缓存），
  不依赖进程启动时 `os.environ` 的快照，手动修改文件后可被读取到；
- `update_env_values`：进程内线程锁 + 跨进程文件锁，保留原有注释、顺序与换行符，
  写临时文件后原子替换，避免 Cookie 回写与模型配置/企业凭证并发覆盖。

`.env` 路径由 `config.ENV_FILE_PATH` 统一决定（可用环境变量 ENV_FILE_PATH 覆盖）；
容器部署时挂载整个目录（如 /app/env），保证临时文件 rename 与 .env.lock 跨容器共享。
"""

from __future__ import annotations

import os
import shutil
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterator

from dotenv import dotenv_values

from app.core.config import ENV_FILE_PATH, STATE_DIR

ENV_PATH = ENV_FILE_PATH
LOCK_PATH = ENV_PATH.parent / ".env.lock"
DEFAULT_BACKUP_DIR = STATE_DIR / "env_backups"

_cache_lock = threading.RLock()
_thread_lock = threading.RLock()
_cache_stamp: tuple[int, int] | None = None
_cache_values: dict[str, str] = {}


def env_file_stamp() -> tuple[int, int] | None:
    """返回 .env 的 (mtime_ns, size)，不存在时返回 None。"""
    try:
        stat = ENV_PATH.stat()
        return stat.st_mtime_ns, stat.st_size
    except OSError:
        return None


def read_env_file(force: bool = False) -> dict[str, str]:
    """读取 .env 全部键值；文件未变化时复用缓存。"""
    global _cache_stamp, _cache_values
    stamp = env_file_stamp()
    if stamp is None:
        return {}
    with _cache_lock:
        if not force and stamp == _cache_stamp:
            return dict(_cache_values)
        try:
            raw = dotenv_values(ENV_PATH)
        except Exception:  # noqa: BLE001 解析异常时当作空配置，不阻断读取
            raw = {}
        values = {
            str(key): (str(value) if value is not None else "")
            for key, value in (raw or {}).items()
        }
        _cache_stamp = stamp
        _cache_values = values
        return dict(values)


def read_env_value(key: str, default: str = "", force: bool = False) -> str:
    value = read_env_file(force=force).get(key)
    return default if value is None else value


def _invalidate_cache() -> None:
    global _cache_stamp, _cache_values
    with _cache_lock:
        _cache_stamp = None
        _cache_values = {}


@contextmanager
def _file_lock(timeout: float = 5.0) -> Iterator[None]:
    """跨进程文件锁：Windows 用 msvcrt，Linux 用 fcntl，不引入额外依赖。"""
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    handle = open(LOCK_PATH, "a+b")
    locked = False
    try:
        if handle.seek(0, os.SEEK_END) == 0:
            handle.write(b"0")
            handle.flush()
        deadline = time.monotonic() + timeout
        while True:
            try:
                handle.seek(0)
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
                break
            except OSError as exc:
                if time.monotonic() >= deadline:
                    raise TimeoutError("等待 .env 文件锁超时") from exc
                time.sleep(0.05)
        yield
    finally:
        if locked:
            try:
                handle.seek(0)
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
        handle.close()


def _backup_env(backup_dir: Path, max_backups: int) -> None:
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d%H%M%S%f")
    shutil.copy2(ENV_PATH, backup_dir / f".env.{stamp}.bak")
    backups = sorted(backup_dir.glob(".env.*.bak"))
    for old in backups[:-max(1, max_backups)]:
        try:
            old.unlink()
        except OSError:
            pass


def update_env_values(
    updates: dict[str, str],
    *,
    backup: bool = False,
    backup_dir: Path | None = None,
    max_backups: int = 5,
) -> None:
    """更新 .env 中的指定键：保留注释/顺序/换行符，原子替换并加锁。"""
    if not updates:
        return
    cleaned: dict[str, str] = {}
    for key, value in updates.items():
        key_text = str(key or "").strip()
        if not key_text or "=" in key_text or "\n" in key_text or "\r" in key_text:
            raise ValueError(f"非法的配置键：{key!r}")
        value_text = "" if value is None else str(value)
        if "\n" in value_text or "\r" in value_text:
            raise ValueError(f"{key_text} 的值不能包含换行符")
        cleaned[key_text] = value_text

    with _thread_lock, _file_lock():
        if not ENV_PATH.exists():
            raise ValueError("未找到 .env 文件")
        with open(ENV_PATH, "r", encoding="utf-8", newline="") as handle:
            content = handle.read()
        eol = "\r\n" if "\r\n" in content else "\n"
        lines = content.splitlines()
        remaining = dict(cleaned)
        output: list[str] = []
        for line in lines:
            matched = None
            for key in cleaned:
                if line.startswith(f"{key}="):
                    matched = key
                    break
            if matched:
                output.append(f"{matched}={cleaned[matched]}")
                remaining.pop(matched, None)
            else:
                output.append(line)
        for key, value in remaining.items():
            output.append(f"{key}={value}")
        new_content = eol.join(output).rstrip(eol) + eol
        if backup:
            _backup_env(backup_dir or DEFAULT_BACKUP_DIR, max_backups)
        tmp_path = ENV_PATH.parent / f".env.tmp.{os.getpid()}.{threading.get_ident()}"
        with open(tmp_path, "w", encoding="utf-8", newline="") as handle:
            handle.write(new_content)
        os.replace(tmp_path, ENV_PATH)
        _invalidate_cache()
