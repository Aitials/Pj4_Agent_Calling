"""飞书通道启动入口（独立脚本）。

运行：
    python run_feishu.py
"""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

# 后端代码在 back/ 下，入口在根目录，需把 back/ 加入导入路径
sys.path.insert(0, str(Path(__file__).resolve().parent / "back"))

# 必须在 asyncio.run 之前导入：lark_oapi.ws 在模块导入时就会抓取事件循环，
# 若导入发生在事件循环运行中，子线程里 run_until_complete 会抛
# "This event loop is already running"，导致长连接直接断开。
import lark_oapi.ws  # noqa: F401

from app.core.config import FEISHU_APP_ID, FEISHU_APP_SECRET, Settings, get_env
from app.profiles.bootstrap import register_builtin_adapters
from app.profiles.registry import validate_profile_version
from app.router import run_channel, setup_logging

log = logging.getLogger("run")


def main() -> None:
    setup_logging("feishu")

    register_builtin_adapters()
    try:
        profile_version = validate_profile_version()
    except ValueError as exc:
        raise SystemExit(f"[配置错误] {exc}") from exc
    log.info("档案版本：%s", profile_version)

    if not FEISHU_APP_ID or not FEISHU_APP_SECRET:
        raise SystemExit("缺少 FEISHU_APP_ID / FEISHU_APP_SECRET，请先在 .env 中配置")

    # 提前校验模型与记忆库配置，避免长连接建立后才发现缺配置
    try:
        Settings.load()
    except RuntimeError as exc:
        raise SystemExit(f"[配置错误] {exc}") from exc
    if not get_env("PG_PASSWORD"):
        raise SystemExit("缺少 PG_PASSWORD，请在 .env 中配置 PostgreSQL 连接信息")

    log.info("启动通道：feishu")
    try:
        # psycopg 异步连接池不支持 Windows 默认的 ProactorEventLoop
        asyncio.run(run_channel("feishu"), loop_factory=asyncio.SelectorEventLoop)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
