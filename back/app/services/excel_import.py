"""通用 Excel 导入服务：解析、校验、异步执行与进度。

规则：
    - external_id / subject_name / 主号码必填，缺失行计无效；
    - 只接收已启用的字段定义，值按 data_type 校验转换；
    - 号码已属于其他主体时跳过并计入冲突；
    - 命中号码黑名单照常导入，仅计数（派单闸门仍会拦截）；
    - 同一批次按 500 行一个事务写入，避免长事务锁表。
"""

from __future__ import annotations

import json
import logging
import re
import threading
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from app.core.config import STATE_DIR
from app.core.phone import normalize_phone
from app.repositories import import_repo, subject_repo

log = logging.getLogger("excel_import")

UPLOAD_DIR = STATE_DIR / "imports"
ERROR_DIR = UPLOAD_DIR / "errors"
ALLOWED_SUFFIXES = {".xlsx", ".xlsm"}
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_IMPORT_ROWS = 50000
PREVIEW_SAMPLE = 10
PREVIEW_ERRORS = 50
ERROR_LIMIT = 2000
TOKEN_TTL_HOURS = 24
WRITE_CHUNK = 500

_EXTERNAL_NAMES = ("统一社会信用代码", "信用代码", "社会信用代码", "external_id", "外部标识")
_NAME_NAMES = ("企业名称", "公司名称", "客户名称", "主体名称", "名称", "subject_name")
_PHONE_NAMES = ("有效手机号", "手机号", "联系电话", "主号码", "电话", "phone")
_EXTRA_NAMES = ("更多电话", "其他电话", "其他号码")
_SPLIT_RE = re.compile(r"[,，;；/、|\s]+")
_DEFAULT_EMPTY = ["-", "—", "/", ""]
_TOKEN_RE = re.compile(r"[0-9a-f]{32}")
_DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y年%m月%d日", "%Y-%m-%d %H:%M:%S")

_progress: dict[int, dict] = {}
_progress_lock = threading.Lock()
_run_lock = threading.Lock()
_running_batch: int | None = None


def _set_progress(batch_id: int, **data) -> None:
    with _progress_lock:
        current = _progress.get(batch_id, {})
        current.update(data)
        _progress[batch_id] = current


def get_progress(batch_id: int) -> dict | None:
    with _progress_lock:
        data = _progress.get(batch_id)
        return dict(data) if data else None


def get_running_batch() -> int | None:
    with _progress_lock:
        return _running_batch


def cleanup() -> None:
    """启动清理：过期临时文件 + 遗留 RUNNING 批次。"""
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    ERROR_DIR.mkdir(parents=True, exist_ok=True)
    deadline = datetime.now() - timedelta(hours=TOKEN_TTL_HOURS)
    for folder in (UPLOAD_DIR, ERROR_DIR):
        for path in folder.iterdir():
            if not path.is_file():
                continue
            try:
                modified = datetime.fromtimestamp(path.stat().st_mtime)
                if modified < deadline:
                    path.unlink()
            except OSError:
                log.warning("清理导入临时文件失败：%s", path)
    try:
        affected = import_repo.reset_running_batches()
        if affected:
            log.warning("已将 %s 个遗留 RUNNING 导入批次标记为 FAILED", affected)
    except Exception:  # noqa: BLE001
        log.exception("重置遗留导入批次失败")


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _clean(value: Any, empty_tokens: list[str]) -> str:
    text = _text(value)
    return "" if text in empty_tokens else text


def _cell(row: list, index: int | None) -> Any:
    if index is None or index < 0 or index >= len(row):
        return None
    return row[index]


def _read_sheet(path: Path, header_row: int) -> tuple[list[str], list[list]]:
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = workbook.active
        rows = [list(values) for values in sheet.iter_rows(values_only=True)]
    finally:
        workbook.close()
    if header_row < 1 or len(rows) < header_row:
        return [], []
    headers = [_text(value) for value in rows[header_row - 1]]
    data = [row for row in rows[header_row:] if any(_text(value) for value in row)]
    return headers, data


