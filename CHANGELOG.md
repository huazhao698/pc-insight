## v3.2.4（装机进度重构 / 实时行情扩容 / 硬件数据库补全）- 2026-12-31

### 起因

实机反馈三件事：装机进度页过于简单，缺少配套功能；实时行情常见配置偏少；硬件数据库大量缺失、部分分类空白且显示被截断。本轮按「页面好用 + 数据真实可回查 + 不编造价格」推进。

### 一、装机进度页重构

- `scripts/webui/api.py`：`status_payload()` 增加 `idx / editable`（区分手动外设与系统检测只读件）、`counts` 各状态计数、`stats`（总数 / 可改 / 只读 / 在用 / 待装 / 退役 / 备用 / 残值区间）、`target` 目标配置对比、`summary` 可复制摘要；新增 `GET /api/status_export` 导出含残值段的 CSV，`POST /api/action/status_set` 仅对手动外设写回状态（系统检测件拒绝修改）。
- 前端改为统计卡 + 状态筛选 chips + 搜索框 + 清单表（可改行弹窗选状态）+ 右侧目标对比 / 残值参考，支持「复制摘要」「导出 CSV」；浅色主题同步适配。

### 二、实时行情扩容到 9 类 117 项

- 新增 `scripts/build_zol_extra.py`：抓取 ZOL 热门排行 7 个品类生成 `data/hardware_extra.json`（344 条），并对行情追加清单（新显卡 / CPU / 内存 / 固态 / 电源 / 散热器）逐页探测详情页价格，固定写入真实 ZOL 参考报价；同时新增「机箱」「显示器」两个板块各 10 条。最终行情 9 类 117 项：显卡 20 / CPU 25 / 内存 14 / 固态 15 / 电源 15 / 风冷 6 / 机箱 10 / 显示器 10 / 二手 2。
- `scripts/price_live.py`：修复 ZOL 分类路径（`ssd` → `solid_state_drive`、散热器 → `cooling_product`）与详情页路径正则 `[a-z]+` → `[a-z_]+`，带下划线的详情页不再识别失败。
- `scripts/fetch_live.py` 与 `scripts/fetch_shop.py`：新增条目自动登记后台刷新目标与电商搜索词（从内置 `data/prices.json` 读取），不再需要逐条手工维护；当前 106 个刷新目标、115 个电商查询覆盖。移除与既有条目共用 ZOL 详情页的重复内存型号，避免串仓。
- 新条目均带 `source=ZOL参考报价`、`zol_ref`、`live_url`、`live_fetched_at`、`price_basis`；无历史样本的 `low / high` 留空，不编历史价。
- `scripts/tier/data.py`：行情库并入天梯时每条改用自身 `live_fetched_at` 作为采集日（不再统一套用库级 `updated`，避免旧参考价被当成当日价压过本机电商实时价），采集日跨时区超前本机时不显示负天数；对应调整 `tests/test_tier_live_prices.py` 的日期基准。

### 三、硬件数据库修复与扩充

- `data/hardware_extra.json` 合并进 `/api/db`，总条数 2,494 条 / 9 类：处理器 571 / 显卡 580 / 主板 406 / 内存 339 / 固态 49 / 电源 299 / 散热器 150 / 机箱 50 / 显示器 50；新增 `display` 分类映射，修复固态 / 机箱等分类为 0 的问题。
- `/api/db` 支持 `extra|<idx>` 详情分支、分类计数 `count`、`limit` 上限提升到 3000 并支持 `offset`，解决显示截断。
- 前端硬件数据库默认每次加载 200 条，带分类数量徽标、「加载更多 200 条」「显示全部」，点行可看扩展条目详情（排名 / 参考价 / 详情链接）。

### 四、测试与交付

- 新增 4 条 Web UI 用例（行情板块与总量、扩展硬件库分页与详情、`limit=3000` 不截断、状态导出与改状态回写）；同步行情扩容后的旧门禁（硬编码 42 条改为下限与动态总数、刷新目标与电商查询自动登记覆盖）。
- 全量回归 **741 passed / 20 subtests**；`node --check scripts/webui/assets/app.js` 通过。
- 双构建：`release\v3.2.4\PCInsight.exe` 13,274,737 B `0F6ED570D6F6B62D…`；`PCInsight-Setup.exe` 23,404,376 B `F80375B9E33DC8EB…`。
- 静默装机 `D:\PCInsight`，装机版 SHA256 与构建一致、FileVersion 3.2.4.0、`--version` 输出 `v3.2.4`；备份保留两代（v3.2.3、v3.2.4），更早一代（v3.2.2）已删。
- README / CHANGELOG / 启动问题说明 / 最终检查 同步。


## v3.2.3（外设规格联网补全：有证据、可确认、不编造）- 2026-12-30

### 起因

实机反馈：散热器「瓦尔基里 黑色 EL125」的规格只写了「六热管双塔双风扇 ARGB灯效」，缺少解热功率，页面显示「未评级 · 规格缺少解热功率」；显示器雷神 JQ27F210 缺少面板类型。电脑智评可以联网，应当自动搜索并补全这类规格。

### 一、联网规格检索与证据聚合（新增 `scripts/spec_web.py`，纯标准库）

- 型号识别：从名称中提取含数字的字母数字型号编号（如 `EL125` / `JQ27F210` / `GM850W`），过滤 `850W`、`1TB` 这类纯容量/功率与通用词；自动生成去掉「黑色 / ARGB」等修饰的「品牌 + 型号」检索名。型号里没有可核对的编号时不猜测、不检索。
- 查询链路：ZOL 详情页优先（散热器解热功率 / 高度 / 热管 / 塔型、电源额定功率 / 认证 / 模组 / ATX3.x、机箱限高限长 / 板型、显示器尺寸 / 分辨率 / 刷新率 / 面板）；再走 360 搜索结果摘要，命中反爬自动冷却 600 秒；360 无结果或受限时自动改用移动搜狗 / 移动百度整页兜底。
- 精确提取：按外设部件与 `periph_eval` 评分口径一致的正则提取字段；对长页面只截取型号编号前后窗口（允许 `EL 125` 这类空格），避免串到别款型号的参数；多站点给出一致值时标「多源一致」，单一来源标「单一来源」，冲突值列为备选不自动采用。
- 不编造：找不到时返回 `found=false`、`spec=""`，不改动现有规格；结果带每个字段的证据原文、站点与来源链接；缓存 7 天到 `%APPDATA%\pc_config_helper\spec_cache.json`（只缓存有结果的查询，`force` 可跳过缓存）。
- 规格合并 `merge_spec`：按 `·` 分段去重合并，数字边界独立判断（避免 `260W` 里的 `6` 误判为已有 `6热管`），已有 `2K/4K` 时不重复追加同口径分辨率。
- `scripts/price_live.py`：修复 ZOL 搜索接口中文型号查询——查询词按 GBK 编码发送，失败再退回 UTF-8，中文型号搜索不再返回空页；`CAT_PATH` 增补 `case` / `lcd`。

### 二、接口与前端

- `scripts/webui/api.py`：`periphs_payload` 每项增加 `spec_source` 与 `unrated_count`；`bootstrap` 增加 `unrated_periphs`。新增 `POST /api/action/periph_lookup`（按序号或 部件+型号 联网查询，返回规格、字段证据、来源与合并预览）、`POST /api/action/periph_apply`（只接受与最近一次查询缓存一致且确实来自该次联网结果的规格片段，伪造/过期片段拒绝写入）、`POST /api/action/periph_enrich`（后台任务，`only_unrated=true` 时只补未评级手动外设）。
- `scripts/webui/assets/app.js`：「我的外设」页头加「⇄ 一键联网补全」药丸，每张手动外设卡加「⇄ 联网补全规格」按钮与规格来源行；结果弹窗逐字段展示「多源一致 / 单一来源」标签、证据原文、来源站点与可点击来源链接、回填后规格预览，点「采用并回填」才写盘并重新评级，可「重新联网」。启动或进入页面发现未评级手动外设时，后台自动联网补全一次（每个会话同一组待补项只自动试一次，有并发保护）；概览评测明细表里「规格缺少」提示旁加「去联网补全 →」跳转。

### 三、实测与测试

- 实测散热器「瓦尔基里 黑色 EL125」查到 `260W 解热 · 双塔 · 6热管 · 高157mm`，回填后由未评级变为 8.8+ 分；显示器「雷神JQ27F210」查到 `27英寸 · 2560×1440 · 210Hz · Fast IPS`，回填后 8.6 → 8.8；电源「850W 金牌」、机箱「ATX 中塔」无具体型号编号，如实提示无法核对同款、不改动规格。
- 新增 `tests/test_spec_web.py` 17 条用例：字段提取、评分口径匹配、去重合并、型号窗口隔离、反爬页判定、型号/纯功率过滤、多源聚合、冲突备选、未找到不编造、360 空时兜底、接口回填升级评级、拒绝伪造规格、非法序号。
- 全量回归 737 passed / 20 subtests；`node --check scripts/webui/assets/app.js` 通过。

### 四、交付

- 双构建：`release\v3.2.3\PCInsight.exe` 13,236,074 B `7F82432AC3639C99…`；`PCInsight-Setup.exe` 23,365,413 B `252EB94CA8E1D33A…`；构建脚本补充 `--hidden-import spec_web`。
- 静默装机 `D:\PCInsight`，装机版 SHA256 与构建一致、FileVersion 3.2.3.0；备份保留两代（v3.2.2、v3.2.3），更早一代（v3.2.1）已删。
- README / CHANGELOG / 启动问题说明 / 最终检查 同步。


## v3.2.2（检测与外设真实化整改：不编造、不内置、不给错分）- 2026-12-30

### 起因

实机反馈：手动新增的外设评估结果不实、给分不对；一键检测和重新检测没有读到真实本机配置；「我的外设」不应内置错误外设强塞给没有该外设的用户；其余还有未落实、存在错误信息的功能。

### 一、检测真实度

- `detect_config.ps1`：显卡输出增加 `current_resolution` / `current_refresh_hz`；新增 `monitors`（EDID 显示器名 / 厂商码 / 尺寸 / 首选分辨率）与 `adapters`（物理网卡名 / 连接类型 / 是否已连接）。
- `app.run_detect()` 失败不再只写日志：每次失败把真实原因写入 `LAST_DETECT_ERROR`（脚本缺失 / 进程启动失败 / 退出码+stderr / 无输出 / 解析失败 / 结果为空），Web 检测任务与概览页原样展示。
- `app.load_last_result()`：只认同机缓存，并计算缓存年龄；超过 72 小时视为过期（`stale`）。Web 概览对过期缓存标注「缓存已过期，正在重测」并自动在后台重测一次；经典界面启动不再使用过期缓存预填。
- 手动「重新检测」失败时不冒用旧数据假装成功（清空当前配置并显示失败原因）。
- Web 概览机器快照不再用虚拟显卡顶替真实显卡；补充显示器与网卡列表。

### 二、外设不内置、不兜底，评分按规格推导

- 新增 `scripts/periph_eval.py`：统一外设规格评测与自动检测外设生成（纯标准库）。
  - 电源：额定功率 + 80PLUS 认证（优先识别「非金牌」）+ 模组 + ATX3.x / 12V-2x6，并与整机 CPU+GPU+100W 估算功耗比对（不足则封顶 4 分并说明）。
  - 散热器：解热功率 vs 本机 CPU 满载散热需求（功耗×1.1 向上取整到 10W）；高度与机箱限高比对，装不下则封顶 4 分。
  - 显示器：分辨率 / 刷新率 / 面板 / 尺寸综合判断；机箱：限高限长 + 当前散热器高度匹配；网卡：有线速率 / Wi-Fi 代际。
  - 规格缺关键项返回 `None`（未评级）并写明缺什么；键盘、鼠标、耳机、音箱、摄像头、风扇等无统一标准部件不给分。
- `app.load_peripheral_doc()` 只读用户自己的 `peripherals.json`：没有文件就是空列表，不再回退任何随包/仓库内的外设文件；`add_periph` 也不再合并内置清单。
- 系统检测到的外设自动生成：显示器（EDID 型号、尺寸、首选分辨率、单显示器时取真实显卡当前刷新率，厂商码如 TRG→雷神）与物理网卡（有线/无线、是否连接）；与手动录入项同部件同型号归一化后去重。
- `build_report.evaluate()` 外设评分改用 `periph_eval.judge`，不再读取用户自填 score、不再照搬个人备注；「已退役 / 备用」跳过；外设行允许 `score=None`（未评级）。
- 报告/雷达图/评测表兼容未评分项：不画评分条、显示「—」，不崩溃；`detect_bottleneck` 跳过未评级项。
- 经典界面「我的外设」表与 Web「我的外设」页改为展示合并后的列表、自动检测标签、规格评分与判断、自评（仅参考）与备注分开显示；自动检测项不可手动删除。

### 三、逐页纠错：去掉占位分与不一致文案

- 操作系统不再固定 6 分：Windows 11 主流支持 8.0、Windows 10 已结束官方支持 5.5、Win7/8 3.0，未检测到不评分。
- 主板不再固定 6 分：按芯片组档位（Z/X 8.5、B/H770 级 7.5、入门 H610/A620 级 6.0）评分，并与当前 CPU 插槽核对匹配，认不出芯片组不评分。
- 未收录显卡不再给 5 分占位（改为未评级，并保留「型号未收录」提示）；未检测到独显、内存容量未读取、硬盘容量未读取等情况不再给占位分。
- 性能评测标准页「核心评分」文案改为与实现一致的「四项等权简单平均，缺项或未评级不参与」。

### 四、测试与产物

- 新增 `tests/test_periph_real.py` 16 条用例：空外设不注入、自动外设生成与去重、规格评分（电源/散热/显示器/网卡/机箱/无标准部件）、自评不参与评测、未知显卡不占位、未评级报告渲染、缓存新鲜/过期标识、检测失败如实上报、外设接口自动项与删除保护。
- 全量回归 720 条用例通过，CI 干净克隆门禁保持。


## v3.2.1（外壳独立窗口隔离加固：不干扰用户日常浏览器）- 2026-12-29

### 起因

实机反馈：双击 PCInsight.exe 后借用了用户日常正在运行的浏览器，导致原浏览器里未完成的工作被关闭。本版目标是让电脑智评始终运行在自己的独立窗口内，启动、关窗、退出全过程都不触碰用户日常浏览器与其他程序，自身功能保持稳定。

### 一、进程与配置隔离

- 外壳 `launch()` 强制使用专用绝对路径 `--user-data-dir=<本地应用数据>\PCInsight\webprofile` + `--profile-directory=Default`，与系统 Edge 默认配置、登录/抓价浏览器目录三者完全分开，进程、会话、Cookie 互不共享。
- 以 `--app=<URL>` 应用窗口打开本程序页面，URL 不作为裸位置参数转发到主浏览器；关闭侧边栏、后台驻留、组件更新、云同步、扩展、遥测、崩溃气泡等无关特性，避免外壳进程回连主浏览器。
- 找不到本机浏览器时返回 None，由上层回退经典 Tk 界面，不会调用系统默认浏览器打开页面。

### 二、收尾只认自有窗口/自有 PID

- 新增按窗口句柄经 `GetWindowThreadProcessId` 反查 PID 的口径，只关闭标题 + 类名命中本程序的窗口；残留窗口先 `WM_CLOSE` 优雅关闭，等待后再只对自有 PID 逐个终止。
- 全程不按 `msedge.exe` / `chrome.exe` 进程名遍历强杀；`finally` 收尾先关自有窗口、再只终止本程序直接启动的进程，最后停本地服务并清理会话。
- 卸载脚本仍只按 `PCInsight` 进程名停止，不波及其他程序。

### 三、实测口径（真实装机版，非截图推断）

- 启动后：日常默认配置 Edge 主进程存活、原标签页与标题不变；本程序独立 `--app` 窗口标题为「电脑智评 PCInsight」，`ping / prices / periphs / tier / perf` 接口全部 200。
- 发送关闭窗口后：主浏览器仍存活、标签数不变；本程序进程与专用 profile 子进程全部退出，无残留。
- 补一条行情一致性：RTX 4070 12G 已补登记电商抓取目标，行情项全覆盖测试通过。

### 四、测试与产物

- 新增外壳隔离测试：断言专用 profile 为绝对路径、页面走 `--app=`、URL 不作裸位置参数、不带远程调试端口。全量回归 704 passed / 20 subtests。
- 产物：`PCInsight.exe` 13,161,417 B；`PCInsight-Setup.exe` 23,292,587 B，64 位 SHA256 随 Release 附件公布。

### 五、CI 工作区隔离修复

- 性能评测接口原先直接取随包目录的 `data/hardware.db`，在干净克隆上会被 SQLite 连接建成空库；改为统一走隔离的用户/临时数据库路径（`db_path()`），测试不再在仓库目录生成 `hardware.db`，CI「测试不应改动工作区」门禁通过。

## v3.2.0（窗口 DPI 换算修右侧裁切 + 八个目录功能补齐 + 令牌限流提示）- 2026-12-28

### 起因

一轮集中反馈八条：窗口不能自行调整大小；GitHub 限流要有 GH_TOKEN 提示；天梯等表格表头与数据不对齐；实时行情要更多常见配置且允许用户自己加型号、程序自己抓价；「我的外设」不能自助添加；性能评测要有权威项目与标准；硬件数据库分类与数据要补、点某条要能看详情；公开仓库不得留任何个人 / 本机 / 电商登录信息。

### 一、窗口：从「裁右边」到「可缩放」

- 根因：`--window-size` 与 `--window-position` 都按 DIP 解释，而 `_work_area()` 给的是物理像素。125% 缩放下按物理值开窗，Chromium 再乘 1.25，CSS 视口只剩 1328/1168，布局最小宽度更大，右侧那颗「检查更新」胶囊与概览第 5 张统计卡就被窗口右缘切掉。
- `_dpi_scale()` 改为先 `SetProcessDpiAwarenessContext(-4)`（退回 `shcore.SetProcessDpiAwareness(2)` → `SetProcessDPIAware`），再 `GetDpiForSystem()`，低于 96 时用屏幕 DC 的 `LOGPIXELSX` 兜底；`geometry()` 把物理工作区除以 scale 换成 DIP，按 1460×940 上限与 900 下限居中返回。实测窗口 1460×940 DIP（物理 1825×1175），顶栏与 5 张卡完整可见。
- `enable_resize()` 置 `WS_THICKFRAME(0x40000) + WS_MAXIMIZEBOX(0x20000)` 并 `SWP_FRAMECHANGED`，启动后应用；实测 `GetWindowLongW(-16)` 含这两位，外部 `SetWindowPos` 到 1500×900 成功，四边可拖。顶栏两颗圆钮 = 最小化 / 最大化，双击切换。

### 二、令牌限流

- 检查更新遇 GitHub 403 不再只弹「失败」：新增 `openTokenDialog()`，说明限流是按 IP 60 次/小时、去哪申请 token、可存 `settings.json` 或三个环境变量之一；`POST /api/action/settings` 校验（长度 ≥20、不含空格、`__clear__` 清除）后原子写 `settings.json` 并注入进程环境，立即生效。
- `F1` 帮助浮层显示当前令牌状态（`has_token` + 掩码），不显示明文。

### 三、表格对齐

- `table.fixed { table-layout: fixed }` + `colgroup` 显式列宽，`th.r/td.r`、`th.c/td.c` 带 `!important`；天梯改用后端 `FIELDS` 的 `w/a` 生成列宽，数字列右对齐、状态列居中。509 行 CPU 榜单实测表头与数据逐列同宽，不再错行。

### 四、实时行情扩容与自助添加

- 显卡新增 1 条真实核对条目：RTX 4070 12G / ¥5,000 / ZOL 参考报价，`live_url` 指向已核实的 ZOL 详情页，并同步登记到 `fetch_live.TARGETS`（后台刷新与一致性测试都过）。全库 41 → 42 项。
- 新增「自定义行情」：`POST /api/action/price_add` 先 `price_live.resolve_url(name, cat, verify=True)` 再 `fetch_price`，成功则写 `user_prices.json` 并标「ZOL 实时价」；失败允许 20~500000 元手动价，标「用户手动录入」；`price_del` 删除。行情页末尾固定「我的自定义」分类，带 `custom` 标记与来源说明。
- 反例留档：曾想把 `tier_prices.json` 直灌行情库扩 60 条，逐条核对发现大量同族最低价被当成具体 SKU 价（RX 7900 XT ¥2799、RTX 2070 Super ¥3549 之类），方案否决，只保留逐型号核实的条目——宁可少一条，不写错价。

### 五、我的外设自助增删

- `POST /api/action/periph_add`（部件 / 型号必填，长度上限 24 / 90，评分 0~10 可空，同部件同型号去重）与 `periph_del`（按序号或部件+型号）；写盘后清缓存，评分与报告立即生效。页面改成表单卡 + 卡片删除。
- 同时修掉一个真 bug：`load_peripheral_doc/save_peripheral_doc` 原在 import 时把路径固化成真实 `%APPDATA%`，测试写进了用户真实外设文件。改为 `_data_root()/_periph_path()` 动态解析，测试数据隔离。

### 六、硬件数据库合并与详情

- `db_payload()` 把天梯 2000+ 行并入（`id=tier|cat|name`，带厂商 / 名次 / 得分 / 规格），与 `db|<id>` 行同表返回 `matched / total / shown`；`GET /api/db_item?id=...` 走天梯 `detail_lines()` 或 `get_hardware + benchmarks_for`，点行弹浮层看规格与成绩。
- 天梯分页上限从硬编码 400 提到 800（路由可传 `limit`，最大 1200），CPU 509 条不再被截。

### 七、性能评测标准与本机对榜

- 新增 `PERF_STANDARDS`：CPU PassMark、显卡 3DMark Time Spy / Steel Nomad 2K、内存容量-频率-通道、硬盘顺序读写与剩余空间、整机核心评分权重，页内「评测项目与标准」卡逐条列出。
- `_perf_analysis()` 给出分项结论与依据；本机无实测成绩时 `_tier_hit()` 用去掉 `(R)/(TM)/N-Core` 等后缀与厂牌前缀后的型号在天梯里找同款，挂「公开榜单」块并标名次 / 得分 / 更新时间，不冒充本机实测。

### 八、更新链路修真空转

- `/api/action/update` 原调用不存在的 `updater.check_latest`，检查更新永远空转；改调真实存在的 `updater.check(cur, with_asset=True)`，`mode:"apply"` 时起后台任务 `_run_update_job()` → `updater.update()`。

### 九、隐私与仓库

- 全仓源码 / 文档 / 数据扫描 `DESKTOP-<主机名>`、用户目录、手机号、`cookie` 关键字：无命中；仓库与发行包不含本机配置、登录态、个人路径。
- 测试 27 项新增用例（tier 列宽对齐、db 合并天梯、db_item 详情、bootstrap window/settings、令牌往返、外设增删、perf 标准、自定义行情短名拒绝等），全量 698 passed。

## v3.1.1（修「文字看不清」的三个叠加根因 + 扫码登录回到网页面板 + 两处渲染 bug）- 2026-12-28

### 起因

v3.1.0 装机后用户反馈三条：①「新版的文字有很多看不清楚的地方」；②「怎么没有扫码登录淘宝和扫码登录京东了」；③ 淘宝 / 京东 / 拼多多 / 抖音商城有没有开放平台 API 能直接拿实时商品价。

### 一、文字看不清：三个根因叠加，逐个修掉

不是单一配色问题，而是三层东西一起压在字上：

1. **玻璃高光盖在文字上**。`.glass::after` / `.card::after` 是整块的白色反射层，没有层级约束，浅色主题下把卡片标题（「核心评分」「评测结论」「板块」）冲成白色。修法：给 `.glass` / `.card` / `.pill` 加 `isolation:isolate`，把 `::after` 的 `z-index` 设为 `-1`，高光垫到文字下面。
2. **`border-box` 白色渐变铺满整块卡面**。`.card` 和 `.hero` 原本用 `linear-gradient(... ) border-box` 想做出 1px 渐变描边——但 `border-box` 决定的是绘制区域，不是「只画边框」，这层 `rgba(255,255,255,.46→.04)` 等于给整张卡盖了层 50% 白纱：浅色下标题发白，深色下形成「上亮下暗」的灰带（截图里卡片上半部整片发灰就是它）。修法：删掉这层假描边，改成真实 `border:1px solid rgba(...)`（浅色 `rgba(96,110,160,.16~.18)`、深色 `rgba(255,255,255,.13~.14)`），背景只保留「面」的两层（径向柔光 + 主渐变，全部 `padding-box`）。
3. **字号太小、灰阶太浅**。全站 10 / 10.5px 字号提到 11px 起（`.sub` 11.5、`.item .v` 12、表头 11.5 并加 700 字重），`--text3` 一类的浅灰字改挂 `--text2`；浅色 `--text2 #414858→#3c4352`、`--text3 #646b7d→#4d5464`，深色 `--text2 #c3bfd0→#d5d1e0`、`--text3 #928ea3→#b3aec6`；浅色表头 `#3f4657→#2b3140`、`.note` `#3a4150`、`.empty` `#3d4454`、`.sub2 #41485a`；app.js 里所有内联 `var(--text3)` 换成 `var(--text2)`。

顺带把「看起来像坏掉」的几处也修了：`.chip` 未选中态在浅色下文字发灰（改挂 `--text` + 白底描边）、`.rowline` 标签（概览「行情覆盖」）改挂 `--text`、`.tag.mut` / `.pt.ok` / `.pt.warn` 浅色加深、`.empty` 统一左对齐并写清原因。

### 二、扫码登录回到网页面板

v3.0.0 换渲染层时只把八页数据搬进 Web，登录入口留在了经典界面（`--classic`），Web 上就「没有」了。本次补齐，且与经典界面共用同一份 `session_login` 凭据：

- 后端 `scripts/webui/api.py` 新增 `GET /api/login`（只回 `site / label / logged_in / saved_at`，**不回 Cookie**）、`POST /api/action/login`（`{site}`，非法站 400、已有登录窗口 409、已登录回 `already`）、`POST /api/action/logout`（非法站 400、正在登录 409）；后台线程跑 `open_login(timeout=600)` → 同一个浏览器 `fetch_shop_prices` → `merge_shop / apply_shop / _save_shop_cache` → 清报告缓存，进度复用既有任务系统；退出登录时把该站从 `shop` 快照摘掉，但已抓到价保留在行情里。
- 前端 `app.js` 行情页头加「登录淘宝 / 登录京东」两颗 `pill.shop`，`syncLoginHead()` 按登录态改文案与配色（等待扫码时「◌ 等待扫码…」呼吸动画），`doShop()` 负责登录 / 退出与任务轮询，完成后重拉 bootstrap 刷新行情。
- 测试：`tests/test_webui.py` 新增 `test_login_payload`（两站、含 `logged_in`、断言不含 cookies）与 `test_login_rejects_bad_site`（login / logout 非法 site 均 400），18 例全绿。

### 三、两处渲染 bug（顺手修掉）

