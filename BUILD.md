# 构建与恢复说明（v3.0.0 安装版）

## 环境

| 项 | 值 |
|---|---|
| OS | Windows 10 22H2 19045 x64 及以上 |
| Python | 3.12（构建机为 3.12.10） |
| PyInstaller | 6.22.2 |
| Tcl/Tk | Python 自带的 `tcl\tcl8.6`、`tk8.6`，构建脚本自动设 `TCL_LIBRARY` / `TK_LIBRARY` |
| 运行时依赖 | 仅 Python 标准库（无第三方包）；v3 界面外壳复用系统已装的 Edge / Chrome |
| 构建依赖 | 见 `requirements.txt` |

`build.ps1` 默认 Python 路径为构建机上的安装位置，换机器时用 `-Python` 指定：

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1 -Python "C:\Python312\python.exe"
```

## 资源完整性

打包必须包含以下资源（缺一即功能降级，检测脚本缺失会直接导致检测失败）：

- `data/`：`prices.json`、`config.json`、`hardware.db`（或首次运行时由种子生成）、`tier_hardware.json`、`tier_prices.json`、`tier_sku_map.json`、`tier_spec_url_map.json`、`tier_vendor_spec_urls.json`、`tier_bench/`；`peripherals.json`、`host_notes.json` 可选（本机外设与备注，不存在时对应模块为空）
- `scripts/`：`build_report.py`、`core/`、`hardware_db/`、`tier/`、`updater.py`（在线更新）
- `assets/`：`app.ico`、`app_icon.png`、`version_info.txt`
- `detect_config.ps1`：**唯一权威检测脚本**，打包到 exe 根（`_MEIPASS/detect_config.ps1`）

**不打包的个人数据**：`data/config.json`（实机检测结果）、`data/peripherals.json`（自己填的外设）、`data/host_notes.json`（本机备注）。`build.ps1` 会先复制一份 `data/` 到 `build\<Tag>\data_stage` 并删掉这三个文件，再交给 PyInstaller，所以本机数据留在本地、不进发行包。

## 界面外壳与前端资源（v3 起）

- 打包入口是 `scripts/app_v3.py`：它先起本机回环服务（`scripts/webui/server.py`），再找系统浏览器开 `--app` 窗口；`--classic` 直接走 `scripts/app.py` 的 Tk 界面，`--version` / `--check-update` / `--update` / `--selftest` / `--collect-prices` 原样转交给 `app.main()`。
- 前端四个文件在 `scripts/webui/assets/`，构建时必须随包打进 `webui/assets`：`build.ps1` 里对应 `--add-data "scripts\webui\assets;webui\assets"`。运行时 `server.assets_dir()` 依次探测 `_MEIPASS/webui/assets`（打包）、`_MEIPASS/scripts/webui/assets`（旧的 add-data 布局）、源码目录。
- 动态导入模块必须显式列进 `--hidden-import`，否则打包后接口调用会 `ModuleNotFoundError`：`webui.server`、`webui.api`、`webui.shell`、`tier.data`、`build_report`、`perf_eval`、`hardware_db`、`plan_prices`、`bench_live`。
- 本地服务只监听 `127.0.0.1` 并随机取端口，`/api/*` 与 `/report/*` 校验一次性令牌；静态资源不含任何数据。修改前端后重新构建即可，不需要 Node / npm 工具链（`node --check scripts\webui\assets\app.js` 只用于开发时查语法）。
- 两个 `.ps1` 构建脚本必须保持 **UTF-8 带 BOM**：Windows PowerShell 5.1 按 GBK 解码无 BOM 的 UTF-8 文件，中文与引号会被打乱，`--add-data` 参数随之丢失。

## 构建命令

```powershell
# 1) 主程序
powershell -ExecutionPolicy Bypass -File .\build.ps1
# 产物：release\<Tag>\PCInsight.exe

# 2) 安装包（会先把主程序复制进 installer\payload）
powershell -ExecutionPolicy Bypass -File .\build_installer.ps1
# 产物：release\<Tag>\PCInsight-Setup.exe
```

参数：`-Tag`（默认 `v2.6.20`）决定输出目录，`-Name`（默认 `PCInsight`）决定主程序文件名。

两个构建脚本都必须保存为 **UTF-8 with BOM**：内含中文注释与中文提示，Windows PowerShell 5.1 会把无 BOM 的 UTF-8 当 ANSI（GBK）解码，字符串引号被吃掉后直接报 `The string is missing the terminator`。改用 `pwsh` 时不报错，但只要还有人用 5.1 就得带 BOM。

可重复性验证（输出到独立目录，不碰正式候选）：

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1 -Tag repro-check
```

脚本内部全部使用**绝对路径**传给 `--add-data`；手工拆分命令时同样要用绝对路径，否则 PyInstaller 会按 `--specpath` 解析相对路径并报 "Unable to find ..."。

## 版本资源

`assets/version_info.txt`：FileVersion / ProductVersion = `2.6.20.0`，ProductName = `电脑智评 PCInsight`，FileDescription = `电脑智评 PCInsight V2.6.20（内部治理：清理未用代码与已合并开发分支）`，OriginalFilename = `PCInsight.exe`。
构建后可用 `(Get-Item .\release\v2.6.20\PCInsight.exe).VersionInfo` 核对。该文件保持无 BOM（PyInstaller 按 UTF-8 解析，加了 BOM 反而可能污染首行）。

## 安装包结构

- `installer/installer.py`：安装界面与安装逻辑，支持 `--silent --dir "<路径>"`、`--no-desktop`、`--no-menu`。
- `installer/payload/`：主程序、`uninstall.ps1`、`LICENSE.txt`、`README-安装说明.txt`，全部内嵌进 `PCInsight-Setup.exe`。
- 安装写入：程序目录、桌面/开始菜单快捷方式（可选）、`HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\PCInsight`。
- `uninstall.ps1` **必须保存为 UTF-8 with BOM**，否则 Windows PowerShell 5.1 读取中文会乱码并解析失败；`build_installer.ps1` 会自动补 BOM。
- 安装时现场生成 `uninstall_launcher.vbs`（wscript 启动器，纯 ASCII）：它取自身所在目录，用 `WScript.Shell.Run ... ,0,False` 把 `-File uninstall.ps1` 交给隐藏窗口的 powershell，并把收到的参数（如 `-Silent -KeepData`）原样转发。这样从「应用和功能」或开始菜单卸载时不会建控制台，连一闪的黑框都没有。
- 注册表同时写 `UninstallString`（`wscript.exe "<dir>\uninstall_launcher.vbs"`，交互确认）与 `QuietUninstallString`（末尾带 `-Silent`）。只写 `powershell -WindowStyle Hidden` 时，实测仍会有一个 `ConsoleWindowClass` 短暂可见，故改用 wscript 宿主。
- `卸载电脑智评.bat` 保留为手动兜底，双击时仍会短暂出现控制台（cmd 自身窗口），属已知边界。

静默安装与卸载自检：

```powershell
Start-Process -Wait .\release\v2.6.20\PCInsight-Setup.exe -ArgumentList '--silent','--dir','D:\PCInsight','--no-launch'
wscript "D:\PCInsight\uninstall_launcher.vbs" -Silent -KeepData
```

注意：用 `Start-Process -Wait` 才能拿到安装结果；直接 `& $setup --silent` 会立刻返回，读到的是尚未完成的中间状态。

## 验证

```powershell
python -m pytest -q              # 全量 676 passed + 20 subtests
python tests\run_evidence.py     # 矩阵 + tests\evidence\*.html
python scripts\refresh_prices.py --stale
```

界面外观自检（开发态直接起脚本，覆盖深浅两套主题）：

```powershell
python scripts\app.py            # 顶栏「切换到深色 / 切换到浅色」，或 Ctrl+T
```

判定要点：换主题后整窗底色、表头、选中行一起变；表格与文本框边缘不得出现系统白底滚动条（滚动条已改自绘 `SlimScroll`）；天梯表头 `名次 / 型号 / 核心 / 加速频率 / CPU Mark / 参考价 / 收藏` 不被裁字。

## 杀软误报

PyInstaller onefile 未签名 exe 常见误报：

- 不要二次加壳/改壳；保留构建目录与哈希记录，便于申诉。
- 分发时附 SHA256 与构建命令；企业环境可加白名单。
- 若被拦截，先核对哈希是否为本次构建产物，再决定放行。

## 推送到 GitHub（本机走 SSH）

本机到 `github.com:443` 的 HTTPS 连接会被重置，`api.github.com` 正常，因此推送统一走 SSH 22 端口：

```powershell
$env:GIT_SSH_COMMAND='ssh -i "$HOME/.ssh/id_ed25519" -o BatchMode=yes'
git push -u origin main
```

- 远端：`git@github.com:huazhao698/pc-insight.git`
- 私钥必须**无口令**，否则批处理里 `BatchMode` 无法签名，只会看到 `Server accepts key` 后紧跟 `Permission denied (publickey)`。可用 `ssh-keygen -p -P '""' -N '' -f <私钥>` 原地去口令（密钥对不变，GitHub 上无需重新添加）。改写私钥前需先放开文件写权限，改完再 `icacls <私钥> /inheritance:r /grant:r "$env:USERNAME:(R)"` 收紧。

## 恢复

1. 用户数据：删除 `%APPDATA%\pc_config_helper\peripherals.json` 即回内置默认；删除 `%TEMP%\pc_config_helper_live.json` 即清实时缓存；删除 `%APPDATA%\pc_config_helper\settings.json` 即回默认浅色主题。
2. 程序回滚：卸载后用上一代安装包重装；或直接替换 `D:\PCInsight\PCInsight.exe`。上一代程序归档在本机备份目录（只保留最近一代），需要回滚时直接覆盖 `PCInsight.exe` 即可。
3. 证据重建：删除 `tests\evidence\` 后重跑 `python tests\run_evidence.py`。
