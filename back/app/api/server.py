"""网页版管理后台 API 服务（FastAPI）。

只做前端 BFF：
- 代理一知 AICC 只读数据（Cookie 不下发浏览器）；
- 后续客户信息查询接口挂在这里，前端统一走 /api。

启动：`python scripts/run_api.py`，默认 127.0.0.1:8000。
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routers import (
    billing,
    call_stats,
    call_tasks,
    dashboard,
    model_config,
    token_balance,
    token_usage,
)
from app.core.config import get_env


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
app.include_router(call_stats.router)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}
