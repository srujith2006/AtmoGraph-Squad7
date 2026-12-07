@echo off
setlocal

REM ============================================================================
REM  AtmoGraph Clean Shutdown Helper
REM  Double-click Stop_AtmoGraph.bat in File Explorer to stop :8000 & :5173
REM ============================================================================

cd /d "%~dp0"
title Stop AtmoGraph Servers

echo Stopping AtmoGraph servers on ports 8000 and 5173...

powershell -NoProfile -Command "foreach ($port in @(8000, 5173)) { Get-NetTCPConnection -LocalAddress '127.0.0.1' -LocalPort $port -State Listen -ErrorAction SilentlyContinue | ForEach-Object { try { Stop-Process -Id $_.OwningProcess -Force -ErrorAction Stop; Write-Host ('Stopped PID ' + $_.OwningProcess + ' on port ' + $port) } catch { Write-Host ('Could not stop PID ' + $_.OwningProcess + ': ' + $_) } } }"

echo.
echo Done. Press any key to close this window.
pause >nul
