"""网页端上传 Excel 名单到一知外呼任务。

业务规则：
    - Excel 固定 Sheet「导入模板」，A 列「联系电话」，B 列「客户名」；
    - 只提交 phoneNumber / name / properties.subject_key；
    - 号码必须能在本地 customer_contact 匹配到唯一主体，匹配不到直接跳过；
    - 主体级、号码级、联系人禁拨三类黑名单命中跳过；
    - 每 10000 条一批调用一知 importCustomerAsync；
    - 异步执行，进度优先写 Redis，Redis 不可用时降级进程内字典。
"""

from __future__ import annotations

import copy
import io
import json
import logging
import math
import re
import threading
import time
import unicodedata
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

import xlrd
from openpyxl import Workbook, load_workbook

from app.clients import tanyibot_openapi
from app.core import cache
from app.core.blocklist import BLOCK_REASONS
from app.core.config import STATE_DIR
from app.core.ids import is_subject_key
from app.core.phone import normalize_phone
from app.repositories import aicc_list_repo

log = logging.getLogger("aicc_list_import")

SHEET_NAME = "导入模板"
HEADER_PHONE = "联系电话"
HEADER_NAME = "客户名"
ALLOWED_SUFFIXES = {".xlsx", ".xls"}
MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_IMPORT_ROWS = 500_000
MAX_BATCH_IMPORT = 500_000
SUBMIT_BATCH_SIZE = 10_000
SAMPLE_LIMIT = 20
STATE_TTL = 24 * 3600
WAIT_CONFIRM_TTL = 30 * 60

IMPORT_DIR = STATE_DIR / "aicc_list_imports"
_STATE_PREFIX = "aicc:list-import:"
_TOKEN_RE = re.compile(r"[0-9a-f]{32}")
_MOBILE_RE = re.compile(r"1\d{10}")
_LANDLINE_RE = re.compile(r"(?:0\d{2,3})?\d{7,8}")
_PRIVACY_RE = re.compile(r"[\d*]{7,32}")
_EXT_RE = re.compile(r"\d{1,6}")

_states: dict[str, dict] = {}
_state_lock = threading.RLock()
_active_token: str | None = None
_active_at: float = 0.0


# ---------------------------------------------------------------- 状态存取


def _now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _state_key(token: str) -> str:
    return f"{_STATE_PREFIX}{token}"


def _save(state: dict) -> None:
    state["updated_at"] = _now_text()
    with _state_lock:
        _states[state["token"]] = state
    cache.set_json(_state_key(state["token"]), state, STATE_TTL)


def _load(token: str) -> dict | None:
    data = cache.get_json(_state_key(token))
    if data is None:
        with _state_lock:
            local = _states.get(token)
            data = copy.deepcopy(local) if local else None
    return data if isinstance(data, dict) else None


def _update(token: str, **fields: Any) -> dict | None:
    state = _load(token)
    if state is None:
        return None
    state.update(fields)
    _save(state)
    return copy.deepcopy(state)


def _finish(token: str, status: str, *, message: str = "", error: str = "") -> None:
    state = _load(token)
    if state is None:
        return
    phase = {
        "DONE": "完成",
        "FAILED": "失败",
        "WAITING_CONFIRM": "等待确认",
        "SUBMITTING": "提交一知",
    }.get(status, state.get("phase") or "")
    state.update({"status": status, "phase": phase})
    if message:
        state["message"] = message
    if error:
        state["error"] = error
    _save(state)


def _release_active(token: str) -> None:
    global _active_token, _active_at
    with _state_lock:
        if _active_token == token:
            _active_token = None
            _active_at = 0.0


def _reserve_active() -> str:
    """预留全局唯一导入 token；同一时间只允许一个导入任务。"""
    global _active_token, _active_at
    with _state_lock:
        _purge_expired_active()
        if _active_token:
            active = _load(_active_token)
            if not active:
                raise ValueError("已有名单导入任务正在启动，请稍后再试")
            if active.get("status") in ("PARSING", "SUBMITTING"):
                raise ValueError("已有名单导入任务正在执行，请稍后再试")
            if active.get("status") == "WAITING_CONFIRM":
                raise ValueError("上一条名单仍在等待确认，请先提交或取消")
        token = uuid.uuid4().hex
        _active_token = token
        _active_at = time.time()
    return token


