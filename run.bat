@echo off
cd /d "%~dp0"
set "PY=%PYTHON%"
if "%PY%"=="" set "PY=python"
if not exist ".venv" "%PY%" -m venv .venv
set "VENV_PY=.venv\Scripts\python.exe"
"%VENV_PY%" -m pip install -r requirements.txt
echo PC:    http://127.0.0.1:8000
echo Phone: use the LAN IP shown at /api/pair (same Wi-Fi)
"%VENV_PY%" -m uvicorn app.main:app --host 0.0.0.0 --port 8000
pause
