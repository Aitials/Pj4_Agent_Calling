#!/usr/bin/env bash
# Agent Calling 一键关闭（Linux / macOS）
# 逻辑与 close.bat 一致：按命令行匹配杀掉前端 / API / 渠道 / 轮询进程，再清理 5173/8000 端口占用

set -u

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

echo "正在关闭前端 / API / 渠道 / 轮询进程..."

# ---------- 1. 按脚本名匹配进程（覆盖 API + 三渠道 + 三轮询）----------
PAT='run_api\.py|run_feishu\.py|run_dingtalk\.py|run_wecom\.py|run_sync\.py|run_analyzer\.py|run_notifier\.py'
PIDS="$(pgrep -f "$PAT" 2>/dev/null || true)"
for pid in $PIDS; do
    [ "$pid" = "$$" ] && continue
    echo "  kill pid=$pid $(tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null || true)"
    kill -TERM "$pid" 2>/dev/null || true
done

# 等一秒让 TERM 生效，再强杀仍旧存活的
sleep 1
PIDS="$(pgrep -f "$PAT" 2>/dev/null || true)"
for pid in $PIDS; do
    [ "$pid" = "$$" ] && continue
    kill -KILL "$pid" 2>/dev/null || true
done

# ---------- 2. 清理端口占用（vite/npm 等命令行里没有上面脚本名的进程）----------
port_pids() {
    local p="$1"
    if command -v lsof >/dev/null 2>&1; then
        lsof -ti "tcp:$p" 2>/dev/null
    elif command -v fuser >/dev/null 2>&1; then
        fuser -n tcp "$p" 2>/dev/null | tr ' ' '\n'
    elif command -v ss >/dev/null 2>&1; then
        ss -ltnp 2>/dev/null | awk -v pat=":$p\$" '$4 ~ pat {print $NF}' |
            grep -oE 'pid=[0-9]+' | cut -d= -f2 | sort -u
    fi
}

for port in 5173 8000; do
    for pid in $(port_pids "$port"); do
        [ "$pid" = "$$" ] && continue
        echo "  kill port $port pid=$pid"
        kill -TERM "$pid" 2>/dev/null || true
    done
done

echo ""
echo "关闭完成。"
sleep 1
