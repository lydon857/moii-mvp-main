@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion

REM ══════════════════════════════════════════════════════════════
REM   MOII 场所配置一键切换
REM   - 备份 .env、替换上游商品/订单 API 认证（场所编码+密码）
REM   - 清 Redis 缓存
REM   - force-recreate langgraph-moii（让新 .env 生效）+ restart 其他业务
REM
REM   字段名 / 服务列表不对就改下面顶部变量。
REM
REM   路径自适应：从脚本所在目录向上查 docker-compose.yaml（同 scripts\update.bat
REM   思路）。脚本放在 8claw/scripts/ 或 8claw/ 根目录均可。
REM
REM   注：暂不含 LightRAG 知识库重建。要清 KB 请单独跑（脚本结尾 echo 里有命令组）。
REM ══════════════════════════════════════════════════════════════

REM ── 路径自适应：找 docker-compose.yaml ──
cd /d "%~dp0"
set "FOUND_ROOT="
for /l %%n in (1,1,5) do (
    if exist "docker-compose.yaml" set "FOUND_ROOT=!CD!"
    if exist "docker-compose.yml" set "FOUND_ROOT=!CD!"
    if defined FOUND_ROOT goto :found_root
    cd ..
)
:found_root
if not defined FOUND_ROOT (
    echo X 向上 5 层都没找到 docker-compose.yaml — 请把脚本放到 8claw/ 或 8claw/scripts/ 下
    pause
    exit /b 1
)
cd /d "%FOUND_ROOT%"

set "ENV_FILE=.env"
set "ENV_KEY_SITE=UPSTREAM_AUTH_USERNAME"
set "ENV_KEY_PASS=UPSTREAM_AUTH_PASSWORD"
set "RECREATE_SVC=langgraph-moii"
set "RESTART_SVC=langgraph-bot8p api-server-billing api-server-menu api-server-user api-server-memory api-server-maintenance"
set "REDIS_SERVICE=redis"
set "HEALTH_URL=http://localhost:8100/health"

echo ========================================
echo  MOII 场所配置切换
echo ========================================
echo  工作目录: %CD%
echo  文件:     %ENV_FILE%
echo  字段:     %ENV_KEY_SITE% / %ENV_KEY_PASS%
echo.

if not exist "%ENV_FILE%" (
    echo X 未找到 %ENV_FILE%
    pause
    exit /b 1
)

set "NEW_SITE="
set /p NEW_SITE=新场所编码 (%ENV_KEY_SITE%):
if "%NEW_SITE%"=="" (
    echo X 场所编码不能为空
    pause
    exit /b 1
)

echo.
echo ───────────────────────────────────────
echo  即将执行：
echo    [1] 备份 %ENV_FILE% 到 %ENV_FILE%.bak.YYYYMMDD-HHmmss
echo    [2] 写入 %ENV_KEY_SITE%=%NEW_SITE%
echo    [3] 写入 %ENV_KEY_PASS%=^<下一步隐藏输入^>
echo    [4] Redis FLUSHALL（清所有 cache / session key）
echo    [5] docker compose up -d --force-recreate %RECREATE_SVC%
echo        （recreate 让新 .env 进程级加载；restart 不重读 .env）
echo    [6] docker compose restart %RESTART_SVC% %REDIS_SERVICE%
echo    [7] %HEALTH_URL% 探活
echo ───────────────────────────────────────
set "CONFIRM="
set /p CONFIRM=确认执行? (y/N):
if /i not "%CONFIRM%"=="y" (
    echo 已取消
    pause
    exit /b 0
)

REM ── 1-3) 备份 + SecureString 密码 + 写 .env ──
powershell -NoProfile -ExecutionPolicy Bypass -Command "& { $ErrorActionPreference='Stop'; $f=$env:ENV_FILE; $kS=$env:ENV_KEY_SITE; $kP=$env:ENV_KEY_PASS; $vS=$env:NEW_SITE; $ts=Get-Date -Format 'yyyyMMdd-HHmmss'; $bak=$f + '.bak.' + $ts; Copy-Item $f $bak; Write-Host ('[1/7] backup -> ' + $bak); $ss=Read-Host -AsSecureString '  新密码 (隐藏输入)'; $vP=[Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($ss)); if(-not $vP){throw '密码不能为空'}; $c=Get-Content -Raw -Encoding utf8 $f; foreach($p in @(@($kS,$vS),@($kP,$vP))){ $k=$p[0]; $v=$p[1]; $pat='(?m)^' + [regex]::Escape($k) + '=.*'; if($c -match $pat){ $c=[regex]::Replace($c,$pat,$k + '=' + $v) } else { $c=$c.TrimEnd() + [Char]10 + $k + '=' + $v } }; Set-Content $f $c -Encoding utf8 -NoNewline; Write-Host ('[2/7] ' + $kS + ' 写入'); Write-Host ('[3/7] ' + $kP + ' 写入 (已隐藏)') }"
if errorlevel 1 (
    echo.
    echo X PowerShell 阶段失败。原 .env 已备份；可对照 *.bak.* 检查。
    pause
    exit /b 1
)

