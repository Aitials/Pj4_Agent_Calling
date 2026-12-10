@echo off
chcp 65001 >nul
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"

title 一键启动 - Agent Calling

:menu
cls
echo ================================================
echo    Agent Calling 一键启动
echo ================================================
echo    1^) feishu
echo    2^) dingtalk
echo    3^) wecom
echo ================================================
set "CH="
set /p "CH=请选择渠道序号并回车: "

if "%CH%"=="1" goto :pick_feishu
if "%CH%"=="2" goto :pick_dingtalk
if "%CH%"=="3" goto :pick_wecom

echo.
echo [错误] 无效输入：%CH%
timeout /t 2 /nobreak >nul
goto :menu

:pick_feishu
set "CHANNEL=feishu"
set "CHANNEL_SCRIPT=run_feishu.py"
goto :launch

:pick_dingtalk
set "CHANNEL=dingtalk"
set "CHANNEL_SCRIPT=run_dingtalk.py"
goto :launch

:pick_wecom
set "CHANNEL=wecom"
set "CHANNEL_SCRIPT=run_wecom.py"
goto :launch

:launch
echo.
echo [1/3] 启动前端：npm run dev（5173）...
start "frontend (vite :5173)" /D "%~dp0front" cmd /c "chcp 65001 >nul && npm run dev"

echo [2/3] 启动 API：uv run python run_api.py（8000）...
start "api (uvicorn :8000)" /D "%~dp0back\scripts" cmd /c "chcp 65001 >nul && uv run python run_api.py"

echo [3/3] 等待 API 就绪：http://127.0.0.1:8000/api/health
set "HAS_CURL="
where curl.exe >nul 2>&1 && set "HAS_CURL=1"
set /a WAIT=0

:wait_api
if defined HAS_CURL (
    curl.exe -s -o NUL -f --max-time 2 http://127.0.0.1:8000/api/health >nul 2>&1
    if not errorlevel 1 goto :api_ready
) else (
    powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 'http://127.0.0.1:8000/api/health' | Out-Null; exit 0 } catch { exit 1 }" >nul 2>&1
    if not errorlevel 1 goto :api_ready
)
set /a WAIT+=1
if !WAIT! geq 60 goto :api_timeout
<nul set /p "=."
>nul timeout /t 1 /nobreak
goto :wait_api

:api_ready
echo.
echo API 已就绪。
goto :start_channel

:api_timeout
echo.
echo [警告] 等待 API 超时（60 秒），仍继续启动渠道，请检查 API 窗口日志。
goto :start_channel

:start_channel
echo.
echo 启动渠道窗口：%CHANNEL% ^(%CHANNEL_SCRIPT%^)，窗口常驻显示日志，关闭窗口即停止该渠道。
start "channel - %CHANNEL%" /D "%~dp0." cmd /c "chcp 65001 >nul && .venv\Scripts\python.exe %CHANNEL_SCRIPT% & pause"

endlocal
exit /b 0
