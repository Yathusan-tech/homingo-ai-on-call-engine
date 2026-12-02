@echo off
setlocal EnableExtensions
title Homingo - The AI On-Call Engineer Launcher

REM Automatically switch to the project root directory
cd /d "%~dp0"

echo ====================================================================
echo   Homingo - The AI On-Call Engineer
echo   Starting Backend API + React Incident Dashboard...
echo ====================================================================

if not exist ".venv\Scripts\python.exe" (
    echo.
    echo [ERROR] Python virtual environment not found at ".venv\Scripts\python.exe".
    echo Please create it and install dependencies first:
    echo   python -m venv .venv
    echo   .\.venv\Scripts\pip.exe install -r requirements.txt
    echo   .\.venv\Scripts\pip.exe install -r backend\requirements.txt
    echo.
    if "%~1"=="" pause
    exit /b 1
)

set "MISSING_FRONTEND_DEPS="
if not exist "frontend\node_modules\vite\bin\vite.js" set "MISSING_FRONTEND_DEPS=%MISSING_FRONTEND_DEPS% vite"
if not exist "frontend\node_modules\@tailwindcss\vite\package.json" set "MISSING_FRONTEND_DEPS=%MISSING_FRONTEND_DEPS% @tailwindcss/vite"
if not exist "frontend\node_modules\tailwindcss\package.json" set "MISSING_FRONTEND_DEPS=%MISSING_FRONTEND_DEPS% tailwindcss"
if not exist "frontend\node_modules\echarts\package.json" set "MISSING_FRONTEND_DEPS=%MISSING_FRONTEND_DEPS% echarts"

if defined MISSING_FRONTEND_DEPS (
    echo.
    echo [ERROR] Required frontend dependencies are missing or out of sync in "frontend\node_modules".
    echo Missing packages:%MISSING_FRONTEND_DEPS%
    echo Please synchronize frontend packages with the lockfile before launching:
    echo   npm.cmd ci --prefix frontend
    echo   ^(or: cd /d "%~dp0frontend" ^&^& npm ci^)
    echo.
    if "%~1"=="" pause
    exit /b 1
)

".venv\Scripts\python.exe" "homingo_launcher.py" start %*
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
    echo.
    echo [ERROR] Homingo encountered a startup error (exit code %EXIT_CODE%^).
    echo Check logs via: .\.venv\Scripts\python.exe backend\run_server.py logs
    if "%~1"=="" pause
    exit /b %EXIT_CODE%
)

echo.
echo Homingo is running! To stop everything cleanly, double-click stop_homingo.bat.
if "%~1"=="" timeout /t 4 >nul
exit /b 0
