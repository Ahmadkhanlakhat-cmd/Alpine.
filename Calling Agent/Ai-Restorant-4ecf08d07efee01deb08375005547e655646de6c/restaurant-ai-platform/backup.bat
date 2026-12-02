@echo off
setlocal
cd /d "%~dp0"
if not exist backups mkdir backups
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss"') do set TS=%%i
docker compose exec -T db pg_dump -U restaurant -d restaurant_ai -Fc > "backups\restaurant-ai-%TS%.dump"
if errorlevel 1 (echo Backup failed.& exit /b 1)
for %%F in ("backups\restaurant-ai-%TS%.dump") do if %%~zF LSS 100 (echo Backup seems too small. Check database.& exit /b 1)
echo Backup created: backups\restaurant-ai-%TS%.dump
endlocal
