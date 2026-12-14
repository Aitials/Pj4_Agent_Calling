"""网页版管理后台 API 启动入口（独立进程）。

运行：
    python scripts/run_api.py

默认监听 127.0.0.1:8000，仅供本地前端开发代理使用。
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import uvicorn  # noqa: E402

from app.core.config import STATE_DIR, get_env  # noqa: E402
from app.api.request_context import RequestIdFilter  # noqa: E402
from app.profiles.bootstrap import register_builtin_adapters  # noqa: E402
from app.profiles.registry import validate_profile_version  # noqa: E402


def setup_logging() -> None:
    """根日志同时写终端与 api.log，uvicorn 访问日志走同一套 handler。

    格式里带 [request_id]：HTTP 请求内是真实 id，启动/后台线程显示 "-"。
    """
    from logging.handlers import RotatingFileHandler

    log_dir = STATE_DIR / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    file_handler = RotatingFileHandler(
        log_dir / "api.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    formatter = logging.Formatter(
        "%(asctime)s %(levelname)s [%(request_id)s] %(name)s %(message)s"
    )
    # format 里含 %(request_id)s，每条 record 都必须被补上该属性，否则 handler
    # 会因 KeyError 静默丢掉整条日志。过滤器只能挂在 handler 上——挂在 logger 上
    # 不会作用于子 logger 向 root 传播的记录，uvicorn 的访问日志就会 KeyError。
    request_filter = RequestIdFilter()
    stream_handler = logging.StreamHandler()
    for handler in (stream_handler, file_handler):
        handler.setFormatter(formatter)
        handler.addFilter(request_filter)

    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(stream_handler)
    root.addHandler(file_handler)
    # log_config=None 时 uvicorn 不再跑自带 dictConfig，这些 logger 保留上面的
    # handler 并向 root 传播，访问日志因此同样落入 api.log
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.setLevel(logging.INFO)
        uvicorn_logger.propagate = True


def main() -> None:
    setup_logging()
    register_builtin_adapters()
    profile_version = validate_profile_version()
    host = get_env("API_HOST", "127.0.0.1").strip() or "127.0.0.1"
    port = int(get_env("API_PORT", "8000").strip() or 8000)
    logging.getLogger("admin_api").info(
        "管理后台 API 启动：http://%s:%s/api/health（档案版本 %s）",
        host,
        port,
        profile_version,
    )
    uvicorn.run(
        "app.api.server:app",
        host=host,
        port=port,
        log_level="info",
        log_config=None,
    )


if __name__ == "__main__":
    main()
