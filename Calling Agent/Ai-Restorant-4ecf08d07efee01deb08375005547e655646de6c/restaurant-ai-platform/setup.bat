@echo off
setlocal
cd /d "%~dp0"
echo === Restaurant AI Platform setup ===
where docker >nul 2>nul || (echo ERROR: Install and start Docker Desktop first.& exit /b 1)
where python >nul 2>nul || (echo ERROR: Install Python 3.11+ and enable Add to PATH.& exit /b 1)
where node >nul 2>nul || (echo ERROR: Install Node.js 20+ first.& exit /b 1)
if not exist .env copy .env.example .env

echo Starting PostgreSQL...
docker compose up -d db
if errorlevel 1 exit /b 1
if not exist backend\.venv python -m venv backend\.venv
call backend\.venv\Scripts\python.exe -m pip install --upgrade pip
call backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
if errorlevel 1 exit /b 1
pushd backend
call .venv\Scripts\python.exe -m app.seed
if errorlevel 1 (popd & exit /b 1)
popd
cd frontend
call npm install
if errorlevel 1 exit /b 1
cd ..
cd gateway
call npm install
if errorlevel 1 exit /b 1
cd ..
echo.
echo Setup complete. Run start.bat
endlocal
