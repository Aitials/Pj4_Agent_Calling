"""企业微信（智能机器人）任务卡片构造。

与飞书 / 钉钉模块保持同名函数，流程层通过 `app.cards.cards` 代理调用。
只实现本期支持的能力：状态查询、启动、暂停、确认与结果展示。
**创建任务暂不支持**（企业微信无输入控件），对应函数返回一张说明卡。

已由真机探针确认（2026-11-30）：
- 回调数据在 `body.event.template_card_event`；
- `multiple_interaction` 支持多选择组，选项结果在
  `selected_items.selected_item[].option_ids.option_id`；
- 交互卡之间可以原地更新，但 `text_notice` 不能作为更新目标（40058）。
"""

from __future__ import annotations

import uuid
from typing import Any

# 选项常量复用飞书模块，避免两套数据漂移
from app.cards.aicc_task_cards import (  # noqa: F401
    DAYS_OPTIONS,
    ORDER_TYPE_OPTIONS,
    STATUS_FILTER_OPTIONS,
)
from app.core import aicc_enums

# text_notice 必须携带 card_action，缺失会报 42045（阶段 2 实测）
CARD_ACTION = {"type": 1, "url": "https://work.weixin.qq.com/"}
# 各字段保守截断，避免超长触发平台参数校验
_OVERVIEW_LIMIT = 480
# 企微 markdown content 上限 4096 字节（UTF-8），留余量防平台拒发
_WECOM_MD_LIMIT = 4000
_TITLE_LIMIT = 30
_DESC_LIMIT = 60
_OPTION_TEXT_LIMIT = 20
_ITEM_VALUE_LIMIT = 30
_JOB_OPTION_LIMIT = 20


def _card_id() -> str:
    """每张卡一个唯一 task_id；token 走按钮 key，不塞进 task_id。"""
    return uuid.uuid4().hex[:20]


def _title(title: str, desc: str = "") -> dict:
    data = {"title": _clip(str(title or "-"), _TITLE_LIMIT)}
    if desc:
        # 卡片 desc 是单行，多行内容用分隔符压平
        data["desc"] = _clip(str(desc).replace("\n", "；"), _DESC_LIMIT)
    return data


def _options(pairs, default: Any = None) -> list[dict]:
    options = []
    for value, label in pairs:
        item = {"id": str(value), "text": str(label)}
        if default is not None and str(value) == str(default):
            item["is_checked"] = True
        options.append(item)
    return options


def _select_card(
    *,
    title: str,
    desc: str,
    questions: list[dict],
    submit_key: str,
) -> dict:
    return {
        "card_type": "multiple_interaction",
        "task_id": _card_id(),
        "main_title": _title(title, desc),
        "select_list": questions,
        "submit_button": {"text": "提交", "key": submit_key},
    }


def _button_card(
    *,
    title: str,
    desc: str = "",
    text: str = "",
    buttons: list[dict],
) -> dict:
    card: dict = {
        "card_type": "button_interaction",
        "task_id": _card_id(),
        "main_title": _title(title, desc),
        "button_list": buttons,
    }
    if text:
        card["sub_title_text"] = text
    return card


def _text_notice(*, title: str, desc: str = "", text: str = "") -> dict:
    card: dict = {
        "card_type": "text_notice",
        "main_title": _title(title, desc),
        "card_action": dict(CARD_ACTION),
    }
    if text:
        card["sub_title_text"] = text
    return card


def _clip(text: str, limit: int = _OVERVIEW_LIMIT) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _clip_bytes(text: str, limit: int = _WECOM_MD_LIMIT) -> str:
    """按 UTF-8 字节截断，回退到完整字符边界，避免切断多字节中文。"""
    data = text.encode("utf-8")
    if len(data) <= limit:
        return text
    cut = limit
    while cut > 0 and (data[cut] & 0xC0) == 0x80:
        cut -= 1
    return data[:cut].decode("utf-8", errors="ignore")


def _status_color(status: str) -> str:
    """映射企微 markdown 内置字体色：运行中绿、已结束灰、其余橙红。"""
    code = (status or "").strip().upper()
    if not code:
        return ""
    if code in aicc_enums.ACTIVE_TASK_STATUSES or code in aicc_enums.RUNNING_TASK_STATUSES:
        return "info"
    if code in aicc_enums.ENDED_TASK_STATUSES:
        return "comment"
    return "warning"


