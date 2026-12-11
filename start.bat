@echo off
chcp 65001 >nul
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"

title 启动 - Agent Calling

rem ===== 1. 读取 .env 中的 CHANNEL（读不到按 feishu，与 config.py 默认一致）=====
set "CHANNEL="
for /f "usebackq delims=" %%i in (`powershell -NoProfile -Command "((Get-Content '.env' -ErrorAction SilentlyContinue | Where-Object { $_ -like 'CHANNEL=*' } | Select-Object -First 1) -replace 'CHANNEL=','').Trim()"`) do set "CHANNEL=%%i"
if not defined CHANNEL set "CHANNEL=feishu"

set "CHANNEL_SCRIPT="
if /i "%CHANNEL%"=="feishu" set "CHANNEL_SCRIPT=run_feishu.py"
if /i "%CHANNEL%"=="dingtalk" set "CHANNEL_SCRIPT=run_dingtalk.py"
if /i "%CHANNEL%"=="wecom" set "CHANNEL_SCRIPT=run_wecom.py"
if not defined CHANNEL_SCRIPT (
    echo [错误] .env 中的 CHANNEL=%CHANNEL% 无法识别，可选 feishu / dingtalk / wecom。
    timeout /t 3 /nobreak >nul
    exit /b 1
)

echo 渠道：%CHANNEL% ^(%CHANNEL_SCRIPT%^)

rem ===== 2. 探测现状：端口 + 各后端脚本进程 =====
set "FRONT_UP=0"
set "API_UP=0"
set "SYNC_UP=0"
set "ANALYZER_UP=0"
set "NOTIFIER_UP=0"
set "CH_UP=0"
for /f "tokens=1,2 delims==" %%A in (`powershell -NoProfile -Command "$p=Get-CimInstance Win32_Process | Where-Object { $_.Name -notmatch 'power|pwsh|cmd' }; $f=[bool](Get-NetTCPConnection -LocalPort 5173 -State Listen -ErrorAction SilentlyContinue); $a=[bool](Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue); $s=[bool]($p | Where-Object { $_.CommandLine -like '*run_sync.py*' }); $n=[bool]($p | Where-Object { $_.CommandLine -like '*run_analyzer.py*' }); $t=[bool]($p | Where-Object { $_.CommandLine -like '*run_notifier.py*' }); $c=[bool]($p | Where-Object { $_.CommandLine -like '*%CHANNEL_SCRIPT%*' }); Write-Output ('FRONT_UP=' + [int]$f); Write-Output ('API_UP=' + [int]$a); Write-Output ('SYNC_UP=' + [int]$s); Write-Output ('ANALYZER_UP=' + [int]$n); Write-Output ('NOTIFIER_UP=' + [int]$t); Write-Output ('CH_UP=' + [int]$c)"`) do set "%%A=%%B"

echo 现状：前端=%FRONT_UP% API=%API_UP% 同步=%SYNC_UP% 分析=%ANALYZER_UP% 通知=%NOTIFIER_UP% 渠道=%CH_UP%

rem ===== 3. 端口被其他程序占用时报错，不误杀 =====
set "HAS_CURL="
where curl.exe >nul 2>&1 && set "HAS_CURL=1"
if "%API_UP%"=="1" (
    if defined HAS_CURL (
        curl.exe -s -o NUL -f --max-time 2 http://127.0.0.1:8000/api/health >nul 2>&1
        if errorlevel 1 (
            echo [错误] 8000 端口已被其他程序占用（/api/health 无响应），未启动任何服务。
            timeout /t 3 /nobreak >nul
            exit /b 1
        )
    )
)

rem ===== 4. 先起后端：API + 三个轮询脚本（直连 MySQL，与 API 并列）=====
if "%API_UP%"=="0" (
    echo [1/4] 后台启动 API ^(:8000^) ...
    powershell -NoProfile -Command "Start-Process -FilePath 'cmd.exe' -ArgumentList '/c uv run python run_api.py' -WorkingDirectory '%~dp0back\scripts' -WindowStyle Hidden"
) else (
    echo [1/4] API 已在运行，跳过。
)