def _find_header(headers: list[str], names: tuple[str, ...]) -> int | None:
    normalized = [header.replace(" ", "").lower() for header in headers]
    for name in names:
        target = name.replace(" ", "").lower()
        if target in normalized:
            return normalized.index(target)
    return None


def _normalize_version(version: Any) -> str:
    value = str(version or "").strip().upper()
    if not value:
        raise ValueError("version 不能为空")
    return value


def _suggest_mapping(version: str, headers: list[str]) -> dict:
    definitions = subject_repo.get_field_definitions(version)
    custom_fields: dict[str, int] = {}
    for definition in definitions:
        field_key = str(definition.get("field_key") or "")
        field_name = str(definition.get("field_name") or "")
        if not field_key or not field_name:
            continue
        index = _find_header(headers, (field_name,))
        if index is not None:
            custom_fields[field_key] = index
    return {
        "header_row": 1,
        "external_id": _find_header(headers, _EXTERNAL_NAMES),
        "subject_name": _find_header(headers, _NAME_NAMES),
        "phone_primary": _find_header(headers, _PHONE_NAMES),
        "phone_extra": _find_header(headers, _EXTRA_NAMES),
        "custom_fields": custom_fields,
        "empty_tokens": list(_DEFAULT_EMPTY),
    }


def _index(value: Any, label: str, required: bool) -> int | None:
    if value is None or value == "":
        if required:
            raise ValueError(f"请指定{label}所在的列")
        return None
    number = int(value)
    if number < 0:
        raise ValueError(f"{label}列序号不能为负数")
    return number


def normalize_mapping(version: str, raw: Any) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("映射配置格式不正确")

    header_row = int(raw.get("header_row") or 1)
    if header_row < 1:
        raise ValueError("表头行号必须大于 0")

    external_id = _index(raw.get("external_id"), "外部标识", True)
    subject_name = _index(raw.get("subject_name"), "主体名称", True)
    phone_primary = _index(raw.get("phone_primary"), "主号码", True)
    phone_extra = _index(raw.get("phone_extra"), "更多电话", False)

    definitions = {
        str(item.get("field_key") or ""): item
        for item in subject_repo.get_field_definitions(version)
    }
    custom_fields: dict[str, int] = {}
    for field_key, index in (raw.get("custom_fields") or {}).items():
        key = str(field_key or "").strip()
        if key not in definitions:
            raise ValueError(f"字段未登记或已停用：{key}")
        if index is None or index == "":
            continue
        custom_fields[key] = _index(index, f"字段 {key}", True)

    empty_tokens = [
        str(token) for token in (raw.get("empty_tokens") or _DEFAULT_EMPTY)
    ]
    return {
        "header_row": header_row,
        "external_id": external_id,
        "subject_name": subject_name,
        "phone_primary": phone_primary,
        "phone_extra": phone_extra,
        "custom_fields": custom_fields,
        "empty_tokens": list(dict.fromkeys(empty_tokens)),
    }


def _path_by_token(token: str) -> Path:
    value = str(token or "").strip()
    if not _TOKEN_RE.fullmatch(value):
        raise ValueError("上传凭证不合法")
    path = UPLOAD_DIR / f"{value}.xlsx"
    if not path.exists():
        raise ValueError("上传文件已过期，请重新上传")
    return path


def stage_upload(version: Any, filename: str, content: bytes) -> dict:
    normalized = _normalize_version(version)
    suffix = Path(filename or "").suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise ValueError("仅支持 .xlsx / .xlsm 文件")
    if not content:
        raise ValueError("上传文件为空")
    if len(content) > MAX_FILE_BYTES:
        raise ValueError("文件不能超过 20MB")

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    path = UPLOAD_DIR / f"{token}.xlsx"
    path.write_bytes(content)

    headers, rows = _read_sheet(path, 1)
    if not headers:
        path.unlink(missing_ok=True)
        raise ValueError("无法读取表头，请确认文件格式")
    if len(rows) > MAX_IMPORT_ROWS:
        path.unlink(missing_ok=True)
        raise ValueError(f"单次最多导入 {MAX_IMPORT_ROWS} 行")

    return {
        "token": token,
        "version": normalized,
        "file_name": Path(filename).name,
        "headers": headers,
        "row_count": len(rows),
        "sample_rows": [
            [_text(_cell(row, index)) for index in range(len(headers))]
            for row in rows[:20]
        ],
        "suggested_mapping": _suggest_mapping(normalized, headers),
    }


