@echo off
cd /d "%~dp0.."
if not exist backend\.venv\Scripts\python.exe (echo Run setup.bat first.& exit /b 1)
set DATABASE_URL=sqlite:///./test_restaurant_ai.db
set PYTHONPATH=backend
call backend\.venv\Scripts\python.exe -m pytest backend\tests -q
