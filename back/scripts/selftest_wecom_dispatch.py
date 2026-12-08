"""企微派单链路离线自检：待办载荷、机器人 worker、路由、工具集、成员落库。

不连数据库、不发真实请求、不调 CLI；全部通过假对象验证参数与状态流转。

用法：
    .venv\\Scripts\\python.exe scripts\\selftest_wecom_dispatch.py
"""

from __future__ import annotations

import asyncio
import pathlib
import sys

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

import run_notifier  # noqa: E402
from app.channels import wecom as wecom_channel  # noqa: E402
from app.clients import wecom_todo  # noqa: E402
from app.core.textfmt import clip_bytes  # noqa: E402
from app.repositories import wecom_user_repo  # noqa: E402
from app.services import wecom_notify  # noqa: E402
from app.tools import WECOM_TOOLS, tools_for  # noqa: E402

_failures: list[str] = []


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


def _check(name: str, ok: bool, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"（{detail}）" if detail else ""))
    if not ok:
        _failures.append(name)


def _record(record_id: str = "rec-1") -> dict:
    return {
        "record_id": record_id,
        "subject_name": "测试客户",
        "customer_phone": "13800000000",
        "customer_name": "测试客户",
        "call_time": None,
        "duration": 30,
        "subject_key": "91110000TEST",
    }


def _notice(**overrides) -> dict:
    notice = {
        "id": 21,
        "trigger_record_id": "rec-1",
        "assignee_open_id": "wot7zRQgAAJ8JsWHN8OYNC8L_3Xh03-Q",
        "assignee_name": "张三",
        "channel": "wecom",
        "subject_name": "测试客户",
        "trigger_phone": "13800000000",
        "retry_count": 0,
        "analysis_retry_count": 0,
        "todo_id": "",
    }
    notice.update(overrides)
    return notice


class _FakeChannel:
    """只记录机器人发送内容。"""

    name = "wecom"

    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    async def send_text_to_chat(self, chat_id: str, text: str) -> None:
        self.sent.append((chat_id, text))


def _run(coro):
    return asyncio.run(coro)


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
        todo_id = wecom_todo.create("高意向客户跟进｜测试客户", "中" * 2000, ["u-1"])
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
        wecom_todo.update("tdt-fake", description="简报正文", followers=["u-1"])
        item = captured[0][1]["items"][0]
        _check("update 回填 followers", item.get("followers") == [{"userid": "u-1"}])
        _check("update 带 todo_id", item.get("todo_id") == "tdt-fake")
    finally:
        p.restore()


def test_notifier_excludes_wecom() -> None:
    """notifier 必须排除企微，否则会把通知领走却发不出去。"""
    assert run_notifier.send_notice(_notice(), 3) is False


def test_worker_send_happy() -> None:
    channel = _FakeChannel()
    marks: dict = {}
    p = _Patcher()
    try:
        p.set(wecom_notify.call_record_repo, "get_call_record", lambda rid: _record(rid))
        p.set(wecom_todo, "create", lambda title, desc, followers, **kw: "tdt-ok")
        p.set(
            wecom_notify.dispatch_repo,
            "mark_sent",
            lambda nid, guid, mid, todo_id=None: marks.update(id=nid, todo_id=todo_id),
        )
        p.set(
            wecom_notify.dispatch_repo,
            "mark_attachment_skipped",
            lambda nid, why: marks.update(skipped=why),
        )
        ok = _run(wecom_notify.send_one(channel, _notice(), 3))
    finally:
        p.restore()

    _check("worker 派单成功", ok is True)
    _check("发送到机器人维度 ID", channel.sent and channel.sent[0][0].startswith("wot"))
    _check("消息 ≤3500 字节", len(channel.sent[0][1].encode("utf-8")) <= 3500)
    _check("mark_sent 写回 todo_id", marks.get("todo_id") == "tdt-ok")
    _check("附件置为跳过", bool(marks.get("skipped")))


def test_worker_degrade_todo_failed() -> None:
    channel = _FakeChannel()
    errors: list[str] = []
    p = _Patcher()
    try:
        p.set(wecom_notify.call_record_repo, "get_call_record", lambda rid: _record(rid))

        def boom(*args, **kwargs):
            raise RuntimeError("CLI 未授权")

        p.set(wecom_todo, "create", boom)
        p.set(wecom_notify.dispatch_repo, "mark_sent", lambda *a, **k: None)
        p.set(wecom_notify.dispatch_repo, "mark_attachment_skipped", lambda *a, **k: None)
        p.set(
            wecom_notify.dispatch_repo,
            "set_notice_error",
            lambda nid, msg: errors.append(msg),
        )
        ok = _run(wecom_notify.send_one(channel, _notice(), 3))
    finally:
        p.restore()

    _check("待办失败仍发通知", ok is True and len(channel.sent) == 1)
    _check("失败原因留痕", bool(errors) and "todo_failed" in errors[0])


def test_worker_failure_retries() -> None:
    channel = _FakeChannel()
    failed: dict = {}
    p = _Patcher()
    try:
        def boom(rid):
            raise RuntimeError("DB 不可用")

        p.set(wecom_notify.call_record_repo, "get_call_record", boom)
        p.set(
            wecom_notify.dispatch_repo,
            "mark_failed",
            lambda nid, msg, retry, next_at, guid=None, todo_id=None: failed.update(
                retry=retry, next_at=next_at, msg=msg
            ),
        )
        ok = _run(wecom_notify.send_one(channel, _notice(), 3))
    finally:
        p.restore()

    _check("发送失败返回 False", ok is False)
    _check("失败计入重试并排下次时间", failed.get("retry") == 1 and failed.get("next_at"))


