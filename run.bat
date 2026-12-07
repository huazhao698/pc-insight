@echo off
chcp 65001 >nul
title 电脑配置评测与升级助手
echo ============================================
echo   电脑配置评测与升级助手  (一键运行)
echo ============================================
echo.

cd /d "%~dp0"

echo [1/2] 正在检测当前硬件配置...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0detect_config.ps1"
if errorlevel 1 (
  echo [错误] 配置检测失败，请检查 PowerShell 权限。
  pause
  exit /b 1
)

echo.
echo [2/2] 正在生成评测与升级报告...
python "%~dp0scripts\build_report.py"
if errorlevel 1 (
  echo [错误] 报告生成失败，请确认已安装 Python 3。
  pause
  exit /b 1
)

echo.
echo 完成！报告已生成并自动打开。
echo 报告位置: output\电脑配置评测与升级报告.html
echo.
pause