def _convert_value(data_type: str, text: str) -> Any:
    kind = str(data_type or "STRING").upper()
    if kind in ("STRING", "TEXT", "ENUM"):
        return text
    if kind == "INTEGER":
        return int(text.replace(",", ""))
    if kind == "DECIMAL":
        return float(text.replace(",", ""))
    if kind == "DATE":
        for fmt in _DATE_FORMATS:
            try:
                return datetime.strptime(text, fmt).date().isoformat()
            except ValueError:
                continue
        raise ValueError(f"日期格式不正确：{text}")
    if kind == "BOOLEAN":
        lowered = text.strip().lower()
        if lowered in ("是", "true", "1", "yes", "y"):
            return True
        if lowered in ("否", "false", "0", "no", "n"):
            return False
        raise ValueError(f"布尔值格式不正确：{text}")
    return text


def _split_phones(value: str) -> list[str]:
    if not value:
        return []
    return [item for item in _SPLIT_RE.split(value) if item]


def _phone_type(phone: str) -> str:
    return "MOBILE" if len(phone) == 11 and phone.startswith("1") else "LANDLINE"


def evaluate(version: str, token: str, mapping_raw: Any) -> dict:
    normalized = _normalize_version(version)
    mapping = normalize_mapping(normalized, mapping_raw)
    path = _path_by_token(token)
    headers, raw_rows = _read_sheet(path, mapping["header_row"])
    if not raw_rows:
        raise ValueError("文件没有可导入的数据行")
    if len(raw_rows) > MAX_IMPORT_ROWS:
        raise ValueError(f"单次最多导入 {MAX_IMPORT_ROWS} 行")

    definitions = {
        str(item.get("field_key") or ""): item
        for item in subject_repo.get_field_definitions(normalized)
    }
    empty_tokens = mapping["empty_tokens"]
    errors: list[dict] = []
    candidates: list[dict] = []
    seen: set[str] = set()
    invalid_count = 0
    duplicated_count = 0
    all_phones: list[str] = []

    for offset, raw in enumerate(raw_rows):
        row_no = mapping["header_row"] + offset + 1
        external_id = _clean(_cell(raw, mapping["external_id"]), empty_tokens)
        subject_name = _clean(_cell(raw, mapping["subject_name"]), empty_tokens)
        phone_raw = _clean(_cell(raw, mapping["phone_primary"]), empty_tokens)

        if not external_id:
            invalid_count += 1
            errors.append({"row": row_no, "reason": "缺少外部标识"})
            continue
        if not subject_name:
            invalid_count += 1
            errors.append({"row": row_no, "reason": "缺少主体名称"})
            continue
        if external_id in seen:
            duplicated_count += 1
            errors.append({"row": row_no, "reason": f"文件内重复的外部标识：{external_id}"})
            continue

        primary = normalize_phone(phone_raw)
        if not primary:
            invalid_count += 1
            errors.append({"row": row_no, "reason": "主号码为空或格式不正确"})
            continue

        fields: dict[str, Any] = {}
        type_error = ""
        for field_key, index in mapping["custom_fields"].items():
            raw_value = _clean(_cell(raw, index), empty_tokens)
            if not raw_value:
                continue
            definition = definitions.get(field_key) or {}
            try:
                fields[field_key] = _convert_value(
                    str(definition.get("data_type") or "STRING"), raw_value
                )
            except (TypeError, ValueError):
                type_error = f"字段 {definition.get('field_name') or field_key} 的值类型不匹配：{raw_value}"
                break
        if type_error:
            invalid_count += 1
            errors.append({"row": row_no, "reason": type_error})
            continue

        phones: list[dict] = [
            {
                "phone": primary,
                "phone_type": _phone_type(primary),
                "contact_name": "",
                "is_primary": True,
            }
        ]
        extra_raw = _clean(_cell(raw, mapping["phone_extra"]), empty_tokens)
        for item in _split_phones(extra_raw):
            extra = normalize_phone(item)
            if not extra:
                errors.append({"row": row_no, "reason": f"更多电话无法识别：{item}"})
                continue
            if extra == primary or any(entry["phone"] == extra for entry in phones):
                continue
            phones.append(
                {
                    "phone": extra,
                    "phone_type": _phone_type(extra),
                    "contact_name": "",
                    "is_primary": False,
                }
            )

        seen.add(external_id)
        all_phones.extend(entry["phone"] for entry in phones)
        candidates.append(
            {
                "row_no": row_no,
                "external_id": external_id,
                "subject_name": subject_name,
                "fields": fields,
                "phones": phones,
            }
        )

    existing_keys = import_repo.fetch_subject_keys(
        normalized, [item["external_id"] for item in candidates]
    )
    owners = import_repo.load_phone_owners(all_phones)
    blocked = import_repo.load_blocked_phones(all_phones)

    valid_rows: list[dict] = []
    conflict_count = 0
    blacklist_count = 0
    for candidate in candidates:
        target_key = existing_keys.get(candidate["external_id"])
        kept: list[dict] = []
        for phone in candidate["phones"]:
            owners_for = owners.get(phone["phone"], [])
            conflicting = [
                owner for owner in owners_for if not target_key or owner != target_key
            ]
            if conflicting:
                conflict_count += 1
                errors.append(
                    {
                        "row": candidate["row_no"],
                        "reason": f"号码 {phone['phone']} 已属于其他主体，已跳过",
                    }
                )
                continue
            if phone["phone"] in blocked:
                blacklist_count += 1
            kept.append(phone)

        if not kept:
            # 全部号码都归属其他主体时整行跳过，避免产生没有联系方式的主体
            continue

        valid_rows.append(
            {
                "external_id": candidate["external_id"],
                "subject_name": candidate["subject_name"],
                "fields": candidate["fields"],
                "phones": kept,
            }
        )

    sample = [
        {
            "external_id": item["external_id"],
            "subject_name": item["subject_name"],
            "phones": [phone["phone"] for phone in item["phones"]],
            "fields": item["fields"],
        }
        for item in valid_rows[:PREVIEW_SAMPLE]
    ]

    return {
        "total_rows": len(raw_rows),
        "valid_rows": valid_rows,
        "sample": sample,
        "invalid_count": invalid_count,
        "duplicated_count": duplicated_count,
        "conflict_count": conflict_count,
        "blacklist_count": blacklist_count,
        "errors": errors[:ERROR_LIMIT],
    }


