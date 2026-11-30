@echo off
setlocal
title SOULKILLER // Windows Installer
set "SRC=%~dp0"
if "%SRC:~-1%"=="\" set "SRC=%SRC:~0,-1%"

where powershell.exe >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Windows PowerShell was not found on PATH.
    pause
    exit /b 1
)

powershell.exe -NoProfile -ExecutionPolicy Bypass -STA -WindowStyle Hidden -File "%SRC%\installer\setup_wizard.ps1" -SourceRoot "%SRC%"
if errorlevel 1 (
    echo.
    echo [SOULKILLER] Installer exited with code %errorlevel%.
    pause
)
endlocal
