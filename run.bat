@echo off
setlocal
cd /d "%~dp0"
docker compose version >nul 2>&1
if errorlevel 1 (
    echo Docker Desktop with Compose v2 is required.
    exit /b 1
)
if not exist .env (
    echo Copy .env.example to .env and set POSTGRES_PASSWORD.
    exit /b 1
)
docker compose up --build -d
if errorlevel 1 exit /b 1
docker compose ps
echo http://localhost:8080/
