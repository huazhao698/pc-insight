# 参与贡献

感谢你对《电脑智评 PCInsight》的兴趣。本项目是 Windows 本机优先的硬件检测与评测工具，全部数据默认留在本机，不上传。下面说明提交代码、Issue 与 Pull Request 的约定。

## 开发环境

- 系统：Windows 10 / 11（x64）；其他平台未适配。
- Python：3.12（构建与测试基准 3.12.10）。
- 运行时只使用 Python 标准库，**不要在运行时引入第三方依赖**；打包依赖只有 PyInstaller（见 `requirements.txt`）。
- 本地跑起来：

```powershell
python -m pip install -r requirements.txt
python scripts\app.py
```

## 提交前自测

```powershell
python -m pytest tests -q
```

- 基线：665 passed + 20 subtests。干净克隆没有本机 `data/hardware.db`，测试会自动用种子数据在临时目录构建等价库，无需额外准备。
- 涉及评分、价格口径、报告章节或渲染契约的改动，必须同时补对应测试，不要弱化或跳过已有用例。
- 改动前先在独立分支上做；工作区不应留下 `data/hardware.db`、`output/`、本机配置或截图等被跟踪文件。

## 必须守住的口径

1. **缺价就显示未知或 `—`**：没有正式数据时不用估算值填充，不显示 `¥0`。
2. **价格性质只能来自结构化字段**：`参考 / 店铺 / 成交 / 待核` 按 `verification_status` + `price_type` 判定，不按平台名、来源文字、采集时间或价格数值猜。
3. **不编历史价**：新增条目没有历史样本时，「历史最低 / 最高」留空显示 `—`。
4. **离线报告自包含**：HTML 报告不依赖 CDN、外部脚本或网络图片；雷达图为内联 SVG。
5. **本机数据不入库**：`data/config.json`、`data/peripherals.json`、`data/host_notes.json`、`data/hardware.db`、`output/` 属于本机数据，已在 `.gitignore` 中，不要提交。

## 提交信息约定

- 格式：`类型(范围): 一句话`，例如 `fix(tier): 同名多规格不再串价`。
- 类型：`feat` 新功能 · `fix` 缺陷修复 · `refactor` 重构 · `perf` 性能 · `docs` 文档 · `test` 测试 · `chore` 构建/杂项。
- 一次提交只做一件事；涉及口径或渲染契约的改动，同步更新对应文档章节。

## Issue 与 Pull Request

- 反馈程序报错、检测结果不对、价格抓不到、界面异常，请用仓库的 Bug 模板。
- 贴日志前先删除账号、Cookie、订单、本机路径、IP 等个人信息；Issue 与 PR 中不要出现这类内容。
- PR 请在描述里写清：改了什么、为什么、自测结果（测试条数与是否全绿）、是否涉及价格 / 评分 / 报告契约。

## 文档

- 价格与行情规则：`docs/price-semantics.md`
- 报告章节契约与模块拆分：`docs/report-engine.md`
- 硬件库表结构：`docs/hardware_schema.md`
- 构建与版本资源：`BUILD.md`
- 历史变更：`CHANGELOG.md`
- 启动与常见问题：`启动问题说明.md`
