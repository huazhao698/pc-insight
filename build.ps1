# v3.2.4 构建脚本（含硬件天梯；安装版主程序，不覆盖 dist 与历史产物）
# 用法：powershell -ExecutionPolicy Bypass -File build.ps1
# 产物：release\v3.2.4\PCInsight.exe
param(
  [string]$Python = "",
  [string]$Tag = "v3.2.4",
  [string]$Name = "PCInsight"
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
Set-Location $root

if (-not (Test-Path -LiteralPath $Python)) { throw "Python 不存在: $Python" }
$ver = & $Python -c "import sys;print(sys.version.split()[0])"
$pyi = & $Python -m PyInstaller --version
Write-Host "Python=$ver PyInstaller=$pyi"

# Tcl/Tk 资源（PyInstaller 打包 tkinter 需要）
$pyDir = Split-Path -Parent $Python
$env:TCL_LIBRARY = Join-Path $pyDir "tcl\tcl8.6"
$env:TK_LIBRARY  = Join-Path $pyDir "tcl\tk8.6"
if (-not (Test-Path $env:TCL_LIBRARY)) { throw "缺少 TCL_LIBRARY: $env:TCL_LIBRARY" }
if (-not (Test-Path $env:TK_LIBRARY)) { throw "缺少 TK_LIBRARY: $env:TK_LIBRARY" }

# 清理范围仅限本次构建目录与本次产物，不触碰 dist / 旧 release
$dist = Join-Path $root "release\$Tag"
$work = Join-Path $root "build\$Tag"
if (Test-Path -LiteralPath $dist) { Remove-Item -LiteralPath $dist -Recurse -Force }
if (Test-Path -LiteralPath $work) { Remove-Item -LiteralPath $work -Recurse -Force }
New-Item -ItemType Directory -Path $dist -Force | Out-Null
New-Item -ItemType Directory -Path $work -Force | Out-Null

$iconArg = @()
$icon = Join-Path $root "assets\app.ico"
if (Test-Path -LiteralPath $icon) { $iconArg = @('--icon', $icon) } else { Write-Host "未找到 assets\app.ico，跳过图标（可自行放入后重新构建）" }

# 打包用数据目录：剔除本机私有数据（实机配置、外设清单、本机备注），
# 避免把开发者的机器信息打进可分发的 exe / 安装包
$dataStage = Join-Path $work "data_stage"
Copy-Item -LiteralPath (Join-Path $root "data") -Destination $dataStage -Recurse -Force
foreach ($skip in @("config.json", "peripherals.json", "host_notes.json", "config.local.json", "hardware.db.pre-import.bak", "hardware.db-wal", "hardware.db-shm")) {
  $p = Join-Path $dataStage $skip
  if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Force }
  Write-Host "打包时不包含: data\$skip（若存在）"
}

# 用数组传参：每个参数是独立字符串，避免 PowerShell 把 "源:目标" 二次拆分。
# --icon 必须排在 "-m PyInstaller" 之后、脚本路径之前，否则会被 python.exe 当成自己的参数。
$piArgs = @(
  "-m", "PyInstaller",
  "--noconfirm", "--clean",
  "--onefile", "--windowed",
  "--name", $Name,
  "--hidden-import", "collect_prices",
  "--hidden-import", "price_live",
  "--hidden-import", "spec_web",
  "--hidden-import", "price_hist",
  "--hidden-import", "periph_parse",
  "--hidden-import", "periph_eval",
  "--hidden-import", "webui.server",
  "--hidden-import", "webui.api",
  "--hidden-import", "webui.shell",
  "--hidden-import", "tier.data",
  "--hidden-import", "build_report",
  "--hidden-import", "perf_eval",
  "--hidden-import", "hardware_db",
  "--hidden-import", "plan_prices",
  "--hidden-import", "bench_live",
  "--version-file", (Join-Path $root "assets\version_info.txt"),
  "--distpath", $dist,
  "--workpath", $work,
  "--specpath", $work,
  "--add-data", ($dataStage + ";data"),
  "--add-data", ((Join-Path $root "scripts") + ";scripts"),
  "--add-data", ((Join-Path $root "assets") + ";assets"),
  "--add-data", ((Join-Path $root "scripts\webui\assets") + ";webui\assets"),
  "--add-data", ((Join-Path $root "detect_config.ps1") + ";.")
)
if ($iconArg.Count -gt 0) { $piArgs += $iconArg }
$piArgs += (Join-Path $root "scripts\app_v3.py")
& $Python @piArgs
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 构建失败: $LASTEXITCODE" }

$exe = Join-Path $dist "$Name.exe"
if (-not (Test-Path -LiteralPath $exe)) { throw "未生成 exe: $exe" }
$item = Get-Item -LiteralPath $exe
$hash = (Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash.ToUpper()
Write-Host "EXE=$($item.FullName)"
Write-Host "SIZE=$($item.Length)"
Write-Host "SHA256=$hash"
Write-Host "VERSION=$($item.VersionInfo.FileVersion) PRODUCT=$($item.VersionInfo.ProductName)"
