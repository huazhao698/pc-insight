# 电脑智评 PCInsight 卸载脚本（由安装程序写入安装目录）
# 用法：双击「卸载电脑智评.bat」，或在“应用和功能”里选择卸载
# 静默用法：powershell -NoProfile -ExecutionPolicy Bypass -File uninstall.ps1 -Silent [-KeepData]
param(
  [switch]$Silent,
  [switch]$KeepData
)
$ErrorActionPreference = 'SilentlyContinue'
Add-Type -AssemblyName System.Windows.Forms | Out-Null

$InstallDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$AppName    = '电脑智评'
$DataDir    = Join-Path $env:APPDATA 'pc_config_helper'
$RegKey     = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\PCInsight'

if ($Silent) {
  $DropData = -not $KeepData
} else {
  $ans = [System.Windows.Forms.MessageBox]::Show(
    "确定要卸载 $AppName 吗？`n`n选择「是」：卸载并同时删除本机数据（外设库、硬件库）`n选择「否」：只卸载程序，保留数据以便以后重装`n选择「取消」：放弃卸载",
    "$AppName 卸载", 'YesNoCancel', 'Question')
  if ($ans -eq 'Cancel') { exit 0 }
  $DropData = ($ans -eq 'Yes')
}

# 关闭正在运行的实例
Get-Process -Name 'PCInsight' -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Milliseconds 600

# 快捷方式
$desktop = Join-Path ([Environment]::GetFolderPath('Desktop')) "$AppName.lnk"
Remove-Item -LiteralPath $desktop -Force
$startDir = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\$AppName PCInsight"
if (Test-Path -LiteralPath $startDir) { Remove-Item -LiteralPath $startDir -Recurse -Force }

# 注册表登记项
if (Test-Path -LiteralPath $RegKey) { Remove-Item -LiteralPath $RegKey -Recurse -Force }

# 用户数据（可选）
if ($DropData -and (Test-Path -LiteralPath $DataDir)) {
  Remove-Item -LiteralPath $DataDir -Recurse -Force
}

# 程序目录（含本脚本自身）
$ok = $false
for ($i = 0; $i -lt 5; $i++) {
  Remove-Item -LiteralPath $InstallDir -Recurse -Force
  if (-not (Test-Path -LiteralPath $InstallDir)) { $ok = $true; break }
  Start-Sleep -Milliseconds 400
}
if (-not $ok) {
  & cmd.exe /c "ping -n 3 127.0.0.1 >nul & rmdir /s /q `"$InstallDir`"" | Out-Null
}

$tail = if ($DropData) { '程序与本机数据均已删除。' } else { '程序已删除，本机数据仍保留在 %APPDATA%\pc_config_helper。' }
if ($Silent) {
  Write-Output ("uninstall ok; data_removed={0}; dir_removed={1}" -f $DropData, $ok)
} else {
  [System.Windows.Forms.MessageBox]::Show("$AppName 卸载完成。`n`n$tail", "$AppName 卸载", 'OK', 'Information') | Out-Null
}
