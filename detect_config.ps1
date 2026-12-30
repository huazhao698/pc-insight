# ============================================================
#  电脑配置检测脚本 (detect_config.ps1) —— 唯一权威检测实现
#  一键检测当前硬件配置，输出到 data/config.json
#  用法: powershell -ExecutionPolicy Bypass -File detect_config.ps1
#        powershell -File detect_config.ps1 -OutFile "C:\path\config.json"
#        powershell -File detect_config.ps1 -Base64   # 输出 Base64(JSON)，供 GUI 调用，不写文件
#  字段契约见 tests/test_release.py::test_detect_contract_live
# ============================================================
param([string]$OutFile = "", [switch]$Base64)

$ErrorActionPreference = 'SilentlyContinue'

# 结果对象
$out = [ordered]@{}

# --- 操作系统 ---
$os = Get-CimInstance Win32_OperatingSystem
$out['os'] = [ordered]@{
  name   = $os.Caption
  version = $os.Version
  build  = $os.BuildNumber
  arch   = $os.OSArchitecture
}

# --- CPU ---
$cpu = Get-CimInstance Win32_Processor
$out['cpu'] = [ordered]@{
  name     = ($cpu.Name).Trim()
  cores    = $cpu.NumberOfCores
  threads  = $cpu.NumberOfLogicalProcessors
  base_ghz = [math]::Round($cpu.MaxClockSpeed / 1000, 2)
  socket   = $cpu.SocketDesignation
}

# --- 主板 + BIOS ---
$mb   = Get-CimInstance Win32_BaseBoard
$bios = Get-CimInstance Win32_BIOS
$out['motherboard'] = [ordered]@{
  manufacturer = $mb.Manufacturer
  product      = $mb.Product
  bios         = $bios.SMBIOSBIOSVersion
}

