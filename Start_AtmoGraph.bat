@echo off
setlocal EnableExtensions

REM ============================================================================
REM  AtmoGraph One-Click Windows File Explorer Launcher
REM  Double-click Start_AtmoGraph.bat in File Explorer to launch FastAPI + Vite
REM ============================================================================

cd /d "%~dp0"
title AtmoGraph Launcher

echo ============================================================================
echo   AtmoGraph - Supply Chain Ripple Effect Predictor (Squad 7)
echo ============================================================================
echo.
echo Working Directory: "%CD%"
echo.

set "VENV_PY=%CD%\.venv\Scripts\python.exe"
if not exist "%VENV_PY%" goto :MissingVenv
if not exist "%CD%\node_modules" call :InstallNodeModules
if errorlevel 1 goto :StartupError

REM 1. Start FastAPI Backend (:8000) unless already responding
powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:8000/health' -TimeoutSec 2; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }"
if errorlevel 1 (
    call :StartBackend
) else (
    echo [1/3] FastAPI Backend already running on http://127.0.0.1:8000
)

REM 2. Start Vite Frontend (:5173) unless already responding
powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:5173/' -TimeoutSec 2; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }"
if errorlevel 1 (
    call :StartFrontend
) else (
    echo [2/3] Vite Frontend already running on http://127.0.0.1:5173
)

REM 3. Wait until both servers return HTTP 200 (up to 30 seconds)
echo [3/3] Waiting for services to become ready...
powershell -NoProfile -Command "$ready = $false; for ($i=0; $i -lt 30; $i++) { try { $b = (Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:8000/health' -TimeoutSec 2).StatusCode; $f = (Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:5173/' -TimeoutSec 2).StatusCode; if ($b -eq 200 -and $f -eq 200) { $ready = $true; break } } catch {}; Start-Sleep -Seconds 1 }; if (-not $ready) { exit 1 }"
if errorlevel 1 (
    echo.
    echo [WARNING] One or both servers took longer than 30s to respond.
    echo           Check the AtmoGraph Backend and AtmoGraph Frontend windows.
) else (
    echo.
    echo [READY] Both servers are healthy. Opening dashboard in your browser...
    start "" "http://127.0.0.1:5173/"
)

echo.
echo ============================================================================
echo   Live AtmoGraph Links:
echo     Dashboard (React UI) : http://127.0.0.1:5173/
echo     Backend Swagger Docs : http://127.0.0.1:8000/docs
echo     GNN Model Info       : http://127.0.0.1:8000/api/v1/predictions/model-info
echo     Health Probe         : http://127.0.0.1:8000/health
echo.
echo   Double-click Stop_AtmoGraph.bat anytime to stop background servers.
echo ============================================================================
echo.
pause
exit /b 0

:InstallNodeModules
echo [INFO] Installing frontend npm packages ^(first-time setup^)...
call npm.cmd install
exit /b %errorlevel%

:StartBackend
echo [1/3] Starting FastAPI Backend on http://127.0.0.1:8000 ...
start "AtmoGraph Backend - Port 8000" /D "%CD%" "%VENV_PY%" -m uvicorn src.api.app:app --host 127.0.0.1 --port 8000 --reload
exit /b 0

:StartFrontend
echo [2/3] Starting Vite Frontend on http://127.0.0.1:5173 ...
start "AtmoGraph Frontend - Port 5173" /D "%CD%" cmd /k npm.cmd run dev -- --host 127.0.0.1 --port 5173
exit /b 0

:MissingVenv
echo [ERROR] Python virtual environment not found at:
echo         "%VENV_PY%"
echo.
echo Please create the virtual environment first:
echo   python -m venv .venv
echo   .venv\Scripts\pip install -r requirements.txt
echo.
pause
exit /b 1

:StartupError
echo [ERROR] Frontend dependency installation failed. Check Node.js installation.
pause
exit /b 1
