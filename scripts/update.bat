@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ========================================
echo  moii redeploy
echo ========================================

if exist VERSION (
    set /p TARGET=<VERSION
    echo  zip version: %TARGET%
)
echo.
echo  --- before update ---
curl -s -m 2 http://localhost:8100/health
echo.
echo.

set BIZ=langgraph-moii langgraph-bot8p api-server-billing api-server-menu api-server-user api-server-memory api-server-maintenance

echo [1/4] docker compose build (business) ...
docker compose build %BIZ%
if errorlevel 1 goto :fail

echo.
echo [2/4] docker compose up -d (full stack: nginx/redis/db/certbot ...) ...
docker compose up -d
if errorlevel 1 goto :fail

echo.
echo [3/4] docker compose up -d --force-recreate (business only) ...
docker compose up -d --force-recreate %BIZ%
if errorlevel 1 goto :fail

echo.
echo [4/4] waiting 8s, then probing health ...
timeout /t 8 /nobreak >nul

echo.
echo --- langgraph-moii (8100) ---
curl -s http://localhost:8100/health
echo.
echo --- langgraph-bot8p (8200) ---
curl -s http://localhost:8200/health
echo.
echo --- api-billing (8001) ---
curl -s http://localhost:8001/health
echo.
echo --- api-maintenance (8002) ---
curl -s http://localhost:8002/health
echo.
echo --- api-menu (8003) ---
curl -s http://localhost:8003/health
echo.
echo --- api-memory (8004) ---
curl -s http://localhost:8004/health
echo.
echo --- api-user (8005) ---
curl -s http://localhost:8005/health
echo.
echo --- nginx (80) ---
curl -s -o nul -w "HTTP %%{http_code}" http://localhost/
echo.
echo.
echo ========================================
echo  done. expected version: %TARGET%
echo  if /health version matches, new code is live.
echo ========================================
goto :eof

:fail
echo.
echo  X build or recreate failed.
exit /b 1
