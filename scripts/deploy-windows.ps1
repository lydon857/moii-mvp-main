<#
.SYNOPSIS
  墨一(MOOI) Windows 一键部署脚本

.DESCRIPTION
  全新 Win10/11 机器，30 分钟跑通。
  前置：Docker Desktop 已安装并启动。

  流程：
    1. 环境检测（Docker / docker compose / Git / 端口占用）
    2. 从 .env.example 生成 .env 并写入强随机密码
    3. docker compose build + up
    4. 等待健康检查通过
    5. 输出访问信息

.PARAMETER SiteName
  场地标识（写入日志），默认 "default"

.PARAMETER SkipBuild
  跳过 build 步骤（镜像已存在时加速）

.PARAMETER Verify
  仅做部署后环境检测，不执行部署

.EXAMPLE
  .\scripts\deploy-windows.ps1
  .\scripts\deploy-windows.ps1 -SiteName "万象城店"
  .\scripts\deploy-windows.ps1 -Verify
#>

[CmdletBinding()]
param(
    [string]$SiteName = 'default',
    [switch]$SkipBuild,
    [switch]$Verify
)

$ErrorActionPreference = 'Stop'
$ProgressPreference    = 'SilentlyContinue'

# ── 路径 ──
$ScriptDir   = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Resolve-Path (Join-Path $ScriptDir '..')
Set-Location $ProjectRoot

$EnvFile     = Join-Path $ProjectRoot '.env'
$EnvExample  = Join-Path $ProjectRoot '.env.example'
$ComposeFile = @('docker-compose.yaml', 'docker-compose.yml') |
    ForEach-Object { Join-Path $ProjectRoot $_ } |
    Where-Object  { Test-Path $_ } |
    Select-Object -First 1

# ── 工具函数 ──
$script:FailCount = 0
function Pass  { param([string]$Msg) Write-Host "  [OK] $Msg" -ForegroundColor Green }
function Fail  { param([string]$Msg) Write-Host "  [FAIL] $Msg" -ForegroundColor Red; $script:FailCount++ }
function Warn  { param([string]$Msg) Write-Host "  [WARN] $Msg" -ForegroundColor Yellow }
function Info  { param([string]$Msg) Write-Host "  $Msg" -ForegroundColor Cyan }