def _new_state(
    token: str,
    task_id: int,
    task_name: str,
    file_name: str,
    *,
    phase: str = "解析并匹配档案",
    total_rows: int = 0,
) -> dict:
    return {
        "token": token,
        "task_id": int(task_id),
        "task_name": str(task_name or "").strip(),
        "file_name": file_name,
        "status": "PARSING",
        "phase": phase,
        "counts": {
            "total_rows": int(total_rows),
            "valid_rows": 0,
            "matched": 0,
            "submitted": 0,
            "unmatched": 0,
            "invalid": 0,
            "duplicate": 0,
            "blocked": 0,
            "multi": 0,
        },
        "samples": {
            "unmatched": [],
            "multi": [],
            "blocked": [],
            "invalid": [],
        },
        "progress": {"processed": 0, "total": 0},
        "warnings": [],
        "batch_ids": [],
        "batches_total": 0,
        "batches_done": 0,
        "message": "",
        "error": "",
        "created_at": _now_text(),
        "created_ts": time.time(),
    }


def _purge_expired_active() -> None:
    """等待确认超过 30 分钟视为放弃，释放全局单任务锁。"""
    global _active_token, _active_at
    if not _active_token:
        return
    state = _load(_active_token)
    if not state:
        # 刚预留 token、状态尚未落盘的短暂窗口，不能当成过期任务
        if time.time() - _active_at < 60:
            return
        _active_token = None
        _active_at = 0.0
        return
    status = state.get("status")
    if status in ("PARSING", "SUBMITTING"):
        return
    if status == "WAITING_CONFIRM" and time.time() - _active_at < WAIT_CONFIRM_TTL:
        return
    _active_token = None
    _active_at = 0.0


# ---------------------------------------------------------------- 文件与模板


def _upload_path(token: str, suffix: str) -> Path:
    return IMPORT_DIR / f"{token}{suffix}"


def _payload_path(token: str) -> Path:
    return IMPORT_DIR / f"{token}.jsonl"


def _cleanup_files(token: str) -> None:
    for path in IMPORT_DIR.glob(f"{token}.*"):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            log.warning("清理名单导入临时文件失败：%s", path)


def cleanup() -> None:
    """启动清理：删除超过 24 小时的临时文件与内存状态。"""
    IMPORT_DIR.mkdir(parents=True, exist_ok=True)
    deadline = time.time() - STATE_TTL
    for path in IMPORT_DIR.iterdir():
        if not path.is_file():
            continue
        try:
            if path.stat().st_mtime < deadline:
                path.unlink()
        except OSError:
            log.warning("清理名单导入临时文件失败：%s", path)
    with _state_lock:
        for token, state in list(_states.items()):
            if float(state.get("created_ts") or 0) < deadline:
                _states.pop(token, None)


def template_bytes() -> bytes:
    """生成“导入模板”Excel（只有表头，不含示例数据）。"""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = SHEET_NAME
    sheet["A1"] = HEADER_PHONE
    sheet["B1"] = HEADER_NAME
    sheet.column_dimensions["A"].width = 22
    sheet.column_dimensions["B"].width = 18
    sheet.column_dimensions["A"].number_format = "@"
    sheet.column_dimensions["B"].number_format = "@"
    sheet["A2"].number_format = "@"
    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()
    return buffer.getvalue()


# ---------------------------------------------------------------- 号码与单元格


