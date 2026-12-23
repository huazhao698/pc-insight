# v2.6.14 安装包构建脚本
# 前置：先运行 build.ps1 生成 release\v2.6.14\PCInsight.exe
# 产物：release\v2.6.14\PCInsight-Setup.exe（单文件安装程序，内含主程序与卸载组件）
param(
  [string]$Python = "",
  [string]$Tag = "v2.6.14"
)

$ErrorActionPreference = 'Stop'

# 未显式指定时自动查找 Python（避免把开发机的绝对路径写进仓库）
if (-not $Python) {
  $cands = @()
  $cmd = Get-Command python.exe -ErrorAction SilentlyContinue
  if ($cmd) { $cands += $cmd.Source }
  $cands += (Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe")
  $cands += "C:\Python312\python.exe"
  $found = @($cands | Where-Object { $_ -and (Test-Path -LiteralPath $_) })
  # 优先挑自带 tcl/tk 的解释器：PyInstaller 打包 tkinter 需要，缺 tcl 的便携版会在这里炸
  $withTk = @($found | Where-Object { Test-Path -LiteralPath (Join-Path (Split-Path -Parent $_) "tcl\tk8.6") })
  if ($withTk.Count -gt 0) { $Python = $withTk[0] } elseif ($found.Count -gt 0) { $Python = $found[0] }
}
if (-not $Python) { throw "未找到 python.exe，请用 -Python 指定路径" }
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $root) { $root = (Get-Location).Path }
Set-Location $root

$appExe = Join-Path $root "release\$Tag\PCInsight.exe"
if (-not (Test-Path -LiteralPath $appExe)) { throw "缺少主程序，请先运行 build.ps1：$appExe" }

$pyDir = Split-Path -Parent $Python
$env:TCL_LIBRARY = Join-Path $pyDir "tcl\tcl8.6"
$env:TK_LIBRARY  = Join-Path $pyDir "tcl\tk8.6"

# 负载：主程序 + 许可证 + 安装说明 + 卸载脚本（均已就位，主程序按构建结果覆盖）
Copy-Item -LiteralPath $appExe -Destination (Join-Path $root 'installer\payload\PCInsight.exe') -Force
if (-not (Test-Path -LiteralPath (Join-Path $root 'installer\payload\LICENSE.txt'))) {
  Copy-Item -LiteralPath (Join-Path $root 'LICENSE') -Destination (Join-Path $root 'installer\payload\LICENSE.txt')
}

$work = Join-Path $root "build\setup-$Tag"
$dist = Join-Path $root "release\$Tag"
if (Test-Path -LiteralPath $work) { Remove-Item -LiteralPath $work -Recurse -Force }

# 卸载脚本必须带 UTF-8 BOM，否则 Windows PowerShell 5.1 会把中文读成乱码并解析失败
$unPs = Join-Path $root 'installer\payload\uninstall.ps1'
$bytes = [IO.File]::ReadAllBytes($unPs)
if (-not ($bytes.Length -ge 3 -and $bytes[0] -eq 0xEF -and $bytes[1] -eq 0xBB -and $bytes[2] -eq 0xBF)) {
  $text = [IO.File]::ReadAllText($unPs, (New-Object Text.UTF8Encoding($false)))
  [IO.File]::WriteAllText($unPs, $text, (New-Object Text.UTF8Encoding($true)))
}

$piArgs = @("-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--windowed",
            "--name", "PCInsight-Setup",
            "--version-file", (Join-Path $root "assets\version_info_setup.txt"),
            "--add-data", ((Join-Path $root "installer\payload") + ";payload"),
            "--distpath", $dist, "--workpath", $work, "--specpath", $work)
$icon = Join-Path $root "assets\app.ico"
if (Test-Path -LiteralPath $icon) { $piArgs += @("--icon", $icon) }
$piArgs += (Join-Path $root "installer\installer.py")
& $Python @piArgs
if ($LASTEXITCODE -ne 0) { throw "安装包构建失败: $LASTEXITCODE" }

$setup = Join-Path $dist "PCInsight-Setup.exe"
$item = Get-Item -LiteralPath $setup
$hash = (Get-FileHash -LiteralPath $setup -Algorithm SHA256).Hash.ToUpper()
Write-Host "SETUP=$($item.FullName)"
Write-Host "SETUP_SIZE=$($item.Length)"
Write-Host "SETUP_SHA256=$hash"
