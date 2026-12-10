# -*- coding: utf-8 -*-
"""报告引擎（HTML 渲染）内部包。

DEV-270-004 把原先 672 行的 ``build_report.build_html`` 拆成下列职责：

- :mod:`report.context`          运行期依赖集合（只在调用时注入，不反向 import build_report）
- :mod:`report.model`            报告数据准备：整理入参、派生展示用数值，不重算评分/价格
- :mod:`report.sections_price`   价格与行情展示
- :mod:`report.sections_eval`    当前配置评测表 + 评分雷达图
- :mod:`report.sections_plan`    升级前后对比、推荐升级方案、整机推荐配置单
- :mod:`report.sections_system`  结论、开发者备注、快照对比、装机进度、目标总览、散热器、残值
- :mod:`report.layout`           文档外壳（head / CSS / 页头 / 页脚 / 章节顺序）
- :mod:`report.engine`           入口与协调器，按固定顺序拼装最终 HTML

设计约束：本包只做渲染，不 import ``build_report``（避免循环依赖）。
所有领域能力（评分画像、方案生成、价格匹配、转义与格式化）由调用方以
:class:`report.context.ReportServices` 注入，保证同一份数据只有一个计算结果。
"""
from .context import ReportServices
from .engine import render_report

__all__ = ["ReportServices", "render_report"]