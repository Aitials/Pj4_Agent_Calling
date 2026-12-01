"""企业微信 · 阶段 6 寻址探针（机器人 WS 主动发消息）。

回答三个问题：
1. 回调里拿到的加密 ID（`wot...`）能否作为 `send_message` 的 chatid；
2. 通讯录搜出来的成员 userid 能否直接作为 chatid；
3. 没和机器人说过话的成员，机器人能否主动推送。

用法：
    # 先给机器人发一条消息，脚本自动取发送人 ID 作为基线
    python scripts/wecom_stage6_address_probe.py --listen

    # 按姓名搜通讯录（CLI 已授权时可用），并把搜到的成员加入测试目标
    python scripts/wecom_stage6_address_probe.py --listen --keyword 张三

    # 直接指定目标（可重复），用于验证明文工号能否发送
    python scripts/wecom_stage6_address_probe.py --target zhangsan --target wot7z...

说明：
- 只发一条 Markdown 测试消息，不建待办/日程；
- 发送成功以平台 ack `errcode=0` 为准；是否真正到达需你在企微客户端确认；
- 同一 BotID 只允许一条长连接，运行前请先停掉 run_wecom.py。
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
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.clients import wecom_api  # noqa: E402
from wecom_stage6_probe import _find_cli, _parse_json, _run  # noqa: E402

log = logging.getLogger("wecom_address_probe")


def _body(frame: dict) -> dict:
    body = frame.get("body")
    return body if isinstance(body, dict) else {}


def _sender_of(body: dict) -> str:
    sender = body.get("from")
    if isinstance(sender, dict):
        for key in ("userid", "user_id", "open_userid"):
            value = str(sender.get(key) or "").strip()
            if value:
                return value
    return ""


def _search_contacts(cli: list[str], keyword: str, timeout: float) -> list[dict]:
    if not keyword:
        return []
    body = json.dumps({"keywords": [keyword], "search_mode": "list"}, ensure_ascii=False)
    code, out, err = _run(
        [*cli, "contact", "users", "search", "--json", body], timeout
    )
    print(f"\n--- 通讯录搜索 keyword={keyword} (exit={code}) ---")
    if out:
        print(out[:2000])
    if err:
        print(f"[stderr] {err[:500]}")
    if code != 0:
        return []
    data = _parse_json(out)
    rows = data.get("users")
    return rows if isinstance(rows, list) else []


async def _send_all(client, targets: list[str], timeout: float) -> dict[str, str]:
    stamp = time.strftime("%H:%M:%S")
    results: dict[str, str] = {}
    for target in targets:
        content = (
            f"**阶段 6 寻址探针**\n"
            f"目标 ID：`{target}`\n"
            f"发送时间：{stamp}\n"
            f"如果你收到这条消息，说明该 ID 可以作为机器人 chatid。"
        )
        try:
            ack = await asyncio.wait_for(
                client.send_message(
                    target,
                    {"msgtype": "markdown", "markdown": {"content": content}},
                ),
                timeout=min(timeout, 20),
            )
            if isinstance(ack, dict) and ack.get("errcode") not in (0, None):
                results[target] = f"errcode={ack.get('errcode')} {ack.get('errmsg') or ''}"
            else:
                results[target] = "OK"
        except Exception as exc:  # noqa: BLE001
            results[target] = f"exception: {exc}"
        print(f"发送 target={target} → {results[target]}")
    return results


async def _run_probe(
    *, userid: str, listen: bool, keywords: list[str], targets: list[str], timeout: float
) -> int:
    client = wecom_api.build_ws_client()
    authed = asyncio.Event()
    inbound = asyncio.Event()
    state = {"sender": ""}

    client.on("authenticated", authed.set)
    client.on("disconnected", lambda reason: log.warning("长连接断开：%s", reason))
    client.on("error", lambda exc: log.error("长连接异常：%s", exc))

    async def on_message(frame: dict) -> None:
        sender = _sender_of(_body(frame))
        if sender and not state["sender"]:
            state["sender"] = sender
            log.info("收到入站消息，发送人 ID=%s", sender)
            inbound.set()

    client.on("message", on_message)

    try:
        await client.connect()
    except Exception:  # noqa: BLE001
        log.exception("建立长连接失败")
        return 1

    try:
        await asyncio.wait_for(authed.wait(), 20)
    except asyncio.TimeoutError:
        log.error("20 秒内未认证成功，请检查 WECHAT_BOT_ID / WECHAT_BOT_SECRET")
        client.disconnect()
        return 1
    log.info("PASS 长连接认证成功")

    all_targets: list[str] = []
    if userid.strip():
        all_targets.append(userid.strip())

    if listen and not all_targets:
        log.info("请在企微里给机器人发送任意一条消息，用来获取基线 ID")
        try:
            await asyncio.wait_for(inbound.wait(), timeout)
        except asyncio.TimeoutError:
            log.error("等待入站消息超时（%.0f 秒）", timeout)
            client.disconnect()
            return 1
        if state["sender"]:
            all_targets.append(state["sender"])

    cli, _cli_name = _find_cli("")
    for keyword in keywords:
        for row in _search_contacts(cli, keyword, timeout):
            member_id = str(row.get("userid") or "").strip()
            if not member_id:
                continue
            name = str(row.get("name") or "-")
            if member_id not in all_targets:
                all_targets.append(member_id)
            print(f"通讯录命中：{name} → {member_id}")

    for target in targets:
        if target.strip() and target.strip() not in all_targets:
            all_targets.append(target.strip())

    # 去重并保持顺序
    seen: set[str] = set()
    final_targets = [item for item in all_targets if not (item in seen or seen.add(item))]

    if not final_targets:
        log.error("没有可测试的目标；请用 --listen / --keyword / --target 指定")
        client.disconnect()
        return 2

    print("\n=== 待测试目标 ===")
    for item in final_targets:
        kind = "wot 加密 ID" if item.startswith("wot") else "非 wot（可能是明文工号）"
        print(f"- {item}（{kind}）")

    results = await _send_all(client, final_targets, timeout)
    client.disconnect()

    print("\n=== 寻址探针结论 ===")
    ok = 0
    for target, result in results.items():
        print(f"{target} → {result}")
        if result == "OK":
            ok += 1
    print(f"\nack 成功 {ok} / {len(results)}；请到企微客户端确认是否真的收到。")
    print("提示：ack=0 只代表平台接受；没收到通常是对该成员不可见或会话未建立。")
    return 0 if ok == len(results) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="企业微信机器人 WS 寻址探针")
    parser.add_argument("--userid", default="", help="直接指定测试目标（单聊 ID/工号）")
    parser.add_argument("--listen", action="store_true", help="监听入站消息，用发送人 ID 作为基线")
    parser.add_argument("--keyword", action="append", default=[], help="通讯录姓名关键词，可重复")
    parser.add_argument("--target", action="append", default=[], help="额外测试目标，可重复")
    parser.add_argument("--timeout", type=float, default=120, help="等待入站/发送的超时秒数")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if not wecom_api.is_configured():
        print("缺少 WECHAT_BOT_ID / WECHAT_BOT_SECRET，请先在 .env 中配置", file=sys.stderr)
        return 2

    return asyncio.run(
        _run_probe(
            userid=args.userid,
            listen=args.listen,
            keywords=args.keyword,
            targets=args.target,
            timeout=args.timeout,
        ),
        loop_factory=asyncio.SelectorEventLoop,
    )


if __name__ == "__main__":
    raise SystemExit(main())
