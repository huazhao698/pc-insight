# -*- coding: utf-8 -*-
"""
预算口径（core.budget）
所有预算判断必须是数值比较；禁止再用字符串包含（"3000" in "≈2,500元"）。
"""
import re

BUDGET_OPTIONS = ["3000以内", "5000以内", "8000以内", "不设限"]


def budget_limit(label):
    """'3000以内' -> 3000；'不设限'/空 -> None"""
    if not label:
        return None
    m = re.search(r"(\d{3,6})", str(label))
    if not m:
        return None
    return int(m.group(1))


def item_price(item):
    """从 plan item 里取数值价格；取不到返回 None（不当 0 处理）"""
    v = (item or {}).get("price")
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        m = re.search(r"(\d[\d,]*)", v)
        if m:
            try:
                return float(m.group(1).replace(",", ""))
            except ValueError:
                return None
    return None


def plan_total(items):
    """方案总价；任一部件缺价返回 None（避免把缺价当 0 元）"""
    total = 0.0
    for it in items or []:
        p = item_price(it)
        if p is None:
            return None
        total += p
    return total


def filter_plans(plans, label):
    """按预算上限过滤；无上限原样返回。方案必须带数值 total，缺 total 的不参与过滤。"""
    limit = budget_limit(label)
    if limit is None:
        return list(plans)
    keep = []
    for p in plans:
        t = p.get("total")
        if isinstance(t, (int, float)) and t <= limit:
            keep.append(p)
    return keep


def money(n):
    """数值 -> '≈12,345元'；缺价 / 非数值 -> '总价待补'（DEV-270-005B）

    本函数只服务汇总态（方案总价、预算胶囊、复制清单总额）；单个价格位
    （表格单元格、方案条目）统一用「—」，由各展示层自己决定。
    """
    if not isinstance(n, (int, float)):
        return "总价待补"
    return f"≈{int(round(n)):,}元"
