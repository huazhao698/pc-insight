# 电脑智评 PCInsight

Windows 本机硬件检测与配置评测工具：一键读取 CPU / 显卡 / 内存 / 主板 / 硬盘 / 显示器，给出分项评分与升级建议，内置六类硬件天梯榜单、DIY 行情与价格快照，可导出完整 HTML 报告。全部在本机运行，不依赖账号，不上传数据。

> 版本：v2.6.9 · 许可证：GNU GPL-3.0 · 平台：Windows 10 / 11（x64）

## 功能

| 模块 | 内容 |
| --- | --- |
| 概览与评测 | 一键检测，12 项分项评分与评语，系统与驱动信息条（驱动版本、日期、显卡温度） |
| 实时行情 | 6 类 24 项 DIY 配件报价，按平台/店铺给出出处与比价链接，抓取失败回退内置行情 |
| 我的外设 | 电源、散热、机箱、显示器等检测不到的项目手动登记，参与评分与报告；支持整段文字粘贴，自动识别并批量导入，逐条可改备注 |
| 升级方案 | 按用途与预算给出升级路径和推荐配置 |
| 装机进度 | 采购与装机步骤跟踪 |
| 硬件数据库 | 本机硬件库，支持检索、比对同类成绩 |
| 硬件天梯 | CPU / 显卡 / 内存 / 硬盘 / 主板 / 电源六类榜单，联动对比、收藏与目标价提醒；价格 / 基线 / 近 30 天低三列紧跟型号，价格单元格自带性质标签（参考 / 店铺 / 成交 / 待核），可按分类一键抓最新价；右侧详情固定 300px，收藏行在名次前标 ★ |
| 性能评测 | CPU / GPU 分项目成绩与相对位置，规则型瓶颈分析，无正式成绩时明确标注“未知” |
| 报告 | 一键生成 HTML 评测报告，含行情、出处与比价链接，浏览器直接查看 |
| 外观 | 深色（黑底白字）/ 浅色（白底黑字）一键切换，顶栏按钮或 `Ctrl+T`，选择记入本机设置 |

## 界面与运行方式

- 深浅两套主题同源重着色：整窗、表格、滚动条与弹窗一起换色，不会残留系统白底滚动条；启动时沿用上次选择。
- 浅色主题的说明文字按 WCAG AA 校准（白底对比度 ≥ 4.5）：小字号灰字不再发白，天梯状态行、页副标题、详情字段名均可读。
- 字号按整窗倍率统一放大（1.18×），表格行高、表头内边距、列宽与默认窗口尺寸（1330×830）联动，避免字大了挤在一起。
- 检测与卸载等后台动作全部隐藏运行：检测时会在后台起 PowerShell 执行 `detect_config.ps1`，用 `CREATE_NO_WINDOW` + 隐藏窗口启动，不会弹控制台抢占前台，也不会闪黑框；只有界面本体可见。


## 稳定性与容错（v2.6.7 起）

- **坏数据不拦启动**：`prices.json` / `peripherals.json` 被截断、结构不对时退回空库并提示，窗口照常打开；各页面缺数据处显示 `—`，不编造。
- **线程不碰界面**：行情采集、硬件检测在后台线程只产出结果，统一由主线程刷新界面，长采集过程中界面不会卡死或丢回调。
- **退出干净**：关窗时先停后台刷新、取消定时检测与气泡任务再销毁窗口，不再出现 Tcl `invalid command name`。
- **采集写入更稳**：价格历史整批一次写入并对文件占用做退避重试，多个入口同时采集也不会写出半行 JSON。
- **报告离线可看**：HTML 报告里的评分雷达图是生成时就画好的内联 SVG，不依赖 CDN 与脚本，断网、内网、直接双击都能正常显示。

## 外设录入：粘贴即导入（v2.6.9 起）

- 打开「我的外设」→「批量粘贴导入」，把清单整段粘进去，一行一个部件（同一行用分号隔开也可以）：
  `电源 鑫谷 GM850W 850W 金牌全模组 ATX3.1 已装机 备注:主力机`
  `散热 瓦尔基里 EL125 双塔6热管 260W解热 高157mm`
