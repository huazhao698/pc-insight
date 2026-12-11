# -*- coding: utf-8 -*-
"""DEV-270-004A-1：GUI「行情」页签缺价显示专项测试。

背景：`app._update_prices_tab` 旧实现用 ``f"¥{it.get('cur', 0):,}"``，缺价条目会显示
``¥0``；报告页在 DEV-270-004A 已改成 ``—``，两处口径不一致。本轮让行情页复用
``report.model.price_num`` 的判定：无可靠价格显示 ``—``，有效正数原样显示。

数据契约：``data/prices.json`` 的 cur 全为正整数，采集链路只接受 50–200000，
0 / 负数 / NaN / Inf / 布尔 / 空串 / 非数字都不是价格。

隔离：Gui 夹具把 APP_DATA_DIR、临时目录、浏览器、弹窗全部指向 tmp_path，
本文件不写 data/ 与真实用户目录。
"""
import hashlib
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "scripts"), os.path.dirname(os.path.abspath(__file__))):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import app as A          # noqa: E402
import gui_harness as GH  # noqa: E402
import support            # noqa: E402

BASE = {"trend": "—", "status": "在售", "source": "内置", "link": "#"}


def item(name, **kw):
    d = {"name": name}
    d.update(BASE)
    d.update(kw)
    return d


def make_prices(items, cat="显卡"):
    return {"meta": {"updated": "2026-12-11"}, "categories": [{"name": cat, "items": items}]}


def tree_rows(g):
    tree = g.app.tree_prices
    return [tuple(tree.item(i, "values")) for i in tree.get_children()]


def real_history_path():
    return os.path.join(os.environ.get("APPDATA", ""), "pc_config_helper", "price_history.jsonl")


