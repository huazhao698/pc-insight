# 硬件数据库 Schema 与字段说明（V2）

数据库文件：`data/hardware.db`（SQLite 3，随程序打包的基线库）。
运行时首次启动复制到 `%APPDATA%\pc_config_helper\hardware.db`，后续查询与迁移都在用户副本上，程序升级不覆盖用户数据。
建表脚本：`scripts/hardware_db/schema.sql`。
程序版本：pc-config-helper V2.4.0 / PC-DEV-004 数据库版本 2。

## 设计原则

1. **规格与成绩分离**：`hardware` + `cpu_specs` / `gpu_specs` 存“是什么”；`benchmark_results` 存“跑多少”。同一型号可有多条成绩，互不覆盖。
2. **类别可扩展**：`hardware.category` 预留 `motherboard` / `ram` / `storage` / `psu` / `cooler` / `case`；非 CPU/GPU 的差异字段放 `hardware_attributes`（EAV），不把主表写死。
3. **来源逐条可追溯**：规格和每条成绩都必须带 `source_id`；来源记录含类型、名称、URL、访问日期、使用说明。
4. **测试数据隔离**：`benchmark_results.is_test=1` 仅用于测试；正式库构建会拒绝任何 `is_test=1` 的种子记录。
5. **不做推断**：字段未知保持 `NULL`，不用猜测补齐；查询层单独返回 `missing_fields`。

## 表结构

### `schema_version`
| 字段 | 类型 | 说明 |
|---|---|---|
| version | INTEGER PK | Schema 版本；当前最高记录为 2（V1 构建记录保留可审计） |
| applied_at | TEXT | 应用时间 |
| description | TEXT | 本次迁移说明 |

### `sources`
| 字段 | 类型 | 说明 |
|---|---|---|
| source_id | TEXT PK | 来源唯一 ID |
| source_type | TEXT | `official` / `public_benchmark` / `independent_review` / `local` / `estimate` |
| name | TEXT | 来源名称 |
| url | TEXT | 可访问地址（无则 NULL） |
| accessed_at | TEXT | 采集日期 |
| license_note | TEXT | 使用边界（是否人工摘录、是否允许批量抓取） |

### `vendors`
| 字段 | 类型 | 说明 |
|---|---|---|
| vendor_id | TEXT PK | 小写厂商 ID，如 `intel` / `amd` / `nvidia` |
| name | TEXT UNIQUE | 展示名 |

### `hardware`（通用主表）
| 字段 | 类型 | 说明 |
|---|---|---|
| hardware_id | TEXT PK | 稳定唯一 ID，如 `cpu-intel-i5-14600kf` |
| category | TEXT | `cpu` / `gpu`，预留其他六类 |
| vendor_id | TEXT FK | 关联 `vendors` |
| model | TEXT | 型号原文；`UNIQUE(category, vendor_id, model)` 防重复 |
| series | TEXT | 产品系列 |
| generation | TEXT | 代际/架构世代 |
| release_date | TEXT | `YYYY-MM`、`YYYY-QN` 或 `YYYY`，未知为 NULL |
| source_id | TEXT FK | 规格来源 |
| confidence | TEXT | `high` / `medium` / `low` |
| updated_at | TEXT | 本记录更新时间 |
| notes | TEXT | 备注（含“本机校验样本”等） |

### `cpu_specs`（1:1，`ON DELETE CASCADE`）
| 字段 | 类型 | 说明 |
|---|---|---|
| hardware_id | TEXT PK/FK | 关联 `hardware` |
| socket | TEXT | 插槽，如 LGA1700 / AM5 |
| platform | TEXT | 桌面/移动等 |
| process_nm | REAL | 制程纳米（Intel 7 记为 10） |
| cores_total / p_cores / e_cores | INTEGER | 总核 / 性能核 / 能效核；非混合架构后两者 NULL |
| threads | INTEGER | 线程数 |
| base_clock_ghz / boost_clock_ghz | REAL | 基础/最大加速频率 |
| l2_cache_mb / l3_cache_mb | REAL | 缓存 MB |
| tdp_w / max_power_w | INTEGER | 标称 TDP / 最大睿频功耗（未知 NULL） |
| memory_types | TEXT | 支持内存类型，如 `DDR5-5600 / DDR4-3200` |
| memory_channels | INTEGER | 内存通道 |
| memory_speed_mt_s | INTEGER | 官方支持频率 MT/s |
| igpu_model | TEXT | 核显型号，无则 NULL |

