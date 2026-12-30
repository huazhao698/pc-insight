<div align="center">

# 电脑智评 PCInsight

**Windows 本机硬件检测 · 12 项配置评分 · 六类硬件天梯 · 实时行情 · 液态玻璃界面 · 离线 HTML 报告**

[![Release](https://img.shields.io/github/v/release/huazhao698/pc-insight?style=flat-square&label=release&color=2f81f7)](https://github.com/huazhao698/pc-insight/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/huazhao698/pc-insight/total?style=flat-square&label=downloads&color=2ea043)](https://github.com/huazhao698/pc-insight/releases)
[![exe downloads](https://img.shields.io/github/downloads/huazhao698/pc-insight/PCInsight.exe?style=flat-square&label=exe%20downloads&color=2ea043)](https://github.com/huazhao698/pc-insight/releases/latest)
[![tests](https://github.com/huazhao698/pc-insight/actions/workflows/tests.yml/badge.svg)](https://github.com/huazhao698/pc-insight/actions/workflows/tests.yml)
[![License](https://img.shields.io/badge/license-GPL--3.0-a371f7?style=flat-square&logo=gnu&logoColor=white)](LICENSE)

</div>

Windows 本机硬件检测与配置评测工具：一键读取 CPU / 显卡 / 内存 / 主板 / 硬盘 / 显示器，给出 12 项分项评分与升级建议，内置六类硬件天梯、9 类 117 项 DIY 行情（含电源 / 机箱 / 显示器）与价格快照，可导出完整 HTML 报告。全部在本机运行、不上传数据；淘宝 / 京东比价是可选的本地登录，凭据只留在本机。

> 版本 **v3.2.4** · 许可证 **GPL-3.0** · 平台 **Windows 10 / 11（x64）** · 运行时只用 Python 标准库

## 下载最新版

当前最新版 **v3.2.4**（第 38 次构建 · 2026-12-31：装机进度页重构为统计卡 + 状态筛选 + 搜索 + 目标对比 + 残值参考 + 复制摘要 + 导出 CSV + 弹窗改状态；实时行情扩到 9 类 117 项（新增机箱 / 显示器板块），全部新条目带 ZOL 详情页可回查；硬件数据库并入 ZOL 热门排行扩展到 2,494 条 / 9 类，分类计数、分页加载与详情补全，修复固态 / 机箱等分类空白与显示截断）。两个文件任选其一，都是同一个程序：

| 文件 | 适合谁 | 大小 | SHA256（前 16 位） | 下载 |
| --- | --- | --- | --- | --- |
| `PCInsight-Setup.exe` | 首次安装，带开始菜单与卸载项 | 23.4 MB | `F80375B9E33DC8EB` | **[下载安装包](https://github.com/huazhao698/pc-insight/releases/latest/download/PCInsight-Setup.exe)** |
| `PCInsight.exe` | 免安装，双击即用，可放任意目录 | 13.3 MB | `0F6ED570D6F6B62D` | **[下载单文件 exe](https://github.com/huazhao698/pc-insight/releases/latest/download/PCInsight.exe)** |

- 上面两个链接始终指向 **最新一次发布**，不必回来看版本号。
- 想核对完整哈希：[Releases 页面](https://github.com/huazhao698/pc-insight/releases) 当前版本附件下公布了 64 位 SHA256。
- 未做代码签名，首次运行 Windows SmartScreen 可能提示「未知发布者」，选择「更多信息 → 仍要运行」即可；源码在本仓库，可自行核对后从源码运行。
- 从旧版升级：装了 v2.6.9 及以上可直接用程序内「检查更新」原地升级（支持断点续传，慢网也能续着下完）；也可以直接覆盖安装新版。本机数据（缓存、登录态、价格历史）保留在 `%APPDATA%\pc_config_helper`，不会丢失。

## 目录

- [下载最新版](#下载最新版) · [项目数据](#项目数据)
- [功能](#功能) · [界面预览](#界面预览)
- [快速开始](#快速开始)：[安装](#安装) / [升级与卸载](#升级与卸载) / [源码运行](#源码运行) / [命令行与无人值守](#命令行与无人值守)
- [界面与交互](#界面与交互) · [评分口径](#评分口径)
- [价格与行情](#价格与行情)：速查在本文，完整规则见 [docs/price-semantics.md](docs/price-semantics.md)
- [HTML 报告](#html-报告)：章节契约见本文，模块拆分见 [docs/report-engine.md](docs/report-engine.md)
- [稳定性与容错](#稳定性与容错) · [数据文件](#数据文件) · [目录结构](#目录结构)
- [构建](#构建) · [测试](#测试) · [已知边界](#已知边界)
- [数据来源与免责](#数据来源与免责) · [隐私](#隐私) · [参与贡献](#参与贡献) · [许可证](#许可证)
- [文档索引](#文档索引) · [English](#english)

## 项目数据

| 指标 | 数值 | 说明 |
| --- | --- | --- |
| 发行版本 | v3.2.4（装机进度 / 行情扩容 / 硬件数据库升级 · 第 38 次构建 2026-12-31） | 单 EXE + 安装包，未做代码签名；下载入口见 [下载最新版](#下载最新版) |
| 代码规模 | 103 个 Python 文件 · 32,174 行 | `scripts/` 53 个 21,665 行 + `tests/` 49 个 10,139 行 + 安装器 370 行 |
| 测试 | 741 条用例 + 20 个子测试 · 40 个测试文件 | CI：Windows + Python 3.12，含干净克隆门禁 |
| 硬件天梯 | 6 类 2116 行 | CPU 509 / 显卡 513 / 主板 406 / 内存 289 / 电源 249 / 散热器 150 |
| 硬件数据库 | 2,494 条 · 9 类 | 处理器 571 / 显卡 580 / 主板 406 / 内存 339 / 固态 49 / 电源 299 / 散热器 150 / 机箱 50 / 显示器 50；天梯 2116 行 + ZOL 热门排行 344 条 + 本机基准库 |
| 实时行情 | 9 类 117 项 | 显卡 20 / CPU 25 / 内存 14 / 固态 15 / **电源 15** / 风冷 6 / **机箱 10** / **显示器 10** / 二手 2；106 项后台刷新目标（103 项带 ZOL 详情页），电商侧覆盖 115 项（二手两档走闲鱼口径，不抓电商） |
| 价格快照 | 609 条 | 2026-12-13 采集，页面明确标注「非实时」；展示时并入本机电商实时价与本机行情库（同日电商价优先） |
| 发行包 | 安装包 23.4 MB · 免安装 13.3 MB | 64 位 SHA256 随每个 Release 附件公布，下载后可比对 |
| 运行时依赖 | 0 | 仅 Python 标准库 + 系统自带 PowerShell；比价登录复用系统 Edge |
| 提交 | 82 次代码提交 + 文档回填（单作者） | 截至 2026-12-31；`main` 分支保护：必需 CI 检查通过 |

## 功能

| 页面 | 内容 |
| --- | --- |
| 概览与评测 | 一键检测，12 项分项评分与评语，最大短板、核心平均分，系统与驱动信息条（驱动版本、日期、显卡温度）；底部可保存/打开报告、复制配置与购物清单，以及打开本机数据目录（缓存、历史价、登录会话） |
| 实时行情 | 9 类 117 项 DIY 配件报价（显卡 20 / CPU 25 / 内存 14 / 固态 15 / 电源 15 / 风冷 6 / 机箱 10 / 显示器 10 / 二手 2），按平台/店铺给出出处与比价链接，抓取失败回退内置行情，缺价显示 `—`；可扫码登录淘宝 / 京东，用自己账号抓当日实时零售价，电商侧覆盖 115 项。新扩充条目均带 ZOL 参考报价与详情页链接（`live_url`），后台刷新目标与电商搜索词从行情库自动登记；没有历史样本时「历史最低/最高」显示 `—`，不编历史价。**「自定义行情」**可按型号名新增条目（GPU / CPU / 内存 / 固态 / 电源 / 散热器 / 其他）：先按 ZOL 详情页解析当日挂价，解析不到再允许填手动价并标注「用户手动录入」，支持逐条删除。支持按分类 / 只看有实时价 / 关键字筛选（右侧显示「筛选后 N / 全库 M，其中实时价 K」）、按价格升序 / 降序 / 名称排序（分类内排序，缺价排本类末尾）、导出当前筛选与排序结果为 CSV、查看该型号的本机历史价、双击行跳比价页或弹出报价口径详情 |
| 我的外设 | 外设不内置、不兜底：没有录入就是没有（`data/peripherals.sample.json` 只是模板，不会被注入）。系统能检测到的显示器（EDID 型号 / 尺寸 / 分辨率 / 当前刷新率）与物理网卡自动填入并标注「自动检测」，与手动录入项同型号去重；电源、散热器、机箱等检测不到的用页面表单录入（15 类部件 + 型号 + 规格摘要），写盘后立即参与评分。评分按规格推导（电源看额定功率/认证/模组并与整机功耗比对，散热器看解热功率并与 CPU 满载需求及机箱限高比对，显示器看分辨率/刷新率/面板，机箱看限高限长，网卡看速率/无线代际），规格不足显示「未评级」并写明缺什么；用户自评只作参考、不参与评分。**v3.2.3 联网补全规格**：卡片「⇄ 联网补全规格」或页头「⇄ 一键联网补全」按型号联网检索（ZOL 详情页 → 360 搜索 → 移动搜狗 / 移动百度兜底），弹窗逐字段展示证据原文、来源站点与链接、多源一致 / 单一来源标签及回填预览，点「采用并回填」才写盘并重新评级；未评级的手动外设启动时后台自动补全一次；型号没有可核对的字母数字编号（如「850W 金牌」）不猜测，找不到不改动现有规格 |
| 升级方案 | 按用途（纯游戏 / AI生图 / 生产力）与预算（3000 / 5000 / 8000 / 不设限）给出升级路径与整机推荐配置，可一键复制购物清单或导出 Markdown 方案；换 CPU 前先校验主板芯片组插槽（LGA1700 / LGA1200 / AM5 / AM4），插槽不一致只给「换平台套装」并标明估算项；右上方「联网刷新报价」只重抓方案涉及型号的 ZOL 详情页挂价（优先复用已验证详情页，品类泛称如「500G NVMe」只做品类价不比价），页顶显示价格基线、最近实时抓取与本次刷新时间 |
| 装机进度 | 顶部统计卡汇总总数 / 在用 / 待装 / 退役 / 备用与残值区间；状态筛选 chips + 关键字搜索；清单表逐行标色，手动外设可点「设置状态」或双击弹窗改状态并写盘（系统检测件只读并标明）；右侧给出目标配置对比（逐项达标情况）与残值参考；支持一键复制装机摘要、导出含残值段的 CSV |
| 硬件数据库 | 2,494 条 · 9 类（处理器 / 显卡 / 主板 / 内存 / 固态·硬盘 / 电源 / 散热器 / 机箱 / 显示器），并自本机基准库与硬件天梯；分类数量徽标、分页加载（每次 200 条 / 加载更多 / 显示全部）、型号搜索与分类筛选、点任意行看详情（规格、基准成绩、天梯名次或 ZOL 参考价与链接）、复制型号、导出 CSV |
| 硬件天梯 | CPU / 显卡 / 主板 / 内存 / 电源 / 散热器六类榜单，搜索、联动对比、我的收藏、目标价提醒；价格 / 基线 / 30天低三列紧跟型号，价格单元格自带性质标签；价格按「本机电商实时价 > 本机行情库 > 随包快照」合并，不是死数据。可导出当前榜单 CSV（型号列用全名不截断）、复制选中型号，双击行直接跳行情页按型号比价（带厂商前缀会自动按短名再匹配） |
| 性能评测 | CPU / GPU 分项目成绩与相对位置（样本数、超过比例、与最佳差距、可信度），规则型瓶颈分析逐条给出结论、依据、来源与可能误判；瓶颈项覆盖内存容量/通道/频率、磁盘类型、**磁盘健康度与分区剩余空间**、显存与分辨率等；右上「联网刷新基准」用 PassMark 公开汇总值刷新同一批样本型号（13 个，约 20 秒），页内标注基准库日期、在线刷新时间与失败清单；「复制结论」把摘要、完整度、分项、瓶颈与适用场景拼成文本；v3.2.0 新增「评测项目与标准」卡（CPU PassMark / 显卡 3DMark Time Spy、Steel Nomad 2K / 内存容量-频率-通道 / 硬盘顺序读写与余量 / 整机权重口径），本机无实测成绩时按公开榜单同款回填并标注来源 |
| 报告 | 一键生成离线可看的 HTML 评测报告，含雷达图、功耗与帧率预估、方案与行情出处 |

## 界面预览

八个页面共用一套版式，深浅两种主题。截图用仓库自带的示例配置（`tests/support.py` 的 `CONFIGS["D"]`：Ryzen 7 9800X3D + RTX 5070 Ti，虚构机型）渲染，不含任何人的真实机器数据。

概览与评测 —— 核心评分环、评测结论、分项明细与行情覆盖：

![概览与评测](docs/screenshots/overview.png)

实时行情（深色）—— 分类切换，现价 / 最低 / 最高、涨跌与价格性质逐行标注：

![实时行情](docs/screenshots/prices.png)

硬件天梯（深色）—— 六类榜单，名次、定位分与规格一览：

![硬件天梯](docs/screenshots/tier.png)

性能评测与硬件数据库 —— 硬件库按 9 类汇总、分页加载，点行查看规格、基准或天梯详情；评测页给出分项成绩、配对样本位置与场景适配：

![硬件数据库](docs/screenshots/database.png)

## 快速开始

### 安装

1. 用上节 [下载最新版](#下载最新版) 的安装包链接取 `PCInsight-Setup.exe`（发行页附 SHA256 可先核对；程序未做代码签名，首次运行可能被 SmartScreen 或安全软件提示）；
2. 选择安装位置，默认 `D:\PCInsight`（没有 D 盘时回退到 `%LOCALAPPDATA%\Programs\PCInsight`）；
3. 可选创建桌面 / 开始菜单快捷方式，装完可直接启动。

只想免安装试用，可直接下载 `PCInsight.exe` 单文件运行，不写注册表、不建快捷方式。

### 升级与卸载

**在线升级（推荐）**：顶栏「⇩ 检查更新」或 `Ctrl+U` → 查到新版后按钮变成「⇩ 更新到 vX」→ 再点一次确认 → 自动下载、校验、原地替换当前 exe，完成后可选择立即重启。启动 2.5 秒后还会静默检查一次，有新版才提示。

- 只从本仓库 Releases 的最新正式版取文件，不走第三方镜像；下载先落到 `%TEMP%\pcinsight_update` 的 `.part` 文件；
- **断点续传**：断线或超时后带 `Range` 只补剩下的字节，单条连接 25 秒没数据就换一条接着下（已下部分不丢）；仍未下完再交给系统 `curl.exe` 续传，慢网也能续着下完；
- **走系统代理**：默认使用 Windows「Internet 选项」里配置的代理（国内直连 github.com 常被重置）；连接失败会退避重试，仍不行用系统自带 `curl.exe` 兜底；
- **可选令牌**：设了 `PCINSIGHT_GH_TOKEN`（或 `GH_TOKEN` / `GITHUB_TOKEN`）就带上 `Authorization`，把 GitHub 接口额度从匿名 60 次/小时提到 5000 次/小时；令牌只从环境变量读，不写盘、不进配置；
- **哈希或大小不符直接丢弃临时文件，现有 exe 不动**；替换失败自动回滚，旧的 `PCInsight.exe.old` 下次启动自动清理；
- 需要程序目录可写（装在 `D:\PCInsight` 或任意非系统目录即可）；系统盘 `Program Files` 下无写权限时会明确提示改用安装包。

**覆盖安装**：也可以直接覆盖安装新版。程序目录会被更新，本机数据（`%APPDATA%\pc_config_helper` 里的硬件库、外设清单、设置、价格历史）原样保留。

**卸载**：开始菜单「电脑智评 PCInsight → 卸载」、安装目录下的 `卸载电脑智评.bat`，或 Windows 设置 → 应用。卸载时会询问是否一并删除本机数据（默认保留），全程不出现控制台窗口。

卸载只清理自己那一份：先比对注册表登记项的位置，一致才删快捷方式、登记项与 `%APPDATA%` 数据；机器上另有一份安装时，卸载其中一份不会动另一份。

```powershell
# 静默安装
PCInsight-Setup.exe --silent --dir "D:\PCInsight"

# 静默卸载（-KeepData 保留本机数据；不带它会连 %APPDATA%\pc_config_helper 一起删）
wscript "D:\PCInsight\uninstall_launcher.vbs" -Silent -KeepData
```

### 源码运行

```powershell
python -m pip install -r requirements.txt
python scripts\app_v3.py       # v3 界面：本机回环服务 + 系统 Edge / Chrome 应用窗口
python scripts\app_v3.py --classic   # 经典 Tk 界面（等同旧版 python scripts\app.py）
```

需要 Windows + Python 3.12（开发与打包基准为 3.12.10）。检测脚本 `detect_config.ps1` 依赖系统自带 PowerShell 与 WMI。

v3 的界面不是另起一套程序：`scripts/app_v3.py` 起一个**只监听 127.0.0.1** 的本地服务，再用系统已装的 Edge（或 Chrome）以 `--app` 方式开一个无地址栏的应用窗口去渲染。CSS 能力与浏览器一致，因此圆角、模糊、阴影都是真的；找不到浏览器时自动回退经典 Tk 界面，功能与数据完全一致。

首次启动会在 `%APPDATA%\pc_config_helper` 建库；没有随包数据库时，用 `scripts/hardware_db/seed_data.json`（17 款 CPU、17 款 GPU、10 组基准）作为种子，之后升级替换程序不会覆盖本机已增补的数据。

### 命令行与无人值守

```powershell
# 打包版：后台静默采价，无控制台、不弹黑框，可挂计划任务
PCInsight.exe --collect-prices --limit 20

# 检查更新 / 直接更新（可在计划任务里做「开机自动升级」）
PCInsight.exe --check-update --json D:\temp\update.json   # 0 已最新 / 3 有新版 / 1 检查失败
PCInsight.exe --update --yes --no-restart                # 下载并原地替换当前 exe，不自动重启
PCInsight.exe --version                                  # 打印版本号

# 开发态
python scripts\app.py --collect-prices --limit 20 --cat cpu
python scripts\app.py --selftest
python scripts\app_v3.py --classic        # 经典界面（v3 的 --version / --update / --selftest 与旧版一致）
```

`--windowed` 打包版没有控制台，退出码就是唯一可靠的结果通道：从 PowerShell 调用请用 `Start-Process -Wait -PassThru` 读 `ExitCode`，或加 `--json <文件>` 落盘。

无图形环境（缺少 tkinter）时自动退化为命令行模式：刷新行情 → 检测配置 → 生成报告并打印路径。

## 界面与交互

v3.2.0 起界面是 Chromium 渲染的**液态玻璃质感版**：左侧 8 页导航、玻璃卡片、药丸按钮、环形评分与浮层阴影。数据仍由本机 Python 后端算，前端只负责取字段与排版，不引入任何第三方运行时依赖。

- 生命周期：窗口在则服务在。外壳按窗口标题 + Chromium 窗口类枚举判定，窗口消失 5 秒才收摊；第二次双击复用已存活的服务，不会起第二个后端。Edge 159 的 compat-layer relaunch（原进程退出、新进程接管窗口）曾导致服务被误停、各页显示「读取失败」，v3.1.0 已修掉。
- 心跳与断线提示：前端每 20 秒打一次 `/api/ping`，连续失败弹「本地服务已断开」横幅并可一键重试；接口请求遇到网络类错误自动重试两次。
- 主题：深色（紫青极光）/ 浅色（雾蓝白）一键切换，选择记入本机 `localStorage`；也可用 `?theme=dark|light` 固定。
- 可读性（v3.1.1 重点）：卡片与英雄条不再用 `border-box` 白色渐变当描边——那层渐变会铺满整块卡面，浅色下把标题冲成白色、深色下留一道上亮下暗的灰带；现在改成真正的 1px 边框 + 只画「面」的背景。玻璃高光层垫到文字下方（`isolation` + `z-index:-1`），表头统一 11.5px 并加深，最小字号不再低于 11px，浅色 `--text2/--text3` 分别压到 `#3c4352` / `#4d5464`。
- 扫码登录回到网页面板：行情页右上「登录淘宝 / 登录京东」两个药丸，点开即弹出独立登录窗口，扫码完成后自动用同一浏览器抓当日价并并入行情；已登录的药丸转绿、悬停显示账号状态，再点一次是退出登录（只清本机会话，行情里已抓到价保留）。
- 空态与异常：缺基准成绩、缺外设、缺残值都写明原因与下一步，不再只摆一个「—」或空白格；接口异常统一显示「读取失败：<原因>」并带重试提示。
- 玻璃质感：卡片四段渐变 + 1px 渐变描边 + 顶部发丝线与左上渐变高光 + 三层柔影，底层是三色光斑、细网纹与一层噪点（磨砂感）；不依赖图片与 CDN，打包后照样离线可用。
- 图标：导航与机器速览用内联 SVG，不依赖系统字体是否收录几何符号，避免在缺字机器上渲染成空白方块。
- 顶栏药丸：行情状态（条数 / 快照日期）、一键检测、主题；右上「检查更新」走原更新器（断点续传、哈希校验、原地替换）。窄窗口下自动收紧间距，更新按钮收成图标，右缘不再被裁掉。
- 窗口尺寸：`_dpi_scale()` 先按监视器声明 DPI 感知，再取系统 DPI，把物理可用区域换算成 DIP 交给 Chromium 的 `--window-size / --window-position`；125% / 150% 缩放下窗口不会撑出屏幕，右侧「检查更新」与第 5 张统计卡不再被裁。窗口本身置了 `WS_THICKFRAME + WS_MAXIMIZEBOX`，四边可拖拽缩放、可最大化还原，顶栏两颗圆钮就是最小化 / 最大化（双击标题栏也可切换）。
- 页面动作：概览「重新检测 / 生成报告」，结论卡给出「下一步」升级方向；行情「刷新行情」并按分类切换；数据库与天梯支持关键字搜索与品牌筛选；性能评测给出分项成绩、配对样本位置与场景适配。
- 令牌限流提示：GitHub 接口未带令牌时按 IP 限流（60 次/小时）。检查更新遇到 403 会弹「填入 GitHub 令牌」浮层，说明去哪申请、存到哪（`%APPDATA%\pc_config_helper\settings.json` 或环境变量 `PCINSIGHT_GH_TOKEN` / `GH_TOKEN` / `GITHUB_TOKEN`），保存后立即生效、只写本机；`F1` 帮助里也能看到当前是否已配置（只显示掩码）。
- 表格对齐：天梯 / 数据库 / 行情等长表统一 `table-layout: fixed` + `colgroup` 列宽，数字列右对齐、状态列居中，表头与数据同列宽，窄窗口下不再错行。
- 快捷键：`F5` 刷行情 · `Ctrl+R` 出报告 · `Ctrl+1~8` 切页 · `Ctrl+U` 检查更新 · `F1` 帮助。
- 后台动作（检测、采价、更新）仍然隐藏运行（隐藏窗口 + `CREATE_NO_WINDOW`），只有界面本体可见。
- 服务只监听 `127.0.0.1`、端口随机；`/api/*` 与 `/report/*` 必须带一次性令牌（只在进程内存里），静态资源不带令牌也不含数据；关窗即退出服务、清理会话文件。
- 经典界面（`--classic`）保留：天梯收藏 / 联动对比 / 目标价提醒、外设逐条编辑、部分 CSV 导出这些 Tk 专有交互仍在那边，两套界面读同一份数据。

## 评分口径

12 个分项：操作系统、CPU、显卡、内存、主板、硬盘、温度、GPU 温度、电源、散热器、机箱、显示器。

- 评分来自型号档位与规格，不编造实测；型号未收录或规格不足时**不给分**（显示「未评级 / —」并写明原因），不用占位分。
- 操作系统按官方支持状态评分（Windows 11 主流支持中 / Windows 10 已结束官方支持），主板按芯片组档位与 CPU 插槽匹配评分，认不出就不评分。
- 电源、散热器、机箱检测不到就留空，可在「我的外设」补录后参与评分；显示器与网卡由系统检测自动填入（与手动项去重）；已退役 / 备用 / 吃灰按既有规则跳过评分，报告里仍保留记录。
- 外设粘贴导入：一行一个部件（同类型可用分号分隔），类型词必须是电源 / 散热 / 机箱 / 显示器 / 风扇；备注支持 `备注:xxx`、`说明:xxx`、`| xxx`。程序只按文本推断，不联网查型号，认不准就留给人工改；同类型同型号已存在的条目标「已存在」并默认不勾选。

## 价格与行情

五条规则（完整说明、边界与历史补采数据见 [docs/price-semantics.md](docs/price-semantics.md)）：

1. **天梯三列**：价格（本机最近采集，30 天内）/ 基线（近 90 天中位数，样本 < 3 显示 `—`）/ 30天低；超过 30 天标 `*` 并写「过期」，不参与基线与最低价。天梯价格不是写死的快照：启动时把本机电商实时价、本机行情库现价、本机采集历史并入内存索引，按「日期 → 同日时刻 → 价格性质 → 价低」挑一条，状态栏写明并入到哪一天。
2. **电商实时价是现价最高优先级**：点「登录淘宝 / 登录京东」会打开一个独立浏览器窗口，你自己扫码；登录后程序用你的账号把搜索页渲染出来读当日零售价（单线程、每条间隔 6–10 秒、遇验证码即停，只读搜索页，不下单 / 不加购 / 不评价 / 不聊天）。两站都有价时取较低一侧，两站明细都留在 `shop` 字段。
3. **现价按来源优先级取**：电商实时价 → ZOL 电商挂价 → ZOL 参考报价 → 内置基线。经销商挂单只当区间记录（`经销商 6,714–7,225（14 家）`），不当现价——那是批量价或无货挂单，机械取最低会系统性低估。
4. **另站对照只作对照**：同批条目并列太平洋电脑网的同类 SKU 报价（按必须词 / 容量词 / 排除词硬匹配），不替换现价、不参与排序与总价。
5. **性质只能来自结构化字段**：`参考` / `店铺` / `成交` / `待核` 与报告侧的 `媒体参考价` / `店铺挂牌价` / `成交记录价` / `待核实` / `性质未标注`，全部按 `verification_status` + `price_type` 判定，不按平台名、来源文字、采集时间或数值猜。缺价一律 `—`，汇总态 `总价待补`，估算价带「（估算）」。

## HTML 报告

章节顺序是报告的契约（测试逐项锁定）：

结论 → 开发者备注 → 快照对比 → 装机进度 → 目标总览 → 散热器 → 残值 → 当前配置评测 → 评分雷达图 → 最大短板 → 升级前后对比 → 功耗 → 帧率 → 推荐升级方案 → 整机推荐配置单 → 硬件行情速览 → 页脚说明

- 雷达图是生成时就画好的内联 SVG，不含 JavaScript，断网、内网、双击都能看；交互只有比价超链接。
- 二手残值按行情现价折价估算（5.5–7 折 / 5–6.5 折），带「估算」备注；没有行情就不出该行，不写死数字。
- 报告与天梯是两套数据集：实测可安全关联 0 条，报告不借用天梯的价格性质，也不合并两套价格。
- 模块怎么拆、依赖方向怎么定，见 [docs/report-engine.md](docs/report-engine.md)。

## 稳定性与容错

- **坏数据不拦启动**：`prices.json` / `peripherals.json` 截断或结构异常时退回空库并提示，窗口照常打开；各页面缺数据处显示 `—`，不编造。
- **线程不碰界面**：采价、检测在后台线程只产出结果，统一由主线程刷新界面。
- **退出干净**：关窗先停后台刷新、取消定时检测与气泡任务再销毁窗口，不出现 Tcl `invalid command name`。
- **采集写入更稳**：价格历史整批写入并对文件占用退避重试，多入口同时采集也不会写出半行 JSON。
- **报告离线可看**：不依赖 CDN 与脚本。
- **更新不动坏程序**：下载后先校验大小与 SHA256，任一不符就丢弃 `.part`、保留原 exe；替换阶段用「备份 → 换入 → 失败回滚」三步，中途断电最多留下一个 `.old` 备用文件，下次启动自动清理。

## 数据文件

| 文件 | 内容 |
| --- | --- |
| `data/prices.json` | 行情库：9 类 117 条，更新 `2026-12-31`（新增 75 条 ZOL 参考报价并补齐机箱 / 显示器板块，底价与详情页逐条回查）。每条带 `price_basis`（电商挂价 / ZOL 参考报价）、`zol_ref`、`dealer`（经销商区间）、`live_url`（可实时刷新的详情页），部分条目另带 `cross`（太平洋同类 SKU 对照价，只对照不定价）；新增条目无历史样本时 `low`/`high` 为空 |
| `data/hardware_extra.json` | ZOL 热门排行扩展硬件库 344 条（显卡 50 / CPU 45 / 内存 50 / 电源 50 / 固态 49 / 机箱 50 / 显示器 50），带名称、排名、参考价与详情链接，由 `scripts/build_zol_extra.py` 生成；运行时与天梯、基准库合并进「硬件数据库」 |
| `data/tier_hardware.json` | 六类榜单 2116 行，更新 `2026-10-11 12:04` |
| `data/tier_prices.json` | 天梯价格快照 609 条，`2026-12-13 21:30`（离线，非实时） |
| `data/tier_price_urls.json` | 可自动采集的 150 个型号与 ZOL 详情页地址（coverage 150/2116） |
| `data/tier_sku_map.json` / `tier_spec_url_map.json` / `tier_vendor_spec_urls.json` | 型号到电商 SKU、规格页与厂商规格页的对照 |
| `data/price_sources.json` | 118 组来源映射，决定媒体 / 店铺 / 成交 / 待核实 |
| `data/price_aliases.json` | 人工审核别名表（当前 0 条） |
| `data/report_price_bridge.json` | 报告价与天梯价的并列证据桥接表（当前 0 条） |
| `data/benchmarks_pcdev004.json` | 基准成绩定义与 Golden 样本 |
| `data/peripherals.sample.json` | 外设登记模板（本机实档不入库） |

## 目录结构

```
scripts/                主程序、检测、采价与报告入口
scripts/app_v3.py       v3 启动入口（Web 外壳；--classic 走经典界面）
scripts/webui/          Web 外壳：本地服务、JSON 接口、浏览器窗口；assets/ 是前端（HTML/CSS/JS）
scripts/core/           预算与价格聚合（plan_total / filter_plans / money）
scripts/hardware_db/    本机硬件库（schema、导入、查询、性能评测、种子数据）
scripts/tier/           硬件天梯（数据、价格来源与性质、界面）
scripts/report/         HTML 报告引擎（按职责拆分）
installer/              安装与卸载脚本（打包时内嵌主程序）
data/                   榜单、行情、价格快照、来源映射与基准样本
docs/                   价格口径、报告引擎、数据字典、基准定义与界面截图
tests/                  回归测试（pytest，38 个 test_*.py）
assets/                 图标与版本资源
.github/workflows/      CI：Windows + Python 3.12 跑 pytest，并检查工作区未被污染
detect_config.ps1       硬件检测脚本
build.ps1               主程序构建
build_installer.ps1     安装包构建
```

`data/peripherals.json`、`data/host_notes.json`、`data/hardware.db`、`data/config.json`、`output/` 属于本机数据，已列入 `.gitignore`，不入库也不随包分发。

## 构建

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1            # release\<版本>\PCInsight.exe
powershell -ExecutionPolicy Bypass -File build_installer.ps1   # release\<版本>\PCInsight-Setup.exe
```

v3 起打包入口是 `scripts/app_v3.py`，并把 `scripts/webui/assets` 作为 `webui/assets` 一起打进 exe；`webui` 的四个模块与 `tier.data` 等动态导入模块已写进 `--hidden-import`，改动前端后重新构建即可，不需要额外工具链。

详细参数、版本资源与回滚见 [BUILD.md](BUILD.md)；历史变更见 [CHANGELOG.md](CHANGELOG.md)；启动与常见问题见 [启动问题说明.md](启动问题说明.md)。

## 测试

```powershell
python -m pytest tests -q
```

当前基线：**704 passed / 20 subtests**（38 个测试文件，约 82 秒）。20 个 subtests 来自 `tests/test_universal.py` 的 `unittest` 子测试，单独计数，不并入 passed。测试覆盖缺价口径、价格性质门禁、桥接表、型号匹配、报告章节顺序、GUI 隔离读写，以及升级方案的插槽校验、在线基准/在线比价取数路径与磁盘健康度/剩余空间规则。

每次 push 与 PR 都会在 GitHub Actions（Windows + Python 3.12）上跑同一套用例（`.github/workflows/tests.yml`），并额外校验两件事：干净克隆里没有 `data/hardware.db` 与私有配置；跑完也不会在仓库里留下 `data/hardware.db`、不改动任何被跟踪文件。

## 已知边界

- 只支持 Windows；其他平台未适配。
- 电源、散热器、机箱的规格通常无法自动识别，需在「我的外设」补录（写清额定功率 / 解热功率 / 限高限长才能评分）；显示器与网卡会自动检测填入。模板见 `data/peripherals.sample.json`（仅模板，不参与运行）。v3.2.3 起手动外设可按型号联网补全规格，但公开站点未必收录每个型号；型号里没有可核对的字母数字编号（如只写「850W 金牌」「ATX 中塔」）时不猜测、不检索，请补全品牌与完整型号后再试。
- 天梯榜单与价格快照是随包数据，过期需重新采集；150/2116 的覆盖率是严格型号匹配的必然结果。
- 报告行情库 41 条目前都没有结构化性质字段，真实报告只会显示「性质未标注」；要出现真正的媒体 / 挂牌 / 成交标签，需要数据侧补字段或人工审核填桥接表。
- 天梯内存有 71 组同名不同规格，价格按型号名采集、无法归属到具体规格，价格列显示 `—`（详情里给出记录值与原因）；要精确到容量的价格只能看「实时行情」页。
- 部分「电商挂价」来自 ZOL 页面缓存，可能滞后于当天下单价；拿不准时对照「另站对照价」再决定。
- 电商实时价依赖你本机已登录的浏览器：登录态过期、页面改版、或站点弹验证码时，该站当场停止抓取并在行情页写明原因，已抓到的保留，其余条目继续用 ZOL 价，不伪造价格。
- 淘宝搜索页是前端渲染、价格随账号（会员价 / 地区 / 券）变化，所以同一型号两人看到的价可能不同；本程序只记录「你的账号此刻能看到的挂价」。
- v3 界面由系统 Chromium 浏览器渲染：本机没有 Edge / Chrome 时自动回退经典 Tk 界面；经典界面里系统原生标题栏与 ttk 控件（下拉框 / 输入框 / 表格内部）无法圆角，玻璃模糊也做不了，这是 Tk 的渲染边界。
- 天梯收藏 / 联动对比 / 目标价提醒、外设逐条编辑与部分 CSV 导出目前只在经典界面（`--classic`）里，Web 界面尚未迁移。
- 程序未做代码签名，首次运行可能被安全软件提示。

## 数据来源与免责

- 分项评分与评语来自本机读取的硬件 + 公开基准成绩（`data/benchmarks_pcdev004.json`；口径定义见 [docs/pcdev004_benchmark_definitions.md](docs/pcdev004_benchmark_definitions.md)），不是厂商宣传值，也不含付费数据。
- 天梯规格来自厂商公开文档；价格快照来自 ZOL 产品库与公开媒体参考价，来源对记录在 `data/price_sources.json`，采集日期写在 `data/tier_prices.json` 的 `updatedAt`。
- 价格是**参考价，不是实时成交价**，也不构成购买建议；下单前以商家页面为准。
- 升级方案的整机推荐价由单价求和得到，各配件单价可能来自不同日期，只用于估算。
- 报告里的帧率、功耗是经验模型预估，标了「预估」的都不是实测值。
- 覆盖率是刻意保守的：2116 行榜单里只有 150 行能严格匹配到可采集型号，其余价格显示 `—`；宁可缺价，也不按相似型号猜价。

## 隐私

- 硬件信息只在本机读取，检测结果、外设登记、窗口位置写入 `%APPDATA%\pc_config_helper`，不上传。
- 联网仅用于公开行情、价格、基准与规格检索页面查询。默认不登录任何账号；只有你主动点「登录淘宝 / 登录京东」时，才会用系统 Edge 打开一个**独立 profile**（`%APPDATA%\pc_config_helper\browser\<站点>`）让你自己扫码，凭据存在该 profile 里，不上传、不进仓库、不进发行包。
- 行情缓存（ZOL 实时价、电商实时价）也写在 `%APPDATA%\pc_config_helper`，不在 `%TEMP%`：磁盘清理不会把你刚抓的行情清成基线价。
- 本程序只额外记一份「登录状态快照」（站点、时间、命中的凭据名），用 Windows DPAPI 当前用户作用域加密后存 `%APPDATA%\pc_config_helper\sessions\<站点>.bin`；换 Windows 用户或换机器都解不开，按未登录处理。
- 点同一个按钮即「退出登录」：删除该快照与该专用 profile（含 Cookie、缓存、历史），不影响你日常用的浏览器。
- 日志位于 `%TEMP%\pc_config_helper\logs\app.log`，仅本地留存。
- 运行期缓存与登录态只在本机：`sessions/`、`browser/`、`*.bin`、`shop_cache.json`、`live_cache.json`、`bench_live.json`、`price_history.jsonl` 均已列入 `.gitignore`，误放在仓库目录也不会入库。
- 随包发布的只有公开榜单、基准样本与价格快照；`data/config.json`、`data/peripherals.json`、`data/host_notes.json`、`data/hardware.db` 属于本机数据，打包时剔除。

## 参与贡献

欢迎 Issue 与 Pull Request。完整的开发环境、自测命令、价格与评分口径、提交信息约定见 [CONTRIBUTING.md](CONTRIBUTING.md)；安全问题的上报方式与范围见 [SECURITY.md](SECURITY.md)。

提交前请运行 `python -m pytest tests -q`（干净克隆没有本机 `data/hardware.db`，测试会自动用 `seed_data.json` 在临时目录构建等价库，无需额外准备），并守住两条口径：没有正式数据就显示未知或 `—`，不用估算值填充；价格性质只能来自结构化字段，不按平台名或来源文字猜。

提交说明用「类型(范围): 一句话」的形式（如 `fix(tier): 同名多规格不再串价`），一次提交只做一件事；涉及口径或渲染契约的改动，同时补测试与本文档对应章节。

## 许可证

GNU General Public License v3.0，见 [LICENSE](LICENSE)。衍生作品须同样以 GPL-3.0 开源并提供对应源代码。

## 文档索引

| 文档 | 内容 |
| --- | --- |
| [docs/price-semantics.md](docs/price-semantics.md) | 价格三列、三档取数、另站对照、性质标签、缺价显示、同名多规格、型号匹配、采集与离线快照、升级方案联网比价取址、2026-12-13 存量补采 |
| [docs/report-engine.md](docs/report-engine.md) | 报告章节契约、模块职责、依赖方向与测试锁定点 |
| [docs/hardware_schema.md](docs/hardware_schema.md) | 本机硬件库表结构与字段 |
| [docs/hardware_data_catalog.md](docs/hardware_data_catalog.md) | 硬件数据目录（配套 [CSV](docs/hardware_data_catalog.csv)） |
| [docs/hardware_backup_migration.md](docs/hardware_backup_migration.md) | 硬件库备份与迁移规则 |
| [docs/pcdev004_benchmark_definitions.md](docs/pcdev004_benchmark_definitions.md) | 基准成绩口径定义 |
| [docs/pcdev004_benchmark_data.md](docs/pcdev004_benchmark_data.md) | 基准数据说明 |
| [docs/pcdev004_benchmark_sources.md](docs/pcdev004_benchmark_sources.md) | 基准数据来源 |
| [docs/pcdev004_import_and_backup.md](docs/pcdev004_import_and_backup.md) | 基准数据导入与备份 |
| [docs/pcdev004_perf_eval_rules.md](docs/pcdev004_perf_eval_rules.md) | 性能评测规则 |
| [BUILD.md](BUILD.md) | 构建、版本资源与回滚 |
| [CHANGELOG.md](CHANGELOG.md) | 逐次构建的变更与验证数据 |
| [启动问题说明.md](启动问题说明.md) | 启动失败、检测异常、采价异常排障 |

---

## English

**PCInsight** is a local Windows hardware inspection and review tool. It detects CPU, GPU, memory, mainboard, storage and display, scores 12 categories, suggests upgrades against your budget and use case, and ships with six hardware tier lists, DIY price snapshots and a full offline HTML report.

- Download the latest build: [PCInsight.exe](https://github.com/huazhao698/pc-insight/releases/latest/download/PCInsight.exe) (single file, 13.2 MB) · [PCInsight-Setup.exe](https://github.com/huazhao698/pc-insight/releases/latest/download/PCInsight-Setup.exe) (installer, 23.3 MB).
- Install: download `PCInsight-Setup.exe` from [Releases](https://github.com/huazhao698/pc-insight/releases/latest) and pick a directory (default `D:\PCInsight`). Upgrading is a plain overwrite install — local data under `%APPDATA%\pc_config_helper` is kept.
- From source: `python -m pip install -r requirements.txt`, then `python scripts\app.py` (Windows + Python 3.12).
- Build: `build.ps1` for the exe, `build_installer.ps1` for the installer (see `BUILD.md`).
- Price semantics: tier cells look like `334 元·参考` (`参考` media reference, `店铺` retail listing, `成交` recorded deal, `待核` unverified source); the HTML report only shows a confirmed nature when the record carries valid structured fields, otherwise `性质未标注`. Missing prices show `—`, never `¥0` or an estimate. Full rules: [docs/price-semantics.md](docs/price-semantics.md).
- Principles: scores come only from public benchmarks or real measurements; missing data is shown as unknown; nothing is uploaded.
- Tests: `python -m pytest tests -q` — 676 passed / 20 subtests. Every push and pull request runs the same suite on Windows + Python 3.12 via GitHub Actions, including a check that a clean clone carries no local database and that the run leaves the worktree untouched.
- Screenshots in `docs/screenshots/` are rendered from the demo config in `tests/support.py` (`CONFIGS["D"]`), not from anyone's real machine.
- License: GPL-3.0.
