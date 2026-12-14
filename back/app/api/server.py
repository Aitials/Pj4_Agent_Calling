"""网页版管理后台 API 服务（FastAPI）。

只做前端 BFF：
- 代理一知 AICC 只读数据（Cookie 不下发浏览器）；
- 后续客户信息查询接口挂在这里，前端统一走 /api。

启动：`python scripts/run_api.py`，默认 127.0.0.1:8000。
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

from app.api.routers import (
    billing,
    call_history,
    call_stats,
    call_task_imports,
    call_tasks,
    dashboard,
    imports,
    logs,
    model_config,
    profile_field,
    settings,
    subjects,
    token_balance,
    token_usage,
)
from app.core.config import get_env
from app.services import aicc_list_import, excel_import

log = logging.getLogger("admin_api")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        excel_import.cleanup()
    except Exception:  # noqa: BLE001
        log.exception("导入模块启动清理失败")
    try:
        aicc_list_import.cleanup()
    except Exception:  # noqa: BLE001
        log.exception("任务名单导入模块启动清理失败")
    yield


def _cors_origins() -> list[str]:
    raw = get_env(
        "ADMIN_FRONT_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    )
    return [item.strip() for item in raw.split(",") if item.strip()]


app = FastAPI(
    title="派易科技 AICC 管理后台 API",
    version="0.1.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(dashboard.router)
app.include_router(billing.router)
app.include_router(token_balance.router)
app.include_router(token_usage.router)
app.include_router(model_config.router)
app.include_router(call_tasks.router)
app.include_router(call_task_imports.router)
app.include_router(call_stats.router)
app.include_router(subjects.router)
app.include_router(profile_field.router)
app.include_router(imports.router)
app.include_router(call_history.router)
app.include_router(logs.router)
app.include_router(settings.router)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


_LOGVIEW_HTML = Path(__file__).with_name("logview.html")


@app.get("/logs", response_class=HTMLResponse, include_in_schema=False)
def logview() -> HTMLResponse:
    """独立日志查看页：不进现有前端，输入路径即可访问。"""
    return HTMLResponse(_LOGVIEW_HTML.read_text(encoding="utf-8"))
