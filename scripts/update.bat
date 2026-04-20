@echo off
REM moii 一键更新脚本（Win10）
REM 用法：解压 moii-deploy-vX.X.X.zip 覆盖到部署目录后，双击或命令行跑 update.bat

setlocal enabledelayedexpansion
cd /d "%~dp0"

echo ========================================
echo  moii redeploy
echo ========================================

if exist VERSION (
    set /p TARGET_VERSION=<VERSION
    echo  zip ver  : !TARGET_VERSION!
) else (
    set TARGET_VERSION=unknown
)

REM 部署前线上版本
for /f "delims=" %%i in ('curl -s -m 2 http://localhost:8100/health 2^>nul') do set BEFORE=%%i
if defined BEFORE echo  before   : !BEFORE!
echo.

echo [1/3] Build 镜像（源码层变化触发重建，pip 层走缓存）...
docker compose build langgraph-moii api-server-billing api-server-menu api-server-user api-server-memory api-server-maintenance
if errorlevel 1 (
    echo.
    echo  X build 失败，请检查输出
    exit /b 1
)
echo.

echo [2/3] 强制重建容器（force-recreate）...
docker compose up -d --force-recreate langgraph-moii api-server-billing api-server-menu api-server-user api-server-memory api-server-maintenance
if errorlevel 1 (
    echo.
    echo  X start 失败
    exit /b 1
)
echo.

echo [3/3] 等待 8 秒后健康探测...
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
echo  完成 ^| 期望版本: !TARGET_VERSION!
echo  若 /health 的 version 字段对得上，表示新代码已生效
echo ========================================
endlocal
