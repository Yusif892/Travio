@echo off
setlocal
cd /d "%~dp0"

echo Starting TRAVIO at http://127.0.0.1:8080/ui/
echo Keep this window open while you use the app.
echo.

python -c "import fastapi, uvicorn" >nul 2>nul
if errorlevel 1 (
  echo Required Python packages are missing.
  echo Run: python -m pip install -r requirements.txt
  pause
  exit /b 1
)

rem Start the browser after the API has had time to bind its local port.
start "" /b powershell -NoProfile -Command "Start-Sleep -Seconds 2; Start-Process 'http://127.0.0.1:8080/ui/'"
set PYTHONPATH=backend
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8080
