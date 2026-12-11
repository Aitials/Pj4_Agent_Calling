"""日志查看 API：白名单列表、尾部读取与 SSE 增量流。"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.services import log_service

log = logging.getLogger("logs_api")

router = APIRouter(prefix="/api/logs", tags=["logs"])


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        log.exception("日志操作异常")
        raise HTTPException(status_code=502, detail="日志读取失败") from exc


@router.get("/files")
def list_files() -> dict:
    return {"items": _call(log_service.available_files)}


@router.get("/tail")
def tail(file: str = "", lines: int = 200) -> dict:
    return _call(log_service.read_tail, file, lines)


@router.get("/stream")
def stream(file: str = "", offset: int = 0):
    # 先同步校验文件名，非法输入直接返回 400，不要等流开始才报错
    _call(log_service.resolve_path, file)
    generator = log_service.stream_lines(file, offset)
    return StreamingResponse(
        generator,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
