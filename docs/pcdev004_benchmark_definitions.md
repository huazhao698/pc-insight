# PC-DEV-004 基准测试定义清单

所有项目均来自 PassMark PerformanceTest V10。不同 `benchmark_id` 不得合并排名；同一 `benchmark_id` 还必须限定同一 `test_version` 才能比较。

| benchmark_id | 测试名称 | 测试项目 | 分数单位 | 分数方向 | 测试版本 | 测试条件 | 来源 |
|---|---|---|---|---|---|---|---|
| `pm-cpu-single` | PassMark CPU Single Thread | CPU 单核 | rating | 越高越好 | PerformanceTest V10 | 同版本聚合平均；用户提交样本，平台不受控 | cpubenchmark.net 型号页 |
| `pm-cpu-multi` | PassMark CPU Mark | CPU 多核 | rating | 越高越好 | PerformanceTest V10 | 同上 | cpubenchmark.net 型号页 |
| `pm-gpu-g3d` | PassMark G3D Mark | GPU 图形 | rating | 越高越好 | PerformanceTest V10 | 同上；不同 API/分辨率/场景不混比 | videocardbenchmark.net 型号页/对比表 |
| `pm-gpu-compute` | PassMark GPU Compute | GPU 计算 | ops/sec | 越高越好 | PerformanceTest V10 | 同上；样本极少 | videocardbenchmark.net 型号页 |

## 保留但本轮无正式成绩的定义

| benchmark_id | 测试名称 | 测试项目 | 单位 | 方向 | 版本 | 说明 |
|---|---|---|---|---|---|---|
| `cb-r23-single` | Cinebench R23 单核 | CPU 单核 | pts | 越高越好 | R23 | 暂无可靠、可追溯的型号成绩 |
| `cb-r23-multi` | Cinebench R23 多核 | CPU 多核 | pts | 越高越好 | R23 | 同上 |
| `3dmark-timespy-graphics` | 3DMark Time Spy Graphics | GPU 图形 | score | 越高越好 | 未固定 | 不同版本/场景，暂不录正式成绩 |
| `3dmark-steel-nomad` | 3DMark Steel Nomad | GPU 图形 | score | 越高越好 | 未固定 | 同上 |
| `gb6-single` | Geekbench 6 单核 | CPU 单核 | score | 越高越好 | 6.x（未固定具体构建） | 版本/平台/单次差异大，暂不录正式成绩 |
| `gb6-multi` | Geekbench 6 多核 | CPU 多核 | score | 越高越好 | 6.x（未固定具体构建） | 同上 |

## 版本规则

1. 正式成绩必须写明 `test_version`，且与定义完全一致。
2. `perf_eval` 只按定义中的版本取样；其他版本的记录不参与该项目的排名。
3. 同一 `benchmark_id` 出现多个版本时，查询接口要求显式传入 `test_version`，否则报错，不自动挑一个版本混算。
4. 不得把 Cinebench、Geekbench、PassMark、3DMark 的分数放在同一排名中，也不得相加成“综合分”。
