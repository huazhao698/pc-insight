# PC-DEV-004 性能评估与瓶颈分析规则

实现文件：`scripts/hardware_db/perf_eval.py`
原则：同一 `benchmark_id + test_version` 内比较；无正式成绩保持未知；规格只作辅助条件，不冒充性能。

## 一、CPU / GPU 独立评估

### 项目族

| 族 | 包含 benchmark_id | 说明 |
|---|---|---|
| CPU 单核 | `pm-cpu-single`、`cb-r23-single`、`gb6-single` | 每个 benchmark 单独排名，不跨软件 |
| CPU 多核 | `pm-cpu-multi`、`cb-r23-multi`、`gb6-multi` | 同上 |
| GPU 图形 | `pm-gpu-g3d`、`3dmark-timespy-graphics`、`3dmark-steel-nomad` | 不同 API/场景不混比 |
| GPU 计算 | `pm-gpu-compute` | 仅一个有数据的项目 |

### 单型号取样

- 只取 `is_test=0`。
- 只取定义中 `test_version` 的记录。
- 同型号同项目多条记录时只取一条主记录，不平均：
  1. `result_type`：measured > public_benchmark > calculated；
  2. `confidence`：high > medium > low；
  3. `collected_at` 新者优先。
- 同一项目内，每个型号只占一个样本位，避免同型号多平台重复抬高样本量。

### 多 GPU 选择

- 检测结果可能同时列出虚拟显示器/远程显卡（如 GameViewer Virtual Display Adapter）和物理独显。
- 评估按顺序遍历检测到的 GPU，优先选择能在数据库精确匹配的型号；只有全部不匹配时才退回第一张。
- 完整度、显存与瓶颈规则都基于最终选中的那张 GPU，避免虚拟显卡把独显成绩挡掉。
- 若最终选中的仍是无成绩型号，保持“未知”，不以虚拟显卡规格补位。

### 相对位置

在样本内按 `score_direction` 排序（当前均为 higher）：

- `rank = 1 + 严格优于当前型号的数量`
- `beat_pct = 100 × 严格差于当前型号的数量 / 样本总数`
- `gap_to_best_pct = (当前分数 - 最好分数) / 最好分数 × 100%`
- 展示为“样本第 R/N（高于其余 W 款）”
- 并列分数不互相计数，避免虚假领先。

### 可信度

- 样本量 < 3：`low`
- 样本量 < 8：最高 `medium`，且只有结果本身 confidence=high 时才给 medium
- 其余按结果可信度映射
- 无成绩：`unknown`，不计算排名。

## 二、配置完整度（6 项）

1. CPU 单核基准
2. CPU 多核基准
3. GPU 图形基准
4. GPU 计算基准
5. 内存容量/条数/频率
6. 存储类型

缺少任一项只降低完整度，不用规格补成“有成绩”。

## 三、瓶颈规则

每条规则输出：`id`、`title`、`status`、`severity`、`conclusion`、`evidence`、`sources`、`confidence`、`false_positive`。
`status` 三态：
- `data_supported`：有同项目正式成绩支持。
- `inferred`：只根据规格/配置推断，不是实测结论。
- `unknown`：数据不足，暂不判断。