def _unsupported() -> dict:
    return _text_notice(
        title="企业微信暂不支持创建任务",
        desc="请改用飞书或钉钉创建外呼任务；企业微信渠道当前支持查询、启动与暂停。",
    )


def _job_label(job: dict, limit: int = _OPTION_TEXT_LIMIT) -> str:
    name = str(job.get("name") or "-")
    status = str(job.get("status_label") or job.get("status") or "-")
    text = f"{name}（{status}）"
    return text if len(text) <= limit else text[: limit - 1] + "…"


# ---------------------------------------------------------------------------
# 状态查询：筛选 → 任务选择 → 概况
# ---------------------------------------------------------------------------


def build_status_filter(*, token: str, error: str = "") -> dict:
    desc = "选择筛选条件后点「提交」；已归档任务默认不展示。"
    if error:
        desc = f"⚠️ {error}"
    questions = [
        {
            "question_key": "status_filter",
            "title": "任务状态",
            "option_list": _options(STATUS_FILTER_OPTIONS, "ALL"),
        },
        {
            "question_key": "order_type",
            "title": "排序方式",
            "option_list": _options(ORDER_TYPE_OPTIONS, "CREATE_TIME"),
        },
        {
            "question_key": "days",
            "title": "创建时间范围",
            "option_list": _options(DAYS_OPTIONS, "15"),
        },
    ]
    return _select_card(
        title="任务运行概况 · 筛选",
        desc=_clip(desc, 120),
        questions=questions,
        submit_key=f"task_status_query|{token}",
    )


def build_status_list(
    *,
    token: str,
    jobs: list[dict],
    page: int,
    page_size: int = 10,
    filters_text: str = "",
) -> dict:
    """任务选择卡：一次最多列 20 个任务，超出时提示用筛选缩小范围。

    企业微信交互卡按钮数量有限，因此不按飞书那样每行一个按钮，
    而是收敛成一张「选择任务」的下拉卡；页码参数仅为接口兼容而保留。
    """
    rows = list(jobs or [])
    if not rows:
        return _text_notice(title="任务运行概况", desc="没有符合条件的任务。")

    shown = rows[:_JOB_OPTION_LIMIT]
    lines = []
    if filters_text:
        lines.append(filters_text)
    summary = f"共 {len(rows)} 个任务"
    if len(rows) > len(shown):
        summary += f"，仅显示前 {len(shown)} 个，请用筛选缩小范围"
    lines.append(summary)

    question = {
        "question_key": "job_pick",
        "title": "选择任务查看概况",
        "option_list": [
            {"id": str(job.get("id")), "text": _job_label(job)} for job in shown
        ],
    }
    return _select_card(
        title="任务运行概况 · 选择任务",
        desc=_clip("\n".join(lines), 200),
        questions=[question],
        submit_key=f"task_status_pick|{token}",
    )


def build_status_overview(*, token: str, overview: dict) -> dict:
    progress = overview.get("progress") or {}
    call = overview.get("call") or {}
    config = overview.get("config") or {}
    hints = overview.get("hints") or []

    state = f"状态：{overview.get('status_label') or '-'}（{overview.get('status') or '-'}）"
    if overview.get("ended"):
        state += " · 已结束"

    lines = [
        state,
        f"客户进度：{progress.get('completed', 0)} / {progress.get('total', 0)}"
        f"（{float(progress.get('percent') or 0):.1f}%）· 已过滤 {progress.get('filtered', 0)}",
        f"最近外呼：{call.get('last_call_date') or '-'}",
        f"呼叫量：{call.get('total', 0)} 通 · 接通 {call.get('answered', 0)} 通"
        f"（{float(call.get('rate') or 0):.2f}%）",
        f"平均通话：{float(call.get('avg_duration') or 0):.0f} 秒"
        f" · 挂断率 {float(call.get('hangup_rate') or 0):.2f}%"
        f" · A/B 占比 {float(call.get('ab_ratio') or 0):.2f}%",
    ]

    intents = overview.get("intents") or []
    if intents:
        lines.append(
            "意向：" + " · ".join(
                f"{item.get('name')} {item.get('count')} 个（{float(item.get('share') or 0):.1f}%）"
                for item in intents
            )
        )
    else:
        lines.append("意向：暂无已分类意向")

    if config.get("next_start"):
        lines.append(f"下次启动：{config['next_start']}")
    lines.append(
        f"话术：{config.get('dialog_flow') or '-'} · 线路：{config.get('lines') or '-'}"
    )
    lines.append(
        f"并发/BOT：{config.get('concurrency', 0)} / {config.get('robot_count', 0)}"
        f" · 时段：{config.get('daily') or '-'}（{config.get('days') or '-'}）"
    )
    if hints:
        lines.append("异常提示：" + "；".join(str(item) for item in hints))
    lines.append(f"数据时间 {overview.get('fetched_at') or '-'}（缓存不超过 60 秒）")

    return _text_notice(
        title=f"{overview.get('name') or '-'} · 运行概况",
        text=_clip("\n".join(lines)),
    )


