@echo off
title Hyperlocal AQI System + Public Tunnel
cd /d "%~dp0"
set "PY_EXE=%APPDATA%\uv\python\cpython-3.11-windows-x86_64-none\python.exe"
if not exist "%PY_EXE%" set "PY_EXE=.\.venv\Scripts\python.exe"
echo Starting local server on http://localhost:8000 ...
start "AQI Backend Server" "%PY_EXE%" run_server.py
timeout /t 4 /nobreak >nul
start "" http://localhost:8000
echo Starting Cloudflare Tunnel (copy the https://*.trycloudflare.com URL below)...
.\cloudflared.exe tunnel --url http://127.0.0.1:8000
pause
