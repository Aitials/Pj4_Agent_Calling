"""企微派单链路离线自检：路由、待办降级、字节截断、分析写入、工具集。

不连数据库、不发真实请求、不调 CLI；全部通过假对象验证参数与状态流转。

用法：
    .venv\\Scripts\\python.exe scripts\\selftest_wecom_dispatch.py
"""

from __future__ import annotations

import pathlib
import sys

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

import run_notifier  # noqa: E402
from app.clients import wecom_api, wecom_auth, wecom_todo  # noqa: E402
from app.core.textfmt import clip_bytes  # noqa: E402
from app.tools import WECOM_TOOLS, tools_for  # noqa: E402

_failures: list[str] = []


def _check(name: str, ok: bool, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"（{detail}）" if detail else ""))
    if not ok:
        _failures.append(name)


class _Patcher:
    """临时替换模块属性，结束后统一还原。"""

    def __init__(self) -> None:
        self._saved: list[tuple[object, str, object]] = []

    def set(self, obj, name: str, value) -> None:
        self._saved.append((obj, name, getattr(obj, name)))
        setattr(obj, name, value)

    def restore(self) -> None:
        for obj, name, value in reversed(self._saved):
            setattr(obj, name, value)


def _record(record_id: str = "rec-1") -> dict:
    return {
        "record_id": record_id,
        "company_name": "测试客户",
        "customer_phone": "13800000000",
        "customer_name": "测试客户",
        "supplier_level": "高意向",
        "intent_level_code": "HIGH",
        "analysis_basis": "明确要报价",
        "customer_concern": "价格",
        "call_time": None,
        "duration": 30,
        "record_url": "",
        "asr_transcript": "",
        "credit_code": "91110000TEST",
    }


def _notice(**overrides) -> dict:
    notice = {
        "id": 21,
        "trigger_record_id": "rec-1",
        "assignee_open_id": "wot7zRQgAAJ8JsWHN8OYNC8L_3Xh03-Q",
        "assignee_name": "张三",
        "channel": "wecom",
        "company_name": "测试客户",
        "trigger_phone": "13800000000",
        "retry_count": 0,
        "analysis_retry_count": 0,
        "todo_id": "",
    }
    notice.update(overrides)
    return notice


def test_clip_bytes() -> None:
    text = "中" * 2000
    clipped = clip_bytes(text, 3800)
    size = len(clipped.encode("utf-8"))
    _check("clip_bytes 按字节截断", size <= 3800, f"{size} 字节")
    _check("clip_bytes 不切坏多字节字符", clipped.endswith("…") and "�" not in clipped)
    _check("clip_bytes 未超限时原样返回", clip_bytes("abc", 100) == "abc")


def test_todo_payloads() -> None:
    captured: list[tuple[str, dict]] = []

    def fake_call(method, payload, timeout=20.0):
        captured.append((method, payload))
        if method == "create":
            return {"items": [{"success": True, "todo_id": "tdt-fake"}]}
        return {"items": [{"success": True}]}

    p = _Patcher()
    try:
        p.set(wecom_todo, "_call", fake_call)
        todo_id = wecom_todo.create(
            "高意向客户跟进｜测试客户", "中" * 2000, ["u-1"]
        )
        item = captured[0][1]["items"][0]
        body = item.get("description", "")
        _check("create 返回 todo_id", todo_id == "tdt-fake")
        _check("create 参与者写入 follower_ids", item.get("follower_ids") == ["u-1"])
        _check(
            "create 描述按字节截断到 3800",
            len(body.encode("utf-8")) <= 3800,
            f"{len(body.encode('utf-8'))} 字节",
        )

        captured.clear()
        wecom_todo.update(
            "tdt-fake", description="简报正文", followers=["u-1"]
        )
        item = captured[0][1]["items"][0]
        _check(
            "update 回填 followers",
            item.get("followers") == [{"userid": "u-1"}],
        )
        _check("update 带 todo_id", item.get("todo_id") == "tdt-fake")

        captured.clear()
        wecom_todo.update("tdt-fake", description="只改描述")
        _check(
            "update 未传 followers 时不出现在请求体",
            "followers" not in captured[0][1]["items"][0],
        )
    finally:
        p.restore()


def test_route() -> None:
    p = _Patcher()
    calls: dict = {}
    try:
        p.set(run_notifier, "send_wecom_one", lambda n, r: calls.setdefault("wecom", n))
        p.set(run_notifier, "send_dingtalk_one", lambda n, r: calls.setdefault("dingtalk", n))
        p.set(run_notifier, "send_one", lambda n, r: calls.setdefault("feishu", n))
        run_notifier.send_notice(_notice(), 3)
        run_notifier.send_notice(_notice(channel="dingtalk"), 3)
        run_notifier.send_notice(_notice(channel="feishu"), 3)
    finally:
        p.restore()
    _check("wecom 记录走企微分支", calls.get("wecom", {}).get("channel") == "wecom")
    _check("dingtalk 记录仍走钉钉分支", calls.get("dingtalk", {}).get("channel") == "dingtalk")
    _check("feishu 记录仍走飞书分支", calls.get("feishu", {}).get("channel") == "feishu")


