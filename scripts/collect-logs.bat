@echo off
setlocal EnableDelayedExpansion
chcp 65001 >nul

REM ====================================================================
REM  墨一(MOOI) 服务器日志/测试记录打包脚本 (Windows)
REM
REM  用法:
REM    collect-logs.bat                         默认抓取最近 1 小时
REM    collect-logs.bat 2h                      抓取最近 2 小时（30m / 6h / 1d 等）
REM    collect-logs.bat 2026-04-14T08:00:00 2026-04-14T18:00:00
REM                                             指定时间窗口（UTC 或带时区）
REM
REM  输出: logs_export\moii-logs-YYYYMMDD-HHMMSS.zip
REM ====================================================================

REM ── 参数解析 ───────────────────────────────────────────────────────
set "SINCE=%~1"
set "UNTIL=%~2"
if "%SINCE%"=="" set "SINCE=1h"

REM ── 切到项目根 (脚本所在目录的上一级) ───────────────────────────
pushd "%~dp0\.."
set "PROJECT_ROOT=%CD%"

REM ── 时间戳 / 输出目录 ──────────────────────────────────────────────
REM 用 PowerShell 取时间戳（wmic 在新 Win11 上已移除）
for /f "usebackq delims=" %%I in (`powershell -NoProfile -Command "Get-Date -Format 'yyyyMMdd-HHmmss'"`) do set "TS=%%I"
if "%TS%"=="" (
    REM fallback: 用 %DATE% %TIME% 拼
    set "TS=%DATE:~0,4%%DATE:~5,2%%DATE:~8,2%-%TIME:~0,2%%TIME:~3,2%%TIME:~6,2%"
    set "TS=%TS: =0%"
)
set "OUTDIR=%PROJECT_ROOT%\logs_export\moii-logs-%TS%"
mkdir "%OUTDIR%" 2>nul
mkdir "%OUTDIR%\containers" 2>nul
mkdir "%OUTDIR%\tests" 2>nul
mkdir "%OUTDIR%\system" 2>nul

echo.
echo ============================================================
echo  墨一(MOOI) 日志打包
echo  时间窗口: SINCE=%SINCE%  UNTIL=%UNTIL%
echo  输出目录: %OUTDIR%
echo ============================================================
echo.

REM ── docker 是否可用 ────────────────────────────────────────────────
docker version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] docker 不可用，请确认 Docker Desktop 已启动
    popd & exit /b 1
)

REM ── 系统快照 ───────────────────────────────────────────────────────
echo [1/5] 采集系统快照...
docker version > "%OUTDIR%\system\docker-version.txt" 2>&1
docker compose ps -a > "%OUTDIR%\system\compose-ps.txt" 2>&1
docker ps -a --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}" > "%OUTDIR%\system\docker-ps.txt" 2>&1
docker stats --no-stream --format "table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}" > "%OUTDIR%\system\docker-stats.txt" 2>&1
ipconfig > "%OUTDIR%\system\ipconfig.txt" 2>&1
systeminfo > "%OUTDIR%\system\systeminfo.txt" 2>&1

REM ── 拼装 docker logs 时间参数 ──────────────────────────────────────
set "TIMEARGS=--since %SINCE%"
if not "%UNTIL%"=="" set "TIMEARGS=%TIMEARGS% --until %UNTIL%"

REM ── 抓取所有容器日志 ───────────────────────────────────────────────
echo [2/5] 抓取容器日志 (%TIMEARGS%) ...
for /f "tokens=*" %%C in ('docker ps -a --format "{{.Names}}"') do (
    echo   - %%C
    docker logs %TIMEARGS% --timestamps "%%C" > "%OUTDIR%\containers\%%C.log" 2>&1
)

REM ── docker compose 项目级日志（带服务名前缀，便于追踪跨服务调用） ──
echo [3/5] 采集 compose 聚合日志...
if exist "%PROJECT_ROOT%\docker-compose.yaml" (
    docker compose logs %TIMEARGS% --timestamps --no-color > "%OUTDIR%\compose-aggregated.log" 2>&1
) else if exist "%PROJECT_ROOT%\docker-compose.yml" (
    docker compose logs %TIMEARGS% --timestamps --no-color > "%OUTDIR%\compose-aggregated.log" 2>&1
) else (
    echo   (未找到 docker-compose.yaml/yml，跳过)
)

REM ── 应用层日志文件（如有挂载到宿主） ───────────────────────────────
echo [4/5] 复制宿主侧应用日志/测试产物...
if exist "%PROJECT_ROOT%\langgraph-server\logs"   xcopy /E /I /Y /Q "%PROJECT_ROOT%\langgraph-server\logs"   "%OUTDIR%\langgraph-logs"   >nul
if exist "%PROJECT_ROOT%\qq-adapter\logs"         xcopy /E /I /Y /Q "%PROJECT_ROOT%\qq-adapter\logs"         "%OUTDIR%\qq-logs"          >nul
if exist "%PROJECT_ROOT%\nginx\logs"              xcopy /E /I /Y /Q "%PROJECT_ROOT%\nginx\logs"              "%OUTDIR%\nginx-logs"       >nul
if exist "%PROJECT_ROOT%\admin\logs"              xcopy /E /I /Y /Q "%PROJECT_ROOT%\admin\logs"              "%OUTDIR%\admin-logs"       >nul

REM 测试记录：按时间窗口过滤（通过 PowerShell 筛选 LastWriteTime）
powershell -NoProfile -Command ^
  "$patterns = @('%PROJECT_ROOT%\scripts\*results*.json','%PROJECT_ROOT%\scripts\*results*.csv','%PROJECT_ROOT%\scripts\*report*.md','%PROJECT_ROOT%\scripts\*.log','%PROJECT_ROOT%\langgraph-server\test_*.json','%PROJECT_ROOT%\langgraph-server\test_*.log');" ^
  "$since='%SINCE%'; $until='%UNTIL%';" ^
  "$sinceDate = if ($since -match '^\d+[smhd]$') { $n=[int]($since -replace '\D',''); switch($since[-1]){'s'{(Get-Date).AddSeconds(-$n)}'m'{(Get-Date).AddMinutes(-$n)}'h'{(Get-Date).AddHours(-$n)}'d'{(Get-Date).AddDays(-$n)}} } else { try{[datetime]::Parse($since)}catch{(Get-Date).AddDays(-1)} };" ^
  "$untilDate = if ($until) { try{[datetime]::Parse($until)}catch{$null} } else { $null };" ^
  "foreach ($p in $patterns) { Get-ChildItem -Path $p -ErrorAction SilentlyContinue | Where-Object { $_.LastWriteTime -ge $sinceDate -and (-not $untilDate -or $_.LastWriteTime -le $untilDate) } | ForEach-Object { Copy-Item -Force $_.FullName '%OUTDIR%\tests\' } }"

REM ── 打包 zip ───────────────────────────────────────────────────────
echo [5/5] 压缩为 zip ...
set "ZIPFILE=%PROJECT_ROOT%\logs_export\moii-logs-%TS%.zip"
powershell -NoProfile -Command "Compress-Archive -Path '%OUTDIR%\*' -DestinationPath '%ZIPFILE%' -Force"

if exist "%ZIPFILE%" (
    echo.
    echo ============================================================
    echo  完成: %ZIPFILE%
    for %%S in ("%ZIPFILE%") do echo  大小: %%~zS bytes
    echo  原始目录: %OUTDIR%
    echo ============================================================
) else (
    echo [ERROR] zip 生成失败，请检查 PowerShell 执行策略
)

popd
endlocal
