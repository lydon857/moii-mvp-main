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

echo [1/3] docker compose build ...
docker compose build langgraph-moii api-server-billing api-server-menu api-server-user api-server-memory api-server-maintenance
if errorlevel 1 goto :fail

echo.
echo [2/3] docker compose up -d --force-recreate ...
docker compose up -d --force-recreate langgraph-moii api-server-billing api-server-menu api-server-user api-server-memory api-server-maintenance
if errorlevel 1 goto :fail

echo.
echo [3/3] waiting 8s, then probing health ...
timeout /t 8 /nobreak >nul

echo.
echo --- langgraph-moii (8100) ---
curl -s http://localhost:8100/health
echo.
echo --- api-billing (8001) ---
curl -s http://localhost:8001/health
echo.
echo --- api-menu (8003) ---
curl -s http://localhost:8003/health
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
\r