def build_status_overview_md(*, overview: dict) -> str:
    """把运行概况渲染成企微 markdown 文本。

    卡片 sub_title_text 有「最多 8 行」渲染上限，长概况会被平台截断；
    markdown 消息无行数限制（仅 4096 字节上限），且支持标题/粗体/颜色，
    因此概况改走 markdown 发送。字段与卡片版 build_status_overview 保持一致。
    """
    progress = overview.get("progress") or {}
    call = overview.get("call") or {}
    config = overview.get("config") or {}
    hints = overview.get("hints") or []

    status_label = overview.get("status_label") or "-"
    status = overview.get("status") or "-"
    state_text = f"{status_label}（{status}）"
    if overview.get("ended"):
        state_text += " · 已结束"
    color = _status_color(overview.get("status"))
    if color:
        state_line = f"**状态**：<font color=\"{color}\">{state_text}</font>"
    else:
        state_line = f"**状态**：{state_text}"

    lines = [
        f"# {overview.get('name') or '-'} · 运行概况",
        "",
        state_line,
        f"**客户进度**：{progress.get('completed', 0)} / {progress.get('total', 0)}"
        f"（{float(progress.get('percent') or 0):.1f}%）· 已过滤 {progress.get('filtered', 0)}",
        f"**最近外呼**：{call.get('last_call_date') or '-'}",
        f"**呼叫量**：{call.get('total', 0)} 通 · 接通 {call.get('answered', 0)} 通"
        f"（{float(call.get('rate') or 0):.2f}%）",
        f"**平均通话**：{float(call.get('avg_duration') or 0):.0f} 秒"
        f" · 挂断率 {float(call.get('hangup_rate') or 0):.2f}%"
        f" · A/B 占比 {float(call.get('ab_ratio') or 0):.2f}%",
    ]

    intents = overview.get("intents") or []
    if intents:
        lines.append(
            "**意向**：" + " · ".join(
                f"{item.get('name')} {item.get('count')} 个（{float(item.get('share') or 0):.1f}%）"
                for item in intents
            )
        )
    else:
        lines.append("**意向**：暂无已分类意向")

    if config.get("next_start"):
        lines.append(f"**下次启动**：{config['next_start']}")
    lines.append(
        f"**话术**：{config.get('dialog_flow') or '-'} · **线路**：{config.get('lines') or '-'}"
    )
    lines.append(
        f"**并发/BOT**：{config.get('concurrency', 0)} / {config.get('robot_count', 0)}"
        f" · **时段**：{config.get('daily') or '-'}（{config.get('days') or '-'}）"
    )
    if hints:
        lines.append(
            "**异常提示**：<font color=\"warning\">"
            + "；".join(str(item) for item in hints)
            + "</font>"
        )
    lines.append(
        f"**数据时间**：{overview.get('fetched_at') or '-'}（缓存不超过 60 秒）"
    )

    return _clip_bytes("\n".join(lines), _WECOM_MD_LIMIT)


# ---------------------------------------------------------------------------
# 启动 / 暂停：任务选择 → 确认 → 结果
# ---------------------------------------------------------------------------


def _job_select(
    *,
    token: str,
    jobs: list[dict],
    error: str,
    action: str,
    title: str,
    empty_hint: str,
    refresh_kind: str,
) -> dict:
    rows = list(jobs or [])
    if not rows:
        return _button_card(
            title=title,
            desc=_clip(error or empty_hint, 120),
            buttons=[
                {
                    "text": "刷新任务列表",
                    "key": f"task_form_refresh|{token}|{refresh_kind}",
                    "style": 1,
                }
            ],
        )

    desc = error or "选择任务后点「提交」，下一步会二次确认。"
    return _select_card(
        title=title,
        desc=_clip(desc, 120),
        questions=[
            {
                "question_key": "robot_call_job_id_select",
                "title": "选择要操作的任务",
                "option_list": [
                    {"id": str(job.get("id")), "text": _job_label(job)}
                    for job in rows[:_JOB_OPTION_LIMIT]
                ],
            }
        ],
        submit_key=f"{action}|{token}",
    )


