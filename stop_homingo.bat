@echo off
setlocal EnableExtensions
title Homingo - Stop Application

REM Automatically switch to the project root directory
cd /d "%~dp0"

echo ====================================================================
echo   Homingo - Stopping Frontend Dashboard and FastAPI Backend...
echo ====================================================================

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Python virtual environment not found at ".venv\Scripts\python.exe".
    if "%~1"=="" pause
    exit /b 1
)

".venv\Scripts\python.exe" "homingo_launcher.py" stop %*
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
    echo.
    echo [WARNING] Shutdown reported an issue (exit code %EXIT_CODE%^).
    if "%~1"=="" pause
    exit /b %EXIT_CODE%
)

echo.
echo All Homingo services stopped cleanly.
if "%~1"=="" timeout /t 3 >nul
exit /b 0
