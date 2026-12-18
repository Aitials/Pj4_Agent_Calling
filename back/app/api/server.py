"""网页版管理后台 API 服务（FastAPI）。

只做前端 BFF：
- 代理一知 AICC 只读数据（Cookie 不下发浏览器）；
- 后续客户信息查询接口挂在这里，前端统一走 /api。

统一约定（两个基础设施，与业务路由无关）：
- request_id：每次请求分配一个 12 位短 id，响应头 X-Request-Id 回写，
  同时由 RequestIdFilter 注入每一行日志，排障时按该值即可定位单次请求；
- 全局异常兜底：未被 router 接住的异常统一记完整堆栈，前端只收到
  「服务内部错误」+ request_id，不泄露表名、路径等内部细节。

启动：`python scripts/run_api.py`，默认 127.0.0.1:8000。
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse

from app.api.request_context import new_request_id, set_request_id
from app.api.routers import (
    billing,
    bot_analysis,
    business_analysis,
    call_history,
    call_stats,
    call_task_imports,
    call_tasks,
    contact,
    dashboard,
    enterprise,
    imports,
    logs,
    model_config,
    profile_field,
    sales,
    settings,
    subjects,
    token_balance,
    token_usage,
)
from app.clients import tanyibot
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
    try:
        if not tanyibot.cookie_configured():
            log.warning(
                "AICC_COOKIE 为空或未配置，一知 Cookie 接口将不可用，请手动更新 .env"
            )
    except Exception:  # noqa: BLE001
        log.exception("检查 AICC_COOKIE 状态失败")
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
    # 让浏览器端也能读到 request_id，报障时可直接把它念给运维
    expose_headers=["X-Request-Id"],
)


@app.middleware("http")
async def attach_request_id(request: Request, call_next):
    """为每次请求分配 request_id，并回写到响应头。

    优先复用调用方传入的 X-Request-Id（便于前端、网关、压测工具自行串联），
    缺省时生成新的。长度截断到 64，避免脏头把日志行撑爆。

    这里**故意不 reset** contextvar：call_next 抛异常时 finally 会先于异常处理器
    执行，一旦 reset，exception_handler 里就读不到 id 了。ASGI 每个请求由独立
    task 承载，上下文随 task 结束回收，不会串到下一个请求。
    """
    rid = (request.headers.get("X-Request-Id") or "").strip()[:64]
    rid = rid or new_request_id()
    set_request_id(rid)
    request.state.request_id = rid

    response = await call_next(request)
    response.headers["X-Request-Id"] = rid
    return response


@app.exception_handler(Exception)
async def unhandled_exception(request: Request, exc: Exception) -> JSONResponse:
    """未预期异常的最终兜底：记完整堆栈，只回一句人话 + request_id。

    只接管所有 router 都没处理过的异常，HTTPException 仍走 FastAPI 原有逻辑，
    现有 14 个 router 的 detail 文案与状态码不受影响。
    detail 保持字符串类型，前端 parseResponse 读 body.detail 的既有逻辑无需改动。
    """
    rid = getattr(request.state, "request_id", "") or new_request_id()
    set_request_id(rid)
    log.exception(
        "未处理异常 request_id=%s %s %s", rid, request.method, request.url.path
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "服务内部错误，请稍后重试", "request_id": rid},
        headers={"X-Request-Id": rid},
    )

app.include_router(dashboard.router)
app.include_router(billing.router)
app.include_router(token_balance.router)
app.include_router(token_usage.router)
app.include_router(model_config.router)
app.include_router(call_tasks.router)
app.include_router(bot_analysis.router)
app.include_router(call_task_imports.router)
app.include_router(call_stats.router)
app.include_router(business_analysis.router)
app.include_router(subjects.router)
app.include_router(profile_field.router)
app.include_router(imports.router)
app.include_router(call_history.router)
app.include_router(logs.router)
app.include_router(settings.router)
app.include_router(contact.router)
app.include_router(sales.router)
app.include_router(enterprise.router)


@app.get("/api/health")
def health() -> dict:
    try:
        cookie_configured = tanyibot.cookie_configured()
    except Exception:  # noqa: BLE001
        cookie_configured = False
    return {"status": "ok", "aicc_cookie_configured": cookie_configured}


_LOGVIEW_HTML = Path(__file__).with_name("logview.html")


@app.get("/logs", response_class=HTMLResponse, include_in_schema=False)
def logview() -> HTMLResponse:
    """独立日志查看页：不进现有前端，输入路径即可访问。"""
    return HTMLResponse(_LOGVIEW_HTML.read_text(encoding="utf-8"))
