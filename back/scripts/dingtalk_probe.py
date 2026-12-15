"""钉钉渠道探针：把钉钉 13 项调用（见 API 消耗点文档表 2）逐项真调一遍。

用途：
    1. 验证钉钉自建应用当前权限能跑通哪些功能（失败项给出返回码 / requiredScopes）；
    2. 输出每项「预计是否计入 API 调用量」，供跑完后去开发者后台核对；
    3. 相当于钉钉渠道的初始化自检：先校验凭证与目标销售，再逐项调用。

编号与《飞书与钉钉自建应用API调用量消耗点梳理》表 2 一致：
    1  accessToken                  2  单聊 batchSend           3  群聊 groupMessages/send
    4  创建卡片实例                  5  投放卡片                  6  流式推流
    7  卡片整体更新                  8  发送表单卡(create+deliver) 9  userId→unionId
    10 创建待办                     11 更新待办                  12 Stream 长连接
    13 sessionWebhook 回复

用法（在项目根目录执行）：
    .venv\\Scripts\\python.exe back\\scripts\\dingtalk_probe.py
    .venv\\Scripts\\python.exe back\\scripts\\dingtalk_probe.py --only 2,6,10
    .venv\\Scripts\\python.exe back\\scripts\\dingtalk_probe.py --user-id 012737xxxx
    .venv\\Scripts\\python.exe back\\scripts\\dingtalk_probe.py --group-conversation-id cid... 
    .venv\\Scripts\\python.exe back\\scripts\\dingtalk_probe.py --session-webhook "https://..."

默认接收人：
    sales_assignee 里 enabled=1 且 dingtalk_userid 非空的第一位（按 sort_order）。

副作用与边界：
    - 会真实发出单聊消息、卡片、待办，钉钉侧没有删除接口，跑完请手动清理；
    - 第 3 项群聊需要 --group-conversation-id（且项目里 send_group_message 目前没有调用方）；
    - 第 12 项 Stream 长连接不是 API，不在本脚本内验证；
    - 第 13 项 sessionWebhook 是回调地址（非 OpenAPI），需要一条入站消息的临时地址，
      用 --session-webhook 传入才测，否则 SKIP；
    - 「是否计入额度」只做标注，实际数值请去钉钉开发者后台看用量；
    - 只读接口（unionId）不会写 dingtalk_user 等本地表。
"""

from __future__ import annotations

import argparse
import re
import sys
import uuid
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import httpx  # noqa: E402

from app.clients import dingtalk_api  # noqa: E402
from app.core.textfmt import pad  # noqa: E402
from app.db.mysql import connect  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

# dingtalk_stream SDK 的 AIMarkdownCardInstance 使用的 AI 卡片模板（流式推流只对这类模板生效）
AI_CARD_TEMPLATE_ID = "382e4302-551d-4880-bf29-a30acfab2e71.schema"

SCOPE_NONE = "—（基础凭证，无需单独申请）"
SCOPE_TODO = "Todo.Todo.Write（.env.example 注明）"
SCOPE_TBD = "待查开放平台文档确认（失败时看 requiredScopes）"


class SkipStep(Exception):
    """本步骤需要外部条件或前提步骤，本次跳过。"""


def _code_of(text: str) -> str | None:
    match = re.search(r"code=([^\s,;]+)", str(text or ""))
    if match:
        return match.group(1).strip()
    match = re.search(r"http=(\d+)", str(text or ""))
    return f"http={match.group(1)}" if match else None


def _classify(text: str, code: str | None) -> str:
    raw = str(text or "")
    low = raw.lower()
    if "requiredscopes" in low or "permission" in low or "accessdenied" in low or "权限" in raw:
        return "权限不足"
    if "accesstoken" in low and ("invalid" in low or "expired" in low or "无效" in raw):
        return "鉴权失败(accessToken)"
    if "400001" in raw:
        return "待办已存在(幂等命中)"
    if "400002" in raw:
        return "待办当日上限"
    if "toomanyrequests" in low or "throttl" in low or "qps" in low or "限流" in raw:
        return "触发频控"
    if "invalidparameter" in low or "missing" in low or "参数" in raw:
        return "参数错误"
    return "调用失败"


# ---------------------------------------------------------------- 各步骤


def _step_token(ctx: dict) -> str:
    token = dingtalk_api.access_token(force=True)
    if not token:
        raise RuntimeError(
            "accessToken 获取失败：检查 DINGTALK_CLIENT_ID / DINGTALK_CLIENT_SECRET 与出口 IP 白名单"
        )
    return f"accessToken 有效（{len(token)} 字符）"