def preview(version: Any, token: str, mapping: Any) -> dict:
    result = evaluate(version, token, mapping)
    return {
        "total_rows": result["total_rows"],
        "valid_count": len(result["valid_rows"]),
        "invalid_count": result["invalid_count"],
        "duplicated_count": result["duplicated_count"],
        "conflict_count": result["conflict_count"],
        "blacklist_count": result["blacklist_count"],
        "sample": result["sample"],
        "errors": result["errors"][:PREVIEW_ERRORS],
    }


def prepare_batch(
    version: Any,
    token: str,
    mapping: Any,
    file_name: str,
    operator: str | None = None,
) -> dict:
    normalized = _normalize_version(version)
    normalize_mapping(normalized, mapping)
    path = _path_by_token(token)
    _, rows = _read_sheet(path, int((mapping or {}).get("header_row") or 1))
    batch_no = import_repo.next_batch_no()
    batch_id = import_repo.create_batch(
        batch_no=batch_no,
        file_name=file_name or path.name,
        version=normalized,
        total_rows=len(rows),
        operator=operator,
    )
    return {"id": batch_id, "batch_no": batch_no, "total_rows": len(rows)}


def _write_errors(batch_no: str, errors: list[dict]) -> str | None:
    if not errors:
        return None
    ERROR_DIR.mkdir(parents=True, exist_ok=True)
    path = ERROR_DIR / f"{batch_no}.json"
    path.write_text(
        json.dumps(errors[:ERROR_LIMIT], ensure_ascii=False), encoding="utf-8"
    )
    return str(path)


