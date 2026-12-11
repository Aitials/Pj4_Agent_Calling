@echo off
chcp 65001 >nul
setlocal EnableExtensions
title 一键关闭 - Agent Calling
cd /d "%~dp0"

echo 正在关闭前端 / API / 渠道进程...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$pat='run_api\.py|run_feishu\.py|run_dingtalk\.py|run_wecom\.py|run_sync\.py|run_analyzer\.py|run_notifier\.py'; $self=$PID; Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and $_.CommandLine -match $pat -and $_.ProcessId -ne $self -and $_.Name -notmatch 'power|pwsh' } | ForEach-Object { Write-Host ('kill ' + $_.Name + ' pid=' + $_.ProcessId); taskkill /F /T /PID $_.ProcessId 2>$null | Out-Null }; foreach ($port in 5173,8000) { $owners = (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue).OwningProcess | Select-Object -Unique; foreach ($op in $owners) { if ($op -and $op -ne $self) { Write-Host ('kill port ' + $port + ' pid=' + $op); taskkill /F /T /PID $op 2>$null | Out-Null } } }"

echo.
echo 关闭完成。
timeout /t 2 /nobreak >nul
endlocal
exit /b 0
