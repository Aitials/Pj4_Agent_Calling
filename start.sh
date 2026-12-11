#!/usr/bin/env bash
# Agent Calling 一键启动（Linux / macOS）
# 逻辑与 start.bat 一致：探测现状 → 补后端(API + 三个轮询) → 等 API → 起前端 + 渠道 → 开网页
# 所有进程后台运行，退出本终端不影响服务；停止请运行 close.sh

set -u

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

echo "=== Agent Calling 一键启动 (Linux) ==="

# ---------- 1. 选 Python 解释器 ----------
PY=""
if [ -x "$ROOT/.venv/bin/python" ]; then
    PY="$ROOT/.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
    PY="$(command -v python3)"
else
    echo "[错误] 找不到 Python：需要 .venv/bin/python 或 python3。"
    exit 1
fi

# ---------- 2. 读 .env 的 CHANNEL ----------
CHANNEL="$(grep -E '^CHANNEL=' .env 2>/dev/null | head -n 1 | cut -d= -f2- | tr -d '[:space:]')"
[ -z "$CHANNEL" ] && CHANNEL="feishu"

case "$CHANNEL" in
    feishu)   CHANNEL_SCRIPT="run_feishu.py" ;;
    dingtalk) CHANNEL_SCRIPT="run_dingtalk.py" ;;
    wecom)    CHANNEL_SCRIPT="run_wecom.py" ;;
    *)
        echo "[错误] .env 的 CHANNEL=$CHANNEL 无法识别，可选 feishu / dingtalk / wecom。"
        exit 1
        ;;
esac
echo "渠道：$CHANNEL ($CHANNEL_SCRIPT)"

# ---------- 3. 探测工具 ----------
port_listening() {
    local p="$1"
    if command -v ss >/dev/null 2>&1; then
        ss -ltn 2>/dev/null | awk -v pat=":$p\$" '$4 ~ pat {f=1} END{exit !f}'
    elif command -v netstat >/dev/null 2>&1; then
        netstat -ltn 2>/dev/null | awk -v pat=":$p\$" '$4 ~ pat {f=1} END{exit !f}'
    else
        return 1
    fi
}

proc_running() { pgrep -f "$1" >/dev/null 2>&1; }

health_ok() {
    command -v curl >/dev/null 2>&1 || return 1
    curl -fsS --max-time 2 http://127.0.0.1:8000/api/health >/dev/null 2>&1
}

LOG_DIR="$ROOT/back/state/logs"
mkdir -p "$LOG_DIR"
start_bg() {
    local name="$1"; shift
    nohup "$@" >"$LOG_DIR/$name.out" 2>&1 </dev/null &
}

# ---------- 4. 探测六项现状 ----------
FRONT_UP=0;     port_listening 5173            && FRONT_UP=1
API_UP=0;       port_listening 8000            && API_UP=1
SYNC_UP=0;      proc_running "run_sync.py"     && SYNC_UP=1
ANALYZER_UP=0;  proc_running "run_analyzer.py" && ANALYZER_UP=1
NOTIFIER_UP=0;  proc_running "run_notifier.py" && NOTIFIER_UP=1
CH_UP=0;        proc_running "$CHANNEL_SCRIPT" && CH_UP=1
echo "现状：前端=$FRONT_UP API=$API_UP 同步=$SYNC_UP 分析=$ANALYZER_UP 通知=$NOTIFIER_UP 渠道=$CH_UP"

# ---------- 5. 端口被非本项目占用则报错，不误杀 ----------
if [ "$API_UP" = "1" ] && command -v curl >/dev/null 2>&1 && ! health_ok; then
    echo "[错误] 8000 端口已被其他程序占用（/api/health 无响应），未启动任何服务。"
    exit 1
fi

# ---------- 6. 先起后端：API + 三个轮询（直连 MySQL，与 API 并列）----------
echo ""
if [ "$API_UP" = "0" ]; then
    echo "[1/4] 后台启动 API (:8000) ..."
    (cd "$ROOT/back/scripts" && start_bg api "$PY" run_api.py)
else
    echo "[1/4] API 已在运行，跳过。"
fi

if [ "$SYNC_UP" = "0" ]; then
    echo "[2/4] 后台启动通话记录轮询 (60s) ..."
    (cd "$ROOT/back/scripts" && start_bg sync "$PY" run_sync.py --interval 60)
else
    echo "[2/4] 通话记录轮询已在运行，跳过。"
fi

if [ "$ANALYZER_UP" = "0" ]; then
    echo "[3/4] 后台启动 AI 分析轮询 (10s) ..."
    (cd "$ROOT/back/scripts" && start_bg analyzer "$PY" run_analyzer.py --interval 10)
else
    echo "[3/4] AI 分析轮询已在运行，跳过。"
fi

if [ "$NOTIFIER_UP" = "0" ]; then
    echo "[4/4] 后台启动派单通知轮询 (5s) ..."
    (cd "$ROOT/back/scripts" && start_bg notifier "$PY" run_notifier.py --interval 5)
else
    echo "[4/4] 派单通知轮询已在运行，跳过。"
fi

# ---------- 7. 等 API 就绪（前端代理依赖 API）----------
if [ "$API_UP" = "0" ]; then
    if command -v curl >/dev/null 2>&1; then
        echo "等待 API 就绪 ..."
        i=0
        while ! health_ok; do
            i=$((i + 1))
            if [ "$i" -ge 60 ]; then
                echo ""
                echo "[警告] 等待 API 超时（60 秒）。请查看 $LOG_DIR/api.out 或访问 http://127.0.0.1:8000/logs"
                exit 1
            fi
            printf "."
            sleep 1
        done
        echo ""
    else
        echo "[提示] 未找到 curl，跳过健康检查，等待 3 秒 ..."
        sleep 3
    fi
fi

# ---------- 8. 后端就绪后再起交互界面：前端 + 渠道 ----------
if [ "$FRONT_UP" = "0" ]; then
    echo "后台启动前端 vite (:5173) ..."
    (cd "$ROOT/front" && start_bg front npm run dev)
else
    echo "前端已在运行，跳过。"
fi

if [ "$CH_UP" = "0" ]; then
    echo "后台启动渠道 $CHANNEL ..."
    start_bg "channel-$CHANNEL" "$PY" "$CHANNEL_SCRIPT"
else
    echo "渠道 $CHANNEL 已在运行，跳过。"
fi

# ---------- 9. 打开网页并退出 ----------
echo ""
echo "服务已就绪："
echo "  管理后台  http://127.0.0.1:5173"
echo "  运行日志  http://127.0.0.1:8000/logs"
echo "  后台输出  $LOG_DIR/*.out"
echo "退出本终端不会停止服务；停止服务请运行 close.sh。"
if command -v xdg-open >/dev/null 2>&1; then
    xdg-open "http://127.0.0.1:5173" >/dev/null 2>&1 &
elif command -v open >/dev/null 2>&1; then
    open "http://127.0.0.1:5173" >/dev/null 2>&1 &
else
    echo "[提示] 未找到 xdg-open / open，请手动打开上面的地址。"
fi
exit 0