def _step_single_chat(ctx: dict) -> str:
    dingtalk_api.send_bot_message(
        [ctx["user_id"]], f"【钉钉探针】单聊消息测试 {ctx['ts']}（可直接忽略）"
    )
    return f"已发往 userId={ctx['user_id']}"


def _step_group_chat(ctx: dict) -> str:
    conv = ctx.get("group_conversation_id")
    if not conv:
        raise SkipStep(
            "未传 --group-conversation-id；项目里 send_group_message 目前无调用方，群聊已关闭"
        )
    dingtalk_api.send_group_message(conv, f"【钉钉探针】群聊消息测试 {ctx['ts']}")
    return f"已发往群 {conv}"


def _step_card_create(ctx: dict) -> str:
    out_track_id = f"dt4-{uuid.uuid4().hex}"
    card_data = dingtalk_api._stringify_card_data(
        dingtalk_api.ai_card_text_data("钉钉探针 · AI 卡片", "初始化")
    )
    dingtalk_api._openapi_request(
        "POST",
        "/v1.0/card/instances",
        payload={
            "cardTemplateId": AI_CARD_TEMPLATE_ID,
            "outTrackId": out_track_id,
            "cardData": {"cardParamMap": card_data},
            "callbackType": "STREAM",
            "imRobotOpenSpaceModel": {"supportForward": False},
        },
    )
    ctx["out_track_id"] = out_track_id
    return f"outTrackId={out_track_id} template={AI_CARD_TEMPLATE_ID}"


def _step_card_deliver(ctx: dict) -> str:
    out_track_id = ctx.get("out_track_id")
    if not out_track_id:
        raise SkipStep("依赖第 4 项（需要先创建卡片实例拿 outTrackId）")
    dingtalk_api._openapi_request(
        "POST",
        "/v1.0/card/instances/deliver",
        payload={
            "outTrackId": out_track_id,
            "userIdType": 1,
            "openSpaceId": f"dtv1.card//IM_ROBOT.{ctx['user_id']}",
            "imRobotOpenDeliverModel": {"spaceType": "IM_ROBOT"},
        },
    )
    return f"outTrackId={out_track_id}"


def _step_card_stream(ctx: dict) -> str:
    out_track_id = ctx.get("out_track_id")
    if not out_track_id:
        raise SkipStep("依赖第 4 项（需要先创建卡片实例拿 outTrackId）")
    ok = dingtalk_api.stream_card(
        out_track_id, f"钉钉探针：流式推流内容 {ctx['ts']}", finalize=True
    )
    if not ok:
        raise RuntimeError(
            "stream_card 返回 False：看日志「钉钉卡片接口失败 path=/v1.0/card/streaming」"
        )
    return f"outTrackId={out_track_id}"


def _step_card_update(ctx: dict) -> str:
    out_track_id = ctx.get("out_track_id")
    if not out_track_id:
        raise SkipStep("依赖第 4 项（需要先创建卡片实例拿 outTrackId）")
    ok = dingtalk_api.update_card(
        out_track_id,
        dingtalk_api.ai_card_text_data("钉钉探针 · 已更新", f"卡片整体更新 {ctx['ts']}"),
    )
    if not ok:
        raise RuntimeError(
            "update_card 返回 False：看日志「钉钉卡片接口失败 path=/v1.0/card/instances」"
        )
    return f"outTrackId={out_track_id}"


def _step_form_card(ctx: dict) -> str:
    out_track_id = dingtalk_api.send_form_card(
        ctx["user_id"],
        "钉钉探针 · 表单卡",
        [
            {
                "name": "probe_note",
                "label": "探针说明",
                "type": "TEXT",
                "required": False,
                "readOnly": True,
                "defaultValue": f"测试于 {ctx['ts']}",
            }
        ],
        hidden={"probe": "1"},
        btn_text="提交",
    )
    template = str(dingtalk_api.DINGTALK_CARD_TEMPLATE_FORM or "")
    note = "（当前为公开测试模板）" if template == dingtalk_api.PUBLIC_FORM_TEMPLATE_ID else ""
    return f"outTrackId={out_track_id} template={template}{note}"


def _step_union_id(ctx: dict) -> str:
    union = dingtalk_api.union_id(ctx["user_id"])
    if not union:
        raise RuntimeError(
            "union_id 返回空：userId 不存在 / 通讯录权限不足 / 网络异常，详见日志"
        )
    ctx["union_id"] = union
    return f"unionId={union}"