### `gpu_specs`（1:1，`ON DELETE CASCADE`）
| 字段 | 类型 | 说明 |
|---|---|---|
| hardware_id | TEXT PK/FK | 关联 `hardware` |
| architecture | TEXT | 架构，如 Ada Lovelace / RDNA 3 |
| process_nm | REAL | 制程纳米 |
| die | TEXT | 核心代号 |
| shader_units | INTEGER | 着色器/流处理器数 |
| rt_cores / tensor_cores | INTEGER | 光追/张量核心；AMD 无 tensor 记 NULL |
| base_clock_mhz / boost_clock_mhz | INTEGER | 基础/加速频率 |
| memory_gb / memory_type / memory_bus_bit | REAL/TEXT/INTEGER | 显存容量/类型/位宽 |
| memory_bandwidth_gbps | REAL | 显存带宽 GB/s |
| tdp_w / recommended_psu_w | INTEGER | 显卡功耗 / 建议系统电源 |
| power_connectors | TEXT | 供电接口 |
| pcie_interface | TEXT | PCIe 接口 |
| outputs | TEXT | 显示输出 |
| length_mm / slots | INTEGER/REAL | 公版参考长度/占用槽位，未知 NULL |

### `hardware_attributes`（扩展属性）
`hardware_id` + `attr_key` 联合主键，`attr_value` / `unit` / `source_id`。
用于未来主板芯片组、内存时序、硬盘接口、电源认证、散热解热、机箱限高等差异字段，不需要改主表。

### `benchmark_definitions`
| 字段 | 说明 |
|---|---|
| benchmark_id | 基准项目唯一 ID，如 `cb-r23-multi` |
| name | 软件名，如 Cinebench R23 |
| test_item | 测试项目，如 单核/多核/Graphics |
| metric / unit | 指标名 / 单位 |
| description | 口径说明 |
| source_id | 基准定义来源（可选） |
| test_version | 测试版本，必须与成绩一致，如 `PerformanceTest V10`、`R23` |
| score_direction | 分数方向：`higher` / `lower`，当前均为 higher |
| test_conditions | 测试条件/口径说明 |

### `benchmark_results`
| 字段 | 说明 |
|---|---|
| result_id | 自增主键 |
| hardware_id / benchmark_id | 关联硬件与项目 |
| score | 分数或实测数值（必须为正） |
| test_version | 测试版本；同一项目跨版本不比较 |
| test_platform | 测试平台/主板/内存等条件 |
| conditions | 功耗限制、驱动、室温等条件 |
| source_id | 该条成绩来源 |
| collected_at / published_at | 采集日期 / 发布日期 |
| confidence | 高/中/低 |
| result_type | `measured` 本地实测 / `public_benchmark` 公开基准 / `estimated` 估算 / `calculated` 计算结果 |
| is_test | 0 正式 / 1 测试；正式库拒绝 1 |
| notes | 备注 |
| UNIQUE | `(hardware_id, benchmark_id, test_version, test_platform, source_id)`，同硬件同项目多平台/多版本可并存但不混算 |

## 查询状态口径

| 状态码 | 展示 | 判定 |
|---|---|---|
| `complete` | 有可靠数据 | 类别必需规格字段齐全，且至少 1 条正式基准成绩 |
| `partial` | 有部分数据 | 有规格但缺必需字段，或规格齐全但暂无正式成绩 |
| `none` | 暂无数据 | 无该类别规格记录 |

“暂无数据”只表示数据库没有可追溯数据，**不得解释为性能较差**。

## 迁移
- 当前支持 V1 与 V2。`db.migrate()` 对空库/无版本库执行完整建表；对 V1 幂等；V1→V2 补定义版本/方向/条件、成绩 `test_version` 并重建唯一键；版本高于程序支持版本时拒绝打开。
- V2 的 `schema_version` 追加记录，不删除 V1 记录，保留审计轨迹。
- 基准成绩导入见 `docs/pcdev004_import_and_backup.md`；V1/V2 字段差异见该文第五节。
- 程序更新只替换随包基线 `data/hardware.db`；用户副本 `%APPDATA%\pc_config_helper\hardware.db` 与外设配置不被覆盖，启动时按 `schema_version` 自动迁移。