- 点「识别预览」后逐条核对：可勾选是否导入，可直接改型号、规格、评分、备注；同类型同型号的已有条目会标「已存在」并默认不勾选，不会重复入库。
- 类型词（电源 / 散热 / 机箱 / 显示器 / 风扇）必须出现在行内，否则该行进「未识别」提示；程序只按文本推断，不联网查型号，认不准就留给人工改。
- 备注三种写法都行：`备注:xxx`、`说明:xxx`、`| xxx`；「编辑外设」里也能选中单条点「编辑备注」。
- 状态词会写进部件名：已装机 / 在用参与评分，已退役 / 备用 / 吃灰按既有规则跳过评分，报告里仍保留记录。

## 价格数据说明（v2.6.5 起，DEV-270-003 重整来源语义）

- **口径**：天梯页的自动采集只来自 ZOL 详情页的媒体参考报价（`S2`），不是电商实时成交价；商家报价子页是 JS 渲染，静态抓不到多店铺价，因此本机不冒充“全网最低成交价”。
- **价格列**：单元格形如 `334 元·参考`，标签区分价格性质——`参考` = 媒体参考价、`店铺` = 店铺挂牌价、`成交` = 旧数据标注的成交记录价、`待核` = 来源无法确认；没有可靠价格显示 `—`。`*` 表示离线快照超过 30 天。
- **型号匹配**：只认归一化（全半角、大小写、空白统一）后**整串相等**的型号，不再用字符串包含去“猜同款”。`RX 6900` 与 `RX 6900 XT`、`3600` 与 `3600 XT`、`PQ1000P` 与 `PQ1000P ATX3.1` 一律视为不同型号；确认不了就显示 `—`，不为了覆盖率降低标准。人工审核过的别名单独放在 `data/price_aliases.json`（当前为空表）。
- **来源语义**：旧数据的 `platform` / `store` 两个字段混装了来源平台、媒体名、价格性质和店铺名，现按逐对核对过的 `data/price_sources.json`（118 组，覆盖全部 498 条记录）拆成 `source_type`（media / retailer / unknown）、`source_name`、`store`、`price_type`（media_reference / retail_listing / retail_actual / unknown）、`price_scope`（sku / family / launch）。媒体来源的 `store` 一律留空，不把来源平台当店铺；来源自相矛盾或来自比价站的记录标 `pending`，界面显示“来源待核实”，不猜成成交价。
- **三列含义**：`价格` = 本机最近一次采集价（30 天内，本身也是 ZOL 参考价），没有采集记录时退回离线快照；`基线` = 近 90 天样本中位数（样本 < 3 条显示 `—`）；`30天低` = 近 30 天有效样本最小值。
- **真实性与时效**：抓不到就显示 `—`，不插值、不推算、不用同族价顶替；每次采集都记 URL、价格节点原文与时间，可在详情面板复核；采集失败只记原因，不覆盖已有价格；超过 30 天的记录标“过期”，不参与基线/最低。
- **离线快照**：随包内置的价格是**离线快照**（当前 `2026-11-30 03:00`），状态栏与详情都明确写“非实时行情”；在线采价全失败时提示“已回退内置离线快照（更新 …）”，不伪造更新时间，也不为了让时间好看去改历史价格。
- **覆盖范围**：目前自动接入 41 / 2116 款（CPU 11、主板 18、电源 12），只收名称严格对齐的型号。显卡天梯是芯片级、ZOL 收录的是整卡，口径不一致所以不自动映射；散热器无可用索引。未接入的型号明确显示 `—`。
- **抓最新价**：天梯页工具栏按钮，只采当前分类、按“最久没采”轮转，单次上限 20 个、间隔 4 秒；启动 25 秒后还会静默补采 3 个。
- **无人值守采集**：`PCInsight.exe --collect-prices --limit 20`（`--windowed` 打包，计划任务里调用不闪黑框）；开发态用 `python scripts\app.py --collect-prices --limit 20`。

## 安装

1. 下载 `PCInsight-Setup.exe`；
2. 在安装界面选择安装位置，默认 `D:\PCInsight`（没有 D 盘时回退到 `%LOCALAPPDATA%\Programs\PCInsight`）；
3. 可选创建桌面/开始菜单快捷方式，安装完成后可直接启动。