def _step_todo_create(ctx: dict) -> str:
    union = ctx.get("union_id")
    if not union:
        raise SkipStep("依赖第 9 项（需要先拿到 unionId）")
    result = dingtalk_api.create_todo(
        union,
        f"【钉钉探针】渠道测试待办 {ctx['ts']}",
        description=f"钉钉渠道探针自动创建（{ctx['ts']}），可直接删除。",
        source_id=f"dingtalk-probe-{ctx['ts_compact']}",
    )
    if result.get("duplicated"):
        return "同内容待办已存在（幂等命中，未新建，无法继续测第 11 项）"
    ctx["todo_id"] = result.get("id", "")
    return f"todoId={ctx['todo_id']} url={'有' if result.get('url') else '无'}"


def _step_todo_update(ctx: dict) -> str:
    union = ctx.get("union_id")
    task_id = ctx.get("todo_id")
    if not (union and task_id):
        raise SkipStep("依赖第 10 项（需要先创建待办拿 todoId）")
    dingtalk_api.update_todo(
        union, task_id, description=f"钉钉探针已更新待办描述（{ctx['ts']}）"
    )
    return f"todoId={task_id}"


def _step_stream(ctx: dict) -> str:
    raise SkipStep(
        "Stream 是长连接不是 API；起 run_dingtalk.py 看「通道已启动」日志即可，不计入额度"
    )


def _step_webhook(ctx: dict) -> str:
    url = ctx.get("session_webhook")
    if not url:
        raise SkipStep(
            "需要一条入站消息的 sessionWebhook 临时地址，用 --session-webhook 传入补测"
        )
    response = httpx.post(
        url,
        json={"msgtype": "text", "text": {"content": f"【钉钉探针】sessionWebhook 回复 {ctx['ts']}"}},
        timeout=10.0,
    )
    data = {}
    try:
        data = response.json()
    except Exception:  # noqa: BLE001
        pass
    if response.status_code >= 400 or int(data.get("errcode") or 0) != 0:
        raise RuntimeError(f"sessionWebhook 回复失败：http={response.status_code} body={data}")
    return "sessionWebhook 文本回复成功"


# (编号, 名称, 接口, 权限对照, 是否计入, 处理函数)
STEPS = [
    ("1", "获取 accessToken", "POST /v1.0/oauth2/accessToken", SCOPE_NONE, "不计入", _step_token),
    ("2", "机器人批量单聊", "POST /v1.0/robot/oToMessages/batchSend", SCOPE_TBD, "计入", _step_single_chat),
    ("3", "机器人发群聊", "POST /v1.0/robot/groupMessages/send", SCOPE_TBD, "计入", _step_group_chat),
    ("4", "创建卡片实例", "POST /v1.0/card/instances", SCOPE_TBD, "计入", _step_card_create),
    ("5", "投放卡片到会话", "POST /v1.0/card/instances/deliver", SCOPE_TBD, "计入", _step_card_deliver),
    ("6", "AI 卡片流式推流", "PUT /v1.0/card/streaming", SCOPE_TBD, "计入", _step_card_stream),
    ("7", "卡片整体更新", "PUT /v1.0/card/instances", SCOPE_TBD, "计入", _step_card_update),
    ("8", "发送表单卡(创建+投放)", "同第 4、5 项", SCOPE_TBD, "计入", _step_form_card),
    ("9", "userId 换 unionId", "GET /v1.0/contact/users/batch/get", SCOPE_TBD, "不计入", _step_union_id),
    ("10", "创建待办", "POST /v1.0/todo/users/{unionId}/tasks", SCOPE_TODO, "计入", _step_todo_create),
    ("11", "更新待办", "PUT /v1.0/todo/users/{unionId}/tasks/{taskId}", SCOPE_TODO, "计入", _step_todo_update),
    ("12", "接收消息/卡片回调", "Stream 长连接（非 API）", "—", "不计入", _step_stream),
    ("13", "sessionWebhook 回复", "回调地址 POST（非 OpenAPI）", "—", "不计入", _step_webhook),
]


def _pick_default_sales() -> tuple[str, str]:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT `dingtalk_userid`, `name` FROM `sales_assignee` "
                "WHERE `enabled` = 1 AND `dingtalk_userid` IS NOT NULL "
                "  AND `dingtalk_userid` <> '' "
                "ORDER BY `sort_order`, `dingtalk_userid` LIMIT 1"
            )
            row = cur.fetchone()
    finally:
        conn.close()
    if not row:
        raise SystemExit(
            "sales_assignee 里没有填了 dingtalk_userid 的可派销售；请用 --user-id 指定"
        )
    return str(row["dingtalk_userid"]), str(row.get("name") or "")


