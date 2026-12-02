@echo off
setlocal
cd /d "%~dp0"
if not exist .env (echo Run setup.bat first.& exit /b 1)
docker compose up -d db
start "Restaurant AI Backend" /D "%~dp0backend" "%~dp0backend\.venv\Scripts\python.exe" -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
timeout /t 3 /nobreak >nul
start "Restaurant AI Frontend" /D "%~dp0frontend" cmd /k npm run dev
timeout /t 1 /nobreak >nul
start "Restaurant AI WhatsApp Gateway" /D "%~dp0gateway" cmd /k npm start
timeout /t 2 /nobreak >nul
start http://localhost:5173
echo Dashboard: http://localhost:5173
echo Backend docs: http://localhost:8000/docs
echo WhatsApp: each shop links its own number under Dashboard -^> WhatsApp (gateway must stay running)
echo To stop: close backend/frontend/gateway windows and run stop.bat
endlocal
