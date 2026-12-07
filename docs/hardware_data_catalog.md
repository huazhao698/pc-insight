# 硬件数据库 V1 初始数据清单

数据库：`data/hardware.db`，构建日期 2026-11-30。规格来源均为厂商公开产品页的人工摘录；正式基准成绩 **0 条**。

## 数据来源清单

| 来源 ID | 类型 | 名称 | 地址 | 采集日期 | 使用边界 |
|---|---|---|---|---|---|
| src-amd-cpu | official | AMD Ryzen 桌面处理器官方产品页（系列页，人工摘录） | https://www.amd.com/en/products/processors/desktops/ryzen.html | 2026-11-30 | 仅人工摘录公开规格字段，未批量抓取；以具体型号产品页为准 |
| src-amd-gpu | official | AMD Radeon 桌面显卡官方产品页 | https://www.amd.com/en/products/graphics/desktops/radeon.html | 2026-11-30 | 仅人工摘录公开规格字段，未批量抓取 |
| src-intel-arc | official | Intel Arc 桌面显卡官方产品页 | https://www.intel.com/content/www/us/en/products/docs/discrete-gpus/arc/desktop/overview.html | 2026-11-30 | 仅人工摘录公开规格字段，未批量抓取 |
| src-intel-cpu | official | Intel Core 处理器官方产品规格（系列页，人工摘录） | https://www.intel.com/content/www/us/en/products/details/processors/core.html | 2026-11-30 | 仅人工摘录公开规格字段，未批量抓取；以具体型号 ARK 页为准 |
| src-nvidia-40 | official | NVIDIA GeForce RTX 40 系列官方规格页 | https://www.nvidia.com/en-us/geforce/graphics-cards/40-series/ | 2026-11-30 | 仅人工摘录公开规格字段，未批量抓取 |
| src-nvidia-50 | official | NVIDIA GeForce RTX 50 系列官方规格页 | https://www.nvidia.com/en-us/geforce/graphics-cards/50-series/ | 2026-11-30 | 仅人工摘录公开规格字段，未批量抓取 |

## CPU（17 个）

| hardware_id | 型号 | 厂商 | 系列/代际 | 核心/线程 | TDP | 来源 |
|---|---|---|---|---|---|---|
| cpu-amd-r5-5600 | Ryzen 5 5600 | AMD | Ryzen 5 / 5000 Series | 6 / 12 | 65W | src-amd-cpu |
| cpu-amd-r5-5600x | Ryzen 5 5600X | AMD | Ryzen 5 / 5000 Series | 6 / 12 | 65W | src-amd-cpu |
| cpu-amd-r5-7600 | Ryzen 5 7600 | AMD | Ryzen 5 / 7000 Series | 6 / 12 | 65W | src-amd-cpu |
| cpu-amd-r7-5800x3d | Ryzen 7 5800X3D | AMD | Ryzen 7 / 5000 Series | 8 / 16 | 105W | src-amd-cpu |
| cpu-amd-r7-7700x | Ryzen 7 7700X | AMD | Ryzen 7 / 7000 Series | 8 / 16 | 105W | src-amd-cpu |
| cpu-amd-r7-7800x3d | Ryzen 7 7800X3D | AMD | Ryzen 7 / 7000 Series | 8 / 16 | 120W | src-amd-cpu |
| cpu-amd-r9-5900x | Ryzen 9 5900X | AMD | Ryzen 9 / 5000 Series | 12 / 24 | 105W | src-amd-cpu |
| cpu-intel-i3-12100f | i3-12100F | Intel | Core i3 / 12th Gen | 4 / 8 | 58W | src-intel-cpu |
| cpu-intel-i5-12400f | i5-12400F | Intel | Core i5 / 12th Gen | 6 / 12 | 65W | src-intel-cpu |
| cpu-intel-i5-12600k | i5-12600K | Intel | Core i5 / 12th Gen | 10 / 16 | 125W | src-intel-cpu |
| cpu-intel-i5-13400f | i5-13400F | Intel | Core i5 / 13th Gen | 10 / 16 | 65W | src-intel-cpu |
| cpu-intel-i5-14600kf | i5-14600KF | Intel | Core i5 / 14th Gen | 14 / 20 | 125W | src-intel-cpu |
| cpu-intel-i7-12700k | i7-12700K | Intel | Core i7 / 12th Gen | 12 / 20 | 125W | src-intel-cpu |
| cpu-intel-i7-13700k | i7-13700K | Intel | Core i7 / 13th Gen | 16 / 24 | 125W | src-intel-cpu |
| cpu-intel-i7-14700k | i7-14700K | Intel | Core i7 / 14th Gen | 20 / 28 | 125W | src-intel-cpu |
| cpu-intel-i9-13900k | i9-13900K | Intel | Core i9 / 13th Gen | 24 / 32 | 125W | src-intel-cpu |
| cpu-intel-i9-14900k | i9-14900K | Intel | Core i9 / 14th Gen | 24 / 32 | 125W | src-intel-cpu |

