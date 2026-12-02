@echo off
setlocal
cd /d "%~dp0"

set "PLATFORM=%~dp0Ai-Restorant-4ecf08d07efee01deb08375005547e655646de6c\restaurant-ai-platform"
set "BACKEND=%PLATFORM%\backend"

where python >nul 2>nul || (echo Python 3.11 or newer is required.& exit /b 1)
where node >nul 2>nul || (echo Node.js 20 or newer is required for the platform dashboard.& exit /b 1)

if not exist ".venv\Scripts\python.exe" python -m venv --without-pip ".venv"
if errorlevel 1 exit /b 1
python -m pip --python "%~dp0.venv\Scripts\python.exe" install -r "%~dp0requirements.txt"
if errorlevel 1 exit /b 1
"%~dp0.venv\Scripts\python.exe" scripts\setup_english_speech.py
if errorlevel 1 exit /b 1

python scripts\configure_local_platform.py
if errorlevel 1 exit /b 1

for /f "usebackq tokens=1,* delims==" %%A in (`findstr /b "MENU_IMAGE_DIR=" "%PLATFORM%\.env"`) do set "MEDIA_ROOT=%%B"
if not defined MEDIA_ROOT (echo Could not find MENU_IMAGE_DIR in the platform .env.& exit /b 1)
if not exist "%MEDIA_ROOT%" mkdir "%MEDIA_ROOT%"
if errorlevel 1 exit /b 1
rem Keep Windows PowerShell 5.1 on its own module set; the host may prepend PowerShell 7 modules.
set "PSModulePath=%SystemRoot%\System32\WindowsPowerShell\v1.0\Modules"
powershell -NoProfile -NonInteractive -Command "if ((Get-ChildItem -LiteralPath '%MEDIA_ROOT%' -Force | Measure-Object).Count -eq 0) { exit 0 } else { exit 1 }" >nul 2>nul
if errorlevel 1 (
    powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%BACKEND%\app\media_permissions.ps1" -MediaRoot "%MEDIA_ROOT%" -Mode Verify
) else (
    powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%BACKEND%\app\media_permissions.ps1" -MediaRoot "%MEDIA_ROOT%" -Mode Provision -RootOnly
)
if errorlevel 1 exit /b 1

if not exist "%BACKEND%\.venv\Scripts\python.exe" python -m venv --without-pip "%BACKEND%\.venv"
if errorlevel 1 exit /b 1
python -m pip --python "%BACKEND%\.venv\Scripts\python.exe" install -r "%BACKEND%\requirements.txt"
if errorlevel 1 exit /b 1

pushd "%BACKEND%"
call .venv\Scripts\python.exe scripts\bootstrap_local_voice_menu.py
if errorlevel 1 (popd & exit /b 1)
popd

pushd "%PLATFORM%\frontend"
if not exist node_modules call npm ci --no-audit --no-fund
if errorlevel 1 (popd & exit /b 1)
popd

echo.
echo Local Calling Agent and shared platform setup is complete.
echo Run run.bat to start the platform API, dashboard, and Calling Agent.
endlocal