def test_send_happy() -> None:
    captured: dict = {"sent": [], "marks": [], "errors": []}
    p = _Patcher()
    try:
        p.set(run_notifier.call_record_repo, "get_call_record", lambda rid: _record(rid))
        p.set(wecom_auth, "ensure_authorized", lambda force=False: True)

        def fake_create(
            title, desc, followers, deadline=None, remind_at_deadline=True
        ) -> str:
            captured["create"] = {
                "title": title,
                "desc": desc,
                "followers": followers,
            }
            return "tdt-ok"

        p.set(wecom_todo, "create", fake_create)
        p.set(
            wecom_api,
            "send_app_markdown",
            lambda uid, text: captured["sent"].append((uid, text)) or {"msgid": "m1"},
        )
        p.set(
            run_notifier.dispatch_repo,
            "mark_sent",
            lambda nid, guid, mid, todo_id=None: captured["marks"].append(
                {"id": nid, "todo_id": todo_id}
            ),
        )
        p.set(
            run_notifier.dispatch_repo,
            "set_notice_error",
            lambda nid, msg: captured["errors"].append(msg),
        )
        ok = run_notifier.send_wecom_one(_notice(), 3)
    finally:
        p.restore()

    _check("企微派单返回成功", ok is True)
    _check("建待办时带销售工号", captured.get("create", {}).get("followers") == [
        "wot7zRQgAAJ8JsWHN8OYNC8L_3Xh03-Q"
    ])
    _check("待办标题含企业名", "高意向客户跟进" in captured.get("create", {}).get("title", ""))
    _check("待办描述含通话记录号", "rec-1" in captured.get("create", {}).get("desc", ""))
    _check("发出的应用消息 ≤1900 字节", all(
        len(text.encode("utf-8")) <= 1900 for _, text in captured["sent"]
    ))
    _check("mark_sent 写回 todo_id", captured["marks"] and captured["marks"][0]["todo_id"] == "tdt-ok")
    _check("成功路径不写 error_msg", captured["errors"] == [])


def test_send_degrade_todo_failed() -> None:
    captured: dict = {"sent": [], "marks": [], "errors": []}
    p = _Patcher()
    try:
        p.set(run_notifier.call_record_repo, "get_call_record", lambda rid: _record(rid))
        p.set(wecom_auth, "ensure_authorized", lambda force=False: True)

        def boom(*args, **kwargs):
            raise wecom_todo.WecomTodoError("模拟 CLI 失败")

        p.set(wecom_todo, "create", boom)
        p.set(
            wecom_api,
            "send_app_markdown",
            lambda uid, text: captured["sent"].append(text) or {"msgid": "m2"},
        )
        p.set(
            run_notifier.dispatch_repo,
            "mark_sent",
            lambda nid, guid, mid, todo_id=None: captured["marks"].append(todo_id),
        )
        p.set(
            run_notifier.dispatch_repo,
            "set_notice_error",
            lambda nid, msg: captured["errors"].append(msg),
        )
        ok = run_notifier.send_wecom_one(_notice(), 3)
    finally:
        p.restore()

    _check("待办失败仍返回成功（降级）", ok is True)
    _check("降级时仍发出应用消息", len(captured["sent"]) == 1)
    _check("降级文案提示待办未创建", "待办暂未创建" in (captured["sent"][0] if captured["sent"] else ""))
    _check("降级时 mark_sent 不带 todo_id", captured["marks"] == [None])
    _check("降级原因写入 error_msg", captured["errors"] and "todo_failed" in captured["errors"][0])


def test_send_auth_failed() -> None:
    captured: dict = {"created": False, "sent": 0}
    p = _Patcher()
    try:
        p.set(run_notifier.call_record_repo, "get_call_record", lambda rid: _record(rid))
        p.set(wecom_auth, "ensure_authorized", lambda force=False: False)
        p.set(
            wecom_todo,
            "create",
            lambda *a, **k: captured.update(created=True) or "x",
        )
        p.set(
            wecom_api,
            "send_app_markdown",
            lambda uid, text: captured.update(sent=captured["sent"] + 1) or {"msgid": "m3"},
        )
        p.set(run_notifier.dispatch_repo, "mark_sent", lambda *a, **k: None)
        p.set(run_notifier.dispatch_repo, "set_notice_error", lambda *a, **k: None)
        ok = run_notifier.send_wecom_one(_notice(), 3)
    finally:
        p.restore()

    _check("授权失败时也走降级", ok is True)
    _check("授权失败不尝试建待办", captured["created"] is False)
    _check("授权失败仍发通知", captured["sent"] == 1)


