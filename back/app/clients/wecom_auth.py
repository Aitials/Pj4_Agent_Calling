"""企业微信 CLI 的定位、授权自检与自愈。

为什么需要自愈：
    `wecom-cli` 的授权会失效（实测不到 40 分钟），失效后调用返回
    `AuthError 893201`。重新授权只有两条路：
      1) 扫码（二维码 5 分钟过期，需要人拿手机）；
      2) `auth init --manual` 手输 BotID/Secret —— 但它会检测 stdin 是否为
         终端，非 TTY 直接拒绝（"手动输入需要终端"）。
    生产环境的 notifier 不可能靠人工扫码维持，所以这里用伪终端把第 2 条路
    自动化：Windows 用 `pywinpty`（ConPTY），Linux/macOS 用标准库 `pty`。

边界：
    只解决"能不能自动重新登录"，不参与待办/日程的业务调用。
    自愈失败时由调用方降级（通知必达、待办尽力）。
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

from app.core.config import WECHAT_BOT_ID, WECHAT_BOT_SECRET, get_env

log = logging.getLogger("wecom_auth")

# 已授权缓存 30 分钟；失败缓存 3 分钟（避免每次调用都去拉一次 pty）
AUTH_OK_TTL = 30 * 60.0
AUTH_FAIL_TTL = 3 * 60.0
# 单次 auth init 的等待上限
AUTH_TIMEOUT = 25.0

_cache: dict[str, float | bool | None] = {"ok": None, "checked_at": 0.0}
_lock = threading.Lock()


class WecomAuthError(RuntimeError):
    """CLI 不可用或授权失败。"""


# ---------------------------------------------------------------------------
# CLI 定位
# ---------------------------------------------------------------------------


def _node() -> str:
    return shutil.which("node") or ""


def _js_entry() -> list[str]:
    """找到 wecom-cli 的入口 JS（npm 全局 / npx 缓存），用 node 直跑。

    Windows 上 npm 生成的是 .cmd 包装，直接把 JSON 参数交给 cmd.exe 会被
    重解析；用 node 跑 entry JS 可以原样传参。
    """
    node = _node()
    if not node:
        return []

    # 1) npm 全局安装：<prefix>/wecom-cli.cmd 旁边就是 node_modules
    for name in ("wecom-cli", "wecom-cli.cmd", "wecom-cli.exe"):
        found = shutil.which(name)
        if not found:
            continue
        js = Path(found).parent / "node_modules" / "@wecom" / "cli" / "bin" / "wecom.js"
        if js.exists():
            return [node, str(js)]

    # 2) npx 缓存（本地调试常见）
    bases = [Path.home() / ".npm" / "_npx"]
    local_appdata = os.getenv("LOCALAPPDATA")
    if local_appdata:
        bases.append(Path(local_appdata) / "npm-cache" / "_npx")
    for base in bases:
        if not base.exists():
            continue
        for js in sorted(base.glob("*/node_modules/@wecom/cli/bin/wecom.js")):
            return [node, str(js)]
    return []


def cli_command() -> list[str]:
    """返回调用 CLI 的命令前缀；找不到时抛 WecomAuthError。"""
    explicit = get_env("WECOM_CLI").strip()
    if explicit:
        parts = explicit.split()
        if parts and (shutil.which(parts[0]) or Path(parts[0]).exists()):
            return parts
        raise WecomAuthError(f"WECOM_CLI 指向的命令不可用：{explicit}")

    entry = _js_entry()
    if entry:
        return entry

    # 最后尝试直接调用 PATH 上的可执行体（非 .cmd 包装）
    found = shutil.which("wecom-cli")
    if found and not found.lower().endswith((".cmd", ".bat", ".ps1")):
        return [found]

    raise WecomAuthError(
        "未找到 wecom-cli，请先安装：npm install -g @wecom/cli"
        "（或在 .env 配置 WECOM_CLI 指向可执行文件）"
    )


def is_cli_available() -> bool:
    try:
        cli_command()
        return True
    except WecomAuthError:
        return False


# ---------------------------------------------------------------------------
# 授权状态
# ---------------------------------------------------------------------------


def _run(cmd: list[str], timeout: float) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def auth_status() -> str:
    """返回 authorized / unauthorized / unknown。"""
    try:
        cli = cli_command()
    except WecomAuthError:
        return "unknown"
    code, out = _run([*cli, "auth", "show"], 20.0)
    if code != 0:
        return "unknown"
    if "authorized" in out and "unauthorized" not in out:
        return "authorized"
    if "unauthorized" in out:
        return "unauthorized"
    return "unknown"


# ---------------------------------------------------------------------------
# 伪终端：把 BotID / Secret 当成键盘输入
# ---------------------------------------------------------------------------


def _pty_windows(cmd: list[str], lines: list[str], timeout: float) -> tuple[int, str]:
    from winpty import PtyProcess  # 仅 Windows 需要

    proc = PtyProcess.spawn(cmd, dimensions=(40, 140))
    buf: list[str] = []

    def reader() -> None:
        while True:
            try:
                data = proc.read(65536)
            except Exception:  # noqa: BLE001
                return
            if not data:
                return
            buf.append(str(data))

    threading.Thread(target=reader, daemon=True).start()

    time.sleep(1.5)
    try:
        proc.write(lines[0] + "\r")
        time.sleep(1.0)
        proc.write(lines[1] + "\r")
    except Exception:  # noqa: BLE001
        log.debug("写入凭证失败（pty 可能已关闭）", exc_info=True)

    deadline = time.time() + timeout
    while time.time() < deadline and proc.isalive():
        time.sleep(0.2)
    alive = proc.isalive()
    if alive:
        try:
            proc.terminate()
        except Exception:  # noqa: BLE001
            pass
    return (1 if alive else 0), "".join(buf)


def _pty_posix(cmd: list[str], lines: list[str], timeout: float) -> tuple[int, str]:
    import pty
    import select

    master, slave = pty.openpty()
    proc = subprocess.Popen(  # noqa: S603
        cmd,
        stdin=slave,
        stdout=slave,
        stderr=slave,
        close_fds=True,
    )
    os.close(slave)
    buf: list[str] = []
    deadline = time.time() + timeout

    def drain(seconds: float) -> None:
        end = time.time() + seconds
        while time.time() < end:
            ready, _, _ = select.select([master], [], [], 0.2)
            if not ready:
                continue
            try:
                chunk = os.read(master, 65536)
            except OSError:
                return
            if not chunk:
                return
            buf.append(chunk.decode("utf-8", errors="replace"))

    drain(1.5)
    try:
        os.write(master, (lines[0] + "\n").encode())
        drain(1.0)
        os.write(master, (lines[1] + "\n").encode())
    except OSError:
        log.debug("写入凭证失败（pty 已关闭）", exc_info=True)

    while time.time() < deadline and proc.poll() is None:
        drain(0.2)
    if proc.poll() is None:
        proc.terminate()
        return 1, "".join(buf)
    return proc.returncode or 0, "".join(buf)


def _run_init_in_pty(timeout: float = AUTH_TIMEOUT) -> tuple[int, str]:
    if not WECHAT_BOT_ID or not WECHAT_BOT_SECRET:
        raise WecomAuthError("缺少 WECHAT_BOT_ID / WECHAT_BOT_SECRET，无法自动授权")
    cmd = [*cli_command(), "auth", "init", "--manual"]
    lines = [WECHAT_BOT_ID, WECHAT_BOT_SECRET]
    if os.name == "nt":
        return _pty_windows(cmd, lines, timeout)
    return _pty_posix(cmd, lines, timeout)


def ensure_authorized(force: bool = False) -> bool:
    """确保 CLI 处于已授权状态；失败返回 False（不抛异常，交给调用方降级）。

    force=True 用于「调用时遇到 AuthError」的场景：跳过缓存立即重登一次。
    """
    with _lock:
        now = time.monotonic()
        checked_at = float(_cache["checked_at"] or 0.0)
        ok = _cache["ok"]
        if not force and ok is not None:
            ttl = AUTH_OK_TTL if ok else AUTH_FAIL_TTL
            if now - checked_at < ttl:
                return bool(ok)

        status = auth_status()
        if status == "authorized":
            _cache.update(ok=True, checked_at=now)
            return True

        log.warning("企微 CLI 授权不可用（%s），尝试用 BotID/Secret 自动重登", status)
        try:
            code, out = _run_init_in_pty()
        except WecomAuthError:
            _cache.update(ok=False, checked_at=now)
            raise
        except Exception as exc:  # noqa: BLE001
            log.exception("自动授权执行失败")
            _cache.update(ok=False, checked_at=now)
            return False

        masked = str(out).replace(WECHAT_BOT_SECRET, "***").replace(WECHAT_BOT_ID, "<BOTID>")
        if "初始化完成" not in str(out) and code != 0:
            log.error("自动授权未成功：%s", masked[-400:])
            _cache.update(ok=False, checked_at=now)
            return False

        status = auth_status()
        ok = status == "authorized"
        _cache.update(ok=ok, checked_at=time.monotonic())
        if ok:
            log.info("企微 CLI 自动授权成功")
        else:
            log.error("自动授权后复检仍为 %s：%s", status, masked[-400:])
        return ok


def reset_cache() -> None:
    """测试用：清空授权缓存。"""
    with _lock:
        _cache.update(ok=None, checked_at=0.0)