def execute_import(
    batch_id: int,
    version: str,
    token: str,
    mapping: dict,
    file_name: str,
    operator: str | None = None,
) -> None:
    global _running_batch
    if not _run_lock.acquire(blocking=False):
        import_repo.update_batch(batch_id, status="FAILED")
        _set_progress(batch_id, phase="failed", error="已有导入任务在执行")
        return

    _running_batch = batch_id
    try:
        _set_progress(batch_id, phase="parsing", processed=0, total=0)
        result = evaluate(version, token, mapping)
        valid_rows = result["valid_rows"]
        total = len(valid_rows)
        _set_progress(batch_id, phase="writing", processed=0, total=total)

        batch = import_repo.get_batch(batch_id) or {}
        batch_no = str(batch.get("batch_no") or "")
        contact_count = 0
        for start in range(0, total, WRITE_CHUNK):
            chunk = valid_rows[start : start + WRITE_CHUNK]
            contact_count += import_repo.write_rows(version, batch_no, chunk)
            _set_progress(
                batch_id,
                phase="writing",
                processed=min(start + WRITE_CHUNK, total),
                total=total,
            )

        if not total:
            status = "FAILED"
        elif (
            result["invalid_count"]
            or result["duplicated_count"]
            or result["conflict_count"]
        ):
            status = "PARTIAL"
        else:
            status = "SUCCESS"

        import_repo.update_batch(
            batch_id,
            total_rows=result["total_rows"],
            subject_count=total,
            contact_count=contact_count,
            duplicated_count=result["duplicated_count"],
            invalid_count=result["invalid_count"],
            conflict_count=result["conflict_count"],
            blacklist_count=result["blacklist_count"],
            error_file=_write_errors(batch_no, result["errors"]),
            status=status,
        )
        _set_progress(batch_id, phase="done", processed=total, total=total, status=status)
    except Exception as exc:  # noqa: BLE001
        log.exception("导入批次执行失败 batch=%s", batch_id)
        try:
            import_repo.update_batch(batch_id, status="FAILED")
        except Exception:  # noqa: BLE001
            log.exception("更新导入批次失败状态出错 batch=%s", batch_id)
        _set_progress(batch_id, phase="failed", processed=0, total=0, error=str(exc))
    finally:
        _path_by_token_silent(token)
        _running_batch = None
        _run_lock.release()


def _path_by_token_silent(token: str) -> None:
    try:
        _path_by_token(token).unlink()
    except (ValueError, OSError):
        return


def list_batches(page: int, size: int, status: str = "") -> dict:
    return import_repo.list_batches(page, size, status)


def batch_detail(batch_id: int) -> dict | None:
    batch = import_repo.get_batch(batch_id)
    if not batch:
        return None
    errors: list[dict] = []
    error_file = batch.get("error_file")
    if error_file:
        path = Path(str(error_file))
        if path.exists():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(loaded, list):
                    errors = loaded[:200]
            except (OSError, ValueError):
                log.warning("读取导入错误明细失败：%s", error_file)
    return {
        "batch": batch,
        "progress": get_progress(batch_id),
        "errors": errors,
    }


def get_mapping(version: Any) -> dict | None:
    normalized = _normalize_version(version)
    return import_repo.get_mapping(normalized)


def save_mapping(version: Any, mapping: Any, operator: str | None = None) -> dict:
    normalized = _normalize_version(version)
    normalized_mapping = normalize_mapping(normalized, mapping)
    return import_repo.save_mapping(normalized, normalized_mapping, operator)
