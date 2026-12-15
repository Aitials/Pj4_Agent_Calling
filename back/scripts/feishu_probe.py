"""飞书渠道探针：把飞书 15 项调用（外加 contact.v3.user.get）逐项真调一遍。

用途：
    1. 验证飞书自建应用当前权限能跑通哪些功能（失败项直接给出返回码与含义）；
    2. 输出每项「预计是否计入 API 调用量」，供跑完后去管理后台核对差值；
    3. 相当于飞书渠道的初始化自检：先校验 .env 凭证与目标销售，再逐项调用。

对应文档《飞书与钉钉自建应用API调用量消耗点梳理》表 1 的 15 项，编号一致；
另补一项 2b contact.v3.user.get —— list_all_users 默认 enrich_departments=True
时会对每个成员逐个调用，原表未列。

用法（在项目根目录执行）：
    .venv\\Scripts\\python.exe back\\scripts\\feishu_probe.py
    .venv\\Scripts\\python.exe back\\scripts\\feishu_probe.py --only 3,4,6
    .venv\\Scripts\\python.exe back\\scripts\\feishu_probe.py --mobile 13800001111
    .venv\\Scripts\\python.exe back\\scripts\\feishu_probe.py --open-id ou_xxx
    .venv\\Scripts\\python.exe back\\scripts\\feishu_probe.py ^
        --resource-message-id om_xxx --resource-file-key img_xxx     # 补测第 11 项

默认接收人：
    sales_assignee 里 enabled=1 且 open_id 非空的第一位（按 sort_order）。

副作用与边界：
    - 会真实发出测试文本、卡片、任务、附件，飞书侧没有删除接口，跑完请手动清理；
    - 第 11 项 message_resource.get 需要「用户发给机器人的图片/文件」，脚本造不出来，
      没有传 --resource-message-id / --resource-file-key 时标 SKIP；
    - 第 15 项 WebSocket 是长连接不是 API，不在本脚本内验证，标 SKIP；
    - 「是否计入额度」只做标注，实际数值请去飞书管理后台
      → 费用中心 → 权益数据 → API 调用次数 对比跑前/跑后；
    - 只读接口（通讯录）不会写 feishu_user 等本地表。
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import re
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from lark_oapi.api.cardkit.v1 import (  # noqa: E402
    ContentCardElementRequest,
    ContentCardElementRequestBody,
    CreateCardRequest,
    CreateCardRequestBody,
    SettingsCardRequest,
    SettingsCardRequestBody,
)
from lark_oapi.api.im.v1 import (  # noqa: E402
    CreateFileRequest,
    CreateFileRequestBody,
    CreateImageRequest,
    CreateImageRequestBody,
    GetMessageResourceRequest,
    ReplyMessageRequest,
    ReplyMessageRequestBody,
)

from app.clients import feishu_api  # noqa: E402
from app.core.textfmt import pad  # noqa: E402
from app.db.mysql import connect  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

PROBE_ELEMENT_ID = "probe_md"

# 1x1 透明 PNG，用于 im.v1.image.create
_PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)

# ---------------------------------------------------------------- 权限对照
#
# 只填有代码注释依据的 scope；其余不编造，统一标「待查开放平台文档确认」。
SCOPE_CONTACT_ID = "contact:user.id:readonly（或 contact:user.employee_id:readonly）"
SCOPE_IM_SEND = "im:message:send_as_bot"
SCOPE_IM_MSG = "im:message"
SCOPE_TASK = "task:task:write"
SCOPE_TBD = "待查开放平台文档确认"

# 与代码 feishu_api._ERROR_HINTS 对齐的已知码分类
_CODE_KIND = {
    230027: "权限不足",
    230006: "机器人能力未开",
    230013: "不在应用可用范围",
    230020: "触发频控",
}


class SkipStep(Exception):
    """本步骤需要外部条件或前提步骤，本次跳过。"""


def _code_of(text: str) -> int | None:
    match = re.search(r"code=(\d+)", str(text or ""))
    return int(match.group(1)) if match else None


def _classify(text: str, code: int | None) -> str:
    if code in _CODE_KIND:
        return _CODE_KIND[code]
    low = str(text or "").lower()
    if "permission" in low or "scope" in low or "权限" in str(text or ""):
        return "权限不足"
    return "调用失败"


def _raise_if_failed(response, action: str) -> None:
    if response.success():
        return
    hint = getattr(feishu_api, "_ERROR_HINTS", {}).get(response.code)
    detail = f"{action}失败：code={response.code} msg={response.msg}"
    if hint:
        detail += f"；{hint}"
    raise RuntimeError(detail)


def _probe_stream_card_json() -> str:
    """最小流式卡片 JSON 2.0：与 channels/feishu.py 的模板同结构。"""
    card = {
        "schema": "2.0",
        "header": {"title": {"tag": "plain_text", "content": "飞书探针 · 流式卡片"}},
        "config": {
            "streaming_mode": True,
            "summary": {"content": "正在测试…"},
            "streaming_config": {
                "print_frequency_ms": {"default": 70},
                "print_step": {"default": 1},
                "print_strategy": "fast",
            },
        },
        "body": {
            "elements": [
                {"tag": "markdown", "content": "初始化", "element_id": PROBE_ELEMENT_ID}
            ]
        },
    }
    return json.dumps(card, ensure_ascii=False)


# ---------------------------------------------------------------- 各步骤


def _step_resolve(ctx: dict) -> str:
    if not ctx.get("mobile"):
        raise SkipStep("未传 --mobile，跳过（传 --mobile 138xxxx 后重跑）")
    found = feishu_api.resolve_open_ids(mobiles=[ctx["mobile"]])
    if not found:
        raise RuntimeError(
            f"手机号 {ctx['mobile']} 在通讯录里查不到（未入企业/已离职/号码不对）"
        )
    open_id = found[0]["open_id"]
    ctx.setdefault("open_id", open_id)
    return f"open_id={open_id}"


def _step_list_users(ctx: dict) -> str:
    users = feishu_api.list_all_users(enrich_departments=False)
    return f"可见成员 {len(users)} 人"


def _step_user_get(ctx: dict) -> str:
    open_id = ctx.get("open_id")
    if not open_id:
        raise SkipStep("缺少目标 open_id")
    detail = feishu_api._get_user_detail(open_id)
    if detail is None:
        raise RuntimeError("user.get 返回空（不在可见范围或已离职）")
    _ids, path = feishu_api._extract_departments(detail)
    return f"部门：{path or '(无)'}"


def _step_text(ctx: dict) -> str:
    result = feishu_api.send_text(
        ctx["open_id"], f"【飞书探针】文本消息测试 {ctx['ts']}（可直接忽略）"
    )
    mid = (result or {}).get("message_id", "")
    ctx["text_message_id"] = mid
    return f"message_id={mid}"


def _step_card(ctx: dict) -> str:
    card = feishu_api.build_task_card(
        "【飞书探针】卡片测试", "probe", f"探针发送于 {ctx['ts']}，可直接忽略。"
    )
    result = feishu_api.send_card(ctx["open_id"], card)
    mid = (result or {}).get("message_id", "")
    ctx["card_message_id"] = mid
    return f"message_id={mid}"


def _step_reply(ctx: dict) -> str:
    mid = ctx.get("text_message_id")
    if not mid:
        raise SkipStep("依赖第 3 项（需要先发出 text 消息拿 message_id）")
    client = feishu_api._get_client()
    request = (
        ReplyMessageRequest.builder()
        .message_id(mid)
        .request_body(
            ReplyMessageRequestBody.builder()
            .msg_type("text")
            .content(
                json.dumps(
                    {"text": f"【飞书探针】回复消息测试 {ctx['ts']}"}, ensure_ascii=False
                )
            )
            .build()
        )
        .build()
    )
    response = client.im.v1.message.reply(request)
    _raise_if_failed(response, "回复消息")
    return f"reply to {mid}"


def _step_patch(ctx: dict) -> str:
    mid = ctx.get("card_message_id")
    if not mid:
        raise SkipStep("依赖第 4 项（需要先发出 card 消息拿 message_id）")
    card = {
        "schema": "2.0",
        "header": {"title": {"tag": "plain_text", "content": "飞书探针 · 卡片已更新"}},
        "body": {
            "elements": [
                {
                    "tag": "markdown",
                    "content": f"message.patch 更新成功（{ctx['ts']}）",
                }
            ]
        },
    }
    feishu_api.update_card(mid, card)
    return f"patched {mid}"


def _step_cardkit_create(ctx: dict) -> str:
    client = feishu_api._get_client()
    request = (
        CreateCardRequest.builder()
        .request_body(
            CreateCardRequestBody.builder()
            .type("card_json")
            .data(_probe_stream_card_json())
            .build()
        )
        .build()
    )
    response = client.cardkit.v1.card.create(request)
    _raise_if_failed(response, "创建流式卡片")
    card_id = str(getattr(response.data, "card_id", "") or "")
    if not card_id:
        raise RuntimeError("创建卡片成功但响应缺少 card_id")
    ctx["cardkit_card_id"] = card_id
    return f"card_id={card_id}"


def _step_cardkit_content(ctx: dict) -> str:
    card_id = ctx.get("cardkit_card_id")
    if not card_id:
        raise SkipStep("依赖第 7 项（需要先创建流式卡片拿 card_id）")
    client = feishu_api._get_client()
    request = (
        ContentCardElementRequest.builder()
        .card_id(card_id)
        .element_id(PROBE_ELEMENT_ID)
        .request_body(
            ContentCardElementRequestBody.builder()
            .content(f"飞书探针：流式内容刷新 {ctx['ts']}")
            .sequence(1)
            .uuid(str(uuid.uuid4()))
            .build()
        )
        .build()
    )
    response = client.cardkit.v1.card_element.content(request)
    _raise_if_failed(response, "刷新流式卡片")
    return f"card_id={card_id}"


def _step_cardkit_settings(ctx: dict) -> str:
    card_id = ctx.get("cardkit_card_id")
    if not card_id:
        raise SkipStep("依赖第 7 项（需要先创建流式卡片拿 card_id）")
    client = feishu_api._get_client()
    request = (
        SettingsCardRequest.builder()
        .card_id(card_id)
        .request_body(
            SettingsCardRequestBody.builder()
            .settings(json.dumps({"config": {"streaming_mode": False}}, ensure_ascii=False))
            .sequence(2)
            .uuid(str(uuid.uuid4()))
            .build()
        )
        .build()
    )
    response = client.cardkit.v1.card.settings(request)
    _raise_if_failed(response, "关闭流式卡片")
    return f"card_id={card_id}"


def _step_upload(ctx: dict) -> str:
    client = feishu_api._get_client()

    image_request = (
        CreateImageRequest.builder()
        .request_body(
            CreateImageRequestBody.builder()
            .image_type("message")
            .image(io.BytesIO(_PNG_1X1))
            .build()
        )
        .build()
    )
    image_response = client.im.v1.image.create(image_request)
    _raise_if_failed(image_response, "上传图片")
    image_key = str(getattr(image_response.data, "image_key", "") or "")
    if not image_key:
        raise RuntimeError("上传图片成功但缺少 image_key")

    file_name = f"feishu_probe_{ctx['ts_compact']}.txt"
    file_request = (
        CreateFileRequest.builder()
        .request_body(
            CreateFileRequestBody.builder()
            .file_type("stream")
            .file_name(file_name)
            .file(io.BytesIO(b"feishu probe file\n"))
            .build()
        )
        .build()
    )
    file_response = client.im.v1.file.create(file_request)
    _raise_if_failed(file_response, "上传文件")
    file_key = str(getattr(file_response.data, "file_key", "") or "")
    if not file_key:
        raise RuntimeError("上传文件成功但缺少 file_key")

    return f"image_key={image_key} file_key={file_key}"


def _step_resource(ctx: dict) -> str:
    mid = ctx.get("resource_message_id")
    key = ctx.get("resource_file_key")
    if not (mid and key):
        raise SkipStep(
            "需先在飞书给机器人发一张图片或一个文件，再用 "
            "--resource-message-id 与 --resource-file-key 补测"
        )
    client = feishu_api._get_client()
    request = (
        GetMessageResourceRequest.builder()
        .message_id(mid)
        .file_key(key)
        .type(ctx.get("resource_type") or "image")
        .build()
    )
    response = client.im.v1.message_resource.get(request)
    _raise_if_failed(response, "下载消息资源")
    size: int | None = None
    if getattr(response, "file", None) is not None:
        try:
            size = len(response.file.read())
        except Exception:  # noqa: BLE001
            size = None
    return f"下载 {size} 字节" if size is not None else "下载成功"


def _step_task_create(ctx: dict) -> str:
    due = int((datetime.now() + timedelta(days=1)).timestamp() * 1000)
    guid = feishu_api.create_task(
        "【飞书探针】渠道测试任务",
        [ctx["open_id"]],
        description=f"飞书渠道探针自动创建（{ctx['ts']}），可直接删除。",
        due_ms=due,
    )
    guid = str(guid or "")
    if not guid:
        raise RuntimeError("创建任务成功但缺少 task guid")
    ctx["task_guid"] = guid
    return f"task_guid={guid}"


def _step_task_patch(ctx: dict) -> str:
    guid = ctx.get("task_guid")
    if not guid:
        raise SkipStep("依赖第 12 项（需要先创建任务拿 guid）")
    feishu_api.update_task_description(guid, f"飞书探针已更新任务描述（{ctx['ts']}）")
    return f"task_guid={guid}"


def _step_attachment(ctx: dict) -> str:
    guid = ctx.get("task_guid")
    if not guid:
        raise SkipStep("依赖第 12 项（需要先创建任务拿 guid）")
    content = f"# 飞书探针附件\n\n生成时间：{ctx['ts']}\n".encode("utf-8")
    result = feishu_api.upload_task_attachment(
        guid, f"feishu_probe_{ctx['ts_compact']}.md", content
    )
    att_guid = str(result.get("guid") or "")
    detail = f"guid={att_guid} url={'有' if result.get('url') else '无'}"
    # upload 返回无 url 时内部才会调 attachment.get；这里主动补调一次，确保该接口也被验证
    fetched = feishu_api._fetch_attachment_url(att_guid)
    detail += f" attachment.get={'有链接' if fetched else '无'}"
    return detail


def _step_websocket(ctx: dict) -> str:
    raise SkipStep(
        "WebSocket 是长连接不是 API；用 run_feishu.py 起进程看「通道已启动」日志即可，不计入额度"
    )


# (编号, 名称, 接口, 权限对照, 是否计入, 处理函数)
STEPS = [
    ("1", "手机号换 open_id", "contact.v3.user.batch_get_id", SCOPE_CONTACT_ID, "不计入", _step_resolve),
    ("2", "拉取通讯录成员", "contact.v3.user.list", SCOPE_TBD, "不计入", _step_list_users),
    ("2b", "成员详情(取部门)", "contact.v3.user.get", SCOPE_TBD, "不计入", _step_user_get),
    ("3", "主动发文本", "im.v1.message.create", SCOPE_IM_SEND, "计入", _step_text),
    ("4", "主动发卡片", "im.v1.message.create", SCOPE_IM_SEND, "计入", _step_card),
    ("5", "回复消息", "im.v1.message.reply", SCOPE_IM_MSG, "计入", _step_reply),
    ("6", "更新已发卡片", "im.v1.message.patch", SCOPE_IM_MSG, "计入", _step_patch),
    ("7", "创建流式卡片", "cardkit.v1.card.create", SCOPE_TBD, "计入", _step_cardkit_create),
    ("8", "流式刷新正文", "cardkit.v1.card_element.content", SCOPE_TBD, "计入", _step_cardkit_content),
    ("9", "关闭流式卡片", "cardkit.v1.card.settings", SCOPE_TBD, "计入", _step_cardkit_settings),
    ("10", "上传图片/文件", "im.v1.image.create + file.create", SCOPE_TBD, "计入", _step_upload),
    ("11", "下载消息资源", "im.v1.message_resource.get", SCOPE_TBD, "计入", _step_resource),
    ("12", "创建任务", "task.v2.task.create", SCOPE_TASK, "计入", _step_task_create),
    ("13", "更新任务描述", "task.v2.task.patch", SCOPE_TASK, "计入", _step_task_patch),
    ("14", "任务附件上传/详情", "task.v2.attachment.upload + get", SCOPE_TASK, "计入", _step_attachment),
    ("15", "接收消息长连接", "WebSocket 事件订阅(非 API)", "—", "不计入", _step_websocket),
]


def _pick_default_sales() -> tuple[str, str]:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT `open_id`, `name` FROM `sales_assignee` "
                "WHERE `enabled` = 1 AND `open_id` IS NOT NULL AND `open_id` <> '' "
                "ORDER BY `sort_order`, `open_id` LIMIT 1"
            )
            row = cur.fetchone()
    finally:
        conn.close()
    if not row:
        raise SystemExit(
            "sales_assignee 里没有可派销售，无法自动选接收人；请先用 --open-id 指定"
        )
    return str(row["open_id"]), str(row.get("name") or "")


def main() -> int:
    parser = argparse.ArgumentParser(description="飞书渠道探针：逐项真调 15+1 个接口")
    parser.add_argument("--open-id", dest="open_id", default="", help="目标用户 open_id")
    parser.add_argument("--mobile", default="", help="目标用户手机号（用于第 1 项）")
    parser.add_argument("--only", default="", help="只跑指定编号，如 3,4,6 或 2b")
    parser.add_argument("--resource-message-id", default="", help="第 11 项：入站消息 id")
    parser.add_argument("--resource-file-key", default="", help="第 11 项：消息里的资源 key")
    parser.add_argument(
        "--resource-type", default="image", choices=["image", "file"],
        help="第 11 项：资源类型（默认 image）",
    )
    args = parser.parse_args()

    only = {item.strip().lower() for item in args.only.split(",") if item.strip()}

    # 配置前置校验（相当于初始化自检）
    if not feishu_api._get_client():
        print("飞书客户端初始化失败：请检查 .env 的 FEISHU_APP_ID / FEISHU_APP_SECRET")
        return 1

    now = datetime.now()
    ctx: dict = {
        "ts": now.strftime("%Y-%m-%d %H:%M:%S"),
        "ts_compact": now.strftime("%Y%m%d%H%M%S"),
        "mobile": args.mobile.strip(),
        "resource_message_id": args.resource_message_id.strip(),
        "resource_file_key": args.resource_file_key.strip(),
        "resource_type": args.resource_type,
    }

    if args.open_id.strip():
        ctx["open_id"] = args.open_id.strip()
        ctx["target_note"] = "来自 --open-id"
    elif args.mobile.strip():
        ctx["target_note"] = "来自 --mobile（第 1 项解析）"
    else:
        open_id, name = _pick_default_sales()
        ctx["open_id"] = open_id
        ctx["target_note"] = f"sales_assignee 首位销售：{name or '(未命名)'}"

    print("=" * 78)
    print("飞书渠道探针")
    print(f"时间      : {ctx['ts']}")
    print(f"应用      : {feishu_api._get_client() is not None and 'FEISHU_APP_ID 已配置' or '未配置'}")
    print(f"目标      : {ctx.get('open_id') or '(待第 1 项解析)'}  [{ctx['target_note']}]")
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
        pad("编号", 4) + " " + pad("功能", 18) + " " + pad("接口", 34) + " "
        + pad("结果", 5) + " " + pad("计次", 6) + " " + pad("说明", 60)
    )
    print(header)
    print("-" * 130)
    for item in results:
        line = (
            pad(str(item["no"]), 4) + " " + pad(item["name"], 18) + " "
            + pad(item["api"], 34) + " " + pad(item["status"], 5) + " "
            + pad(item["billable"], 6) + " " + pad(item["detail"], 60)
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
        perm_failed = [r for r in failed if "权限不足" in r["detail"]]
        if perm_failed:
            print(
                "\n存在权限不足项：请到飞书开发者后台 → 权限管理 申请对应 scope，"
                "重新发布版本后重跑本探针。"
            )

    print(
        "\n提示：本脚本无法读取飞书后台用量，请到 飞书管理后台 → 费用中心 → 权益数据 "
        "→ API 调用次数，对比本次运行前后的差值，核对上表「计次」列。"
    )
    print(
        "注意：本次会在飞书里留下测试文本/卡片/任务/附件，项目未接删除接口，"
        "请到会话与任务里手动清理。"
    )
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
