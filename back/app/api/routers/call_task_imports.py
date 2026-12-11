"""任务名单导入路由：模板下载、上传、进度、确认与取消。"""

from __future__ import annotations

import logging
from urllib.parse import quote

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import Response

from app.clients import tanyibot, tanyibot_openapi
from app.core.aicc_enums import ENDED_TASK_STATUSES
from app.services import aicc_list_import, call_task_service

log = logging.getLogger("call_task_import_api")

router = APIRouter(prefix="/api/call-task-imports", tags=["call-task-imports"])

TEMPLATE_NAME = "一知名单导入模板.xlsx"


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except HTTPException:
        raise
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (tanyibot.AiccError, tanyibot_openapi.OpenApiError) as exc:
        raise HTTPException(
            status_code=400, detail=exc.message or str(exc)
        ) from exc
    except Exception as exc:  # noqa: BLE001
        log.exception("任务名单导入操作失败")
        raise HTTPException(status_code=502, detail="名单导入失败，请稍后重试") from exc


@router.get("/template")
def download_template() -> Response:
    content = aicc_list_import.template_bytes()
    return Response(
        content=content,
        media_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
        headers={
            "Content-Disposition": (
                'attachment; filename="aicc_list_template.xlsx"; '
                "filename*=UTF-8''" + quote(TEMPLATE_NAME)
            )
        },
    )


@router.post("/{task_id}")
async def upload_list(task_id: int, file: UploadFile = File(...)) -> dict:
    content = await file.read()
    task = _call(call_task_service.get_task, task_id, False)["task"]
    if task.get("status") in ENDED_TASK_STATUSES:
        raise HTTPException(status_code=400, detail="任务已结束，不能继续导入名单")
    return _call(
        aicc_list_import.start_import,
        task_id,
        task.get("name") or f"任务-{task_id}",
        file.filename or "",
        content,
    )


@router.get("/{token}")
def import_status(token: str) -> dict:
    return _call(aicc_list_import.get_import, token)


@router.post("/{token}/confirm")
def confirm_import(token: str) -> dict:
    return _call(aicc_list_import.confirm_import, token)


@router.post("/{token}/cancel")
def cancel_import(token: str) -> dict:
    return _call(aicc_list_import.cancel_import, token)
