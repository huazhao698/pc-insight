<div align="center">

# 电脑智评 PCInsight

**Windows 本机硬件检测 · 12 项配置评分 · 六类硬件天梯 · 实时行情 · 离线 HTML 报告**

[![Release](https://img.shields.io/github/v/release/huazhao698/pc-insight?style=flat-square&label=release&color=2f81f7)](https://github.com/huazhao698/pc-insight/releases/latest)
[![tests](https://github.com/huazhao698/pc-insight/actions/workflows/tests.yml/badge.svg)](https://github.com/huazhao698/pc-insight/actions/workflows/tests.yml)
[![Stars](https://img.shields.io/github/stars/huazhao698/pc-insight?style=flat-square&color=dbab09)](https://github.com/huazhao698/pc-insight/stargazers)
[![Last commit](https://img.shields.io/github/last-commit/huazhao698/pc-insight?style=flat-square&color=8957e5)](https://github.com/huazhao698/pc-insight/commits/main)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%20%2F%2011%20x64-0078d6?style=flat-square&logo=windows&logoColor=white)](https://github.com/huazhao698/pc-insight/releases/latest)

</div>

Windows 本机硬件检测与配置评测工具：一键读取 CPU / 显卡 / 内存 / 主板 / 硬盘 / 显示器，给出 12 项分项评分与升级建议，内置六类硬件天梯、DIY 行情与价格快照，可导出完整 HTML 报告。全部在本机运行，不登录、不上传数据。

> 版本 **v2.6.9** · 许可证 **GPL-3.0** · 平台 **Windows 10 / 11（x64）** · 运行时只用 Python 标准库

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
  <img src="https://img.shields.io/badge/%E6%B5%8B%E8%AF%95-398%20%E6%9D%A1%E5%85%A8%E7%BB%BF-3fb950?style=for-the-badge&logo=githubactions&logoColor=white" alt="398 条测试全绿">
  <img src="https://img.shields.io/badge/%E8%AE%B8%E5%8F%AF%E8%AF%81-GPL--3.0-a371f7?style=for-the-badge&logo=gnu&logoColor=white" alt="GPL-3.0">
</p>

> 勋章是按当前仓库实际状态打的标签（版本、测试条数、数据行数均由本仓库数据生成），不是奖项背书。

## 项目数据

| 指标 | 数值 | 说明 |
| --- | --- | --- |
| 发行版本 | v2.6.9（首个公开发行版） | 单 EXE + 安装包，未做代码签名 |
| 代码规模 | 70 个 Python 文件 · 17,600 行 | `scripts/` 38 个 + `tests/` 23 个 + 安装器 |
| 测试 | 398 条用例 + 20 个子测试 · 23 个测试文件 | CI：Windows + Python 3.12，含干净克隆门禁 |
| 硬件天梯 | 6 类 2116 行 | CPU 509 / 显卡 513 / 主板 406 / 内存 289 / 电源 249 / 散热器 150 |
| 实时行情 | 6 类 24 项 | 14 项 ZOL 当日实测（电商挂价 / 参考报价两档口径）+ 7 项另站对照 |
| 价格快照 | 609 条 | 2026-12-13 采集，页面明确标注「非实时」 |
| 发行包 | 安装包 21.8 MB · 免安装 12.1 MB | SHA256 随 Release 附件公布 |
| 运行时依赖 | 0 | 仅 Python 标准库 + 系统自带 PowerShell |
| 提交 | 38 次（单作者） | 截至 2026-12-20；`main` 分支保护：必需 CI 检查通过 |

## 功能

| 页面 | 内容 |
| --- | --- |
| 概览与评测 | 一键检测，12 项分项评分与评语，最大短板、核心平均分，系统与驱动信息条（驱动版本、日期、显卡温度） |
| 实时行情 | 6 类 24 项 DIY 配件报价，按平台/店铺给出出处与比价链接，抓取失败回退内置行情，缺价显示 `—` |
| 我的外设 | 电源、散热、机箱、显示器等检测不到的项目手动登记，参与评分与报告；支持整段文字粘贴自动识别、逐条勾选导入 |
| 升级方案 | 按用途（纯游戏 / AI生图 / 生产力）与预算（3000 / 5000 / 8000 / 不设限）给出升级路径与整机推荐配置，可一键复制购物清单 |
| 装机进度 | 按使用状态（使用中 / 在役 / 已装机 / 待装机 / 已退役 / 备用）给部件打色标，一眼看出还差什么 |
| 硬件数据库 | 本机硬件库，CPU / GPU 规格与基准成绩分表存储，支持检索、匹配本机配置、比较选中成绩 |
| 硬件天梯 | CPU / 显卡 / 主板 / 内存 / 电源 / 散热器六类榜单，搜索、联动对比、我的收藏、目标价提醒；价格 / 基线 / 30天低三列紧跟型号，价格单元格自带性质标签 |
| 性能评测 | CPU / GPU 分项目成绩与相对位置（样本数、超过比例、与最佳差距、可信度），规则型瓶颈分析逐条给出结论、依据、来源与可能误判 |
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

卸载：开始菜单「电脑智评 PCInsight → 卸载」、安装目录下的 `卸载电脑智评.bat`，或 Windows 设置 → 应用。卸载时会询问是否一并删除本机数据（默认保留），全程不出现控制台窗口。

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

## 硬件天梯与价格口径

### 六类榜单

| 分类 | 行数 |
| --- | --- |
| CPU | 509 |
| 显卡 | 513 |
| 主板 | 406 |
| 内存 | 289 |
| 电源 | 249 |
| 散热器 | 150 |

共 2116 行，榜单数据更新 `2026-10-11 12:04`。天梯不含固态硬盘；榜单只收型号与规格，不按核心数或位宽推算成绩。

### 价格三列

- **价格**：本机最近一次采集价（30 天内，本身是 ZOL 媒体参考报价），没有采集记录时退回离线快照。
- **基线**：近 90 天样本中位数，样本 < 3 条显示 `—`。
- **30天低**：近 30 天有效样本最小值。

超过 30 天的记录标 `*` 并写「过期」，不参与基线与最低价计算。

### 实时行情的三档口径与「另站对照」

行情页与报告里的「现价」按**来源优先级**取数，不按数值大小推断：

| 顺序 | 口径 | 说明 |
| --- | --- | --- |
| ① | 电商挂价 | ZOL 详情页「在售电商」（京东 / 天猫等）的挂价 |
| ② | ZOL 参考报价 | 页面头部的媒体参考报价 |
| ③ | 内置基线 | 两档都抓不到时保留原基线，不估算、不改抓取时间 |

经销商挂单只作区间记录（如 `经销商 6,714–7,225（14 家）`），**不当现价**——那是批量价或无货挂单，机械取最低会系统性低估。

同一批条目还会并列一条**另站对照价**（太平洋电脑网产品报价，按「必须词 / 容量词 / 排除词」硬规则匹配，界面同时给出对方的具体 SKU）。这条只作对照：不替换现价，不参与现价位置、星级与总价。两站差得多的条目，可以据此判断该不该现在下单。

### 价格性质标签

单元格形如 `334 元·参考`，标签区分性质：`参考` = 媒体参考价、`店铺` = 店铺挂牌价、`成交` = 成交记录价、`待核` = 来源待核实；没有可靠价格显示 `—`。

报告侧的「价格性质」判定更严格（DEV-270-004B / R1 最终口径），只看条目自带的结构化字段：

| verification_status | 显示 | 说明 |
| --- | --- | --- |
| `confirmed` + 合法 `price_type` | `媒体参考价` / `店铺挂牌价` / `成交记录价` | 唯一能出已确认性质的情形；`price_scope=family / launch` 追加「（同族/系列最低）」「（首发价）」 |
| `pending` | `待核实` | 不显示任何已确认性质 |
| `downgraded` | `来源已降级／性质未确认` | 不显示任何已确认性质 |
| 缺失 / 非法 / 类型错误 | `性质未标注` | 状态是门禁字段，缺状态即不可信 |

- 不按平台名（淘宝 / 天猫 / 京东 / 闲鱼 / ZOL）、来源文字、采集时间、价格数值或型号相似度推断性质。
- `price_scope` 只补粒度，不能把未确认变成已确认；性质与粒度语义不兼容（如成交记录价 + 同族/首发）一律回落 `性质未标注`。
- 人工审核桥接表 `data/report_price_bridge.json`（初始 0 条）只提供并列参考证据，字段不全即忽略；不替换原价，不参与排序、性价比、预算与总价。

### 缺价显示

口径只有两种：**单元格用 `—`，汇总态用 `总价待补`**。

| 位置 | 缺价表现 |
| --- | --- |
| 报告行情卡（现价 / 历史最低 / 历史最高、价格位置、性价比） | `—` |
| 报告方案卡条目单价（含空串价格） | `—` |
| 报告整机推荐条目单价 | `—` |
| GUI 行情页现价列 | `—` |
| GUI 方案卡 / 推荐配置条目价 | `—` |
| 复制购物清单条目价 | `—` |
| 天梯价格列（同名多规格无法归属） | `—` |
| 报告方案卡右上预算胶囊、GUI 方案卡预算胶囊 | `总价待补` |
| 复制购物清单「预算」行 | `总价待补` |

判定统一走 `report.model.price_num()`：字段缺失、`None`、空串、非数字、0、负数、NaN / Inf、布尔值都视为「无可靠价格」，不当作 0 元。`data/prices.json` 全部是正整数，采集链路只接受 50–200000 的报价。报告里的价格单元格自带 `¥` 与千分位，缺价时整格只写 `—`，不再出现 `¥待补` 或裸 `¥`。

带「（估算）」的价格：整机推荐单里的主板 / 电源 / 机箱是内置参考价，CPU / 显卡 / 内存 / 硬盘在行情库缺项时也会回退到内置常量。这两类价格一律带 `est` 标记，渲染成 `¥550（估算）`，散热器推荐表头写「价格(估算)」，复制的购物清单同样带「（估算）」；来自行情库的价不加标记。总价仍把这些条目相加，算法不变。

### 天梯同名多规格

内存品类有 71 组「同名不同规格」：例如「金百达 银爵」在库内有 DDR4 8GB×2、DDR4 16GB×2、DDR5 32GB×2、DDR5 64GB×2 等 6 个规格，而价格快照只按型号名采集，记录里没有容量 / 频率字段。旧实现把同一条价格挂到每个同名行，DDR4 8GB×2 也会显示高容量套条的 4,519 元，看起来像抓错了价。

现在 `TierData.price_for_row()` 判定：同名多规格时这条价格无法归属到具体某一行，价格列显示 `—`，详情写明「同名 N 个规格 …… 记录值 X 元 …… 不代表本行规格」。价格记录本身与数值都不改，仍可通过 `price_of()` 查到。影响范围：内存 289 行里 210 行属同名多规格，其中 77 行原本有价格、现降级为 `—`；CPU / 显卡 / 主板 / 电源 / 散热器没有同名多规格，全部不受影响。

### 型号匹配

只认归一化（全半角、大小写、空白统一）后**整串相等**的型号，不用字符串包含去猜同款。`RX 6900` 与 `RX 6900 XT`、`3600` 与 `3600 XT`、`PQ1000P` 与 `PQ1000P ATX3.1` 一律视为不同型号；确认不了就显示 `—`，不为了覆盖率降标准。人工审核的别名单独放在 `data/price_aliases.json`（当前为空表）。

存量补采另有一层**厂商命名等价化**（`13th Gen` 这类代际前缀、`Core`/`酷睿`、`Ryzen`/`锐龙`、连接符、固定品牌词表前缀），只用于批量采到的新记录，判定仍是「等价化后整串相等」，不做相似度匹配，见下面「2026-12-13 存量补采」一节。

### 采集与离线快照

- 自动采集只来自 ZOL 详情页的媒体参考报价，不是电商实时成交价；商家报价子页为 JS 渲染，静态抓不到多店铺价，因此不冒充「全网最低成交价」。
- 可自动采集 **150 / 2116** 款（CPU 59、主板 56、电源 18、显卡 16、散热器 1）。显卡天梯是芯片级、ZOL 收录整卡，只有 Quadro / RTX A 系列 / TITAN 这类整卡名称与天梯名称一致的才采；普通消费级显卡不自动映射。
- 天梯页「抓最新价」只采当前分类，按最久未采轮转，单次上限 20 个、间隔 4 秒；启动 25 秒后静默补采 3 个。
- 随包价格是**离线快照**（当前 `2026-12-13 21:30`，609 条），状态栏与详情明确写「非实时行情」；在线全失败时提示「已回退内置离线快照（更新 …）」，不改历史价格、不伪造时间。
- 来源语义由 `data/price_sources.json`（118 组「platform || store」组合）拆成 `source_type`、`source_name`、`store`、`price_type`、`price_scope`；媒体来源的 `store` 一律留空，来源自相矛盾的记录标 `pending`，界面显示「来源待核实」。

### 2026-12-13 存量补采（ZOL 产品库参考价）

- 通道：ZOL 分类产品列表页（`detail.zol.com.cn/<分类>/<页码>.html`）逐页取「型号 + 参考价 + 详情页」，命中型号再抓详情页做**两轮回查**。
- 匹配：先做全半角 / 大小写 / 空白归一，再去掉 `13th Gen` 之类代际前缀、把 `Core` 与 `酷睿`、`Ryzen` 与 `锐龙` 视为同一写法、忽略 `-` `·` `_` 等连接符，最后要求整串相等；主板 / 电源 / 散热器的天梯名只写型号不写品牌时，允许剥离**固定品牌词表**里的前缀后整串相等（`微星PRO Z690-A DDR4` ↔ `PRO Z690-A DDR4`）。不按相似度、不按包含关系猜同款。
- 入库校验：详情页标题必须含型号全部关键片段；参考价必须存在；两轮流抓值一致才算稳定；带「即将上市 / 停产 / 暂无报价」状态的一律不入库（如华硕 ROG MAXIMUS Z890 HERO 当时为「即将上市」被剔除）。
- 结果：写入 **111** 条（CPU 48、主板 39、显卡 16、电源 7、散热器 1），价格快照 498 → **609** 条；可采集映射 41 → **150** 款；天梯能显示价格的行 476 → **587**（CPU 89→137、主板 82→121、显卡 96→112、电源 119→126、散热器 81→82）。
- 仍是 `—` 的部分如实保留：内存 289 行里绝大多数是「同名多规格」（只有型号名、没有容量 / 频率），显卡 400+ 行是芯片级名称，两类都无法与 ZOL 的 SKU 级页面一一对应；ZOL 分类列表只公开前若干页，其余机型没有稳定入口。
- 新增记录一律标 `ZOL 参考价` + `媒体参考价（非实时成交价）`，`date` = `2026-12-13`，可在详情面板看到来源与采集日；不做任何价格性质推断。

## HTML 报告

章节顺序是报告的契约（测试逐项锁定）：

结论 → 开发者备注 → 快照对比 → 装机进度 → 目标总览 → 散热器 → 残值 → 当前配置评测 → 评分雷达图 → 最大短板 → 升级前后对比 → 功耗 → 帧率 → 推荐升级方案 → 整机推荐配置单 → 硬件行情速览 → 页脚说明

- 雷达图是生成时就画好的内联 SVG，不含 JavaScript，断网、内网、双击都能看；交互只有比价超链接。
- 二手残值按行情现价折价估算（5.5–7 折 / 5–6.5 折），带「估算」备注；没有行情就不出该行，不写死数字。
- 报告与天梯是两套数据集：实测可安全关联 0 条，报告不借用天梯的价格性质，也不合并两套价格。

## 稳定性与容错

- **坏数据不拦启动**：`prices.json` / `peripherals.json` 截断或结构异常时退回空库并提示，窗口照常打开；各页面缺数据处显示 `—`，不编造。
- **线程不碰界面**：采价、检测在后台线程只产出结果，统一由主线程刷新界面。
- **退出干净**：关窗先停后台刷新、取消定时检测与气泡任务再销毁窗口，不出现 Tcl `invalid command name`。
- **采集写入更稳**：价格历史整批写入并对文件占用退避重试，多入口同时采集也不会写出半行 JSON。
- **报告离线可看**：不依赖 CDN 与脚本。

## 数据文件

| 文件 | 内容 |
| --- | --- |
| `data/prices.json` | 报告与行情页的行情库：6 类 24 条，更新 `2026-12-19`（其中 14 条为当日实测，其余为内置基线）。每条带 `price_basis` 说明取的是**电商挂价**还是 **ZOL 参考报价**，`zol_ref` / `dealer` 留参考报价与经销商区间，其中 7 条另带 `cross`（太平洋电脑网同类 SKU 对照价，只对照不参与定价）——三者数不一样，经销商挂单不当市价，详见 `meta.live_note` |
| `data/tier_hardware.json` | 六类榜单 2116 行，更新 `2026-10-11 12:04` |
| `data/tier_prices.json` | 天梯价格快照 609 条，`2026-12-13 21:30`（离线，非实时） |
| `data/tier_price_urls.json` | 可自动采集的 150 个型号与 ZOL 详情页地址（coverage 150/2116） |
| `data/price_sources.json` | 118 组来源映射，决定媒体 / 店铺 / 成交 / 待核实 |
| `data/price_aliases.json` | 人工审核别名表（当前 0 条） |
| `data/report_price_bridge.json` | 报告价与天梯价的并列证据桥接表（当前 0 条） |
| `data/tier_sku_map.json` / `tier_vendor_spec_urls.json` | 型号到电商 SKU 与厂商规格页的对照 |
| `data/benchmarks_pcdev004.json` | 基准成绩定义与 Golden 样本 |

## 目录结构

```
scripts/                主程序、检测、采价与报告入口
scripts/core/           预算与价格聚合（plan_total / filter_plans / money）
scripts/hardware_db/    本机硬件库（schema、导入、查询、性能评测、种子数据）
scripts/tier/           硬件天梯（数据、价格来源与性质、界面）
scripts/report/         HTML 报告引擎（按职责拆分）
installer/              安装与卸载脚本（打包时内嵌主程序）
data/                   榜单、行情、价格快照、来源映射与基准样本
docs/                   数据字典、基准口径、导入与备份规则
tests/                  回归测试（pytest，21 个文件）
assets/                 图标与版本资源
.github/workflows/      CI：Windows + Python 3.12 跑 pytest，并检查工作区未被污染
detect_config.ps1       硬件检测脚本
build.ps1               主程序构建
build_installer.ps1     安装包构建
```

`data/peripherals.json`、`data/host_notes.json`、`data/hardware.db`、`data/config.json`、`output/` 属于本机数据，已列入 `.gitignore`，不入库也不随包分发。

## 报告引擎结构

报告渲染从 `build_report.build_html`（曾 672 行）拆到 `scripts/report/`，`build_html` 只保留兼容入口（签名、默认值、返回值不变）：

| 模块 | 职责 |
| --- | --- |
| `report/context.py` | `ReportServices`：评分画像、方案生成、转义与格式化的显式注入 |
| `report/model.py` | 数据准备：入参归一化、画像、行情视图、雷达数据、功耗、刷新率、快照差异；含 `price_num()` 与 `nature_of()` |
| `report/sections_price.py` | 行情卡片与价格性质标签 |
| `report/sections_eval.py` | 当前配置评测表与内联 SVG 雷达图 |
| `report/sections_hardware.py` | 功耗与电源余量、游戏帧率预估 |
| `report/sections_plan.py` | 升级前后对比、推荐升级方案、整机推荐配置单 |
| `report/sections_system.py` | 结论、开发者备注、快照对比、装机进度、目标总览、散热器、残值 |
| `report/layout.py` / `report/styles.py` | 文档外壳与章节顺序 / 内联 CSS |
| `report/engine.py` | 入口协调器，按固定顺序渲染并组装 |

约束：`report` 不反向 import `build_report`（依赖单向，避免循环依赖与第二套口径）。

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

当前基线：**398 passed / 20 subtests**（23 个测试文件，约 16 秒）。20 个 subtests 来自 `tests/test_universal.py` 的 `unittest` 子测试，单独计数，不并入 passed。测试覆盖缺价口径、价格性质门禁、桥接表、型号匹配、报告章节顺序与 GUI 隔离读写。

每次 push 与 PR 都会在 GitHub Actions（Windows + Python 3.12）上跑同一套用例（`.github/workflows/tests.yml`），并额外校验两件事：干净克隆里没有 `data/hardware.db` 与私有配置；跑完也不会在仓库里留下 `data/hardware.db`、不改动任何被跟踪文件。徽章见页首。

## 已知边界

- 只支持 Windows；其他平台未适配。
- 电源、散热、机箱、显示器型号通常无法自动识别，需在「我的外设」补录；模板见 `data/peripherals.sample.json`。
- 天梯榜单与价格快照是随包数据，过期需重新采集；150/2116 的覆盖率是严格型号匹配的必然结果。
- 报告行情库 24 条目前都没有结构化性质字段，真实报告只会显示「性质未标注」；要出现真正的媒体 / 挂牌 / 成交标签，需要数据侧补字段或人工审核填桥接表。
- 天梯内存有 71 组同名不同规格，价格按型号名采集、无法归属到具体规格，价格列显示 `—`（详情里给出记录值与原因）；要精确到容量的价格只能看「实时行情」页。
- 程序未做代码签名，首次运行可能被安全软件提示。

## 数据来源与免责

- 分项评分与评语来自本机读取的硬件 + 公开基准成绩（`data/benchmarks_pcdev004.json`；口径定义见 `docs/pcdev004_benchmark_definitions.md`），不是厂商宣传值，也不含付费数据。
- 天梯规格来自厂商公开文档；价格快照来自 ZOL 产品库与公开媒体参考价，来源对记录在 `data/price_sources.json`，采集日期写在 `data/tier_prices.json` 的 `updatedAt`。
- 价格是**参考价，不是实时成交价**，也不构成购买建议；下单前以商家页面为准。
- 升级方案的整机推荐价由单价求和得到，各配件单价可能来自不同日期，只用于估算。
- 报告里的帧率、功耗是经验模型预估，标了「预估」的都不是实测值。
- 覆盖率是刻意保守的：2116 行榜单里只有 150 行能严格匹配到可采集型号，其余价格显示 `—`；宁可缺价，也不按相似型号猜价。

## 隐私

- 硬件信息只在本机读取，检测结果、外设登记、窗口位置写入 `%APPDATA%\pc_config_helper`，不上传。
- 联网仅用于公开行情与价格页面查询；不登录、不采集账号信息。
- 日志位于 `%TEMP%\pc_config_helper\logs\app.log`，仅本地留存。
- 仓库与发行包不含开发者本机配置：`data/config.json`、`data/peripherals.json`、`data/host_notes.json`、`data/hardware.db` 已列入 `.gitignore`，打包时也会剔除；随包发布的只有公开榜单、基准样本与价格快照。

## 参与贡献

欢迎 Issue 与 Pull Request。提交前请运行 `python -m pytest tests -q`（干净克隆没有本机 `data/hardware.db`，测试会自动用 `seed_data.json` 在临时目录构建等价库，无需额外准备），并保持两条口径：没有正式数据就显示未知或 `—`，不用估算值填充；价格性质只能来自结构化字段，不按平台名或来源文字猜。

## 许可证

GNU General Public License v3.0，见 [LICENSE](LICENSE)。衍生作品须同样以 GPL-3.0 开源并提供对应源代码。

---

## English

**PCInsight** is a local Windows hardware inspection and review tool. It detects CPU, GPU, memory, mainboard, storage and display, scores 12 categories, suggests upgrades against your budget and use case, and ships with six hardware tier lists, DIY price snapshots and a full offline HTML report.

- Install: download `PCInsight-Setup.exe` from [Releases](https://github.com/huazhao698/pc-insight/releases/latest) and pick a directory (default `D:\PCInsight`).
- From source: `python -m pip install -r requirements.txt`, then `python scripts\app.py` (Windows + Python 3.12).
- Build: `build.ps1` for the exe, `build_installer.ps1` for the installer (see `BUILD.md`).
- Price semantics: tier cells look like `334 元·参考` (`参考` media reference, `店铺` retail listing, `成交` recorded deal, `待核` unverified source); the HTML report only shows a confirmed nature when the record carries valid structured fields, otherwise `性质未标注`. Missing prices show `—`, never `¥0` or an estimate.
- Principles: scores come only from public benchmarks or real measurements; missing data is shown as unknown; nothing is uploaded.
- Tests: `python -m pytest tests -q` — 398 passed / 20 subtests. Every push and pull request runs the same suite on Windows + Python 3.12 via GitHub Actions, including a check that a clean clone carries no local database and that the run leaves the worktree untouched.
- Screenshots in `docs/screenshots/` are rendered from the demo config in `tests/support.py` (`CONFIGS["D"]`), not from anyone's real machine.
- License: GPL-3.0.