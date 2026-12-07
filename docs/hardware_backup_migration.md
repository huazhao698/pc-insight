# 硬件数据库备份与迁移说明

## 文件位置

| 文件 | 位置 | 性质 |
|---|---|---|
| 正式数据库（基线） | `data/hardware.db` | 随程序打包；首次启动复制到用户目录 |
| 用户数据库副本 | `%APPDATA%\pc_config_helper\hardware.db` | 运行期查询/迁移；程序升级不覆盖 |
| 建表脚本 | `scripts/hardware_db/schema.sql` | 版本 DDL |
| 种子数据 | `scripts/hardware_db/seed_data.json` | 可审阅、可重建 |
| 构建脚本 | `scripts/build_hardware_db.py` | 种子 → 正式库（原子替换） |
| 导出脚本 | `scripts/export_hardware_catalog.py` | 生成来源/数据清单 |
| 用户外设 | `%APPDATA%\pc_config_helper\peripherals.json` | 用户数据，数据库升级不触碰 |

## 备份

- 数据库随程序版本发布，源快照备份放在 `pc-config-helper_backup\PC-DEV-003_hardware-db\`。
- 备份内容：`data/hardware.db`、`scripts/hardware_db/`、`docs/hardware_*.md`、测试与报告。
- 用户自己改库前，先复制一份 `hardware.db` 到同目录 `hardware.db.bak-YYYYMMDD`；程序不会自动改写该文件。
- 旧一代备份按项目惯例只保留最新一代；删除旧备份前先核对 MANIFEST 哈希。

## 迁移

1. 打开库，读 `schema_version` 最大版本。
2. 无版本表/版本 0 → 执行完整 `schema.sql`，写入 V1。
3. 版本等于当前 → 空操作。
4. 版本低于当前 → 按顺序执行迁移；当前只有 V1，故等价于完整建表。
5. 版本高于程序支持 → 拒绝打开并提示升级程序，不尝试降级写库。
6. 迁移前自动/手工备份；迁移失败回滚，不留下半迁移库。

## 重建

```powershell
python scripts\build_hardware_db.py
python scripts\export_hardware_catalog.py
```

`build_database()` 先写临时文件，全部插入成功后才 `os.replace` 到 `data/hardware.db`；校验失败不会产生半成品库。

## 升级程序时的数据边界

- 新 exe 覆盖安装只替换程序与随包 `data/hardware.db`；`%APPDATA%` 用户外设不受影响。
- V2.4.0 测试版 exe 与 `dist` 原版保持原样，PC-DEV-003 使用独立构建标签，不覆盖旧产物。
- 不自动联网更新数据库；新增数据由人工整理种子 JSON 后重建。
