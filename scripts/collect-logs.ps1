<#
.SYNOPSIS
  墨一(MOOI) 服务器日志/测试记录打包脚本 (PowerShell)

.DESCRIPTION
  抓取指定时间窗内的 Docker 容器日志、compose 聚合日志、宿主侧应用日志
  和测试产物，统一打包成 zip 便于带回分析。

.PARAMETER Since
  起始时间。支持相对时间 (30m / 2h / 1d) 或 RFC3339 (2026-04-14T08:00:00+08:00)。
  默认 1h。

.PARAMETER Until
  结束时间，可选。同上格式。

.PARAMETER OutDir
  输出根目录，默认 <项目根>\logs_export

.EXAMPLE
  .\scripts\collect-logs.ps1
  .\scripts\collect-logs.ps1 -Since 2h
  .\scripts\collect-logs.ps1 -Since "2026-04-14T08:00:00+08:00" -Until "2026-04-14T18:00:00+08:00"
#>

[CmdletBinding()]
param(
    [string]$Since = '1h',
    [string]$Until = '',
    [string]$OutDir = ''
)

$ErrorActionPreference = 'Stop'
$ProgressPreference    = 'SilentlyContinue'

# 切到项目根
$ScriptDir   = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Resolve-Path (Join-Path $ScriptDir '..')
Set-Location $ProjectRoot

if (-not $OutDir) { $OutDir = Join-Path $ProjectRoot 'logs_export' }

$Ts      = Get-Date -Format 'yyyyMMdd-HHmmss'
$Bundle  = Join-Path $OutDir "moii-logs-$Ts"
$ZipFile = Join-Path $OutDir "moii-logs-$Ts.zip"

New-Item -ItemType Directory -Force -Path $Bundle, "$Bundle\containers", "$Bundle\tests", "$Bundle\system" | Out-Null

Write-Host ""
Write-Host "============================================================"
Write-Host " 墨一(MOOI) 日志打包"
Write-Host " 时间窗口: SINCE=$Since  UNTIL=$Until"
Write-Host " 输出目录: $Bundle"
Write-Host "============================================================`n"

# docker 可用性
$dockerOk = $false
try {
    $dv = docker version --format '{{.Server.Version}}' 2>&1
    if ($LASTEXITCODE -eq 0) { $dockerOk = $true }
} catch { }
if (-not $dockerOk) {
    Write-Error "docker 不可用 — Docker Desktop 未启动或未安装"
    exit 1
}

# 时间参数
$TimeArgs = @('--since', $Since, '--timestamps')
if ($Until) { $TimeArgs += @('--until', $Until) }

# 1) 系统快照
Write-Host "[1/5] 采集系统快照..."
docker version                                                    *>&1 | Out-File "$Bundle\system\docker-version.txt"
docker compose ps -a                                              *>&1 | Out-File "$Bundle\system\compose-ps.txt"
docker ps -a --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}' *>&1 | Out-File "$Bundle\system\docker-ps.txt"
docker stats --no-stream --format 'table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}' *>&1 | Out-File "$Bundle\system\docker-stats.txt"
ipconfig /all                                                     *>&1 | Out-File "$Bundle\system\ipconfig.txt"
systeminfo                                                        *>&1 | Out-File "$Bundle\system\systeminfo.txt"

# 2) 每容器日志
Write-Host "[2/5] 抓取每容器日志..."
$Containers = docker ps -a --format '{{.Names}}'
foreach ($c in $Containers) {
    if ([string]::IsNullOrWhiteSpace($c)) { continue }
    Write-Host "   - $c"
    & docker logs @TimeArgs $c *>&1 | Out-File -Encoding utf8 "$Bundle\containers\$c.log"
}

# 3) compose 聚合日志（带服务名前缀，跨服务调用链好追）
Write-Host "[3/5] 采集 compose 聚合日志..."
$ComposeFile = @('docker-compose.yaml','docker-compose.yml') |
    ForEach-Object { Join-Path $ProjectRoot $_ } | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($ComposeFile) {
    & docker compose -f $ComposeFile logs @TimeArgs --no-color *>&1 |
        Out-File -Encoding utf8 "$Bundle\compose-aggregated.log"
} else {
    Write-Host "   (未找到 docker-compose.yaml/yml，跳过)"
}

# 4) 宿主侧应用日志 + 测试产物
Write-Host "[4/5] 复制宿主侧应用日志/测试产物..."

$LogDirs = @(
    @{ src = 'langgraph-server\logs'; dst = 'langgraph-logs' },
    @{ src = 'qq-adapter\logs';       dst = 'qq-logs' },
    @{ src = 'nginx\logs';            dst = 'nginx-logs' },
    @{ src = 'admin\logs';            dst = 'admin-logs' }
)
foreach ($d in $LogDirs) {
    $src = Join-Path $ProjectRoot $d.src
    if (Test-Path $src) {
        Copy-Item -Recurse -Force $src (Join-Path $Bundle $d.dst)
    }
}

# 时间窗内的测试产物
$SinceDt = $null
if ($Since -match '^\d+[smhd]$') {
    $n = [int]($Since -replace '\D','')
    switch -regex ($Since[-1]) {
        's' { $SinceDt = (Get-Date).AddSeconds(-$n) }
        'm' { $SinceDt = (Get-Date).AddMinutes(-$n) }
        'h' { $SinceDt = (Get-Date).AddHours(-$n) }
        'd' { $SinceDt = (Get-Date).AddDays(-$n) }
    }
} else {
    try { $SinceDt = [datetime]::Parse($Since) } catch { $SinceDt = (Get-Date).AddDays(-1) }
}

$UntilDt = $null
if ($Until) {
    if ($Until -match '^\d+[smhd]$') {
        $n = [int]($Until -replace '\D','')
        switch -regex ($Until[-1]) {
            's' { $UntilDt = (Get-Date).AddSeconds(-$n) }
            'm' { $UntilDt = (Get-Date).AddMinutes(-$n) }
            'h' { $UntilDt = (Get-Date).AddHours(-$n) }
            'd' { $UntilDt = (Get-Date).AddDays(-$n) }
        }
    } else {
        try { $UntilDt = [datetime]::Parse($Until) } catch { }
    }
}

$TestPatterns = @(
    'scripts\*results*.json', 'scripts\*results*.csv',
    'scripts\*report*.md',    'scripts\*.log',
    'langgraph-server\test_*.json', 'langgraph-server\test_*.log',
    'langgraph-server\artifacts\*'
)
foreach ($p in $TestPatterns) {
    Get-ChildItem -Path (Join-Path $ProjectRoot $p) -ErrorAction SilentlyContinue |
        Where-Object { $_.LastWriteTime -ge $SinceDt -and (-not $UntilDt -or $_.LastWriteTime -le $UntilDt) } |
        ForEach-Object { Copy-Item -Force $_.FullName "$Bundle\tests\" }
}

# 5) 打包
Write-Host "[5/5] 压缩为 zip ..."
if (Test-Path $ZipFile) { Remove-Item -Force $ZipFile }
Compress-Archive -Path "$Bundle\*" -DestinationPath $ZipFile -CompressionLevel Optimal

if (Test-Path $ZipFile) {
    $Size = '{0:N1} MB' -f ((Get-Item $ZipFile).Length / 1MB)
    Write-Host ""
    Write-Host "============================================================"
    Write-Host " 完成: $ZipFile"
    Write-Host " 大小: $Size"
    Write-Host " 原始目录: $Bundle"
    Write-Host "============================================================"
} else {
    Write-Error "zip 生成失败"
    exit 1
}