卸载：开始菜单「电脑智评 PCInsight → 卸载」，或安装目录下的 `卸载电脑智评.bat`，或 Windows 设置 → 应用。卸载时会询问是否一并删除本机数据（默认保留）。卸载由 `wscript` 启动器转交隐藏的 PowerShell 执行，全程不出现控制台窗口。

命令行静默安装：

```powershell
PCInsight-Setup.exe --silent --dir "D:\PCInsight"
```

静默卸载（不弹确认框，保留本机数据）：

```powershell
wscript "D:\PCInsight\uninstall_launcher.vbs" -Silent
# 或直接调用脚本：
powershell -NoProfile -ExecutionPolicy Bypass -File "D:\PCInsight\uninstall.ps1" -Silent -KeepData
```

## 源码运行

```powershell
python -m pip install -r requirements.txt
python scripts\app.py
```

需要 Windows + Python 3.12；检测脚本 `detect_config.ps1` 依赖系统自带 PowerShell 与 WMI。

## 构建

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1            # 生成 release\<版本>\PCInsight.exe
powershell -ExecutionPolicy Bypass -File build_installer.ps1   # 生成 release\<版本>\PCInsight-Setup.exe
```

详细参数、版本资源与回滚见 [BUILD.md](BUILD.md)，历史变更见 [CHANGELOG.md](CHANGELOG.md)，启动与常见问题见 [启动问题说明.md](启动问题说明.md)。

## 数据与口径

- 硬件天梯随包发布：六类榜单 509 / 513 / 406 / 289 / 249 / 150 条，数据更新 2026-10-11 12:04；价格快照 2026-11-30 03:00（498 条，离线快照，非实时）。
- 成绩只认公开基准（PassMark、3DMark 等）与本机实测；没有正式成绩时显示“未知”，不用规格参数推算顶替。
- 价格与行情为公开页面采集，带采集时间与来源；来源类别与价格性质分开标注（媒体参考价 / 店铺挂牌价 / 成交记录 / 待核实），抓取失败时明确提示并回退内置离线快照，不编造报价、不把媒体参考价说成成交价。
- 基准成绩、导入与备份规则见 [docs/](docs/)：`pcdev004_perf_eval_rules.md`、`pcdev004_benchmark_sources.md`、`hardware_schema.md`。

## 隐私

- 硬件信息只在本机读取，检测结果、外设登记、窗口位置写入 `%APPDATA%\pc_config_helper`，不上传。
- 联网仅用于公开行情与价格页面查询；不登录、不采集账号信息。
- 日志位于 `%TEMP%\pc_config_helper\logs\app.log`，仅本地留存。
- 仓库与发行包里不含任何开发者本机配置：`data/config.json`、`data/peripherals.json`、`data/host_notes.json` 已列入 `.gitignore`，打包时也会被剔除；随包发布的只有公开的硬件天梯、基准成绩与价格快照。

## 目录结构

```
scripts/            主程序、报告生成、数据库与天梯模块
scripts/report/     HTML 报告引擎（DEV-270-004 起按职责拆分，见下节）
installer/          安装程序与卸载脚本（打包时内嵌主程序）
data/               内置数据库种子、天梯榜单、价格快照与价格来源映射
docs/               数据字典、基准口径与界面预览
tests/              回归测试（pytest）
assets/             图标与版本资源
detect_config.ps1   硬件检测脚本
build.ps1           主程序构建
build_installer.ps1 安装包构建
```

## 报告引擎结构（DEV-270-004 起）

报告渲染从 `build_report.build_html`（曾 672 行）拆到 `scripts/report/`，`build_html` 只保留兼容入口（签名、默认值、返回值不变）：

| 模块 | 职责 |
| --- | --- |
| `report/context.py` | `ReportServices`：渲染所需的既有能力（评分画像、方案生成、转义与格式化）在调用时显式注入 |
| `report/model.py` | 数据准备：入参归一化、画像、行情视图、雷达数据、功耗、刷新率、快照差异（不重算评分与价格） |
| `report/sections_price.py` | 价格与行情卡片 |
| `report/sections_eval.py` | 当前配置评测表 + 内联 SVG 雷达图 |
| `report/sections_hardware.py` | 功耗测算与电源余量、游戏帧率预估 |
| `report/sections_plan.py` | 升级前后对比、推荐升级方案、整机推荐配置单 |
| `report/sections_system.py` | 结论、开发者备注、快照对比、装机进度、目标总览、散热器、残值 |
| `report/layout.py` / `report/styles.py` | 文档外壳与章节顺序 / 内联 CSS |
| `report/engine.py` | 入口协调器，按固定顺序渲染并组装 |

约束：`report` 不反向 import `build_report`（依赖单向，避免循环依赖与第二套口径）；报告本身不含 JavaScript，交互只有比价超链接。

行情价格口径（DEV-270-004A 起）：报告行情卡只在拿到正数价格时显示金额；字段缺失、`None`、空串、非数字、0、负数一律显示 `—`，且价格位置与性价比同步显示 `—`。0 不作为价格——`data/prices.json` 全为正整数，采集链路只接受 50–200000 的报价。报告方案卡缺价沿用既有「¥待补」文案，不显示 `¥0`。

GUI 行情页同一口径（DEV-270-004A-1 起）：`App._price_cell()` 复用 `report.model.price_num()`，现价列缺价显示 `—`，有效正数原样显示（千分位格式不变），NaN/Inf/布尔/字符串同样按缺价处理。

GUI 升级方案页同一口径（DEV-270-004A-2 起）：`App._plan_price_text()` 复用同一个 `price_num()`，方案卡价格缺价显示 `—`（不再出现 `¥None`），「复制购物清单」缺价复制 `—` 且不再因 `it['price']` 抛 KeyError；有价时卡片保持千分位、复制保持原文。方案引用的型号不在行情库时价格即 `None`，语义是「该配件无可靠参考价」，不是 0 元。

报告价格性质（DEV-270-004B 起）：行情卡的来源格会显示「价格性质」标签，判定只看条目自带的结构化字段，不看平台名、来源文字或价格数值。

- 只有 `verification_status=confirmed` 且 `price_type` 合法时才显示 `媒体参考价` / `店铺挂牌价` / `成交记录价`；`price_scope=family/launch` 追加「（同族/系列最低）」「（首发价）」，只是粒度补充。
- `pending` 显示 `待核实`，`downgraded` 显示 `来源已降级／性质未确认`，两者都不显示任何已确认性质。
- 状态或性质字段缺失、非法、类型错误，以及性质与粒度语义不兼容（如成交记录价 + 同族/首发）→ 一律 `性质未标注`。
- 人工审核桥接表 `data/report_price_bridge.json`（随包，初始 0 条）只提供并列参考证据：条目的 `reason`、`reviewed` 等字段不全即忽略，桥接结果不替换原价、不参与排序、性价比、预算与总价。
- 报告价格与天梯价格没有可验证的共同主键（DEV-270-004B 阶段 A 实测可安全关联 0 条），报告侧不借用天梯价格性质，也不合并两套数据集。

## 已知边界

- 只支持 Windows；其他平台未适配。
- 部分硬件（电源、散热、机箱、显示器型号）无法自动识别，需在「我的外设」手动填写，模板见 `data/peripherals.sample.json`。
- 天梯榜单与价格快照为随包数据，过期后需重新采集。
- 程序未做代码签名，首次运行可能被安全软件提示。

## 参与贡献

欢迎 Issue 与 Pull Request。提交前请运行 `pytest -q`，并保持“无正式数据就显示未知”的口径，不要用估算值填充。

## License

GNU General Public License v3.0，见 [LICENSE](LICENSE)。衍生作品须同样以 GPL-3.0 开源并提供对应源代码。

---

## English

**PCInsight** is a local Windows hardware inspection and configuration review tool. It detects CPU, GPU, memory, mainboard, storage and display, scores each part, suggests upgrades, and ships with six hardware tier lists, DIY price snapshots and a full HTML report generator. Everything runs locally — no account, no upload.

- Install: run `PCInsight-Setup.exe`, choose any install directory (default `D:\PCInsight`).
- Build from source: `python -m pip install -r requirements.txt`, then `build.ps1` and `build_installer.ps1` (see `BUILD.md`).
- Principles: scores come only from public benchmarks or real measurements; missing data is shown as unknown, never estimated.
- License: GPL-3.0.
