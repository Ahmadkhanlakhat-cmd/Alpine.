@echo off
setlocal
cd /d "%~dp0"
if "%~1"=="" (echo Usage: restore.bat backups\your-backup.dump& exit /b 1)
if not exist "%~1" (echo Backup file not found: %~1& exit /b 1)
echo WARNING: This replaces data in restaurant_ai.
set /p CONFIRM=Type RESTORE to continue: 
if /I not "%CONFIRM%"=="RESTORE" (echo Cancelled.& exit /b 1)
docker compose exec -T db pg_restore -U restaurant -d restaurant_ai --clean --if-exists --no-owner < "%~1"
if errorlevel 1 (echo Restore failed. Review output.& exit /b 1)
echo Restore command completed. Verify records in the dashboard.
endlocal