def test_analysis_with_todo() -> None:
    captured: dict = {}
    p = _Patcher()
    try:
        p.set(run_notifier.call_record_repo, "get_call_record", lambda rid: _record(rid))
        p.set(
            run_notifier.analysis_repo,
            "get_current",
            lambda rid: {"id": 1, "intent_level": "HIGH", "reason": "要报价"},
        )
        p.set(run_notifier.customer_repo, "get_profile", lambda code: {})
        p.set(run_notifier.brief, "build_plain_text", lambda r, a, pf: "简报正文第一行\n第二行")
        p.set(
            wecom_todo,
            "update",
            lambda todo_id, description=None, title=None, followers=None: captured.update(
                todo_id=todo_id, description=description, followers=followers
            ),
        )
        p.set(run_notifier.dispatch_repo, "mark_analysis_sent", lambda nid: None)
        p.set(run_notifier.dispatch_repo, "mark_attachment_skipped", lambda nid, why: None)
        ok = run_notifier._send_wecom_analysis(_notice(todo_id="tdt-ok"), 3)
    finally:
        p.restore()

    desc = captured.get("description") or ""
    _check("分析结果写回待办成功", ok is True)
    _check("描述含 AI 分析段落", "【AI 分析报告】" in desc)
    _check("描述含简报正文", "简报正文第一行" in desc)
    _check(
        "分析更新回填 followers",
        captured.get("followers") == ["wot7zRQgAAJ8JsWHN8OYNC8L_3Xh03-Q"],
    )
    _check("描述字节 ≤3800", len(desc.encode("utf-8")) <= 3800, f"{len(desc.encode('utf-8'))} 字节")


def test_analysis_without_todo() -> None:
    captured: dict = {"sent": []}
    p = _Patcher()
    try:
        p.set(run_notifier.call_record_repo, "get_call_record", lambda rid: _record(rid))
        p.set(
            run_notifier.analysis_repo,
            "get_current",
            lambda rid: {"id": 1, "intent_level": "HIGH", "reason": "要报价"},
        )
        p.set(run_notifier.customer_repo, "get_profile", lambda code: {})
        p.set(run_notifier.brief, "build_plain_text", lambda r, a, pf: "简报")
        p.set(
            wecom_api,
            "send_app_markdown",
            lambda uid, text: captured["sent"].append(text) or {"msgid": "m4"},
        )
        p.set(run_notifier.dispatch_repo, "mark_analysis_sent", lambda nid: None)
        p.set(run_notifier.dispatch_repo, "mark_attachment_skipped", lambda nid, why: None)
        ok = run_notifier._send_wecom_analysis(_notice(todo_id=""), 3)
    finally:
        p.restore()

    text = captured["sent"][0] if captured["sent"] else ""
    _check("无待办时发摘要消息", ok is True and len(captured["sent"]) == 1)
    _check("摘要含降级说明", "降级摘要" in text)
    _check("摘要 ≤1900 字节", len(text.encode("utf-8")) <= 1900)


def test_attach_skipped() -> None:
    captured: dict = {}
    p = _Patcher()
    try:
        p.set(
            run_notifier.dispatch_repo,
            "mark_attachment_skipped",
            lambda nid, why: captured.update(nid=nid, why=why),
        )
        ok = run_notifier.attach_brief_one(_notice(), 3)
    finally:
        p.restore()
    _check("企微附件直接跳过", ok is True and "企微" in captured.get("why", ""))


def test_tools() -> None:
    names = {tool.name for tool in tools_for("wecom")}
    _check("企微工具集含建待办", "create_wecom_todo" in names)
    _check("企微工具数量与常量一致", len(tools_for("wecom")) == len(WECOM_TOOLS) == 6)
    _check("企微仍不暴露创建任务", "open_create_task_form" not in names)
    _check("企微不暴露飞书专属", "create_feishu_task" not in names)


def main() -> int:
    for func in (
        test_clip_bytes,
        test_todo_payloads,
        test_route,
        test_send_happy,
        test_send_degrade_todo_failed,
        test_send_auth_failed,
        test_analysis_with_todo,
        test_analysis_without_todo,
        test_attach_skipped,
        test_tools,
    ):
        func()

    if _failures:
        print(f"\n=== 失败 {len(_failures)} 项 ===")
        for name in _failures:
            print(f"  - {name}")
        return 1
    print("\n=== 全部通过 ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