# --- 内存 ---
$rams = Get-CimInstance Win32_PhysicalMemory
$ramList = @()
foreach ($r in $rams) {
  $ramList += [ordered]@{
    capacity_gb    = [int]($r.Capacity / 1GB)
    speed_mhz      = $r.Speed
    configured_mhz = $r.ConfiguredClockSpeed
    memory_type    = $r.SMBIOSMemoryType
    part_number    = ($r.PartNumber).Trim()
    manufacturer   = $r.Manufacturer
    slot           = $r.DeviceLocator
  }
}
$out['ram'] = [ordered]@{
  sticks   = $ramList
  total_gb = [int]((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
}

# --- NVIDIA: nvidia-smi 精确数据 ---
$nvData = $null
$nvsmiPath = $null
$cmd = Get-Command nvidia-smi -ErrorAction SilentlyContinue
if ($cmd) { $nvsmiPath = $cmd.Source }
if (-not $nvsmiPath) {
  $cand = Join-Path $env:SystemRoot 'System32\nvidia-smi.exe'
  if (Test-Path $cand) { $nvsmiPath = $cand }
}
if ($nvsmiPath) {
  $line = (& $nvsmiPath --query-gpu=name,memory.total,driver_version,temperature.gpu,power.limit --format=csv,noheader,nounits 2>$null | Select-Object -First 1)
  $parts = $line -split ','
  if ($parts.Count -ge 5) {
    $nvData = [ordered]@{
      name    = $parts[0].Trim()
      vram_mb = [int]($parts[1].Trim())
      driver  = $parts[2].Trim()
      temp_c  = [int]($parts[3].Trim())
      power_w = [double]($parts[4].Trim())
    }
  }
}

# --- 注册表显存兜底 ---
$regGpus = @()
$baseKey = 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}'
Get-ChildItem $baseKey -ErrorAction SilentlyContinue | Where-Object { $_.PSChildName -match '^\d{4}$' } | ForEach-Object {
  $p = Get-ItemProperty $_.PSPath
  if ($p.DriverDesc) {
    $vram = $null
    $q = $p.'HardwareInformation.qMemorySize'
    if ($q) { $vram = [int64]$q }
    if (-not $vram -and $p.qMemorySize) { $vram = [int64]$p.qMemorySize }
    $regGpus += [ordered]@{ desc = $p.DriverDesc; vram_bytes = $vram }
  }
}

# --- 显卡 ---
$gpus = Get-CimInstance Win32_VideoController
$gpuList = @()
foreach ($g in $gpus) {
  $gname = $g.Name
  $vram = $null
  $temp = $null
  $power = $null
  # 驱动版本：nvidia-smi 给的是官网公开版本（如 581.15），WMI 给的是内部版本（31.0.15.xxxx），优先公开版本
  $drv = $g.DriverVersion
  $drvSrc = 'WMI'
  $ddate = ''
  try {
    if ($g.DriverDate) { $ddate = ([datetime]$g.DriverDate).ToString('yyyy-MM-dd') }
  } catch {}
  if ($nvData -and $gname -like '*NVIDIA*') {
    $vram = [int64]$nvData.vram_mb * 1048576
    $temp = $nvData.temp_c
    $power = $nvData.power_w
    if ($nvData.driver) { $drv = $nvData.driver; $drvSrc = 'nvidia-smi' }
  }
  if (-not $vram) {
    foreach ($rg in $regGpus) {
      if ($gname -like ('*' + $rg.desc + '*') -or $rg.desc -like ('*' + $gname + '*')) {
        if ($rg.vram_bytes) { $vram = $rg.vram_bytes }
        break
      }
    }
  }
  # Win32_VideoController.AdapterRAM 是 32 位字段：4GB 及以上的卡会饱和成 4095/4096MB，
  # 和真实的 4GB 卡在数值上无法区分。这种情况宁可留空（界面显示“—”），
  # 也不要把 8GB/16GB 卡写成 4GB；NVIDIA 走 nvidia-smi、多数驱动走注册表 qwMemorySize 都不会走到这里。
  if (-not $vram -and $g.AdapterRAM -and [int64]$g.AdapterRAM -lt 4293918720) {
    $vram = [int64]$g.AdapterRAM
  }
  $curRes = $null
  $curHz  = $null
  if ($g.CurrentHorizontalResolution -and $g.CurrentVerticalResolution) {
    $curRes = "$($g.CurrentHorizontalResolution)x$($g.CurrentVerticalResolution)"
  }
  if ($g.CurrentRefreshRate) { $curHz = [int]$g.CurrentRefreshRate }
  $gpuList += [ordered]@{
    name          = $gname
    driver        = $drv
    driver_date   = $ddate
    driver_source = $drvSrc
    vram_bytes    = $vram
    resolution    = $g.VideoModeDescription
    current_resolution = $curRes
    current_refresh_hz = $curHz
    temp_c        = $temp
    power_w       = $power
  }
}
$out['gpu'] = $gpuList

# --- 显示器（EDID / WMI：厂商代码 + 型号 + 物理尺寸 + 首选分辨率；读不到就留空，不猜） ---
$monList = @()
try {
  $miList = @(Get-CimInstance -Namespace 'root/wmi' -ClassName WmiMonitorID -ErrorAction Stop)
  $basicMap = @{}
  try {
    foreach ($b in @(Get-CimInstance -Namespace 'root/wmi' -ClassName WmiMonitorBasicDisplayParams -ErrorAction Stop)) {
      $basicMap[[string]$b.InstanceName] = $b
    }
  } catch {}
  $prefMap = @{}
  try {
    foreach ($ms in @(Get-CimInstance -Namespace 'root/wmi' -ClassName WmiMonitorListedSupportedSourceModes -ErrorAction Stop)) {
      $list = @($ms.MonitorSourceModes)
      $idx = -1
      try { $idx = [int]$ms.PreferredMonitorSourceModeIndex } catch {}
      if ($list.Count -gt 0 -and $idx -ge 0 -and $idx -lt $list.Count) {
        $prefMap[[string]$ms.InstanceName] = "$($list[$idx].HorizontalActivePixels)x$($list[$idx].VerticalActivePixels)"
      }
    }
  } catch {}
  foreach ($m in $miList) {
    $mf = ''
    $nm = ''
    try { $mf = -join @($m.ManufacturerName | Where-Object { $_ -gt 0 } | ForEach-Object { [char]$_ }) } catch {}
    try { $nm = -join @($m.UserFriendlyName | Where-Object { $_ -gt 0 } | ForEach-Object { [char]$_ }) } catch {}
    $inst = [string]$m.InstanceName
    $wcm = $null
    $hcm = $null
    if ($basicMap.ContainsKey($inst)) {
      $b = $basicMap[$inst]
      if ($b.MaxHorizontalImageSize) { $wcm = [double]$b.MaxHorizontalImageSize }
      if ($b.MaxVerticalImageSize) { $hcm = [double]$b.MaxVerticalImageSize }
    }
    $inch = $null
    if ($wcm -and $hcm) {
      $diag = [math]::Sqrt(($wcm * $wcm) + ($hcm * $hcm))
      if ($diag -gt 0) { $inch = [math]::Round($diag / 2.54, 1) }
    }
    $monList += [ordered]@{
      name              = ($nm).Trim()
      vendor_code       = ($mf).Trim()
      width_cm          = $wcm
      height_cm         = $hcm
      size_inch         = $inch
      preferred_res     = $prefMap[$inst]
      instance          = $inst
    }
  }
} catch {}
$out['monitors'] = $monList

# --- 物理网卡（不含蓝牙/虚拟网卡；含未连接的无线网卡，便于自动填入「我的外设」） ---
$adapterList = @()
try {
  $netPhys = @(Get-CimInstance Win32_NetworkAdapter -Filter 'PhysicalAdapter=True' -ErrorAction Stop)
  foreach ($n in $netPhys) {
    $nm = [string]$n.ProductName
    if (-not $nm) { $nm = [string]$n.Name }
    if (-not $nm) { continue }
    $low = $nm.ToLower()
    if ($low -like '*bluetooth*' -or $low -like '*virtual*' -or $low -like '*hyper-v*' -or
        $low -like '*vmware*' -or $low -like '*virtualbox*' -or $low -like '*tap-windows*' -or
        $low -like '*loopback*' -or $low -like '*wan miniport*') { continue }
    $adapterList += [ordered]@{
      name      = $nm
      conn      = [string]$n.NetConnectionID
      connected = ([int]$n.NetConnectionStatus -eq 2)
    }
  }
} catch {}
$out['adapters'] = $adapterList

# --- 硬盘 (含总线/介质/健康度) ---
# 用 CIM 的 MSFT_PhysicalDisk 取代 Get-PhysicalDisk：后者要加载 Storage 模块，首次约 0.9s
$phys = Get-CimInstance -Namespace 'root/Microsoft/Windows/Storage' -ClassName MSFT_PhysicalDisk -ErrorAction SilentlyContinue
$BusMap    = @{0='Unknown';1='SCSI';2='ATAPI';3='ATA';4='1394';5='SSA';6='Fibre Channel';7='USB';8='RAID';9='iSCSI';10='SAS';11='SATA';12='SD';13='MMC';14='Virtual';15='File Backed Virtual';16='Storage Spaces';17='NVMe';18='SCM'}
$MediaMap  = @{0='Unspecified';3='HDD';4='SSD';5='SCM'}
$HealthMap = @{0='Healthy';1='Warning';2='Unhealthy';5='Unknown'}
# 注意：Storage 命名空间的 OperationalStatus 枚举与通用 CIM 不同，2 才是 OK
$OpNameMap = @{0='Unknown';1='Other';2='OK';3='Degraded';4='Stressed';5='Predicting Failure';6='Error';7='Non-Recoverable Error';8='Starting';9='Stopping';10='Empty';11='In Service'}
$disks = Get-CimInstance Win32_DiskDrive
$diskList = @()
foreach ($d in $disks) {
  $pd = $null
  if ($phys) {
    foreach ($x in $phys) {
      if ([int64]$x.Size -eq [int64]$d.Size) { $pd = $x; break }
    }
    if (-not $pd) {
      $first = ($d.Model -split ' ')[0]
      foreach ($x in $phys) {
        if ($x.FriendlyName -like ("*" + $first + "*")) { $pd = $x; break }
      }
    }
  }
  $bus = $null
  $mtype = $null
  $health = '未知'
  $opstat = $null
  if ($pd) {
    if ($null -ne $pd.BusType -and $BusMap.ContainsKey([int]$pd.BusType)) { $bus = $BusMap[[int]$pd.BusType] }
    if ($null -ne $pd.MediaType -and $MediaMap.ContainsKey([int]$pd.MediaType)) { $mtype = $MediaMap[[int]$pd.MediaType] }
    if ($null -ne $pd.HealthStatus -and $HealthMap.ContainsKey([int]$pd.HealthStatus)) { $health = $HealthMap[[int]$pd.HealthStatus] }
    $firstOp = @($pd.OperationalStatus) | Select-Object -First 1
    if ($null -ne $firstOp -and $OpNameMap.ContainsKey([int]$firstOp)) { $opstat = $OpNameMap[[int]$firstOp] }
  }
  $diskList += [ordered]@{
    model      = $d.Model
    media      = $d.MediaType
    size_bytes = $d.Size
    bus_type   = $bus
    media_type = $mtype
    health     = $health
    op_status  = $opstat
  }
}
$out['disks'] = $diskList

# --- 分区 ---
# Win32_LogicalDisk（CIM）取代 Get-Volume：后者首次约 0.95s，且会连网络盘一起枚举
$vols = Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | Sort-Object DeviceID
$volList = @()
foreach ($v in $vols) {
  $volList += [ordered]@{
    drive   = ($v.DeviceID -replace ':', '')
    label   = $v.VolumeName
    fs      = $v.FileSystem
    size_gb = [math]::Round($v.Size / 1GB, 1)
    free_gb = [math]::Round($v.FreeSpace / 1GB, 1)
  }
}
$out['partitions'] = $volList

# --- 网络 ---
# Win32_NetworkAdapter（CIM）取代 Get-NetAdapter：后者首次约 0.75s，需加载 NetAdapter 模块
$net = Get-CimInstance Win32_NetworkAdapter -Filter 'NetConnectionStatus = 2' | Select-Object -First 5
$netList = @()
foreach ($n in $net) {
  $name = if ($n.NetConnectionID) { $n.NetConnectionID } else { $n.Name }
  $netList += ($name + ' (' + $n.ProductName + ')')
}
$out['network'] = $netList

# --- 温度 ---
$tempInfo = @{}
try {
  $tz = Get-CimInstance -Namespace "root/wmi" -ClassName "MSAcpi_ThermalZoneTemperature" -ErrorAction Stop
  if ($tz) {
    $celsius = [math]::Round(($tz[0].CurrentTemperature / 10) - 273.15, 1)
    $tempInfo['board_temp_c'] = $celsius
  }
} catch {}
if ($nvData) { $tempInfo['gpu_temp_c'] = $nvData.temp_c }
$out['temperature'] = $tempInfo

# --- 输出 JSON ---
$json = $out | ConvertTo-Json -Depth 8
if ($Base64) {
  # GUI 模式：只回传 Base64(JSON)，不落盘，避免污染 data/config.json
  [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($json))
  exit 0
}
if ($OutFile -ne "") {
  # 指定路径模式
  $jsonPath = $OutFile
  $dir = Split-Path $jsonPath
  if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir | Out-Null }
  [System.IO.File]::WriteAllText($jsonPath, $json, (New-Object System.Text.UTF8Encoding($false)))
  Write-Output "配置检测完成，已写入 $jsonPath"
} else {
  # 脚本模式: 输出到脚本旁 data/
  $dir = Join-Path $PSScriptRoot 'data'
  if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir | Out-Null }
  $jsonPath = Join-Path $dir 'config.json'
  [System.IO.File]::WriteAllText($jsonPath, $json, (New-Object System.Text.UTF8Encoding($false)))
  Write-Output "配置检测完成，已写入 data/config.json"
}
