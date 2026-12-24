# -*- coding: utf-8 -*-
"""DEV-270-004A-2：GUI「升级方案」页与购物清单复制的缺价显示专项测试。

背景：`_plan_card` 用 ``pr = it.get("price", "")`` + ``int(str(pr)...)`` 回退
``f"¥{pr}"``，方案引用的型号不在行情库时 price 为 ``None``，界面显示 ``¥None``；
`copy_shopping_list` 直接取 ``it['price']``，缺键会 KeyError、缺值会复制 ``¥None``。

数据契约：方案条目 price 来自 ``build_report``——行情库 cur（正整数）或内置参考价
常量（正整数），单位元、含义为「该配件参考购买成本（估算）」；型号不在行情库时为
``None``，不是 0，也不代表免费。判定复用 ``report.model.price_num()``。

隔离：Gui 夹具把 APP_DATA_DIR、临时目录、浏览器、弹窗全部指向 tmp_path。
"""
import copy
import hashlib
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "scripts"), os.path.dirname(os.path.abspath(__file__))):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import app as A          # noqa: E402
import build_report as B  # noqa: E402
import gui_harness as GH  # noqa: E402
import support            # noqa: E402

import tkinter as tk      # noqa: E402


def prices_without(names):
    p = copy.deepcopy(support.load_prices())
    for cat in p["categories"]:
        cat["items"] = [i for i in cat["items"] if i.get("name") not in names]
    return p


def grid_rows(widget, acc):
    """收集所有「一行 4 格」的部件/型号/价格/比价行，返回 (part, model, price, link)。"""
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
        grid_rows(child, acc)
    return acc


def texts_of(widget, acc):
    if isinstance(widget, tk.Label):
        acc.append(str(widget.cget("text")))
    for child in widget.winfo_children():
        texts_of(child, acc)
    return acc


def plan_titles(g):
    """方案卡标题：每张卡内第一个含 ≥2 个 Label 的子 Frame（head）里第一个 Label。"""
    out = []
    for card in g.app.plan_host.winfo_children():
        found = []

        def walk(w):
            for c in w.winfo_children():
                if not isinstance(c, tk.Frame):
                    walk(c) if c.winfo_children() else None
                    continue
                labs = [x for x in c.winfo_children() if isinstance(x, tk.Label)]
                if len(labs) >= 2:
                    found.append(labs[0].cget("text"))
                    return
                walk(c)

        walk(card)
        out.extend(found)
    return out


def clipboard(g):
    try:
        return g.root.clipboard_get()
    except Exception:
        return ""


def history_path():
    return os.path.join(os.environ.get("APPDATA", ""), "pc_config_helper", "price_history.jsonl")


