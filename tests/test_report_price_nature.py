# -*- coding: utf-8 -*-
"""DEV-270-004B：报告行情卡「价格性质」标签专项测试。

背景：DEV-270-004B 阶段 A 实测确认，报告价格（data/prices.json）与天梯价格
（data/tier_prices.json）没有任何可验证的共同主键，24 条报告条目里能安全关联的是 0 条；
报告条目也没有 price_type 之类的结构化性质字段。因此本轮只做「自证式」展示：

- 条目自带合法 price_type / verification_status / price_scope 时才显示性质标签；
- 字段缺失、unknown、枚举非法、粒度不可判定 → 一律「性质未标注」；
- 不按平台名（淘宝/京东/ZOL）、来源文字、价格数值或名称相似度推断性质；
- pending → 待核实；family → 明确写「同族/系列最低」，不冒充 SKU 报价；
- 缺价仍然显示 —，不挂性质标签。

原则：只用 tests/support.py 的固定数据与内存构造数据，不写 data/ 下任何文件。
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import build_report as B                       # noqa: E402
import support                                 # noqa: E402
from report.model import ReportModel, nature_of  # noqa: E402

PRICES = support.load_prices()
BASE = {"trend": "—", "status": "在售", "source": "内置", "link": "#"}


def item(name, **kw):
    d = {"name": name}
    d.update(BASE)
    d.update(kw)
    return d


def cfg_a():
    return support.CONFIGS["A"]["cfg"], support.base_periphs()


def build(cfg, prices, periphs):
    rows = B.evaluate(cfg, periphs) if cfg else B.evaluate({}, periphs)
    bn = B.detect_bottleneck(rows)
    psu = B.get_max_psu_watt(periphs)
    plan = B.gen_upgrade_plan(cfg, prices, psu, periphs=periphs)
    return B.build_html(cfg, prices, rows, bn, plan, psu, periphs)


def price_html(items):
    prices = {"meta": {}, "categories": [{"name": "显卡", "items": items}]}
    return build(cfg_a()[0], prices, cfg_a()[1])


def rows_of(html):
    """行情速览全部数据行（多张分类卡合计），每行 9 个单元格。"""
    sec = html.split("硬件行情速览", 1)[1].split('<div class="banner">', 1)[0]
    out = []
    for tr in re.findall(r"<tr>(.*?)</tr>", sec, re.S):
        cells = [re.sub(r"<[^>]+>", "", c).strip()
                 for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if cells:
            out.append(cells)
    return out


def only_row(items):
    rows = rows_of(price_html(items))
    assert len(rows) == 1
    return rows[0]


def model_of(items):
    cfg, per = cfg_a()
    prices = {"meta": {}, "categories": [{"name": "显卡", "items": items}]}
    rows = B.evaluate(cfg, per)
    return ReportModel(cfg, prices, rows, B.detect_bottleneck(rows),
                       B.gen_upgrade_plan(cfg, prices, B.get_max_psu_watt(per), periphs=per),
                       B.get_max_psu_watt(per), per, "不设限", "纯游戏", B._report_services())


# ---------------------------------------------------------------- 无字段 → 未标注
def test_no_structured_fields_is_unlabeled():
    row = only_row([item("无字段卡", cur=2500, low=2400, high=3000)])
    assert row[7] == "内置内置基线性质未标注"
    assert row[1] == "¥2,500"


def test_nature_of_defaults_to_untrusted():
    info = nature_of({})
    assert info["nature_label"] == "性质未标注"
    assert info["trusted"] is False and info["tone"] == "muted"


def test_platform_name_and_source_text_never_infer_nature():
    """来源写「京东」「ZOL 实时」也不等于店铺挂牌价/媒体参考价。"""
    html = price_html([item("京东卡", cur=2500, source="京东·某旗舰店"),
                       item("ZOL卡", cur=2600, source="中关村在线 ZOL", live_fetched_at="2026-12-01 10:00")])
    rows = rows_of(html)
    assert rows[0][7].endswith("性质未标注")
    assert rows[1][7].endswith("性质未标注")


# ---------------------------------------------------------------- 合法枚举 → 具体标签
def test_media_reference_label():
    row = only_row([item("媒体卡", cur=2500, price_type="media_reference",
                         verification_status="confirmed", price_scope="sku")])
    assert row[7].endswith("媒体参考价")


def test_retail_listing_label():
    row = only_row([item("挂牌卡", cur=2500, price_type="retail_listing",
                         verification_status="confirmed", price_scope="sku")])
    assert row[7].endswith("店铺挂牌价")


def test_retail_actual_label():
    row = only_row([item("成交卡", cur=2500, price_type="retail_actual",
                         verification_status="confirmed", price_scope="sku")])
    assert row[7].endswith("成交记录价")


def test_launch_scope_is_stated():
    row = only_row([item("首发卡", cur=2500, price_type="retail_listing",
                         verification_status="confirmed", price_scope="launch")])
    assert row[7].endswith("店铺挂牌价（首发价）")


# ---------------------------------------------------------------- pending / family
def test_pending_shows_pending_not_confirmed_nature():
    row = only_row([item("待核卡", cur=2500, price_type="media_reference",
                         verification_status="pending", price_scope="sku")])
    assert row[7].endswith("待核实")
    assert "媒体参考价" not in row[7]


def test_family_scope_never_pretends_to_be_sku():
    row = only_row([item("族价卡", cur=2500, price_type="media_reference",
                         verification_status="confirmed", price_scope="family")])
    assert row[7].endswith("媒体参考价（同族/系列最低）")
    info = nature_of({"price_type": "media_reference",
                      "verification_status": "confirmed", "price_scope": "family"})
    assert info["scope_text"] == "同族/系列最低"


def test_pending_with_retail_listing_stays_pending():
    """R1：pending 不得因为 price_type 合法就显示成「店铺挂牌价」。"""
    row = only_row([item("待核挂牌卡", cur=2500, price_type="retail_listing",
                         verification_status="pending", price_scope="sku")])
    assert row[7].endswith("待核实")
    assert "店铺挂牌价" not in row[7]


def test_downgraded_is_not_a_confirmed_nature():
    """R1：downgraded 显示「来源已降级／性质未确认」，不再挂已确认性质。"""
    for ptype in ("retail_listing", "media_reference", "retail_actual"):
        row = only_row([item("降级卡", cur=2500, price_type=ptype,
                             verification_status="downgraded", price_scope="sku")])
        assert row[7].endswith("来源已降级／性质未确认"), ptype
        for token in ("店铺挂牌价", "媒体参考价", "成交记录价"):
            assert token not in row[7], (ptype, token)


def test_missing_status_is_unlabeled_even_with_valid_price_type():
    """R1：状态是门禁字段，缺状态就不能给已确认性质。"""
    info = nature_of({"price_type": "media_reference", "price_scope": "sku"})
    assert info["nature_label"] == "性质未标注" and info["trusted"] is False
    row = only_row([item("缺状态卡", cur=2500, price_type="media_reference", price_scope="sku")])
    assert row[7].endswith("性质未标注")


def test_status_type_errors_are_unlabeled():
    for bad in (None, "", 123, True, ["confirmed"], {"status": "confirmed"}):
        info = nature_of({"price_type": "media_reference", "verification_status": bad})
        assert info["nature_label"] == "性质未标注", bad
        assert info["trusted"] is False


def test_scope_cannot_bypass_status_gate():
    """family / launch / sku 都不能把未确认或已降级变成已确认。"""
    for scope in ("sku", "family", "launch"):
        p = nature_of({"price_type": "retail_listing", "verification_status": "pending",
                       "price_scope": scope})
        assert p["nature_label"] == "待核实", scope
        d = nature_of({"price_type": "retail_listing", "verification_status": "downgraded",
                       "price_scope": scope})
        assert d["nature_label"] == "来源已降级／性质未确认", scope


def test_incompatible_type_scope_falls_back_unlabeled():
    """成交记录 + 同族/首发属于语义不兼容：保守显示未标注，不硬拼标签。"""
    for scope in ("family", "launch"):
        info = nature_of({"price_type": "retail_actual", "verification_status": "confirmed",
                          "price_scope": scope})
        assert info["nature_label"] == "性质未标注", scope
    ok = nature_of({"price_type": "retail_actual", "verification_status": "confirmed",
                    "price_scope": "sku"})
    assert ok["nature_label"] == "成交记录价"


# ---------------------------------------------------------------- 非法枚举 → 未标注
def test_invalid_price_type_falls_back_unlabeled():
    for bad in ("media", "媒体价", "unknown", 123, True, None):
        row = only_row([item("坏性质卡", cur=2500, price_type=bad,
                             verification_status="confirmed", price_scope="sku")])
        assert row[7].endswith("性质未标注"), bad


def test_invalid_verification_status_falls_back_unlabeled():
    row = only_row([item("坏状态卡", cur=2500, price_type="media_reference",
                         verification_status="maybe", price_scope="sku")])
    assert row[7].endswith("性质未标注")


def test_invalid_scope_falls_back_unlabeled():
    row = only_row([item("坏口径卡", cur=2500, price_type="media_reference",
                         verification_status="confirmed", price_scope="kit")])
    assert row[7].endswith("性质未标注")


# ---------------------------------------------------------------- 缺价不变
def test_missing_price_keeps_dash_and_no_nature_tag():
    html = price_html([item("缺价卡", price_type="media_reference", verification_status="confirmed")])
    row = rows_of(html)[0]
    assert row[1:4] == ["—", "—", "—"]
    assert row[7] == "内置内置基线"
    assert re.search(r"¥0(?![\d,])", html) is None


# ---------------------------------------------------------------- 与既有格式约束共存
def test_report_still_does_not_use_tier_cell_format():
    """DEV-270-003 的单元格格式「334 元·参考」仍不进报告（既有约束保留）。"""
    html = price_html([item("格式卡", cur=2500, price_type="media_reference",
                            verification_status="confirmed", price_scope="sku")])
    for token in ("元·参考", "元·店铺", "元·成交", "元·待核"):
        assert token not in html, token
    assert "媒体参考价" in html


# ---------------------------------------------------------------- 原价与视图不变
def test_nature_fields_do_not_touch_prices_or_position():
    items = [item("正常卡", cur=2500, low=2400, high=3000,
                  price_type="media_reference", verification_status="confirmed")]
    row = only_row(items)
    assert row[1:4] == ["¥2,500", "¥2,400", "¥3,000"]
    assert row[5] == "现价位置 16%"
    m = model_of(items)
    it = m.price_view()[0]["items"][0]
    assert it["cur"] == 2500 and it["low"] == 2400 and it["high"] == 3000
    assert it["pos"] == 16 and it["nature_label"] == "媒体参考价"


def test_real_prices_unchanged_and_all_unlabeled():
    """真实行情库没有结构化性质字段：全部条目只能是「性质未标注」。"""
    cfg, per = cfg_a()
    html = build(cfg, PRICES, per)
    rows = rows_of(html)
    assert len(rows) == sum(len(c["items"]) for c in PRICES["categories"])
    assert len(rows) >= 100
    for r in rows:
        assert r[7].endswith("性质未标注"), r[0]
    for cat in PRICES["categories"]:
        for it in cat["items"]:
            for k in ("cur", "low", "high"):
                if it.get(k) is None:
                    # 新增条目没有历史样本，low/high 为空、渲染成 —
                    continue
                assert "¥%s" % format(it[k], ",") in html, (it["name"], k)