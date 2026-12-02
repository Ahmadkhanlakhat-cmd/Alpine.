@echo off
cd /d "%~dp0"
echo === Versions ===
python --version
docker --version
docker compose version
node --version
npm --version
echo === Ollama ===
curl -s http://localhost:11434/api/tags
echo.
echo === Docker containers ===
docker compose ps
