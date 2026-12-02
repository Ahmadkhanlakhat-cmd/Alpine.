@echo off
cd /d "%~dp0"
docker compose stop db
echo Database stopped. Close the backend and frontend terminal windows separately.
