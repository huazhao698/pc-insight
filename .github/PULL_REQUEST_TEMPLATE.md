<!-- 提交 PR 前请阅读 CONTRIBUTING.md -->

## 改动说明

<!-- 改了什么、为什么这样改；关联的 Issue 填 #编号 -->

## 自测

- [ ] `python -m pytest tests -q` 全绿（记录通过 / 跳过条数）
- [ ] 涉及价格 / 评分 / 报告章节契约的改动已补对应测试
- [ ] 未引入运行时第三方依赖

## 口径核对

- [ ] 缺价显示 `—`，没有用估算值或 `¥0` 填充
- [ ] 价格性质只来自结构化字段，未按平台名或来源文字推断
- [ ] 报告离线可看，不依赖 CDN / 外部脚本 / 网络图片

## 隐私与干净度

- [ ] 改动中不含账号、Cookie、订单、本机路径、IP 等个人信息
- [ ] 未提交 `data/config.json`、`data/peripherals.json`、`data/host_notes.json`、`data/hardware.db`、`output/` 等本机数据
- [ ] 文档（README / CHANGELOG / 对应 docs 章节）已同步更新