## GPU（17 个）

| hardware_id | 型号 | 厂商 | 系列/架构 | 显存 | TDP | 来源 |
|---|---|---|---|---|---|---|
| gpu-amd-rx-6600 | Radeon RX 6600 | AMD | Radeon RX 6000 / RDNA 2 | 8.0GB GDDR6 | 132W | src-amd-gpu |
| gpu-amd-rx-6700-xt | Radeon RX 6700 XT | AMD | Radeon RX 6000 / RDNA 2 | 12.0GB GDDR6 | 230W | src-amd-gpu |
| gpu-amd-rx-7600 | Radeon RX 7600 | AMD | Radeon RX 7000 / RDNA 3 | 8.0GB GDDR6 | 165W | src-amd-gpu |
| gpu-amd-rx-7800-xt | Radeon RX 7800 XT | AMD | Radeon RX 7000 / RDNA 3 | 16.0GB GDDR6 | 263W | src-amd-gpu |
| gpu-amd-rx-7900-xtx | Radeon RX 7900 XTX | AMD | Radeon RX 7000 / RDNA 3 | 24.0GB GDDR6 | 355W | src-amd-gpu |
| gpu-intel-arc-a750 | Arc A750 | Intel | Arc A-Series / Alchemist | 8.0GB GDDR6 | 225W | src-intel-arc |
| gpu-intel-arc-a770-16g | Arc A770 16GB | Intel | Arc A-Series / Alchemist | 16.0GB GDDR6 | 225W | src-intel-arc |
| gpu-nvidia-rtx-4060 | RTX 4060 | NVIDIA | GeForce RTX 40 / Ada Lovelace | 8.0GB GDDR6 | 115W | src-nvidia-40 |
| gpu-nvidia-rtx-4060-ti-8g | RTX 4060 Ti 8GB | NVIDIA | GeForce RTX 40 / Ada Lovelace | 8.0GB GDDR6 | 160W | src-nvidia-40 |
| gpu-nvidia-rtx-4070 | RTX 4070 | NVIDIA | GeForce RTX 40 / Ada Lovelace | 12.0GB GDDR6X | 200W | src-nvidia-40 |
| gpu-nvidia-rtx-4070-super | RTX 4070 SUPER | NVIDIA | GeForce RTX 40 / Ada Lovelace | 12.0GB GDDR6X | 220W | src-nvidia-40 |
| gpu-nvidia-rtx-4070-ti-super | RTX 4070 Ti SUPER | NVIDIA | GeForce RTX 40 / Ada Lovelace | 16.0GB GDDR6X | 285W | src-nvidia-40 |
| gpu-nvidia-rtx-4080-super | RTX 4080 SUPER | NVIDIA | GeForce RTX 40 / Ada Lovelace | 16.0GB GDDR6X | 320W | src-nvidia-40 |
| gpu-nvidia-rtx-4090 | RTX 4090 | NVIDIA | GeForce RTX 40 / Ada Lovelace | 24.0GB GDDR6X | 450W | src-nvidia-40 |
| gpu-nvidia-rtx-5070-ti | RTX 5070 Ti | NVIDIA | GeForce RTX 50 / Blackwell | 16.0GB GDDR7 | 300W | src-nvidia-50 |
| gpu-nvidia-rtx-5080 | RTX 5080 | NVIDIA | GeForce RTX 50 / Blackwell | 16.0GB GDDR7 | 360W | src-nvidia-50 |
| gpu-nvidia-rtx-5090 | RTX 5090 | NVIDIA | GeForce RTX 50 / Blackwell | 32.0GB GDDR7 | 575W | src-nvidia-50 |

## 基准项目（6 个，正式成绩 0 条）

| benchmark_id | 软件 | 项目 | 指标/单位 |
|---|---|---|---|
| 3dmark-steel-nomad | 3DMark Steel Nomad | Graphics | graphics score (points) |
| 3dmark-timespy-graphics | 3DMark Time Spy | Graphics | graphics score (points) |
| cb-r23-multi | Cinebench R23 | 多核 | multi-core score (pts) |
| cb-r23-single | Cinebench R23 | 单核 | single-core score (pts) |
| gb6-multi | Geekbench 6 | 多核 | multi-core score (points) |
| gb6-single | Geekbench 6 | 单核 | single-core score (points) |

## 数据质量说明

- 34 个型号的规格必需字段全部齐全，来源可追溯；每个型号只有 1 个厂商官方来源。
- **正式基准成绩为 0 条**：本轮没有找到能同时给出“精确分数 + 可访问来源 + 测试口径”的批量公开数据，按任务书保留缺失，未编造分数。
- 因此查询状态显示“有部分数据”（规格齐全、性能数据缺失）；这不等同于性能较差。
- 样本机（i5-12400F / RTX 4060 等常见配置）仅作为匹配校验样本，不作为数据库参照标准。