def sha_of(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


# ---------------------------------------------------------------- 单元格函数
@pytest.mark.parametrize("value,expected", [
    (None, "—"),
    ("", "—"),
    ("约两千", "—"),
    ("2500", "—"),          # 字符串不猜数字，避免把脏数据当价格
    (0, "—"),
    (-5, "—"),
    (float("nan"), "—"),
    (float("inf"), "—"),
    (float("-inf"), "—"),
    (True, "—"),
    (False, "—"),
    ([], "—"),
    (2500, "¥2,500"),
    (2500.5, "¥2,500.5"),
    (50, "¥50"),
])
def test_price_cell_rule(value, expected):
    assert A.App._price_cell(value) == expected


def test_price_cell_missing_key_and_zero_not_yen_zero():
    """整行取值路径：缺 cur 键 / cur=0 都不能变成 ¥0。"""
    assert A.App._price_cell({}.get("cur")) == "—"
    assert A.App._price_cell({"cur": 0}.get("cur")) == "—"


# ---------------------------------------------------------------- 真实窗口
def test_prices_tab_mixed_rows_show_dash_and_values(tmp_path):
    items = [
        item("缺键卡"),
        item("None卡", cur=None),
        item("空串卡", cur=""),
        item("文本卡", cur="约两千"),
        item("零元卡", cur=0),
        item("负数卡", cur=-5),
        item("NaN卡", cur=float("nan")),
        item("Inf卡", cur=float("inf")),
        item("布尔卡", cur=True),
        item("正常卡", cur=2500, trend="涨"),
        item("浮点卡", cur=2500.5, trend="跌"),
    ]
    with GH.Gui(tmp_path, cfg=support.CONFIGS["A"]["cfg"], periphs=support.base_periphs()) as g:
        g.app.prices = make_prices(items)
        g.app._update_prices_tab()
        g.root.update()
        rows = tree_rows(g)

        assert len(rows) == 12                      # 1 个分类行 + 11 个条目行
        assert rows[0][0] == "显卡" and rows[0][1:] == ("", "", "", "")

        bad = rows[1:10]                            # 前 9 条都是无可靠价格
        assert [r[2] for r in bad] == ["—"] * 9
        assert not any("¥0" in r[2] for r in bad)

        assert rows[10][2] == "¥2,500"
        assert rows[11][2] == "¥2,500.5"
        # 其他列未受影响
        assert rows[10][1] == "正常卡" and rows[10][3] == "涨"
        assert rows[11][3] == "跌"
        assert rows[10][4] == "内置"


def test_prices_tab_refresh_updates_cell(tmp_path):
    """模拟刷新：cur 补齐后显示金额，再变回缺失时重新显示 —。"""
    with GH.Gui(tmp_path, cfg=support.CONFIGS["A"]["cfg"], periphs=support.base_periphs()) as g:
        g.app.prices = make_prices([item("刷新卡", cur=None)])
        g.app._update_prices_tab()
        g.root.update()
        assert tree_rows(g)[1][2] == "—"

        g.app.prices["categories"][0]["items"][0]["cur"] = 3199
        g.app._update_prices_tab()
        g.root.update()
        assert tree_rows(g)[1][2] == "¥3,199"

        g.app.prices["categories"][0]["items"][0]["cur"] = 0
        g.app._update_prices_tab()
        g.root.update()
        assert tree_rows(g)[1][2] == "—"
        assert g.app.lbl_live.cget("text").startswith("行情：1 类 · 1 项")


def test_prices_tab_order_and_counts_unchanged(tmp_path):
    prices = {"meta": {"updated": "2026-12-11"}, "categories": [
        {"name": "显卡", "items": [item("A卡", cur=1000), item("B卡", cur=None)]},
        {"name": "CPU", "items": [item("C处理器", cur=2000)]},
    ]}
    with GH.Gui(tmp_path, cfg=support.CONFIGS["A"]["cfg"], periphs=support.base_periphs()) as g:
        g.app.prices = prices
        g.app._update_prices_tab()
        g.root.update()
        rows = tree_rows(g)
        assert [r[1] for r in rows if r[1]] == ["A卡", "B卡", "C处理器"]
        assert rows[0][0] == "显卡" and rows[3][0] == "CPU"
        assert g.app.lbl_live.cget("text").startswith("行情：2 类 · 3 项")
        assert g.app.lbl_price_meta.cget("text").startswith("行情基线 2026-12-11")


def test_prices_tab_bad_container_does_not_crash_app(tmp_path):
    """整体数据不是 dict：页面给出提示，窗口继续可用，不抛异常。"""
    with GH.Gui(tmp_path, cfg=support.CONFIGS["A"]["cfg"], periphs=support.base_periphs()) as g:
        g.app.prices = ["不是字典"]
        g.app._update_prices_tab()
        g.root.update()
        assert tree_rows(g) == []
        assert "行情数据缺失或格式异常" in g.app.lbl_price_meta.cget("text")
        g.app.prices = make_prices([item("恢复卡", cur=888)])
        g.app._update_prices_tab()
        g.root.update()
        assert tree_rows(g)[1][2] == "¥888"


def test_prices_tab_real_data_all_positive(tmp_path):
    """真实行情库原样显示，且不出现 ¥0。"""
    with GH.Gui(tmp_path, cfg=support.CONFIGS["A"]["cfg"], periphs=support.base_periphs()) as g:
        g.app.prices = support.load_prices()
        g.app._update_prices_tab()
        g.root.update()
        rows = tree_rows(g)
        cells = [r[2] for r in rows if r[1]]
        assert cells and all(c.startswith("¥") and c != "¥0" for c in cells)
        assert "¥0" not in "".join(cells)


def test_price_history_untouched_and_sandboxed(tmp_path):
    src = real_history_path()
    before = sha_of(src) if os.path.exists(src) else None
    with GH.Gui(tmp_path, cfg=support.CONFIGS["A"]["cfg"], periphs=support.base_periphs()) as g:
        g.app.prices = make_prices([item("隔离卡", cur=None)])
        g.app._update_prices_tab()
        g.root.update()
        assert g.real_user_data_untouched()
        assert tree_rows(g)[1][2] == "—"
    after = sha_of(src) if os.path.exists(src) else None
    assert before == after