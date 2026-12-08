"""企业微信待办（机器人身份，经官方 `wecom-cli` 调用）。

为什么不用 HTTP：
    企业微信**没有**自建应用的待办 API（官方社区明确「暂不支持代办相关的
    api 接口」），待办只能以智能机器人身份操作；`wecom-cli` 就是这套能力的
    官方封装。CLI 走 HTTPS 调机器人接口，与 `run_wecom.py` 的长连接互不冲突。

长度口径（2026-12-01 真机实测）：
    `description` 上限 4000 **字节**（纯中文 ≈1333 字），超限是硬失败
    `40058 'description' 不合法，要求为 字符串长度 <= 4000`，不是静默截断。
    所以写入前统一按 UTF-8 字节截到 3800，留余量。

权限边界：
    机器人只能改「自己创建」的数据；派单待办必须由同一个机器人创建与更新。
"""

from __future__ import annotations

import json
import logging
import subprocess

from app.clients import wecom_auth
from app.core.textfmt import clip_bytes

log = logging.getLogger("wecom_todo")

# 官方上限 4000 字节，实现留 200 字节余量
DESC_LIMIT_BYTES = 4000
DESC_SAFE_BYTES = 3800
TITLE_SAFE_BYTES = 1000
DEFAULT_TIMEOUT = 20.0
AUTH_ERROR_MARKERS = ("AuthError", "需要授权", "893201", "893999")


class WecomTodoError(RuntimeError):
    """待办调用失败（CLI 不可用 / 授权失败 / 业务报错）。"""


def _parse_json(text: str) -> dict:
    """CLI 输出可能带 BOM 或前后提示，尽量取出第一个 JSON 对象。"""
    raw = str(text or "").lstrip("\ufeff").strip()
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        pass
    start = raw.find("{")
    if start < 0:
        return {}
    try:
        data = json.loads(raw[start:])
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}


def _unwrap(data: dict) -> dict:
    """CLI-Wrap 模式会把业务数据放在 result 里。"""
    inner = data.get("result")
    return inner if isinstance(inner, dict) else data


def _is_auth_error(text: str) -> bool:
    return any(marker in text for marker in AUTH_ERROR_MARKERS)


def _run_once(method: str, payload: dict, timeout: float) -> tuple[int, str]:
    cli = wecom_auth.cli_command()
    cmd = [
        *cli,
        "todo",
        *method.split(),
        "--json",
        json.dumps(payload, ensure_ascii=False),
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise WecomTodoError(f"企微待办调用超时（{timeout:.0f}s）：{method}") from exc
    except OSError as exc:
        raise WecomTodoError(f"企微待办调用失败：{exc}") from exc
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def _call(method: str, payload: dict, timeout: float = DEFAULT_TIMEOUT) -> dict:
    """执行一次 todo 调用；遇到授权失效自动重登并重试一次。"""
    code, out = _run_once(method, payload, timeout)

    if code != 0 and _is_auth_error(out):
        log.warning("企微待办调用未授权，尝试自动重登后重试：%s", out.strip()[:200])
        if wecom_auth.ensure_authorized(force=True):
            code, out = _run_once(method, payload, timeout)

    data = _unwrap(_parse_json(out))
    if code != 0:
        err = data.get("error") if isinstance(data.get("error"), dict) else {}
        detail = err.get("message") or out.strip()[:300] or f"exit={code}"
        raise WecomTodoError(f"企微待办 {method} 失败：{detail}")
    if isinstance(data.get("error"), dict):
        detail = data["error"].get("message") or "未知错误"
        raise WecomTodoError(f"企微待办 {method} 失败：{detail}")
    return data


def create(
    title: str,
    description: str = "",
    follower_ids: list[str] | None = None,
    deadline: dict | None = None,
    remind_at_deadline: bool = True,
) -> str:
    """创建待办并返回 todo_id；参与人为空时仅机器人自己持有。"""
    summary = clip_bytes(str(title or "").strip(), TITLE_SAFE_BYTES, "")
    if not summary:
        raise WecomTodoError("待办标题为空")

    item: dict = {
        "title": summary,
        "description": clip_bytes(str(description or ""), DESC_SAFE_BYTES),
        "remind_at_deadline": bool(remind_at_deadline),
    }
    followers = [str(uid).strip() for uid in (follower_ids or []) if str(uid).strip()]
    if followers:
        item["follower_ids"] = followers[:50]
    if isinstance(deadline, dict) and deadline.get("type") and deadline.get("value"):
        item["deadline"] = {
            "type": str(deadline["type"]),
            "value": str(deadline["value"]),
        }

    data = _call("create", {"items": [item]})
    items = data.get("items") or []
    first = items[0] if items and isinstance(items[0], dict) else {}
    todo_id = str(first.get("todo_id") or "")
    if not first.get("success", True) or not todo_id:
        detail = first.get("errmsg") or "未返回 todo_id"
        raise WecomTodoError(f"企微待办创建失败：{detail}")
    log.info(
        "企微待办已创建 todo_id=%s followers=%s 描述字节=%s",
        todo_id,
        followers or "-",
        len(str(description or "").encode("utf-8")),
    )
    return todo_id


def update(
    todo_id: str,
    description: str | None = None,
    title: str | None = None,
    followers: list[str] | None = None,
) -> None:
    """更新待办。

    注意：`followers` 是**全量替换**语义。传了就按传入值重建参与人列表，
    所以改写描述时要把原参与人一起带上；不传则不修改（实测）。
    """
    target = str(todo_id or "").strip()
    if not target:
        raise WecomTodoError("更新待办缺少 todo_id")

    item: dict = {"todo_id": target}
    if description is not None:
        item["description"] = clip_bytes(str(description), DESC_SAFE_BYTES)
    if title is not None:
        summary = clip_bytes(str(title).strip(), TITLE_SAFE_BYTES, "")
        if summary:
            item["title"] = summary
    if followers is not None:
        people = [str(uid).strip() for uid in followers if str(uid).strip()]
        item["followers"] = [{"userid": uid} for uid in people[:50]]

    data = _call("update", {"items": [item]})
    items = data.get("items") or []
    first = items[0] if items and isinstance(items[0], dict) else {}
    if first and first.get("success") is False:
        raise WecomTodoError(f"企微待办更新失败：{first.get('errmsg') or '未知错误'}")
    log.info(
        "企微待办已更新 todo_id=%s 描述字节=%s followers=%s",
        target,
        len(str(description or "").encode("utf-8")) if description is not None else "-",
        followers if followers is not None else "-",
    )


def get(todo_id: str) -> dict:
    """读取待办详情（title/description/followers/status），用于回读校验。"""
    target = str(todo_id or "").strip()
    if not target:
        return {}
    data = _call("get", {"items": [{"todo_id": target}]})
    items = data.get("items") or []
    return items[0] if items and isinstance(items[0], dict) else {}


def delete(todo_id: str) -> None:
    """删除待办（测试数据清理 / 派单撤回时使用）。"""
    target = str(todo_id or "").strip()
    if not target:
        raise WecomTodoError("删除待办缺少 todo_id")
    _call("delete", {"items": [{"todo_id": target}]})
    log.info("企微待办已删除 todo_id=%s", target)
