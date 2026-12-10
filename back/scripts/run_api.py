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

from app.core.config import get_env  # noqa: E402
from app.profiles.bootstrap import register_builtin_adapters  # noqa: E402
from app.profiles.registry import validate_profile_version  # noqa: E402


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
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
    uvicorn.run("app.api.server:app", host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
