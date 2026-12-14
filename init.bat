@echo off
chcp 65001 >nul
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"

title 初始化 - Agent Calling

echo ==========================================
echo   Agent Calling 全局初始化
echo ==========================================

rem ===== 0. .env 检查 =====
if not exist ".env" (
    if exist ".env.example" (
        copy ".env.example" ".env" >nul
        echo [提示] 未找到 .env，已从 .env.example 生成。
        echo        请先填写 MYSQL_PASSWORD / PG_PASSWORD / LLM_API_KEY 等必填项，再重新运行本脚本。
        timeout /t 5 /nobreak >nul
        exit /b 1
    )
    echo [错误] 缺少 .env 与 .env.example，无法初始化。
    exit /b 1
)

rem ===== 1. 虚拟环境 =====
if not exist ".venv\Scripts\python.exe" (
    echo [1/5] 创建虚拟环境 .venv ...
    python -m venv .venv
    if errorlevel 1 (
        echo [错误] 创建虚拟环境失败，请确认已安装 Python 并在 PATH 中。
        exit /b 1
    )
) else (
    echo [1/5] 虚拟环境已存在，跳过创建。
)

rem ===== 2. 安装依赖 =====
echo [2/5] 安装依赖 requirements.txt ...
".venv\Scripts\python.exe" -m pip install --upgrade pip -q
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo [错误] 依赖安装失败。
    exit /b 1
)

rem ===== 3. MySQL 业务库：仅建表 + 校验，不插测试数据 =====
echo.
echo [3/5] 初始化 MySQL 业务库（仅建表校验，不插入测试数据）...
".venv\Scripts\python.exe" "back\sql\000_init_db.py"
if errorlevel 1 (
    echo [错误] MySQL 初始化失败，请检查 MYSQL_* 配置与 MySQL 是否可用。
    exit /b 1
)

rem ===== 4. PostgreSQL 记忆库 =====
echo.
echo [4/5] 初始化 PostgreSQL 记忆库 ...
".venv\Scripts\python.exe" "back\scripts\init_memory_db.py"
if errorlevel 1 (
    echo [错误] PostgreSQL 初始化失败，请检查 PG_* 配置与 PostgreSQL 是否可用。
    exit /b 1
)

rem ===== 5. 完成 =====
echo.
echo [5/5] 初始化完成。
echo   启动全部进程：start.bat（渠道由 .env 的 CHANNEL 决定）
echo   停止全部进程：close.bat
timeout /t 5 /nobreak >nul
endlocal
exit /b 0
