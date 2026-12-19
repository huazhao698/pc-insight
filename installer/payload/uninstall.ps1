# 电脑智评 PCInsight 卸载脚本（由安装程序写入安装目录）
# 用法：双击「卸载电脑智评.bat」，或在“应用和功能”里选择卸载
# 静默用法：powershell -NoProfile -ExecutionPolicy Bypass -File uninstall.ps1 -Silent [-KeepData]
#
# 安全边界（重要）：
#   只有在「HKCU 卸载登记项的 InstallLocation == 本脚本所在目录」时，才允许删除
#   卸载登记项、桌面/开始菜单快捷方式和 %APPDATA%\pc_config_helper 用户数据。
#   否则（例如把安装包装到临时目录做验收、或机器上有另一份正常安装）只删本目录。
#   这样一次静默卸载不会连带清掉别处那份安装的登记项与用户数据。
param(
  [switch]$Silent,
  [switch]$KeepData
)
$ErrorActionPreference = 'SilentlyContinue'
Add-Type -AssemblyName System.Windows.Forms | Out-Null

$InstallDir = (Split-Path -Parent $MyInvocation.MyCommand.Path).TrimEnd('\')
$AppName    = '电脑智评'
$DataDir    = Join-Path $env:APPDATA 'pc_config_helper'
$RegKey     = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\PCInsight'

# 本目录是否为「当前登记的那一份安装」
$registeredDir = ''
if (Test-Path -LiteralPath $RegKey) {
  $registeredDir = [string](Get-ItemProperty -LiteralPath $RegKey -Name 'InstallLocation').InstallLocation
}
$registeredDir = $registeredDir.TrimEnd('\')
$isOwner = ($registeredDir -ne '') -and ($registeredDir -ieq $InstallDir)

if ($isOwner) {
  if ($Silent) {
    $DropData = -not $KeepData
  } else {
    $ans = [System.Windows.Forms.MessageBox]::Show(
      "确定要卸载 $AppName 吗？`n`n选择「是」：卸载并同时删除本机数据（外设库、硬件库）`n选择「否」：只卸载程序，保留数据以便以后重装`n选择「取消」：放弃卸载",
      "$AppName 卸载", 'YesNoCancel', 'Question')
    if ($ans -eq 'Cancel') { exit 0 }
    $DropData = ($ans -eq 'Yes')
  }
} else {
  # 不是登记的那一份：保留登记项、快捷方式与用户数据，避免误伤另一处正常安装
  $DropData = $false
  if (-not $Silent) {
    $msg = "这个目录不是系统里登记的安装（登记位置：{0}）。`n`n将只删除本目录的程序文件，不删除本机数据和「应用和功能」里的登记项。" -f $(if ($registeredDir) { $registeredDir } else { '无' })
    [System.Windows.Forms.MessageBox]::Show($msg, "$AppName 卸载", 'OK', 'Information') | Out-Null
  }
}

# 关闭正在运行的实例（只关本目录起的）
Get-Process -Name 'PCInsight' -ErrorAction SilentlyContinue |
  Where-Object { $_.Path -and ($_.Path.TrimEnd('\') -ieq (Join-Path $InstallDir 'PCInsight.exe')) } |
  Stop-Process -Force
Start-Sleep -Milliseconds 600

if ($isOwner) {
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

if (-not $isOwner) {
  $tail = '本目录不是登记的那一份安装：只删了本目录的程序文件，本机数据与「应用和功能」登记项均保留。'
} elseif ($DropData) {
  $tail = '程序与本机数据均已删除。'
} else {
  $tail = '程序已删除，本机数据仍保留在 %APPDATA%\pc_config_helper。'
}

if ($Silent) {
  Write-Output ("uninstall ok; owner={0}; data_removed={1}; dir_removed={2}" -f $isOwner, $DropData, $ok)
} else {
  [System.Windows.Forms.MessageBox]::Show("$AppName 卸载完成。`n`n$tail", "$AppName 卸载", 'OK', 'Information') | Out-Null
}
