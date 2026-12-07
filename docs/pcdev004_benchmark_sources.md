# PC-DEV-004 基准数据来源调查报告

调查日期：2026-11-30
用途：为 `pc-config-helper` 建立可追溯的 CPU/GPU 性能评测初始数据，不做综合评分、不做 FPS 预测。

## 结论

初始正式数据只采用 **PassMark PerformanceTest V10** 的四个独立项目：CPU Single Thread、CPU Mark、G3D Mark、GPU Compute。每条成绩均由人工从公开汇总页摘录少量聚合数值，保留来源链接，不复制、不再分发原始数据集。

PassMark 页面属于其版权内容，公开页面未明确授予批量再分发许可。当前处理方式是：只保存型号级聚合数值、样本量、测试版本和链接，作为内部参考数据；**在正式对外发布或长期内置前，必须复核 PassMark 使用条款并取得明确许可**。若不允许内置，则只能保留引用信息，或改为由用户在本机导入。

## 已调查来源

| 来源 | 覆盖项目 | 数据形态 | 版本/口径 | 许可与使用判断 | 本轮处理 |
|---|---|---|---|---|---|
| PassMark CPU Benchmarks（cpubenchmark.net） | CPU 单核 Single Thread、多核 CPU Mark | 型号聚合平均值 + 样本量 | PerformanceTest V10，页面标注 2026-11-30 | 版权页面；未明确授予批量再分发 | **采用少量摘录**，保留链接 |
| PassMark Video Card Benchmarks（videocardbenchmark.net） | GPU G3D Mark、GPU Compute | 型号聚合平均值 + 样本量/日期 | PerformanceTest V10 | 同上 | **采用少量摘录**，保留链接 |
| Geekbench Browser | CPU 单核/多核（GB6） | 单次运行结果 + 型号聚合页 | GB6.5/6.6 等，不同平台差异明显 | 需逐条确认；批量条款未确认 | **暂不纳入正式库**，保留为候选来源 |
| 3DMark 官方结果库 | GPU 图形（Time Spy / Steel Nomad） | 单次运行/榜单 | 不同版本、不同场景 | 免费结果库可查，但批量抓取与再分发需确认 | 仅保留基准定义，**0 条正式成绩** |
| Cinebench R23 公开汇总 | CPU 单核/多核 | 媒体/社区汇总 | R23 | 多为媒体自测，许可与口径不一 | 仅保留定义，**0 条正式成绩** |

## 具体来源链接

CPU 型号页：

- `https://www.cpubenchmark.net/cpu.php?cpu=Intel+Core+i5-14600KF`
- `https://www.cpubenchmark.net/cpu.php?cpu=Intel+Core+i9-13900K&id=5022`
- `https://www.cpubenchmark.net/cpu.php?cpu=AMD+Ryzen+7+7800X3D&id=5299`
- `https://www.cpubenchmark.net/cpu.php?cpu=AMD+Ryzen+5+5600X&id=3859`
- `https://www.cpubenchmark.net/cpu.php?cpu=Intel+Core+i5-12400F`
- `https://www.cpubenchmark.net/cpu.php?cpu=Intel+Core+i3-12100F`

GPU 型号页：

- `https://www.videocardbenchmark.net/gpu.php?gpu=GeForce+RTX+5070+Ti`
- `https://www.videocardbenchmark.net/gpu.php?gpu=Radeon+RX+7800+XT`
- `https://www.videocardbenchmark.net/gpu_list.php`（Arc A750 取自列表页）

GPU 对比表来源：

- RTX 4090 / 5080 / 4080 SUPER / 4060 的 G3D 数值取自 RTX 5070 Ti 详情页的 “Popular comparisons” 对比表：`https://www.videocardbenchmark.net/gpu.php?gpu=GeForce+RTX+5070+Ti`

方法页：

- `https://www.passmark.com/products/performancetest/index.php`

## 已确认不可直接使用的 URL

- `https://www.cpubenchmark.net/cpu.php?cpu=AMD+Ryzen+5+5600X` 会跳到 5600XT（22260 / 3466），不能当 5600X；必须带 `id=3859`。
- `https://www.videocardbenchmark.net/gpu.php?gpu=GeForce+RTX+4090` 会落到 GPU 列表页，不是型号详情页。
- `https://www.videocardbenchmark.net/gpu.php?gpu=GeForce+RTX+4060` 同样会落到列表页。

## 口径与限制

1. PassMark 数值是用户提交样本的聚合平均，测试平台不受控，不是受控实验室单机实测；可信度统一记为 `medium`，评估结果再按样本量降级。
2. 同一型号的 CPU 单核、多核、GPU 图形、GPU 计算是四个独立项目，不合并、不相加。
3. 4090/5080/4080 SUPER/4060 只有对比表中的 G3D 数值，颗粒度低于独立型号页；报告和界面必须说明，不得伪装成独立型号页实测。
4. GPU Compute 只有 2 个样本，只能作极弱的参考，不得据此判断 AI 性能优劣。
5. Geekbench 同型号存在 6.5/6.6、Windows/Linux、单次运行差异，未纳入首批正式数据；后续如需使用，必须按版本、平台、运行方式逐条录入并单独比较。
6. 本轮没有自动联网抓取，没有复制受限制数据集，没有把厂商规格当作成绩。

## 后续建议

- 由项目决策人确认 PassMark 条款是否允许内置；不允许则删除内置成绩，仅保留来源链接和本地导入入口。
- 扩充样本时优先补同型号的独立页面；对比表数值单独标注来源颗粒度。
- 若要覆盖游戏/软件体验，需要对应软件实测或可靠媒体测试，不能用通用基准替代。