def test_analysis_with_todo() -> None:
    channel = _FakeChannel()
    updated: dict = {}
    p = _Patcher()
    try:
        p.set(wecom_notify.call_record_repo, "get_call_record", lambda rid: _record(rid))
        p.set(
            wecom_notify.analysis_repo,
            "get_current",
            lambda rid: {"id": 1, "intent_level": "HIGH", "reason": "要报价"},
        )
        p.set(wecom_notify.profile_service, "get_profile", lambda code: {})
        p.set(wecom_notify.brief, "build_plain_text", lambda r, a, pr: "简报正文")

        def fake_update(todo_id, description="", followers=None):
            updated.update(todo_id=todo_id, description=description, followers=followers)

        p.set(wecom_todo, "update", fake_update)
        p.set(wecom_notify.dispatch_repo, "mark_analysis_sent", lambda nid: updated.update(sent=nid))
        p.set(wecom_notify.dispatch_repo, "mark_attachment_skipped", lambda *a: None)
        ok = _run(wecom_notify.send_analysis(channel, _notice(todo_id="tdt-ok"), 3))
    finally:
        p.restore()

    _check("分析写入待办", ok is True and updated.get("todo_id") == "tdt-ok")
    _check("待办描述含简报", "简报正文" in updated.get("description", ""))
    _check("参与人用 wot ID", updated.get("followers") == [
        "wot7zRQgAAJ8JsWHN8OYNC8L_3Xh03-Q"
    ])
    _check("有待办时不额外发消息", channel.sent == [])


def test_analysis_without_todo() -> None:
    channel = _FakeChannel()
    p = _Patcher()
    try:
        p.set(wecom_notify.call_record_repo, "get_call_record", lambda rid: _record(rid))
        p.set(
            wecom_notify.analysis_repo,
            "get_current",
            lambda rid: {"id": 1, "intent_level": "HIGH", "reason": "要报价"},
        )
        p.set(wecom_notify.profile_service, "get_profile", lambda code: {})
        p.set(wecom_notify.brief, "build_plain_text", lambda r, a, pr: "简报正文")
        p.set(wecom_notify.dispatch_repo, "mark_analysis_sent", lambda nid: None)
        p.set(wecom_notify.dispatch_repo, "mark_attachment_skipped", lambda *a: None)
        ok = _run(wecom_notify.send_analysis(channel, _notice(todo_id=""), 3))
    finally:
        p.restore()

    _check("无待办时降级发消息", ok is True and len(channel.sent) == 1)
    _check("摘要 ≤3500 字节", len(channel.sent[0][1].encode("utf-8")) <= 3500)


def test_remember_user() -> None:
    """首次对话落库：wot ID 必存，明文工号为空时不写 userid。"""
    saved: list[tuple] = []
    p = _Patcher()
    try:
        p.set(
            wecom_user_repo,
            "remember",
            lambda open_id, userid="", name="", source="callback": saved.append(
                (open_id, userid)
            ),
        )
        asyncio.run(wecom_channel.WecomChannel._remember_user("wot-abc", "wot-abc"))
        asyncio.run(wecom_channel.WecomChannel._remember_user("wot-abc", "zhangsan"))
        asyncio.run(wecom_channel.WecomChannel._remember_user("", "x"))
    finally:
        p.restore()

    _check("降级时只存 wot ID", saved[0] == ("wot-abc", ""))
    _check("转出明文时一并存工号", saved[1] == ("wot-abc", "zhangsan"))
    _check("空发送人跳过", len(saved) == 2)


def test_offline_outbox() -> None:
    """分析进程无长连接：撤回提醒必须入队，而不是直接调用 HTTP 发送。"""
    enqueued: list[tuple] = []
    p = _Patcher()
    try:
        p.set(
            wecom_user_repo,
            "enqueue_outbox",
            lambda open_id, text: enqueued.append((open_id, text)) or 1,
        )
        import app.services.analysis as analysis_service

        analysis_service._notify_revoke(
            _notice(),
            _record(),
            {"intent_level": "LOW", "reason": "非意向"},
        )
    finally:
        p.restore()

    _check("撤回提醒入队", bool(enqueued) and enqueued[0][0].startswith("wot"))
    _check("提醒内容含撤回", "撤回" in enqueued[0][1])


def test_repo_commits_writes() -> None:
    """PyMySQL 2.x 的 with conn 只关闭连接不提交，写操作必须显式 commit。"""

    class _FakeCursor:
        def __init__(self) -> None:
            self.lastrowid = 1

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def execute(self, *args, **kwargs):
            return 0

    class _FakeConn:
        def __init__(self) -> None:
            self.committed = 0
            self.closed = False

        def cursor(self):
            return _FakeCursor()

        def commit(self):
            self.committed += 1

        def rollback(self):
            pass

        def close(self):
            self.closed = True

    conn = _FakeConn()
    p = _Patcher()
    try:
        p.set(wecom_user_repo, "connect", lambda *a, **k: conn)
        wecom_user_repo.remember("wot-abc")
        wecom_user_repo.enqueue_outbox("wot-abc", "内容")
        wecom_user_repo.mark_outbox_sent(1)
    finally:
        p.restore()

    _check("成员/队列写入显式提交", conn.committed == 3, f"{conn.committed} 次 commit")
    _check("写入后关闭连接", conn.closed is True)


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
        test_notifier_excludes_wecom,
        test_worker_send_happy,
        test_worker_degrade_todo_failed,
        test_worker_failure_retries,
        test_analysis_with_todo,
        test_analysis_without_todo,
        test_remember_user,
        test_offline_outbox,
        test_repo_commits_writes,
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
