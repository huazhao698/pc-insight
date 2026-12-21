<div align="center">

# 电脑智评 PCInsight

**Windows 本机硬件检测 · 12 项配置评分 · 六类硬件天梯 · 实时行情 · 离线 HTML 报告**

[![Release](https://img.shields.io/github/v/release/huazhao698/pc-insight?style=flat-square&label=release&color=2f81f7)](https://github.com/huazhao698/pc-insight/releases/latest)
[![tests](https://github.com/huazhao698/pc-insight/actions/workflows/tests.yml/badge.svg)](https://github.com/huazhao698/pc-insight/actions/workflows/tests.yml)
[![Stars](https://img.shields.io/github/stars/huazhao698/pc-insight?style=flat-square&color=dbab09)](https://github.com/huazhao698/pc-insight/stargazers)
[![Last commit](https://img.shields.io/github/last-commit/huazhao698/pc-insight?style=flat-square&color=8957e5)](https://github.com/huazhao698/pc-insight/commits/main)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%20%2F%2011%20x64-0078d6?style=flat-square&logo=windows&logoColor=white)](https://github.com/huazhao698/pc-insight/releases/latest)

</div>

Windows 本机硬件检测与配置评测工具：一键读取 CPU / 显卡 / 内存 / 主板 / 硬盘 / 显示器，给出 12 项分项评分与升级建议，内置六类硬件天梯、DIY 行情与价格快照，可导出完整 HTML 报告。全部在本机运行、不上传数据；淘宝 / 京东比价是可选的本地登录，凭据只留在本机。

> 版本 **v2.6.9** · 许可证 **GPL-3.0** · 平台 **Windows 10 / 11（x64）** · 运行时只用 Python 标准库

## 目录

- [勋章](#勋章) · [项目数据](#项目数据)
- [功能](#功能) · [界面预览](#界面预览)
- [快速开始](#快速开始)：[安装](#安装) / [升级与卸载](#升级与卸载) / [源码运行](#源码运行) / [命令行与无人值守](#命令行与无人值守)
- [界面与交互](#界面与交互) · [评分口径](#评分口径)
- [价格与行情](#价格与行情)：速查在本文，完整规则见 [docs/price-semantics.md](docs/price-semantics.md)
- [HTML 报告](#html-报告)：章节契约见本文，模块拆分见 [docs/report-engine.md](docs/report-engine.md)
- [稳定性与容错](#稳定性与容错) · [数据文件](#数据文件) · [目录结构](#目录结构)
- [构建](#构建) · [测试](#测试) · [已知边界](#已知边界)
- [数据来源与免责](#数据来源与免责) · [隐私](#隐私) · [参与贡献](#参与贡献) · [许可证](#许可证)
- [文档索引](#文档索引) · [English](#english)

## 勋章

<p align="center">
  <img src="https://img.shields.io/badge/%E9%A6%96%E4%B8%AA%E5%85%AC%E5%BC%80%E5%8F%91%E8%A1%8C-v2.6.9-2f81f7?style=for-the-badge" alt="首个公开发行版">
  <img src="https://img.shields.io/badge/%E9%9A%90%E7%A7%81-%E6%9C%AC%E5%9C%B0%E8%BF%90%E8%A1%8C%20%C2%B7%20%E9%9B%B6%E4%B8%8A%E4%BC%A0-1f6feb?style=for-the-badge&logo=shieldcheck&logoColor=white" alt="本地运行零上传">
  <img src="https://img.shields.io/badge/%E4%BE%9D%E8%B5%96-0%20%E4%B8%AA%E7%AC%AC%E4%B8%89%E6%96%B9%E5%BA%93-2ea043?style=for-the-badge&logo=python&logoColor=white" alt="零第三方依赖">
  <img src="https://img.shields.io/badge/%E6%8A%A5%E5%91%8A-%E7%A6%BB%E7%BA%BF%20HTML%20%E5%8F%AF%E7%9C%8B-8957e5?style=for-the-badge&logo=googlechrome&logoColor=white" alt="离线报告">
</p>
<p align="center">
  <img src="https://img.shields.io/badge/%E7%A1%AC%E4%BB%B6%E5%A4%A9%E6%A2%AF-6%20%E7%B1%BB%202116%20%E8%A1%8C-d29922?style=for-the-badge&logo=chartdotjs&logoColor=white" alt="六类天梯 2116 行">
  <img src="https://img.shields.io/badge/%E5%AE%9E%E6%97%B6%E8%A1%8C%E6%83%85-6%20%E7%B1%BB%2024%20%E9%A1%B9-db6d28?style=for-the-badge&logo=cashapp&logoColor=white" alt="六类 24 项实时行情">
  <img src="https://img.shields.io/badge/%E6%B5%8B%E8%AF%95-515%20%E6%9D%A1%E5%85%A8%E7%BB%BF-3fb950?style=for-the-badge&logo=githubactions&logoColor=white" alt="515 条测试全绿">
  <img src="https://img.shields.io/badge/%E8%AE%B8%E5%8F%AF%E8%AF%81-GPL--3.0-a371f7?style=for-the-badge&logo=gnu&logoColor=white" alt="GPL-3.0">
</p>

> 勋章是按当前仓库实际状态打的标签（版本、测试条数、数据行数均由本仓库数据生成），不是奖项背书。

## 项目数据

| 指标 | 数值 | 说明 |
| --- | --- | --- |
| 发行版本 | v2.6.9（首个公开发行版） | 单 EXE + 安装包，未做代码签名 |
| 代码规模 | 70 个 Python 文件 · 17,600 行 | `scripts/` 38 个 + `tests/` 23 个 + 安装器 |
| 测试 | 515 条用例 + 20 个子测试 · 28 个测试文件 | CI：Windows + Python 3.12，含干净克隆门禁 |
| 硬件天梯 | 6 类 2116 行 | CPU 509 / 显卡 513 / 主板 406 / 内存 289 / 电源 249 / 散热器 150 |
| 实时行情 | 6 类 24 项 | 14 项 ZOL 实时价 + 7 项另站对照；登录淘宝 / 京东后可再抓 22 项目标的当日实时零售价（二手两档走闲鱼口径，不抓电商） |
| 价格快照 | 609 条 | 2026-12-13 采集，页面明确标注「非实时」；展示时并入本机电商实时价与本机行情库（同日电商价优先） |
| 发行包 | 安装包 21.8 MB · 免安装 12.1 MB | SHA256 随 Release 附件公布 |
| 运行时依赖 | 0 | 仅 Python 标准库 + 系统自带 PowerShell；比价登录复用系统 Edge |
| 提交 | 41 次（单作者） | 截至 2026-12-21；`main` 分支保护：必需 CI 检查通过 |

## 功能

| 页面 | 内容 |
| --- | --- |
| 概览与评测 | 一键检测，12 项分项评分与评语，最大短板、核心平均分，系统与驱动信息条（驱动版本、日期、显卡温度） |
| 实时行情 | 6 类 24 项 DIY 配件报价，按平台/店铺给出出处与比价链接，抓取失败回退内置行情，缺价显示 `—`；可扫码登录淘宝 / 京东，用自己账号抓当日实时零售价。电商侧覆盖显卡 7、CPU 5、内存 3、固态 3、风冷 4 共 22 项，二手两档按闲鱼参考价保留 |
| 我的外设 | 电源、散热、机箱、显示器等检测不到的项目手动登记，参与评分与报告；支持整段文字粘贴自动识别、逐条勾选导入 |
| 升级方案 | 按用途（纯游戏 / AI生图 / 生产力）与预算（3000 / 5000 / 8000 / 不设限）给出升级路径与整机推荐配置，可一键复制购物清单；换 CPU 前先校验主板芯片组插槽（LGA1700 / LGA1200 / AM5 / AM4），插槽不一致只给「换平台套装」并标明估算项；右上方「联网刷新报价」只重抓方案涉及型号的 ZOL 详情页挂价（优先复用已验证详情页，品类泛称如「500G NVMe」只做品类价不比价），页顶显示价格基线、最近实时抓取与本次刷新时间 |
| 装机进度 | 按使用状态（使用中 / 在役 / 已装机 / 待装机 / 已退役 / 备用）给部件打色标，一眼看出还差什么 |
| 硬件数据库 | 本机硬件库，CPU / GPU 规格与基准成绩分表存储，支持检索、匹配本机配置、比较选中成绩 |
| 硬件天梯 | CPU / 显卡 / 主板 / 内存 / 电源 / 散热器六类榜单，搜索、联动对比、我的收藏、目标价提醒；价格 / 基线 / 30天低三列紧跟型号，价格单元格自带性质标签；价格按「本机电商实时价 > 本机行情库 > 随包快照」合并，不是死数据 |
| 性能评测 | CPU / GPU 分项目成绩与相对位置（样本数、超过比例、与最佳差距、可信度），规则型瓶颈分析逐条给出结论、依据、来源与可能误判；右上「联网刷新基准」用 PassMark 公开汇总值刷新同一批样本型号（13 个，约 20 秒），页内标注基准库日期、在线刷新时间与失败清单 |
| 报告 | 一键生成离线可看的 HTML 评测报告，含雷达图、功耗与帧率预估、方案与行情出处 |

## 界面预览

概览与评测（示例配置，12 项分项评分与评语）：

![概览与评测](docs/screenshots/overview.png)

硬件天梯（六类榜单，价格带性质标签，缺价显示 `—`）：

![硬件天梯](docs/screenshots/tier.png)

> 截图用仓库自带的示例配置（`tests/support.py` 里的 `CONFIGS["D"]`）渲染，机型信息是虚构的，不含任何人的真实机器数据。

## 快速开始

### 安装

1. 从 [Releases](https://github.com/huazhao698/pc-insight/releases/latest) 下载 `PCInsight-Setup.exe`（发行页附 SHA256 可先核对；程序未做代码签名，首次运行可能被 SmartScreen 或安全软件提示）；
2. 选择安装位置，默认 `D:\PCInsight`（没有 D 盘时回退到 `%LOCALAPPDATA%\Programs\PCInsight`）；
3. 可选创建桌面 / 开始菜单快捷方式，装完可直接启动。

只想免安装试用，可直接下载 `PCInsight.exe` 单文件运行，不写注册表、不建快捷方式。

### 升级与卸载

**升级**：直接覆盖安装新版即可。程序目录会被更新，本机数据（`%APPDATA%\pc_config_helper` 里的硬件库、外设清单、设置、价格历史）原样保留。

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
python scripts\app.py
```

需要 Windows + Python 3.12（开发与打包基准为 3.12.10）。检测脚本 `detect_config.ps1` 依赖系统自带 PowerShell 与 WMI。

首次启动会在 `%APPDATA%\pc_config_helper` 建库；没有随包数据库时，用 `scripts/hardware_db/seed_data.json`（17 款 CPU、17 款 GPU、10 组基准）作为种子，之后升级替换程序不会覆盖本机已增补的数据。

### 命令行与无人值守

```powershell
# 打包版：后台静默采价，无控制台、不弹黑框，可挂计划任务
PCInsight.exe --collect-prices --limit 20

# 开发态
python scripts\app.py --collect-prices --limit 20 --cat cpu
python scripts\app.py --selftest
```

无图形环境（缺少 tkinter）时自动退化为命令行模式：刷新行情 → 检测配置 → 生成报告并打印路径。

## 界面与交互

- 深色（黑底白字）/ 浅色（白底黑字）一键切换：顶栏按钮或 `Ctrl+T`，选择记入本机设置；整窗、表格、滚动条与弹窗同源换色，不残留系统白底。
- 浅色主题说明文字按 WCAG AA 校准（白底对比度 ≥ 4.5），天梯状态行、页副标题、详情字段名均可读。
- 字号按整窗倍率统一放大（1.18×），表格行高、表头内边距、列宽与默认窗口（1330×830）联动。
- 快捷键：`F5` 刷行情 · `Ctrl+R` 出报告 · `Ctrl+1~8` 切页 · `Ctrl+T` 换主题 · `F1` 帮助。
- 检测、采价、卸载等后台动作全部隐藏运行（隐藏窗口 + `CREATE_NO_WINDOW`），只有界面本体可见。

## 评分口径

12 个分项：操作系统、CPU、显卡、内存、主板、硬盘、温度、GPU 温度、电源、散热器、机箱、显示器。

- 评分来自型号档位与规格，不编造实测；型号未收录时明确写「档位无法判断，评分仅供占位」。
- 电源、散热器、机箱、显示器检测不到就留空，可在「我的外设」补录后参与评分；已退役 / 备用 / 吃灰按既有规则跳过评分，报告里仍保留记录。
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

## 数据文件

| 文件 | 内容 |
| --- | --- |
| `data/prices.json` | 行情库：6 类 24 条，更新 `2026-12-19`（14 条当日实测，其余内置基线）。每条带 `price_basis`（电商挂价 / ZOL 参考报价）、`zol_ref`、`dealer`（经销商区间），7 条另带 `cross`（太平洋同类 SKU 对照价，只对照不定价） |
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
scripts/core/           预算与价格聚合（plan_total / filter_plans / money）
scripts/hardware_db/    本机硬件库（schema、导入、查询、性能评测、种子数据）
scripts/tier/           硬件天梯（数据、价格来源与性质、界面）
scripts/report/         HTML 报告引擎（按职责拆分）
installer/              安装与卸载脚本（打包时内嵌主程序）
data/                   榜单、行情、价格快照、来源映射与基准样本
docs/                   价格口径、报告引擎、数据字典、基准定义与界面截图
tests/                  回归测试（pytest，23 个文件）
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

详细参数、版本资源与回滚见 [BUILD.md](BUILD.md)；历史变更见 [CHANGELOG.md](CHANGELOG.md)；启动与常见问题见 [启动问题说明.md](启动问题说明.md)。

## 测试

```powershell
python -m pytest tests -q
```

当前基线：**539 passed / 20 subtests**（29 个测试文件，约 66 秒）。20 个 subtests 来自 `tests/test_universal.py` 的 `unittest` 子测试，单独计数，不并入 passed。测试覆盖缺价口径、价格性质门禁、桥接表、型号匹配、报告章节顺序与 GUI 隔离读写。

每次 push 与 PR 都会在 GitHub Actions（Windows + Python 3.12）上跑同一套用例（`.github/workflows/tests.yml`），并额外校验两件事：干净克隆里没有 `data/hardware.db` 与私有配置；跑完也不会在仓库里留下 `data/hardware.db`、不改动任何被跟踪文件。

## 已知边界

- 只支持 Windows；其他平台未适配。
- 电源、散热、机箱、显示器型号通常无法自动识别，需在「我的外设」补录；模板见 `data/peripherals.sample.json`。
- 天梯榜单与价格快照是随包数据，过期需重新采集；150/2116 的覆盖率是严格型号匹配的必然结果。
- 报告行情库 24 条目前都没有结构化性质字段，真实报告只会显示「性质未标注」；要出现真正的媒体 / 挂牌 / 成交标签，需要数据侧补字段或人工审核填桥接表。
- 天梯内存有 71 组同名不同规格，价格按型号名采集、无法归属到具体规格，价格列显示 `—`（详情里给出记录值与原因）；要精确到容量的价格只能看「实时行情」页。
- 部分「电商挂价」来自 ZOL 页面缓存，可能滞后于当天下单价；拿不准时对照「另站对照价」再决定。
- 电商实时价依赖你本机已登录的浏览器：登录态过期、页面改版、或站点弹验证码时，该站当场停止抓取并在行情页写明原因，已抓到的保留，其余条目继续用 ZOL 价，不伪造价格。
- 淘宝搜索页是前端渲染、价格随账号（会员价 / 地区 / 券）变化，所以同一型号两人看到的价可能不同；本程序只记录「你的账号此刻能看到的挂价」。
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
- 联网仅用于公开行情与价格页面查询。默认不登录任何账号；只有你主动点「登录淘宝 / 登录京东」时，才会用系统 Edge 打开一个**独立 profile**（`%APPDATA%\pc_config_helper\browser\<站点>`）让你自己扫码，凭据存在该 profile 里，不上传、不进仓库、不进发行包。
- 行情缓存（ZOL 实时价、电商实时价）也写在 `%APPDATA%\pc_config_helper`，不在 `%TEMP%`：磁盘清理不会把你刚抓的行情清成基线价。
- 本程序只额外记一份「登录状态快照」（站点、时间、命中的凭据名），用 Windows DPAPI 当前用户作用域加密后存 `%APPDATA%\pc_config_helper\sessions\<站点>.bin`；换 Windows 用户或换机器都解不开，按未登录处理。
- 点同一个按钮即「退出登录」：删除该快照与该专用 profile（含 Cookie、缓存、历史），不影响你日常用的浏览器。
- 日志位于 `%TEMP%\pc_config_helper\logs\app.log`，仅本地留存。
- 仓库上传前做过一次全历史审计：只出现 Cookie 的名字（`unb` / `cookie2` / `thor` / `pin`），没有任何 Cookie 值、登录快照、缓存文件、本机用户名或绝对路径；`sessions/`、`browser/`、`*.bin`、`shop_cache.json`、`live_cache.json`、`price_history.jsonl` 已额外列入 `.gitignore`，即使误放在仓库目录也不会入库。
- 仓库与发行包不含开发者本机配置：`data/config.json`、`data/peripherals.json`、`data/host_notes.json`、`data/hardware.db` 已列入 `.gitignore`，打包时也会剔除；随包发布的只有公开榜单、基准样本与价格快照。

## 参与贡献

欢迎 Issue 与 Pull Request。提交前请运行 `python -m pytest tests -q`（干净克隆没有本机 `data/hardware.db`，测试会自动用 `seed_data.json` 在临时目录构建等价库，无需额外准备），并保持两条口径：没有正式数据就显示未知或 `—`，不用估算值填充；价格性质只能来自结构化字段，不按平台名或来源文字猜。

提交说明用「类型(范围): 一句话」的形式（如 `fix(tier): 同名多规格不再串价`），一次提交只做一件事；涉及口径或渲染契约的改动，同时补测试与本文档对应章节。

## 许可证

GNU General Public License v3.0，见 [LICENSE](LICENSE)。衍生作品须同样以 GPL-3.0 开源并提供对应源代码。

## 文档索引

| 文档 | 内容 |
| --- | --- |
| [docs/price-semantics.md](docs/price-semantics.md) | 价格三列、三档取数、另站对照、性质标签、缺价显示、同名多规格、型号匹配、采集与离线快照、2026-12-13 存量补采 |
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

- Install: download `PCInsight-Setup.exe` from [Releases](https://github.com/huazhao698/pc-insight/releases/latest) and pick a directory (default `D:\PCInsight`). Upgrading is a plain overwrite install — local data under `%APPDATA%\pc_config_helper` is kept.
- From source: `python -m pip install -r requirements.txt`, then `python scripts\app.py` (Windows + Python 3.12).
- Build: `build.ps1` for the exe, `build_installer.ps1` for the installer (see `BUILD.md`).
- Price semantics: tier cells look like `334 元·参考` (`参考` media reference, `店铺` retail listing, `成交` recorded deal, `待核` unverified source); the HTML report only shows a confirmed nature when the record carries valid structured fields, otherwise `性质未标注`. Missing prices show `—`, never `¥0` or an estimate. Full rules: [docs/price-semantics.md](docs/price-semantics.md).
- Principles: scores come only from public benchmarks or real measurements; missing data is shown as unknown; nothing is uploaded.
- Tests: `python -m pytest tests -q` — 539 passed / 20 subtests. Every push and pull request runs the same suite on Windows + Python 3.12 via GitHub Actions, including a check that a clean clone carries no local database and that the run leaves the worktree untouched.
- Screenshots in `docs/screenshots/` are rendered from the demo config in `tests/support.py` (`CONFIGS["D"]`), not from anyone's real machine.
- License: GPL-3.0.