- 「我的外设」页头出现 `[object Object]`：`d.cooler` 是对象，代码里 `String(d.cooler)` 直接拼进 HTML。改为取 `model / name / label`，退化为 `高 mm · W`，仍无值则显示「已记录」。
- 「性能评测」CPU 卡在没有基准成绩时只画一个「—」和一条短条，看着像坏了。改成明确空态：「本机这一项暂无公开基准成绩（G3D / Cinebench），本项不参与跑分排名；整机评分与其余部件不受影响，成绩补录后会自动出现排名。」
- 「装机进度」右栏「二手残值参考」四列挤在半屏宽里，把「显卡(在用)」折成两行。改成三列：部件 / 型号 合并一列（型号走 `.sub2` 次行），估价与说明各自留够宽度。
- **天梯/行情在打包版里读成空（真·「读取失败」）**：`scripts/webui/api.py` 用 `dirname(dirname(app.__file__))` 猜项目根，源码模式恰好等于仓库根，但打包后 `app.py` 在 `_MEIPASS\` 里，往上两级是临时目录的父级，于是 `data/tier_hardware.json` 读不到——CPU / 显卡 / 主板 / 内存 / 电源 / 散热器六类全部 0 条、行情价格 0 条。改为统一走 `app.resource_path("")`（frozen 指向 `_MEIPASS`、源码指向项目根）。实测：源码模式 509 / 513 / 406 / 289 / 249 / 150 条，价格快照 609 条，`load_errors` 为空；装机版复测同样返回完整条数。

### 四、开放平台 API 结论（未接第三方，路线不变）

四家都有开放平台，但都只开放「自家店铺 / 联盟推广位」的数据，没有「任意第三方 SKU 实时价」的公开接口：淘宝 `taobao.item.seller.get` / `items.onsale.get` 需店铺授权；京东 JOS `jingdong.item.get` 需 POP 店铺，京东联盟 `jd.union.open.goods.detail.query` 返回推广价且不含实时库存；拼多多 `pdd.goods.detail.get` 需店铺授权（商家自研 / 服务商）；抖店 `product.detail` 需 access_token（自家店铺）。因此电脑智评继续走「本机已登录浏览器 + 真实商详 SKU 价」路线——这也是唯一能拿到任意第三方 SKU 当日价的方式，代价是要限速、遇验证码即停、绝不伪造价格。

### 验证

- `tests/test_webui.py` 18 例全绿；示例机（`tests/support.py` 的 `CONFIGS["D"]` 虚构配置）起本地服务，用 Playwright（`channel=msedge`，有头 = 真实 GPU）把八页 × 深/浅两主题逐页截图核对：卡片无白纱 / 无灰带，标题与表头均为深色或亮色可读，`[object Object]` 消失，CPU 空态与残值表正常。
- 双构建 → 静默装 `D:\PCInsight` → 刷桌面快捷方式 → 备份保两代（第三十二 / 三十一次）→ SSH 推 `main` → Release v3.1.1。
## v3.1.0（修复「读取失败」与窗口裁切，界面改成液态玻璃质感版）- 2026-12-28

### 起因

v3.0.0 发出去后，本机打开 `D:\PCInsight\PCInsight.exe` 出现大面积「读取失败：…」，八个页面几乎都取不到数据；同时用户反馈界面「太素」、不像液态玻璃该有的质感。

### 根因（已定位，不是猜测）

Edge 159 启动 `--app` 时会做一次 compat-layer relaunch：命令行里带 `--edge-skip-compat-layer-relaunch`，**最初那个 msedge 进程立刻退出，真正的窗口由新进程接管**。旧 `shell.run()` 用 `Popen.poll() is not None` 判「用户关窗」，于是启动一两秒就把本地服务 `stop()` 了；窗口已经由新进程接管、静态资源早就加载完，之后每个 `/api/*` 都是连接被拒 → 前端 catch 到 `TypeError: Failed to fetch` → 逐页「读取失败」。实证：后端日志里两次启动后无任何错误、九个接口用探针单独跑全部 200 且数据齐全，但 `Get-Process PCInsight` 已消失、端口拒绝连接，而 msedge 进程仍带着 `--app=http://127.0.0.1:55965/?t=…` 的命令行在跑。

### 修复

- `scripts/webui/shell.py` 重写生命周期为「窗口在则服务在」：`EnumWindows` + 类名 `Chrome_WidgetWin_1` + 标题含「电脑智评」双重判定窗口；窗口消失连续 8 次（约 5s）才收摊；从未出现窗口且浏览器进程退出超 20s 回退经典界面，45s 超时放弃。
- 单实例复用：会话文件 `%LOCALAPPDATA%\PCInsight\session.json` 记 `{port, token, pid, at}`，第二次双击先 `/api/ping` 验证，活着就直接开窗指过去，不起第二个后端；旧端口已死则先关掉残留窗口再起新服务。
- `api.py` 新增 `/api/ping` 心跳（只回 version + uptime，不触发检测、不读盘）；`index.html` 的错误兜底不再把标题改成纯错误文案（保住窗口标题判定），并加 `#offline` 断线横幅；`app.js` 的 `api()` 拆成 `request()` + 重试（网络类/5xx 重试 2 次），新增 20s 一次的保活探测与「重试」按钮。
- 窗口几何修正：Chromium 的 `--window-size` / `--window-position` 用的是 DIP，本机 125% 缩放下按物理分辨率算会把窗口撑出屏幕（右侧「检查更新」被裁、底栏半个不剩）。改为先 `SetProcessDPIAware` + `GetDpiForSystem` 取缩放，再把可用区域换算成 DIP 计算并居中。

### 界面（液态玻璃质感版）

- 底色不再是一块纯色：深色走紫→青极光 + 暗角，浅色走淡紫→薄荷→米白斜向色雾，并叠一层 160px 噪点做磨砂颗粒。
- 卡片：四段渐变面 + 1px 渐变描边（`padding-box` / `border-box` 双背景）+ 顶部发丝线 + 左上 52px 渐变高光 + 三层柔影，hover 上浮 2px。
- 图标：导航与机器速览全部换成内联 SVG（8 页 + CPU/显卡/内存/主板/系统），不再用 `◉▤▢` 这类几何字符——YaHei 缺字时会渲染成空白方块。
- 概览页新增五格机器速览条（处理器 / 显卡 / 内存 / 主板 / 系统，分色图标块），结论卡补「下一步」升级方向（按插槽、功耗限长、内存通道给出，不做跑分承诺）；导航加数量徽标（行情 41 / 外设 10）。
- 窄窗口收紧：≤1366px 缩小导航宽与顶栏间距、实时价药丸省略号截断；≤1180px「检查更新」收成图标按钮，右缘不再被裁。
- 浅色主题：表格表头与次级文字统一压深（`th` #4d5568、`--text2` #414858），保证小字对比度。
- 数据区对比度（二次修正）：卡片半透明会把左上极光透上来，深色下表格首列被冲成灰白、表头几乎看不清；现在表格自己垫一层底（深色 `rgba(11,14,23,.66→.48)`、浅色 `rgba(255,255,255,.62)`），表头改成近乎不透明并把 `z-index` 提到 6，深色表头文字提到 #b9b5c8。行情/数据库/天梯/装机进度四张表都受益。
- 口径说明排版：`口径` / `取价口径` 这类成段小字原来复用 `.eyebrow`（10.5px 灰、大写字距），读起来像盖章小字；改走 `.note`（11.5px / 行高 1.9，深色 #cbc7da、浅色 #4a5162），整段可读。
- README 四张截图重拍为 v3.1.0 版式（仍是 `tests/support.py` 的虚构示例机型，无本机数据）。

### 测试

- 窗口几何用例改成按假想屏验算（125%@2560×1390 与 100%@1024×768 两套）：CI 的虚拟屏只有 1024×768，旧用例写死 `w>=1080` 必挂，首轮 CI 就是这样红的；现在只断言「不出屏、不小于下限」。
- 新增/调整 `tests/test_webui.py`：静态资源不得引用外网地址一条放行 `http://www.w3.org/2000/svg`（SVG 命名空间标识，不发请求），其余 16 例原样；全量 **692 passed + 20 subtests passed**（38 文件，77.5s，0 跳过）。

### 实测（本机 2026-12-28）

- 双构建：`PCInsight.exe` 13,099,758 B / SHA256 `4FFF3621E05350587B4CB400CEBC13D55B3A112BC425638463B53C3E2B0EB487`；`PCInsight-Setup.exe` 23,230,421 B / SHA256 `C7435E6E7F5F4BA7EEB5F9BF7D800D98569E76780D258CD9319551E87357B0E3`；FileVersion 3.1.0.0。
- 源码模式端到端：起服务 22s 后进程仍在、`/api/ping` 回 `v3.1.0 uptime 26.5`，九个接口全 200（行情 41 项、外设 10 项、天梯 509 款 CPU、性能评测 completeness 正常）；关窗后 4.6s 进程退出、会话文件自动清理。
- 装机 `D:\PCInsight` 静默安装完成，装机件 FileDescription「电脑智评 PCInsight V3.1.0（液态玻璃质感版：修复读取失败、窗口铺满、界面重绘）」；纯净启动（先清会话与残留窗口）22s 后两进程存活、`/api/ping` 回 `v3.1.0`、`/api/bootstrap` 12 项评测 / 10 项外设，十个接口全 200；窗口标题与页脚均显示 v3.1.0，未见任何「读取失败」；关窗 5.7s 进程归零、会话清理、无残留窗口。
- 深浅两套主题各截屏核验：窗口完整落在屏幕内（顶栏「检查更新」「生成报告」可见，右列「行情覆盖」完整），正文与表格无裁切。
- 备份保留两代：第三十一次（本次重建件）、第三十次（14:31 那版 v3.1.0）；v3.0.0 与 v2.6.20 的旧备份已删。桌面快捷方式指向 `D:\PCInsight\PCInsight.exe`。

### 已知边界

- 「窗口在则服务在」靠窗口标题判定：若系统把窗口标题改得完全不含「电脑智评」，外壳会在约 5s 后收摊；页面脚本的错误兜底已特意保留标题里的品牌名。
- 复用上一轮服务时，第二个进程开完窗就退出（这是设计），服务由第一个进程持有；要彻底重启请先关窗。
- 玻璃效果仍依赖系统「透明效果」与显卡能力，远程桌面下会退化成半透明纯色，功能不受影响。

## v3.0.0（界面换成 Chromium 渲染的液态玻璃版式：Web 外壳 + 本机回环服务）- 2026-12-28

### 起因

界面质感在 Tk 上到顶了：系统原生标题栏、ttk 下拉框 / 输入框 / 表格内部无法圆角，`Frame` 恒不透明、`Canvas` 没有画面模糊，所以「真玻璃」——背景模糊 + 饱和、1px 高光边、浮层阴影——在 Tk 里画不出来。v3 不再自绘界面：改用系统已装的 Chromium（Edge / Chrome）以 `--app` 应用窗口渲染前端，Python 只负责本机服务与数据。

### 改动

- 新增 `scripts/webui/`：`server.py`（只监听 `127.0.0.1` 的 HTTP 服务、随机端口、一次性令牌）、`api.py`（8 个页面接口 + 后台任务 + 缓存）、`shell.py`（浏览器定位、窗口几何、启停生命周期）、`assets/`（`index.html` / `app.css` / `app.js` / `favicon.svg`）；新增 `scripts/app_v3.py` 启动入口，`--classic` 回退经典 Tk 界面。
- 前端为一套玻璃设计系统：三段渐变面（162°）、`backdrop-filter: blur(28px) saturate(185%)`、1px 高光边 + 顶部 14px 发丝线、`inset` 内高光、20px 卡片圆角与 999px 药丸、hover 提亮 1px 上浮、active 缩放；底层三枚低频光斑承载透出；深色（深海军蓝）/ 浅色（雾蓝白）双主题，`localStorage` 记忆并支持 `?theme=dark|light`。
- 八个目录页全部搬到 Web：概览与评测、实时行情（分类切换 + 价格性质 + 来源 + 另站对照 + 涨跌）、我的外设、升级方案（预算 / 用途）、装机进度、硬件数据库（搜索 + 品牌筛选 + 详情字段）、硬件天梯（六类榜单 + 搜索 + 品牌）、性能评测（分项成绩 + 配对样本位置 + 场景适配）；检测 / 刷新行情 / 生成报告 / 检查更新四个动作照旧走原后端。
- 安全面：服务只监听回环、`/api/*` 与 `/report/*` 必须带令牌（只在进程内存，也接受 `?t=`），静态资源不带令牌也不含数据；`Cache-Control: no-store`；关窗即停服务、进程归零无残留。
- 修掉实施中暴露的真实缺陷：`tier` 子模块用 `__import__("tier.data")` 取到的是包（`AttributeError`）→ 改 `importlib.import_module`；`perf_eval` 的配对样本 `primary` 只挂在家族里不在顶层 → 改「顶层优先，否则取第一个有值的家族」；打包后 `webui/assets` 路径与 `--add-data` 目标不一致 → 改多路径探测；`app.js` 一处引号不配对导致 `SyntaxError`（`node --check` 定位）；页脚复用 `.bar` 类名被进度条样式压成 7px → 改 `footbar`。
- 修掉硬件库口径：Web 接口原先直接读随包 `data/hardware.db`，打包后读不到用户已增补的数据、源码模式还会把库建进仓库（CI 工作区污染门禁）。改为与经典界面同口径——用户库优先、首次运行从随包库复制或按种子建库，并支持 `PCINSIGHT_DATA_DIR` 隔离；新增 1 例回归锁 `test_db_stays_out_of_repo`。
- 构建链：`build.ps1` / `build_installer.ps1` 入口改 `scripts/app_v3.py`，新增 `--add-data scripts\webui\assets;webui\assets` 与 9 个 `--hidden-import`（`webui.server/api/shell`、`tier.data`、`build_report`、`perf_eval`、`hardware_db`、`plan_prices`、`bench_live`）；两个脚本改为 UTF-8 **带 BOM**（PowerShell 5.1 按 GBK 解码无 BOM 文件会打乱中文并吞引号，导致 `--add-data` 参数丢失、构建直接失败）。
- 新增 `tests/test_webui.py`（16 例）：静态资源齐全、**界面不得引用任何外网地址**、令牌鉴权 403、目录穿越拦截、行情 / 外设 / 数据库 / 天梯四接口返回真实结构、`--version` 子进程兼容。
- 版本号 3.0.0 同步 `scripts/app.py`、`installer/installer.py`、两份 `assets/version_info*.txt`、`build.ps1` / `build_installer.ps1`、README、CHANGELOG、BUILD.md、启动问题说明、最终检查。
- 未新增任何第三方运行时依赖：仍只用 Python 标准库 + 系统自带 PowerShell + 复用系统浏览器。

### 实测（本机 2026-12-28）

- 全量单测 **692 passed + 20 subtests passed**（38 个文件，约 75s，0 跳过）；新增 16 例。
- 双构建：`PCInsight.exe` 13,077,484 B / SHA256 `C955AAC1FD705F2176B8DA8C177A95E024BA5CC540EC5F0AD533088E28BC9FF5`；`PCInsight-Setup.exe` 23,208,817 B / SHA256 `95776AB02CEA33173B8E26860D0B0CE4EC40E97E0161694062ECA0B2A0F70503`；FileVersion 3.0.0.0。
- 8 页在真实服务 + 无头 Edge 下逐页渲染验收（浅色 / 深色各一轮），四张 README 截图用虚构示例配置渲染（不含本机信息）。
- 装机 `D:\PCInsight` 静默安装完成，装机件 FileDescription 为「电脑智评 PCInsight V3.0.0（全新液态玻璃界面：Web 外壳 + 本地服务）」；启动实测 exe 进程存在、Edge 应用窗口打开、关闭窗口后进程归零；备份保留两代（第二十八次 v2.6.20、第二十九次 v3.0.0）。
- 提交 `7d26dab`（v3.0.0 主体：`scripts/webui` + `app_v3.py` + 前端 + 测试 + 文档）与 `c871f83`（硬件库口径修复 + 重建哈希回填），SSH 推送 main（`6bdaccf..c871f83`）；CI run `52213366405` `completed / success`（首轮 `52212537724` 失败：一条用例断言依赖本机库记录数、另一条把 `data/hardware.db` 建进仓库，已在本轮修复并加回归锁）。
- Release **v3.0.0** 已发布并成为 latest（v2.6.20 转普通）；两资产远端 digest 与本地逐字节一致——exe `sha256:c955aac1…28bc9ff5`、setup `sha256:95776ab0…a0f70503`；装机 `D:\PCInsight` 与桌面快捷方式指向不变，备份保两代（第二十九次已用重建件刷新）。

### 已知边界

- 天梯收藏 / 联动对比 / 目标价提醒、外设逐条编辑、部分 CSV 导出仍在经典界面（`--classic`），Web 界面未迁移。
- 界面依赖本机 Chromium 内核浏览器；缺失时回退经典界面，两者数据一致。
- 主题色仍用既有靛蓝系，未改品牌色。

## v2.6.20（内部治理：清理未用代码与已合并开发分支）- 2026-12-25

### 起因

上一轮收口后静态审计发现 `app.py` 仍有 4 处未被引用的局部变量；本地还残留 7 个已全部合入 main 的早期开发分支。本轮为纯内部治理，不改用户可见行为、不改任何口径与数据。

### 改动

- 清理 `scripts/app.py` 4 处确认无引用的局部变量（滚动条几何计算、行情对照行、外设状态菜单、外设导入预览）；删除后对应函数行为不变。
- 删除 7 个已合入 main 的本地 `dev/270-*` 分支；远程仅 `main`，无远端残留。
- 既有保留项未动：`build_report` 再导出符号、`benchmark_import` 包副作用导入、`perf_eval` 两条历史保留局部、动态调色板 `C_*` 全局名（pyflakes 已知误报）。
- 评分、价格口径、在线更新、电商登录、数据模型与界面均未改动；未新增第三方依赖。
- 版本号 2.6.20 同步 `scripts/app.py`、`installer/installer.py`、两份 `assets/version_info*.txt`、`build.ps1` / `build_installer.ps1`、`.github/ISSUE_TEMPLATE/bug_report.yml`、README、CHANGELOG、BUILD.md、启动问题说明。

### 实测（本机 2026-12-25）

- 全量单测 **676 passed + 20 subtests passed**（约 71s，0 跳过）；本轮无新增用例。
- 双构建：`PCInsight.exe` 12,953,329 B / SHA256 `50F246FAF0D8F44C129A4CF012DF6EC538CFA0C7F81F2A50088C7403C3EBBDB9`；`PCInsight-Setup.exe` 23,085,647 B / SHA256 `F42C072862714BA1687272EBDBC974F823AA453FDDA4E385B3DA13C1571B8DA1`；FileVersion 2.6.20.0。
- 装机版 `--version` 打印 `v2.6.20`，`--selftest` exit=0，`ok=true`，报告 68,743 字符，硬件库 34 记录；装机件与发布件逐字节一致，桌面快捷方式指向 `D:\PCInsight\PCInsight.exe`，备份保留两代（第二十七次 v2.6.19、第二十八次 v2.6.20），第二十六次 v2.6.18 已删。
- 提交 `fffd0ac`（11 文件，+57 / −38），SSH 推送 main 成功（`2c61c9d..fffd0ac`），CI run `51746277583` `completed / success`；Release v2.6.20 已发布并成为 latest，远端 digest 与本地逐字节一致。

### 已知边界

- 本轮未纳入：温度 / 驱动 / 功耗墙评测规则、报告与 GUI 双口径对齐、`app.py` 拆包、真实本地压测、历史跑分对比、第三方依赖引入——均留作后续独立迭代。

## v2.6.19（磁盘健康度与分区剩余空间接入评测规则）- 2026-12-25

### 起因

检测脚本早已采集磁盘 `health` / `op_status` 与各分区 `size_gb` / `free_gb`，但性能评测的规则型瓶颈只用到磁盘类型，健康度与剩余空间没有进入评测；报告表虽展示健康度，评测结论与复制摘要里也没有对应判断。本轮把这两项已采集数据接入评测规则，离线、确定性、不引入新依赖。

### 改动

- `scripts/hardware_db/perf_eval.py` `_storage_info`：解析磁盘健康度 / 运行状态，并汇总固定盘分区容量、剩余容量与空闲占比，取最紧分区作为空间判定依据。
- 新增两组规则（沿用既有规则结构：结论 / 依据 / 来源 / 可能误判）：
  - **磁盘健康度**：`Unhealthy / Failed / Degraded` 判高风险并建议先备份；`Warning` 判中等警告；`Healthy` 给正常结论；缺字段或「未知」保持 unknown，不臆断为正常。
  - **分区剩余空间**：最紧分区空闲 < 15% 或 < 15GB 判偏紧；其余给充足结论；无分区数据保持 unknown。
- 规则口径：健康度 / 空间均来自本机检测，标注为本机配置条件，不冒充实测基准；未取得数据时保持 unknown，不推算。
- 评分、价格口径、在线更新、电商登录与数据模型均未改动；未新增第三方依赖。
- 版本号 2.6.19 同步 `scripts/app.py`、`installer/installer.py`、两份 `assets/version_info*.txt`、`build.ps1` / `build_installer.ps1`、`.github/ISSUE_TEMPLATE/bug_report.yml`、README、CHANGELOG、BUILD.md、启动问题说明。

### 实测（本机 2026-12-25）

- 全量单测 **676 passed + 20 subtests passed**（约 70s，0 跳过）；新增 `tests/test_storage_rules.py` 11 条覆盖健康度正常/警告/异常/未知、剩余空间偏紧/充足/无分区及规则字段契约。
- 双构建：`PCInsight.exe` 12,955,494 B / SHA256 `209AB6EE233957B005E0954D8A1ACA3F7F0687E6FBD92715E1692A92AECC77EC`；`PCInsight-Setup.exe` 23,086,430 B / SHA256 `874D8035001105F8D453DB34D86ED5791A77497F77BFF2D94137B8396720C757`；FileVersion 2.6.19.0。
- 装机版 `--version` 打印 `v2.6.19`，`--selftest` exit=0，`ok=true`，报告 68,743 字符，硬件库 34 记录 / 21 基准；装机件与发布件逐字节一致，桌面快捷方式指向 `D:\PCInsight\PCInsight.exe`，备份保留两代（第二十六次 v2.6.18、第二十七次 v2.6.19）。

### 已知边界

- 健康度为系统存储聚合结果，不等同具体 SMART 重映射 / 坏道项；空间判定只看固定盘分区容量，不评估写入速度与盘体老化。
- 本轮未纳入：真实本地压测、历史跑分对比、P2 阶段 `app.py` 拆包、是否引入第三方依赖（如 psutil）——均留作后续独立迭代。
- 既有边界不变：电商实时价依赖本机已登录浏览器，验证码 / 登录态过期当场停止不伪造价格；GitHub 匿名 API 限流 403 不改代码。

## v2.6.18（浅色主题文字可读性优化：次级灰字与语义色加深至 WCAG 达标）- 2026-12-25

### 起因

浅色主题下部分次级说明灰字与绿 / 蓝 / 橙语义色偏淡，在浅卡片 / 浅底上对比度只到 AA 大字档，正常字号偏小、偏灰。本轮只收口浅色主题可读性，不动行情口径、数据模型、在线更新与深色主题。

### 改动

- 浅色调色板加深（`scripts/app.py` `PALETTES["light"]`）：
  - 次级灰阶 `SUBTLE / FAINT / FAINT2 / HINT` 与禁用前景 `DISABLED_FG` 整体加深，常规字号说明文字在浅色底上对比度达到 ≥4.5；
  - 语义色 `GREEN / ACCENT / ACCENT2` 适度加深，浅色底上的状态字、链接与徽章对比度提升；主强调色按钮白字对比度同步复核（白字 ≥4.5）。
- 两处右键菜单补主题配色：原先第二处外设状态菜单未指定背景 / 前景 / 悬停色，浅色下跟随系统默认；现与第一处菜单一致，按当前主题取 `C_CARD2 / C_TEXT / C_ACCENT / C_ON_ACCENT`。
- 深色主题字典与逻辑未改动；主题切换映射按调色板键名自动跟随新浅色值。
- 版本号 2.6.18 同步 `scripts/app.py`、`installer/installer.py`、两份 `assets/version_info*.txt`、`build.ps1` / `build_installer.ps1`、`.github/ISSUE_TEMPLATE/bug_report.yml`、README、CHANGELOG、BUILD.md、启动问题说明。

### 实测（本机 2026-12-25）

- 全量单测 **665 passed + 20 subtests passed**（约 68s，0 跳过）。
- 浅色主题逐页渲染探针：常规文字控件对比度全部 ≥4.5，仅 1 个装饰性蓝色徽标落在 4.12（非正文，保留）；深色主题回归截图复核无错色。
- 双构建：`PCInsight.exe` 12,950,167 B / SHA256 `BE1F6B25111123A76B784B591F402CF0AFAFB81B4442C89814D009CFF919BA7D`；`PCInsight-Setup.exe` 23,081,826 B / SHA256 `349F8046B688395C373E61264E8022B42A39E7D4CADC0D51BA4305ED7B8D75B6`；FileVersion 2.6.18.0。
- 装机版 `--version` 打印 `v2.6.18`，`--selftest` exit=0，`ok=true`，报告 68,743 字符，硬件库 34 记录 / 21 基准；装机件与发布件逐字节一致，桌面快捷方式指向 `D:\PCInsight\PCInsight.exe`。

### 已知边界

- 本轮未纳入：真实本地压测、历史跑分对比、P2 阶段 `app.py` 拆包、是否引入第三方依赖（如 psutil）——均留作后续独立迭代。
- 既有边界不变：电商实时价依赖本机已登录浏览器，验证码 / 登录态过期当场停止不伪造价格；GitHub 匿名 API 限流 403 不改代码；ttk 原生控件内部无法圆角，阴影为分层矩形模拟。

## v2.6.17（内部加固：缓存写盘失败补日志 + 静态清理未用导入与死代码）- 2026-12-25

### 起因

深度自检（异常静默捕获审计 + 静态检查 + 同类开源对标）后收口 P0 质量加固。本轮不做新功能、不动价格口径、不碰界面与数据模型，只修两处被静默吞掉的写盘失败，并清理无引用的导入与死代码。

### 改动

- 异常日志补齐：
  - `scripts/bench_live.py`：在线基准缓存 `save()` 写盘失败由静默 `return None` 改为先 `log_exception(...)` 记录再返回，缓存写入异常不再被吞掉。
  - `scripts/app.py`：实时行情缓存 `_save_live_cache()` 写盘失败由 `pass` 改为 `LOG.debug(..., exc_info=True)`，保留堆栈便于排查。
- 静态清理（pyflakes 核对，零行为变化）：
  - 删除 12 个文件中确认无引用的标准库导入（`json / os / sys / datetime / scrolledtext / messagebox` 等）与两条未被引用的局部死赋值、一处无占位符的 f-string 前缀。
  - 保留项经复核后不动：`build_report` 再导出给 `app.py` 调用的 `ram_type_name / ram_speed`；`benchmark_import` 包副作用导入；评分敏感模块 `perf_eval` 内两个未读局部变量；`app.py` 内几处边际收益低的敏感死局部。
- 治理文档：新增 `CONTRIBUTING.md`（开发环境、自测、口径、提交约定）、`SECURITY.md`（安全策略与上报范围）、`.github/PULL_REQUEST_TEMPLATE.md`；README 参与贡献段改为链接到这两份文档。
- 版本号 2.6.17 同步 `scripts/app.py`、`installer/installer.py`、两份 `assets/version_info*.txt`、`build.ps1` / `build_installer.ps1`、`.github/ISSUE_TEMPLATE/bug_report.yml`、README、CHANGELOG、BUILD.md、启动问题说明。

### 实测（本机 2026-12-25）

- 全量单测 **665 passed + 20 subtests passed**（约 68s，复跑 0 跳过；首轮偶发 1 个 skip 复跑即消，属已知偶发）。
- 双构建：`PCInsight.exe` 12,950,202 B / SHA256 `2CEC40483F9AA34B6FB2C7A07D040C93498B2ABDD19DEC9D49224D2A1E3F1397`；`PCInsight-Setup.exe` 23,082,751 B / SHA256 `F8DFB03E50F2DFF05CBFB2293940ACD3AB9530F430EA77632EB29736898FFD08`；FileVersion 2.6.17.0。
- 装机版 `--version` 打印 `v2.6.17`，`--selftest` exit=0，`ok=true`，报告 63,428 字符，硬件库 34 记录 / 21 基准；装机件与发布件逐字节一致，桌面快捷方式指向 `D:\PCInsight\PCInsight.exe`。

### 已知边界

- 本轮未纳入：真实本地压测、历史跑分对比、P2 阶段 `app.py` 拆包、是否引入第三方依赖（如 psutil）——均留作后续独立迭代。
- 既有边界不变：电商实时价依赖本机已登录浏览器，验证码 / 登录态过期当场停止不伪造价格；GitHub 匿名 API 限流 403 不改代码；ttk 原生控件内部无法圆角，阴影为分层矩形模拟。

## v2.6.16（界面质感重构：暖色低对比主题 + 真圆角药丸按钮 + 卡片浮层阴影）- 2026-12-24

### 起因

用户反馈现有界面「不够软糯、缺质感」，要求真圆角、药丸按钮、卡片浮层阴影，整体界面有质感。
本轮只做前端视觉与交互收口，行情取价口径、电商登录、在线更新、数据模型均未改动。

### 改动

- 配色：深色/浅色两套调色板整体改为暖色低对比（深色暖炭灰、浅色暖米白，强调色降饱和），间距与行高联动放宽，降低长时间查看的对比度疲劳
- 自绘共享组件（集中在 `scripts/app.py`）：
  - `RButton` 药丸按钮：primary/ghost/soft/danger 四种角色，含悬停/按下/禁用态，禁用时箭头光标；接口兼容旧 `tk.Button` 用法，旧调用点无需改动
  - `RoundedCard` 圆角卡片：外层 Frame 可 pack，内容挂 `inner`，两层假阴影叠出浮层
  - `NavButton` 左侧导航圆角 chip；`RChip` 圆角药丸标签/筛选 chip
- 交互：主题切换时 SlimScroll/RButton/RoundedCard/NavButton/RChip 就地 `refresh()` 重绘；Treeview tag 按新主题逐条换算；顶部行情标签、状态标签与筛选 chip 圆角统一
- 缺陷修复：
  - 自绘控件 `redraw()` 内部回 `configure()`、`configure()` 又回调 `redraw()` 的相互递归，导致 GUI 启动/测试挂起；`redraw` 内尺寸/光标只走原生 `super().configure()`，外部显式 `configure` 才走自绘重绘
  - 浅色主题 chips 画布底色未跟随父级/主题，圆角药丸四周露出深色方形残边；`RChip` 新增 `_parent_bg()`，构造与 `refresh` 时先取父级底色再 `redraw`
- 测试兼容：`tests/gui_harness.py` 把 `RButton` 视同 `tk.Button`；`tests/test_gui_plan_price.py` 方案标题查找递归适配新卡片嵌套
- 版本号 2.6.16 同步 `scripts/app.py`、`installer/installer.py`、两份 `assets/version_info*.txt`、`build.ps1`/`build_installer.ps1`、`.github/ISSUE_TEMPLATE/bug_report.yml`、README、CHANGELOG、BUILD.md、启动问题说明

### 实测（本机 2026-12-24）

- 全量单测 **665 passed + 20 subtests passed**（约 68s）；GUI 四文件 70 项全过
- 双构建：`PCInsight.exe` 12,954,081 B；`PCInsight-Setup.exe` 23,086,443 B；装机版 `--version` 打印 `v2.6.16`，`--selftest` exit=0，报告 78,248 B
- 深浅两套主题、八个目录页截图核验：药丸按钮/圆角卡片/导航 chip 圆角干净，浅色 chips 四角无残边；探针先沙箱 APPDATA 并停掉启动即检测/联网动作，不碰本机外设库与真实行情缓存
- 已知 Tk 边界：窗口最外圈是系统原生标题栏；ttk Combobox/Entry/Treeview/Notebook 内部无法圆角，只能落在圆角卡片内；阴影为分层矩形模拟，非高斯模糊；无渐变

## v2.6.15（行情扩容：电源板块 + 17 条新档位，实时刷新覆盖到位）- 2026-12-24

### 起因

行情库只有 6 板块 24 项，显卡只有 5060/5060Ti/5070/5070Ti/9070/9070XT 这几张卡，
CPU 缺 12400F/13400F/13700KF/7800X3D/9700X/Ultra 系列，内存只有内存条，
**电源整块没有**，装机方案里选电源只能看外置备注。用户要求「扩展更多行情配置」。

### 改动

- `data/prices.json`：6 板块 24 项 → **7 板块 41 项**（`meta.updated` 2026-12-24）
  - 显卡 +3：RTX 5090 32G ¥24,399、RTX 5080 16G ¥8,299、Arc B580 12G ¥2,049
  - CPU +7：i5-12400F 盒装 ¥1,169、i5-13400F 盒装 ¥1,699、i7-13700KF 盒装 ¥3,700、
    AMD 7800X3D 盒装 ¥3,099、AMD 9700X 盒装 ¥2,849、Ultra 9 285K 盒装 ¥4,699、
    Ultra 5 250K Plus 盒装 ¥1,699
  - 内存 +2：DDR4 3200 16G (8G×2) 套条 ¥359、DDR5 6400 16G x2 (32G) 套条 ¥999
  - **新增「电源」板块 5 条**：航嘉 WD650K ¥499、利民 TG650 ¥399、海韵 FOCUS GX-750 ¥999、
    微星 MPG A850GS ¥649、利民 TG850 ¥559
  - 每条都带 `live_url`（当次逐页核对过的 ZOL 详情页）、`price_basis`、`zol_ref`；
    新条目没有历史样本，`low/high` 留空（界面渲染成 —），不编历史价
- `scripts/fetch_live.py`：`TARGETS` 从 17 个扩到 30 个，新增型号全部带已核实的详情页路径 →
  后台「刷新实时行情」与启动静默刷新会一并抓这些新条目；`_list_detail_urls` 的路径白名单补 `power`
- **修掉一处串仓**：`DDR4 16G 单条` 原先挂着 `/memory/index1403967.shtml`，而该页是
  「金百达银爵 16GB（2×8GB）DDR4 3200」套条（¥359）——后台刷新会把套条价写到单条上，
  详情也会链到错的 SKU。现已解除该映射、清掉条目上的错链接字段，单条恢复为基线价并注明未取到可核实页
- `scripts/price_live.py`：`CAT_PATH` 补 `psu→power`、`ssd→ssd`、`cooler→cooler`，
  方案报价刷新按分类过滤，不再跨类误配
- `scripts/fetch_shop.py`：`SHOP_QUERY` 同步补齐 17 条电商检索词（扫码登录淘宝/京东后新条目也能抓实时价）
- `scripts/page_actions.py` / `scripts/refresh_prices.py`：`low/high/cur` 为 `None` 时
  CSV 导出、命令行清单一律输出空/—，不再出现 `None`
- 新增 `tests/test_price_targets_consistency.py`（5 条）：型号必须在库、条目 `live_url` 必须与
  刷新目标一致、不同型号不许共用同一详情页、`cur` 合法、板块名不重复
- `tests/test_tier_live_prices.py`：把写死的 2026-12-22 改成「今天」，避免行情库基线日推进后
  「同日电商价压过媒体价」退化成跨日比较而误报
- 版本号 2.6.15 同步 `scripts/app.py`、`installer/installer.py`、两份 `assets/version_info*.txt`、
  `build.ps1` / `build_installer.ps1`、`BUILD.md`、`启动问题说明.md`

### 实测（本机 2026-12-24）

- 取价：17 条新条目全部来自 ZOL 详情页 `<b class="price-type">`，并且**逐页核对了标题**与型号一致
  （例：`NVIDIA RTX 5090` ¥24,399、`Intel 酷睿 Ultra 9 285K` ¥4,699、`海韵FOCUS GX-750` ¥999）
- 主动放弃的两条：`DDR5 6400` 搜索命中的是「威刚万紫千红 8GB DDR5 4800」（页面 1,199 元与该 SKU 不符）、
  `RX 9060 XT / RX 9070 GRE / 245K / 265K / 1TB·4TB NVMe / FC140 / EL125 / AK620`
  ZOL 搜索与榜单均无可核对页面 —— 按「宁可缺价不拿错价」不写库
- 界面探针（沙箱 APPDATA，不碰本机外设库）：分类下拉 8 项含「电源」；全部 48 行（7 个分类标题 + 41 条）；
  筛「电源」得 1 标题 + 5 条；排序/详情文案正常；CSV 41 行、0 处 `None`
- 装机版 v2.6.15 启动实测：标题栏 `电脑智评 PCInsight v2.6.15`，右上角「行情：7 类 · 41 项 ｜ 基线 2026-12-24」，
  表内已见 `RTX 5090 32G ¥24,399`；`--selftest` exit=0，报告 72,021 B（含 ¥24,399 / 航嘉 WD650K / 利民 TG850）
- 单测 **664 条通过 + 1 跳过 + 20 个子测试**（新增 7 条）

## v2.6.14（行情排序 + 天梯导出与联动比价）- 2026-12-23

### 起因

接着上一轮补完八个页面的动作后继续盘，剩下两处「看得到、拿不走」：

- 实时行情只能按行情库自己的顺序看，想找最便宜的那张显卡得自己一行行扫；
- 硬件天梯看到某个型号想核对现价，只能自己切回行情页再手敲关键字；
- 天梯本身没有导出，也没有「复制完整型号」（表格里的型号按列宽截断过）。

### 改动

- `scripts/page_actions.py`：新增 `PRICE_SORTS` / `price_value` / `sort_pairs`，`price_items` 增加 `sort` 参数；
  排序在**分类内部**进行，分类小标题仍成段；缺价条目排在所属分类末尾，不参与跨分类乱序
- 实时行情：筛选条新增「排序」（默认 / 价格低→高 / 价格高→低 / 名称），导出 CSV 跟当前排序一致
- 硬件天梯：新增「导出榜单」「复制型号」；双击榜单行 → 切行情页并按型号筛选比价
  - 导出按界面列生成（名次 / 型号 / 价格 / 基线 / 30天低 / 各分类规格列），型号列用全名不截断，UTF-8 BOM
  - 天梯用全名（带 GeForce / NVIDIA 前缀），行情库多为短名：跳转先按全名查，0 命中再去掉厂商前缀用短名重试
  - 两边都没有时清空关键字回到全库并在状态栏说明，不留一张空表给用户
- 版本号 2.6.14 同步 `scripts/app.py`、`installer/installer.py`、两份 `assets/version_info*.txt`、
  `build.ps1` / `build_installer.ps1`、`bug_report.yml`、`BUILD.md`、`启动问题说明.md`

### 实测（本机 2026-12-23）

- 显卡分类 7 项：升序 `2699 / 3649 / 4699 / 5199 / 5299 / 5799 / 8499`，降序为完整镜像（对称成立），`默认` 恢复库内原序
- 天梯「显卡」导出 513 行，表头 `名次/型号/价格/基线/30天低/平台/显存/定位分`，型号列无省略号
- 复制型号进剪贴板为全名 `GeForce RTX 5090 D`
- 跳转三档验证：库内型号直连命中 1 项；`GeForce ` 前缀型号退一步用短名命中 1 项；库里没有的型号清空关键字回到全库 24 项并提示
- 单测 **658 条 + 20 个子测试**（新增 15 条排序用例），仓库门禁 4 条通过

## v2.6.13（八个目录页功能补全）- 2026-12-22

### 起因

用户发来侧边栏截图并要求「完善当前所有目录的功能」。逐页盘点后确认八个页面里，
只有「概览与评测」和「硬件天梯」的功能是齐的，其余页面缺的都是"能看不能动"：

- 实时行情：只能整表翻，没有分类筛选、没有关键字、没有导出、不能跳到比价页；
- 我的外设：增删改都在「编辑外设」弹窗里，页面本身没有导出；
- 装机进度：**纯只读**，状态只能靠改外设的 part 文本间接影响，也没法按状态筛选；
- 硬件数据库：有搜索但没有导出与复制型号；
- 升级方案：能复制购物清单，但不能落地成文件；
- 性能评测：结论只能看，不能带走。

### 改动

- 新增 `scripts/page_actions.py`（纯逻辑，不碰 Tk）：CSV 生成与写盘、
  行情筛选、行情详情文本、历史价摘要、部件状态改写、装机进度行、
  方案 CSV/Markdown、数据库计数与行、评测结论拼装。
- 实时行情：
  - 筛选条（分类下拉 / 只看有实时价 / 关键字），筛选结果计数写在右侧；
  - 「导出 CSV」导出**当前筛选结果**；「历史价」读本机 `price_history.jsonl` 并附聚合描述；
  - 双击行：有比价链接就打开，没有就弹「行情详情」（现价、历史高低、口径、淘宝/京东实时价、来源）。
  - 修一个真缺陷：关键字框的灰色占位提示会被当成关键字，导致默认状态下整表 0 行。
- 我的外设：加「导出 CSV」（部件/型号/规格/评分/备注）。
- 装机进度：
  - 「设置状态」与双击行：把外设条目的 part 状态词改为 在役/已装机/待装机/已退役/备用，写盘并立即重算进度与方案；
  - 系统件（CPU/显卡/主板/内存/硬盘）状态只读，点了会明确说明原因；
  - 同名同型号出现两条时判定为"无法确定是哪一条"，拒绝改写（避免改错条目）；
  - 色标可点选筛选（再点取消），右侧显示"显示 N / 共 M 项"；
  - 「导出 CSV」（部件/型号/状态/能否修改）。
- 硬件数据库：加「复制型号」（多选后逗号顿号连接）与「导出 CSV」（当前结果表）。
- 升级方案：加「导出方案」（Markdown，含预算/用途/价格时效、表格与口径说明）。
- 性能评测：加「复制结论」（汇总行、完整度、数据时效、分项成绩、瓶颈、适用场景）。
- 概览与评测：底部加「数据目录」入口（打开 `%APPDATA%\pc_config_helper`，排障与备份用）。

### 实测（本机 2026-12-22）

- 无头 Tk 探针构建全部 8 页：行情全库 24 项/带实时价 14 项 → 分类「显卡」7 项 → 关键字「5070」3 项；
  装机进度 17 项、色标 6 个计数正确、点「待装机」筛出 1 项、把「显示器」从在役改为已装机后写盘生效；
  评测结论复制 2,801 字符；数据库搜索 34 个型号。
- 单测 643 条通过（`tests/test_page_actions.py` 新增 38 条：CSV、筛选、状态改写、方案 Markdown、计数与结论拼装）。

## v2.6.12（在线更新：断点续传 + 可选令牌）- 2026-12-22

### 起因

v2.6.10 的更新链路在本机真机验证时撞了两件真事：
一是同一条线路、同一个 12.9 MB 资产，`urlopen` 一度只有 1 KB/s，而旧实现每次重试都从 0 字节重来，
13 分钟只攒到 0.5 MB 就永远下不完；二是匿名调用 GitHub 接口只有 60 次/小时，
连续发版期间反复吃到 `HTTP 403`，用户看到的是「更新检查失败」。

### 改动

- `download()` 改为**断点续传**：
  - 半成品保留在 `.part`，重试时带 `Range: bytes=N-` 只补剩余字节；服务端回 206 就续，回 200（不认 Range）才从头写；
  - 关键细节：**没收到任何字节时不清空已有进度**（先读后写，第一块数据到手才决定 `wb` 还是 `ab`）；
  - 单条连接 `READ_TIMEOUT=25s` 没数据就换连接，总时限 `DOWNLOAD_TIMEOUT=300s`，最多 6 轮续传；
  - 仍不完整交给 `curl.exe` 续传（`-C -`，服务端不认 Range 时清掉重来），并加 `--speed-limit 2048 --speed-time 30` 低速保护。
- 新增**可选令牌**：`auth_token()` 依次读 `PCINSIGHT_GH_TOKEN` / `GH_TOKEN` / `GITHUB_TOKEN`，
  `_headers()` 在检查与下载时带上 `Authorization: Bearer …`，额度 60 → 5000 次/小时；
  只读环境变量，不落盘、不进配置、不回显。限流提示里也会指向这条出路。
- `--update` 命令行在 stderr 打印下载进度（`下载 37% (4718592/12901856)`）。
- 版本号 2.6.11 / 2.6.12 依次发布，`assets/version_info*.txt`、`BUILD.md`、README 同步。

### 实测（本机 2026-12-22）

- 同一资产：旧实现 13 分钟 0.5 MB 停滞；新实现 **48 秒**下完 12,898,135 B，SHA256 与 Release digest 一致。
- 全链路联网热更新（源码态执行，带令牌）：`--update --dir D:\pcin_e2e_net --yes --no-restart`
  → `from v2.6.10.0 → to v2.6.12`、46 秒、`verified=true`（`hash_source=asset.digest`）、
  生成 `PCInsight.exe.old`，替换后的 exe `--version` 返回 `v2.6.12`，下次启动自动清掉 `.old`。
- 界面截图核验：标题 `电脑智评 PCInsight v2.6.12`，顶栏「⇩ 检查更新」在位。
- 单测 605 条通过（新增断点续传、Range 被忽略、断线保留半成品、令牌头、默认匿名 5 条）。

## v2.6.10（在线更新系统 + 细节完善）- 2026-12-22

### 起因

「增加获取 GitHub 仓库最新版的 exe 更新系统，保证能获取源仓库最新版本，支持热更新覆盖」：
此前的升级路径只有「去 Releases 页手动下载覆盖安装」，程序自己不知道有没有新版。
用户装的版本一旦落后，手册里的新功能、修过的价格口径都拿不到。

### 改动

- 新增 `scripts/updater.py`（纯标准库，约 470 行）：
  - `parse_version / version_text / is_newer`：版本号固定解析成 4 元组（`v2.6.10 → (2,6,10,0)`），
    **只有严格更高才算新版**，任一侧解析不出数字就返回 False（宁可不更新，也不错更新/降级）；
  - `fetch_latest`：读 `api.github.com/repos/…/releases/latest`，归一化成「tag / 名称 / 发布时间 / 资产列表 / 说明正文」；
    404（还没发布 Release）、403/429（限流，带 `X-RateLimit-Reset`）、URLError（断网/代理）各给一句人话；
  - `select_asset`：优先取 `PCInsight.exe`（免安装单文件就是热覆盖目标），没有就退到安装包；
  - 哈希来源三级：GitHub 资产的 `digest`（`sha256:…`）> Release 说明下载表里的 64 位十六进制（`parse_body_hashes`，
    只认同行同时出现文件名与 64 hex）> 无（只校验大小并在确认框里写明「仅校验大小」）；
  - `download`：先写 `.part`，下载完比对大小与 SHA256，任一不符**删掉 `.part` 并报错**，绝不动现有 exe；
  - `apply_hot_update`：Windows 允许重命名正在运行的 exe 但禁止删除/覆盖，所以按
    「复制到 exe 同目录的 `.new`（顺带解决下载目录在 C:、程序在 D: 的跨盘问题）→ `os.replace(exe, .old)`
    → `os.replace(.new, exe)`」执行，第二步失败自动把 `.old` 换回去回滚；
    旧的 `.old` 删不掉（上次还在运行）就退让成 `.old.<时间戳>`；
  - `cleanup_old`：启动时清 `.old` / `.old.<ts>` / `.new`，占用中的跳过；
  - `check` / `update` / `cli_check` / `cli_update`：命令行与界面共用的两条主流程，所有网络出口集中在 `_open()`，
    单测里替换它即可完全离线跑。
- 新增 `tests/test_updater.py`（27 条，全离线）：版本解析与比较、正文哈希解析、digest 优先、资产选择、
  `fetch_latest` 归一化与 404/限流、下载成功、哈希不符与大小不符（断言 `dest` 与 `.part` 都不残留）、
  热覆盖成功（新文件放另一个临时目录，模拟跨盘）、`cleanup_old` 只清 3 类残留不误删 exe、
  目标缺失/空文件报错、`check` 三种结果、`update` 端到端、`cli_check` 写 JSON 并返回 3/0、`cli_update` 无 `--yes` 只检查。
- `scripts/app.py`：
  - 顶栏新增更新按钮（`⇩ 检查更新`）与右侧状态小字；查到新版后按钮变 `⇩ 更新到 vX`，
    再点一次才进确认框（版本 / 大小 / 哈希来源 / 目标路径），确认后下载并把进度写进按钮与状态栏，
    完成后询问「现在重启？」；
  - 启动 2.5 秒后静默检查一次（失败只写状态栏，不改按钮文案，不弹窗）；`Ctrl+U` 等同手动检查；
  - 源码运行（非 frozen）点更新只提示改用 `--update --dir`，不尝试热覆盖；
  - 启动时 `cleanup_old()` 清残留；左侧导航提示补全为三行（含 `Ctrl+U 更新`）；
  - `main()` 新增 `--version` / `--check-update` / `--update` 三个分支，`--json` 落盘结果，
    退出码 0 已最新 / 3 有新版 / 1 失败。
- 版本号全仓统一 2.6.10：`scripts/app.py`、`installer/installer.py`、`assets/version_info*.txt`、
  `build.ps1`、`build_installer.ps1` 的默认 `-Tag`；主程序 FileDescription 改为「…（在线更新：查 GitHub 最新版并原地热覆盖 exe）」。

### 实测（本机，2026-12-22）

- 源码态：`python scripts\app.py --version` → `v2.6.10`；`--check-update --json` 联网成功，
  落盘 `latest=v2.6.9 / newer=false / 已是最新 v2.6.10`。
- 打包态：第 16 次构建 `PCInsight.exe` 12,890,915 B / SHA256 `26BF41BD…AA0E`；
  `Start-Process -Wait` 跑 `--check-update --json` → 退出码 0、JSON 字段齐全（说明 `updater` 随 `--add-data scripts` 正常可导入）；
  `--selftest` 自检 `ok=True`，报告 57,547 字符。
- 界面态（`Tk` 无头探针，直接驱动 `push_ui` 队列）：初始按钮 `⇩ 检查更新`、已布局；
  喂「有新版 v9.9.9」→ 按钮 `⇩ 更新到 v9.9.9`、标签「发现 v9.9.9（当前 v2.6.10）」、
  状态栏「发现新版本 v9.9.9（12.0 MB，19:00）· 点右上角按钮下载并替换当前 exe」；
  喂「已是最新」→ 恢复 `⇩ 检查更新` + 「已是最新 v2.6.10」；喂「失败」→ 标签「更新检查失败」；
  源码模式点更新只弹提示（未发起下载）；`Ctrl+U` 绑定有效。
- 真实热更新 E2E：把第 15 次构建（v2.6.9）的 exe 副本放进独立目录，用 `--update --dir … --yes --no-restart`
  从线上 v2.6.10 Release 下载并覆盖自身，覆盖后哈希等于 `26BF41BD…AA0E`（见 Release 说明与本轮报告）。
- 回归：`pytest tests -q` **592 passed / 20 subtests**（565 + 27）。

### 增补（同日，发版后实测发现并修掉的三处）

第一次发版本 E2E 就撞出三个真问题，都是「测试台搭得好、真机就露馅」的类型：

1. **`--dir` 用错了版本基准**。用新版程序去更新目录里的旧副本时，`update()` 拿的是
   **当前进程**的版本（v2.6.10）跟线上最新（v2.6.10）比，于是回「已是最新」、一个字节都不动。
   修法：新增 `file_version()`（ctypes 读 PE 版本资源 `\StringFileInfo\...\FileVersion`）与
   `version_of_target()`——被替换的不是自己时，基准改读**那个文件**的版本。
   顺带把「`--dir` 指到空目录」从报错改成直接装一份（`apply_hot_update` 目标不存在时走复制），
   `check(..., with_asset=True)` 保证这种情形也能拿到资产信息。
2. **不走系统代理，国内基本下不动**。`urllib.request.getproxies()` 在本机被两个无关的
   `DOUBAO_OFFICE_*_PROXY` 环境变量带偏（一旦环境里有任何 `*_proxy` 变量，它就不读注册表），
   于是直连 github.com，实测 `<urlopen error [WinError 10060]>`、curl 报 `Connection was reset`，
   而同一地址用 `Invoke-WebRequest` 6 秒下完——因为 .NET 用了系统代理 `127.0.0.1:7897`。
   修法：新增 `system_proxy()` 直接读 `HKCU\…\Internet Settings` 的 `ProxyEnable/ProxyServer`
   （`_parse_proxy_server` 支持 `host:port` 与 `http=…;https=…` 两种写法），`_open` 用
   `ProxyHandler` 走它，curl 兜底时显式加 `--proxy`。
3. **没有重试与兜底**。新增 `_net_retry`（连接/超时类错误退避重试 3 次，HTTP 状态码类立刻抛）
   与 `_curl_download`（系统自带 `curl.exe`，带 `--retry`、`--connect-timeout`、`--max-time`，
   失败删半截文件）。两者都失败才报错，并把直连失败原因一起写在消息里。

实测（本机 2026-12-22）：源码态经系统代理下载线上资产 12,898,135 B / 13 秒，SHA256 校验一致；
E2E 用第 15 次构建（v2.6.9）副本 + `--update --dir … --yes --no-restart` 成功覆盖为 v2.6.10。
测试 592 → **600 passed / 20 subtests**（+7 条：目标版本基准、同名文件不读 PE、非 PE 返回 None、
空目录安装、重试成功、HTTP 错误不重试、curl 兜底成功/失败）。

## v2.6.10（方案与评测：联网时效 + 平台兼容校验）- 2026-12-22

### 起因

「升级方案 / 性能评测要保证可靠性和时效性，能联网就联网取最新数据」：
两个页面此前都只吃静态数据，页面也看不到数据是哪天的 —— 升级方案用 `data/prices.json` + 启动时的
实时缓存，方案页没有自己的刷新入口；性能评测的样本固定在随包 `hardware.db`（`collected_at 2026-11-30`，
CPU 6 款 / GPU 7 款），也没有日期提示。另外同平台换 CPU 只看 CPU 品牌+代际，
不看主板芯片组，插槽不一致时照样给「不换主板」的方案。

### 改动

- 新增 `scripts/bench_live.py`：
  - `targets(db_path)` 从库里取「已有 PassMark 正式成绩」的型号（当前 13 个），
    显卡缺独立页时回退型号页；
  - CPU 走单型号页，解析 `Multithread Rating` / `Single Thread Rating`；显卡走 `gpu_list.php`
    一次拿全表，按归一化名称**精确**匹配 `Average G3D Mark`，匹配不到就跳过；
  - 每页核对 `<title>` 是否含型号主体（`model_ok`），PassMark 按名重定向到别的型号时直接丢弃；
  - 缓存 `%APPDATA%\pc_config_helper\bench_live.json`（原子写），`compare()` 给出在线值与本机库的差异。
- `scripts/hardware_db/perf_eval.py`：
  - `evaluate_config/evaluate_cpu/evaluate_gpu/_evaluate/_family_eval` 新增可选 `live`；
    在线值覆盖**同 benchmark + 同型号**的样本分数（含参照型号），相对位置按最新值重算；
  - 每条目新增 `live`（分数 / 时间 / 本机库原值 / 差异百分比）与 `live_sample_size`；
  - 新增 `data_dates(path)`：基准库采集日期与条数。
  - 传 `live=None` 时行为与旧版完全一致（539 条既有测试不改）。
- `scripts/build_report.py`：
  - `board_socket()` / `cpu_socket()` / `platform_check()`：按芯片组（B760/Z790/B660/H610、
    B850/B650/X670、B550/B450/X570、H510/B560…）与 CPU 品牌+代际判断插槽；
  - CPU 方案改为「先看主板插槽」：一致才给「不换主板」方案（备注写清 BIOS 与电源余量）；
    不一致给「方案B · 换平台」，把 CPU + 主板（+代际不同的内存）列全并标 `est`；认不出插槽时
    标题写「需确认插槽」，不再声称可用；
  - 新增 `price_freshness(prices)`：方案页顶部的价格基线 / 最近 ZOL 实时 / 最近电商实时。
- `scripts/price_live.py`：`fetch_price(url, gap=None)` 支持自定义间隔（方案页只抓少数型号时用 1.5s）。
- `scripts/app.py`：
  - 性能评测：新增「联网刷新基准」按钮 + 基准时效行（`_perf_data_text`），后台线程抓取、
    写缓存、刷新页面；失败保持本机库不变并说明原因；
  - 升级方案：新增「联网刷新报价」按钮（只抓方案里直接引用的行情条目：`resolve_url` → 详情页挂价），
    写入内存行情与 `live_cache.json`，页顶显示「方案级刷新 时间（n/m 取到新价）」；
  - 基准来源区每条补「在线刷新：分数（时间），样本 n 款中 m 款取最新值，较库值 ±x%」。

### 实测（本机，2026-12-22）

- `bench_live.refresh` 13/13 型号成功，耗时约 15 秒；与本机库对比最大偏差 0.52%
  （RX 7800 XT 24,362 → 24,489），其余 ≤0.28%，可作一致性校验。
- 方案兼容性三例：B760 + i3-12100F → 「同平台 LGA1700 ≈1,299 元」；
  B550 + 5600X → 「换平台 AM4 → AM5 + DDR5 ≈5,258 元（主板 est）」；主板未知 → 「需确认插槽」。
- 回归：`pytest tests -q` **558 passed / 20 subtests**（原 539 + 新增 19）。

### 增补（同日）：比价取价路径与品类价（GUI 实测后修）

首次实机点「联网刷新报价」只成 3/11，原因是每个型号都从 ZOL 站内搜索重新找详情页，
「i5-14400F 散片」这类词搜不到同款页就整条放弃。改成优先复用**已验证过**的详情页：

- 新增 `scripts/plan_prices.py`（纯逻辑，可单测）：
  - `detail_url(item)`：按 `live_url` → 实时价缓存 `url` → 条目 `link` 取已知地址，只认
    `detail.zol.com.cn/…/indexNNNN.shtml`，京东搜索链接一律不认；
  - `is_category_spec(name)`：`500G NVMe (PCIe3.0)` 这类只有容量规格、没有品牌型号的品类泛称
    判为「品类价」，不进联网比价名单（一个详情页挂几十款不同产品，抓回来也证明不了是同一件东西 ——
    宁可缺价，也不拿错 SKU 的价冒充市价）；
  - `build_targets(pairs, rows, cache_items)`：去重、过滤品类价、按上序给每个型号带上已知详情页。
- `scripts/app.py`：方案页改用 `plan_prices.build_targets`（行情条目 + `live_cache.json` 都参与），
  页顶改为「方案涉及 9 个可比价型号，另有 2 项品类价不可比价」；后台刷新按「已知详情页 → 站内搜索」
  取址，失败文案从「未找到详情页」改为「无可比价详情页 /（页面无挂价）」，如实区分两种原因。
- 同一轮 GUI 核验：升级方案刷新 **8/9 取到新价**（唯一未取到的是 `i5-14400F 散片`，其详情页本身
  无挂价，保留原电商价）；性能评测「联网刷新基准」**13/13**，重启后仍显示「在线基准 02:15:15 ｜ 成功 13/13」。
- 回归：`pytest tests -q` **565 passed / 20 subtests**（+ `tests/test_plan_prices.py` 7 条）。

### 增补（同日）：README 与仓库文件整理

- README：功能表两页说明补「优先复用已验证详情页 / 品类泛称只做品类价」「在线基准只替代同项目成绩，不改库文件」；项目数据与实际对齐（86 个 Python 文件 / 19,913 行、33 个 `test_*.py`、565 条用例、50 次提交、安装包 21.9 MB / 免安装 12.3 MB）；测试基线与英文段同步为 565 passed；目录结构里的测试文件数改为 33；文档索引补「升级方案联网比价取址」。
- README「隐私」一节改为陈述事实（缓存与登录态只在本机、已列入 `.gitignore`；随包只有公开榜单与基准样本），不提内部审计过程。
- `.gitignore` 重排为三组（构建产物 / 本机数据 / 运行期缓存），去重并补 `data/tier_user.json`、`bench_live.json`、`output/`；`git ls-files -i -c` 为空，`tests/test_repo_hygiene.py` 4 条全过。
- `BUILD.md`：标题与 `-Tag` 默认值、版本资源文案、核对/静默安装示例里的版本号统一到 2.6.9，验证段测试基线由「66 项」改为 565。
- `docs/price-semantics.md`：新增「9c. 升级方案的联网刷新报价」（取址顺序、品类价排除、两种失败原因、只写 `live_cache.json`），落地位置表补 `plan_prices.py` / `bench_live.py`。
- Release v2.6.9 说明重写：加「最新构建（第 15 次）」段，下载表的文件大小与 SHA256 换成当前资产，测试基线改 565。

### 增补（同日）：README 徽章精简 + 下载入口 + Release 说明重排 + Issue 模板

- README 顶部徽章从 13 个（5 个动态 + 8 个 `for-the-badge`「勋章」）压到 5 个动态徽章：release / downloads（全仓库累计下载）/ exe downloads（`PCInsight.exe` 单附件下载）/ tests / license。删掉 stars、last-commit、platform 与整个「勋章」小节，静态卖点（本地零上传、零第三方依赖）回到简介正文，不再用一排固定值的徽章占版面。
- 新增「下载最新版」小节（放在简介之后、目录之前）：两个资产各一行，写清适合谁、大小、SHA256 前 16 位，并给出 `releases/latest/download/...` 直链——链接始终指向最新一次发布；另说明未签名与 SmartScreen、以及升级覆盖安装不丢本机数据。目录与「安装」「English」三处的下载指引改为指向这一节。
- 项目数据表：发行版本行补「第 15 次构建 2026-12-22」并指向下载小节，发行包行写明「64 位 SHA256 随每个 Release 附件公布」，提交数 50 → 52。
- 新增 `.github/ISSUE_TEMPLATE/bug_report.yml`（版本 / 安装形式 / 系统 / 相关硬件 / 复现步骤 / 期望与实际 / 日志 / 隐私确认勾选）与 `config.yml`（安装、价格口径、已知边界三个入口链接，保留空白 Issue）；两个 YAML 用 `yaml.safe_load` 校验通过。
- Release v2.6.9 说明重排：下载表提到最前并加两条直链，「这一版的重点」四条改为小标题式短段，原「首个公开发行版做了什么」压成「之前几版打下的底子」四条，安装/口径/边界/反馈按阅读顺序归并；字符数 3566 → 3714，内容不增水分只改结构。

## 未发布（天梯价并入本机实时价）- 2026-12-22

### 起因

「硬件天梯价格没更新」：天梯页的价格列只读随包 `data/tier_prices.json`（`updatedAt 2026-12-13 21:30`，609 条），
本机行情页已经抓到的电商实时价、点「抓最新价」写进 `price_history.jsonl` 的 ZOL 报价，都进不了榜单，
于是数字和日期都不动，看起来像数据坏死。

### 改动

- `scripts/tier/data.py`：`TierData(base_dir, user_dir=None)` 新增本机目录参数；`_load()` 末尾调用
  `_attach_live_prices()`，把三路本机价格并入内存 `_price_index`，**不改动随包快照文件**：
  - `_attach_pricebook()`：`data/prices.json` 的现价（口径随记录带上）；
  - `_attach_shop_cache()`：`shop_cache.json` 里详情页核实过（`detail.status == ok`）的淘宝 / 京东价；
  - `_attach_history()`：`price_history.jsonl` 的 ZOL 采集价。
- 型号对齐用 `live_core()`（去「盒装 / 散片 / 6 热管」等包装词）+ `boundary_in()` 边界判定：
  `rtx5070` 不会命中 `rtx5070ti`；同 key 命中多行就放弃，不猜。
- 容量后缀单独收口：`rtx50608g` 砍成 `rtx5060`（旧正则砍成 `rtx506`，5060 一直挂不上价），
  `rtx5070ti16g` 砍成 `rtx5070ti`。
- CPU 品牌别名兜底：电商标题「AMD 9800X3D 盒装」对上榜单「AMD Ryzen 7 9800X3D」，
  用型号数字段 + 品牌词双条件，仍需唯一命中。
- 同日并列时电商实时价胜出：合并记录的 `price_ts` 取当日 `23:59:59`，由 `pricemeta.pick()`
  （日期 → 同时刻 → 价格性质 → 价低）决定，媒体参考价不会压掉实抓的挂牌价。
- 详情面板的「采集」行按来源写标签：本机电商实时价 / 本机行情库 / 本机采集 / 离线快照，
  不再把本机实时价写成「离线快照」。状态栏追加「｜本机行情/电商价已并入至 YYYY-MM-DD」。

### 实测（本机，2026-12-22）

| 天梯型号 | 显示价 | 性质 | 来源 |
| --- | --- | --- | --- |
| GeForce RTX 5070 Ti | 9,800 | 店铺挂牌价 | 淘宝（本机实时） |
| GeForce RTX 5060 | 3,229 | 店铺挂牌价 | 淘宝（本机实时） |
| GeForce RTX 5060 Ti | 3,660 | 店铺挂牌价 | 淘宝（本机实时） |
| GeForce RTX 5070 | 6,650 | 店铺挂牌价 | 淘宝（本机实时） |
| Radeon RX 9070 | 6,020 | 店铺挂牌价 | 淘宝（本机实时） |
| AMD Ryzen 7 9800X3D | 2,999 | 店铺挂牌价 | 淘宝（本机实时） |
| AMD Ryzen 5 7500F | 849 | 店铺挂牌价 | 淘宝（本机实时） |
| Intel Core i5-14600KF | 1,299 | 媒体参考价 | ZOL（本机行情库，2026-12-19） |

天梯内存 `DDR4 16GB 3200`、散热器几款仍显示 `—`：榜单行名（`DDR4 3200 16GB`、`JONSBO HX6280` 等）
与行情库型号对不上或该行本身无记录，按「宁可缺价也不张冠李戴」的原则不合并。

## 未发布（电商实时价覆盖全品类：固态 / 风冷 / 8G 内存）- 2026-12-22

### 起因

「好像有很多配件的平台价格没搜？」→ 实测 `data/prices.json` 共 24 项，`SHOP_QUERY` 只硬编码 14 项，
固态 3 条、风冷 4 条、DDR4 3200 8G 1 条根本没有抓取目标；`family_of()` 也只认显卡 / CPU / 内存三族，
即使加上目标，固态与散热器也会被当成 CPU 去比对型号，必然全灭。

### 改动

- **抓取目标 14 → 22 项**：新增 `500G NVMe (PCIe3.0)`、`1TB NVMe (PCIe4.0)`、`2TB NVMe (PCIe4.0)`、
  `乔思伯 HX6280`、`乔思伯 CR-3000E`、`超频三 RZ500`、`利民 PA120 SE 青春版`、`DDR4 3200 8G 单条`。
  二手两档（`RTX 3060 12G 二手`、`RTX 4060 Ti 16G 二手`）按闲鱼参考价保留，**不进电商实时价**。
- **新增两个品类**：`family_of()` 增 `ssd`（含 `nvme` / `ssd` / 「固态」）与 `cooler`（乔思伯 / 超频三 / 利民 /
  九州风神 / 瓦尔基里 / 猫头鹰）；`PRICE_RANGE` 增 `ssd (60, 6000)`、`cooler (40, 2000)`。
- **匹配规则**：固态按「容量键 + 代数」双条件（`1TB` 接受 `1TB/1000G`，`PCIe4.0` 与 `PCIe3.0` 不串，
  移动固态 / 硬盘盒 / 拆机 / 矿盘直接排除）；风冷按「品牌 + 型号代码」比对（`hx6280`、`cr3000e`、`rz500`、
  `pa120se`），一体式水冷、冷排、风扇、机箱、硅脂一律排除。`is_multi_model()` 与 `sku_check()` 同步支持这两族。
- **收紧两道口子（本轮真机抓出来的）**：
  1. 详情页「未核实」不再当价。旧 `fetch_site()` 只在 `reject` 时换下一个候选，`unverified`（详情页没渲染出规格 /
     被拦）也照收——于是「i5/i7/i9 系列」一条链接的 ¥959 被当成 14600KF 盒装价。现在只有 `ok` 才收，
     `summarize()` 再做一次兜底：`detail.status` 不是 `ok` 的命中直接不参与现价。
  2. CPU 必须看到「已选规格」才算核实（`适用 AMD 锐龙7 9800X3D…` 这类标题常是散片，价格比盒装低三成）。
  3. `is_multi_model()` 增 `i5/i7/i9` 系列并列与 `14700KF/265K/265KF` 跨代并列识别。
  4. 每个型号最多核对 3 个候选（原 2 个）：一链多 SKU 的默认规格常不是目标，要多试一条。

### 真机实测（2026-12-22 00:14–00:54，淘宝已登录，单线程 8–14 秒间隔）

22 项目标命中 **10 项**，全部 `detail.status=ok`：

| 型号 | 实时价 | 已选规格 |
| --- | --- | --- |
| RTX 5060 8G | ¥3,229 | 8GB｜万丽RTX5060星云 8G |
| RTX 5060 Ti 8G | ¥3,660 | 8GB |
| RTX 5070 12G | ¥6,650 | 标题已锁 12G，详情未给规格行 |
| RTX 5070 Ti 16G | ¥9,800 | 标题已锁 16G |
| RX 9070 16G | ¥6,020 | 9070 黑狼｜16GB |
| AMD 7500F 盒装 | ¥849 | AMD 锐龙5 7500F 盒装 |
| AMD 9800X3D 盒装 | ¥2,999 | AMD R7 9800X3D 盒 |
| 乔思伯 HX6280 | ¥259 | HX6280 黑色 |
| 乔思伯 CR-3000E | ¥115 | CR3000E/无光/双塔6热管 |
| 利民 PA120 SE 青春版 | ¥129 | PA120H-S（PA120SE 升级款） |

未命中的 12 项（固态 3、内存 3、i5-14400F、i5-14600KF、i7-14700KF、RTX 5060 Ti 16G、RX 9070 XT 16G、
超频三 RZ500）全部落回 ZOL 电商挂价 / 参考报价，**没有一项拿错 SKU 的价**。内存与固态的失败是结构性的：
这两类搜索结果几乎全是「8G 16G 32G」「500G 1TB 2TB」一条链接挂多容量，卡片价是最低容量那条，
进详情页后默认选中的也是 512G / 8G，`sku_check()` 判「已选规格容量不是目标」整条否决——符合「宁可缺价」。

### 验收

- 全量回归：**534 passed / 20 subtests passed**（63.83s）。新增 4 条：22 项覆盖门禁（行情库除二手外每一项
  都必须有抓取目标）、固态容量 / 代数匹配、风冷品牌型号匹配、详情页未核实即跳过。
- 重建 exe：`PCInsight.exe` **12,812,914 B**，SHA256 `5900FFCE076CF5686CFF32275A2E91E9DB4D6B28E0660B1A471D2605BDE644C7`，
  VERSION 2.6.9.0；已覆盖安装到 `D:\PCInsight`，保留第十一、第十二次两代备份，删除第十次。
- 桌面快捷方式 `电脑智评.lnk` → `D:\PCInsight\PCInsight.exe`（工作目录 `D:\PCInsight`）。
- `PCInsight.exe --selftest`：`ok=true`，报告 65,297 B，识别 i5-14600KF。

## 未发布（淘宝 / 京东扫码登录实时价）- 2026-12-21

### 仓库隐私审计：登录态与个人数据不入库 - 2026-12-21

用户明确要求「电商平台登录信息和个人隐私一律不许上传 GitHub」。对仓库做了一次全历史审计，结论与加固如下。

- **审计结果：干净。** `git grep` 扫全历史（`git rev-list --all`）：没有任何 `unb=` / `cookie2=` / `thor=` / `pin=` 的值形态，没有 `C:\Users\<用户名>` 这类本机绝对路径；`sessions/`、`browser/`、`shop_cache.json`、`live_cache.json`、`price_history.jsonl`、`data/config.json`、`data/hardware.db` 从未被跟踪过。文档里出现的只是 Cookie 的**名字**（用来解释登录判定规则），不含值。
- **`.gitignore` 补齐运行期状态**：新增 `sessions/`、`sessions/*.bin`、`*.bin`、`browser/`、`shop_cache.json`、`live_cache.json`、`price_history.jsonl`，即使有人把程序在仓库目录里跑起来，登录快照与缓存也进不了版本库。
- **新增门禁 `tests/test_repo_hygiene.py`**（4 条，随 CI 跑）：
  - `.gitignore` 必须覆盖上述路径，缺一条就红；
  - `git ls-files` 里不许出现登录态 / 缓存 / 本机配置文件；
  - 源码与文档里不许出现凭据值形态；
  - `session_login.SESSION_DIR` 与各站 profile 目录必须在仓库之外（`%APPDATA%`）。
- **发行包同样脱敏**：`build.ps1` 打包时剔除 `data/config.json`、`data/peripherals.json`、`data/host_notes.json`、`data/hardware.db*`，发行包里只有公开榜单、基准样本与价格快照。

### 抓价两条硬约束：验证弹窗不放弃 + 详情页核对真实 SKU - 2026-12-21

用户实测反馈两点：搜索过程中会多次弹人机验证；商品链接的外显价往往不是搜索那个型号的价——同一链接挂多个型号时，卡片只显示最低配置的起价。两条都不是容忍项，必须按「不拿错价」处理。

- **人机验证不再直接放弃该站。** 原来检测到验证页就 `break`（整站停止），用户只能重来。现在 `_wait_user_verification()`：命中验证页时不清场、不关窗，进度行提示「⚠ 淘宝/京东 弹出人机验证：请在窗口里拖滑块，验证完自动继续」，每 3 秒探测一次商品是否渲染，用户验证通过后自动重新导航该搜索词继续抓，最长等 180 秒；只有等不到才停这一站并给出原因。
- **命中候选进详情页核对「已选规格 + 成交价」。** `rank_candidates()` 从 `pick_candidate()` 拆出（返回按匹配度排好的候选队列），`fetch_site()` 对前 **2** 个候选依次调 `verify_detail()`：读详情页标题、已选 SKU 文字、当前价。
  - 详情页规格里同时挂着别的型号（`is_multi_model` 命中）→ `reject`，换下一个候选；
  - 详情页价格与卡片价相差超过 ±15% → `reject`（这正是「卡片 8,299、点进去 10,599」这类串价的典型特征）；
  - 详情页标题对不上目标型号 → `unverified`；
  - 详情页没渲染出规格（懒加载未完成）→ `unverified`，保留卡片价但把 `detail.status` 一起写进缓存，便于事后追溯。
- 命中项缓存新增 `detail`：`{status, reason, sku, price}`，`shop_cache.json` 里能看到每条价是「详情页确认过的 SKU」还是「只过了卡片闸门」。
- 抓取间隔由 6–10 秒放宽到 **8–14 秒**，进一步降低触发验证的概率。

### 京东详情页选择器 - 2026-12-21

京东和淘宝的详情页不是一套 DOM，之前详情核对只写了淘宝/天猫的选择器，京东命中后会拿淘宝那套去读、必然读不到规格。现在按站分派：

| 站点 | 就绪条件 | 标题 | 价格 | 已选规格 |
| --- | --- | --- | --- | --- |
| 淘宝/天猫 | `h1` 或 `.tb-selected` | `h1` | `.priceText` / `.Price--price*` / `.tm-price` | `.tb-selected` |
| 京东 | `.sku-name` / `#name h1` / `.p-price .price` | `#name h1` → `.sku-name` → `#itemName` → `h1` | `.summary-price .p-price .price` → `.p-price .price` → `#jd-price` | `.choose-attr .selected` / `.sku-item.selected` |

- `detail_spec(site)` 按站取 `{ready, sku_ready, js}`，未知站点退回淘宝那套（选择器更宽松）。
- 京东商品页在未登录时直接跳「京东-欢迎登录」。实测两个商品页都落到登录页，因此新增 `_detail_blocked()`：详情页文本命中「欢迎登录 / 安全验证 / 访问受限」时判 `unverified` 且原因是「详情页要求登录或验证」，不会被误当成型号不符而丢掉整条候选。
- **京东侧的详情核对尚未真机跑通过**：本机京东未登录，商品页一律跳登录页，只能先保证「不误判、不误删」。等扫码登录京东后第一次抓取会真正走这套选择器，若字段有出入再调。

### 真机实测（本轮）

详情复核在真机跑通，两个型号都拿到了明确的已选规格：

| 型号 | 卡片价 | 详情页已选规格 | 结论 |
| --- | --- | --- | --- |
| RTX 5060 8G | ¥3,229 | 8GB \| 万丽RTX5060星云 8G | `ok` |
| RTX 5060 Ti 8G | ¥3,699 | 万丽RTX5060TI 8G 星云OC/V2 | `ok` |
| RTX 5070 12G | ¥6,650 | 微星 VENTUS 2X（标题核对） | `ok` |
| RTX 5070 Ti 16G | ¥9,800 | 耕升 追风 16G GDDR7（标题核对） | `ok` |
| RX 9070 16G | ¥6,020 | 9070 黑狼 \| 16GB | `ok` |
| i5-14600KF 盒装 | ¥1,319 | 14代i5-14600KF 盒装【五年质保】 | `ok` |
| i7-14700KF 盒装 | ¥2,519 | i7 14700KF盒装【五年质保】 | `ok` |
| AMD 9800X3D 盒装 | ¥2,999 | AMD R7 9800X3D盒 | `ok` |

命中 8/14，全部经详情页复核；DDR5 32G 套条这一轮命中的链接标题写着「16/24/32G」，按多 SKU 起价整条丢掉，宁可让它落回 ZOL 口径。

在售价格高于 ZOL 参考价（5070 Ti 参考 8,499、盒装 14600KF 参考 1,299）属于当前行情，抓取只保证「这一条链接的这个 SKU 卖这个价」，不再冒充全网最低价。

### 校验

- 全量回归：**530 passed / 20 subtests passed**（65.85s）。新增用例：已选规格核对（单条冒充套条、显存不符、盒装/散片、别的 CPU）、详情页否决多 SKU、详情价一致则保留、`verify_detail` 四种状态、验证页等待后继续、验证超时才停站。
- 真机链路：「等用户拖滑块 → 恢复 → 重导航 → 继续」与「候选 → 详情页 → 判 ok/reject」均在专用 Edge 上实测通过。

### 现场修复（真实扫码走通 + 电商价不再拿错价）- 2026-12-21

真机第一次扫码后，界面没有任何反应：专用 Edge 里账号明明已登录（`unb` + `cookie2` 齐备、开着「我的淘宝」页），但本机既没有 `sessions\taobao.bin` 也没有 `shop_cache.json`——登录轮询从没判定成功。

- **根因：Edge 的启动器进程提前退出，被误判成「登录窗口已被关闭」。** 实测同一次启动里，最先那个 `msedge.exe` 把 profile 交给真正的浏览器进程后自己就退了（窗口还在、调试端口 51640 还在响应），而 `Browser.alive()` 只看 `Popen.poll()`，于是轮询第一次检查就放弃、`open_login` 返回失败，登录窗口却因为 `close()` 只 terminate 那个已死的 PID 而一直留在桌面上。
  - `alive()` 改为「进程活着 **或** 调试端口还在响应」；
  - `close()` 在进程已退出时改走 CDP `Browser.close` 关窗口，避免遗留孤儿登录窗口；
  - 扫码等待 300 秒 → 600 秒，超时文案明确写「窗口已关闭，请重新点登录扫码」（不再承诺「窗口保留」）。
- **电商价拿错价：一条链接挂多个型号时，卡片价是最低 SKU 的起价。** 修好登录后的第一次真实抓取把这些数抓了进来：AMD 9800X3D 显示 ¥2,420、DDR4 16G 显示 ¥110、i5-14600KF 显示 ¥719、RX 9070 XT 显示 ¥3,658——点开都是另一条 SKU。新增四道闸门：
  - `COMBO_BAD`：标题含「主机 / 整机 / 搭配 / 套餐 / 组合 / 装机 / 含显卡…」整条丢；
  - `is_multi_model()`：标题里出现别的显卡型号（`5060 8G` 与 `5060Ti 16G` 同时出现）、多个 CPU 型号（`12490F/12600KF/14600KF`，接口 `1700/1851` 不算型号）、内存多容量（`16G/32G`、`8G 16G`）、或 `5070/Ti` 这种斜杠并列，整条丢；
  - `price_plausible()`：与库里现价（`cur`）比，低于 0.7 倍或高于 1.5 倍当错标丢掉。锚点用 `cur` 而不是 `zol_ref`——内存暴涨后 DDR4 16G 的 `zol_ref` 还停在 359，拿它卡会把 1,089 的真价当异常；
  - 原有「分期/首付/定金」「同型号 ≥3 条低于中位数一半」两道继续生效。
- `tests/test_gui_main_paths.py` 的「真实用户数据不被改动」快照跳过 `browser\` 与 `sessions\`：这两个目录归真实登录窗口所有，用户开着窗口跑测试时 Edge 会一直写 Cache / Extension State，mtime 必变；测试代码本身从不碰它们。

### 现场实测（本轮唯一一次真实取价）

淘宝扫码登录成功后自动抓取，14 个目标命中 8 条（其余候选全被判为多 SKU 起价而丢弃），数值与市面一致：

| 型号 | 淘宝实时价 | 命中店铺 |
| --- | --- | --- |
| RTX 5060 8G | ¥3,299 | 芯选智造电脑Diy小铺（微星幻影师） |
| RTX 5060 Ti 8G | ¥4,039 | 熵序电脑专营店（七彩虹） |
| RTX 5070 12G | ¥6,650 | 蓝科电脑（微星 VENTUS 2X） |
| RX 9070 16G | ¥6,505 | 讯景旗舰店 |
| i5-14600KF 盒装 | ¥1,319 | 天猫数码家电自营 |
| AMD 9800X3D 盒装 | ¥2,999 | AMD 旗舰店 |
| DDR5 16G x2 (32G) 套条 | ¥1,467 | 铭瑄旗舰店 |
| RTX 5070 Ti 16G | 拒收 | 仅命中「5070/Ti 12G」多 SKU 链接 |

### 校验

- 全量回归：**515 passed / 20 subtests passed**（23.74s，新增 11 组真实翻车标题与 4 条生命周期用例）。
- 真机链路：`alive()` 在启动器已退出、端口仍在响应时返回 True；`close()` 关闭后端口立即失效（`/json/version` 连接被拒）。

### 动机
用户提出「增加扫码登录淘宝和扫码登录京东，通过用户自己的账号联网搜索最新报价来完善自我，并根据最新数据得出结果」。上一轮已确认三件事：登录承载用系统 Edge + 远程调试端口（零新增依赖）、新价作为**现价最高优先级**、先本地试用再决定是否发版。

本轮先做了落地探测，结论决定了实现路线：淘宝 `s.taobao.com/search` 服务端只回骨架屏（40 KB，商品区全是 `boneClass_` 占位），京东 `search.jd.com` 未登录 302 到 `cfe.m.jd.com/.../risk_handler` 验证页。也就是说**纯 HTTP 抓取永远拿不到价**，只能让已登录的真实浏览器渲染后再读 DOM。

### 变更
- 新增 `scripts/browser_cdp.py`：纯标准库的最小 CDP 客户端——自己实现 RFC6455 客户端帧（掩码、126/127 长度、分片、ping/pong）、握手、`/json/version` 与 `/json/list` 发现、`Page.navigate` / `Runtime.evaluate` / 轮询等待；`Browser` 负责以独立 `--user-data-dir` + `--remote-debugging-port` 拉起系统 Edge/Chrome 并收尾。
- 新增 `scripts/session_login.py`：淘宝 / 京东扫码登录。登录发生在专属 profile（`%APPDATA%\pc_config_helper\browser\<site>`）里，不碰日常浏览器；登录判定淘宝要 `unb` + `cookie2`、京东要 `thor` + `pin`（只有 `_tb_token_` 这种登录前 Cookie 不算）；只把「站点 / 时间 / 命中标记」用 Windows DPAPI 加密存 `sessions\<site>.bin`，不落 Cookie 明文；`clear_session()` 连 profile 一起删。
- 新增 `scripts/fetch_shop.py`：登录态下逐个搜索词导航、等商品节点出现、由页面内 JS 把「标题 / 价格文本 / 店铺 / 链接」摊平回传，Python 侧做严格匹配与选价。匹配规则：型号数字必须命中（`5070` 不吃 `5070 Ti`、`9070` 不吃 `9070 XT`）、CPU 键值带后缀（`14600kf` ≠ `14600k`）、内存同代同容量、套条接受 `16Gx2`、排除笔记本条/ECC/水冷头/二手拆机；标题含「分期 / 首付 / 定金 / 回收」直接丢；同型号 ≥3 条候选时低于中位数一半的丢掉。两站都有价取较低一侧，两站明细都留档。
- `scripts/app.py`：行情页右上新增「登录淘宝 / 登录京东 / 停止抓取」三个按钮，按钮文案随登录态变成「淘宝 ✓ 退出」；`apply_shop()` 在 ZOL 合并之后覆盖现价，`refresh_live_prices()` 末尾串电商段，启动时也会把电商价快照盖在 ZOL 缓存价之上；来源列追加 `淘宝¥x / 京东¥y`，元信息行显示登录态与电商价抓取时间/失败原因；退出登录会把该站从电商价快照里摘掉。

### 本轮追加（自测后修掉的四处）

- 跨站合并：登录单个站后只抓该站，原来会用单站结果覆盖 `shop`，另一站的价格从条目里消失、两站取低失效（京东更便宜却拿淘宝价当现价）。新增 `fetch_shop.merge_shop()`，按站划分：本轮抓过的站以本轮为准，本轮没抓但仍在登录态的站保留旧命中，已退出登录的站丢弃；`refresh_live_prices()` 与登录后的抓价都走合并再 `apply_shop`。
- 行情缓存放错地方：`live_cache.json` 与 `shop_cache.json` 原来都在 `%TEMP%`，磁盘清理后行情回到基线价。迁移到 `%APPDATA%\pc_config_helper\`（旧临时文件存在时自动搬一次），卸载才删。
- 报告看不到电商价：行情表来源格追加「电商实时 淘宝¥x / 京东¥y」并链接到当前取价的商品页，表头上方补一条口径说明（抓取时间、站点、失败原因），避免把电商实时价误读成 ZOL 挂价。
- 顺带修 `do_login` 里局部 `from tkinter import messagebox`（会绕过提示框桩、弹窗不可测），退出登录与「已在扫码」提示改写到状态栏，不再只闪一次 toast。

### 口径
现价优先级由三段变四段：**电商实时价 → ZOL 电商挂价 → ZOL 参考报价 → 内置基线**。经销商挂单仍然只进 `dealer`，另站对照仍然只进 `cross`。

### 安全边界
单线程、逐条、每条间隔 6–10 秒；识别出验证页 / 登录墙立即停止该站（已抓到的保留）；只读搜索页，不下单、不加购、不评价、不聊天；退出登录即删凭据与专用 profile；仓库与发行包不含任何账号信息。

### 校验
- 新增 96 条用例：`tests/test_browser_cdp.py`（帧编解码、握手、假 CDP 服务端 id 路由、错误分支）、`tests/test_session_login.py`（域过滤、登录标记、DPAPI 往返、快照读写清、超时/取消/启动失败分支）、`tests/test_fetch_shop.py`（价格文本、30 组型号匹配、分期与异常低价、合并优先级、无登录不发请求、风控即停）、`tests/test_gui_shop_login.py`（行情页三按钮、登录态文案、退出登录摘价、已在扫码时的二次点击拦截、电商价在表格里的来源列呈现）、`tests/test_shop_merge.py`（按站合并、先淘宝后京东仍取低价、脏数据兜底、报告电商口径与链接）。
- 全量回归：**494 passed / 20 subtests passed**（20.78s）。
- 真机烟测：Edge 159.0.4402.55 以临时 profile 拉起调试端口 → CDP 握手 → 导航淘宝首页 → `document.title` 取回「淘宝」→ `Storage.getCookies` 读取 → 关闭；`EXTRACT_JS` 在淘宝首页回传 14 条结构化商品，证明摊平脚本可用。

## 未发布（仓库整理与文档分层）- 2026-12-21

### 仓库整理
- 根目录只保留 12 个受版本控制的文件（README / CHANGELOG / BUILD / 启动问题说明 / LICENSE / 三个构建与检测脚本 / run.bat / requirements.txt / .gitignore / .gitattributes），本机数据与构建产物继续走 `.gitignore`。
- 清掉两份本地垃圾：`test_io.txt`（5 B 的探针残留）与 `.pytest_cache/`，两者本就未入库。

### 文档分层
- README 从 375 行压到 306 行，新增「目录」「升级与卸载」「文档索引」，深度口径细节移出正文：
  - 新增 `docs/price-semantics.md`：天梯三列、三档取数、另站对照、性质标签、缺价显示、同名多规格、型号匹配、采集与离线快照、2026-12-13 存量补采，以及「落到代码与数据的位置」映射表。
  - 新增 `docs/report-engine.md`：报告章节契约、九个模块职责、依赖方向与测试锁定点。
  - README 对应位置保留四条规则速查与章节顺序契约，并链接到这两份文档。
- 顺手修正正文过期事实：目录结构里的 `tests/` 21 个文件 → 23 个；数据文件表补上原先漏记的 `tier_spec_url_map.json` 与 `peripherals.sample.json`；已知边界补一条「部分电商挂价来自 ZOL 页面缓存」。

### 缺陷修复
- `tests/test_price_history.py` 用固定日期（`2026-11-20`）验证「30 天内最低」，到 2026-12-21 该样本正好过期，CI 必然失败。改为 `_at(days_ago)` 相对当天生成时间串，语义不变（过期 85 天、30 天内 5 天、基线池 12 天内），用例不再随日历漂移。

### 校验
- 全量回归：**398 passed / 20 subtests passed**（17.58s）。
- 新增文档内链全部指向仓库现有文件，无死链。

### 变更
- README 顶部改为居中标题 + 一句定位语 + 5 个动态徽章（release / tests / stars / last-commit / platform），徽章与勋章链接全部逐个抓取校验，避免 404 占位图。
- 新增「勋章」区：8 个 for-the-badge 中文勋章（首个公开发行 v2.6.9、本地运行零上传、0 个第三方库、离线 HTML 可看、六类天梯 2116 行、六类 24 项实时行情、398 条测试全绿、GPL-3.0），并注明勋章是按仓库实际状态打的标签。
- 新增「项目数据」表：版本、代码规模（70 个 Python 文件 / 17,600 行）、测试（398 条 + 20 子测试 / 23 个测试文件）、天梯 2116 行分类拆分、行情 24 项口径构成、609 条价格快照、发行包体积、运行时依赖 0、提交 33 次。
- 修正正文里过时的测试基线（378 → 398 passed、21 → 23 个测试文件）。
- 仓库元数据：补充 11 个 topics（windows / hardware / hardware-monitoring / pc-build / benchmark / python / tkinter / system-information / price-tracker / diy-pc / desktop-app），简介改为含「本地运行、零上传」。

### 校验
- 12 个 shields 徽章逐个抓取：HTTP 200 且正文不是「badge not found」（GPL-3.0 的连字符需写成 `GPL--3.0`，否则 shields 按 4 段路径解析直接给 404 图）。
- GitHub 页面实看：徽章行与勋章墙均正常出图，无占位图。

## 未发布（接入第二来源对照价）- 2026-12-19（第五次构建）

### 动机
上一轮把「经销商最低价当市价」修掉之后，用户继续追问行情仍比体感市价低一截，希望再加一路独立零售源交叉核对。京东与淘宝在本机都拿不到：`search.jd.com` 被跳到 `cfe.m.jd.com/.../risk_handler`、`so.m.jd.com` 返回「当前人数过多」、`p.3.cn` 价格接口超时；淘宝需登录态。

### 变更
- 新增 `scripts/fetch_cross.py`：抓太平洋电脑网产品报价（显卡 / CPU / 内存频道页），按**必须词 / 容量词 / 排除词**三组硬规则匹配——`RX 9070` 不得命中 `RX 9070 GRE`、`RTX 5060` 不得命中 `5060 Ti`、16G 与 8G 不串；匹配不到留空，不做相似度猜同款。
- `app.apply_cross()`：只写 `cross = {price, sku, url, source, fetched_at}`，**绝不改 `cur`**，不参与现价位置、星级与总价；「刷新实时行情」时与 ZOL 抓取同批执行，第二来源失败不影响主流程。
- 报告来源格新增一行 `另站对照 ¥x（对方 SKU）`；GUI 行情页来源列追加 `｜ 另站 ¥x`。
- `data/prices.json`：7 条写入 `cross`（显卡 5、CPU 1、内存 1），`meta.cross_fetched_at` / `cross_ok` / `cross_source` 记录时间与来源。
- 新增 `tests/test_fetch_cross.py`（10 条）：解析 SKU/价/链接、GRE 不被当 9070、5060 不吃 Ti、16G 与 8G 不串、`apply_cross` 不改现价、报告行的有无。

### 实抓对照（2026-12-19 18:38）
| 条目 | 本库现价（口径） | 另站对照 |
| --- | --- | --- |
| RTX 5070 Ti 16G | 8,499（ZOL 参考报价） | 8,499（华硕 TUF O16G） |
| RTX 5060 8G | 2,699（ZOL 参考报价） | 2,699（七彩虹 iGame Ultra Z OC 8GB） |
| RTX 5060 Ti 8G | 3,649（电商挂价） | 3,199（影驰 圣刃 8GB） |
| RTX 5060 Ti 16G | 4,699（电商挂价） | 3,749（七彩虹 iGame Ultra Z OC 16GB） |
| RTX 5070 12G | 5,199（电商挂价） | 4,599（七彩虹 战斧豪华版 12GB） |
| AMD 9800X3D | 3,299（电商挂价） | 3,799（锐龙7 9800X3D） |
| DDR5 32G 套条 | 1,059（ZOL 参考报价） | 899（金士顿 骇客神条 6000 32GB） |

两站对 5070 Ti 与 5060 8G 的参考报价完全一致；另有一些条目本库采用的「ZOL 电商挂价」明显高于另站报价，说明那条挂价可能是缓存旧价——这类条目现在能一眼看出差异，但仍以来源优先级取价，不用数值差反推谁对。

### 验证
- pytest：398 passed / 20 subtests（含来源列去重复名一条）。
- 未接入的源与原因记在 `启动问题说明.md`：京东（反爬/超时）、淘宝天猫（需登录态）、苏宁（前端渲染无价）、慢慢买（404）、太平洋搜索页（503，仅频道页可用）。

## 未发布（行情口径修正：不再把经销商最低价当市价）- 2026-12-19（第四次构建）

### 问题
用户质疑「行情比市价便宜那么多」。回查 ZOL 页面原文，同一页同时印着三个不同的价：参考报价 ¥8,499、商家报价 ¥6,714–7,225（共 14 家经销商）、在售电商京东价。旧 `_fetch_one` 只从「商家报价」里取最低一条，等于拿经销商的批量/无货挂单价冒充零售市价：5070 Ti 记成 7,054（比参考报价低 17%），5060 8G 记成 2,294（参考 2,699）。更糟的是子页解析只认出 14 家里的 2 家，那个「最低价」连经销商样本都不完整。

### 变更
- `fetch_live.extract_quotes()`：从页面正文分别提取 参考报价 / 经销商区间（含家数）/ 在售电商挂价，解 `&yen;` 实体；纯函数，可离线测。
- `fetch_live.pick_price()`：取价优先级固定为 **电商挂价 → ZOL 参考报价 → 无（保留内置基线）**；经销商挂单永不进 `cur`。规则按来源优先级，不按数值大小推断。
- `_fetch_one` 回传 `price_basis` / `zol_ref` / `dealer`；`app.apply_live_prices` 一并合并，「刷新实时行情」与离线刷新同口径。
- 报告来源格第二行改为显示口径（电商挂价 / ZOL参考报价 / 内置基线），口径旁附参考报价；有经销商区间时补一行「经销商 6,714–7,225（14 家）」。
- GUI「实时行情」页来源列改为「来源·口径 ｜ 经销商区间」，例如 `ZOL参考报价 ｜ 经销商 6,714–7,225（14家）`。
- `data/prices.json` 14 条按新口径重算：5070 Ti 7,054 → 8,499、5060 8G 2,294 → 2,699、DDR4 16G 359 → 1,089（京东在售挂价；参考价 359 与它差 3 倍，两个数都留在条目里供核对），其余多数维持电商挂价；同时写入 `zol_ref` / `dealer`。
- 新增 `tests/test_fetch_quotes.py`（10 条）：三档解析、挂价优先、参考报价兜底、经销商价永不进 `cur`、报告口径与经销商行、基线文案不变。
- `trend` 仍与本文件上一版比对，所以 5070 Ti / DDR4 显示「涨」含口径修正成分，不等于当日涨跌，已在 `meta.live_note` 写明。

### 验证
- pytest：388 passed / 20 subtests。
- `--selftest` 报告含「电商挂价」「ZOL参考报价」「经销商 6,714–7,225」与 8,499 / 1,089 / 1,299。
- 重建并替换附件（第四次）：`PCInsight.exe` 12,711,684 B（SHA256 `E614F7CA5A2272E6BC0130EDFB05BE06D57516F7AE39F991CC4CA6ABB6BC8C46`）；`PCInsight-Setup.exe` 22,841,236 B（SHA256 `BC60208E2DD76FA8E4B0B170586F9D4043BAC66F4FC4E6BEF880256788B25D68`）。本机覆盖安装，`%APPDATA%` 三份数据完好。

## 未发布（行情库当日实抓刷新）- 2026-12-19（第三次构建）

### 变更
- `data/prices.json` 刷新 14 条为 **2026-12-19 当日 ZOL 商家报价实测**：显卡 7 条、CPU 5 条、内存 2 条（DDR4 16G 单条、DDR5 32G 套条）。`cur` 取当日平台最低报价，`trend` 由新旧现价比较得出，`low/high` 并入新价后取区间上下限（历史区间只扩不缩）；每条补 `live_fetched_at`，`source` 记「京东 / 鼎好装机总店(北京总店) / ZOL参考报价」，报告里因此标「ZOL 实时」。
- 未刷新 10 条，`meta.live_note` 写明原因：固态三条（ZOL 列表页持续限流，实测返回空）、二手两条（闲鱼无公开接口）、风冷四条（板块本身即「参考价·非实时」）、DDR4 3200 8G 单条（无对应抓取目标）。不拿估算值冒充实测值。
- 两处测试去掉硬编码价格：`tests/support.py` 新增 `price_of(name)`，`test_gui_plan_price.py` 与 `test_price_estimate_mark.py` 的期望金额改从行情库取。此前写死 ¥3,099 / ¥2,300，行情一刷新就误报失败——测试要锁的是「界面金额来自行情库」，不是某天的某个价。
- 重建并替换 v2.6.9 发行附件（第三次）：`PCInsight.exe` 12,706,441 B（SHA256 `FED5389C254F956062CF225F03922DA416B8E987B8FD1D7C680C96A5C1C80241`）；`PCInsight-Setup.exe` 22,837,449 B（SHA256 `E775295B9F0331CC84BDB77B9DAA2DD07CAA8EBB1AE1F74D35252C3CF80AF525`）。

### 验证
- pytest：378 passed / 20 subtests。
- 新构建 `--selftest`：ok=true，报告含 3,649 / 7,054 等当日价与 `2026-12-19`，旧的 8,899 已消失。
- 本机覆盖安装新构建：`%APPDATA%%\pc_config_helper` 三份数据完好，桌面与开始菜单快捷方式仍指向 `D:\PCInsight\PCInsight.exe`。

## 未发布（开源分发二期：CI + 安装包版本资源 + 截图与免责 + 卸载边界）- 2026-12-19（基线 v2.6.9）

### 变更
- 新增 `.github/workflows/tests.yml`：push / PR 到 main 在 windows-latest + Python 3.12 跑 `pytest tests -q`，并加两道门禁——干净克隆不得含 `data/hardware.db` 与私有配置；跑完不得生成 `data/hardware.db`、不得改动被跟踪文件。
- 安装包补版本资源：新增 `assets/version_info_setup.txt`（FileVersion / ProductVersion `2.6.9.0`、ProductName「电脑智评 PCInsight」、OriginalFilename `PCInsight-Setup.exe`），`build_installer.ps1` 传 `--version-file`；同时修 `assets/version_info.txt` 的固定版本 `2.6.8.0` → `2.6.9.0`（字符串表早已写 2.6.9，二进制固定版本仍是 2.6.8）。
- **修卸载的误删边界（`installer/payload/uninstall.ps1`）**：旧版静默卸载无条件删除 `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\PCInsight` 登记项与 `%APPDATA%\pc_config_helper` 用户数据，不看自己装在哪。把安装包静默装到临时目录做验收再卸载，就会连带清掉机器上另一份正常安装的登记项与用户数据（本次实际发生过一次，已用仓库 `data/` 里的自用副本还原）。现在先比对登记项 `InstallLocation` 与本脚本所在目录：一致才动登记项、快捷方式与用户数据，不一致只删本目录；静默输出加 `owner=` 字段。
- 因安装包字节变化，重新构建并替换 v2.6.9 发行附件（同日第二次）：`PCInsight.exe` 12,706,375 B（SHA256 `A5E402582BD9679D64D74247CB5AA9B1FAEE5A65E4A0D5899E5CADEF63A72F2B`）、`PCInsight-Setup.exe` 22,839,091 B（SHA256 `21B2345A8A7AF602531A517358FD60BECB8993F5FCB4D26AF1F5038377155264`）。
- README 增：CI 徽章、界面预览（概览 / 天梯两张）、数据来源与免责段、测试段 CI 说明、目录结构 `.github/workflows`、英文段 CI 与截图说明；安装段补一句卸载边界。
- 截图存 `docs/screenshots/`，用仓库自带示例配置 `tests/support.py` 的 `CONFIGS["D"]` 渲染；渲染时把 `APPDATA` 指到临时目录，不读写开发者本机配置，机型均为虚构。

### 验证
- 本机全量：378 passed / 20 subtests（17.24s）。
- 卸载边界实测（`APPDATA` 指到隔离沙箱，沙箱内放标记文件）：装到 A → 再装到 B（登记指向 B）→ 静默卸载 A，输出 `owner=False; data_removed=False`，A 目录删除、登记项与沙箱数据保留 → 静默卸载 B，输出 `owner=True; data_removed=True`，登记项与数据一并清除。
- 本地自用升级：`D:\PCInsight` 覆盖安装本次构建，桌面快捷方式「电脑智评.lnk」指向 `D:\PCInsight\PCInsight.exe`，开始菜单含「电脑智评.lnk / 卸载.lnk」；旧包保留为 `PCInsight-旧版20261208.exe`。
- 装后 `PCInsight.exe --selftest`：退出码 0、`ok=true`、报告 56,327 B、含 609 条快照、识别 i5-14600KF、读到已还原的外设清单。

## 未发布（开源分发收口：首个 Release + 测试可复现）- 2026-12-14（基线 v2.6.9）

### 变更
- 测试不再依赖本机 `data/hardware.db`：新增 `tests.support.official_db()`——仓库里有可用库就用，没有（或空库 / 坏库）就用 `scripts/hardware_db/seed_data.json` + `data/benchmarks_pcdev004.json` 在临时目录现场构建等价库；`test_hardware_db.py`、`test_pcdev004.py` 改走该入口。干净克隆不再报 `no such table: hardware`，也不会在仓库里生成空库文件。
- 重新构建 v2.6.9：`PCInsight.exe` 12,707,059 B（SHA256 `C16DEAE47798E3495E223F8058EA95307AEE455EDBA41D0E5CBBEDE8F1347FEE`）、`PCInsight-Setup.exe` 22,836,869 B（SHA256 `B774ED7DE00899937D575372A8B89AA6E16789F92C032D2BD4A6FA2CE2A81E88`）；包内天梯价格快照为 2026-12-13 的 609 条，含 005B / 005C 修复。
- 建立首个 GitHub Release（tag `v2.6.9`），附件即安装包；README 安装步骤改为指向 Releases，并注明未签名与 SHA256 核对方式。

### 验证
- 本机全量：378 passed / 20 subtests。
- 干净克隆（`git archive HEAD`，无 `data/hardware.db`）：378 passed / 20 subtests，且未在仓库生成任何文件。
- 安装包实测：`--silent --dir <临时目录> --no-desktop --no-menu --no-launch` 安装成功；装后 `PCInsight.exe --selftest` 退出码 0、报告 57KB、含 609 条快照与 i5-14600KF 识别；`uninstall_launcher.vbs -Silent` 卸载干净（目录与 HKCU 卸载项均消失）。

### 文档
- README：安装步骤指向 Releases、测试数 302 → 378、目录结构测试文件数 17 → 21、参与贡献补干净克隆说明、英文段安装步骤同步。
## 未发布（天梯价格存量补采：ZOL 产品库 111 条真实参考价）- 2026-12-13（基线 v2.6.9）

### 变更
- 新增采集通道：ZOL 分类产品列表页（`detail.zol.com.cn/<分类>/第 N 页`）逐页解析「型号 + 参考价 + 详情页」，覆盖 CPU / 显卡 / 主板 / 内存 / 电源 / 散热器六类；列表页命中后再对详情页做两轮回查。
- 匹配口径（新增，仅用于批量补采）：厂商命名等价化后整串相等——去掉 `13th Gen` 等代际前缀，`Core`↔`酷睿`、`Ryzen`↔`锐龙`、`Pentium`↔`奔腾`、`Celeron`↔`赛扬` 互认，忽略 `-` `·` `_` `()` 等连接符；主板 / 电源 / 散热器允许剥离固定品牌词表前缀后整串相等。仍是「相等判定」，不用相似度、不用包含关系猜同款。
- 入库校验：详情页标题含全部型号关键片段、详情页参考价存在、两轮抓取值一致、无「即将上市 / 停产 / 暂无报价」状态。
- 数据写入：`data/tier_prices.json` 新增 111 条（CPU 48、主板 39、显卡 16、电源 7、散热器 1），全部记为 `ZOL 参考价` / `媒体参考价（非实时成交价）` / `date=2026-12-13` / `source=localcollector:single:zol`；`updatedAt` 498 条 `2026-11-30 03:00` → 609 条 `2026-12-13 21:30`。
- `data/tier_price_urls.json`：映射 41 → 150 款（CPU 59、主板 56、电源 18、显卡 16、散热器 1），`coverage` 150/2116。
- `data/price_sources.json`：`ZOL 参考价 || 媒体参考价（非实时成交价）` 的 `legacy_count` 87 → 198，来源对数仍 118 组；`_meta` 记录本轮采集口径。

### 数据结果
- 天梯能显示价格的行 476 → 587：CPU 89→137、主板 82→121、显卡 96→112、电源 119→126、散热器 81→82；内存仍只有 9 行可显示（同名多规格无法归属）。
- 剔除清单：13 条候选不合格——10 条详情页无参考价（i9-14900、i7-13700F、i5-14600、i5-13500、i5-14500、R7 5800、i5-9600、i5-8600T、PQ1000P、H100 RGB），1 条 Z890 HERO 处于「即将上市」占位价，3 条 Celeron（G5920 / G5900 / G4930）经二次确认低价为真价后保留。
- 全程未改任何已有记录的价格、日期与旧字段；未改评分、匹配、推荐算法。

### 测试
- `tests/test_price_integrity.py` 的数据基线同步：来源表覆盖条数 498 → 609（来源对数仍 118），断言口径不变。
- 全量 378 passed / 20 subtests（24.57s），无删除、无跳过、无弱化。

## 未发布（内置估算价标识 + 空方案原因修正）- 2026-12-13（基线 v2.6.9）

### 变更
- `build_report._mk()` 增加 `est` 字段；`_db_item()` 只有行情缺项回退内置常量时才置 `est=True`，`_ref_item()`（主板 / 电源 / 机箱参考价）与散热器推荐条目一律 `est=True`。
- 报告与 GUI 渲染：这类价格显示 `¥550（估算）`，散热器表头改「价格(估算)」，复制购物清单同样带「（估算）」；行情价不加标记。
- `plan_empty_reason()`：方案存在但所有条目缺价、总价算不出时，改报「方案已生成，但相关部件缺少行情价格 ……」，不再误报「当前没有需要升级的部件」。

### 测试
- 新增 `tests/test_price_estimate_mark.py`（11 项）：行情命中不打标、回退打标、参考价打标、整机推荐两类并存、无行情时全部估算、散热器方案估算、报告渲染「¥550（估算）」、空方案三种原因分支、GUI 卡片与复制清单标记。
- 全量 367 → 378 passed / 20 subtests（21.79s），无删除、无跳过、无弱化。

## 未发布（缺价写法统一 + 天梯同名多规格价格归属）- 2026-12-13（基线 v2.6.9）

### 变更
- 缺价写法收敛为两种：单元格层一律 `—`，汇总态（报告方案卡预算胶囊、GUI 方案卡胶囊、复制清单预算行 / 总额）一律 `总价待补`；不再出现 `¥待补`、`价格待补`、裸 `¥` 三种写法并存。
- `scripts/build_report.py`：`_fmt_price()` 对 `None` / 空串返回 `—`，有价时自带 `¥` 与千分位；`_pack()` 的总价缺价文案改为 `总价待补`。
- `scripts/core/budget.py`：`money()` 非数值返回 `总价待补`（只服务汇总态）。
- `scripts/report/sections_plan.py`：方案卡与整机推荐条目直接输出 `_fmt_price()` 结果，去掉模板里硬编码的 `¥`，避免 `¥—` 与裸 `¥`。
- 天梯同名多规格：内存 71 组型号同名不同规格（「金百达 银爵」6 个规格，DDR4 8GB×2 至 DDR5 64GB×2），价格快照只按型号名采集、不带规格。旧实现把同一条价格挂到每个同名行（银爵 6 行同显 4,519 元）。现在 `TierData.price_for_row()` 对同名多规格返回空，价格列显示 `—`，详情写「同名 N 个规格 … 记录值 X 元 … 不代表本行规格」；`price_of()` 与价格数值均不改。
- `scripts/tier/page.py`：榜表、收藏与提醒、对比表、价格提醒、价格排序全部改走 `price_for_row()`；本机采集聚合价也只对唯一规格的行显示。

### 影响
- 内存 289 行中 210 行属同名多规格，其中 77 行原本有价格，现降级为 `—`；CPU / 显卡 / 主板 / 电源 / 散热器无同名多规格，不受影响。
- 方案总价、预算过滤、排序、评分、采集、匹配算法与价格数值一律未动；缺价仍按 `report.model.price_num()` 判为「无可靠价格」。

### 测试
- 新增 `tests/test_price_wording_unified.py`（8 项）：`_fmt_price` 缺价 / 空串 / 数字 / 区间 / 文本分支，`money()` 汇总态文案，报告方案卡单元格与预算胶囊渲染，裸 `¥` 与 `¥待补` 断言。
- 新增 `tests/test_tier_spec_ambiguity.py`（7 项）：同名多规格隐藏价格、详情原因与记录值、唯一规格照常显示、同名同规格不误判、价格排序按行归属、无记录不编造、无关型号不受影响。
- 全量 352 → 367 passed / 20 subtests（19.49s），无删除、无跳过、无弱化。

## 未发布（检测层：WMI AdapterRAM 32 位饱和不再当作显存容量）- 2026-12-13（基线 v2.6.9）

### 修复
- `detect_config.ps1`：`Win32_VideoController.AdapterRAM` 是 32 位字段，4GB 及以上会饱和成 4095/4096MB，与真实 4GB 卡的数值无法区分。现在仅在小于 4293918720 字节（<4095MB）时采用，否则留空，界面显示 `—`，不再把 8GB/16GB 卡写成 4GB。
- NVIDIA 走 nvidia-smi、多数驱动走注册表 `HardwareInformation.qwMemorySize`（64 位），都不经过这条兜底，实际容量不受影响。

### 验证
- 本机实跑 `detect_config.ps1 -Base64`：退出码 0，GameViewer 无容量、RTX 5070 Ti = 17094934528 字节（15.92 GiB → 显示 16GB），与修复前一致。
- 阈值分支：4293918719 接受、4293918720 拒绝、4294967295 拒绝、2147483648 接受。
- 全量测试 352 passed / 20 subtests（18.06s）。本次只改 PowerShell 检测脚本，Python 侧零改动，pytest 覆盖不到 PS 逻辑，以实跑与分支验证代替。

## 未发布（显存口径统一：跨型号 + 性能评测）- 2026-12-13（基线 v2.6.9）

> 承接上一条修复，把“显存按可用容量截断”的口径收敛到一处，覆盖 2GB–48GB 全系容量。

### 变更
- `scripts/core/contract.py` 新增 `vram_gb()`：显存字节数 → 标称容量（按最近整数 GiB 取整），2GB 至 48GB 的常见上报值都不会少 1GB。
- `scripts/build_report.py` 的 `vram_text()` 改为委托 `core.contract.vram_gb()`，报告评语与 GUI 概览卡同一口径。
- `scripts/hardware_db/perf_eval.py` 新增同规则 `_vram_gb()`，`gpu_info.vram_gb` 由 `round(..., 1)`（16GB 卡原显示 15.9）改为标称整数，4 处“显存 %.1fGB”文案改为“%dGB”。
- `scripts/app.py` 概览卡的显卡改用 `real_gpus()` 过滤虚拟/串流适配器，与评语一致（原来只过滤 Virtual 与 GameViewer 两个关键字）。

### 测试
- `tests/test_report_gpu_vram.py` 由 18 项扩到 50 项：2048/4096/6136/8192/10240/12282/16303/16376/24564/32768/49140 MiB 全部按标称容量显示，报告引擎与性能引擎交叉校验同一规则，非法输入两处都返回空。
- 全量 320 → 352 passed / 20 subtests（21.49s），无删除、无弱化、无跳过。

### 更正（同批核实）
- 上一条“性能评测按 `cfg.gpu[0]` 会认错卡”是误判：`evaluate_config()` 先用型号匹配挑出真实显卡，`_gpu_info()` 只接收挑好的那一条，虚拟适配器不会顶替。本机 `last_result.json` 实测 `gpu.model = RTX 5070 Ti`、`gpu_info.vram_gb = 16`，原结论撤回。

## 未发布（修复：显存容量文字误显示 15GB）- 2026-12-13（基线 v2.6.9）

> 只改 `scripts/build_report.py`、`scripts/app.py` 与一份新增测试，不改价格、评分、天梯与推荐算法，不改版本号。

### 修复
- `scripts/build_report.py` 新增 `vram_text()`：显存字节数按最近整数 GiB 取整后再显示。原 `int(vb / 1024**3)` 是截断，驱动上报的可用显存（RTX 5070 Ti 实测 16303 MiB = 15.92 GiB）被写成“显存15GB”，与概览卡“16GB · 35°C”自相矛盾。
- `scripts/app.py` 概览卡的显存改调 `build_report.vram_text()`，与评语同源，避免两处格式再次分叉。
- 显存读不到、非数值、为 0 或小到无意义时返回空串：评语不再出现“显存0GB”，概览卡回落 `—`。

### 测试
- 新增 `tests/test_report_gpu_vram.py`（18 项）：16303 / 16376 MiB 均显示 16GB、8188 MiB 显示 8GB、缺失与 0 不输出显存、非法输入返回空串、GUI 与评语共用同一函数。
- 全量 302 → 320 passed / 20 subtests（19.44s），无删除、无弱化、无跳过。

## 文档维护（README 按 v2.6.9 现状重写）- 2026-12-13（基线 v2.6.9，HEAD c7fcad0）

> 只改 `README.md` 一份文档，不改源码、测试、数据、版本号，未合并 main、未打包、未推送。

### 修改
- 重写 README 结构：定位 → 8 个页面功能表 → 安装/源码运行/命令行 → 界面与交互 → 12 项评分口径 → 天梯与价格口径 → HTML 报告章节与引擎模块 → 稳定性 → 数据文件 → 目录结构 → 构建 → 测试 → 已知边界 → 隐私 → 贡献 → 许可证 → English。
- 新增价格性质表（`confirmed` / `pending` / `downgraded` / 缺失非法 四档）与缺价三种写法的对照表（行情卡与 GUI 条目 `—`、报告方案卡条目 `¥待补`、预算胶囊与复制清单 `价格待补`），并注明三者尚未统一。
- 新增报告章节顺序（17 段）、`scripts/report/` 九个模块职责、种子库说明（`seed_data.json`：17 款 CPU / 17 款 GPU / 10 组基准）、测试基线（302 passed / 20 subtests，17 个测试文件）。

### 修正的过期说明
- 天梯六类原写作「CPU / 显卡 / 内存 / 硬盘 / 主板 / 电源」，与数据不符：实际为 CPU / 显卡 / 主板 / 内存 / 电源 / 散热器，行数 509 / 513 / 406 / 289 / 249 / 150，共 2116 行，**天梯不含固态硬盘**。
- 行情分类补充为 6 类 24 条（显卡 7 / CPU 5 / 内存 3 / 固态 3 / 风冷散热器 4（参考价·非实时）/ 二手盘 2），更新时间 `2026-10-23`。
- 补全天梯价格快照（498 条，`2026-11-30 03:00`，离线非实时）、来源映射 118 组、别名表 0 条、桥接表 0 条、可采覆盖 41/2116（CPU 11 / 主板 18 / 电源 12）。

### 验证
- `README.md` 16363 B → 18154 B；SHA256 `AC841056F6E673F676615AE3DA4F47D08499D4FF4D612C34E3E8DADF69D092A0` → `4AAFD4842F968E6A3A47288AE36273C93A4BD65B432769A711DB176F4C3D2F22`；保持 UTF-8 BOM + CRLF。
- 未改任何源码、测试与数据文件；复跑 `python -m pytest tests -q`：302 passed / 20 subtests（23.69s），与改动前一致。

## 未发布（PCInsight-DEV-270-004B 报告价格性质标签 + 人工审核桥接 + R1 语义修正）- 2026-12-11（基线 v2.6.9）

> 报告行情卡的来源格里多了「价格性质」标签：条目自带合法结构化字段才显示媒体参考价 / 店铺挂牌价 / 成交记录价，否则一律「性质未标注」。同时新增人工审核桥接表（初始 0 条）作为并列参考证据，不参与原价、排序、预算与总价。**版本号仍为 v2.6.9**，未合并 main、未打包、未推送；价格数值、`_price_of()`、方案总价、排序、预算过滤、评分与推荐算法一律未动，也未联网采价。分支 `dev/270-004b`（父 `cc561d2`），阶段 B 提交 `e76a6b4`，R1 修正在同分支追加提交。

### 阶段 A 结论（只读盘点，无改动）
- `data/prices.json`：24 条记录 / 24 个唯一名，无 `price_type`、无核实状态字段（`status` 是「1K拉满 · 甜品卡」这类定位描述）。
- 天梯 498 条价格与榜行型号整串 1:1，经 `pricemeta.enrich()` 得 media_reference 393 / retail_listing 54 / retail_actual 8 / unknown 43。
- 两套数据三重实测（原始键、`normalize_model`、报告 `source` 按「·」切分查映射表）**可安全关联 0 条**，故报告条目不借用天梯性质。

### 修改
- `scripts/report/model.py`：新增 `PRICE_TYPE_LABEL`、`VERIFY_STATUS_LABEL`、`SCOPE_TEXT`、`TYPE_SCOPES`、`UNLABELED`、`DOWNGRADED_LABEL`、`nature_of()`、`bridge_path()`、`_bridge_evidence()`、`load_bridge()`；`price_view()` 传分类名，`_price_item(it, cat="")` 由静态方法改实例方法并多返回 `nature / nature_label / nature_tone / nature_trusted / bridge_text / bridge`，新增 `_bridge_text()`。`price_num()` 未改。
- `scripts/report/sections_price.py`：来源格在「内置基线 / ZOL 实时」后追加 `<span class="ptag …">` 性质标签（仅 `cur` 非空时），有桥接证据再加一行 `<div class="dim">`。
- `scripts/report/sections_plan.py`：方案卡与推荐卡各加一行 `<span class="ptag-note">` 说明「总价按报告行情原价相加，不区分价格性质」。
- `scripts/report/layout.py`：banner 的行情来源说明改写为「抓取渠道不等于价格性质」，并补「价格性质」与「已审核同款对照」两段解释。
- `scripts/report/styles.py`：新增 `.ptag / .ptag.ok / .ptag.warn / .ptag.muted / .ptag-note`。
- 新增 `data/report_price_bridge.json`：`{_meta, bridges: []}`，**记录数 0**；字段 `report_name / report_cat / tier_key / price_scope / reason / reviewed` 缺项、缺理由或缺审核状态即整条忽略并记入 `bridge_errors`。

### 价格性质判定规则（R1 修正后为最终口径）
| verification_status | 显示 | 说明 |
| --- | --- | --- |
| `confirmed` + 合法 `price_type` | `媒体参考价` / `店铺挂牌价` / `成交记录价` | 唯一能出已确认性质的情形；`price_scope=family/launch` 追加「（同族/系列最低）」「（首发价）」 |
| `pending` | `待核实` | 不显示任何已确认性质 |
| `downgraded` | `来源已降级／性质未确认` | 不显示任何已确认性质 |
| 缺失 / 非法 / 类型错误 | `性质未标注` | 状态是门禁字段，缺状态即不可信 |

- `price_scope` 只补充粒度，不能把未确认变已确认；性质与粒度语义不兼容（如成交记录价 + 同族/首发）一律回落 `性质未标注`，不硬拼标签。
- 不按平台名（淘宝/天猫/京东/闲鱼/ZOL）、`source` 文本、`live_fetched_at`、价格数值或型号相似度推断性质。
- R1 修正掉两处旧缺陷：① 缺 `verification_status` 时旧实现仍会给已确认标签；② `downgraded` 旧实现显示「媒体参考价·旧数据混写」。

### 测试
- 新增 `tests/test_report_price_nature.py`（26 条）、`tests/test_report_price_bridge.py`（18 条）。
- R1 新增 6 条（pending 不冒充挂牌、downgraded 三种性质都不出已确认标签、缺状态、状态类型错误、粒度不能绕过状态门禁、成交记录 + 同族/首发回落未标注），改写 1 条（原 `test_downgraded_marks_legacy_mix` → `test_downgraded_is_not_a_confirmed_nature`）。
- 全量：**302 passed / 20 subtests**（阶段 B 297 + R1 新增 5，删除 0），20.1s；既有测试未删未弱化未跳过。

### 验证
- 与 `e76a6b4` 数值指纹对比（`git archive` 临时目录，8 组配置）：方案标题/total/budget/条目、四档推荐 total、评分、全部价格单元格完全一致；样例总价 A=3099、C=3099、F=2300。
- 真实渲染（配置 A + 真实 24 条行情）：24 个行情行全部标「性质未标注」，桥接明细行 0 条，`元·参考/元·店铺/元·成交/元·待核` 均 0 次，无 `<script>`。
- `data/prices.json`、`tier_prices.json`、`price_sources.json`、`price_aliases.json`、`tier_hardware.json`、`tier_sku_map.json` SHA256 前后一致；`%APPDATA%\pc_config_helper` 六文件 SHA256 前后一致。

### 已知边界
- 24 条报告价格目前没有任何结构化性质字段，所以真实报告只会出现「性质未标注」；要出现真正的媒体/挂牌/成交标签，需要数据侧补字段（未授权）或人工评审后填桥接表。
- 桥接表始终为空，报告不会虚构对照结果。
- `¥待补` / `价格待补` 与 `—` 是否统一仍未决，本任务未扩大范围。

## 未发布（PCInsight-DEV-270-004A-2 GUI 升级方案页缺价与复制修复）- 2026-12-11（基线 v2.6.9）

> 补上第三处缺价口子：GUI「升级方案」卡片的配件价不再显示 `¥None`，右键/按钮的「复制购物清单」不再复制 `¥None`、也不再因 `it['price']` 抛 KeyError。**版本号仍为 v2.6.9**，未合并 main、未打包、未推送；价格数据、采集、匹配、来源映射、估价与推荐逻辑、报告引擎一律未动。

### 根因
- `scripts/app.py` 的 `_plan_card()` 取 `pr = it.get("price", "")`，然后 `int(str(pr).replace(',', '').replace('¥', ''))`；异常分支直接 `f"¥{pr}"`。方案条目价格来自 `build_report._price_of()`，型号不在行情库时返回 `None`，于是界面渲染成 `¥None`。
- `copy_shopping_list()` 直接拼 `¥{it['price']}`：缺键时 KeyError（被外层 `_on_error` 捕获成「复制失败」），缺值时复制出 `¥None`。
- 该缺价态真实可达：把 `prices.json` 里的 `RTX 5060 Ti 8G` 去掉后，方案A 立即出现 `price=None`（`total=None`、预算文案「价格待补」），实测旧版界面与剪贴板都是 `¥None`。

### 数据字段盘点
- 方案/推荐条目的 `price` 来源：`_price_of()` 取行情库 `cur`（正整数）或内置参考价常量 `SUPPORT_REF_PRICE`（正整数），单位元、含义为该配件参考购买成本（估算），不是实付、不是状态码。
- 型号不在行情库 → `None`；`build_recommended_systems` 走 `_db_item` 时会回退内置参考价，所以推荐卡片几乎不会出现 `None`，缺价主要出现在「推荐升级方案」。
- 未发现 0/负数/格式化字符串作为业务值出现；这些一律按「无可靠价格」处理。

### 修改
- `scripts/app.py`：新增 `App._plan_price_text(v, grouped=True)` 静态方法——`price_num(v) is None` 返回 `—`，否则卡片沿用原格式化（千分位）、复制沿用原文 `¥{v}`；判定复用 `report.model.price_num()`，不复制第三套规则。
- `_plan_card()` 价格单元格改为 `self._plan_price_text(it.get("price"))`；`copy_shopping_list()` 改为 `self._plan_price_text(it.get("price"), grouped=False)`，价格取值改为 `.get()`。
- 未改方案排序、推荐结果、评分、`build_report` 与 `scripts/report/`。

### 展示规则
| 情形 | 方案卡 | 复制清单 |
| --- | --- | --- |
| 缺键 / None / 空串 / 非数字 / 0 / 负数 / NaN / ±Inf / 布尔 | — | — |
| 有效正整数 | `¥3,099`（千分位，原格式） | `¥3099`（原文，原格式） |
| 有效浮点 | 原写法（如 `¥2500.5`） | 原写法 |

> 备注：方案卡的「预算」胶囊仍显示引擎给的中文文案「价格待补」（来自 `build_report._pack`），不是 `¥0` 也不是 `¥None`，本轮不动引擎文案。

### 测试
- 新增 `tests/test_gui_plan_price.py`（32 条）：12 条缺价输入参数化 + 8 条有效值/分组格式 + 缺键 + 与旧公式逐字一致 + 真实行情全有价 + `price=None` 仅由缺型号触发 + 方案页真实数据渲染（无 `¥None`、无裸 `¥`、行序与引擎一致）+ 缺价显示 `—` + 重进页面仍 `—`、补价后恢复 `¥3,099` + 复制有价格式不变 + 复制缺价不报错 + `price` 键缺失不 KeyError + 用户数据未被改 + 行情页/概览页不受影响。
- 全量：**253 passed / 20 subtests**（004A-1 基线 221 + 新增 32），17.3s；原有测试未删未弱化。

### 真实运行
- 最大化真 Tk：方案A 缺价行显示 `—`，推荐配置各行 `¥899 / ¥2,300 / ¥550 / ¥320 / ¥200 / ¥280 / ¥180` 与千分位不变；剪贴板为 `显卡: RTX 5060 Ti 8G  —`；恢复行情后同条回 `¥3,099`、剪贴板 `¥3099`；无 Tk 回调异常。
- 基线 a6207d9 同场景对照：界面 `¥None`、剪贴板 `¥None`（worktree 检出验证）。
- `%APPDATA%\pc_config_helper` 六个文件 SHA256 前后一致。

### 已知边界
- 方案卡预算胶囊「价格待补」为引擎文案，未改为 `—`（改它需动 `build_report`，超本轮范围）。
- 方案页在 1330/1700 宽窗口下价格列紧贴右边缘（历史布局，与本轮修改无关），最大化后完整可见。

## 未发布（PCInsight-DEV-270-004A-1 GUI 行情页缺价显示修复）- 2026-12-11（基线 v2.6.9）

> 补上 004A 漏掉的一半：GUI「实时行情」页签的现价列不再把缺价显示成 `¥0`，与报告页共用同一套判定。**版本号仍为 v2.6.9**，未合并 main、未打包、未推送；评分、价格数据与采集、匹配算法、来源映射、报告引擎一律未动。

### 根因
- `scripts/app.py` 的 `App._update_prices_tab()` 用 `f"¥{it.get('cur', 0):,}"` 取现价：键缺失时补 `0`、值为 `None` 时格式化抛异常，前者直接把缺价渲染成 `¥0`。
- 004A 只在报告侧（`report/model.py` 的 `price_num()`）建立了「有限正数才算价格」的判定，GUI 行情页没接上，于是同一份数据两个页面两个口径。

### 修改
- `scripts/app.py`：新增 `App._price_cell(v)`（静态方法），内部 `from report.model import price_num` 复用 004A 的判定，有效正数返回 `f"¥{n:,}"`，其余返回 `—`；`_update_prices_tab` 的插入行由 `f"¥{it.get('cur', 0):,}"` 改为 `self._price_cell(it.get("cur"))`。
- 没有复制第二套数值规则，`scripts/report/` 一行未改（避免动 004A 已完成实现）。字符串型 `"2500"` 不猜数字、一律 `—`，与报告页一致。

### 展示规则（行情页现价列）
| 情形 | 显示 |
| --- | --- |
| 字段缺失 / None / 空串 / 非数字 / 0 / 负数 / NaN / ±Inf / 布尔 | — |
| 有效整数 / 有效浮点 | 原值，如 `¥2,500`、`¥2,500.5` |

### 测试
- 新增 `tests/test_gui_prices.py`（22 条）：15 条单元格规则参数化 + 混合缺价行渲染（含分类行与其余列不变）+ 刷新后补价/回退 + 顺序与「行情：N 类 · M 项」计数不变 + 整体容器异常不崩溃且可恢复 + 真实 24 条行情无 `¥0` + 价格历史 SHA256 前后一致。
- 全量：**221 passed / 20 subtests**（原 199 + 新增 22），16.3s；原有测试一条未删未弱化。

### 真实运行
- 真 Tk 打开「实时行情」：30 行（6 类 24 项），现价全为 `¥` 开头、无 `¥0`；内存副本删掉 `RTX 5060 8G` 的 `cur` 后该行现价显示 `—`，涨跌/来源等其余列不变；恢复真实库后 30 行与原始逐格一致；把整页数据换成非法容器时提示「行情数据缺失或格式异常，本页暂空」，窗口不崩。全程无 Tk 回调异常。
- `%APPDATA%\pc_config_helper` 6 个文件 SHA256 前后一致（含 `price_history.jsonl`）。

### 已知边界
- GUI「升级方案」页与右键复制文本仍用 `it.get("price")` / `it["price"]`，缺价会显示 `¥None`（不是 `¥0`），不在本轮行情页范围，未改。

## 未发布（PCInsight-DEV-270-004A 报告缺价显示修复）- 2026-12-11（基线 v2.6.9）

> 本轮只修报告行情卡的缺价展示：无可靠价格显示 `—`，不再回退 `¥0`。**版本号仍为 v2.6.9**，未合并 main、未打包、未推送；评分算法、价格匹配与来源映射、采集逻辑、`data/prices.json` 一律未动。

### 根因
- `scripts/report/model.py` 的 `ReportModel._price_item()` 把 `cur/low/high` 的非数值值统一回退成 `0`（缺 `cur` 补 0，缺 `low/high` 补 `cur`），`sections_price` 再用 `¥{cur:,}` 渲染，于是缺价条目显示 `¥0`；同时位置算不出区间，固定成 50%，星级固定「中位，不急」。
- 另一种隐性失真：只有 `cur`、没有历史区间时，`low/high` 被补成 `cur`，报告会显示「历史最低 = 历史最高 = 现价」，位置固定 50%。
- 天梯页（`tier/pricemeta.cell_text`）对无记录本来就返回 `—`，两处口径不一致。

### 数据契约（确认 0 不是合法报价）
- `data/prices.json` 24 条记录：`cur/low/high` 全为正整数（本轮测试 `test_data_contract_prices_are_positive_numbers` 锁定）。
- 采集链路 `fetch_live` 只接受 50–200000 的整数报价；`app` 合并实时价用 `if hit and hit.get("cur")`，0 本身也不会被合并。
- 因此 0 / 负数 / NaN / Inf / 空串 / 非数字 / 布尔值一律按「无可靠价格」处理；真实正数（含小数）原样显示，不改数值、不改千分位格式。

### 修改
- `scripts/report/model.py`：新增 `price_num()` 统一取数（有限正数才返回数值，否则 `None`）；`_price_item()` 缺价时 `cur/low/high/pos/stars/buy_tip` 均为 `None`，只有区间完整且 `high > low` 才计算位置与星级；`high == low` 仍按既有口径取 50%。
- `scripts/report/sections_price.py`：新增 `_money()`，缺价单元格渲染 `—`；位置与性价比两列在无价格时显示 `—`（不再画 50% 进度条、不再给星级）。
- `scripts/build_report.py`：`estimate_resale()` 三条折价分支加 `cur > 0`，0/缺失不再折算成「≈0 元」；其余逻辑未改。

### 展示规则
| 情形 | 现价 | 历史最低/最高 | 价格位置 | 性价比 |
| --- | --- | --- | --- | --- |
| 字段缺失 / None / 空串 / 非数字 / 0 / 负数 / NaN | — | — | — | — |
| 只有 cur，没有区间 | 原值 | — | — | — |
| cur + 完整区间 | 原值 | 原值 | 按区间计算 | 按位置分档 |

### 测试
- 新增 `tests/test_report_price_missing.py`（18 条）：数据契约、缺失键、None、空串、非法文本、布尔/NaN、0、负数、有效整数、有效浮点、只有现价、位置与星级为空、模型视图字段、卡表一致、真实 24 条价格原样渲染、结构与转义、残值忽略 0。
- 全量：**199 passed / 20 subtests**（原 181 + 新增 18），13.1s；原有测试一条未删未弱化。

### 回归对照
- DEV-270-004 的 16 个固定场景重跑：**16/16 与基线逐字节一致**（真实价格不含缺价，行为不变）。
- 新增 9 个缺价场景做前后对照（用 worktree 检出 60b26ed 跑旧代码）：`float_price` 完全一致；其余 8 个差异全部落在行情表的价格/位置/性价比单元格内，正文、评分、雷达、方案、页脚前后完全一致；`¥0` 出现次数由 3 降为 0。
- Edge 渲染对照：旧版缺价行显示 `¥0 ¥0 ¥0 / 现价位置 50% / ★★★☆☆ 中位，不急`，新版同行为 `— — — / — / —`，表格布局无塌陷。

### 真实运行
- 真 Tk 界面点「一键检测并生成报告」：报告落隔离临时目录、状态栏正常、浏览器 1 次 `file:///`、无 ERROR、`_EXC_RECENT` 为空；报告 52,969 字符、行情 30 行、无 `¥0`；`%APPDATA%\pc_config_helper` 6 个文件大小与 SHA256 前后一致。

### 已知边界（本轮未改）
- GUI 的「行情」页签（`app.py` `_update_prices_tab`）同样用 `it.get('cur', 0)` 取数，缺价会显示 `¥0`；它不属于报告页，且现有数据契约下不会触发，本轮未改，留待后续决策。
- 报告方案卡的单价来自 `gen_upgrade_plan`，缺价显示「¥待补」（既有文案，不是 `¥0`），本轮未改。
- 报告仍不展示天梯页的「参考/店铺/成交/待核实」性质（DEV-270-004 已列为待拍板事项）。

## 未发布（PCInsight-DEV-270-004 报告引擎模块化）- 2026-12-10（基线 v2.6.9）

> 本轮只做 HTML 报告引擎的结构拆分，**发行版本号仍为 v2.6.9**，未合并 main、未打包 EXE、未推送；评分算法、硬件检测、价格匹配与来源映射、用户配置、真实价格历史一律未动。

### 结果：报告输出零变化
- 重构前先固定基线：用 `tests/support.py` 的固定数据跑 16 个场景（A–H 八组配置、空配置+空行情、`prices=None`、空 categories、重外设、有快照/无快照、指定预算与用途、字段注入 XSS），把 HTML 存到 `%TEMP%\pcinsight_270_004\before\` 并记录 SHA256。
- 重构后同数据重跑同样 16 个场景，**16/16 逐字节一致**（仅"生成时间"字段在对照时归一化），最大文件 59,639 B。也就是说评分、价格、文案、空行、缩进、SVG 坐标全部未变。

### 拆分结构（新包 `scripts/report/`，共 1,011 行）
| 模块 | 职责 | 行数 |
| --- | --- | --- |
| `context.py` | `ReportServices`：渲染真正需要的能力显式列出，由 `build_report` 调用时注入 | 48 |
| `model.py` | 报告数据准备：归一化入参、画像、行情视图（价格位置/星级）、雷达数据、功耗、刷新率、快照差异 | 198 |
| `styles.py` | 内联 CSS（深色主题 + 640px 响应式），原样搬运 | 83 |
| `layout.py` | 文档外壳、页头信息条、章节顺序、页脚说明 | 103 |
| `sections_price.py` | 价格与行情卡片（现价/最低/最高/涨跌/位置/性价比/平台店铺/比价） | 45 |
| `sections_eval.py` | 当前配置评测表 + 内联 SVG 雷达图 + 逐项评分条 | 94 |
| `sections_hardware.py` | 功耗测算与电源余量、游戏帧率预估 | 83 |
| `sections_plan.py` | 升级前后对比、推荐升级方案、整机推荐配置单 | 83 |
| `sections_system.py` | 核心结论、开发者备注、快照对比、装机进度、目标总览、散热器、残值 | 188 |
| `engine.py` | 入口与协调器：按固定顺序渲染并交给 layout 拼装 | 64 |

- `scripts/build_report.py`：1,422 → 791 行；`build_html` 由 **672 行 → 12 行**（只剩兼容入口），渲染逻辑 0 行留在单文件里。
- 依赖方向单向：`build_report`（领域内核）→ `report`（渲染）；`report` 不 import `build_report`，用 `ReportServices` 注入既有函数，避免循环依赖，也不存在第二套评分/价格口径。

### 兼容面
- `build_html(cfg, prices, rows, bottleneck, plan, psu_watt, periphs, budget, usage)` 签名、默认值、返回值不变；`generate_html` / `main` 未改。
- 模块级 `build_report.SNAP_DIR` 仍是唯一快照目录来源（每次调用时读取），`monkeypatch` 该常量的既有测试继续生效；快照保留最近 10 份的行为不变。
- 异常兜底原样保留：快照对比失败 `LOG.exception("快照对比生成失败")`、整机推荐失败 `LOG.exception("整机推荐生成失败")`，日志文案未改。

### 测试
- 新增 `tests/test_report_engine.py`（33 条）：文档完整性、空数据/缺失字段（5 类异常配置）、硬件内容、评分与 `evaluate` 一致、行情数值与来源标识、实时 ZOL 与内置基线、价格位置与星级、缺字段降级、天梯价格性质未回归、报告不消费天梯单元格格式、无 `<script>` 与 CSS 完整、比价链接保留、XSS 转义（标签/属性/javascript 伪协议）、UTF-8 无 BOM 往返、输出路径与文件名、`main()` 落盘与打开浏览器、生成失败不破坏既有报告、入口签名与三条调用链等价、渲染确定性、A–H 八组、渲染不写项目目录、方案/空方案、快照、外设章节、包内无反向依赖、`build_html` 是否已瘦身。
- 全量：**181 passed / 20 subtests**（原 148 + 新增 33），13.8s；原有 148 条一条未删未跳过。

### 真实运行验证
- 真 Tk 界面点「一键检测并生成报告」：报告落在沙箱临时目录、状态栏「报告已生成并打开浏览器」、浏览器仅请求 1 个 `file:///` 本地地址、无弹窗、无 ERROR 日志、`_EXC_RECENT` 为空；`%APPDATA%\pc_config_helper` 6 个文件大小与 SHA256 前后一致。
- Edge 无头渲染同一份报告：深色主题、中文、雷达图、评分条、功耗/帧率卡、方案卡、行情表全部正常，未出现排版塌陷。

### 已知限制（本轮未改，非重构引入）
- 报告页价格来自 `data/prices.json`（行情基线），不展示天梯页的「334 元·参考」价格性质；DEV-270-003 的性质体系只作用于天梯页，本轮不把两者合并（合并属于功能变更）。
- 行情条目缺 `cur/low/high` 时，报告仍回退显示 `¥0`（重构前行为）。天梯页才是 `—` 口径；是否改成 `—` 需单独决策。
- 报告本身不含 JavaScript（交互只有比价超链接），因此没有"脚本模块"，用测试锁定"无脚本 + 链接完整"。

## 未发布（PCInsight-DEV-270-003 价格匹配与价格可信度）- 2026-12-10（基线 v2.6.9）

> 本轮只改价格的匹配、来源语义与展示口径，**发行版本号仍为 v2.6.9**，未重新构建安装包，未合并 main，未联网采价，未改动任何价格数值。

### 数据盘点：指令写 497 条，实测 498 条
- `data/tier_prices.json`（125,791 B，`updatedAt=2026-11-30 03:00`）实际 **498** 条记录、498 个归一化后唯一的型号键（无重复键）；字段分布：`date/platform/price/store` 各 498、`trend` 147、`price_ts` 330、`source` 330。
- 旧 `platform` × `store` 共 **118** 个组合，全部逐对核对，未做模式推断。

### P0 严格型号匹配（`scripts/tier/pricemeta.py` + `scripts/tier/data.py`）
- 删除 `price_of()` 的“子串包含且唯一命中”分支，改为：归一化（NFKC + 统一 `×` + 去空白 + 小写）后**整串相等**才命中；一个型号可对应多条记录，由 `pricemeta.pick()` 按「采集日期 → `price_ts` → 价格性质（成交 > 挂牌 > 媒体参考 > 待核实）→ 低价 → 原始键」选出唯一一条，输入顺序无关。
- 命中不到返回 `None`，界面显示 `—`，不再为了覆盖率放宽标准。
- 新增 `data/price_aliases.json`：人工审核别名专用，每条必须写 `tier_name` / `price_key` / `reason` / `reviewed`，缺一项运行时忽略；**当前为空表**，元数据里逐条记录了 28 条原模糊命中的复核结论（全部判为不同型号）。
- 复核结果：原 28 条单命中的模糊串价全部切断（`RX 6900`≠`6900 XT`、`3900/3600`≠`XT`、`1080`≠`1080 Ti`、`T600`≠`RT600 TC`、`A360`≠`DA360 PRO ARGB`、`天策`≠`天策Ⅱ RGB`、`PQ1000P`≠`PQ1000P ATX3.1` 等）；另有 11 条原本就是多命中返回 `None`，本轮同样保持 `None`。
- 覆盖率未下降：2116 行里 553 行命中（与旧算法“精确 + 归一化相等”的 553 行完全一致，零丢失），1563 行无价显示 `—`。

### P0 来源语义规范化（`data/price_sources.json`）
- 旧 `platform` / `store` 混装了来源平台、媒体名、价格性质与店铺名。新增 `data/price_sources.json`：按 118 个旧组合逐对映射到 `source_type`（media / retailer / unknown）、`source_name`、`store`（仅真实店铺，否则空）、`price_type`（media_reference / retail_listing / retail_actual / unknown）、`price_scope`（sku / family / launch）、`status`（confirmed / downgraded / pending）、`note`，并保留 `platform` / `store_legacy` / `legacy_count` 供审计。
- 分类结果（按记录数）：媒体参考价 353 已确认 + 40 降级、店铺挂牌价 40 已确认 + 14 降级、成交记录价 8、**待核实 43**。合计 498。
- 关键判定：
  - 媒体来源的 `store` 一律清空，`中关村在线|京东`（26 条）、`中关村在线(京东报价)|京东`（6 条）、`太平洋产品库|京东`、`IT之家首发价|京东` 等降级为媒体参考价并注明“旧数据店铺字段写电商平台，已剔除”。
  - 平台是电商、店铺字段却写媒体或短视频的（`京东|ZOL在售京东价` 6 条、`京东|京东(抖音…)` 6 条、`京东|京东自营(IT之家报道)` 等）标 `pending`，不猜成任一方。
  - 慢慢买 / 什么值得买 / BigGo 转录价（含 `京东自营(慢慢买…)`、`京东自营(慢慢买)` 平台）标 `pending`。
  - `ZOL 排行榜参考价`、`同族/同系列最低`、`同芯片板型最低` 标 `price_scope=family`，明确不是单一型号报价；`首发价` 标 `launch`。
  - 拼多多、抖音电商、`抖音/淘宝`、`抖音/太平洋产品库` 渠道价标 `pending`。
- 读取层兼容：`pricemeta.enrich()` 遇到已带 `source_type`/`price_type` 的新格式记录以自己的字段为准；旧格式查表；两者都没有就 `unknown/pending`。原始 `tier_prices.json` 一个字节没动（价格、日期、platform、store 全部原样保留）。

### P0 展示口径（`scripts/tier/page.py`）
- 榜单列头「参考价」→「价格」，单元格 `334 元·参考` / `850 元·店铺` / `1380 元·成交` / `240 元·待核` / `—`；列宽按最长单元格实测算，不再挤掉型号列。
- 状态栏改为「数据更新 … · 价格快照 2026-11-30 03:00（内置离线快照，非实时行情）」并给出标签图例；带 `*` 仍表示离线快照超 30 天。
- 详情面板价格段改为多行：`3599 元 · 店铺挂牌价` / `来源：京东 · 技嘉京东自营旗舰店` / `采集：2026-10-07（离线快照，64 天前，已超过 30 天）` / 判定说明 / 口径提示（媒体参考价只作量级参考、挂牌价不等于成交价、待核实不视为成交价）。
- 对比页新增「价格性质」「价格来源」「快照性质（内置离线快照，非实时）」三行；收藏页新增「性质」列；目标价对话框与价格提醒提示均带性质。
- 在线采价全部失败时，状态栏文案追加「在线采价失败，已回退内置离线快照（更新 …，非实时行情）」，不伪造更新时间。

### 测试
- 新增 `tests/test_price_integrity.py`（28 条）：6 组后缀防串价、28 条原模糊命中逐条复核、显存/代际/ATX 版本/ARGB 版本不合并、归一化不删规格、无子串回退、别名表（有理由才生效 / 仓库内为空表）、多记录选择确定性、同日期优先成交价、旧格式富化、新格式尊重自带字段、未映射来源标待核实、498 条原值与旧字段不被改写、来源表 118 组全覆盖与枚举合法、媒体不填店铺、媒体参考价不出现“成交”、挂牌价带店铺、同族口径标注、无价显示 `—`、快照离线标识与回退文案、快照时间不伪造、详情文案、真实 Tk 窗口的价格列与状态栏。
- 全量：**148 passed / 20 subtests**（原 120 + 新增 28），17s。

### 已知限制
- 待核实 43 条（8.6%）仍显示价格，但明确标“待核实”，未做来源考据；要消掉只能人工核对原始出处后改 `data/price_sources.json`。
- `data/price_sources.json` 是按旧字符串逐对核对的映射，未来新增采集记录若出现新组合，会落到 `unknown/pending` 而不是被猜。
- 本轮未做真实联网采价，因此“店铺挂牌价”是否仍在线可买、是否已下架，均未验证。

## 未发布（PCInsight-DEV-270-002 GUI 主路径测试建设）- 2026-12-10（基线 v2.6.9）

> 本轮只建 GUI 回归测试 + 一处最小必要修复，**发行版本号仍为 v2.6.9**，未重新构建安装包，未合并 main。

### 新增：两条业务主路径的 GUI 自动化测试（8 条，全部真实 Tk 窗口）
- `tests/gui_harness.py`：GUI 测试夹具。真窗口 + 全量隔离——`APP_DATA_DIR` / `USER_PERIPH_PATH` / `LAST_RESULT_PATH` / `LIVE_CACHE` / `tempfile` / `webbrowser` / `messagebox` / 日志 handler 全部改指向 pytest `tmp_path`，`run_detect` 换固定测试数据，停掉启动即跑的自检与自动抓价。测完逐项还原，避免污染同进程其它测试。
- `tests/test_gui_main_paths.py`：
  - P0-1 检测→报告：真实按钮点击 → 检测结果进状态 → 评分引擎收到同一份数据 → 报告落在临时目录且含 CPU/显卡/主板/硬盘与对应评分 → 状态栏、按钮可用态、进度条收放正确 → 浏览器只收到一条本地 URL → 无未处理异常；另测报告生成失败（提示框「报告生成失败」+ 日志含堆栈 + 界面回到可重试）与检测无数据（不崩、可重试）。
  - P0-2 粘贴导入：真实 Toplevel 里敲文本、点「识别预览」、点「添加选中项」→ 校验型号/类型/规格/状态 → 落盘 → `load_peripheral_doc()` 重读与内存逐字段一致；重复数据默认不勾并标「已存在」、只写新增项；空输入与非法格式只提示不写盘；保存失败时内存态回滚、界面回空表占位行。
- `tests/smoke_gui_main_paths.py`：手工冒烟，可见窗口把两条路径走完并打印 19 项逐项结论（含窗口可见、8 个页面构造、报告大小与内容、外设重读一致、真实用户目录前后一致、沙箱清理），顺手截图到 `%TEMP%\pcinsight_gui_smoke\`。

### 修复：外设导入保存失败时内存态没回滚
- 原 `commit()` 先 `self.periphs.append(...)` 再写盘，写失败只提示不回滚 → 界面显示已导入、磁盘里却没有，重启即丢。
- 改为保存前留内存快照，写失败时回滚列表、刷新外设表，提示文案改为「已撤销刚才的导入」，日志同时记堆栈。

### 测试
- 全量：120 passed / 20 subtests（原 112 + 新增 8）。
- 隔离：测试跑在全量临时目录，真实 `%APPDATA%\pc_config_helper` 文件清单与大小在跑前跑后一致（用例内自校验）。

## 未发布（PCInsight-DEV-270-001 稳定性基础）- 2026-12-10（基线 v2.6.9）

> 本轮只做稳定性修复，**发行版本号仍为 v2.6.9**，未重新构建安装包。

### 新增：界面异常不再静默
- 注册 `root.report_callback_exception`：界面回调里抛出的异常写入 `app.log`（含堆栈），并在界面弹一条「操作失败：…（已记录日志）」的轻提示。
- 同时接管 `sys.excepthook` 与 `threading.excepthook`：主线程、后台线程的未捕获异常同样进日志；三个入口按「异常类型 + 消息」去重，3 秒内重复只记一次并注明重复次数。
- 日志写入本身失败、提示窗构建失败都不会再抛出，避免二次崩溃。

### 修复：后台线程不再直接碰 Tk
- 新增 `App.push_ui(fn, *args)` 作为后台线程更新界面的唯一入口；窗口关闭后直接丢弃。
- 天梯采集线程原来对每条结果调用 `self.app.root.after(0, …)`，现改为 `push_ui`，由主线程 80ms 轮询统一执行。
- 采集过程中若程序退出，线程立即停止派发新请求，状态文案改为「采集已中断（程序退出）：已完成 x/y」。

### 修复：实时行情进度条从未生效（v2.6.x 遗留）
- 后台把进度塞成 `(None, (d, t))`，主线程解包成 `_on_refresh_progress((d, t))` 抛 `TypeError`，被 `except` 吞掉后只留一行错误日志，进度条不动。
- 改为扁平入队后实测：一次刷新收到 14 条进度（`正在获取实时行情… 1/14` 起），日志无 `TypeError`。

### 修复：关键静默吞异常改为留痕
- 天梯页：历史聚合失败、自动补价启动失败、采集单条失败、价格提醒检查失败、失败原因写盘失败均记警告；按钮/状态栏在窗口关闭后刷新失败降为 debug。
- `fetch_live`：请求重试、系列列表页解析失败、单型号抓取失败、工作线程异常均记日志（同一 URL/型号只留一次完整堆栈，其余靠 `price_errors.json` 追溯）。
- `price_live`：搜索页/详情页请求失败、进度回调失败留痕。
- `price_hist`：目录创建失败、历史写入失败、历史读取中断、损坏行均留痕；`price_errors.json` 读取失败降为 debug。

### 测试
- 新增 `tests/test_ui_safety.py` 11 条：异常钩子入日志并带堆栈、日志失败不二次崩溃、重复异常去重计数、`push_ui` 只入队并在关闭后丢弃、80ms 轮询保留、进度回调两参数契约、采集线程零 Tk 访问、采集异常留痕且状态正确、退出中断、真 Tk 下钩子生效且窗口存活、真 Tk 下队列回调在主线程执行。
- 全量：112 passed / 20 subtests。

## v2.6.9 外设粘贴即导入 - 2026-12-08（基线 v2.6.8）

### 新增：一段文字粘进去，外设自动识别入库
- 「我的外设」页新增「批量粘贴导入」按钮：把外设清单整段粘进文本框，程序按行（也支持分号分隔）识别类型、型号、规格、状态与备注，先给可编辑预览，再一次性写入 `peripherals.json`。
- 类型按关键词在句中**最早出现的位置**判定，所以「机箱 玩嘉孤勇者 海景房 M-ATX 散热器限高157mm」不会被「散热器」三个字带到散热去。
- 型号取「规格记号之外的连续片段」，不再先删规格再拼残余，`鑫谷 GM850W`、`雷神 JQ27F210`、`瓦尔基里 EL125` 这类字母数字混排型号保持完整；纯规格行（如 `电源 750W 金牌`）允许型号为空。
- 规格识别覆盖瓦数、80PLUS、模组、ATX 版本、12V-2x6、热管/解热、尺寸限高、分辨率、刷新率、面板、板型等；`非金牌` 优先于 `金牌` 匹配，不会被算成金牌电源。
- 状态词（已装机 / 在用 / 已退役 / 备用 / 吃灰）写进部件名，退役件按既有规则不参与评分；`备注:`、`说明:` 或竖线 `|` 之后的内容记为备注。
- 预览里每条可勾选是否导入、可直接改型号 / 规格 / 评分 / 备注；与已有外设同类型同型号的条目自动识别为「已存在」并默认不勾选，避免重复入库。
- 「编辑外设」窗口列表现在显示备注，并新增「编辑备注」按钮，补充或改写单条备注不用重录整项。
- 新增解析器 `scripts/periph_parse.py`（纯本地、不联网、不猜型号，认不出的行进提示）与 12 条回归测试；全量 101 passed / 20 subtests。真实窗口做过程序化点击冒烟：4 行文本 → 3 条新增（重复显示器未勾）→ 备注与型号均正确落库。

## v2.6.8 报告雷达图修复 - 2026-12-08（基线 v2.6.7）

### 修复：报告里的「评分雷达图」整块空白
- 报告原来从 `cdn.jsdelivr.net` 拉 ECharts，再在页面里 `echarts.init()` 画图。没网、CDN 被墙、或浏览器拦了脚本时，图就整块空白，只剩右侧分数条，看不出形状。
- 改为在生成报告时用 Python 直接算好坐标、输出**内联 SVG**：网格圈、轴线、评分多边形、五个/四个维度标签、顶点圆点全部烘进 HTML。单文件离线双击就能显示，不再执行任何外部脚本，也不再发出任何网络请求。
- 布局同步调稳：图表与右侧分数栏居中成组，窄屏自动上下堆叠（沿用原有响应式规则）。
- 新增回归测试 2 条：轴数与标题一致、报告内不得出现 `cdn.jsdelivr.net` / `echarts` 且必须含内联 SVG；全量 89 passed / 20 subtests。

## v2.6.7 深层缺陷修复 - 2026-12-08（基线 v2.6.6）

这一版只修「会让人打不开、看不见、对不上」的缺陷，不改评分口径、不改价格来源。

### 修复：数据文件坏掉时程序根本起不来
- `prices.json` / `peripherals.json` 被截断、顶层变成数组、缺 `categories` 时，原来在窗口创建阶段就抛异常直接退出（用户侧表现为「双击没反应」）。
- 现在读取失败或结构不对一律退回空库并记 `meta.load_error`，首屏状态栏 + 气泡提示「行情库结构异常，已按空库启动」；其余页面照常可用。
- `apply_live_prices()` 收到 list/None/坏分类/坏条目时逐层跳过，不再 `AttributeError`；实时缓存只接受 `{"items": {...}}` 结构。
- 命令行 `build_report.py` 的 `load()` 同样加守卫：配置/行情/外设任一文件坏掉也照常出报告（缺数据处显示 `—`）。

### 修复：后台线程直接碰 Tk，长采集时可能整窗卡死/报错
- 实时行情与硬件检测都在子线程跑，原来在子线程里直接 `root.after(...)` 回调 UI——Tk 非线程安全，长时间采集或刚启动就关闭时会出现 `main thread is not in main loop` / 回调丢失。
- 改为子线程只往 `queue.Queue` 投结果，主线程每 80ms 取一次执行；单条回调异常只记日志，不影响后续刷新。

### 修复：关闭窗口后 Tcl 刷 `invalid command name`
- 定时检测（600ms）与提示气泡的 `after` 任务在窗口销毁后仍会触发。
- `_on_close` 现在先置 `_closing`、停刷新线程、取消定时检测与气泡任务，再存窗口几何再销毁；`set_status` / `toast` / `_auto_detect` 同时加关闭保护。

### 修复：价格历史并发追加写出半行 JSON
- App 后台补采 + 手动「抓最新价」+ 命令行 `collect_prices.py` 同时写 `price_history.jsonl` 时，逐行写可能交错出半行，后续整文件解析失败。
- 改为整批拼一个 payload 一次写入，遇到 Windows 文件占用退避重试 4 次（0.05/0.10/0.15s），仍失败返回 0 且不改动原文件。
- `pick_least_recent()` 原来对每个型号都整文件扫一遍（41 款读 41 次），改为一趟算完，行为不变。

### 其它
- 概览页在没有外设数据时，标题行补「外设未录入，评分偏保守」，避免把「0 项外设」误读成评测缺项。
- 版本升到 `v2.6.7`；新增 11 条容错测试（`tests/test_data_guards.py`），全量 88 passed / 20 subtests。

## v2.6.6 稳定性修复 - 2026-12-08（基线 v2.6.5）

全面体检后的修复版，不改价格口径，只修「用起来会出错/看不清」的地方。

### 修复：天梯同名行把整张表刷崩
- 内存条有 71 组同名不同规格（如同系列 8G/16G 3200），行 iid 只用「类别|型号」会重复，切换分类/搜索/收藏时抛 `Item ... already exists`，整表停在半刷新状态。
- 现在 iid 带行号（`类别|型号|序号`），收藏、联动对比、价格提醒的取值解析统一按前两段拆分，同名不同规格可正常共存。

### 修复：右侧详情面板被挤窄、表格被窗口裁掉
- 天梯三列价格加上去后，窄窗口会把右侧「详情 / 联动对比 / 收藏与提醒」压成一条，表格也顶到窗口右缘。
- 右栏固定 300px 并保留自己的折行，主体左侧改为吃剩余空间；型号列按「页面宽度 - 右栏 - 其它列」动态算出可用宽度，实测 1330×830 窗口下型号能完整显示到 `AMD Ryzen 9 9950X3D2 Dual Edition`，1040×680 窗口下仍保留 300px 右栏、其余列交给横向滚动。
- 「收藏」不再单独占一列：收藏行在名次前打 `★`，省下一列宽度给型号。

### 修复：超长型号硬截断
- 如「AMD Ryzen 9 9950X3D2 Dual Edition」会在列宽处被切成半截字母。
- 改为按列宽二分测量、末尾补「…」，整行不再出现半个字符。

### 其它
- 行情页增加数据格式守卫：`prices.json` 结构异常时页面显示「行情数据缺失或格式异常」，不再抛异常落到日志。
- 「我的外设」空表时显示引导行（安装版发行包按脱敏规则不带本机外设，需自行录入）。
- 版本升到 `v2.6.6`；全量测试仍为 77 passed / 20 subtests。

## v2.6.5 价格版：实时采集 + 基线 + 近 30 天低 - 2026-12-08（基线 v2.6.4）

只做“价格能不能信、是不是新的”这一件事；不做电商登录态抓取，不承诺全网最低成交价。

### 价格口径（先说清楚再谈数据）
- 采集源只有一个：**ZOL 详情页的“参考报价”**，标注为 `S2 媒体参考价`，不是电商实时成交价。
- ZOL 商家报价子页是 JS 渲染，静态抓不到多店铺价（实测 109KB 页面里 `¥` 出现 0 次），所以本机不冒充“全网最低价”。
- 每条记录都带 `url` + `raw`（详情页价格节点原文）+ `at`（采集时间），可在详情面板逐条复核。

### 新增：本机价格历史
- 落盘 `%APPDATA%\pc_config_helper\price_history.jsonl`，append-only，只追加成功采到的价。
- 采集失败只写 `price_errors.json`（原因 + 次数），**绝不覆盖、绝不清空已有价格**。
- 聚合口径：当前价 = 最新一条；`基线` = 近 90 天样本中位数（样本 < 3 条显示 `—`）；`30天低` = 近 30 天有效样本最小值；超 30 天的记录标“过期”，不参与基线/最低。

### 新增：天梯页价格三列 + 抓最新价
- 表头改为 `名次 / 型号 / 参考价 / 基线 / 30天低 / 参数… / 收藏`，价格列紧跟型号，窄窗口也先看到价格。
- 参考价优先显示本机刚采到的价（30 天内）；否则用离线快照，快照超 30 天加 `*`。
- 工具栏新增「抓最新价」：只采当前分类已接入的型号，按“最久没采”排序，单次上限 20 个，串行限速 4 秒。
- 启动 25 秒后静默补采 3 个最久没采的型号，不开窗、不弹提示、不占前台。

### 新增：型号 → ZOL 详情页映射（`data/tier_price_urls.json`）
- 从 ZOL 排行榜页建索引（cpu 82 / vga 75 / mbo 92 / mem 76 / power 97），用“型号关键词必须完整出现且后一位不是字母/数字/中文修饰词”的严格规则对齐。
- 覆盖 **41 / 2116 款**（CPU 11、主板 18、电源 12）：覆盖率低是刻意选择——宁缺不错。显卡天梯是芯片级（如 `GeForce RTX 5070`），ZOL 收录的是整卡（如 `影驰 RTX 5070 骁将`），口径不一致，故显卡不自动映射；散热器 ZOL 没有可用索引（`sanreqi` 页为空）。
- 未接入的型号在界面上明确显示 `—`，并在详情面板写“该型号未接入自动采集（不推算、不用同族价顶替）”。

### 新增：静默采集入口（给计划任务用）
- `PCInsight.exe --collect-prices --limit 20 --cat cpu`：程序本身是 `--windowed` 打包，无控制台，计划任务调用时全程后台，不闪黑框。
- 开发态等价命令：`python scripts\app.py --collect-prices --limit 20`。
- 采集模块 `scripts/price_live.py`（抓取/核对/映射）、`scripts/price_hist.py`（历史/聚合/文案）、`scripts/collect_prices.py`（CLI）全部纯标准库，随 exe 一起打包。

### 修复：浅色主题低对比度文字（用户反馈「部分内容看不清」）
- 浅色调色板里的二级文字整体压深：`MUTED` #4d5a73→#3f4c63、`SUBTLE` #77839a→#5a6679、`NOTE` #56637a→#4b576b、`DETAIL_KEY` #5b6982→#4b5870、`FAINT` #8a95a8→#6a7484、`FAINT2` #808b9e→#626c7b、`HINT` #7b8799→#66707f、`TH_FG` #445069→#3c465a、`DISABLED_FG` #9aa4b5→#7c8697。
- 结果：浅色下小字号说明文字对白底对比度从 2.7–3.6 提升到 4.5–8，深色调色板不动。
- 顺带把天梯表列宽策略收口：型号列 190–220px 上限、全列 `stretch=False`，表格映射后再落一次宽度，9 列不再把右侧详情面板挤小。

### 实测
- 单型号 1 次详情页下载（复用已解析的 URL，不再重复下载），9 个型号 9/9 成功：5600X ¥1510、7500F ¥1239、A520M-A PRO ¥499、B450M MORTAR MAX ¥449。
- 新增 11 条价格口径测试，全量 **77 passed / 20 subtests**。

### 其它
- 天梯表列宽改为“型号列不参与拉伸”，9 列不再把右侧详情面板挤出窗口；列宽在表格映射后重新落一次，避免 ttk 默认 200px 撑爆布局。
- 版本升到 `v2.6.5`。

## v2.6.4 检测提速与首屏秒开 - 2026-12-08（基线 v2.6.3）

功能与评测口径不变，只把“等”的时间压下去。

### 检测提速：换掉三个慢模块命令
| 用途 | 原来 | 现在 | 本机实测 |
|---|---|---|---|
| 物理盘总线/介质/健康度 | `Get-PhysicalDisk`（要加载 Storage 模块） | `MSFT_PhysicalDisk`（CIM） | 960ms → 20ms |
| 分区容量 | `Get-Volume`（会连网络盘一起枚举） | `Win32_LogicalDisk`（CIM，只取本地盘） | 952ms → 16ms |
| 已连网卡 | `Get-NetAdapter`（要加载 NetAdapter 模块） | `Win32_NetworkAdapter`（CIM） | 748ms → 约 40ms |

整条检测脚本实测 **4422ms → 2641ms（约 -40%）**，字段名与取值保持不变（NVMe / SSD / Healthy / OK）。要注意 Storage 命名空间的 `OperationalStatus` 枚举和通用 CIM 不同，`2` 才是 OK，已单独建表映射。

### 首屏秒开
- 检测成功后把结果缓存到 `%APPDATA%\pc_config_helper\last_result.json`（含主机名与时间）
- 启动时若缓存属于同一台机器且不超过 7 天，先用它把概览与性能页渲染出来，标注“上次检测 xx:xx（正在后台刷新）”，随后真实检测覆盖
- 换机器、超过 7 天、文件损坏时完全不使用缓存，行为与从前一致

### 列宽
- 窗口比基准列宽更窄时，固定列保原宽、可伸缩列按比例压缩（不低于最小宽），不再把最右侧的“评语”列挤出可视区
- 实测：1040×680 窗口下概览表宽 754px，列宽 146 / 274 / 68 / 263，合计 751px，全部落在表内

### 天梯页加载
- `price_of()` 原来每查一个型号就把整张价格表重新归一化一遍（500 行榜单 = 125 万次正则），改为首次建立归一化索引并缓存查询结果
- 实测天梯页首次渲染 **528ms → 189ms**；深浅色切换 440ms → 327ms（顺带受益）

### 其它
- 分区列表改按盘符排序（C / D / E），与系统“此电脑”顺序一致
- 版本升到 `v2.6.4`

## v2.6.3 开源脱敏 - 2026-12-08（基线 v2.6.2）

把仓库与发行产物里的开发者机器信息清理干净，功能与评测口径不变。

### 移除的个人/本机内容
- `data/config.json`：这是实机检测结果（CPU、主板、BIOS 版本、内存颗粒厂商与插槽、显卡驱动、分区盘符与剩余空间、网卡型号），已从版本库和本地数据目录移除，并加入 `.gitignore`
- `docs/preview/*.png`：9 张界面与报告截图，画面里带本机 CPU/显卡/内存/显示器型号，已从仓库移除
- `CHANGELOG` 中涉及“本机/已装机/购买价/散热器型号/备份绝对路径/开发机身份”的表述，统一改为平台级描述（如“14 代 i5 + RTX 50 系”“850W 金牌电源”）
- `tests/support.py` 的 H 组夹具：把与本机一一对应的电源、散热、机箱、显示器、硬盘、主板换成通用件，CPU/显卡保留公开型号以继续校验数据库匹配
- `BUILD.md`：去掉带用户名的 SSH 私钥路径与公钥指纹、本地备份绝对路径；`build.ps1` 的示例路径改为 `~/.ssh/id_ed25519`
- `build.ps1` / `build_installer.ps1`：删除硬编码的开发机 Python 绝对路径，改为自动查找（`python.exe` → `%LOCALAPPDATA%` 常规安装位 → `C:\Python312`），找不到时提示用 `-Python` 指定
- 文档与占位文本里的示例型号改为常见配置（12400F / RTX 4060 / B760M），内部数据集代号统一改为 `PERF-EVAL-1.0`
- `docs/pcdev004_import_and_backup.md`：把带用户名的 Junction 路径改成通用写法，保留“Junction 下用 sqlite3 建库会静默失败”的技术结论

### 构建侧防泄漏
- `build.ps1` 新增打包暂存目录：复制 `data/` 时剔除 `config.json`、`peripherals.json`、`host_notes.json`、`config.local.json`，再交给 PyInstaller。这样自己本机继续保留实机数据，但发布出去的 exe / 安装包里不会带
- 校验：`pytest` 66 passed / 20 subtests；`v2.6.3` 的 exe 与安装包均以暂存目录构建

## v2.6.2 字号放大与后台静默 - 2026-12-08（基线 v2.6.1）

界面可读性与“不打扰”两件事，不动评测口径与数据结构。

### 字号与版面
- 新增整窗字号倍率 `UI_FONT_SCALE = 1.18`，所有 `font=(FONT, n)` 统一走 `fnt(n)` 换算，最小字号不低于 8
- 表格行高 34 → 40，`Treeview.Heading` 内边距放宽到 `(8,11)`，标签页内边距 `(16,9)`
- 列宽基准按同一倍率放大（`minwidth` 44×倍率），默认窗口 1240×780 → 1330×830，天梯右侧详情栏 376 → 386
- 天梯表头改为按真实字宽实测（`tkfont.measure` + 26px 余量），修掉放大后出现的“CPU Marl”“加速频”之类截字；超长型号仍可横向滚动，并保留悬停完整提示
- 深色/浅色两套主题各自复核：概览、性能评测、硬件天梯三页的表头、KPI 卡、系统信息条均无挤压错位

### 后台静默
- 新增 `run_hidden()`：Windows 下以 `STARTF_USESHOWWINDOW`（`SW_HIDE`）+ `CREATE_NO_WINDOW` 启动子进程，`run_detect()` 改用它。启动后的自动检测不再弹出控制台抢占前台，`nvidia-smi` 等子进程继承同一隐藏控制台
- 卸载链路重做：安装时生成 `uninstall_launcher.vbs`（wscript 宿主），注册表 `UninstallString` 与开始菜单「卸载.lnk」都改指向它；新增 `QuietUninstallString`（`-Silent`）
- 实测对比：只加 `powershell -WindowStyle Hidden` 时仍能抓到一个短暂可见的 `ConsoleWindowClass` 窗口；换成 wscript 宿主后，交互卸载只出现确认对话框（`#32770`），静默卸载 0 个新窗口
- `卸载电脑智评.bat` 保留为手动兜底，双击时仍有 cmd 自身的一闪（已知边界，已写入 BUILD.md）

### 验证
- `pytest -q` 66 passed / 20 subtests；`py_compile` 覆盖 `app.py`、`tier/page.py`、`installer.py`
- 构建 `release\v2.6.2\PCInsight.exe`（12,565,188 B，SHA256 `AFBED69B…065A93`）与 `PCInsight-Setup.exe`（22,695,647 B，SHA256 `2F9D8A86…99A20`）
- 静默安装到 `D:\PCInsight` 后：版本资源 2.6.2.0、注册表 `DisplayVersion 2.6.2` + `QuietUninstallString`、桌面与开始菜单快捷方式齐备；启动监控 15 秒内 0 个控制台窗口，浅色与深色截图均正常
- 卸载回归：wscript 静默卸载后目录、注册表项、快捷方式全部清除（数据目录按 `-KeepData` 保留）；随后重新安装回 v2.6.2

### 构建脚本
- `build.ps1`、`build_installer.ps1` 重新保存为 UTF-8 with BOM：无 BOM 时 Windows PowerShell 5.1 会因中文注释误码报 `The string is missing the terminator`（`pwsh` 下不报）

## v2.6.1 深浅色主题 - 2026-12-07（基线 v2.6.0）

把原先硬编码的深色配色改成可切换的双主题，解决“深色界面对比度不足、看久了眼睛疼”。

### 主题系统
- `scripts/app.py` 引入 `PALETTES`（dark / light 各 42 个同键色值）与 `_apply_palette()`，`C_*` 常量在运行时被当前主题回填
- 主题切换不重建控件：`_theme_maps()` 生成旧色→新色的映射，`_recolor_widgets()` 按 `_COLOR_OPTS` 递归重着色（含 `selectbackground`、`troughcolor`、`insertbackground` 等），Treeview 的 tag 颜色由 `_retag_tree()` 单独换算
- `mk_button()` 在事件触发时按角色解析颜色，切换主题后 hover 不会刷回旧色
- 切换顺序固定为「换调色板 → 重建 ttk 样式 → 重着色 → 最后设根底色」；先设根底色会让新白底被当成旧主题的标题色再映射一次，整窗发暗
- 顶栏按钮「◐ 切换到浅色 / ◑ 切换到深色」，快捷键 `Ctrl+T`，帮助窗口新增【外观】段
- 选择写入 `%APPDATA%\pc_config_helper\settings.json` 的 `theme` 字段，启动前读取，默认浅色（白底黑字）

### 表格与滚动条
- 天梯模块 `scripts/tier/page.py` 同步支持 `apply_palette()`，行色、详情关键色改读注入的 `C_*`
- 修掉长期存在的「深色界面里出现系统白底滚动条」：ttk 的 `Slim.Vertical.TScrollbar` 在 Notebook 标签内的个别实例会被 clam 默认样式缓存顶掉，改 style/layout 均无效。最终放弃 ttk 滚动条，改为自绘 `SlimScroll`（Canvas 圆角滑块，10px 厚、最小 26px，支持拖拽、点轨道翻页、悬停变色、跟随主题重绘），全项目 9 处滚动条统一替换

### 版本
- 版本号 2.6.1 / 2.6.1.0，FileDescription `电脑智评 PCInsight V2.6.1（深浅色主题）`

## v2.6.0 品牌统一与安装版 - 2026-12-07（基线 v2.5.3）

品牌、分发方式与开源化，不改评测口径、评分规则与数据结构。

### 更名
- 中文名定为《电脑智评》，英文名 `PCInsight`；窗口标题、顶栏、关于信息统一为 `电脑智评 PCInsight v2.6.0`
- 主程序文件名改为 `PCInsight.exe`，版本资源 FileVersion/ProductVersion `2.6.0.0`，ProductName `电脑智评 PCInsight`
- 数据目录保持 `%APPDATA%\pc_config_helper` 不变，避免老用户数据需要迁移

### 安装程序（新增）
- 单文件 `PCInsight-Setup.exe`（22.7 MB），界面可选择安装位置，默认 `D:\PCInsight`，无 D 盘时回退到 `%LOCALAPPDATA%\Programs\PCInsight`
- 可选创建桌面快捷方式、开始菜单项、安装完成后启动；许可证文本框带滚动条，完整展示 GPL-3.0 摘要与隐私说明
- 写入 `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\PCInsight`，在“应用和功能”中可见、可卸载
- 支持静默安装：`--silent --dir "<路径>" [--no-desktop] [--no-menu]`

### 卸载程序（新增）
- 安装目录内提供 `卸载电脑智评.bat` + `uninstall.ps1`，开始菜单同时放置卸载项
- 卸载前弹窗三选一：卸载并删除本机数据 / 只卸载程序保留数据 / 取消
- 支持静默卸载：`uninstall.ps1 -Silent [-KeepData]`；会清理快捷方式、注册表项与程序目录
- 修复：`uninstall.ps1` 无 BOM 时 PowerShell 5.1 读取中文乱码导致解析失败，构建脚本已强制补 BOM

### 开源化
- 许可证 GPL-3.0（全文入库 `LICENSE`），README 改为中英双语开源说明，安装说明随包分发
- 仓库脱敏：不收录个人外设清单 `peripherals.json`、开发者本机备注 `host_notes.json`、本机数据库 `hardware.db`、构建缓存与发行产物；另提供 `data/peripherals.sample.json` 模板

### 验收
- 安装→启动→卸载闭环实测：静默安装到临时目录（5 个文件）、注册表登记项、启动后概览与检测正常；静默卸载后目录与注册表项均已清除
- 正式安装到 `D:\PCInsight`，桌面与开始菜单快捷方式、注册表项均生成
- `pytest -q`：**66 passed, 20 subtests passed**；`py_compile` app.py / build_report.py / tier/page.py / installer.py 通过
- 产物：`release\v2.6.0\PCInsight.exe`（12,546,428 字节 · SHA256 `10EFBC5C9E70B0F19ABC950F8725AE42DC140D90589CC43B095AAC3B6DFB3808` · 2.6.0.0）
- 产物：`release\v2.6.0\PCInsight-Setup.exe`（22,676,324 字节 · SHA256 `289FD31CB9C3B47A00B246AB4D8367859A0A4B822CCCF74585ACE5ABFACBFA5A`）

### 入库
- 代码与文档已推送到 GitHub 私有仓库 `huazhao698/pc-insight`，远端 `main` = `e1540bb`（后随本次文档回填再追加一次提交），跟踪文件 83 个（不含 exe、数据库与个人清单）
- 本机 `github.com:443`（HTTPS）连接被重置，推送改走 SSH 22 端口，密钥用默认的 `~/.ssh/id_ed25519`；踩坑记录见 `BUILD.md`

## v2.5.3 天梯显示修正与干净环境验收 - 2026-12-07（基线 v2.5.2）

只改天梯页三处显示，不动数据、口径与价格规则。

### 缺陷修复
- 处理器榜单「CPU Mark」表头被列宽压成「CPU Ma」：`_rebuild_columns` 在 CPU 分类下把 score 列由 62 加宽到 80，表头与数值都完整
- 天梯左栏横向滚动条在列宽未超出时仍常驻，底部多出一条空槽：改为用 `xscrollcommand(first,last)` 判定，只有 `last < 1.0` 才 `pack` 显示，空间够时 `pack_forget`，需要显示时插回列表上方（`before=self.tree`）
- 未选择型号时右栏「详情」全空白：补「— 使用说明 —」占位，说明参数 / 价格快照 / 公开基准三段内容与六类榜单切换，选中型号后由真实详情替换（`_fill_detail` 覆盖）

### 验证机首次运行验收
- 机器身份：构建机与验证机为两台不同机器，硬件配置不同（验证机为 14 代 i5 + RTX 50 系显卡）
- 用临时 `%APPDATA%`（`%TEMP%\pcc_2nd\AppData_final`）启动正式 exe，不改动真实用户数据
- 首次运行自动从内置数据建 `hardware.db`（139,264 字节，与包内一致），未生成 `tier_user.json`
- 自动检测：CPU / 显卡（含驱动版本与日期，来源 nvidia-smi）/ 内存 / 主板 / BIOS 均能正确读出
- 天梯页：处理器 509 条、数据更新 2026-10-11 12:04、价格快照 2026-11-30 03:00；「CPU Mark」表头完整、无空横向滚动条、右侧显示使用说明
- 性能评测页（Ctrl+8）：CPU 单核 4250 / 多核 38199、GPU 图形 32429 / 计算 18023，数据完整度 6/6，场景表与状态行正常
- 版本号显示 `v2.5.3`，窗口默认 1258×827

### 测试与构建
- `pytest -q`：**66 passed, 20 subtests passed**
- `build.ps1` 默认 `-Tag v2.5.3` / `-Name pc-config-helper-v2.5.3`；产物 `release\v2.5.3\pc-config-helper-v2.5.3.exe`（12,546,971 字节 · SHA256 `66A4AF8FA9297F19B90534BDB9FC0DFA6199772FBEEEA255908F877B92E0FE6B` · 2.5.3.0）
- 桌面 exe 已覆盖（同哈希）；旧版本产物已归档到本地备份目录，仅保留最近一代

## v2.5.2 间距收口与驱动信息 - 2026-12-07（基线 v2.5.1）

只改显示层与驱动采集，不动任何评测口径、评分与价格规则。

### 间距基线
- 新增 `PAD_PAGE=28`、`GAP_CARD=14`、`PAD_CARD=16`、`PAD_TABLE=12` 四个常量，概览 / 行情 / 外设 / 升级方案 / 装机进度 / 数据库 / 性能 / 天梯七页统一引用
- 卡片外边距、卡片内边距、表格内缩、分栏间距、按钮行间距不再各页各写一套；`_card()` 去掉未使用的 `padx/pady` 形参
- `_page_shell` 页边距 28、标题 17 号、副标题 10 号；`_stat` 高度 84→92、数值 19 号、标签 9 号

### 顶栏 / 导航 / 状态栏
- 顶栏：高度随内容（`pady=18`）、logo 46→48、标题 18→19、副标题上距 4、行情徽标 10 号 `padding (16,8)`、右侧报价说明改弱色
- 导航宽 198→204，导航项 11 号 `padding (18,12)`；修掉选中项被单独设成 10 号粗体、比未选中项小一号的问题
- 底部快捷键提示 8→9 号弱色；检测状态框 `padding (12,10,11)`；状态栏字号与弱色统一

### 表格
- `Treeview` 行高 32→34；表头 `padding (6,9)→(8,10)`
- 天梯右栏 340→376，「详情 / 联动对比 / 收藏与提醒」三页签间距不再挤在边缘

### 系统与驱动（新增）
- 概览页新增「系统与驱动」薄卡片：`系统版本 · 主板 · BIOS · 显卡驱动（版本 + 日期） · 显卡温度`，随窗口宽度重设换行；未检测时显示占位文案
- `detect_config.ps1` 显卡循环新增 `driver_date`、`driver_source` 两个字段：NVIDIA 命中 `nvidia-smi` 时用公开版本号（如 621.47）覆盖 WMI 内部版本，日期取 `DriverDate` 格式化为 `yyyy-MM-dd`
- `app.py` 新增 `real_gpus()`（过滤 Virtual / GameViewer / Remote Display / Basic Microsoft / Continuous 等虚拟适配器）、`driver_text()`、`driver_age_days()`（正则解析 `YYYY-MM-DD`，解析失败返回 `None`，不推断）
- 驱动超过 365 天时，信息条追加橙色「约 N 个月未更新」；虚拟适配器不参与判断
- `config_summary()` 增加「显卡驱动」行；HTML 报告顶部徽标增加 `显卡驱动 621.47（2026-11-28）`

### 其他
- 数据库页详情框补初始说明「选中上方型号后，这里显示规格、来源与缺失字段…」，未选型号时不再是大片空白
- `_cell_tip` 浮层坐标按屏幕右缘收敛（最多留 240px），并吞掉 Toplevel 创建异常，避免贴边被裁或 Tk 回调报错

### 测试与构建
- `pytest -q`：**66 passed, 20 subtests passed**
- `build.ps1` 默认 `-Tag v2.5.2` / `-Name pc-config-helper-v2.5.2`；产物 `release\v2.5.2\pc-config-helper-v2.5.2.exe`（12,545,652 字节 · SHA256 `3CD3BCFE01BEFC56ACA4239F7FD7B3A4F02AECE79F72601091BFF007AE1C5B6A` · 2.5.2.0）
- 桌面 exe 已覆盖（同哈希）；旧版本产物已归档到本地备份目录，仅保留最近一代

### 界面级验收（真实窗口截图核对）
- 概览页 1280×830：顶栏标题 19 号、导航选中项与其余项同字号；「系统与驱动」条显示 `系统 Microsoft Windows 10 专业版 19045 · 主板 MS-Terminator B760M D4 · BIOS H7.8G · 显卡驱动 621.47 (2026-11-28) · 显卡 45°C`
- 天梯页 1280×830：右栏 376 后三页签完整、详情首行「【显卡 · 第 N 名】示例显卡」
- 行情 / 数据库 / 性能三页同条件核对：卡片外边距一致，表格无新增裁切
- 桌面正式 exe 冒烟（1258×827）：左上角显示 `v2.5.2`，概览 12 项评测与评语列完整
- 1040×680 最小窗口：概览表列宽压缩，评语列需横向查看（沿用 v2.5.1 的有意降级）

## v2.5.1 界面清晰度优化 - 2026-12-07（基线 v2.5.0）

只改显示层与解释器定位，不动任何数据、评分口径与业务规则。

### 对比度与字号
- `C_MUTED` 由 `#8a94a8` 提到 `#a7b3c8`，新增 `C_SUBTLE=#7f8ba1` 专供页脚/版本号等最弱信息；正文提到 `#eef2fb`
- Treeview 行高 30→32；表头 `9 号粗体 + muted` 改为 `10 号粗体 + #cbd6ea`，`padding (10,9)→(6,9)`（给窄列让出字宽）
- 导航按钮 10→11；页副标题 9→10；卡片小标题 9→10 粗体；状态行 8/9→10；概览 KPI 说明 8→9
- 补 `TNotebook` / `TNotebook.Tab` 样式：页签 10 号、padding (16,7)，选中态 `#23314c`，不再用系统默认灰底
- Combobox padding 改为 (7,5)；按钮 disabled 前景 `#5a6478→#828da3`；状态栏快捷键提示 `#3d4658→C_SUBTLE`

### 天梯页
- 搜索框加占位提示 `搜索型号：如 4060、12400F、B760M、DDR5 6000`，聚焦清空、失焦恢复，搜索时按占位判定为空串
- 型号列自适应：按当前可见行的最长型号实际像素宽度加宽（130–240 区间），窗口缩放时重算；`收藏` 列宽 38→46，表头不再被压成「收」
- 右栏 `ttk.Notebook` 去掉 `width=360,height=320` 的硬尺寸，改由 5:4 栅格分配，修掉详情文字被窗口右缘裁切
- 收藏表压缩为 类别 40 / 型号 90 / 当前快照 64 / 目标价 58 / 状态 72，型号列显示短名（去 `GeForce` 等前缀），五列在 340px 右栏完整显示；「已达目标价」绿、「等待降价」灰
- 对比表头同样改用短名（`RTX 5060` / `RTX 5060 Ti`），字段列 76、型号列 110，两列并排不再出现 `GeForce RTX 507…`
- 详情 Text 改分层 tag：小节标题（参数 / 价格快照 / 公开基准 / 口径）强调色加粗，字段名 `#93a4c0`、取值正文色，含「较旧 / 无快照」的取值标橙
- 收藏行整行前景标橙（`fav` tag），与斑马纹 background tag 并存，选中态仍可辨

### 其他页面
- 硬件数据库：搜索框加占位提示，字号 10→11；新增表内空态提示「还没有载入数据：输入型号搜索，或点右上角『匹配本机配置』」，搜索结果为空时改为「没有匹配型号：可换更短的关键词…」；详情 Text 9→10、`wrap=char`
- 概览：评语列权重 1.7→2.1（型号 2.2→2.0），把剩余宽度更多留给评语；外设页 型号/规格 1.0、备注 2.2
- 性能评测：瓶颈分析与基准来源两处 Text 改 10 号 + `wrap=char`；`分项目成绩`、`基准来源`、`瓶颈分析`、场景判断四处小标题统一 10 号粗体

### 通用能力（新增）
- `f_measure(text, size)`：缓存 `tkfont.Font` 做像素测量，供列宽自适应与截断判断复用
- `_cell_tip(tree)`：在 `_fit_columns` 内自动挂载；鼠标移到被列宽截断的单元格时弹出深色浮层显示完整文本，未截断不弹，离开即销毁
- `_placeholder(ent, var, text)`：通用输入框占位提示

### 中文换行缺陷
- 全部 `tk.Text` 的 `wrap="word"` 改为 `wrap="char"`。中文没有空格，`word` 会把整段当成一个“单词”，导致性能评测的瓶颈分析出现横向溢出与横向滚动条

### 缺陷修复
- `run_detect()` 原先直接 `subprocess.run(["powershell", ...])`；在 `%PATH%` 不含 `powershell.exe` 的终端（如 pwsh 7 会话）里抛 `FileNotFoundError`，一键检测直接失败。新增 `ps_exe()`，按 `powershell → pwsh → %SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe` 顺序解析，全部找不到才回退命令名
- 由此 `tests/test_release.py::TestDetectContract::test_detect_contract_live` 恢复通过

### 测试与构建
- `pytest -q`：**66 passed, 20 subtests passed**
- `build.ps1` 默认 `-Tag v2.5.1` / `-Name pc-config-helper-v2.5.1`；产物 `release\v2.5.1\pc-config-helper-v2.5.1.exe`（12,540,587 字节 · SHA256 `AC9AC59D2EA2AFF51CACD5693A66D7C22F7A0055A515ACC4721245640823EFA0` · 2.5.1.0）
- 桌面 exe 已覆盖（同哈希）；旧版本产物已归档到本地备份目录，仅保留最近一代

### 界面级验收（真实窗口截图核对）
- 天梯详情页（1240×800）：513 行榜单型号完整显示；右栏详情「参数 / 价格快照」分层清晰，12999 元快照标橙；搜索占位提示可见；状态行「共 513 款 · 数据更新 2026-10-11 12:04 · 价格快照 2026-11-30 03:00」
- 联动对比：`RTX 5060` / `RTX 5060 Ti` 两列表头完整，14 行字段 + 参考价 + 快照日期
- 收藏与提醒：五列完整，「已达目标价」绿色显示
- 概览页：KPI、12 项评测、评语列字号提升；外设页、装机进度、硬件数据库、性能评测四页同条件截图核对无新增裁切
- 1040×680 最小窗口：型号列出现横向滚动条属预期降级，右栏详情仍完整可读

## v2.5.0 硬件天梯集成 - 2026-12-06（基线 v2.4.0）

集成方向：**电脑配置评测与升级助手为主程序，硬件通（天梯图项目）的榜单能力作为第八页模块并入**。天梯图自身的 exe 与项目本轮未改动，处置另议。

### 数据（只读，随包）
- 新增 `data/tier_hardware.json`：六类榜单 2,116 条（CPU 509 / 显卡 513 / 主板 406 / 内存 289 / 电源 249 / 散热器 150），`updatedAt=2026-10-11 12:04`
- 新增 `data/tier_prices.json`：价格快照（平台、店铺、采集日期、走势），`updatedAt=2026-11-30 03:00`
- 新增 `data/tier_bench/`：公开基准成绩 21 条 + 定义 / 来源 / schema 版本 / crosswalk（34 条 ID 映射）
- 新增 `data/tier_sku_map.json`、`tier_spec_url_map.json`、`tier_vendor_spec_urls.json`
- 全部以 `tier_` 前缀落位，不改动既有 `prices.json` / `hardware.db`，原有页面零影响

### 新增模块 `scripts/tier/`
- `data.py`：只读加载与查询。`CATS / CAT_LABEL / FIELDS / SHORT_COLS / SCORE_LABEL`；`search()` 支持关键词、品牌、只看收藏、按名次/定位分/价格排序；`price_of` 精确→去空格全等→唯一包含，歧义返回 None 不猜；`price_age/price_note/price_trend`（≥10 天标「较旧」）；`row_brand` 按型号前缀归类厂商；`bench_for` 经 crosswalk 的 `slug→pcht_model` 索引挂成绩；`detail_lines` 输出参数 / 价格快照 / 本机历史 / 公开基准 / 口径声明
- `store.py`：`TierStore` 存 `%APPDATA%\pc_config_helper\tier_user.json`（`favs / compare / alerts / alert_log / snapshots`），`MAX_COMPARE=4`、`MAX_SNAPSHOT=40`；跨类别、满 4 款、重复加入均拒绝并返回中文原因；目标价非正整数拒绝；同日同价快照去重；tmp + `os.replace` 原子写
- `page.py`：`TierPage(parent, app)`，不 import app（用 `sys.modules[type(app).__module__]` 取 `mk_button` 与配色，避免循环导入）；左榜单 + 右三页签（详情 / 联动对比 / 收藏与提醒）；启动查一次价格提醒并每 30 分钟循环

### GUI 接入
- 导航新增第 7 项「硬件天梯」（位于硬件数据库与性能评测之间），`show_page("tier")` 触发 `on_show()` 刷新；`Ctrl+8` 直达，帮助窗文案由「七个页面」改为「八个页面」
- 天梯模块导入失败时显示红色错误页并带原因，不崩溃主程序
- App 顶部版本号 `v2.4.0 → v2.5.0`；`assets/version_info.txt` 改 2.5.0.0

### 显示与窗口
- 新增 `_enable_dpi_awareness()`：启动时 `SetProcessDpiAwareness(1)`，失败回退 `SetProcessDPIAware()`，再失败静默跳过。修掉 125% 缩放下窗口被位图放大导致的右侧裁切与文字发虚
- `_restore_geometry()` 增加 DPI 迁移：旧记录没有 `scale` 字段时按当前缩放比例换算尺寸与坐标，`_save_geometry()` 写入 `scale`，避免反复放大
- 天梯页左右分栏改 5:4；榜单与对比表都补横向滚动条；`tk.Text` 显式 `width=1`，不再用默认 80 字符撑宽右栏；右栏 `pack_propagate(False)` 固定最小请求宽度，窄窗口下优先保住左榜单

### 测试与构建
- 新增 `tests/test_tier.py` 16 个用例：六类条数、行结构、CPU/GPU 关键参数、品牌归类、搜索/品牌过滤、三种排序、只看收藏、价格查询与缺失不猜测、crosswalk 挂基准、详情含口径且无 None、收藏与对比规则、提醒校验、快照去重、持久化重载
- 全量 `pytest`：**66 passed, 20 subtests passed**（既有 50 项未破坏）
- `build.ps1` 参数化：`-Tag` 默认 `v2.5.0`、`-Name` 默认 `pc-config-helper-v2.5.0`，产物 `release\v2.5.0\pc-config-helper-v2.5.0.exe`（12,525,781 字节 · SHA256 `B992918F81AE548A08713696E210C0F93501DAD4CFFA8C7D9F12A25DDAF9BEBD`）

### 界面级验收（真实窗口截图核对）
- 显卡榜单：513 行、列 `名次/型号/平台/显存/定位分/参考价/收藏`，状态行「共 513 款 · 数据更新 2026-10-11 12:04 · 价格快照 2026-11-30 03:00」
- 详情：`【显卡 · 第 N 名】示例显卡`，参数 / 价格快照（12999 元，京东，采集 2026-10-23，较旧 44 天）/ 公开基准（PerformanceTest V10 图形 18023 分、计算 32429 分）/ 口径声明
- 联动对比：两张显卡并排对比，14 行字段 + 参考价 + 快照日期
- 收藏与提醒：设 13000 元目标价后状态显示「已达目标价」（现价 12999 元）

## PC-DEV-004 性能评测与瓶颈分析 V1 - 2026-11-30（基线 v2.4.0）

### 数据体系
- Schema 升级 V2：`benchmark_definitions` 增加 `test_version / score_direction / test_conditions`；`benchmark_results` 增加 `test_version`；唯一键改为 `(hardware_id, benchmark_id, test_version, test_platform, source_id)`；新增 `idx_bench_version`
- 人工摘录并导入 **21 条正式成绩**（PassMark PerformanceTest V10）：CPU 单核/多核各 6 款、GPU 图形 7 款、GPU 计算 2 款；正式库 schema 2 / 10 定义 / 17 来源 / 21 成绩 / quick_check ok
- 数据文件 `data/benchmarks_pcdev004.json`：`meta.data_kind=formal`，`license_ack` 明确“仅人工摘录少量聚合数值并保留链接，不复制/再分发原始数据集”
- 未把厂商规格当成绩；未把估算写实测；Geekbench 因版本/平台差异暂不纳入正式库

### 导入工具
- 新增 `scripts/hardware_db/benchmark_import.py`：JSON 预览、来源/定义/成绩校验、型号精确匹配、重复键检查、异常分数拒绝、正式/测试隔离、事务写入、`quick_check`、导入前 `.pre-import.bak`
- 导入失败回滚且不改库；重复导入幂等（`inserted=0, skipped=21`）
- `query.py` 按 `(benchmark_id, test_version)` 分组；`compare_benchmark` 多版本必须显式指定版本，不跨版本比较

### 评估与瓶颈
- 新增 `scripts/hardware_db/perf_eval.py`：CPU 单核/多核、GPU 图形/计算四个独立族；同项目排名、样本位置、与最佳差距、可信度；样本 <3 低、<8 最高中
- 配置完整度 6 项；六类场景初步判断；无数据保持未知
- 瓶颈规则含 `data_supported / inferred / unknown` 三态，每条输出结论、依据、来源、可信度、误判条件；纯规格/本机检测规则标注“本机配置检测结果”，不冒充实测
- 场景阈值：游戏 GPU≥33%/CPU 单核≥25%/RAM≥16GB；视频剪辑多核≥50%/RAM≥32GB/SSD；三维 GPU≥33%/VRAM≥12GB/RAM≥32GB；AI 计算样本≥5 才可作初步参考

### GUI
- 新增第七页「性能评测」：分辨率/用途筛选、CPU/GPU 分项目表、完整度、瓶颈分析、适用场景、来源与口径；支持垂直滚动
- 导航与快捷键改为 `Ctrl+1~7`；检测完成后自动刷新性能页；启动时对用户库执行 V2 迁移与随包正式成绩增量导入
- 修复滚动容器 `page` 未布局导致页面空白的问题；表格合并为 4 列，避免右侧列被裁切

### 测试
- 新增 `tests/test_pcdev004.py`：11 用例全部 OK，覆盖正式导入/重复/异常拒绝/失败不破坏库/测试隔离/CPU 有数据与无数据/GPU 有数据与无数据/版本不混排/瓶颈规则解释/未知配置/正式库计数/查询回归/虚拟显卡不遮挡独显
- 更新 `tests/test_hardware_db.py` 至 Schema V2：12 用例全部 OK
- 修复多 GPU 选择：检测把 GameViewer 虚拟显示器排在前面时，优先选数据库可精确匹配的物理独显，EXE 性能页由 4/6 恢复 6/6
- 布局调整：基准来源与测试口径固定在成绩表下方；瓶颈/场景分栏改为自然高度，避免场景卡遮住来源
- PC-DEV-004 EXE 重构建：12,304,945 B，SHA256 `A363A267B2C1E5760280FF0DDE963AAEAEE61BF9BA8C3424DEC11D512297E6D0`
- 回归：`test_universal.py` 19 OK、`test_release.py` 8 OK、`run_evidence.py` 57 PASS / 0 FAIL / 0 BLOCKED / 1 N/A
- GUI 实测：H 配置 CPU 单核 4250 第2/6、多核 38199 第2/6、GPU 图形 32429 第4/7、GPU 计算 18023 第1/2、完整度 6/6、瓶颈 10 条、场景 6 类
- 证据：`tests/evidence/pcdev004_perf_page.png`、`pcdev004_perf_page_bottom.png`、`pcdev004_gui_record.txt`

### 文档与边界
- 新增 `docs/pcdev004_benchmark_sources.md`、`pcdev004_benchmark_definitions.md`、`pcdev004_benchmark_data.md`、`pcdev004_perf_eval_rules.md`、`pcdev004_import_and_backup.md`；`docs/hardware_schema.md` 升至 V2
- README、CHANGELOG、启动问题说明、《最终检查》同步
- 未编造分数/FPS、未生成综合分、未按型号自动建议升级、未批量联网抓取、未做 GPU 压力测试、未改注册表/驱动、未覆盖历史版本和用户数据、未进入 PC-DEV-005

---

## PC-DEV-003 硬件数据库 V1 - 2026-11-30（基线 v2.4.0）

### 数据层
- 新增 `data/hardware.db`（SQLite，118,784 字节），`schema_version=1`；CPU 17 个、GPU 17 个、基准定义 6 个、正式基准成绩 0 条
- 新增 `scripts/hardware_db/`：`schema.sql`（hardware/cpu_specs/gpu_specs/hardware_attributes/benchmark_definitions/benchmark_results/sources/vendors）、`db.py`（幂等初始化/版本/迁移/只读连接）、`validate.py`（字段/范围/枚举/来源/唯一性校验）、`query.py`（搜索/详情/基准/同项目比较/缺失/来源/状态/检测型号匹配）、`import_seed.py`（整份校验后原子建库）、`cli.py`（命令行查询）
- 规格与成绩分表；`benchmark_results` 记录 `test_platform`、`conditions`、`source_id`、`collected_at`、`published_at`、`confidence`、`result_type`（measured/public_benchmark/estimated/calculated）、`is_test`；同硬件同项目可多平台并存
- 正式库拒绝 `is_test=1`；测试成绩只写临时库，不混入正式数据
- `hardware.category` 预留主板/内存/硬盘/电源/散热/机箱；差异字段走 `hardware_attributes`，不写死主表

### 初始数据
- CPU：Intel i3-12100F、i5-12400F、i5-12600K、i5-13400F、i5-14600KF、i7-12700K、i7-13700K、i7-14700K、i9-13900K、i9-14900K；AMD R5 5600/5600X、R7 5800X3D、R9 5900X、R5 7600、R7 7700X、R7 7800X3D
- GPU：NVIDIA RTX 4060、4060 Ti 8GB、4070、4070 SUPER、4070 Ti SUPER、4080 SUPER、4090、5070 Ti、5080、5090；AMD RX 6600、6700 XT、7600、7800 XT、7900 XTX；Intel Arc A750、A770 16GB
- 6 个基准定义：Cinebench R23 单核/多核、3DMark Time Spy Graphics、3DMark Steel Nomad、Geekbench 6 单核/多核
- 规格来源 6 个厂商官方系列页，逐型号关联 `source_id`；**未找到同时具备精确分数、可访问来源、测试口径的批量公开成绩，正式基准成绩保留 0 条，不编造**
- 生成 `docs/hardware_schema.md`、`docs/hardware_data_catalog.md`、`docs/hardware_data_catalog.csv`、`docs/hardware_backup_migration.md`

### 产品接入
- `scripts/app.py` 新增第六页「硬件数据库」：型号搜索、类别筛选、规格/来源/缺失字段详情、同硬件多基准成绩、选中多型号按同一基准比较；导航/快捷键改为 `Ctrl+1~6`，帮助同步
- 概览页新增一行数据库命中提示；检测型号通过 `find_detected()` 规范化精确匹配（兼容 `12th Gen Intel(R) Core(TM) i5-12400F`、`AMD Ryzen 5 5600 6-Core Processor`），失败保留原始名称并显示「数据库暂未收录」，不做相似匹配
- `--selftest` 摘要新增 `hardware_db` 状态；打包后数据库位于 `_MEIPASS/data/hardware.db`，离线查询
- 不修改注册表/驱动/系统配置，不启动 GPU 压力测试，不自动联网更新数据

### 测试
- 新增 `tests/test_hardware_db.py`：12 用例全部 OK，覆盖初始化/重复初始化、字段完整性、非法数据拒绝、CPU/GPU 型号唯一性、同硬件多成绩、不同基准不混算、缺成绩显示未知、版本迁移、测试数据隔离、检测匹配/未收录降级、正式库数量与来源完整性、种子拒绝测试成绩
- 回归：`test_universal.py` 19 OK、`test_release.py` 8 OK、`run_evidence.py` 57 PASS / 0 FAIL / 0 BLOCKED / 1 N/A
- GUI 冒烟：源码模式切页/搜索/详情通过；打包 exe `--selftest` 返回 `ok=true`，`hardware_db.ok=true`、34 条记录；exe 启动窗口标题正常，关闭后无残留进程
- 证据：`tests/evidence/pcdev003_db_page.png`、`pcdev003_selftest.html` + `.json`

### 构建与边界
- 独立构建 `release\pcdev003\pc-config-helper-v2.4.0-test.exe`，12,225,148 字节，SHA256 `699E6C9A0E491D7D4DDA70FA54E96759FF4153121BC6A128FE79BF8ED9AAA6B5`，版本 2.4.0.0
- 未覆盖 `release\v2.4.0-test` 与 `dist` / 桌面 v2.3.1；未进入 PC-DEV-004
- 已知限制：正式基准成绩 0 条、仅一台实机验证、来源为厂商系列页（具体型号页需后续逐条补录）、exe 未签名

---

## v2.4.0 - 2026-11-30

### 发布候选补齐（PC-DEV-002）
- **行情新鲜度**：`scripts/refresh_prices.py` 重写为纯函数 + argparse，新增 `--stale` / `--days`（默认 7）。严格"距今 > 7 天"才算过期；日期缺失/无效按"无法证明新鲜"计入并标注；无过期条目输出"没有超过 7 天未更新的条目。"；不带参数保持原快照行为；全程不联网
- **单一检测脚本**：删除 `app.py` 内嵌的 327 行 `DETECT_PS1`，统一调用项目根 `detect_config.ps1`（`-EncodedCommand` + `-Base64`，规避中文路径/引号问题）。参数契约明确：`-OutFile` 写指定文件、`-Base64` 只输出 Base64(JSON) 不落盘、默认写 `data/config.json`；EXE 与源码同一逻辑，缺失/失败/空输出均写日志
- **报告快照修复**：`build_report.py` 的"配置快照对比"段引用了从未定义的 `SNAP_DIR`，异常被 `try/except` 吞掉，导致该段永久不出现（历史日志累计 723 条）。补 `tempfile` 与 `SNAP_DIR` 定义，并新增回归测试
- **空行情预算维度**：原 1 项 BLOCKED 重新分类为 **N/A**（无任何价格时预算比较不适用；空行情行为本身已 PASS）；另用隔离模拟价格（`meta.mode=SIMULATED_FIXTURE`，逐条标"模拟数据（非实时）"）验证 3000 内 1 个 / 2000 内 0 个，新增 PASS 项，不冒充实时价
- **测试**：`tests/test_release.py` 新增 8 个用例（stale 边界/无过期提示/无日期/真实 CLI 不联网、检测脚本单一来源与字段契约、模拟预算标注、快照回归）；`run_evidence.py` 总数改为 57 PASS / 0 FAIL / 0 BLOCKED / 1 N/A
- **构建工程化**：新增 `assets/version_info.txt`（2.4.0.0）、`build.ps1`（固定 Python/PyInstaller、Tcl/Tk、绝对路径 `--add-data`、只清理本次目录、输出大小/SHA256/版本）、`requirements.txt`（`pyinstaller==6.22.2`）、`.gitignore`、`BUILD.md`
- **独立测试版**：`release\v2.4.0-test\pc-config-helper-v2.4.0-test.exe`，11,236,398 字节，SHA256 `8E1381C1AD8662C3C50DA258E1E96D5C3BBDCC031454565D622C224056C1C820`，版本 2.4.0.0；`dist` 与桌面 v2.3.1 未改动
- **GUI 受控验收**：单实例启动 → 自动检测（CPU / 显卡与显存 / 内存容量 / 电源功率 / 显卡温度）→ 生成报告（含"配置快照对比"，无 `SNAP_DIR` 残留）→ 新增临时外设并保存（11 项，写入 `%APPDATA%`）→ 正常关闭（0 残留进程）→ 重启后临时项仍在 → 删除临时项恢复 10 项 → 正常关闭
- **兼容性**：中文目录 + 中文 exe 名 + 中文 `TEMP`/`APPDATA` 下 `--selftest` 成功（9 个检测键、报告 52,542 字符、日志 0 错误）；第二次构建（独立 Tag）成功且自检通过，证明构建脚本可重复（PE 时间戳导致字节级哈希不同，属正常）

### 核心升级：V2.4 通用化改造（PC-DEV-001）
- **P0-1 报告崩溃**：`scripts/build_report.py` 中 `new_fps` 从未赋值，任何非 14600/14700/12 核机器一旦进入"显卡变化对比"分支就 `NameError`。改为按显卡档位查询帧率表，所有 GPU 分支（含无独显、未知型号）均可安全出报告
- **P0-2 本机硬编码清除**：报告正文中 41 处本机专属内容（具体 CPU/显卡型号、总容量、内存频率、散热器型号、购买价、帧率结论、“整机已成型”等）全部移除；本机实测经验迁到 `data/host_notes.json`，带 `applies` 条件（CPU 与 GPU 同时匹配才渲染），其他电脑完全不可见
- **P0-3 外设持久化**：旧版 `save_close()` 在 `sys.frozen` 下根本不写盘，却仍弹"已保存"。现在统一写入 `%APPDATA%\pc_config_helper\peripherals.json`（临时文件 + 原子替换），保留内置 `meta`/`note`/`power_supplies`；写入失败弹错误并保留编辑窗口，不再假成功
- **P0-4 预算筛选**：预算过滤原先只作用于旧卡分支、且用字符串包含判断。改为 `core/budget.py` 数值总价口径，所有方案路径、所有用途统一过滤；空结果区分"预算内无方案（附最低可行价）/ 无强制升级项 / 未检测 / 行情缺失"
- **P0-5 GPU 档位**：`RTX 5060 / RTX 5070` 分支先于 `5070 Ti` 命中。改为按型号关键字长度倒序匹配（5070 Ti > 5070），Ti/Super/XT 后缀单独识别；未收录型号 `rank=None`，报告标"型号未收录"，不归入高端

### 其他高风险问题
- **雷达维数**：标题由固定"核心五维"改为按实际轴数生成（四维 + 有外设时补"外设"均值轴），标题与轴数一致
- **电源未知**：`psu_watt=0` 时余量显示"—/未填写电源，无法评估"，不再落入"紧张，建议换更大电源"
- **评测表重复**：外设库里的 `CPU(已装机)` / `显卡(已装机)` 与检测项重复的行自动去重（按部件 + 型号 token 双重判定）
- **温度当短板**：短板排除 `温度` / `GPU温度` / 操作系统 / 主板 / 已退役 / 备用
- **在役统计**：装机进度新增"在役"色标与计数，六态完整（使用中/在役/已装机/待装机/已退役/备用）
- **抓取名称不一致**：`fetch_live.TARGETS` 的 `i5-14600K 散片` 改为与行情库一致的 `i5-14600KF 盒装`，并补 `i7-14700KF` / `AMD 9800X3D`；状态从"抓取成功数"改为"实际合并数"，抓不到就如实显示
- **升级对比按下标取型号**：改为按 `part` 字段取 CPU/显卡，没有对应项就不渲染对比表，百分比换成"档位变化（估算）"
- **中端卡走错分支**：RTX 3060/4060 等按档位走"显卡进阶（可选）"，不再落入"旧卡必须换"分支
- **平台成型判定**：不再用 `cores>=12`，改为 CPU 档位 ≥ 高性能且显卡档位 ≥ 高端（`platform_mature`）
- **DDR5 被标 DDR4**：内存代际统一由 `core.contract.ram_profile` 读取，未知显示"未知"，DDR4/DDR5 的频率建议分别处理
- **外设去重过宽**：`model.split()[:2]` 任一 token 命中即合并，改为有效 token（≥3 字符、去品牌词）至少 2 个相同或整串包含
- **静默异常**：新增 `%TEMP%\pc_config_helper\logs\app.log`（512KB 轮转）；概览/行情/外设/方案/进度渲染与报告生成失败均记录堆栈并在状态栏提示
- **其他**：快照裁剪移到检测完成时执行（不再只在报告渲染时）；`copy_config` 内存未知不再默认 DDR4；外设评分 `or 5` 改为显式 None 判断（0 分不再被吞）

### 新增测试（跨电脑）
- `tests/support.py`：A–H 八组模拟配置（12400F+3060 / 12100F+RX580 / 5600+4060 / 9800X3D+5070Ti / 12700+1650 / 核显 / DDR5 / 14 代 i5 + RTX 50 系基准）
- `tests/test_universal.py`：19 个 unittest 用例，覆盖配置读取、评分、报告、GPU 分档、DDR5、预算数值过滤、电源未知、去重、雷达轴数、温度、异常数据、外设持久化、日志
- `tests/run_evidence.py`：输出 `tests/evidence/` 16 份 HTML + `matrix.json`，共 56 PASS / 0 FAIL / 1 BLOCKED（空行情下的价格维度客观不可验证）

### 工程结构
- 新增 `scripts/core/`：`contract.py`（配置归一化、GPU/CPU/内存画像、平台成熟度、host_notes、日志）、`budget.py`（预算解析/求和/过滤）
- 保持 `app.py` 依赖的公开函数名与返回结构不变（rows 5 元组 / status 4 元组 / plan dict），未做推倒重写

### 验证与边界
- 八组配置全部生成有效 HTML（50,727–51,539 字符），报告正文均引用各组真实 CPU，非 H 组无本机专属文案
- 预算实测：A 组"不设限"有 1 个 3,099 元方案，"3000以内"为 0 个并给出最低价提示；3000/5000/8000 与三种用途均按数值过滤
- 原始 v2.3.1 exe 未改动：`dist` 与桌面仍是 11,138,285 字节 / SHA256 `B751CEB0…B2D0`
- 本轮未联网抓价、未改注册表/驱动/系统配置、未安装第三方软件、未启动 GUI 窗口（避免弹窗），GUI 逻辑以模块级测试覆盖

### 文档
- `README.md` 重写为 v2.4.0（通用性边界、新目录、用户数据目录、报告结构、启动问题速查）
- `CHANGELOG.md` 本条；`最终检查.md` 按 v2.4.0 重写
- 新增 `启动问题说明.md`：日志/外设落盘/预算空态/未知型号的排查入口

---

## v2.3.1 - 2026-11-30

### 核心升级：使用体验（不改视觉风格，只加交互与反馈）
- **窗口记忆**：关闭时把尺寸和位置写入临时目录 `pc_config_helper\window.json`，下次启动原位恢复；记录失效（换了分辨率/超屏）时自动回落到居中 1240×780
- **窗口默认放大**：主窗口由 1140×760 调整为 1240×780（minsize 1040×680），并新增列宽自适应 `_fit_columns()`——窗口拉宽时按权重把余量分给型号/评语/来源列，彻底解决右侧「评语」「来源」被裁切的老问题
- **键盘快捷键**：F5 刷新实时行情、Ctrl+R 重新检测并出报告、Ctrl+1~5 切换五个页面、F1 打开使用说明、Esc 关闭说明窗
- **轻提示 toast**：成功类反馈不再打断操作，改为窗口顶部浮层（绿/蓝/橙/红四色），2.6 秒自动消失；检测完成、报告生成、行情刷新、复制配置、复制购物清单、保存副本全部改走 toast
- **检测进度反馈**：点「一键检测并生成报告」后按钮变「检测中…」并禁用（`_detecting` 防重入），状态栏出现不定长流动进度条；完成后自动恢复按钮、隐藏进度条
- **表格交互**：四张表（评测/行情/外设/装机进度）统一支持滚轮滚动、双击整行复制到剪贴板（带 toast 回显）、右键菜单复制
- **侧栏上次检测**：新增信息卡显示「上次检测 11-30 01:32 / 17 项评测 · 10 项外设」，随时知道数据新旧；下方补齐两行快捷键提示
- **使用说明窗**：由 messagebox 改为深色 Toplevel（680×700 居中、圆角卡片、分节排版、版本署名、知道了按钮 + Esc 关闭），并列出五页用途、快捷键与表格操作
- **打开报告**：概览页新增「打开报告」按钮（生成前置灰），可直接重开上一次的 HTML 报告，无需重新检测
- **修复**：我的外设页首次进入为空表（启动时未调用 `_update_periphs_tab`），现在启动即加载 10 项外设；状态栏长文本自动截断单行，避免撑破布局

### 验证
- 语法编译通过；GUI 冒烟逐页截图（1240×780）核对列宽、侧栏、说明窗、toast 位置，无截断与遮挡
- 列宽实测：评测表 124/417/58/366、行情表 64/312/98/73/418、外设表 104/241/258/54/308，合计均等于表格宽度（968px）
- 新 exe 11,138,285 字节（10.6MB），桌面与 dist 两处 SHA256 一致（B751CEB0…B2D0），旧构建目录已清

---

## v2.3.0 - 2026-11-30

### 核心升级：界面整体重做（GUI + HTML 报告），功能零删减
- **GUI 全面重写**：旧版是 580×560 窗口、7 个按钮挤一行、五个纯文本 ScrolledText 页（ttk.Notebook），观感粗糙。新版改为 1140×760 深色卡片式布局——左侧 190px 侧边导航（概览与评测 / 实时行情 / 我的外设 / 升级方案 / 装机进度，选中项 3px 蓝条高亮）、顶部品牌栏（PC 蓝方块 + 标题 + 副标题 + 行情状态 pill）、底部状态栏（圆点 + 状态文字 + 版本号 + 按需进度条）
- **概览页 KPI 卡**：四张统计卡（最大短板 / 核心平均评分 / 显卡显存 · 温度 / 电源上限），高度 84px 固定不塌陷；硬件分项表改为 Treeview，评分按色阶着色（≥8 绿 / ≥5.5 蓝 / ≥4 橙 / <4 红），行斑马纹、列宽重排（部件 104 / 型号 360 / 评分 64 / 评语 350），修复"电源(已退役/备"被截断
- **启动即自动检测**：窗口启动 600ms 后自动读取本机配置并刷新 KPI 与表格，不必先点按钮；「一键检测并生成报告」仍保留为显式动作（`_want_report` 标志区分自动检测与出报告），避免一启动就弹浏览器
- **行情/外设/方案/进度四页重做**：统一 `_page_shell()` 标题 + 副标题 + 右侧操作区；方案页改为卡片式（顶部 3px 强调条、标题、预算 pill、部件/型号/价格/比价行、备注），金额全部千分位；进度页表格中文状态映射（正常/警告/异常/故障/降级），不再出现英文 `[Healthy]`
- **自绘控件与主题**：新增 `mk_button()`（primary/ghost/soft/danger 四态扁平按钮，带 hover）、`NavButton`（侧栏高亮条）、`ScrollFrame`（Canvas 滚动容器 + 细滚动条 + 滚轮绑定）；clam 主题统一配置 Treeview / Heading / Slim 滚动条（去掉上下箭头）/ Accent 进度条 / Combobox（含下拉配色）；配色 C_BG #0b1018 / C_PANEL #101724 / C_CARD #151d2c / C_BORDER #26314a / C_ACCENT #6f9cff / C_ACCENT2 #ffb45c / C_GREEN #4dd6b6
- **应用图标**：新增 `assets/app.ico`（蓝渐变圆角 PC 徽标，16–256 多尺寸），打包 `--icon` 嵌入 + 运行时 `iconbitmap`，标题栏与任务栏不再是 Python 默认图标
- **HTML 报告同步重做**：新增 `.hero` 渐变头图（PC logo + 标题 + 四枚 chips：行情基线 / 实时抓取 / 可用电源 / 最大短板）、`.sec` 蓝色竖条分节标题、卡片圆角 14 / 背景 #151d2c、表格斑马纹与深底表头、比价链接改圆角小按钮、短板提示改琥珀左边框、预算改 pill
- **雷达图卡片重构**：左雷达 + 右侧「核心五维」评分明细（核心平均大字 + 五条横向比例条 + 说明），不再是一张空荡的全宽图表卡
- **游戏帧率表适配**：显卡未变（平台已成型）时不再输出"升级后 +0 fps"的无效对比，改为「当前帧率 / 210Hz 显示器匹配（可吃满·接近·需降画质）/ 画质设定」；显卡变化时才显示升级前后对比
- **行情表排版修复**：九列宽度合计曾 106% 导致「比价」按钮被裁切，重排为 21/8/8/8/7/14/12/15/7；「平台/店铺」拆成商家名 + ZOL 实时小字两行，"横盘"不再竖排断字
- **文案修正**：功耗表显卡备注由硬截 20 字（"NVIDIA GeForce RTX 5"）改为完整型号；方案单价统一千分位
- **评分口径微调**：GPU 温度评分阈值放宽为 <60°C=8 分 / <75°C=6.5 分，并把"GPU温度"加入短板的固定基准排除项，避免温度行抢走"最大短板"（当前短板正确为内存）

### 验证
- GUI 五页逐页截图验收（自建 PrintWindow 抓窗口，`cu.screenshot` 抓不到本机窗口），修复卡片塌陷、Treeview 白边框、列宽截断、斑马纹、滚动条箭头等问题
- 报告 headless 渲染截图逐段核对（首屏 / 评测 / 雷达 / 方案 / 推荐配置 / 行情 / 尾部），HTML 55,9xx 字符，`<table class="pt">` 与 `.sec` 结构校验通过
- 新 exe 11,125,749 字节（10.6MB），桌面与 dist 两处 SHA256 一致（B95E6878…0203），双击启动 GUI 正常，构建垃圾已清

---

## v2.2.0 - 2026-11-29

### 核心升级：检测自动化 + 行情链路修复 + 整机推荐配置
- **检测精度大修**：原 `Win32_VideoController.AdapterRAM` 是 uint32，16GB 显存被截断显示成约 4GB。新版检测链路改为「nvidia-smi 优先（精确显存/温度/功耗墙）→ 注册表 qMemorySize 兜底 → AdapterRAM 最后回退」，实测 RTX 5070 Ti 显存正确识别 17,094,934,528 字节（16GB），并拿到实时温度 40°C、功耗墙 300W
- **硬盘信息补全**：接入 `Get-PhysicalDisk`，每块盘输出总线类型（NVMe/SATA）、介质类型（SSD/HDD）、健康状态（Healthy/Warning/Unhealthy），健康异常判定同步覆盖新口径；两块盘实测均为 NVMe SSD · Healthy
- **内存识别增强**：新增 SMBIOSMemoryType（26=DDR4/34=DDR5）、ConfiguredClockSpeed 实际运行频率、PartNumber；报告不再硬编码 DDR4，按实测代际与频率显示
- **行情抓取器修复**：ZOL 改版后旧解析器在 4 个型号上失效（页面改为商家报价独立子页）。新版 `_parse_price_subpage` 解析 `price.shtml` 商家条目，并增加详情页参考报价兜底，全量抓取从 8/12 恢复到 **12/12**；同时把 RTX 5070 目标从高价「战斧豪华版」（¥9,499）换成入门「万丽星云」（¥4,699），避免 SKU 误导
- **新增整机推荐配置单**：基于当前行情库（含实时价）输出四档全新装机方案——入门游戏档（≈¥4,729）、2K 高刷均衡档（≈¥7,770）、旗舰游戏/生产力档（≈¥12,520）、AM5 游戏天花板（9800X3D，≈¥11,326）；行情库未覆盖的主板/电源/机箱显式标注参考估算价
- **升级方案价格动态化**：方案B 内存提速价格改为按行情库 DDR4 16G 单条现价 ×2 计算，不再写死 640
- **快照持久化**：配置快照从打包临时目录（exe 退出即删）迁移到系统临时目录 `pc_config_helper\snapshots`，跨运行可做历史对比，并自动只保留最近 10 份
- **报告新增 GPU 温度评分行**；显卡评语附带实测显存容量，硬盘评语附带总线/介质标签

### 验证
- 自测脚本 40 项断言全部通过（检测精度、行情函数、短板=内存、方案=2、推荐配置=4、快照目录在临时目录）
- 新 exe 11,105,893 字节，桌面与 dist 两处 SHA256 一致，GUI 冒烟通过（窗口在 onefile 子进程），构建垃圾已清

---

## v2.1.1 - 2026-11-29

### 散热器升级落地：双塔风冷
- **散热已换装**：单塔四热管风冷（约 150W 解热）→ 双塔 6 热管风冷（**260W 解热** · 高 157mm），14 代 i5 满载约 200W 可全程吃满、不撞温度墙不降频
- **短板判定转向**：散热达标本轮起不再算短板，最大短板自动落到 **内存（容量够、频率偏低）**（四槽已满、频率偏低）；同时短板算法排除"操作系统/主板"固定基准分，避免 6 分基准项抢位
- **目标总览归零**：散热器不再列为待升级，`build_target_overview` 返回空 → 报告改显「已全部到位」完成卡，列出唯一可优化项（内存观望）
- **升级方案改版**：方案A「内存扩容 32G→64G（观望·等 DDR4 回落）」¥2500；方案B「内存提速（换 2×16G 3600，仍 32G 但频率翻档、空出双槽）」¥640
- **散热器卡片重构**：由"兼容性推荐"改为「散热器状态与兼容核对」，表首加已装机行（双塔风冷 / 260W 解热），并说明散热器高度与机箱限高接近时属贴边安装；下表保留为未来换机箱/换平台的备选参考，明确"当前无需再购"
- **对比表更新**：「散热器升级已完成（单塔 → 双塔）」五行对比：解热 150W→260W、撞墙→不撞墙、4 热管单塔→6 热管双塔、高度兼容、噪音 ≈30dB(A)
- **结论改写**：整机已成型（14 代 i5 + RTX 50 系 + 1.5TB 双 SSD + 双塔风冷），唯一可优化项为内存，DDR4 高位建议观望，**无强制升级项**
- **散热器库收录**：COOLER_DB 新增双塔 6 热管风冷（157mm/260W 档），`get_cooler_info` 从外设规格自动解析解热与高度，`cpu_cool_load` 按 CPU 型号给出满载解热需求

### 数据
- `data/peripherals.json` 散热条目更新为双塔风冷，旧单塔标注留作备用；meta.updated 2026-11-29

---

## v2.1.0 - 2026-11-29

### 核心升级：平台已成型，进入"补散热器短板"阶段
- **真实配置同步**：14 代 i5 已实际装机（14 核 20 线程）；硬盘由单盘升级为双盘（500GB + 1TB，总容量约 1.5TB）；config.json 与 peripherals.json 全部对齐
- **升级方案转向**：平台成型（14 代 i5 + RTX 50 系 + 850W + 1.5TB 双 SSD）后，方案不再提示"等待装机"，自动输出两个新方案——方案A「换兼容风冷（推荐·解决满载撞墙）」含超频三 RZ500（135mm/200W/¥174）与乔思伯 HX6280（148mm/260W/¥254），174 元起；方案B「内存扩容（观望·等 DDR4 价格回落）」含 64G(2×32G) 3600 长鑫 ¥2500
- **报告全板块条件化**：结论改为"平台已成型，最大短板是散热器，换兼容风冷后满载不撞墙即完全体"；升级对比切换为「散热器升级前后对比」（解热/撞墙/高度/噪音）；游戏板块显卡不再误取散热器名；目标总览仅保留真正未完成的散热器一行
- **硬盘评分重写**：按总容量分级（≥1.4TB 给 7 分、≥800GB 给 6 分、否则 5 分，健康异常仍 2 分），修复单盘 500G 时代一律 5 分的过时逻辑

### 修复
- **短板误判修复**：detect_bottleneck 排除"已退役/备用"部件，避免 RX580、爱国者 500W 等退役低分污染短板判断，当前最大短板正确识别为在用散热器
- **目标总览假对比修复**：build_target_overview 区分"已装机（已达成）"与"待装机（未达成）"，已装机的 CPU/显卡/电源不再显示成"当前→目标"；已退役电源不计入当前实际
- **看板标签残缺修复**：build_parts_status 改用括号前主名提取，"电源(已退役/备用)""显卡(已退役/备用)"不再输出残缺的"电源(/备用""显卡(/备用"，干净显示为"电源""显卡"
- **双硬盘完整展示**：装机进度看板去掉单盘切片，两块硬盘全部列出

### 装机状态确认（2026-11-29）
- 装机清单改用通用描述（CPU 代次、显卡档位、电源瓦数、存储组合），不列具体型号
- 待升级：散热器（单塔风冷约 150W 解热，压不住满载功耗，首选双塔）
- 已退役：蓝宝石 RX580 8G、爱国者 650DK 500W；备用：PCIe 3.0 显卡延长线

---

## v2.0.0 - 2026-10-23

### 核心升级：装机过渡期情报（I1-I5）
- **I1 装机进度看板**：报告新增「装机进度看板」卡片，按部件列出 使用中/已装机/待装机/已退役/备用 状态与色标，一眼看清还差什么才能点亮
- **I2 目标配置总览**：报告新增「目标配置总览」卡片，逐行对比 当前实际 → 升级完成（CPU、显卡、电源、散热器逐项）
- **I3 散热器库扩充 + AM5 兼容**：COOLER_DB 扩至 11 款，全部补充 AM5 兼容标记；recommend_cooler 引入「实际可用高度 = 标称限高 - 8mm」保守校验（侧板凸起/走线槽/扣具误差），散热器卡片新增 AM5/9800X3D 列；按目标 CPU 功耗推荐（14600KF 待装时按 200W 需求选散热器，一次到位）
- **I4 GUI 装机进度选项卡**：界面新增第 5 个选项卡「装机进度」，检测完成后显示配件状态清单（● 在役/已装、○ 待装、· 已退役）
- **I5 行情库扩充**：CPU 新增 i7-14700KF（¥2350）/ AMD 9800X3D（¥3199）；内存新增 DDR4 3200 8G（¥160）；SSD 新增 500G（¥200）/ 2TB（¥799）；新增「风冷散热器(参考价·非实时)」独立板块（HX6280 ¥254 / CR-3000E ¥129 / RZ500 ¥174 / PA120 SE ¥179）

### 修复
- **修复 gen_upgrade_plan NameError 崩溃**：新显卡已装机场景下升级方案引用 periphs 未传参导致崩溃（此前被 RX580 旧配置掩盖，装新卡后必现），已加 periphs 参数并在 build_report / app 全部调用点传入
- **配置快照更新**：data/config.json 显卡字段更新为当前实际显卡（16G 显存），反映当前真实已装机状态

### 装机状态确认（2026-10-23）
- 已装机：RTX 50 系 16G 显卡、850W 金牌全模组 ATX3.1 电源
- 待装机：14 代 i5 盒装（等兼容风冷，机箱限高 157mm）
- 已退役：蓝宝石 RX580 8G 白金版、爱国者 650DK 500W
- 备用：PCIe 3.0 显卡延长线 20.5cm（后期 ITX 小机箱用）

---

## v1.5.0 - 2026-10-21

### 配置状态更新
- **显卡已升级**：RTX 50 系 16G 显卡已安装，替代旧卡
- **电源已升级**：850W 金牌全模组 ATX3.1 电源已安装，替代旧电源
- **CPU 待装机**：等兼容风冷散热器（机箱限高 157mm），到货后装机

### 功能优化
- **升级方案智能识别**：显卡已装机后，方案自动转向"等待散热器+CPU装机"，并给出后续补充建议
- **游戏帧率校准**：2K 帧率参考区间更新（按公开评测数据）
- **功耗测算精确化**：按实际型号匹配 CPU/GPU TDP
- **二手残值完善**：已退役配件（RX580/爱国者电源）单独列出残值，待装机配件也纳入估算
- **外设库同步**：所有配件状态更新（已装机/待装机/已退役）

---

## v1.4.0 - 2026-10-20

### 功能升级（5项）
- **H1 散热器兼容性检测**：根据机箱限高自动推荐兼容风冷，列出高度/压制/价格/侧板余量，避免顶侧板
- **H2 二手残值估算**：报告自动估算当前配置二手回收价（CPU/显卡/内存/硬盘/主板），升级可抵扣
- **H3 购物清单一键复制**：GUI新增「购物清单」按钮，一键复制升级方案所有配件+总价到剪贴板
- **H4 总预算自动汇总**：升级方案底部自动计算总预算，不用手动加
- **H5 GUI升级方案选项卡**：新增「升级方案」选项卡，检测完成后直接在GUI查看所有方案

### 数据更新
- 行情库更新到 2026-10-20
- 外设库更新：新购 CPU/显卡已到货待装机，机箱限高参数补充

---

## v1.2.0 - 2026-10-19

### 体验升级（11项）
- **A1 实时抓取进度条**：GUI 加 Progressbar，显示"3/12 正在抓取…"，等待时不再茫然
- **A2 GUI 直接显示评分**：检测完成后界面直接列出 CPU/显卡/内存/硬盘评分和最大短板，不用打开报告
- **A3 报告自动归档**：每次生成的报告自动存到桌面"电脑配置报告"文件夹，带日期，随时可翻
- **A4 使用说明按钮**：弹窗说明各按钮功能和数据更新频率
- **B1 评分雷达图**：报告加 ECharts 五维雷达图（CPU/显卡/内存/硬盘/外设），一眼看出哪弱
- **B2 升级前后对比表**：报告加"当前 vs 升级后"性能预估对比（CPU多核提升、显卡帧率提升、光追从无到有）
- **B3 价格24小时缓存**：同一天重复打开不重复抓取，启动秒开
- **B4 外设图形化编辑**：GUI 加"编辑外设"窗口，填表代替改 JSON
- **C1 温度检测**：尝试读取主板温度（多数台式机不支持，支持则显示）
- **C2 硬盘SMART健康度**：检测硬盘 HealthStatus，异常时红色警告
- **C3 价格走势条**：行情表加迷你条形图，显示现价在历史区间中的位置（绿=低位，红=高位）

---

## v1.1.0 - 2026-10-18

### 优化
- **行情库更新到 2026-10-18 实时价**：基于近期公开成交价区间校准所有条目，DDR4/DDR5/SSD 价格按当前回落周期更新
- **外设库补充已购升级配件**：新增 CPU、显卡、PCIe 3.0 延长线三条记录（标注“未装机”），并更新电源/散热 note 反映 14 代 i5 + RTX 50 系平台的功率需求
- **修复虚拟显卡过滤遗漏**：app.py 显卡展示增加过滤 "Microsoft Remote Display"、"Basic Microsoft"、"Continuous"，避免远程虚拟适配器污染配置摘要
- **清理构建垃圾**：删除 build_tmp/（PyInstaller 中间产物）、output/_shots/（HTML 预览截图）、旧报告样例，项目目录回归整洁

### 数据修正
- 二手板块新增 RTX 4060 Ti 16G 二手条目（¥2300，AI 生图甜点）
- 原"RTX 3060 Ti 二手 ¥3500"修正为"RTX 3060 12G 二手 ¥1100"（当前闲鱼实际行情）
- 散片条目改为盒装型号（与实际成交规格对齐）

---

## v1.0.0 - 2026-10-13

### 首发版本
- 一键检测本机硬件配置（CPU/主板/内存/显卡/硬盘/系统/分区/网卡）
- 启动自动后台抓取 ZOL 中关村在线各平台商家实时报价，失败回退内置行情
- 生成「评测 + 升级方案 + 实时行情 + 平台/店铺出处 + 比价链接」HTML 报告
- 单 exe 打包（约 11MB），所有功能内置，运行不产生任何文件
- 桌面仅一个 exe，双击即用
