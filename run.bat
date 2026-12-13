@echo off
setlocal
cd /d "%~dp0"
docker compose version >nul 2>&1
if errorlevel 1 (
    echo Docker Desktop with Compose v2 is required.
    exit /b 1
)
if not exist .env (
    echo Run: powershell -File scripts\make_env.ps1 -Contact YOUR_EMAIL
    exit /b 1
)
powershell -NoProfile -File scripts\make_env.ps1 -Check
if errorlevel 1 exit /b 1
docker compose up --build -d
if errorlevel 1 exit /b 1
docker compose ps
echo http://localhost:8080/