function New-RandomPassword {
    $bytes = New-Object byte[] 24
    [System.Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
    [Convert]::ToBase64String($bytes) -replace '[/+=]','' | Select-Object -First 1 | ForEach-Object { $_.Substring(0, [Math]::Min($_.Length, 24)) }
}

function New-RandomHex {
    $bytes = New-Object byte[] 32
    [System.Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
    ($bytes | ForEach-Object { $_.ToString('x2') }) -join ''
}

function Set-EnvVar {
    param([string]$File, [string]$Key, [string]$Value)
    $content = Get-Content $File -Raw -Encoding utf8
    if ($content -match "(?m)^${Key}=") {
        $content = $content -replace "(?m)^${Key}=.*", "${Key}=${Value}"
    } else {
        $content += "`n${Key}=${Value}"
    }
    Set-Content $File $content -Encoding utf8 -NoNewline
}

function Get-EnvVar {
    param([string]$File, [string]$Key)
    $line = Select-String -Path $File -Pattern "^${Key}=" -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($line) { ($line.Line -split '=', 2)[1].Trim('"').Trim("'") } else { '' }
}

# ──────────────────────────────────────────────────────────
# 部署后环境检测模式
# ──────────────────────────────────────────────────────────
if ($Verify) {
    Write-Host ""
    Write-Host "========================================"
    Write-Host " 墨一(MOOI) 部署后环境检测"
    Write-Host "========================================"
    Write-Host ""

    # 1. 依赖命令
    Write-Host "[1/6] 检查依赖命令"
    foreach ($cmd in @('docker', 'git')) {
        if (Get-Command $cmd -ErrorAction SilentlyContinue) { Pass "$cmd 已安装" } else { Fail "$cmd 缺失" }
    }
    try {
        $dcVer = docker compose version --short 2>&1
        if ($LASTEXITCODE -eq 0) { Pass "docker compose v2 可用 ($dcVer)" } else { Fail "docker compose v2 不可用" }
    } catch { Fail "docker compose v2 不可用" }
    Write-Host ""

    # 2. .env 必填项
    Write-Host "[2/6] 检查 .env 必填项"
    if (-not (Test-Path $EnvFile)) {
        Fail ".env 不存在"
    } else {
        $RequiredVars = @('DB_PASSWORD', 'REDIS_PASSWORD', 'LANGGRAPH_API_TOKEN', 'SECRET_KEY',
                          'DEPLOY_ENV', 'DEEPSEEK_API_KEY', 'DIFY_DATASET_API_KEY', 'FEE_API_HOST')
        foreach ($v in $RequiredVars) {
            $val = Get-EnvVar $EnvFile $v
            if (-not $val) {
                Fail "$v 未设置"
            } elseif ($val -match '(?i)(your-|change-?me|todo|xxx|example)') {
                Fail "$v 仍是占位值: $($val.Substring(0, [Math]::Min($val.Length, 20)))..."
            } else {
                Pass "$v 已设置"
            }
        }
    }
    Write-Host ""

    # 3. 容器状态
    Write-Host "[3/6] 检查 Docker Compose 服务"
    if (-not $ComposeFile) {
        Fail "docker-compose.yaml 不存在"
    } else {
        $ps = docker compose -f $ComposeFile ps --format '{{.Service}} {{.State}} {{.Status}}' 2>&1
        $notRunning = $ps | Where-Object { $_ -and $_ -notmatch 'running' }
        if (-not $notRunning) { Pass "所有容器 running" } else { Fail "未运行: $($notRunning -join ', ')" }
        $unhealthy = $ps | Where-Object { $_ -match 'unhealthy' }
        if (-not $unhealthy) { Pass "无 unhealthy 容器" } else { Fail "unhealthy: $($unhealthy -join ', ')" }
    }
    Write-Host ""

    # 4. 端口
    Write-Host "[4/6] 检查关键端口"
    foreach ($port in @(8100, 5001, 80)) {
        try {
            $tcp = New-Object Net.Sockets.TcpClient
            $tcp.Connect('127.0.0.1', $port)
            $tcp.Close()
            Pass "端口 $port 监听中"
        } catch {
            Warn "端口 $port 未监听 (若该服务未启用可忽略)"
        }
    }
    Write-Host ""

    # 5. 健康探针
    Write-Host "[5/6] 检查服务健康端点"
    try {
        $r = Invoke-WebRequest -Uri 'http://127.0.0.1:8100/health' -TimeoutSec 5 -UseBasicParsing -ErrorAction Stop
        if ($r.StatusCode -eq 200) { Pass "langgraph-server /health OK" } else { Fail "langgraph-server 返回 $($r.StatusCode)" }
    } catch { Fail "langgraph-server /health 不可达" }
    try {
        $r = Invoke-WebRequest -Uri 'http://127.0.0.1/' -TimeoutSec 5 -UseBasicParsing -ErrorAction Stop
        Pass "Dify Web 入口可达"
    } catch { Warn "Dify Web 入口不可达 (若未部署 Dify 可忽略)" }
    Write-Host ""

    # 6. 上游
    Write-Host "[6/6] 检查上游依赖"
    $feeHost = Get-EnvVar $EnvFile 'FEE_API_HOST'
    if ($feeHost) {
        try {
            Invoke-WebRequest -Uri "$feeHost" -TimeoutSec 5 -UseBasicParsing -ErrorAction Stop | Out-Null
            Pass "8圈计费 API 可达: $feeHost"
        } catch { Warn "8圈计费 API 不可达: $feeHost" }
    }
    Write-Host ""

    if ($script:FailCount -eq 0) {
        Write-Host "========================================" -ForegroundColor Green
        Write-Host " 检测通过，可以开始联调" -ForegroundColor Green
        Write-Host "========================================" -ForegroundColor Green
    } else {
        Write-Host "========================================" -ForegroundColor Red
        Write-Host " 检测失败：$($script:FailCount) 项需要处理" -ForegroundColor Red
        Write-Host "========================================" -ForegroundColor Red
    }
    exit $script:FailCount
}

# ──────────────────────────────────────────────────────────
# 部署主流程
# ──────────────────────────────────────────────────────────

Write-Host ""
Write-Host "========================================================"
Write-Host " 墨一(MOOI) Windows 一键部署"
Write-Host " 场地: $SiteName"
Write-Host " 时间: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"
Write-Host "========================================================"
Write-Host ""

# ── Step 1: 环境检测 ──
Write-Host "[1/5] 环境预检..." -ForegroundColor White
Write-Host ""

# Docker Desktop
try {
    $dv = docker version --format '{{.Server.Version}}' 2>&1
    if ($LASTEXITCODE -ne 0) { throw "docker daemon 未响应" }
    Pass "Docker Engine $dv"
} catch {
    Fail "Docker Desktop 未启动或未安装"
    Write-Host ""
    Write-Host "  请先安装 Docker Desktop:" -ForegroundColor Yellow
    Write-Host "  https://www.docker.com/products/docker-desktop/" -ForegroundColor Yellow
    Write-Host "  安装后启动 Docker Desktop，等待右下角鲸鱼图标变绿，再重跑此脚本。" -ForegroundColor Yellow
    exit 1
}

# docker compose v2
try {
    $dcVer = docker compose version --short 2>&1
    if ($LASTEXITCODE -ne 0) { throw "no compose" }
    Pass "docker compose $dcVer"
} catch {
    Fail "docker compose v2 不可用 — 请更新 Docker Desktop 到最新版"
    exit 1
}

# Git
if (Get-Command git -ErrorAction SilentlyContinue) { Pass "git 已安装" } else { Warn "git 未安装 (不影响部署，但建议安装)" }

# 端口冲突
foreach ($port in @(8100, 5432, 6379, 80)) {
    try {
        $tcp = New-Object Net.Sockets.TcpClient
        $tcp.Connect('127.0.0.1', $port)
        $tcp.Close()
        Warn "端口 $port 已被占用，可能冲突"
    } catch {
        Pass "端口 $port 可用"
    }
}

# compose 文件
if (-not $ComposeFile) {
    Fail "未找到 docker-compose.yaml — 请确认在项目根目录运行"
    exit 1
}
Pass "docker-compose 文件: $(Split-Path -Leaf $ComposeFile)"
Write-Host ""

if ($script:FailCount -gt 0) {
    Write-Host "预检失败，请先解决上述问题。" -ForegroundColor Red
    exit 1
}

# ── Step 2: 生成 .env ──
Write-Host "[2/5] 配置环境变量..." -ForegroundColor White
Write-Host ""

if (-not (Test-Path $EnvFile)) {
    if (Test-Path $EnvExample) {
        Copy-Item $EnvExample $EnvFile
        Pass "从 .env.example 创建 .env"
    } else {
        Fail ".env.example 不存在，无法生成配置"
        exit 1
    }
}

$DB_PWD    = New-RandomPassword
$REDIS_PWD = New-RandomPassword
$API_TOKEN = New-RandomHex
$SECRET    = "sk-$(New-RandomHex)"

# 检查是否已有非占位值 — 已部署过的不覆盖
$existingToken = Get-EnvVar $EnvFile 'LANGGRAPH_API_TOKEN'
if ($existingToken -and $existingToken -notmatch '(?i)(change-?me|your-|todo|xxx|example|^$)') {
    Info "检测到已有配置，跳过密码生成（如需重置请删除 .env 重跑）"
} else {
    Set-EnvVar $EnvFile 'DB_PASSWORD'         $DB_PWD
    Set-EnvVar $EnvFile 'REDIS_PASSWORD'      $REDIS_PWD
    Set-EnvVar $EnvFile 'LANGGRAPH_API_TOKEN' $API_TOKEN
    Set-EnvVar $EnvFile 'SECRET_KEY'          $SECRET
    Set-EnvVar $EnvFile 'DEPLOY_ENV'          'PRODUCTION'

    # Redis URL 同步
    Set-EnvVar $EnvFile 'CELERY_BROKER_URL' "redis://:${REDIS_PWD}@redis:6379/1"

    # 向量库密码同步
    foreach ($v in @('PGVECTOR_PASSWORD', 'PGVECTO_RS_PASSWORD', 'PGVECTOR_POSTGRES_PASSWORD')) {
        Set-EnvVar $EnvFile $v $DB_PWD
    }

    Pass "随机密码已生成"
    Info "  DB_PASSWORD         = $($DB_PWD.Substring(0,6))..."
    Info "  REDIS_PASSWORD      = $($REDIS_PWD.Substring(0,6))..."
    Info "  LANGGRAPH_API_TOKEN = $($API_TOKEN.Substring(0,8))..."
    Info "  SECRET_KEY          = $($SECRET.Substring(0,12))..."
}

# 检查需要手动填写的项
$manualVars = @('DEEPSEEK_API_KEY', 'DIFY_DATASET_API_KEY', 'FEE_API_HOST')
$needManual = @()
foreach ($v in $manualVars) {
    $val = Get-EnvVar $EnvFile $v
    if (-not $val -or $val -match '(?i)(change-?me|your-|todo|xxx|<)') {
        $needManual += $v
    }
}
if ($needManual.Count -gt 0) {
    Write-Host ""
    Warn "以下变量需要手动填写后才能正常使用："
    foreach ($v in $needManual) {
        Write-Host "    $v" -ForegroundColor Yellow
    }
    Write-Host ""
    Write-Host "  现在可以先继续部署，服务会启动但部分功能不可用。" -ForegroundColor Yellow
    Write-Host "  填好后执行: docker compose restart langgraph-server" -ForegroundColor Yellow
    Write-Host ""
}

# ── Step 3: Build ──
Write-Host "[3/5] 构建镜像..." -ForegroundColor White
Write-Host ""

if ($SkipBuild) {
    Info "跳过 build (使用已有镜像)"
} else {
    Info "首次 build 需要 10-20 分钟，请耐心等待..."
    Write-Host ""
    docker compose -f $ComposeFile build 2>&1 | ForEach-Object { Write-Host "  $_" }
    if ($LASTEXITCODE -ne 0) {
        Fail "镜像构建失败"
        Write-Host "  常见原因：网络不通 / Dockerfile 语法错误 / 磁盘空间不足" -ForegroundColor Yellow
        Write-Host "  排查后重跑: .\scripts\deploy-windows.ps1 -SiteName '$SiteName'" -ForegroundColor Yellow
        exit 1
    }
    Pass "镜像构建完成"
}
Write-Host ""

# ── Step 4: Up ──
Write-Host "[4/5] 启动服务..." -ForegroundColor White
Write-Host ""

docker compose -f $ComposeFile up -d 2>&1 | ForEach-Object { Write-Host "  $_" }
if ($LASTEXITCODE -ne 0) {
    Fail "docker compose up 失败"
    exit 1
}
Pass "容器已启动"
Write-Host ""

# ── Step 5: 等待健康检查 ──
Write-Host "[5/5] 等待服务就绪..." -ForegroundColor White
Write-Host ""

$maxWait = 120
$elapsed = 0
$ready   = $false

while ($elapsed -lt $maxWait) {
    try {
        $r = Invoke-WebRequest -Uri 'http://127.0.0.1:8100/health' -TimeoutSec 3 -UseBasicParsing -ErrorAction Stop
        if ($r.StatusCode -eq 200) { $ready = $true; break }
    } catch { }
    Start-Sleep -Seconds 5
    $elapsed += 5
    Write-Host "  等待中... ${elapsed}s / ${maxWait}s" -ForegroundColor DarkGray
}

if ($ready) {
    Pass "langgraph-server 健康检查通过"
} else {
    Warn "langgraph-server 未在 ${maxWait}s 内就绪 (可能仍在初始化，稍后手动检查)"
}

# ── 完成 ──
$localIP = (Get-NetIPAddress -AddressFamily IPv4 |
    Where-Object { $_.IPAddress -notmatch '^(127\.|169\.254\.)' -and $_.PrefixOrigin -ne 'WellKnown' } |
    Select-Object -First 1).IPAddress

$token = Get-EnvVar $EnvFile 'LANGGRAPH_API_TOKEN'

Write-Host ""
Write-Host "========================================================"
Write-Host " 部署完成！" -ForegroundColor Green
Write-Host "========================================================"
Write-Host ""
Write-Host "  本机访问:  http://127.0.0.1:8100/health"
if ($localIP) {
    Write-Host "  局域网:    http://${localIP}:8100"
}
Write-Host ""
Write-Host "  API Token: $token"
Write-Host ""
Write-Host "  测试命令:"
Write-Host "    curl http://127.0.0.1:8100/health"
Write-Host ""
Write-Host "  环境检测:"
Write-Host "    .\scripts\deploy-windows.ps1 -Verify"
Write-Host ""
Write-Host "  日志采集:"
Write-Host "    .\scripts\collect-logs.ps1"
Write-Host ""
Write-Host "  停止服务:"
Write-Host "    docker compose down"
Write-Host ""
if ($needManual.Count -gt 0) {
    Write-Host "  ⚠ 待填写: $($needManual -join ', ')" -ForegroundColor Yellow
    Write-Host "    填好后: docker compose restart langgraph-server" -ForegroundColor Yellow
    Write-Host ""
}
