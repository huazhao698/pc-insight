# -*- coding: utf-8 -*-
"""DEV-270-005C：内置参考价 / 回退估算价的「估算」标识 + 空方案原因修正。

背景一：整机推荐单里主板 / 电源 / 机箱用内置参考价，CPU / 显卡 / 内存 / 硬盘在
行情缺项时也回退到写死常量，但报告与界面把它们渲染得和行情现价一模一样，而卡片
备注写的是「显卡 / CPU / 内存 / 硬盘为行情现价」，容易被当成实时采到的价。
现在这类价格在条目上带 `est=True`，渲染时加「（估算）」，行情价照旧不带标记。

背景二：`plan_empty_reason()` 在「方案存在但所有 total 都算不出（缺价）」时仍返回
「当前没有需要升级的部件」，把缺价说成了配置均衡。
"""
import copy
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "scripts"), os.path.dirname(os.path.abspath(__file__))):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pytest                                  # noqa: E402
import tkinter as tk                           # noqa: E402

import app as A                                # noqa: E402
import build_report as B                       # noqa: E402
import gui_harness as GH                       # noqa: E402
import support                                 # noqa: E402


# ---------------------------------------------------------------- 引擎侧标记
def test_db_item_hit_is_not_estimate():
    prices = {"categories": [{"name": "CPU", "items": [
        {"name": "i5-14400F 散片", "cur": 999, "link": "#"}]}]}
    it = B._db_item(prices, "CPU", "i5-14400F 散片", 899)
    assert it["est"] is False and it["price"] == 999


def test_db_item_fallback_is_estimate():
    prices = {"categories": [{"name": "CPU", "items": [
        {"name": "i5-14400F 散片", "cur": 999, "link": "#"}]}]}
    it = B._db_item(prices, "CPU", "i5-14600KF 盒装", 1302)
    assert it["est"] is True and it["price"] == 1302
    assert B._db_item({"categories": []}, "显卡", "RTX 5070 Ti 16G", 8899)["est"] is True


def test_ref_item_always_estimate():
    it = B._ref_item("主板", "B760M D4 主板(参考价)")
    assert it["est"] is True and it["price"] == B.SUPPORT_REF_PRICE["B760M D4 主板(参考价)"]


def test_recommended_systems_mark_ref_items():
    systems = B.build_recommended_systems(support.load_prices())
    items = [it for s in systems for it in s["items"]]
    assert items
    ref = [it for it in items if "参考价" in it["model"]]
    assert ref and all(it["est"] is True for it in ref)
    # 行情里有的型号仍按行情价，不打估算
    assert any(it["est"] is False for it in items)


def test_recommended_systems_all_fallback_when_prices_empty():
    systems = B.build_recommended_systems({"categories": [{"name": "显卡", "items": []}]})
    assert systems
    # 无行情时所有条目都来自内置回退值
    for s in systems:
        for it in s["items"]:
            assert it["est"] is True


def test_upgrade_plan_cooler_items_are_estimate():
    per = copy.deepcopy(support.base_periphs())
    for p in per:
        if "散热" in p.get("part", ""):
            p["tdp"] = 90                      # 解热不足，触发更换散热器方案
    prices = support.load_prices()
    plans = B.gen_upgrade_plan(support.CONFIGS["A"]["cfg"], prices,
                              B.get_max_psu_watt(per), periphs=per)
    coolers = [it for p in plans for it in p["items"] if it["part"] == "散热器"]
    if coolers:
        assert all(it["est"] is True for it in coolers)


# ---------------------------------------------------------------- 报告渲染
def test_report_marks_estimate_prices():
    cfg = support.CONFIGS["A"]["cfg"]
    per = support.base_periphs()
    html = B.generate_html(cfg, support.load_prices(), per)

    assert "¥550（估算）" in html            # B760M 参考价
    assert "价格(估算)" in html              # 散热器表头
    assert "（估算）" in html


# ---------------------------------------------------------------- 空方案原因
def _prices():
    return support.load_prices()


def test_empty_reason_all_totals_missing(monkeypatch):
    """方案存在但全部缺价：不能再报「没有需要升级的部件」。"""
    monkeypatch.setattr(B, "gen_upgrade_plan",
                        lambda *a, **k: [{"title": "方案X", "items": [], "total": None}])
    reason = B.plan_empty_reason(support.CONFIGS["A"]["cfg"], _prices(), 850)
    assert "缺少行情价格" in reason
    assert "没有需要升级的部件" not in reason


def test_empty_reason_truly_no_plan(monkeypatch):
    monkeypatch.setattr(B, "gen_upgrade_plan", lambda *a, **k: [])
    reason = B.plan_empty_reason(support.CONFIGS["A"]["cfg"], _prices(), 850)
    assert "没有需要升级的部件" in reason


def test_empty_reason_budget_too_low(monkeypatch):
    monkeypatch.setattr(B, "gen_upgrade_plan", lambda *a, **k: [
        {"title": "方案A", "items": [], "total": 3000}])
    reason = B.plan_empty_reason(support.CONFIGS["A"]["cfg"], _prices(), 850, budget="2000")
    assert "预算「2000」" in reason and "¥3,000" in reason


# ---------------------------------------------------------------- GUI 渲染
def _grid_rows(widget, acc):
    for child in widget.winfo_children():
        if isinstance(child, tk.Frame):
            rows = {}
            for sub in child.winfo_children():
                try:
                    info = sub.grid_info()
                except Exception:
                    continue
                if info:
                    rows.setdefault(int(info["row"]), []).append((int(info["column"]), sub))
            for _r, cells in rows.items():
                cells.sort(key=lambda x: x[0])
                if len(cells) >= 3 and all(isinstance(c[1], tk.Label) for c in cells[:3]):
                    acc.append(tuple(c[1].cget("text") for c in cells))
        _grid_rows(child, acc)
    return acc


def test_gui_marks_estimate_and_copy(tmp_path, monkeypatch):
    gpu_cur = support.price_of("RTX 5060 8G")      # 期望值取自行情库，不硬编码
    total = 254 + gpu_cur
    crafted = [{"title": "方案X", "note": "n", "total": total,
                "budget": f"≈{total:,}元",
                "items": [
                    {"part": "散热器", "model": "乔思伯 HX6280", "price": 254,
                     "link": "#", "est": True},
                    {"part": "显卡", "model": "RTX 5060 8G", "price": gpu_cur,
                     "link": "#", "est": False},
                ]}]
    monkeypatch.setattr(B, "gen_upgrade_plan", lambda *a, **k: crafted)
    with GH.Gui(tmp_path, cfg=support.CONFIGS["A"]["cfg"],
                periphs=support.base_periphs()) as g:
        g.app.cfg = support.CONFIGS["A"]["cfg"]
        g.app.prices = support.load_prices()
        g.app.show_page("plan")
        g.root.update()

        rows = _grid_rows(g.app.plan_host, [])
        exact = {(r[0], r[1]): r[2] for r in rows}
        assert exact[("散热器", "乔思伯 HX6280")] == "¥254（估算）"
        assert exact[("显卡", "RTX 5060 8G")] == f"¥{gpu_cur:,}"

        g.app.copy_shopping_list()
        g.root.update()
        txt = g.root.clipboard_get()
        assert "散热器: 乔思伯 HX6280  ¥254（估算）" in txt
        assert f"显卡: RTX 5060 8G  ¥{gpu_cur}\n" in txt