# PC-DEV-004 数据导入与迁移说明

## 一、数据导入工具

文件：`scripts/hardware_db/benchmark_import.py`
调用方式（在 `scripts` 目录）：

```python
from hardware_db import benchmark_import
preview = benchmark_import.preview("..\\data\\hardware.db", payload)
result = benchmark_import.apply_import("..\\data\\hardware.db", payload)
# 或
result = benchmark_import.import_file("..\\data\\hardware.db", "..\\data\\benchmarks_pcdev004.json")
```

支持 JSON；CSV 未单列解析器，需先转换为同一 JSON 结构（`meta / sources / benchmarks / results`）。

## 二、校验顺序

1. `meta.data_kind` 必须为 `formal` 或 `test`。
2. 正式导入必须有 `meta.license_ack`。
3. `meta.collected_at` 必须为合法日期。
4. 来源：字段校验；新来源查重；已存在来源沿用。
5. 基准定义：字段校验；如已存在，逐项比对 `name / test_item / metric / unit / test_version / score_direction`，冲突拒绝。
6. 成绩：
   - `hardware_id`、`benchmark_id`、`source_id` 必须存在；
   - 日期合法；
   - `score` 有限正数；
   - `is_test` 合法；
   - 正式导入不接受 `estimated` / `calculated`；
   - `result_type` 与来源类型匹配；
   - `test_version` 必须与定义完全一致。
7. 重复键：`hardware_id + benchmark_id + test_version + test_platform + source_id`。
   - 文件内重复：报错；
   - 库内同键同分：warning，跳过；
   - 库内同键不同分：拒绝覆盖。
8. 型号只做规范化精确匹配，失败即拒绝，不猜相似型号。

## 三、写入策略

- `preview()` 只读，返回 errors / warnings / counts / planned / db_before。
- `apply_import()` 先重新 preview；任何 error 直接抛 `ValueError`，不写库。
- 全通过后复制 `hardware.db.pre-import.bak`。
- 单事务插入；写完执行 `PRAGMA quick_check`，不是 `ok` 则抛错回滚。
- 重复导入幂等：`inserted=0, skipped=N`。
- 失败不改变已有库；测试用文件哈希验证库未变。

## 四、正式数据与测试数据隔离

- 正式数据：`meta.data_kind=formal`，全部 `is_test=0`；`perf_eval` 只读这类。
- 测试数据：`meta.data_kind=test`，必须 `is_test=1`；会写入（用于测试库/临时库），但默认查询与评估不返回。
- 同一个导入文件不能混合正式与测试记录。

## 五、Schema V2 迁移

`db.py` 当前 `SCHEMA_VERSION=2`。

V1 → V2：
- `benchmark_definitions` 增加 `test_version`、`score_direction`（CHECK higher/lower）、`test_conditions`。
- `benchmark_results` 增加 `test_version NOT NULL`。
- 成绩唯一键改为 `(hardware_id, benchmark_id, test_version, test_platform, source_id)`。
- 旧定义补版本：Cinebench R23 → `R23`；Geekbench 6 → `6.x（未固定具体构建）`；3DMark → `未固定（无正式成绩）`。
- 旧成绩 `test_version='not_recorded'`，保留 `result_id`。
- 迁移在单事务内提交；高版本库拒绝降级打开。

实测：V1 副本迁移后 `before v1 -> migrate 2 -> records 34 / results 0 / ok True`；用户库 `%APPDATA%\pc_config_helper\hardware.db` 已生成 V2 记录并保留 `.pre-import.bak`。

## 六、备份

- 导入前自动生成：`data\hardware.db.pre-import.bak`。
- 项目级备份：`pc-config-helper_backup\PC-DEV-004_perf-eval`，附 `MANIFEST.sha256`，复算不一致必须为 0。
- 按用户偏好，每次升级只保留最新一代备份；PC-DEV-003 备份在 PC-DEV-004 备份完成并校验后删除。
- 不覆盖 `release\v2.4.0-test`、`release\pcdev003`、`dist`、桌面 v2.3.1 与原用户数据。

## 七、已知环境限制

若某个用户目录（如 `%USERPROFILE%\某应用`）是指向其他磁盘的 Junction，用 Python `sqlite3` 在 Junction 路径下建库/写库会静默失败（0 字节或 `no such table`）。**构建和写库必须使用真实路径**；读取通常可用，但新文件读取也优先用真实路径。
