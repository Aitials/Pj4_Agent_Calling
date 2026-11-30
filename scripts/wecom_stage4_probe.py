"""企业微信 · 阶段 4 探针（卡片交互协议摸底，不做业务）。

第一轮已确认（2026-11-30 真机）：
- 回调数据不在 body.event 顶层，而在 body.event.template_card_event；
- multiple_interaction 支持多个选择组，vote_interaction 多选为数组；
- 更新成 text_notice 报 40058（带不带 card_action 都一样）。

本版继续回答两个问题：
1. 同类型更新（multiple_interaction → multiple_interaction）是否可用；
2. 跨类型更新（vote_interaction → button_interaction）是否可用。
结合第一轮 multiple_interaction → text_notice 的 40058，即可判定
“是否只允许同类型更新”。

用法：
    python scripts/wecom_stage4_probe.py --selftest      # 离线自检解析逻辑
    python scripts/wecom_stage4_probe.py --dry-run       # 只打印卡片/更新 JSON
    python scripts/wecom_stage4_probe.py --listen        # 真机：发两张卡等点击
    python scripts/wecom_stage4_probe.py --userid zhangsan

注意：同一个 BotID 只允许一条长连接，运行前请先停掉 run_wecom.py。
退出码：0 = 已拿到结论；1 = 等待回调超时或发送失败；2 = 缺少长连接凭证。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.clients import wecom_api  # noqa: E402

log = logging.getLogger("wecom_stage4_probe")


def build_multi_card(task_id: str) -> dict:
    """A 卡：多问题单选（两个选择组 + 提交）。"""
    return {
        "card_type": "multiple_interaction",
        "task_id": task_id,
        "main_title": {
            "title": "阶段4探针 A · 多问题单选",
            "desc": "改选任意一项后点「提交」，脚本会记录回调并尝试同类型更新",
        },
        "select_list": [
            {
                "question_key": "status_filter",
                "title": "任务状态",
                "option_list": [
                    {"id": "ALL", "text": "全部", "is_checked": True},
                    {"id": "RUNNING", "text": "进行中"},
                    {"id": "COMPLETED", "text": "已完成"},
                ],
            },
            {
                "question_key": "days",
                "title": "时间范围",
                "option_list": [
                    {"id": "7", "text": "近 7 天", "is_checked": True},
                    {"id": "15", "text": "近 15 天"},
                    {"id": "30", "text": "近 30 天"},
                ],
            },
        ],
        "submit_button": {"text": "提交", "key": "stage4_multi_submit"},
    }


def build_multi_card_single_group(task_id: str) -> dict:
    """A 卡降级版：单选择组，用于验证多组是否受支持。"""
    card = build_multi_card(task_id)
    card["select_list"] = card["select_list"][:1]
    card["main_title"]["title"] = "阶段4探针 A（单组降级）"
    return card


def build_vote_card(task_id: str) -> dict:
    """B 卡：checkbox 多选 + 提交。"""
    return {
        "card_type": "vote_interaction",
        "task_id": task_id,
        "main_title": {
            "title": "阶段4探针 B · 多选",
            "desc": "勾选两项及以上后点「提交」，脚本会尝试跨类型更新",
        },
        "checkbox": {
            "question_key": "days_of_week",
            "mode": 1,
            "option_list": [
                {"id": "mon", "text": "周一", "is_checked": True},
                {"id": "wed", "text": "周三", "is_checked": True},
                {"id": "fri", "text": "周五"},
            ],
        },
        "submit_button": {"text": "提交", "key": "stage4_vote_submit"},
    }


def build_same_type_update(card_type: str, task_id: str) -> dict:
    """同类型更新：保持 card_type 不变，只把内容换成“已提交”。"""
    if card_type == "vote_interaction":
        return {
            "card_type": "vote_interaction",
            "task_id": task_id,
            "main_title": {"title": "已提交（同类型更新）", "desc": "同类型更新测试"},
            "checkbox": {
                "question_key": "done",
                "mode": 1,
                "option_list": [{"id": "ok", "text": "已提交", "is_checked": True}],
            },
            "submit_button": {"text": "已提交", "key": "done_submit"},
        }
    return {
        "card_type": "multiple_interaction",
        "task_id": task_id,
        "main_title": {"title": "已提交（同类型更新）", "desc": "同类型更新测试"},
        "select_list": [
            {
                "question_key": "done",
                "title": "状态",
                "option_list": [{"id": "ok", "text": "已提交", "is_checked": True}],
            }
        ],
        "submit_button": {"text": "已提交", "key": "done_submit"},
    }


def build_cross_type_update(task_id: str) -> dict:
    """跨类型更新：vote_interaction → button_interaction。"""
    return {
        "card_type": "button_interaction",
        "task_id": task_id,
        "main_title": {"title": "已收到（跨类型更新）", "desc": "button_interaction"},
        "button_list": [{"text": "已收到", "key": "done", "style": 1}],
    }


def _body(frame: dict) -> dict:
    body = frame.get("body")
    return body if isinstance(body, dict) else {}


def _event_payload(frame: dict) -> dict:
    """取出真正的事件数据：body.event.template_card_event（新）或 body.event（兜底）。"""
    event = _body(frame).get("event")
    if not isinstance(event, dict):
        return {}
    inner = event.get("template_card_event")
    return inner if isinstance(inner, dict) else event


def _userid_of(body: dict) -> str:
    sender = body.get("from")
    if isinstance(sender, dict):
        for key in ("userid", "user_id", "open_userid"):
            value = str(sender.get(key) or "").strip()
            if value:
                return value
    return ""


def _ack_error(resp: object) -> str:
    if isinstance(resp, dict):
        errcode = resp.get("errcode")
        if errcode not in (0, None):
            return f"errcode={errcode} errmsg={resp.get('errmsg') or ''}"
    return ""


def _selected_of(payload: dict) -> dict[str, list[str]]:
    """把 selected_items.selected_item[].option_ids.option_id 拉平成 {问题: [选项]}。"""
    selected = payload.get("selected_items")
    if not isinstance(selected, dict):
        return {}
    rows = selected.get("selected_item")
    if isinstance(rows, dict):
        rows = [rows]
    result: dict[str, list[str]] = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        key = str(row.get("question_key") or "")
        ids = row.get("option_ids")
        if isinstance(ids, dict):
            ids = ids.get("option_id")
        if isinstance(ids, str):
            ids = [ids]
        if key:
            result[key] = [str(item) for item in ids or []]
    return result


def _dump(frame: dict) -> str:
    try:
        return json.dumps(frame, ensure_ascii=False, default=str)
    except Exception:  # noqa: BLE001
        return str(frame)


def _print_dry_run(multi_task: str, vote_task: str, skip_vote: bool) -> None:
    print("=== A 卡：multiple_interaction（多问题单选）===")
    print(json.dumps(build_multi_card(multi_task), ensure_ascii=False, indent=2))
    print("\n=== A 卡降级版：单选择组 ===")
    print(json.dumps(build_multi_card_single_group(multi_task), ensure_ascii=False, indent=2))
    print("\n=== A 卡回调后：同类型更新 ===")
    print(json.dumps(build_same_type_update("multiple_interaction", multi_task), ensure_ascii=False, indent=2))
    if skip_vote:
        print("\n（已按 --skip-vote 跳过 B 卡）")
        return
    print("\n=== B 卡：vote_interaction（checkbox 多选）===")
    print(json.dumps(build_vote_card(vote_task), ensure_ascii=False, indent=2))
    print("\n=== B 卡回调后：跨类型更新（→ button_interaction）===")
    print(json.dumps(build_cross_type_update(vote_task), ensure_ascii=False, indent=2))


def _selftest() -> int:
    """用真机抓到的帧离线验证解析逻辑。"""
    multi_frame = {
        "body": {
            "from": {"userid": "wot-test"},
            "event": {
                "eventtype": "template_card_event",
                "template_card_event": {
                    "card_type": "multiple_interaction",
                    "event_key": "stage4_multi_submit",
                    "task_id": "stage4_multi_1",
                    "selected_items": {
                        "selected_item": [
                            {"question_key": "days", "option_ids": {"option_id": ["7"]}},
                            {"question_key": "status_filter", "option_ids": {"option_id": ["ALL"]}},
                        ]
                    },
                },
            },
        }
    }
    vote_frame = {
        "body": {
            "from": {"userid": "wot-test"},
            "event": {
                "eventtype": "template_card_event",
                "template_card_event": {
                    "card_type": "vote_interaction",
                    "event_key": "stage4_vote_submit",
                    "task_id": "stage4_vote_1",
                    "selected_items": {
                        "selected_item": [
                            {
                                "question_key": "days_of_week",
                                "option_ids": {"option_id": ["mon", "wed"]},
                            }
                        ]
                    },
                },
            },
        }
    }
    for frame, task_id, key in (
        (multi_frame, "stage4_multi_1", "stage4_multi_submit"),
        (vote_frame, "stage4_vote_1", "stage4_vote_submit"),
    ):
        payload = _event_payload(frame)
        assert payload.get("task_id") == task_id, payload
        assert payload.get("event_key") == key, payload
        assert _userid_of(_body(frame)) == "wot-test"
    assert _selected_of(_event_payload(multi_frame)) == {
        "days": ["7"],
        "status_filter": ["ALL"],
    }
    assert _selected_of(_event_payload(vote_frame)) == {"days_of_week": ["mon", "wed"]}
    assert _event_payload({"body": {}}) == {}
    assert _selected_of({}) == {}
    print("SELFTEST OK")
    return 0


async def _send_card(client, target: str, card: dict) -> str:
    ack = await client.send_message(
        target, {"msgtype": "template_card", "template_card": card}
    )
    return _ack_error(ack)


async def _run(userid: str, listen: bool, timeout: float, skip_vote: bool) -> int:
    stamp = int(time.time())
    multi_task = f"stage4_multi_{stamp}"
    vote_task = f"stage4_vote_{stamp}"

    client = wecom_api.build_ws_client()
    authed = asyncio.Event()
    inbound = asyncio.Event()
    all_done = asyncio.Event()

    multi_groups_ok = True
    expected = {multi_task} if skip_vote else {multi_task, vote_task}
    handled: set[str] = set()
    results: dict[str, dict] = {}
    target = userid

    client.on("authenticated", authed.set)
    client.on("disconnected", lambda reason: log.warning("长连接断开：%s", reason))
    client.on("error", lambda exc: log.error("长连接异常：%s", exc))

    async def on_message(frame: dict) -> None:
        nonlocal target
        body = _body(frame)
        sender = _userid_of(body)
        if sender:
            log.info("收到入站消息 userid=%s", sender)
            if not target:
                target = sender
            inbound.set()

    async def on_card_event(frame: dict) -> None:
        payload = _event_payload(frame)
        operator = _userid_of(_body(frame))
        task_id = str(payload.get("task_id") or "")
        selected = _selected_of(payload)
        log.info(
            "卡片回调 operator=%s card_type=%s task_id=%s event_key=%s selected=%s",
            operator or "-",
            payload.get("card_type") or "-",
            task_id or "-",
            payload.get("event_key") or "-",
            json.dumps(selected, ensure_ascii=False),
        )
        log.info("回调原始帧：%s", _dump(frame))

        results[task_id] = {
            "card_type": str(payload.get("card_type") or ""),
            "event_key": str(payload.get("event_key") or ""),
            "selected": selected,
        }

        # A 卡验证同类型更新；B 卡验证跨类型更新（→ button_interaction）
        card_type = str(payload.get("card_type") or "")
        started = time.monotonic()
        try:
            if task_id == multi_task:
                update = build_same_type_update(card_type or "multiple_interaction", task_id)
                mode = "同类型更新"
            else:
                update = build_cross_type_update(task_id)
                mode = "跨类型更新(→button)"
            ack = await client.update_template_card(frame, update)
            error = _ack_error(ack)
            cost = int((time.monotonic() - started) * 1000)
            results[task_id]["update"] = {
                "mode": mode,
                "error": error,
                "ms": cost,
            }
            log.info("%s%s，%d ms%s", mode, "成功" if not error else "失败", cost,
                     f"，{error}" if error else "")
        except Exception as exc:  # noqa: BLE001
            cost = int((time.monotonic() - started) * 1000)
            results[task_id]["update"] = {
                "mode": "同类型更新" if task_id == multi_task else "跨类型更新(→button)",
                "error": f"exception: {exc}",
                "ms": cost,
            }
            log.exception("更新卡片异常")

        handled.add(task_id)
        if expected <= handled:
            all_done.set()

    client.on("message", on_message)
    client.on("event.template_card_event", on_card_event)

    try:
        await client.connect()
    except Exception:  # noqa: BLE001
        log.exception("建立长连接失败")
        return 1

    try:
        await asyncio.wait_for(authed.wait(), 20)
    except asyncio.TimeoutError:
        log.error("20 秒内未收到认证成功，请检查 WECHAT_BOT_ID / WECHAT_BOT_SECRET")
        client.disconnect()
        return 1
    log.info("PASS 长连接认证成功")

    if listen or not target:
        if not target:
            log.info("请在企微里给机器人发送任意一条消息，脚本会自动读取你的 userid")
        try:
            await asyncio.wait_for(inbound.wait(), timeout)
        except asyncio.TimeoutError:
            log.error("等待入站消息超时（%.0f 秒）", timeout)
            client.disconnect()
            return 1

    error = await _send_card(client, target, build_multi_card(multi_task))
    if error:
        log.warning("多组 multiple_interaction 发送失败（%s），改发单组降级版", error)
        multi_groups_ok = False
        error = await _send_card(client, target, build_multi_card_single_group(multi_task))
        if error:
            log.error("单组 multiple_interaction 仍发送失败：%s", error)
            client.disconnect()
            return 1
    log.info("A 卡已发送 task_id=%s，请改选后点「提交」", multi_task)

    if not skip_vote:
        error = await _send_card(client, target, build_vote_card(vote_task))
        if error:
            log.error("B 卡发送失败（%s），本次只验证 A 卡", error)
            expected = {multi_task}
            results["vote_send_error"] = {"error": error}
        else:
            log.info("B 卡已发送 task_id=%s，请勾选多项后点「提交」", vote_task)

    try:
        await asyncio.wait_for(all_done.wait(), timeout)
    except asyncio.TimeoutError:
        log.warning("等待卡片回调超时（%.0f 秒），输出已拿到的部分结论", timeout)

    print("\n=== 阶段 4 探针结论 ===")
    print(f"多选择组支持：{'是' if multi_groups_ok else '否（多组失败，已降级单组）'}")
    for name, task_id in (("A(multiple)", multi_task), ("B(vote)", vote_task)):
        item = results.get(task_id)
        if not isinstance(item, dict):
            print(f"{name}：未收到回调")
            continue
        update = item.get("update") or {}
        print(f"{name}：card_type={item.get('card_type') or '-'} "
              f"event_key={item.get('event_key') or '-'}")
        print(f"  选项：{json.dumps(item.get('selected') or {}, ensure_ascii=False)}")
        print(f"  {update.get('mode') or '-'}：{update.get('error') or '成功'}，"
              f"{update.get('ms')} ms")
    print("参考：上一轮 multiple_interaction → text_notice 报 40058（有无 card_action 都一样）")

    client.disconnect()
    return 0 if expected <= handled else 1


def main() -> None:
    parser = argparse.ArgumentParser(description="企业微信阶段 4 卡片协议探针")
    parser.add_argument("--userid", default="", help="接收探针卡片的企微成员 userid")
    parser.add_argument("--listen", action="store_true", help="监听入站消息并自动取发送人 userid")
    parser.add_argument("--timeout", type=float, default=180, help="等待回调的秒数，默认 180")
    parser.add_argument("--skip-vote", action="store_true", help="跳过 vote_interaction 多选卡")
    parser.add_argument("--dry-run", action="store_true", help="只打印卡片/更新 JSON，不联网")
    parser.add_argument("--selftest", action="store_true", help="用真机帧离线验证解析逻辑")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    if args.selftest:
        raise SystemExit(_selftest())

    stamp = int(time.time())
    if args.dry_run:
        _print_dry_run(f"stage4_multi_{stamp}", f"stage4_vote_{stamp}", args.skip_vote)
        return

    if not wecom_api.is_configured():
        print("缺少 WECHAT_BOT_ID / WECHAT_BOT_SECRET，请先在 .env 中配置", file=sys.stderr)
        raise SystemExit(2)

    code = asyncio.run(
        _run(args.userid.strip(), args.listen, args.timeout, args.skip_vote),
        loop_factory=asyncio.SelectorEventLoop,
    )
    raise SystemExit(code)


if __name__ == "__main__":
    main()