REM ── 4) Redis FLUSHALL ──
echo [4/7] Redis FLUSHALL ...
set "RPWD="
for /f "usebackq tokens=1* delims==" %%a in (`findstr /b "REDIS_PASSWORD=" "%ENV_FILE%"`) do set "RPWD=%%b"
if defined RPWD (
    docker compose exec -T %REDIS_SERVICE% redis-cli -a "!RPWD!" --no-auth-warning FLUSHALL
) else (
    docker compose exec -T %REDIS_SERVICE% redis-cli FLUSHALL
)
if errorlevel 1 (
    echo   WARN: FLUSHALL 失败（redis 未起 / 密码不通？）— 继续。
) else (
    echo   FLUSHALL OK
)

REM ── 5) force-recreate langgraph-moii（让新 .env 生效）──
echo [5/7] docker compose up -d --force-recreate %RECREATE_SVC% ...
docker compose up -d --force-recreate %RECREATE_SVC%
if errorlevel 1 (
    echo X recreate %RECREATE_SVC% 失败
    pause
    exit /b 1
)

REM ── 6) restart 其他业务 + redis（无 env 变化，restart 即可）──
echo [6/7] docker compose restart %RESTART_SVC% %REDIS_SERVICE% ...
docker compose restart %RESTART_SVC% %REDIS_SERVICE%
if errorlevel 1 (
    echo X restart 业务失败
    pause
    exit /b 1
)

REM ── 7) Health ──
echo [7/7] 等待 8s 后探活 %HEALTH_URL% ...
timeout /t 8 /nobreak >nul
REM -f: HTTP ≥400 让 curl 返非 0；-w: 打印 HTTP 码；-o nul: 不污染输出
curl -fsS -m 3 -o nul -w "HTTP %%{http_code}\n" %HEALTH_URL%
set "HEALTH_RC=!errorlevel!"
echo.

if not "!HEALTH_RC!"=="0" (
    echo ========================================
    echo  X 健康检查失败 ^(curl errorlevel=!HEALTH_RC!^)
    echo    可能原因：服务还没起 / .env 没生效 / 端口 8100 未监听
    echo    手动复现:  curl -v -m 3 %HEALTH_URL%
    echo    查日志:    docker compose logs --tail=50 %RECREATE_SVC%
    echo    .env 已写入但服务未就绪 — 检查后可手动 force-recreate 重试
    echo ========================================
    pause
    exit /b 1
)

echo.
echo ========================================
echo  完成
echo  当前 %ENV_KEY_SITE% = %NEW_SITE%
echo  备份在 %ENV_FILE%.bak.YYYYMMDD-HHmmss
echo.
echo  如需回滚:
echo    copy /Y "%ENV_FILE%.bak.^<时间戳^>" "%ENV_FILE%"
echo    docker compose up -d --force-recreate %RECREATE_SVC%
echo    docker compose restart %RESTART_SVC% %REDIS_SERVICE%
echo.
echo  如需重建 LightRAG 知识库（手动）:
echo    docker compose stop lightrag
echo    docker compose exec -T db_postgres psql -U postgres -c "DROP DATABASE IF EXISTS moii_rag;"
echo    docker compose exec -T db_postgres psql -U postgres -c "CREATE DATABASE moii_rag;"
echo    rmdir /s /q volumes\lightrag\data ^&^& mkdir volumes\lightrag\data
echo    rmdir /s /q volumes\lightrag\inputs ^&^& mkdir volumes\lightrag\inputs
echo    del /Q knowledge-base\.ingest_state.json
echo    docker compose start lightrag
echo    docker compose cp knowledge-base langgraph-moii:/tmp/knowledge-base
echo    docker compose exec -e LIGHTRAG_URL=http://lightrag:9621 langgraph-moii python /tmp/knowledge-base/scripts/ingest_to_lightrag.py
echo ========================================
pause
endlocal
