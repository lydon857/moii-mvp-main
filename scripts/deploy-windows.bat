@echo off
REM 墨一(MOOI) Windows 一键部署 — 双击运行
REM 实际逻辑在 deploy-windows.ps1，本文件只是 .bat 入口
chcp 65001 >nul 2>&1
pushd "%~dp0\.."
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0deploy-windows.ps1" %*
if errorlevel 1 (
    echo.
    echo 部署遇到问题，请查看上方错误信息。
    pause
)
popd
