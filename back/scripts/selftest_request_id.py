"""自检：request_id 中间件与全局异常兜底的行为契约。

覆盖 7 项，全部不依赖数据库、Redis、外部平台，可随时离线运行：
    1. 正常请求返回 200 且带 X-Request-Id
    2. 未处理异常返回 500 + 固定文案 + request_id，且响应体不含内部细节
    3. 调用方自带 X-Request-Id 时被复用，不被覆盖
    4. 未知路由仍是 404（全局兜底不抢 FastAPI 原有逻辑）
    5. 参数校验失败仍是 422（HTTPException 系未被接管）
    6. CORS 暴露 X-Request-Id，浏览器端可读
    7. 40 个并发请求互不串号（中间件**不 reset** contextvar 的关键风险点）

用法：
    .venv\\Scripts\\python.exe scripts/selftest_request_id.py
"""

from __future__ import annotations

import io
import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.api.request_context import RequestIdFilter  # noqa: E402

# 复刻 run_api.py 的日志装配，验证「format + filter」组合不会 KeyError
buffer = io.StringIO()
handler = logging.StreamHandler(buffer)
handler.setFormatter(
    logging.Formatter("%(levelname)s [%(request_id)s] %(name)s %(message)s")
)
handler.addFilter(RequestIdFilter())
root = logging.getLogger()
root.setLevel(logging.INFO)
root.addHandler(handler)

from fastapi.testclient import TestClient  # noqa: E402

from app.api.server import app  # noqa: E402

failures: list[str] = []


@app.get("/api/__selftest_boom")
def _boom() -> dict:
    raise RuntimeError("模拟未处理异常 table=customer_contact path=/etc/secret")


client = TestClient(app, raise_server_exceptions=False)

# 1. 正常请求：200 + 自动生成的 request_id
r1 = client.get("/api/health")
rid1 = r1.headers.get("X-Request-Id", "")
print(f"[1] health      status={r1.status_code} request_id={rid1!r} body={r1.json()}")
if r1.status_code != 200 or not rid1:
    failures.append("正常请求未返回 X-Request-Id")

# 2. 未处理异常：500 + 固定文案 + request_id，且不泄露内部细节
r2 = client.get("/api/__selftest_boom")
rid2 = r2.headers.get("X-Request-Id", "")
body2 = r2.json()
print(f"[2] unhandled   status={r2.status_code} request_id={rid2!r} body={body2}")
if r2.status_code != 500:
    failures.append(f"未处理异常状态码应为 500，实际 {r2.status_code}")
if body2.get("detail") != "服务内部错误，请稍后重试":
    failures.append(f"兜底文案异常：{body2.get('detail')!r}")
if body2.get("request_id") != rid2:
    failures.append("响应体 request_id 与响应头不一致")
raw = r2.text
for leak in ("customer_contact", "/etc/secret", "Traceback", "RuntimeError"):
    if leak in raw:
        failures.append(f"内部细节泄露：{leak}")

# 3. 调用方自带 request_id：必须复用，不能被覆盖
r3 = client.get("/api/health", headers={"X-Request-Id": "caller-supplied-abc"})
print(f"[3] reuse       status={r3.status_code} request_id={r3.headers.get('X-Request-Id')!r}")
if r3.headers.get("X-Request-Id") != "caller-supplied-abc":
    failures.append("未复用调用方传入的 X-Request-Id")

# 4. 不存在的路由：404 仍走 FastAPI 原逻辑，且带上 request_id
r4 = client.get("/api/__no_such_route")
print(f"[4] 404         status={r4.status_code} request_id={r4.headers.get('X-Request-Id')!r} body={r4.json()}")
if r4.status_code != 404:
    failures.append("未知路由应仍为 404")
if not r4.headers.get("X-Request-Id"):
    failures.append("404 响应缺少 X-Request-Id")

# 5. 参数校验失败：确认既有 422 行为未被兜底抢走
r5 = client.get("/api/subjects", params={"page": "abc"})
print(f"[5] 422         status={r5.status_code} request_id={r5.headers.get('X-Request-Id')!r}")
if r5.status_code != 422:
    failures.append(f"参数校验应仍为 422，实际 {r5.status_code}")

# 6. CORS 暴露头
r6 = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
print(f"[6] cors        expose={r6.headers.get('access-control-expose-headers')!r}")
if "X-Request-Id" not in (r6.headers.get("access-control-expose-headers") or ""):
    failures.append("CORS 未暴露 X-Request-Id")

# 7. 并发不串号：中间件不 reset contextvar，必须确认各请求互不干扰
import concurrent.futures  # noqa: E402


def _hit(index: int) -> tuple[int, str]:
    resp = client.get("/api/health", headers={"X-Request-Id": f"req-{index}"})
    return resp.status_code, resp.headers.get("X-Request-Id") or ""


with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
    results = list(pool.map(_hit, range(40)))
mismatched = [
    (i, status, got)
    for i, (status, got) in enumerate(results)
    if got != f"req-{i}" or status != 200
]
print(f"[7] concurrent  {len(results)} 个并发请求，串号 {len(mismatched)} 个")
if mismatched:
    failures.append(f"并发下 request_id 串号：{mismatched[:3]}")

print("\n---- 日志输出 ----")
print(buffer.getvalue().strip())
print("------------------")

if "Traceback" not in buffer.getvalue():
    failures.append("异常未被 log.exception 记录完整堆栈")

if failures:
    print("\n[失败]")
    for item in failures:
        print("  -", item)
    raise SystemExit(1)

print("\n[通过] 7/7 项全部符合预期")
