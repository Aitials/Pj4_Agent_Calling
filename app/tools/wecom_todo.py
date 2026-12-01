"""企微待办工具：按销售名单定位工号 → 建待办（机器人身份）。

与钉钉待办的差异：
    - 企微待办只能由机器人身份创建（自建应用没有待办 API），依赖 `wecom-cli`；
    - 参与人是全量列表，创建时一次给全，后续改动会整体替换；
    - 描述上限 4000 **字节**（纯中文≈1333 字），客户端工具层已按字节截断。

本期只支持 `sales_assignee` 名单内的销售，不依赖通讯录全量搜索权限。
"""

from __future__ import annotations

from datetime import datetime

from langchain_core.tools import tool

from app.clients import wecom_todo
from app.repositories import dispatch_repo
from app.repositories.customer_repo import DatabaseError


def _parse_due(text: str) -> dict | None:
    """把「YYYY-MM-DD[ HH:MM]」转成企微的 deadline 结构。"""
    text = (text or "").strip()
    if not text:
        return None
    for fmt, kind in (("%Y-%m-%d %H:%M", "datetime"), ("%Y-%m-%d", "date")):
        try:
            datetime.strptime(text, fmt)
        except ValueError:
            continue
        return {"type": kind, "value": text if kind == "datetime" else text[:10]}
    return None


def _resolve_assignee(assignee: str) -> tuple[str, str, str]:
    """返回 (工号, 展示名, 错误提示)；错误提示非空表示解析失败。"""
    text = (assignee or "").strip()
    if not text:
        return "", "", "请指定负责人（销售姓名或企微工号）。"
    if text.isdigit():
        return text, text, ""
    try:
        rows = dispatch_repo.find_sales_by_name(text, channel="wecom")
    except DatabaseError as exc:
        return "", "", f"查询销售名单失败：{exc}"
    if not rows:
        return "", "", (
            f"销售名单里没有找到「{text}」，或该销售还没配置企微 ID。"
            "请让管理员先维护 sales_assignee.wecom_open_id（机器人维度 ID，wot 开头）。"
        )
    if len(rows) > 1:
        candidates = "\n".join(
            f"- {row.get('name') or '-'}（工号 {row.get('user_id')}）"
            for row in rows[:10]
        )
        return "", "", f"「{text}」命中多个销售，请改用工号指定：\n{candidates}"
    row = rows[0]
    return str(row.get("user_id") or ""), str(row.get("name") or text), ""


@tool(parse_docstring=True)
def create_wecom_todo(
    summary: str,
    assignee: str,
    description: str = "",
    due: str = "",
) -> str:
    """创建企业微信待办并派发给销售（真实写入）。

    何时使用：用户明确要求给某个销售建待办/提醒，并说明了要做什么。
    不要使用：只是发消息、只是口头提醒、负责人不明确；重名时先让用户确认，不要猜人。
    副作用：会以机器人身份创建真实待办并分派给该销售；描述按字节截断到 4000 以内。
    返回：待办 ID；找不到人或重名时返回候选列表。

    Args:
        summary: 待办标题，必填。
        assignee: 负责人，销售姓名或企微明文工号。
        description: 待办描述，可选；纯文本，建议不超过 1300 个汉字。
        due: 截止时间，可选；格式「YYYY-MM-DD HH:MM」或「YYYY-MM-DD」。
    """
    summary = (summary or "").strip()
    if not summary:
        return "待办标题不能为空。"

    deadline = _parse_due(due)
    if due and deadline is None:
        return "无法解析截止时间，请使用「YYYY-MM-DD HH:MM」或「YYYY-MM-DD」。"

    user_id, name_label, error = _resolve_assignee(assignee)
    if error:
        return error

    try:
        todo_id = wecom_todo.create(
            summary,
            description=(description or "").strip(),
            follower_ids=[user_id],
            deadline=deadline,
        )
    except wecom_todo.WecomTodoError as exc:
        return f"待办创建失败：{exc}"

    if not todo_id:
        return "待办创建失败：未返回 todo_id。"

    lines = [
        f"✅ 待办已创建并派发给 {name_label}",
        f"标题：{summary}",
        f"待办 ID：{todo_id}",
    ]
    if deadline:
        lines.append(f"截止时间：{deadline['value']}")
    return "\n".join(lines)