def build_start_form(*, token: str, jobs: list[dict], error: str = "") -> dict:
    return _job_select(
        token=token,
        jobs=jobs,
        error=error,
        action="task_start_step1",
        title="启动外呼任务",
        empty_hint="没有可启动的任务，可稍后刷新重试。",
        refresh_kind="start",
    )


def build_pause_form(*, token: str, jobs: list[dict], error: str = "") -> dict:
    return _job_select(
        token=token,
        jobs=jobs,
        error=error,
        action="task_pause_step1",
        title="暂停外呼任务",
        empty_hint="没有运行中的任务，可稍后刷新重试。",
        refresh_kind="pause",
    )


_CONFIRM_TITLES = {
    "create": "确认创建外呼任务",
    "start": "确认启动外呼任务",
    "pause": "确认暂停外呼任务",
}
_CONFIRM_ACTIONS = {
    "create": "task_create_confirm",
    "start": "task_start_confirm",
    "pause": "task_pause_confirm",
}


def build_task_confirm(*, token: str, kind: str, fields: list[tuple[str, Any]]) -> dict:
    if kind not in _CONFIRM_ACTIONS or kind == "create":
        return _unsupported()
    # 企微 button_interaction 的 horizontal_content_list 会触发 42035
    # （数组长度校验），确认卡改为把字段压进 sub_title_text，彻底规避。
    lines = [
        f"{label}：{_clip(str(value if value not in (None, '') else '-'), _ITEM_VALUE_LIMIT)}"
        for label, value in fields
    ]
    desc = "确认后才会真正提交到一知平台。"
    if kind == "pause":
        desc += "暂停为软暂停：当前正在跑的通话结束后才会生效。"
    return _button_card(
        title=_CONFIRM_TITLES[kind],
        desc=_clip(desc, 120),
        text=_clip("\n".join(lines), 300),
        buttons=[
            {"text": "取消", "key": f"task_form_cancel|{token}", "style": 2},
            {"text": "确认执行", "key": f"{_CONFIRM_ACTIONS[kind]}|{token}", "style": 1},
        ],
    )


# ---------------------------------------------------------------------------
# 通用展示
# ---------------------------------------------------------------------------


def build_result(title: str, content: str, ok: bool = True) -> dict:
    return _text_notice(title=title, text=_clip(str(content or "-")))


def build_processing(text: str = "正在处理，请稍候…") -> dict:
    return _text_notice(title="处理中", text=text)


def build_action_ack(card_type: str, desc: str = "正在处理，请稍候…") -> dict:
    """点击后 5 秒内的回声卡：与来源卡同类型，避免 40058。"""
    key = "ack_noop"
    if card_type == "multiple_interaction":
        return _select_card(
            title="已收到",
            desc=desc,
            questions=[
                {
                    "question_key": "ack",
                    "title": "状态",
                    "option_list": [{"id": "ok", "text": "已提交", "is_checked": True}],
                }
            ],
            submit_key=key,
        )
    if card_type == "vote_interaction":
        return {
            "card_type": "vote_interaction",
            "main_title": _title("已收到", desc),
            "checkbox": {
                "question_key": "ack",
                "mode": 1,
                "option_list": [{"id": "ok", "text": "已提交", "is_checked": True}],
            },
            "submit_button": {"text": "已提交", "key": key},
        }
    return _button_card(
        title="已收到",
        desc=desc,
        buttons=[{"text": "处理中", "key": key, "style": 2}],
    )


# ---------------------------------------------------------------------------
# 企微暂不支持：创建任务（保持函数名与飞书一致，避免代理层缺方法）
# ---------------------------------------------------------------------------


def build_create_form_step1(**_kwargs: Any) -> dict:
    return _unsupported()


def build_create_form_step2(**_kwargs: Any) -> dict:
    return _unsupported()


__all__ = [
    "DAYS_OPTIONS",
    "ORDER_TYPE_OPTIONS",
    "STATUS_FILTER_OPTIONS",
    "build_action_ack",
    "build_create_form_step1",
    "build_create_form_step2",
    "build_pause_form",
    "build_processing",
    "build_result",
    "build_start_form",
    "build_status_filter",
    "build_status_list",
    "build_status_overview",
    "build_status_overview_md",
    "build_task_confirm",
]
