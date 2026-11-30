@echo off
title Hyperlocal Air Quality Prediction System
cd /d "%~dp0"
echo Starting Hyperlocal Air Quality Server at http://localhost:8000 ...
start "" cmd /c "timeout /t 3 /nobreak >nul & start http://localhost:8000"
set "PY_EXE=%APPDATA%\uv\python\cpython-3.11-windows-x86_64-none\python.exe"
if not exist "%PY_EXE%" set "PY_EXE=.\.venv\Scripts\python.exe"
"%PY_EXE%" run_server.py
pause
