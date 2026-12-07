# PC-DEV-004 正式基准数据清单

数据文件：`data/benchmarks_pcdev004.json`
导入后正式库：`data/hardware.db`（Schema V2）
数据性质：`meta.data_kind=formal`，全部 `is_test=0`
测试版本：PerformanceTest V10
采集日期：2026-11-30

**重要说明**：以下均为 PassMark 公开汇总页的型号聚合平均值，不是单台受控实测。保留少量数值与链接，不复制、不再分发原始数据集。

## CPU（12 条）

| 型号 | hardware_id | CPU Mark 多核 | Single Thread 单核 | 页面样本量 | 来源 |
|---|---|---:|---:|---:|---|
| Intel i5-14600KF | `cpu-intel-i5-14600kf` | 38199 | 4250 | 4828 | `https://www.cpubenchmark.net/cpu.php?cpu=Intel+Core+i5-14600KF` |
| Intel i9-13900K | `cpu-intel-i9-13900k` | 58010 | 4593 | 未单独记录 | `https://www.cpubenchmark.net/cpu.php?cpu=Intel+Core+i9-13900K&id=5022` |
| AMD Ryzen 7 7800X3D | `cpu-amd-r7-7800x3d` | 34280 | 3759 | 未单独记录 | `https://www.cpubenchmark.net/cpu.php?cpu=AMD+Ryzen+7+7800X3D&id=5299` |
| AMD Ryzen 5 5600X | `cpu-amd-r5-5600x` | 21819 | 3366 | 37093 | `https://www.cpubenchmark.net/cpu.php?cpu=AMD+Ryzen+5+5600X&id=3859` |
| Intel i5-12400F | `cpu-intel-i5-12400f` | 19514 | 3483 | 18743 | `https://www.cpubenchmark.net/cpu.php?cpu=Intel+Core+i5-12400F` |
| Intel i3-12100F | `cpu-intel-i3-12100f` | 13948 | 3431 | 4218 | `https://www.cpubenchmark.net/cpu.php?cpu=Intel+Core+i3-12100F` |

## GPU（9 条）

| 型号 | hardware_id | 项目 | 分数 | 页面日期/样本 | 来源与颗粒度 |
|---|---|---|---:|---|---|
| NVIDIA RTX 5070 Ti | `gpu-nvidia-rtx-5070-ti` | G3D Mark | 32429 | 2026-05-15，17132 | 独立型号页 |
| NVIDIA RTX 5070 Ti | `gpu-nvidia-rtx-5070-ti` | GPU Compute | 18023 | 同上 | 独立型号页 |
| AMD RX 7800 XT | `gpu-amd-rx-7800-xt` | G3D Mark | 24362 | 2026-05-18，10345 | 独立型号页 |
| AMD RX 7800 XT | `gpu-amd-rx-7800-xt` | GPU Compute | 13580 | 同上 | 独立型号页 |
| NVIDIA RTX 4090 | `gpu-nvidia-rtx-4090` | G3D Mark | 38073 | 2026-05-15 | 5070 Ti 页对比表，非独立页 |
| NVIDIA RTX 5080 | `gpu-nvidia-rtx-5080` | G3D Mark | 35691 | 2026-05-15 | 对比表，非独立页 |
| NVIDIA RTX 4080 SUPER | `gpu-nvidia-rtx-4080-super` | G3D Mark | 34270 | 2026-05-15 | 对比表，非独立页 |
| NVIDIA RTX 4060 | `gpu-nvidia-rtx-4060` | G3D Mark | 19508 | 2026-05-15 | 对比表，非独立页 |
| Intel Arc A750 | `gpu-intel-arc-a750` | G3D Mark | 12629 | 页面未标日期 | GPU 列表页 |

## 样本规模与可比性

- CPU 单核：6 款；CPU 多核：6 款。
- GPU 图形：7 款；GPU 计算：2 款。
- 所有项目样本量均小于 8，按当前规则相对位置可信度最高只能到 `medium`，实际多为 `low`；GPU 计算只有 2 款，不能据此下强结论。
- 未覆盖 PC-DEV-003 全部 34 个型号。未覆盖型号在评估中显示“未知”，不以规格或型号档次推算成绩。
- 不把厂商规格参数（核心数、频率、显存、功耗）当作性能成绩。

## 已入库核验

```text
schema_version = 2
benchmark_results（is_test=0）= 21
benchmark_definitions = 10
sources = 17（7 个种子里 + 10 个 PassMark 来源）
sources 外键缺失 = 0
quick_check = ok
```

重复导入同一文件返回 `inserted=0, skipped=21`，幂等；导入前备份 `data/hardware.db.pre-import.bak`。