def main() -> int:
    parser = argparse.ArgumentParser(description="钉钉渠道探针：逐项真调 13 个调用点")
    parser.add_argument("--user-id", dest="user_id", default="", help="目标用户明文 userId")
    parser.add_argument("--only", default="", help="只跑指定编号，如 2,6,10")
    parser.add_argument("--group-conversation-id", default="", help="第 3 项群聊 openConversationId")
    parser.add_argument("--session-webhook", default="", help="第 13 项入站消息的 sessionWebhook 地址")
    args = parser.parse_args()

    only = {item.strip().lower() for item in args.only.split(",") if item.strip()}

    if not dingtalk_api.is_configured():
        print("钉钉客户端未配置：请检查 .env 的 DINGTALK_CLIENT_ID / DINGTALK_CLIENT_SECRET")
        return 1

    now = datetime.now()
    ctx: dict = {
        "ts": now.strftime("%Y-%m-%d %H:%M:%S"),
        "ts_compact": now.strftime("%Y%m%d%H%M%S"),
        "group_conversation_id": args.group_conversation_id.strip(),
        "session_webhook": args.session_webhook.strip(),
    }

    if args.user_id.strip():
        ctx["user_id"] = args.user_id.strip()
        ctx["target_note"] = "来自 --user-id"
    else:
        user_id, name = _pick_default_sales()
        ctx["user_id"] = user_id
        ctx["target_note"] = f"sales_assignee 首位销售：{name or '(未命名)'}"

    print("=" * 78)
    print("钉钉渠道探针")
    print(f"时间      : {ctx['ts']}")
    print(f"应用      : DINGTALK_CLIENT_ID 已配置")
    print(f"目标      : {ctx['user_id']}  [{ctx['target_note']}]")
    if only:
        print(f"仅执行    : {', '.join(sorted(only))}")
    print("=" * 78)

    results: list[dict] = []
    for no, name, api, scopes, billable, fn in STEPS:
        if only and no.lower() not in only:
            results.append(
                {"no": no, "name": name, "api": api, "scopes": scopes,
                 "billable": billable, "status": "SKIP", "code": None,
                 "detail": "未在 --only 中选中"}
            )
            continue
        try:
            detail = fn(ctx)
            results.append(
                {"no": no, "name": name, "api": api, "scopes": scopes,
                 "billable": billable, "status": "PASS", "code": None,
                 "detail": str(detail or "")}
            )
        except SkipStep as exc:
            results.append(
                {"no": no, "name": name, "api": api, "scopes": scopes,
                 "billable": billable, "status": "SKIP", "code": None,
                 "detail": str(exc)}
            )
        except Exception as exc:  # noqa: BLE001
            text = str(exc)
            code = _code_of(text)
            results.append(
                {"no": no, "name": name, "api": api, "scopes": scopes,
                 "billable": billable, "status": "FAIL", "code": code,
                 "detail": f"[{_classify(text, code)}] {text}"}
            )

    print()
    header = (
        pad("编号", 4) + " " + pad("功能", 20) + " " + pad("接口", 44) + " "
        + pad("结果", 5) + " " + pad("计次", 6) + " " + pad("说明", 56)
    )
    print(header)
    print("-" * 140)
    for item in results:
        line = (
            pad(str(item["no"]), 4) + " " + pad(item["name"], 20) + " "
            + pad(item["api"], 44) + " " + pad(item["status"], 5) + " "
            + pad(item["billable"], 6) + " " + pad(item["detail"], 56)
        )
        print(line)

    passed = [r for r in results if r["status"] == "PASS"]
    failed = [r for r in results if r["status"] == "FAIL"]
    skipped = [r for r in results if r["status"] == "SKIP"]
    billed = [r for r in passed if r["billable"] == "计入"]

    print()
    print(
        f"汇总：PASS {len(passed)} / FAIL {len(failed)} / SKIP {len(skipped)}；"
        f"预计计入 API 次数：{len(billed)} 次"
    )

    if failed:
        print("\n失败项：")
        for item in failed:
            print(f"  - 第 {item['no']} 项 {item['name']}（{item['api']}）：{item['detail']}")
            print(f"    所需权限：{item['scopes']}")
        if any("权限不足" in r["detail"] for r in failed):
            print(
                "\n存在权限不足项：请到钉钉开发者后台 → 应用能力/权限管理 申请对应权限点"
                "（错误文本里的 requiredScopes 就是缺的 scope），重新发布后重跑。"
            )

    print(
        "\n提示：本脚本无法读取钉钉后台用量，请到钉钉开发者后台看「API 调用量」相关统计，"
        "对比本次运行前后的差值，核对上表「计次」列。"
    )
    print(
        "注意：本次会在钉钉里留下测试单聊消息、卡片、待办，项目未接删除接口，"
        "请到会话与待办里手动清理。"
    )
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
