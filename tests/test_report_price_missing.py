# -*- coding: utf-8 -*-
"""DEV-270-004A：报告行情卡缺价显示（— 而不是 ¥0）专项测试。

背景：DEV-270-004 之前，行情条目的 cur/low/high 缺失或非数值时会被统一回退成 0，
行情卡渲染出 ¥0；天梯页对无可靠价格显示 —，两处口径不一致，且 ¥0 容易被误读成
真实价格。DEV-270-004A 改为：无可靠价格一律显示 —，真实正数原样展示。

数据契约（本文件用 test_data_contract_* 锁定）：
``data/prices.json`` 的 cur/low/high 是当前参考价/历史最低/历史最高，全部为正整数；
``fetch_live`` 只接受 50–200000 的整数报价，``app`` 合并实时价要求 cur 为真值，
因此 0 在这套契约里不可能表示一条真实报价。

原则：只用 tests/support.py 的固定数据与内存构造数据，不写 data/prices.json，
不碰用户配置与评测历史。
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import build_report as B                       # noqa: E402
import support                                # noqa: E402
from report.model import ReportModel           # noqa: E402

PRICES = support.load_prices()
BASE = {"trend": "—", "status": "在售", "source": "内置", "link": "#"}


def item(name, **kw):
    d = {"name": name}
    d.update(BASE)
    d.update(kw)
    return d


def build(cfg, prices, periphs):
    rows = B.evaluate(cfg, periphs) if cfg else B.evaluate({}, periphs)
    bn = B.detect_bottleneck(rows)
    psu = B.get_max_psu_watt(periphs)
    plan = B.gen_upgrade_plan(cfg, prices, psu, periphs=periphs)
    return B.build_html(cfg, prices, rows, bn, plan, psu, periphs)


def cfg_a():
    return support.CONFIGS["A"]["cfg"], support.base_periphs()


def price_html(items):
    prices = {"meta": {}, "categories": [{"name": "显卡", "items": items}]}
    return build(cfg_a()[0], prices, cfg_a()[1])


def rows_of(html):
    """行情速览表的数据行，每行 9 个单元格（型号/现价/最低/最高/涨跌/位置/性价比/平台/比价）。"""
    sec = html.split("硬件行情速览", 1)[1]
    body = sec.split("</table>", 1)[0]
    out = []
    for tr in re.findall(r"<tr>(.*?)</tr>", body, re.S):
        cells = [re.sub(r"<[^>]+>", "", c).strip()
                 for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if cells:
            out.append(cells)
    return out


def only_row(items):
    rows = rows_of(price_html(items))
    assert len(rows) == 1
    return rows[0]


def no_yen_zero(html):
    return re.search(r"¥0(?![\d,])", html) is None


# ---------------------------------------------------------------- 数据契约
def test_data_contract_prices_are_positive_numbers():
    """真实行情库里没有 0：cur 必须是正整数；low/high 允许为 null（新增条目没有历史样本）。"""
    n = 0
    for cat in PRICES["categories"]:
        for it in cat["items"]:
            n += 1
            assert isinstance(it["cur"], int) and it["cur"] > 0, (cat["name"], it["name"], "cur")
            for k in ("low", "high"):
                assert it[k] is None or (isinstance(it[k], int) and it[k] > 0), (
                    cat["name"], it["name"], k)
    assert n >= 100


# ---------------------------------------------------------------- 缺价 → —
def test_missing_keys_render_dash():
    row = only_row([item("缺三字段卡")])
    assert row[1:4] == ["—", "—", "—"]
    assert no_yen_zero(price_html([item("缺三字段卡")]))


def test_none_values_render_dash():
    html = price_html([item("None卡", cur=None, low=None, high=None)])
    assert rows_of(html)[0][1:4] == ["—", "—", "—"]
    assert no_yen_zero(html)


def test_empty_string_values_render_dash():
    html = price_html([item("空串卡", cur="", low="", high="")])
    assert rows_of(html)[0][1:4] == ["—", "—", "—"]
    assert no_yen_zero(html)


def test_invalid_text_values_render_dash():
    html = price_html([item("文本卡", cur="约两千", low="—", high="待补")])
    assert rows_of(html)[0][1:4] == ["—", "—", "—"]
    assert no_yen_zero(html)


def test_bool_and_nan_values_render_dash():
    """True 在 Python 里是 int 子类、NaN 是 float，但都不是价格。"""
    html = price_html([item("布尔卡", cur=True, low=True, high=True),
                       item("NaN卡", cur=float("nan"), low=float("nan"), high=float("nan"))])
    rows = rows_of(html)
    assert [r[1:4] for r in rows] == [["—", "—", "—"], ["—", "—", "—"]]
    assert no_yen_zero(html)
    assert "¥nan" not in html and "¥True" not in html


def test_zero_follows_contract_and_renders_dash():
    """0 在现有契约下等价于「无可靠价格」：显示 —，不显示 ¥0。

    若将来确实存在「0 元」这种真实报价，必须先给数据契约加显式标记，
    再改这条断言（有意变更，不做静默兼容）。
    """
    html = price_html([item("零元卡", cur=0, low=0, high=0)])
    assert rows_of(html)[0][1:4] == ["—", "—", "—"]
    assert no_yen_zero(html)


def test_negative_values_render_dash():
    html = price_html([item("负数卡", cur=-5, low=-9, high=-1)])
    assert rows_of(html)[0][1:4] == ["—", "—", "—"]
    assert "¥-5" not in html


# ---------------------------------------------------------------- 有效价格
def test_valid_int_price_kept_verbatim():
    row = only_row([item("正常卡", cur=2500, low=2400, high=3000, trend="涨")])
    assert row[1:4] == ["¥2,500", "¥2,400", "¥3,000"]
    assert row[4] == "涨"


def test_valid_float_price_kept_verbatim():
    row = only_row([item("浮点卡", cur=2500.5, low=2000.5, high=3000.5)])
    assert row[1:4] == ["¥2,500.5", "¥2,000.5", "¥3,000.5"]


def test_partial_range_keeps_cur_and_blanks_low_high():
    """只有现价、没有历史区间：现价照常显示，最低/最高/位置/性价比显示 —。"""
    row = only_row([item("只有现价卡", cur=2500)])
    assert row[1] == "¥2,500"
    assert row[2:4] == ["—", "—"]
    assert row[5] == "—" and row[6] == "—"


def test_position_and_stars_blank_when_price_unknown():
    row = only_row([item("缺价卡")])
    assert row[5] == "—" and row[6] == "—"
    assert "现价位置" not in price_html([item("缺价卡")])


# ---------------------------------------------------------------- 视图层
def test_price_view_flags_missing_price():
    prices = {"meta": {}, "categories": [{"name": "显卡", "items": [
        item("缺价卡"), item("正常卡", cur=2500, low=2400, high=3000)]}]}
    cfg, per = cfg_a()
    rows = B.evaluate(cfg, per)
    m = ReportModel(cfg, prices, rows, B.detect_bottleneck(rows),
                    B.gen_upgrade_plan(cfg, prices, B.get_max_psu_watt(per), periphs=per),
                    B.get_max_psu_watt(per), per, "不设限", "纯游戏", B._report_services())
    missing, valid = m.price_view()[0]["items"]
    assert missing["cur"] is None and missing["low"] is None and missing["high"] is None
    assert missing["pos"] is None and missing["stars"] is None
    assert valid["cur"] == 2500 and valid["pos"] == 16 and valid["stars"] == "★★★★★"


# ---------------------------------------------------------------- 卡片/表格一致
def test_card_table_rows_match_entries():
    items = [item("正常卡", cur=2500, low=2400, high=3000), item("缺价卡")]
    html = price_html(items)
    rows = rows_of(html)
    assert len(rows) == 2
    assert rows[0][0].startswith("正常卡") and rows[1][0].startswith("缺价卡")
    # 同一张卡里两种状态同时存在：有效行三个价格都在，缺价行三个都是 —
    assert rows[0][1:4] == ["¥2,500", "¥2,400", "¥3,000"]
    assert rows[1][1:4] == ["—", "—", "—"]
    sec = html.split("硬件行情速览", 1)[1]
    assert sec.count('<table class="pt">') == 1
    assert "<th>现价</th><th>历史最低</th><th>历史最高</th>" in html


# ---------------------------------------------------------------- 真实数据不变
def test_real_prices_all_rendered_unchanged():
    cfg, per = cfg_a()
    html = build(cfg, PRICES, per)
    for cat in PRICES["categories"]:
        for it in cat["items"]:
            for k in ("cur", "low", "high"):
                if it.get(k) is None:
                    # v2.6.15 起新增条目没有历史样本，low/high 允许为空（渲染成 —）
                    continue
                assert "¥%s" % format(it[k], ",") in html, (it["name"], k)
    assert no_yen_zero(html)


# ---------------------------------------------------------------- 结构与转义
def test_structure_and_escaping_intact():
    html = price_html([item('<b onmouseover="alert(1)">X</b>', cur="<script>",
                            low=0, high=None)])
    assert html.startswith('<!DOCTYPE html>\n<html lang="zh-CN"')
    assert html.rstrip().endswith("</html>")
    assert "&lt;b onmouseover=" in html
    assert "<script>" not in html
    assert '<meta charset="UTF-8">' in html
    assert "硬件行情速览" in html
    assert len(rows_of(html)) == 1


# ---------------------------------------------------------------- 残值估算
def test_resale_ignores_zero_and_missing_price():
    cfg, per = cfg_a()
    prices0 = {"meta": {}, "categories": [{"name": "CPU", "items": [
        {"name": "i5-12400F", "cur": 0, "low": 0, "high": 0}]}]}
    assert B.estimate_resale(cfg, per, prices0) == []
    assert B.estimate_resale(cfg, per, {}) == []


def test_resale_uses_positive_price():
    cfg, per = cfg_a()
    prices = {"meta": {}, "categories": [{"name": "CPU", "items": [
        {"name": "i5-12400F", "cur": 1000, "low": 900, "high": 1200}]}]}
    out = B.estimate_resale(cfg, per, prices)
    assert out and out[0][0] == "CPU(在用)"
    assert "≈550-700元" in out[0][2]