if "%SYNC_UP%"=="0" (
    echo [2/4] 后台启动通话记录轮询 ^(60s^) ...
    powershell -NoProfile -Command "Start-Process -FilePath '%~dp0.venv\Scripts\pythonw.exe' -ArgumentList 'run_sync.py --interval 60' -WorkingDirectory '%~dp0back\scripts' -WindowStyle Hidden"
) else (
    echo [2/4] 通话记录轮询已在运行，跳过。
)

if "%ANALYZER_UP%"=="0" (
    echo [3/4] 后台启动 AI 分析轮询 ^(10s^) ...
    powershell -NoProfile -Command "Start-Process -FilePath '%~dp0.venv\Scripts\pythonw.exe' -ArgumentList 'run_analyzer.py --interval 10' -WorkingDirectory '%~dp0back\scripts' -WindowStyle Hidden"
) else (
    echo [3/4] AI 分析轮询已在运行，跳过。
)

if "%NOTIFIER_UP%"=="0" (
    echo [4/4] 后台启动派单通知轮询 ^(5s^) ...
    powershell -NoProfile -Command "Start-Process -FilePath '%~dp0.venv\Scripts\pythonw.exe' -ArgumentList 'run_notifier.py --interval 5' -WorkingDirectory '%~dp0back\scripts' -WindowStyle Hidden"
) else (
    echo [4/4] 派单通知轮询已在运行，跳过。
)

rem ===== 5. 等待 API 就绪（前端代理依赖 API）=====
if "%API_UP%"=="1" goto :api_ready
echo 等待 API 就绪 ...
set /a WAIT=0
:wait_api
if defined HAS_CURL (
    curl.exe -s -o NUL -f --max-time 2 http://127.0.0.1:8000/api/health >nul 2>&1 && goto :api_ready
) else (
    powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 'http://127.0.0.1:8000/api/health' | Out-Null; exit 0 } catch { exit 1 }" >nul 2>&1 && goto :api_ready
)
set /a WAIT+=1
if !WAIT! geq 60 goto :api_timeout
<nul set /p "=."
>nul timeout /t 1 /nobreak
goto :wait_api

:api_ready
rem ===== 6. 后端就绪后再起交互界面：前端 + 渠道 =====
if "%FRONT_UP%"=="0" (
    echo 后台启动前端 vite ^(:5173^) ...
    powershell -NoProfile -Command "Start-Process -FilePath 'cmd.exe' -ArgumentList '/c npm run dev' -WorkingDirectory '%~dp0front' -WindowStyle Hidden"
) else (
    echo 前端已在运行，跳过。
)

if "%CH_UP%"=="0" (
    echo 后台启动渠道 %CHANNEL% ...
    powershell -NoProfile -Command "Start-Process -FilePath '%~dp0.venv\Scripts\pythonw.exe' -ArgumentList '%CHANNEL_SCRIPT%' -WorkingDirectory '%~dp0' -WindowStyle Hidden"
) else (
    echo 渠道 %CHANNEL% 已在运行，跳过。
)

rem ===== 7. 打开网页并退出，终端窗口随即关闭 =====
echo.
echo 服务已就绪：
echo   管理后台  http://127.0.0.1:5173
echo   运行日志  http://127.0.0.1:8000/logs
echo 本窗口即将关闭；停止服务请运行 close.bat。
start "" "http://127.0.0.1:5173"
timeout /t 2 /nobreak >nul
endlocal
exit /b 0

:api_timeout
echo.
echo [警告] 等待 API 超时（60 秒）。可访问 http://127.0.0.1:8000/logs 查看日志排查。
start "" "http://127.0.0.1:8000/logs"
timeout /t 3 /nobreak >nul
endlocal
exit /b 1
