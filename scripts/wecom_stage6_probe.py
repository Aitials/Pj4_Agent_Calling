"""企业微信 · 阶段 6 探针（待办 / 日程，走官方 wecom-cli）。

只做可行性实验，不改业务代码。分四个阶段，默认全部只读：

    # 1) 环境与授权（无副作用；缺 CLI / 未授权会以退出码 3 中止）
    python scripts/wecom_stage6_probe.py --phase env

    # 2) 发现 todo / calendar 的真实方法与 schema（需要已授权）
    python scripts/wecom_stage6_probe.py --phase discover

    # 3) 待办 dry-run：只做本地参数校验，不真正创建
    python scripts/wecom_stage6_probe.py --phase todo

    # 4) 日程 dry-run
    python scripts/wecom_stage6_probe.py --phase calendar

    # 5) 日程附件探针：验证官方 schema 是否支持 attachments
    python scripts/wecom_stage6_probe.py --phase calendar-attach

    # 6) 附件降级方案：md 上传微盘，把链接写进日程 description
    python scripts/wecom_stage6_probe.py --phase calendar-attach --fallback --schedule-id <日程ID>

    # 7) 待办描述校验（阶段 6.8 定稿方案）：换行保真 / 3900 字符 / followers 是否被覆盖
    python scripts/wecom_stage6_probe.py --phase todo-desc --confirm
    #    指定派单对象工号时，会验证「update 后参与人是否还在」
    python scripts/wecom_stage6_probe.py --phase todo-desc --confirm --assignee <工号>
    #    额外验证「update 不带 followers 会不会把参与人清空」（有风险，默认不跑）
    python scripts/wecom_stage6_probe.py --phase todo-desc --confirm --assignee <工号> --test-omit-followers
    #    验证 4000 上限是硬约束（超长应被拒绝）
    python scripts/wecom_stage6_probe.py --phase todo-desc --confirm --test-overflow
    #    跑完删除测试待办（默认保留，便于客户端肉眼确认换行/长度）
    python scripts/wecom_stage6_probe.py --phase todo-desc --confirm --cleanup

    # 8) 通讯录按姓名找人：验证能否取到他人明文 userid（派单前置）
    python scripts/wecom_stage6_probe.py --phase contact --keyword 张三

    # 确认请求体没问题后，才真实创建（带 --confirm）
    python scripts/wecom_stage6_probe.py --phase todo --confirm
    python scripts/wecom_stage6_probe.py --phase calendar --confirm

前置条件（官方文档）：
    Node.js >= 18；`npm install -g @wecom/cli`；
    由本人执行 `wecom-cli auth init`（扫码或 --manual 填 Bot ID / Secret）。
    未安装 wecom-cli 时会自动退回 `npx -y @wecom/cli`。

退出码：0 成功；1 运行时失败；2 用法错误；3 环境/授权卡点。
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_USAGE = 2
EXIT_BLOCKED = 3


def _find_cli(explicit: str = "") -> tuple[list[str], str]:
    """优先用全局 wecom-cli，其次用 node 直跑 npx，最后才退回 npx 命令。"""
    if explicit:
        parts = explicit.split()
        if shutil.which(parts[0]):
            return parts, explicit
        return [], explicit

    found = shutil.which("wecom-cli")
    if found and not found.lower().endswith((".cmd", ".bat", ".ps1")):
        return [found], "wecom-cli"

    # Windows 上 npx 是 .cmd 包装，直接传 JSON 参数会被 cmd 解析坏；
    # 用 node 跑 npx-cli.js 可以原样传递参数。
    node = shutil.which("node")
    if node:
        npx_js = Path(node).parent / "node_modules" / "npm" / "bin" / "npx-cli.js"
        if npx_js.exists():
            return [node, str(npx_js), "-y", "@wecom/cli"], "npx @wecom/cli (node)"

    if shutil.which("npx"):
        return ["npx", "-y", "@wecom/cli"], "npx @wecom/cli"
    return [], ""


def _run(cmd: list[str], timeout: float) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return 124, "", f"命令超时（{timeout:.0f} 秒）"
    except FileNotFoundError as exc:
        return 127, "", str(exc)
    return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()


def _print_result(code: int, out: str, err: str) -> None:
    if out:
        print(f"[stdout]\n{out}")
    if err:
        print(f"[stderr]\n{err}")
    print(f"[exit] {code}")


def _auth_status(cli: list[str], timeout: float) -> str:
    code, out, err = _run([*cli, "auth", "show", "--status"], timeout)
    if code != 0:
        return f"unknown(exit={code})" + (f" {err[:200]}" if err else "")
    return out.strip() or "unknown"


def phase_env(cli: list[str], name: str, timeout: float) -> int:
    print("=== 阶段 1：环境与授权 ===")
    node = shutil.which("node")
    if not node:
        print("BLOCKED 缺少 Node.js（需要 >= 18）")
        return EXIT_BLOCKED
    code, out, err = _run([node, "--version"], 30)
    print(f"node: {out or err} (exit={code})")
    if code != 0:
        print("BLOCKED Node.js 不可执行")
        return EXIT_BLOCKED

    npm_js = Path(node).parent / "node_modules" / "npm" / "bin" / "npm-cli.js"
    npm_cmd = [node, str(npm_js), "--version"] if npm_js.exists() else ["npm", "--version"]
    code, out, err = _run(npm_cmd, 30)
    print(f"npm: {out or err} (exit={code})")
    if code != 0:
        print("BLOCKED 缺少 npm，无法拉取 wecom-cli")
        return EXIT_BLOCKED

    if not cli:
        print("BLOCKED 未找到 wecom-cli，也没有 npx")
        print("请执行：npm install -g @wecom/cli")
        return EXIT_BLOCKED

    code, out, err = _run([*cli, "--version"], timeout)
    print(f"CLI（{name}）版本：{out or err or '-'} (exit={code})")
    if code != 0:
        print("BLOCKED CLI 不可执行；若是 npx，请检查网络能否拉取 @wecom/cli")
        return EXIT_BLOCKED

    status = _auth_status(cli, timeout)
    print(f"授权状态：{status}")
    if status != "authorized":
        print("BLOCKED 尚未授权。请在你自己的终端执行（交互式，探针无法代做）：")
        print("  wecom-cli auth init            # 扫码，或用 --manual 手动填 Bot ID / Secret")
        return EXIT_BLOCKED

    print("PASS 环境与授权就绪")
    return EXIT_OK


def phase_discover(cli: list[str], timeout: float) -> int:
    print("=== 阶段 2：发现 todo / calendar 方法 ===")
    for service in ("todo", "calendar"):
        code, out, err = _run([*cli, service, "--help"], timeout)
        print(f"\n--- {service} --help (exit={code}) ---")
        _print_result(code, out, err)
        if code != 0:
            return EXIT_FAIL

    code, out, err = _run([*cli, "schema", "list"], timeout)
    print(f"\n--- schema list 中与 todo/calendar 相关的方法 (exit={code}) ---")
    for line in (out or "").splitlines():
        text = line.lower()
        if "todo" in text or "calendar" in text:
            print(line)
    if err:
        print(f"[stderr] {err[:500]}")
    return EXIT_OK if code == 0 else EXIT_FAIL


def _default_todo_payload() -> dict:
    """todo.create 的真实 schema：{"items": [{"title", "deadline", ...}]}。"""
    stamp = datetime.now().strftime("%m%d-%H%M%S")
    deadline = (datetime.now() + timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M:%S")
    return {
        "items": [
            {
                "title": f"企微探针待办-{stamp}",
                "description": "阶段 6 探针自动创建，可直接删除",
                "deadline": {"type": "datetime", "value": deadline},
                "remind_at_deadline": True,
            }
        ]
    }


def _default_calendar_payload() -> dict:
    """calendar.schedules.create 的真实 schema：subject + begin_time + end_time。"""
    stamp = datetime.now().strftime("%m%d-%H%M%S")
    start = (datetime.now() + timedelta(minutes=10)).replace(second=0, microsecond=0)
    end = start + timedelta(minutes=30)
    fmt = "%Y-%m-%d %H:%M:%S"
    return {
        "subject": f"企微探针日程-{stamp}",
        "begin_time": start.strftime(fmt),
        "end_time": end.strftime(fmt),
    }


def phase_call(
    cli: list[str],
    service: str,
    method: str,
    payload: dict,
    *,
    confirm: bool,
    timeout: float,
) -> int:
    dry_run = not confirm
    body = json.dumps(payload, ensure_ascii=False)
    # 方法名可能带嵌套资源，如 "schedules create"
    cmd = [*cli, service, *method.split(), "--json", body]
    if dry_run:
        cmd.append("--dry-run")

    print(f"=== {'dry-run' if dry_run else '真实创建'}：{service} {method} ===")
    print(f"请求体：{body}")
    code, out, err = _run(cmd, timeout)
    _print_result(code, out, err)

    if code != 0:
        print("FAIL 调用失败；请对照上面的 stdout/schema 修正 payload 后重试")
        return EXIT_FAIL
    if dry_run:
        print("PASS dry-run 通过；确认无误后加 --confirm 真实创建")
        return EXIT_OK

    print("PASS 已提交；如果返回里带 id，请到企微客户端确认是否可见")
    print("提示：测试数据如需清理，可用对应 service 的删除方法（方法名见 discover 输出）")
    return EXIT_OK


def _parse_json(out: str) -> dict:
    """CLI 输出可能带 BOM 或前后提示，尽量取出第一个 JSON 对象。"""
    text = (out or "").lstrip("\ufeff").strip()
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        pass
    start = text.find("{")
    if start >= 0:
        try:
            data = json.loads(text[start:])
            return data if isinstance(data, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


def _ensure_sample_md(path: Path) -> Path:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "# 企微探针附件\n\n这是阶段 6 探针生成的 Markdown 文件，可直接删除。\n",
            encoding="utf-8",
        )
    return path


def phase_calendar_attach(
    cli: list[str],
    *,
    schedule_id: str,
    fallback: bool,
    attach_file: str,
    confirm: bool,
    timeout: float,
) -> int:
    """验证日程能否挂 md 附件；不支持时给出微盘链接降级方案。"""
    print("=== 日程附件探针 ===")
    md = _ensure_sample_md(
        Path(attach_file) if attach_file else PROJECT_ROOT / "state" / "wecom_probe_attachment.md"
    )
    print(f"样例文件：{md}")

    # 1) 官方 schema 是否接受 attachments：用 dry-run 看 CLI 会不会保留该字段
    payload = _default_calendar_payload()
    payload["attachments"] = [{"file_name": md.name, "media_id": "PROBE_MEDIA_ID"}]
    cmd = [
        *cli, "calendar", "schedules", "create",
        "--json", json.dumps(payload, ensure_ascii=False), "--dry-run",
    ]
    code, out, err = _run(cmd, timeout)
    print("\n--- 带 attachments 的 create dry-run ---")
    _print_result(code, out, err)

    sent = _parse_json(out).get("payload")
    retained = isinstance(sent, dict) and "attachments" in sent
    if code != 0:
        print("结论：CLI 直接拒绝了 attachments 字段 → 官方不支持日程附件")
        supported = False
    elif retained:
        print("注意：dry-run 保留了 attachments，需真实创建才能确认，官方 --doc 未声明该字段")
        supported = None
    else:
        print("结论：CLI 丢弃了 attachments 字段 → 官方 schema 不支持日程附件")
        supported = False

    # 2) 媒体上传：证明 md 能进企微媒体库（与能否挂到日程是两件事）
    code, out, err = _run(
        [*cli, "media", "upload", "--file-path", str(md), "--type", "file"], timeout
    )
    print("\n--- media upload ---")
    _print_result(code, out, err)
    media_id = _parse_json(out).get("media_id")
    if code == 0:
        print(f"媒体上传成功 media_id={media_id or '-'}（可作为消息附件，但日程无字段引用）")

    # 2.1) --confirm：真实创建一次，验证后端是接受、忽略还是拒绝 attachments
    if retained and confirm:
        real = _default_calendar_payload()
        real["attachments"] = [
            {"file_name": md.name, "media_id": media_id or "PROBE_MEDIA_ID"}
        ]
        code, out, err = _run(
            [
                *cli, "calendar", "schedules", "create",
                "--json", json.dumps(real, ensure_ascii=False),
            ],
            timeout,
        )
        print("\n--- 真实创建（带 attachments） ---")
        _print_result(code, out, err)
        if code != 0:
            print("结论：后端拒绝 attachments → 官方不支持日程附件")
            return EXIT_OK
        created = str(_parse_json(out).get("schedule_id") or "")
        print(f"测试日程已创建 schedule_id={created or '-'}（可稍后取消）")
        if not created:
            return EXIT_OK
        code, out, err = _run(
            [*cli, "calendar", "schedules", "get", "--schedule-ids", created], timeout
        )
        print("\n--- 回读日程 ---")
        _print_result(code, out, err)
        text = json.dumps(_parse_json(out), ensure_ascii=False)
        if "attach" in text.lower() or md.name in text:
            print("PASS 后端保留了附件信息 → 日程附件可能可用（需客户端确认）")
        else:
            print("结论：创建成功但回读无附件字段 → 后端静默忽略，官方不支持日程附件")

    if supported is not False and not fallback and not confirm:
        print("\n如需继续真实创建验证，请告诉我；默认不做写操作。")
        return EXIT_OK

    if not fallback:
        print("\n降级方案：加 --fallback --schedule-id <日程ID>，把 md 上传微盘并把链接写进日程备注")
        return EXIT_OK

    # 3) 降级：md 上传微盘 → 取链接 → 写入日程 description
    print("\n--- 降级方案：微盘链接写入备注 ---")
    code, out, err = _run(
        [*cli, "disk", "files", "upload", "--file-path", str(md)], timeout
    )
    _print_result(code, out, err)
    if code != 0:
        return EXIT_FAIL
    file_id = str(_parse_json(out).get("id") or "")
    if not file_id:
        print("FAIL 微盘上传未返回文件 id")
        return EXIT_FAIL

    code, out, err = _run(
        [*cli, "disk", "files", "get", "--json", json.dumps({"file_id": file_id})], timeout
    )
    _print_result(code, out, err)
    info = _parse_json(out)
    link = str(info.get("doc_url") or info.get("url") or "")
    print(f"微盘文件 id={file_id} link={link or '-'}")
    if not link:
        print("FAIL 微盘未返回可访问链接，降级方案不可用")
        return EXIT_FAIL

    if not schedule_id:
        print("FAIL 缺少 --schedule-id，无法写入日程备注")
        return EXIT_USAGE

    desc = f"附件（Markdown）：{md.name}\n{link}"
    code, out, err = _run(
        [
            *cli, "calendar", "schedules", "update",
            "--json", json.dumps(
                {"schedule_id": schedule_id, "description": desc}, ensure_ascii=False
            ),
        ],
        timeout,
    )
    print("\n--- 更新日程备注 ---")
    _print_result(code, out, err)
    if code != 0:
        return EXIT_FAIL

    code, out, err = _run(
        [*cli, "calendar", "schedules", "get", "--schedule-ids", schedule_id], timeout
    )
    print("\n--- 回读日程 ---")
    _print_result(code, out, err)
    detail = _parse_json(out)
    text = json.dumps(detail, ensure_ascii=False)
    if link in text:
        print("PASS 链接已写入日程备注，降级方案可用")
        return EXIT_OK
    print("FAIL 回读未找到链接，请检查 update 结果")
    return EXIT_FAIL


# ---------------------------------------------------------------------------
# 待办描述承载简报（阶段 6.8 定稿方案）与通讯录找人
# ---------------------------------------------------------------------------

# 官方 limit 是「字节」不是字符：2026-12-01 实测 3900 个汉字（≈11700 字节）被
# 40058 拒绝（要求 字符串长度 <= 4000）。中文按 3 字节算，4000 字节≈1333 汉字。
DESC_SAFE_BYTES = 3900
DESC_OVER_BYTES = 4100
# 说明用：中文在 UTF-8 下占 3 字节
CHINESE_BYTES = 3

# _cli_call 检测到授权失效时置位，调用方据此返回 EXIT_BLOCKED
_AUTH_BLOCKED = {"value": False}


def _unwrap(data: dict) -> dict:
    """CLI-Wrap 模式会把业务数据放在 result 里，统一剥一层。"""
    if isinstance(data.get("result"), dict):
        return data["result"]
    return data


def _is_auth_error(text: str) -> bool:
    if "AuthError" in text or "需要授权" in text:
        return True
    data = _parse_json(text)
    error = data.get("error") if isinstance(data, dict) else None
    return isinstance(error, dict) and error.get("code") in (893201, 893999)


def _cli_call(
    cli: list[str], service: str, method: str, payload: dict, timeout: float
) -> tuple[int, dict]:
    """调用一个 CLI 方法，返回 (退出码, 已解包的业务数据)。"""
    cmd = [*cli, service, *method.split(), "--json", json.dumps(payload, ensure_ascii=False)]
    code, out, err = _run(cmd, timeout)
    if code != 0:
        if _is_auth_error(f"{out}\n{err}"):
            _AUTH_BLOCKED["value"] = True
            print(
                "BLOCKED 授权失效。请重新授权后重跑本次探针：\n"
                "  wecom-cli auth init --noninteractive --no-browser "
                "--output-qrcode state/wecom_auth_qr.png"
            )
        else:
            print(f"[stdout] {out[:800]}")
            print(f"[stderr] {err[:400]}")
    return code, _unwrap(_parse_json(out))


def _todo_get(cli: list[str], todo_id: str, timeout: float) -> dict:
    code, data = _cli_call(cli, "todo", "get", {"items": [{"todo_id": todo_id}]}, timeout)
    items = data.get("items") or []
    return items[0] if items and isinstance(items[0], dict) else {}


def _followers_of(detail: dict) -> list[str]:
    return [
        str(row.get("userid"))
        for row in (detail.get("followers") or [])
        if isinstance(row, dict) and row.get("userid")
    ]


def _bytes_of(text: str) -> int:
    return len(str(text or "").encode("utf-8"))


def _long_desc(byte_budget: int, marker: str) -> str:
    """按 **UTF-8 字节** 构造中文描述，用于验证上限与截断。"""
    head = f"【长文本校验 {marker}】\n"
    line = "客户关注价格与交付周期，需要销售在 24 小时内回访并给出书面报价方案。\n"
    text = head
    while _bytes_of(text + line) <= byte_budget:
        text += line
    # 剩余空间用单字补齐，尽量贴近预算边界
    rest = byte_budget - _bytes_of(text)
    if rest >= CHINESE_BYTES:
        text += "填" * (rest // CHINESE_BYTES)
    return text


def _check(name: str, ok: bool, detail: str = "") -> bool:
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"（{detail}）" if detail else ""))
    return ok


def _mask_uid(userid: str) -> str:
    text = str(userid or "")
    if len(text) <= 8:
        return text
    return f"{text[:4]}…{text[-4:]}"


def phase_todo_desc(
    cli: list[str],
    *,
    assignee: str,
    confirm: bool,
    cleanup: bool,
    test_omit: bool,
    test_overflow: bool,
    timeout: float,
) -> int:
    """验证「简报写进待办描述」方案：换行保真、长文本、参与人覆盖行为。"""
    stamp = datetime.now().strftime("%m%d-%H%M%S")
    title = f"企微探针-描述校验-{stamp}"
    basic = (
        "高意向客户跟进｜探针客户\n"
        "企业：探针客户\n"
        "电话：13800000000\n"
        "一知意向：高意向（code HIGH）\n"
        "判定理由：明确要求报价\n"
        "客户关注点：价格\n"
        "通话记录：probe-record-1\n"
        "\n【AI 分析报告】\n"
        "第一行：客户主动询问报价\n"
        "第二行：约定明天回电\n"
    )
    print("=== 待办描述校验（阶段 6.8）===")
    print(f"标题：{title}")
    print(f"基础描述：{len(basic)} 字符 / {basic.count(chr(10))} 个换行")

    create_payload: dict = {
        "items": [{"title": title, "description": basic, "remind_at_deadline": False}]
    }
    if assignee:
        create_payload["items"][0]["follower_ids"] = [assignee]
    print(f"create 请求体：{json.dumps(create_payload, ensure_ascii=False)[:400]}")

    if not confirm:
        print("\ndry-run：未加 --confirm，只打印请求体，不做写操作")
        print("PASS dry-run 通过；确认后加 --confirm 真实创建")
        return EXIT_OK

    code, data = _cli_call(cli, "todo", "create", create_payload, timeout)
    if code != 0:
        return EXIT_BLOCKED if _AUTH_BLOCKED["value"] else EXIT_FAIL
    items = data.get("items") or []
    todo_id = str((items[0] or {}).get("todo_id") or "") if items else ""
    if not todo_id:
        print(f"FAIL 创建未返回 todo_id：{json.dumps(data, ensure_ascii=False)[:400]}")
        return EXIT_FAIL
    print(f"待办已创建 todo_id={todo_id}")

    success = True

    # 1) 换行与内容保真
    detail = _todo_get(cli, todo_id, timeout)
    got = str(detail.get("description") or "")
    success &= _check(
        "描述换行与内容原样保留",
        got == basic,
        f"回读 {len(got)} 字符 / {_bytes_of(got)} 字节 / {got.count(chr(10))} 个换行",
    )
    if got != basic:
        print("  回读内容前 300 字：" + json.dumps(got[:300], ensure_ascii=False))
    original_followers = _followers_of(detail)
    print(f"当前参与人：{original_followers or '（空）'}")

    # 2) 长文本改写 + 参与人回填
    long_desc = _long_desc(DESC_SAFE_BYTES, "3900B")
    followers = [assignee] if assignee else original_followers
    update_payload: dict = {"items": [{"todo_id": todo_id, "description": long_desc}]}
    if followers:
        update_payload["items"][0]["followers"] = [{"userid": uid} for uid in followers]
    print(f"\nupdate 请求体：{json.dumps(update_payload, ensure_ascii=False)[:200]}…")
    code, _ = _cli_call(cli, "todo", "update", update_payload, timeout)
    success &= _check(
        f"改写为 {len(long_desc)} 字符 / {_bytes_of(long_desc)} 字节描述", code == 0
    )
    if code != 0:
        return EXIT_BLOCKED if _AUTH_BLOCKED["value"] else EXIT_FAIL

    detail = _todo_get(cli, todo_id, timeout)
    got = str(detail.get("description") or "")
    success &= _check(
        "长描述已整体替换且未被截断",
        got == long_desc,
        f"回读 {len(got)} 字符 / {_bytes_of(got)} 字节",
    )
    after = _followers_of(detail)
    if followers:
        success &= _check("update 后参与人未丢失", sorted(after) == sorted(followers), f"回读 {after}")
    else:
        print("SKIP 参与人回填校验：拿不到原参与人（未传 --assignee，机器人也未自动带人）")

    # 3) 额外：update 不带 followers 会不会清空（默认不跑）
    if test_omit and followers:
        print("\n--- 额外验证：update 不带 followers ---")
        _cli_call(
            cli,
            "todo",
            "update",
            {"items": [{"todo_id": todo_id, "description": basic}]},
            timeout,
        )
        after_omit = _followers_of(_todo_get(cli, todo_id, timeout))
        if after_omit == followers:
            print(f"结论：不带 followers 时参与人未变（{after_omit}）→ 缺省视为不修改")
        else:
            print(f"结论：不带 followers 时参与人被改写（{after_omit or '空'}）→ 实现必须回填")
        _cli_call(
            cli,
            "todo",
            "update",
            {
                "items": [
                    {
                        "todo_id": todo_id,
                        "description": long_desc,
                        "followers": [{"userid": uid} for uid in followers],
                    }
                ]
            },
            timeout,
        )
        print(f"已恢复：描述 {len(long_desc)} 字符 / {_bytes_of(long_desc)} 字节、参与人 {followers}")

    # 4) 额外：超过 4000 字符是否被拒
    if test_overflow:
        print("\n--- 额外验证：超过 4000 字符 ---")
        over = _long_desc(DESC_OVER_BYTES, "4100B")
        code, _ = _cli_call(
            cli, "todo", "update", {"items": [{"todo_id": todo_id, "description": over}]}, timeout
        )
        if code == 0:
            got = str(_todo_get(cli, todo_id, timeout).get("description") or "")
            print(
                f"注意：{_bytes_of(over)} 字节未被拒绝，回读 {_bytes_of(got)} 字节"
                f"（{'已截断' if _bytes_of(got) < _bytes_of(over) else '原样接受'}）"
            )
        else:
            print("确认：超长被拒绝 → 实现侧必须自行截断（6.8.4）")

    # 5) 收尾
    if cleanup:
        code, _ = _cli_call(cli, "todo", "delete", {"items": [{"todo_id": todo_id}]}, timeout)
        print(f"\n{'已删除' if code == 0 else '删除失败，请手动清理'}测试待办 todo_id={todo_id}")
    else:
        print(f"\n保留测试待办 todo_id={todo_id}（可到客户端确认换行/长度；加 --cleanup 可删除）")

    print("\n" + ("=== 全部通过 ===" if success else "=== 存在失败项，见上方 FAIL ==="))
    return EXIT_OK if success else EXIT_FAIL


def phase_contact(cli: list[str], *, keyword: str, timeout: float) -> int:
    """验证能否按姓名取到他人明文 userid（派单前置）。"""
    print("=== 通讯录找人（派单前置）===")
    if not keyword:
        print("FAIL 缺少 --keyword 姓名")
        return EXIT_USAGE

    code, data = _cli_call(
        cli, "contact", "users search", {"keywords": [keyword], "search_mode": "list"}, timeout
    )
    if code != 0:
        return EXIT_BLOCKED if _AUTH_BLOCKED["value"] else EXIT_FAIL

    users = data.get("users") or []
    print(f"命中 {len(users)} 人（hint={data.get('hint') or '-'}）")
    for row in users[:10]:
        if not isinstance(row, dict):
            continue
        print(
            f"  - {row.get('name') or '-'} | userid={row.get('userid') or '-'}"
            f" | 部门={'/'.join(row.get('departments') or []) or '-'}"
        )

    if not users:
        print("FAIL 未找到成员；换一个关键词或确认机器人通讯录权限")
        return EXIT_FAIL
    print("PASS 可以取到 userid（明文与否看返回值形态，wot 开头为加密 ID）")
    return EXIT_OK


def main() -> int:
    parser = argparse.ArgumentParser(description="企业微信待办/日程探针（官方 CLI）")
    parser.add_argument(
        "--phase",
        choices=(
            "env", "discover", "todo", "calendar", "calendar-attach",
            "todo-desc", "contact", "all",
        ),
        default="env",
        help="执行阶段，默认 env",
    )
    parser.add_argument("--cli", default="", help="显式指定 CLI 命令，如 wecom-cli")
    parser.add_argument("--todo-method", default="create", help="待办方法名，默认 create")
    parser.add_argument("--calendar-method", default="schedules create", help="日程方法名，默认 schedules create")
    parser.add_argument("--todo-json", default="", help="待办请求体 JSON（覆盖默认值）")
    parser.add_argument("--calendar-json", default="", help="日程请求体 JSON（覆盖默认值）")
    parser.add_argument("--confirm", action="store_true", help="真实创建；不加则只 dry-run")
    parser.add_argument("--schedule-id", default="", help="附件降级方案要写入备注的日程 ID")
    parser.add_argument("--fallback", action="store_true", help="附件不支持时，上传微盘并把链接写进备注")
    parser.add_argument("--attach-file", default="", help="附件探针使用的 md 文件路径")
    parser.add_argument("--assignee", default="", help="待办描述探针的参与人 userid（工号）")
    parser.add_argument("--keyword", default="", help="通讯录搜索关键词（姓名）")
    parser.add_argument("--cleanup", action="store_true", help="待办描述探针结束后删除测试待办")
    parser.add_argument(
        "--test-omit-followers", action="store_true", help="额外验证 update 不带 followers 的影响"
    )
    parser.add_argument(
        "--test-overflow", action="store_true", help="额外验证超过 4000 字符是否被拒绝"
    )
    parser.add_argument("--timeout", type=float, default=180, help="单次命令超时秒数")
    args = parser.parse_args()

    cli, name = _find_cli(args.cli)
    if args.phase in ("env", "all"):
        code = phase_env(cli, name, args.timeout)
        if code != EXIT_OK or args.phase == "env":
            return code

    if args.phase in ("discover", "all"):
        code = phase_discover(cli, args.timeout)
        if code != EXIT_OK:
            return code
        if args.phase == "discover":
            return EXIT_OK

    if args.phase == "calendar-attach":
        return phase_calendar_attach(
            cli,
            schedule_id=args.schedule_id.strip(),
            fallback=args.fallback,
            attach_file=args.attach_file.strip(),
            confirm=args.confirm,
            timeout=args.timeout,
        )

    if args.phase == "todo-desc":
        return phase_todo_desc(
            cli,
            assignee=args.assignee.strip(),
            confirm=args.confirm,
            cleanup=args.cleanup,
            test_omit=args.test_omit_followers,
            test_overflow=args.test_overflow,
            timeout=args.timeout,
        )

    if args.phase == "contact":
        return phase_contact(cli, keyword=args.keyword.strip(), timeout=args.timeout)

    if args.phase in ("todo", "all"):
        try:
            payload = (
                json.loads(args.todo_json) if args.todo_json else _default_todo_payload()
            )
        except json.JSONDecodeError as exc:
            print(f"[用法错误] --todo-json 不是合法 JSON：{exc}")
            return EXIT_USAGE
        code = phase_call(
            cli, "todo", args.todo_method, payload,
            confirm=args.confirm, timeout=args.timeout,
        )
        if code != EXIT_OK:
            return code

    if args.phase in ("calendar", "all"):
        try:
            payload = (
                json.loads(args.calendar_json)
                if args.calendar_json
                else _default_calendar_payload()
            )
        except json.JSONDecodeError as exc:
            print(f"[用法错误] --calendar-json 不是合法 JSON：{exc}")
            return EXIT_USAGE
        code = phase_call(
            cli, "calendar", args.calendar_method, payload,
            confirm=args.confirm, timeout=args.timeout,
        )
        if code != EXIT_OK:
            return code

    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
