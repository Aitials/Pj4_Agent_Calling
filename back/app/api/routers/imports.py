"""Excel 通用导入路由：上传、预览、异步执行、批次与映射配置。"""

from __future__ import annotations

import logging

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from app.services import excel_import

log = logging.getLogger("imports_api")

router = APIRouter(prefix="/api/imports", tags=["imports"])


class PreviewIn(BaseModel):
    token: str
    version: str
    mapping: dict


class RunIn(PreviewIn):
    file_name: str = ""
    operator: str = ""


class MappingIn(BaseModel):
    mapping: dict
    operator: str = ""


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except HTTPException:
        raise
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        log.exception("导入操作异常")
        raise HTTPException(status_code=502, detail="导入操作失败，请稍后重试") from exc


@router.post("/upload")
async def upload(file: UploadFile = File(...), version: str = Form("")) -> dict:
    content = await file.read()
    return _call(excel_import.stage_upload, version, file.filename or "", content)


@router.post("/preview")
def preview(payload: PreviewIn) -> dict:
    return _call(
        excel_import.preview, payload.version, payload.token, payload.mapping
    )


@router.post("/run")
def run(payload: RunIn, background: BackgroundTasks) -> dict:
    running = excel_import.get_running_batch()
    if running is not None:
        raise HTTPException(
            status_code=409, detail="已有导入任务在执行，请等待完成后再试"
        )
    batch = _call(
        excel_import.prepare_batch,
        payload.version,
        payload.token,
        payload.mapping,
        payload.file_name,
        payload.operator or None,
    )
    background.add_task(
        excel_import.execute_import,
        batch["id"],
        payload.version,
        payload.token,
        payload.mapping,
        payload.file_name,
        payload.operator or None,
    )
    return {"batch_id": batch["id"], "batch_no": batch["batch_no"], "status": "RUNNING"}


@router.get("/batches")
def batches(page: int = 1, size: int = 20, status: str = "") -> dict:
    return _call(excel_import.list_batches, page, size, status)


@router.get("/batches/{batch_id}")
def batch_detail(batch_id: int) -> dict:
    detail = _call(excel_import.batch_detail, batch_id)
    if not detail:
        raise HTTPException(status_code=404, detail="导入批次不存在")
    return detail


@router.get("/mappings/{version}")
def get_mapping(version: str) -> dict:
    data = _call(excel_import.get_mapping, version)
    return data or {"version": version.upper(), "mapping": None}


@router.put("/mappings/{version}")
def save_mapping(version: str, payload: MappingIn) -> dict:
    return _call(
        excel_import.save_mapping, version, payload.mapping, payload.operator or None
    )