def _cell(row: Any, index: int) -> Any:
    try:
        return row[index]
    except (IndexError, TypeError):
        return None


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else str(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return str(value).strip()


def _compact(value: Any) -> str:
    text = unicodedata.normalize("NFKC", _cell_text(value))
    return re.sub(r"\s+", "", text)


def normalize_contact_phone(value: Any) -> tuple[str, bool]:
    """清洗并校验联系电话，返回 (提交号码, 是否有效)。

    支持：11 位手机号、带/不带区号固话、号码-1~6 位分机号；
    匹配不上手机/固话但为 7-32 位数字或 * 的，按隐私号放行。
    """
    text = unicodedata.normalize("NFKC", _cell_text(value)).strip()
    text = re.sub(r"\s+", "", text)
    if text.startswith("+"):
        text = text[1:]
    if text.startswith("86"):
        rest = text[2:]
        if rest.startswith("-"):
            rest = rest[1:]
        if _MOBILE_RE.fullmatch(rest):
            text = rest
    if not text:
        return "", False
    if text.count("-") > 1:
        return text, False

    if "-" in text:
        base, extension = text.split("-", 1)
        if not _EXT_RE.fullmatch(extension):
            return text, False
    else:
        base, extension = text, ""

    if _MOBILE_RE.fullmatch(base) or _LANDLINE_RE.fullmatch(base):
        return (f"{base}-{extension}" if extension else base), True
    if not extension and _PRIVACY_RE.fullmatch(text):
        return text, True
    return text, False


def _lookup_keys(phone: str) -> list[str]:
    """档案匹配使用主号码（去掉分机号）并去掉空格/横线。

    兼容 Excel 把带区号固话当数字存储、丢掉前导 0 的情况：对 10-11 位且
    不以 0/1 开头的号码，额外尝试补一个 0 再查库。
    """
    base = phone.split("-", 1)[0]
    key = normalize_phone(base)
    keys = [key]
    if (
        key
        and key.isdigit()
        and not key.startswith(("0", "1"))
        and 10 <= len(key) <= 11
    ):
        keys.append("0" + key)
    return keys


def _with_base(phone: str, base: str) -> str:
    if "-" in phone:
        return f"{base}-{phone.split('-', 1)[1]}"
    return base


def _normalize_name(value: str) -> str:
    text = unicodedata.normalize("NFKC", str(value or ""))
    return re.sub(r"\s+", "", text).casefold()


def _safe_name(value: Any) -> str:
    return _cell_text(value).strip()


# ---------------------------------------------------------------- Excel 读取


def _check_header(values: Any) -> None:
    phone = _compact(_cell(values, 0))
    name = _compact(_cell(values, 1))
    if phone != HEADER_PHONE or name != HEADER_NAME:
        raise ValueError(
            f"表头不正确：Sheet「{SHEET_NAME}」的 A1 必须是「{HEADER_PHONE}」，"
            f"B1 必须是「{HEADER_NAME}」"
        )


def _iter_xlsx(path: Path) -> Iterator[tuple[int, Any, Any]]:
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        if SHEET_NAME not in workbook.sheetnames:
            raise ValueError(f"未找到工作表「{SHEET_NAME}」，请使用标准模板")
        sheet = workbook[SHEET_NAME]
        rows = sheet.iter_rows(values_only=True)
        header = next(rows, None)
        if header is None:
            raise ValueError("模板为空，请填写表头与名单")
        _check_header(header)
        for row_no, row in enumerate(rows, start=2):
            yield row_no, _cell(row, 0), _cell(row, 1)
    finally:
        workbook.close()


def _iter_xls(path: Path) -> Iterator[tuple[int, Any, Any]]:
    book = xlrd.open_workbook(str(path))
    try:
        if SHEET_NAME not in book.sheet_names():
            raise ValueError(f"未找到工作表「{SHEET_NAME}」，请使用标准模板")
        sheet = book.sheet_by_name(SHEET_NAME)
        if sheet.nrows < 1:
            raise ValueError("模板为空，请填写表头与名单")
        _check_header(sheet.row_values(0))
        for index in range(1, sheet.nrows):
            row = sheet.row_values(index)
            yield index + 1, _cell(row, 0), _cell(row, 1)
    finally:
        book.release_resources()


def _iter_rows(path: Path, suffix: str) -> Iterator[tuple[int, Any, Any]]:
    if suffix == ".xls":
        yield from _iter_xls(path)
    else:
        yield from _iter_xlsx(path)


# ---------------------------------------------------------------- 匹配与提交


def _append_sample(samples: dict, key: str, item: dict) -> None:
    bucket = samples.setdefault(key, [])
    if len(bucket) < SAMPLE_LIMIT:
        bucket.append(item)


def _resolve_subject(
    rows: list[dict], excel_name: str
) -> tuple[str | None, str]:
    """返回 (subject_key, 结果类型)。结果类型：ok / unmatched / multi。"""
    groups: dict[str, list[dict]] = {}
    for row in rows:
        key = str(row.get("subject_key") or "").strip()
        if key:
            groups.setdefault(key, []).append(row)
    if not groups:
        return None, "unmatched"
    if len(groups) == 1:
        return next(iter(groups)), "ok"

    name = _normalize_name(excel_name)
    if not name:
        return None, "multi"

    by_contact = {
        key
        for key, contacts in groups.items()
        if any(_normalize_name(item.get("contact_name") or "") == name for item in contacts)
    }
    if len(by_contact) == 1:
        return next(iter(by_contact)), "ok"

    by_subject = {
        key
        for key, contacts in groups.items()
        if any(_normalize_name(item.get("subject_name") or "") == name for item in contacts)
    }
    if len(by_subject) == 1:
        return next(iter(by_subject)), "ok"
    return None, "multi"


def _block_reason(
    subject_key: str,
    lookup_keys: list[str],
    rows: list[dict],
    blocked_subjects: set[str],
    blocked_phones: set[str],
) -> str:
    if subject_key in blocked_subjects:
        return "主体黑名单"
    if any(key in blocked_phones for key in lookup_keys):
        return "号码黑名单"
    for row in rows:
        if str(row.get("subject_key") or "") != subject_key:
            continue
        reason = str(row.get("block_reason") or "").strip().upper()
        if reason in BLOCK_REASONS:
            return f"联系人禁拨（{reason}）"
    return ""


def _fallback_name(rows: list[dict], subject_key: str) -> str:
    for row in rows:
        if str(row.get("subject_key") or "") == subject_key and row.get("contact_name"):
            return str(row["contact_name"]).strip()
    for row in rows:
        if str(row.get("subject_key") or "") == subject_key and row.get("subject_name"):
            return str(row["subject_name"]).strip()
    return ""


def _match_chunk(
    token: str,
    buffer: list[tuple[int, str, str]],
    output,
    counts: dict,
    samples: dict,
) -> None:
    lookup_map = {item[1]: _lookup_keys(item[1]) for item in buffer}
    all_keys = [key for keys in lookup_map.values() for key in keys]
    contacts = aicc_list_repo.load_contacts(all_keys)

    subject_keys: list[str] = []
    for key in all_keys:
        for row in contacts.get(key, []):
            subject_key = str(row.get("subject_key") or "")
            if subject_key:
                subject_keys.append(subject_key)
    blocked_subjects = aicc_list_repo.load_blocked_subjects(subject_keys)
    blocked_phones = aicc_list_repo.load_blocked_phones(all_keys)

    for row_no, phone, excel_name in buffer:
        keys = lookup_map[phone]
        rows: list[dict] = []
        hit_keys: list[str] = []
        for key in keys:
            found = contacts.get(key, [])
            if found:
                rows.extend(found)
                hit_keys.append(key)
        subject_key, outcome = _resolve_subject(rows, excel_name)
        if outcome == "unmatched":
            counts["unmatched"] += 1
            _append_sample(samples, "unmatched", {"row": row_no, "phone": phone})
            continue
        if outcome == "multi" or not subject_key:
            counts["multi"] += 1
            _append_sample(
                samples,
                "multi",
                {
                    "row": row_no,
                    "phone": phone,
                    "subjects": len(
                        {
                            str(row.get("subject_key") or "")
                            for row in rows
                            if row.get("subject_key")
                        }
                    ),
                },
            )
            continue

        block = _block_reason(
            subject_key, keys, rows, blocked_subjects, blocked_phones
        )
        if block:
            counts["blocked"] += 1
            _append_sample(
                samples, "blocked", {"row": row_no, "phone": phone, "reason": block}
            )
            continue

        name = excel_name or _fallback_name(rows, subject_key)
        output_phone = phone
        if hit_keys and hit_keys[0] != keys[0]:
            output_phone = _with_base(phone, hit_keys[0])
        person: dict[str, Any] = {
            "phoneNumber": output_phone,
            "properties": {"subject_key": subject_key},
        }
        if name:
            person["name"] = name
        output.write(json.dumps(person, ensure_ascii=False) + "\n")
        counts["matched"] += 1

    output.flush()
    _update(
        token,
        counts=dict(counts),
        samples={key: list(value) for key, value in samples.items()},
        progress={"processed": counts["total_rows"], "total": 0},
    )


def _job_variable_warnings(task_id: int) -> list[str]:
    try:
        variables = tanyibot_openapi.get(
            "/apiOpen/v1/job/getJobProperties",
            params={"robotCallJobId": int(task_id)},
        )
    except Exception as exc:  # noqa: BLE001
        message = getattr(exc, "message", "") or str(exc)
        return [
            f"任务变量检查失败：{message}；本次仅提交 subject_key，"
            "未校验任务变量是否缺失"
        ]

    if isinstance(variables, dict):
        variables = (
            variables.get("list")
            or variables.get("variables")
            or variables.get("data")
            or []
        )
    if not isinstance(variables, list):
        return []

    names = [str(item).strip() for item in variables if str(item).strip()]
    if not names:
        return []
    preview = "、".join(names[:5])
    if len(names) > 5:
        preview += " 等"
    return [
        f"任务配置了 {len(names)} 个变量（{preview}），本次仅提交 subject_key，"
        "缺少变量的客户可能被一知过滤"
    ]


def _run_submit(token: str, payload: Path) -> None:
    state = _load(token)
    if state is None:
        return
    counts = dict(state.get("counts") or {})
    task_id = int(state.get("task_id") or 0)
    total = int(counts.get("matched") or 0)
    batches_total = max(1, math.ceil(total / SUBMIT_BATCH_SIZE)) if total else 0
    batch_ids: list[str] = []
    submitted = 0
    index = 0

    _update(
        token,
        status="SUBMITTING",
        phase="提交一知",
        batches_total=batches_total,
        batches_done=0,
        message=f"正在提交 0/{total}",
    )

    try:
        if not payload.exists():
            raise ValueError("待提交数据已过期，请重新上传")
        with payload.open("r", encoding="utf-8") as handle:
            while True:
                lines: list[str] = []
                for _ in range(SUBMIT_BATCH_SIZE):
                    line = handle.readline()
                    if not line:
                        break
                    line = line.strip()
                    if line:
                        lines.append(line)
                if not lines:
                    break
                index += 1
                persons = [json.loads(line) for line in lines]
                batch_id = f"{task_id}-{token[:8]}-{index:03d}"
                tanyibot_openapi.post(
                    "/apiOpen/v1/job/importCustomerAsync",
                    json_body={
                        "robotCallJobId": task_id,
                        "batchId": batch_id,
                        "customerPersons": persons,
                    },
                )
                submitted += len(persons)
                batch_ids.append(batch_id)
                counts["submitted"] = submitted
                _update(
                    token,
                    counts=dict(counts),
                    batch_ids=list(batch_ids),
                    batches_done=index,
                    message=f"已提交 {submitted}/{total}",
                )
    except Exception as exc:  # noqa: BLE001
        log.exception("名单提交一知失败 token=%s", token)
        message = getattr(exc, "message", "") or str(exc)
        _finish(
            token,
            "FAILED",
            error=message,
            message=(
                f"已提交 {submitted} 条，第 {index or 1} 批提交失败：{message}"
                if submitted
                else f"提交一知失败：{message}"
            ),
        )
        return

    _finish(token, "DONE", message=f"已提交 {submitted} 条，共 {len(batch_ids)} 批")


def _run_submit_only(token: str) -> None:
    try:
        _run_submit(token, _payload_path(token))
    except Exception:  # noqa: BLE001
        log.exception("名单提交线程异常 token=%s", token)
        _finish(token, "FAILED", error="提交线程异常，请重新上传")
    finally:
        state = _load(token)
        if state and state.get("status") in ("DONE", "FAILED"):
            _cleanup_files(token)
            _release_active(token)


def _parse_and_match(token: str, path: Path, suffix: str) -> None:
    state = _load(token)
    if state is None:
        return
    counts = dict(state.get("counts") or {})
    samples = copy.deepcopy(state.get("samples") or {})
    buffer: list[tuple[int, str, str]] = []
    seen: set[str] = set()

    with _payload_path(token).open("w", encoding="utf-8") as output:
        for row_no, phone_value, name_value in _iter_rows(path, suffix):
            phone_text = _safe_name(phone_value)
            name = _safe_name(name_value)
            if not phone_text and not name:
                continue

            counts["total_rows"] += 1
            if counts["total_rows"] > MAX_IMPORT_ROWS:
                raise ValueError(f"单次最多导入 {MAX_IMPORT_ROWS} 行")

            phone, valid = normalize_contact_phone(phone_value)
            if not valid:
                counts["invalid"] += 1
                _append_sample(
                    samples,
                    "invalid",
                    {"row": row_no, "phone": phone_text, "reason": "号码格式不正确"},
                )
                continue
            if phone in seen:
                counts["duplicate"] += 1
                continue
            seen.add(phone)
            counts["valid_rows"] += 1
            buffer.append((row_no, phone, name))

            if len(buffer) >= aicc_list_repo.CHUNK_SIZE:
                _match_chunk(token, buffer, output, counts, samples)
                buffer = []
                _update(
                    token,
                    counts=dict(counts),
                    progress={"processed": counts["total_rows"], "total": 0},
                )

        if buffer:
            _match_chunk(token, buffer, output, counts, samples)

    _update(
        token,
        counts=dict(counts),
        progress={"processed": counts["total_rows"], "total": counts["total_rows"]},
    )

    if counts["matched"] == 0:
        _finish(
            token,
            "DONE",
            message=(
                f"没有可提交的客户：共 {counts['total_rows']} 行，"
                "全部未入库、无效、重复或命中黑名单"
            ),
        )
        return

    warnings = _job_variable_warnings(int(state.get("task_id") or 0))
    if warnings:
        _update(token, warnings=warnings)
        _finish(token, "WAITING_CONFIRM", message="解析完成，请确认任务变量提示后提交")
        return

    _run_submit(token, _payload_path(token))


def _run_parse(token: str, path: Path, suffix: str) -> None:
    try:
        _parse_and_match(token, path, suffix)
    except Exception as exc:  # noqa: BLE001
        log.exception("名单解析失败 token=%s", token)
        message = getattr(exc, "message", "") or str(exc)
        _finish(token, "FAILED", error=message, message=f"名单解析失败：{message}")
    finally:
        state = _load(token)
        if state and state.get("status") in ("DONE", "FAILED"):
            _cleanup_files(token)
            _release_active(token)


# ---------------------------------------------------------------- 对外接口


def start_import(
    task_id: int, task_name: str, filename: str, content: bytes
) -> dict:
    """保存上传文件并启动后台解析；返回初始状态。"""
    suffix = Path(filename or "").suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise ValueError("仅支持 .xlsx / .xls 文件")
    if not content:
        raise ValueError("上传文件为空")
    if len(content) > MAX_FILE_BYTES:
        raise ValueError("文件不能超过 50MB")

    token = _reserve_active()

    try:
        IMPORT_DIR.mkdir(parents=True, exist_ok=True)
        path = _upload_path(token, suffix)
        path.write_bytes(content)
    except Exception:
        _release_active(token)
        raise

    state = _new_state(
        token,
        task_id,
        task_name,
        Path(filename).name,
    )

    _save(state)

    threading.Thread(
        target=_run_parse, args=(token, path, suffix), daemon=True
    ).start()
    return copy.deepcopy(state)


def _run_subject_import(token: str, task_id: int, subject_keys: list[str]) -> None:
    """把勾选的客户档案按主号码导入一知任务。"""
    try:
        state = _load(token)
        if state is None:
            return
        counts = dict(state.get("counts") or {})
        samples = copy.deepcopy(state.get("samples") or {})

        contacts_map = aicc_list_repo.load_contacts_by_subjects(subject_keys)
        candidates: list[tuple[int, str, str, str, dict]] = []
        for index, subject_key in enumerate(subject_keys, start=1):
            rows = contacts_map.get(subject_key, [])
            chosen = None
            for row in rows:
                if str(row.get("phone") or "").strip():
                    chosen = row
                    break
            if not chosen:
                counts["unmatched"] += 1
                _append_sample(
                    samples,
                    "unmatched",
                    {"row": index, "phone": "", "reason": "无有效号码"},
                )
                continue
            phone = str(chosen.get("phone") or "").strip()
            name = str(
                chosen.get("subject_name") or chosen.get("contact_name") or ""
            ).strip()
            candidates.append((index, subject_key, phone, name, chosen))
        counts["valid_rows"] = len(candidates)

        blocked_subjects = aicc_list_repo.load_blocked_subjects(subject_keys)
        blocked_phones = aicc_list_repo.load_blocked_phones(
            [item[2] for item in candidates]
        )

        seen: set[str] = set()
        with _payload_path(token).open("w", encoding="utf-8") as output:
            for index, subject_key, phone, name, chosen in candidates:
                reason = ""
                if subject_key in blocked_subjects:
                    reason = "主体黑名单"
                elif normalize_phone(phone) in blocked_phones:
                    reason = "号码黑名单"
                else:
                    contact_reason = str(chosen.get("block_reason") or "").strip().upper()
                    if contact_reason in BLOCK_REASONS:
                        reason = f"联系人禁拨（{contact_reason}）"
                if reason:
                    counts["blocked"] += 1
                    _append_sample(
                        samples,
                        "blocked",
                        {"row": index, "phone": phone, "reason": reason},
                    )
                    continue
                if phone in seen:
                    counts["duplicate"] += 1
                    continue
                seen.add(phone)

                person: dict[str, Any] = {
                    "phoneNumber": phone,
                    "properties": {"subject_key": subject_key},
                }
                if name:
                    person["name"] = name
                output.write(json.dumps(person, ensure_ascii=False) + "\n")
                counts["matched"] += 1

        counts["total_rows"] = len(subject_keys)
        _update(
            token,
            counts=dict(counts),
            samples={key: list(value) for key, value in samples.items()},
            progress={"processed": len(subject_keys), "total": len(subject_keys)},
        )

        if counts["matched"] == 0:
            _finish(
                token,
                "DONE",
                message=(
                    f"没有可提交的客户：共 {len(subject_keys)} 个，"
                    "全部无有效号码、命中黑名单或号码重复"
                ),
            )
            return

        warnings = _job_variable_warnings(int(task_id))
        if warnings:
            _update(token, warnings=warnings)
        _run_submit(token, _payload_path(token))
    except Exception as exc:  # noqa: BLE001
        log.exception("选中客户导入失败 token=%s", token)
        message = getattr(exc, "message", "") or str(exc)
        _finish(token, "FAILED", error=message, message=f"导入客户失败：{message}")
    finally:
        state = _load(token)
        if state and state.get("status") in ("DONE", "FAILED"):
            _cleanup_files(token)
            _release_active(token)


def start_subject_import(
    task_id: int, task_name: str, subject_keys: list[str]
) -> dict:
    """按选中的客户档案启动后台导入；返回初始状态。"""
    keys = [str(key or "").strip() for key in (subject_keys or [])]
    keys = [key for key in dict.fromkeys(keys) if is_subject_key(key)]
    if not keys:
        raise ValueError("请先选择有效的客户")

    token = _reserve_active()
    state = _new_state(
        token,
        task_id,
        task_name,
        f"选中客户 {len(keys)} 个",
        phase="匹配客户档案",
        total_rows=len(keys),
    )
    _save(state)

    threading.Thread(
        target=_run_subject_import,
        args=(token, int(task_id), keys),
        daemon=True,
    ).start()
    return copy.deepcopy(state)


def get_import(token: str) -> dict:
    value = str(token or "").strip()
    if not _TOKEN_RE.fullmatch(value):
        raise ValueError("导入任务标识不合法")
    state = _load(value)
    if not state:
        raise LookupError("导入任务不存在或已过期")
    return state


def confirm_import(token: str) -> dict:
    value = str(token or "").strip()
    if not _TOKEN_RE.fullmatch(value):
        raise ValueError("导入任务标识不合法")
    with _state_lock:
        state = _load(value)
        if not state:
            raise LookupError("导入任务不存在或已过期")
        if state.get("status") != "WAITING_CONFIRM":
            raise ValueError("当前状态不可提交")
        _active_at = time.time()
        state.update(
            {
                "status": "SUBMITTING",
                "phase": "提交一知",
                "message": "正在提交一知",
                "warnings": [],
            }
        )
        _save(state)

    threading.Thread(target=_run_submit_only, args=(value,), daemon=True).start()
    return copy.deepcopy(state)


def cancel_import(token: str) -> dict:
    value = str(token or "").strip()
    if not _TOKEN_RE.fullmatch(value):
        raise ValueError("导入任务标识不合法")
    with _state_lock:
        state = _load(value)
        if not state:
            raise LookupError("导入任务不存在或已过期")
        status = state.get("status")
        if status in ("PARSING", "SUBMITTING"):
            raise ValueError("任务执行中，暂时不能取消")
        if status != "WAITING_CONFIRM":
            raise ValueError("当前状态无需取消")
        state.update(
            {
                "status": "FAILED",
                "phase": "失败",
                "message": "已取消导入",
                "error": "用户取消",
            }
        )
        _save(state)

    _cleanup_files(value)
    _release_active(value)
    return copy.deepcopy(state)
