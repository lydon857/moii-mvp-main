# setup_kws.ps1
# 自动下载 sherpa-onnx 库 + 中文关键词检测模型
# 用法：在 desktop-pet 目录下运行：powershell -ExecutionPolicy Bypass -File setup_kws.ps1

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot

Write-Host "[1/4] 下载 sherpa-onnx Windows x64 库..." -ForegroundColor Cyan

$libUrl  = "https://github.com/k2-fsa/sherpa-onnx/releases/download/v1.10.30/sherpa-onnx-v1.10.30-win-x64-shared.tar.bz2"
$libTar  = "$root\sherpa-onnx-lib.tar.bz2"
$libDest = "$root\sherpa-onnx"

Invoke-WebRequest -Uri $libUrl -OutFile $libTar -UseBasicParsing
Write-Host "  下载完成" -ForegroundColor Green

Write-Host "[2/4] 解压 sherpa-onnx 库..." -ForegroundColor Cyan
# 用 tar（Windows 10 1803+ 自带）
tar -xjf $libTar -C $root
# 重命名解压目录
$extracted = Get-ChildItem $root -Directory | Where-Object { $_.Name -like "sherpa-onnx-v*-win-x64*" } | Select-Object -First 1
if ($extracted) {
    if (Test-Path $libDest) { Remove-Item $libDest -Recurse -Force }
    Rename-Item $extracted.FullName $libDest
}
Remove-Item $libTar -Force
Write-Host "  解压完成 → $libDest" -ForegroundColor Green

Write-Host "[3/4] 下载中文关键词检测模型..." -ForegroundColor Cyan

$modelUrl  = "https://github.com/k2-fsa/sherpa-onnx/releases/download/kws-models/sherpa-onnx-kws-zipformer-wenetspeech-3.3M-2024-01-01.tar.bz2"
$modelTar  = "$root\kws-model.tar.bz2"

Invoke-WebRequest -Uri $modelUrl -OutFile $modelTar -UseBasicParsing
Write-Host "  下载完成" -ForegroundColor Green

Write-Host "[4/4] 解压模型到 kws/ 目录..." -ForegroundColor Cyan
$kwsDest = "$root\kws"
if (Test-Path $kwsDest) { Remove-Item $kwsDest -Recurse -Force }
New-Item -ItemType Directory -Path $kwsDest | Out-Null

tar -xjf $modelTar -C $root
$modelExtracted = Get-ChildItem $root -Directory | Where-Object { $_.Name -like "sherpa-onnx-kws-*" } | Select-Object -First 1
if ($modelExtracted) {
    # 把模型文件移到 kws/
    Get-ChildItem $modelExtracted.FullName | Move-Item -Destination $kwsDest
    Remove-Item $modelExtracted.FullName -Recurse -Force
}
Remove-Item $modelTar -Force

# 写入关键词文件
Set-Content -Path "$kwsDest\keywords.txt" -Value "小八" -Encoding UTF8
Write-Host "  模型解压完成 → $kwsDest" -ForegroundColor Green

Write-Host ""
Write-Host "✅ 完成！目录结构：" -ForegroundColor Green
Write-Host "   desktop-pet/"
Write-Host "   ├── sherpa-onnx/include/   ← C 头文件"
Write-Host "   ├── sherpa-onnx/lib/       ← .lib 链接库"
Write-Host "   └── kws/                   ← 模型 + keywords.txt"
Write-Host ""
Write-Host "👉 接下来：重新 CMake 构建项目即可" -ForegroundColor Yellow