def sha_of(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


# ---------------------------------------------------------------- 单元格规则
@pytest.mark.parametrize("value", [None, "", "2500", "约三千", 0, -5, 0.0,
                                   float("nan"), float("inf"), float("-inf"), True, False])
def test_card_price_text_missing(value):
    assert A.App._plan_price_text(value) == "—"


@pytest.mark.parametrize("value,grouped,expected", [
    (2500, True, "¥2,500"),
    (3099, True, "¥3,099"),
    (50, True, "¥50"),
    (2500.0, True, "¥2500.0"),      # 沿用旧写的原样输出，不改浮点显示
    (2500.5, True, "¥2500.5"),
    (2500.5, False, "¥2500.5"),
    (3099, False, "¥3099"),         # 复制沿用原文，不加千分位
    (0, False, "—"),
])
def test_card_price_text_valid(value, grouped, expected):
    assert A.App._plan_price_text(value, grouped=grouped) == expected


def test_card_price_text_missing_key():
    assert A.App._plan_price_text({}.get("price")) == "—"


def test_card_price_text_matches_legacy_for_ints():
    """有效整数：新实现与旧公式逐字一致，避免无关展示变化。"""
    for v in (1, 50, 999, 2500, 3099, 12345):
        legacy = f"¥{int(str(v).replace(',', '').replace('¥', '')):,}"
        assert A.App._plan_price_text(v) == legacy
        assert A.App._plan_price_text(v, grouped=False) == f"¥{v}"


def test_real_plan_items_all_priced():
    """真实行情库下，方案与推荐条目全部是正整数价格，展示不应出现 —。"""
    per = support.base_periphs()
    prices = support.load_prices()
    psu = B.get_max_psu_watt(per)
    plans = B.gen_upgrade_plan(support.CONFIGS["A"]["cfg"], prices, psu, periphs=per)
    plans += B.build_recommended_systems(prices)
    assert plans
    for p in plans:
        for it in p["items"]:
            assert isinstance(it.get("price"), int) and it["price"] > 0
            assert A.App._plan_price_text(it["price"]).startswith("¥")


def test_plan_item_price_is_none_only_when_model_missing():
    """契约确认：方案引用型号不在行情库时 price 才是 None（不是 0）。"""
    per = support.base_periphs()
    psu = B.get_max_psu_watt(per)
    plans = B.gen_upgrade_plan(support.CONFIGS["A"]["cfg"], prices_without({"RTX 5060 Ti 8G"}),
                               psu, periphs=per)
    miss = [it for p in plans for it in p["items"] if it.get("price") is None]
    assert miss and all(m["model"] == "RTX 5060 Ti 8G" for m in miss)


# ---------------------------------------------------------------- 真实窗口
def test_plan_page_renders_real_data(tmp_path):
    with GH.Gui(tmp_path, cfg=support.CONFIGS["A"]["cfg"], periphs=support.base_periphs()) as g:
        g.app.cfg = support.CONFIGS["A"]["cfg"]
        g.app.prices = support.load_prices()
        g.app.show_page("plan")
        g.root.update()

        all_texts = texts_of(g.app.plan_host, [])
        assert "¥None" not in all_texts
        assert "¥" not in all_texts                       # 空价格不得只剩一个 ¥
        for t in all_texts:
            assert not t.startswith("¥—")
        rows = grid_rows(g.app.plan_host, [])
        assert rows and all(r[2].startswith("¥") for r in rows)
        assert any("," in r[2] for r in rows)             # 千分位仍在

        # 方案顺序与引擎输出一致
        per = support.base_periphs()
        psu = B.get_max_psu_watt(per)
        expect = [p["title"] for p in
                  B.gen_upgrade_plan(g.app.cfg, g.app.prices, psu, periphs=per)]
        expect += [r["title"] for r in B.build_recommended_systems(g.app.prices)]
        assert plan_titles(g)[:len(expect)] == expect


def test_plan_page_missing_price_shows_dash(tmp_path):
    with GH.Gui(tmp_path, cfg=support.CONFIGS["A"]["cfg"], periphs=support.base_periphs()) as g:
        g.app.cfg = support.CONFIGS["A"]["cfg"]
        g.app.prices = prices_without({"RTX 5060 Ti 8G"})
        g.app.show_page("plan")
        g.root.update()

        rows = grid_rows(g.app.plan_host, [])
        victim = [r for r in rows if r[1] == "RTX 5060 Ti 8G"]
        assert victim and victim[0][2] == "—"
        assert "¥None" not in texts_of(g.app.plan_host, [])
        # 同卡其他行与推荐配置仍正常显示金额
        assert any(r[2].startswith("¥") and "," in r[2] for r in rows)


def test_plan_page_refresh_keeps_dash(tmp_path):
    with GH.Gui(tmp_path, cfg=support.CONFIGS["A"]["cfg"], periphs=support.base_periphs()) as g:
        g.app.cfg = support.CONFIGS["A"]["cfg"]
        g.app.prices = prices_without({"RTX 5060 Ti 8G"})
        g.app.show_page("plan")
        g.root.update()
        first = [r for r in grid_rows(g.app.plan_host, []) if r[1] == "RTX 5060 Ti 8G"][0][2]

        g.app.show_page("overview")
        g.app.show_page("plan")                            # 再次进入 = 重绘
        g.root.update()
        second = [r for r in grid_rows(g.app.plan_host, []) if r[1] == "RTX 5060 Ti 8G"][0][2]

        assert first == second == "—"
        assert "¥None" not in texts_of(g.app.plan_host, [])

        # 补回行情后同一条目恢复金额
        g.app.prices = support.load_prices()
        g.app.show_page("plan")
        g.root.update()
        back = [r for r in grid_rows(g.app.plan_host, []) if r[1] == "RTX 5060 Ti 8G"]
        cur = support.price_of("RTX 5060 Ti 8G")
        assert back and back[0][2] == f"¥{cur:,}"


def test_copy_shopping_list_valid_format_unchanged(tmp_path):
    with GH.Gui(tmp_path, cfg=support.CONFIGS["A"]["cfg"], periphs=support.base_periphs()) as g:
        g.app.cfg = support.CONFIGS["A"]["cfg"]
        g.app.prices = support.load_prices()
        g.app.copy_shopping_list()
        g.root.update()
        txt = clipboard(g)

        plan = B.gen_upgrade_plan(g.app.cfg, g.app.prices, B.get_max_psu_watt(g.app.periphs),
                                  budget=g.app.budget_var.get(), usage=g.app.usage_var.get(),
                                  periphs=g.app.periphs)
        best = plan[0]
        assert txt.startswith(f"【升级购物清单 · {best['title']}】")
        assert f"预算：{best['budget']}" in txt
        for it in best["items"]:
            assert f"  {it['part']}: {it['model']}  ¥{it['price']}" in txt   # 无千分位，原文照旧
        assert "注：价格为参考价，实际以电商页面为准。" in txt
        assert "¥None" not in txt


def test_copy_shopping_list_missing_price_no_error(tmp_path):
    with GH.Gui(tmp_path, cfg=support.CONFIGS["A"]["cfg"], periphs=support.base_periphs()) as g:
        g.app.cfg = support.CONFIGS["A"]["cfg"]
        g.app.prices = prices_without({"RTX 5060 Ti 8G"})
        g.app.copy_shopping_list()
        g.root.update()
        txt = clipboard(g)

        assert "¥None" not in txt
        assert "RTX 5060 Ti 8G  —" in txt
        assert "显卡: " in txt and "【升级购物清单 · " in txt
        assert g.status().startswith("购物清单已复制")
        assert not [c for c in g.box.calls if c[0] == "showerror"]


def test_copy_shopping_list_price_key_absent_no_keyerror(tmp_path, monkeypatch):
    """price 键整个缺失时不得抛 KeyError（旧实现 it['price'] 会炸成「复制失败」）。"""
    crafted = [{"title": "方案X", "budget": "价格待补",
                "items": [{"part": "显卡", "model": "M1", "link": "#"},
                          {"part": "内存", "model": "M2", "price": None, "link": "#"},
                          {"part": "固态硬盘", "model": "M3", "price": 399, "link": "#"}]}]
    monkeypatch.setattr(B, "gen_upgrade_plan", lambda *a, **k: crafted)
    with GH.Gui(tmp_path, cfg=support.CONFIGS["A"]["cfg"], periphs=support.base_periphs()) as g:
        g.app.cfg = support.CONFIGS["A"]["cfg"]
        g.app.copy_shopping_list()
        g.root.update()
        txt = clipboard(g)

        assert "显卡: M1  —" in txt
        assert "内存: M2  —" in txt
        assert "固态硬盘: M3  ¥399" in txt
        assert "¥None" not in txt
        assert g.status().startswith("购物清单已复制")


def test_plan_page_and_copy_leave_user_data_alone(tmp_path):
    src = history_path()
    before = sha_of(src) if os.path.exists(src) else None
    with GH.Gui(tmp_path, cfg=support.CONFIGS["A"]["cfg"], periphs=support.base_periphs()) as g:
        g.app.cfg = support.CONFIGS["A"]["cfg"]
        g.app.prices = prices_without({"RTX 5060 Ti 8G"})
        g.app.show_page("plan")
        g.app.copy_shopping_list()
        g.root.update()
        assert g.real_user_data_untouched()
        assert "¥None" not in texts_of(g.app.plan_host, [])
    after = sha_of(src) if os.path.exists(src) else None
    assert before == after


def test_other_pages_still_fine_after_plan_fix(tmp_path):
    with GH.Gui(tmp_path, cfg=support.CONFIGS["A"]["cfg"], periphs=support.base_periphs()) as g:
        g.app.cfg = support.CONFIGS["A"]["cfg"]
        g.app.prices = prices_without({"RTX 5060 Ti 8G"})
        g.app.show_page("plan")
        g.root.update()
        g.app.show_page("prices")
        g.root.update()
        cells = [g.app.tree_prices.item(i, "values")[2]
                 for i in g.app.tree_prices.get_children()
                 if g.app.tree_prices.item(i, "values")[1]]
        assert cells and all(c.startswith("¥") for c in cells)
        assert "¥0" not in "".join(cells)
        g.app.show_page("overview")
        g.root.update()
        assert g.app.current == "overview"