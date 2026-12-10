# -*- coding: utf-8 -*-
"""报告入口与协调器。

职责只有三件：
1. 用注入的 ``ReportServices`` 生成 :class:`report.model.ReportModel`（数据准备）；
2. 按固定顺序调用各章节渲染函数（章节之间互不依赖，减少循环依赖）；
3. 交给 :func:`report.layout.render_document` 组装最终 HTML。

本模块不计算评分、不改价格匹配结果、不写文件。
报告本身不含任何 ``<script>``：交互只有 ``<a target="_blank">`` 比价链接，
因此不设脚本模块，改由测试锁定"无脚本 + 链接完整"。
"""
from . import layout
from .model import ReportModel
from . import sections_eval
from . import sections_hardware
from . import sections_plan
from . import sections_price
from . import sections_system


def render_report(cfg, prices, rows, bottleneck, plan, psu_watt, periphs,
                  budget="不设限", usage="纯游戏", services=None):
    if services is None:  # 显式依赖：宁可早失败，也不在渲染层偷偷 import 领域模块
        raise ValueError("render_report 需要 services=ReportServices(...)，不允许隐式依赖")
    model = ReportModel(cfg, prices, rows, bottleneck, plan, psu_watt, periphs,
                        budget, usage, services)

    price_cards = sections_price.render(model)
    ev_rows = sections_eval.eval_rows(model)
    radar_svg, radar_side_rows, radar_dim_n, radar_avg = sections_eval.radar(model)
    upgrade_compare = sections_plan.upgrade_compare(model)
    power = sections_hardware.power_section(model)
    game = sections_hardware.game_section(model)
    snapshot = sections_system.snapshot_section(model)
    cooler = sections_system.cooler_section(model)
    resale = sections_system.resale_section(model)
    parts_status = sections_system.parts_status_section(model)
    target = sections_system.target_section(model)
    conclusion = sections_system.conclusion(model)
    host_notes = sections_system.host_notes_section(model)
    plank = sections_plan.plan_cards(model)
    recommended = sections_plan.recommended_systems(model)

    return layout.render_document(model, {
        "conclusion": conclusion,
        "host_notes": host_notes,
        "snapshot": snapshot,
        "parts_status": parts_status,
        "target": target,
        "cooler": cooler,
        "resale": resale,
        "eval_rows": ev_rows,
        "radar_svg": radar_svg,
        "radar_side_rows": radar_side_rows,
        "radar_dim_n": radar_dim_n,
        "radar_avg": radar_avg,
        "upgrade_compare": upgrade_compare,
        "power": power,
        "game": game,
        "plank": plank,
        "recommended": recommended,
        "price_cards": price_cards,
    })