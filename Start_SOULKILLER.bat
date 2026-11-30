@echo off
setlocal
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
if exist "%ROOT%\.venv\Scripts\pythonw.exe" (
  start "" /D "%ROOT%" "%ROOT%\.venv\Scripts\pythonw.exe" "%ROOT%\desktop_app.py"
) else (
  start "" /D "%ROOT%" pythonw "%ROOT%\desktop_app.py"
)
exit /b 0
