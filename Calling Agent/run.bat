@echo off
setlocal
cd /d "%~dp0"

set "PLATFORM=%~dp0Ai-Restorant-4ecf08d07efee01deb08375005547e655646de6c\restaurant-ai-platform"
set "BACKEND=%PLATFORM%\backend"

if not exist ".venv\Scripts\python.exe" (
    echo Calling Agent Python environment is missing. Running first-time setup...
    call setup-local.bat
    if errorlevel 1 exit /b 1
)
if not exist "%BACKEND%\.venv\Scripts\python.exe" (
    echo Platform dependencies are missing. Running first-time setup...
    call setup-local.bat
    if errorlevel 1 exit /b 1
)
if not exist "%PLATFORM%\frontend\node_modules" (
    echo Platform dashboard dependencies are missing. Running first-time setup...
    call setup-local.bat
    if errorlevel 1 exit /b 1
)
if not exist "%PLATFORM%\.env" (
    echo Platform configuration is missing. Running first-time setup...
    call setup-local.bat
    if errorlevel 1 exit /b 1
)

powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8000/api/health' -TimeoutSec 2 | Out-Null; exit 0 } catch { exit 1 }" >nul 2>nul
if errorlevel 1 start "Restaurant AI Platform API" /D "%BACKEND%" "%BACKEND%\.venv\Scripts\python.exe" -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:5173' -TimeoutSec 2 | Out-Null; exit 0 } catch { exit 1 }" >nul 2>nul
if errorlevel 1 if exist "%PLATFORM%\frontend\node_modules" start "Restaurant AI Dashboard" /D "%PLATFORM%\frontend" cmd /k npm run dev

powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8010/health' -TimeoutSec 2 | Out-Null; exit 0 } catch { exit 1 }" >nul 2>nul
if errorlevel 1 start "Restaurant Calling Agent" /D "%~dp0" "%~dp0.venv\Scripts\python.exe" -m uvicorn calling_agent.app:app --reload --host 127.0.0.1 --port 8010

timeout /t 3 /nobreak >nul
start "" http://127.0.0.1:8010
echo Calling Agent: http://127.0.0.1:8010
echo Restaurant order dashboard: http://127.0.0.1:5173
echo Platform API: http://127.0.0.1:8000/api/health
echo Close the API, dashboard, and Calling Agent windows to stop the local apps.
endlocal