| 规则 | 条件 | 状态 | 严重度 | 主要依据 | 误判条件（摘要） |
|---|---|---|---|---|---|
| `cpu_single_weak` / `cpu_single_ok` | 单核 `beat_pct < 25%` / ≥25% | data_supported | medium / info | 同项目单核排名 | 聚合平均不等于具体软件单线程；样本小 |
| `cpu_single_unknown` | 无单核正式成绩 | unknown | info | 缺数据 | 不能用核心数/频率代替 |
| `cpu_multi_weak` / `cpu_multi_ok` | 多核 `beat_pct < 25%` / ≥25% | data_supported | medium / info | 同项目多核排名 | 软件多核加速比不同 |
| `cpu_multi_unknown` | 无多核正式成绩 | unknown | info | 缺数据 | 不能用线程数推算 |
| `gpu_graphics_weak` / `gpu_graphics_ok` | `beat_pct < 25%` 或落后最佳 ≥40% / 否则 | data_supported | medium / info | 同项目 G3D 排名与差距 | 合成测试不能换算 FPS；分辨率/驱动影响 |
| `gpu_graphics_unknown` | 无图形正式成绩或无独显 | unknown | info | 缺数据 | 显存/位宽/核心数不能代替图形性能 |
| `balance_cpu_weak` | GPU `beat_pct` − CPU 多核 `beat_pct` ≥35 个百分点 | data_supported | low | 两个样本位置差 | 两个基准样本/内容不同，百分位差不等于瓶颈程度 |
| `balance_gpu_weak` | 差值 ≤ −35 个百分点 | data_supported | low | 同上 | 分辨率/画质改变 GPU 压力 |
| `balance_ok` | 差值在 ±35 内 | data_supported | info | 同上 | 局部场景仍可能失衡 |
| `balance_unknown` | 缺少 CPU 多核或 GPU 图形 | unknown | info | 缺数据 | 不能凭型号/价格判断 |
| `ram_low` | 总容量 <16GB | inferred | high | 容量规格 | 轻量办公未必触发 |
| `ram_mid` | 16–<32GB | inferred | medium | 容量规格 | 取决于工程规模/后台 |
| `ram_ok` | ≥32GB | inferred | info | 容量规格 | 容量足不等于带宽足 |
| `ram_unknown` | 容量缺失 | unknown | info | 缺数据 | 需重新检测 |
| `ram_single_channel` | 仅 1 条内存 | inferred | medium（核显）/ low（独显） | 条数 | 特殊主板通道设计 |
| `ram_channel_ok` | ≥2 条 | inferred | info | 条数 | 实际通道模式需查主板/BIOS |
| `ram_speed_low` | DDR4 且 ≤2666 MT/s | inferred | low | 频率 | 软件差异；XMP/EXPO 未开 |
| `ram_speed_ok` | 有频率且未触发低频 | inferred | info | 频率 | 未核实实际延迟 |
| `storage_hdd` | 系统/常用盘 HDD | inferred | medium | 磁盘类型 | HDD 仅作仓库盘则不构成主要瓶颈 |
| `storage_ok` | NVMe/SATA SSD | inferred | info | 磁盘类型 | 写满、老化、散热降速仍可能影响 |
| `storage_unknown` | 类型未知 | unknown | info | 缺数据 | 需重新检测 |
| `vram_low` | 独显显存 <8GB | inferred | medium | 显存容量+分辨率 | 容量不等于带宽/性能；可降级纹理 |
| `vram_ok` | 独显显存 ≥8GB | inferred | info | 显存容量 | 大型 AI 模型仍可能超出 |
| `no_discrete_gpu` | 核显/无独显 | inferred | medium | GPU 类型 | 轻图形任务未必受限 |
| `resolution_gpu_pressure` | 4K 且有图形成绩 | inferred | medium | 分辨率+图形成绩 | 具体游戏/画质差异大 |
| `resolution_ok` | 非 4K 且无压力信号 | inferred | info | 分辨率 | 高画质仍可能提高压力 |
| `usage_missing_*` | 某用途所需项目无成绩 | unknown | info | 缺失项目 | 不能用其他用途成绩替代 |

所有规则最终都会带 `sources`：基准结论引用 PassMark 来源；纯规格/本机检测结论标注“本机配置检测结果”，并说明不是实测成绩。没有任何规则靠温度、功耗正常或“型号较旧”自动判定瓶颈或升级。

## 四、适用场景（初步参考，不是软件实测）

| 场景 | 判定条件（摘要） | 输出 |
|---|---|---|
| 日常办公 | 单核 `beat_pct≥25%`、内存≥8GB、SSD | 较适合；单核 <25% 为一般；缺数据为数据不足 |
| 多任务办公 | 多核 `beat_pct≥25%`、内存≥16GB | 32GB 以上“较适合”，16GB 为“一般（偏紧）”；否则可能受限/数据不足 |
| 游戏 | GPU 图形 ≥33%、CPU 单核 ≥25%、内存≥16GB；显存≥8GB | 较适合（初步参考）；显存不足为一般；缺图形为数据不足 |
| 视频剪辑 | CPU 多核 `beat_pct≥50%`、内存≥32GB、SSD | 较适合（初步参考）；否则一般/可能受限 |
| 三维设计 | GPU 图形 ≥33%、显存≥12GB、内存≥32GB | 较适合（初步参考）；否则一般/可能受限 |
| AI 创作与推理 | GPU 计算样本≥5、显存≥12GB、内存≥32GB | 可作初步参考；当前仅 2 个计算样本，输出“数据不足/仅规格参考” |

每个场景都带 `caveat`：“通用基准只用于同项目相对比较，不能证明具体软件/游戏的实际帧率或体验”。

## 五、明确不做

- 不合并成单一综合性能分。
- 不编造游戏 FPS。
- 不把估算/计算值当正式实测。
- 不按型号、价格或“新旧”自动建议升级。
- 不把温度正常、功耗正常当作性能瓶颈。
- 不在不同 API、分辨率、测试场景之间无条件混比。
