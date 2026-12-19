# -*- coding: utf-8 -*-
"""第二来源（太平洋电脑网）对照价：解析、匹配规则、合并不改现价、报告显示。"""

import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))
sys.path.insert(0, os.path.join(BASE, "scripts", "report"))

import fetch_cross  # noqa: E402
import sections_price  # noqa: E402

SAMPLE = (
    '<a href="//product.pconline.com.cn/vga/colorful/2578299_price.html" title="七彩虹战斧 GeForce RTX 5070 豪华版 12GB报价">￥4599</a>'
    '<a href="//product.pconline.com.cn/vga/gigabyte/2627739_price.html" title="技嘉AMD RADEON RX 9070 GRE GAMING OC 12G报价">￥4199</a>'
    '<a href="//product.pconline.com.cn/vga/asus/2610999_price.html" title="华硕DUAL GeForce RTX 5060 Ti O16G报价">￥3599</a>'
    '<a href="//product.pconline.com.cn/vga/msi/2641839_price.html" title="微星GeForce RTX 5060 8G SHADOW 2X OC报价">￥2499</a>'
)


def _items():
    return fetch_cross.parse_page(SAMPLE, "显卡")


def test_parse_page_keeps_sku_price_url():
    items = _items()
    assert len(items) == 4
    sku, price, url, cat = items[0]
    assert sku == "七彩虹战斧 GeForce RTX 5070 豪华版 12GB"
    assert price == 4599
    assert url.startswith("https://product.pconline.com.cn/vga/")
    assert cat == "显卡"


def test_match_5070_does_not_take_ti():
    hit = fetch_cross.match(_items(), fetch_cross.RULES["RTX 5070 12G"])
    assert hit and hit["price"] == 4599


def test_match_9070_rejects_gre_variant():
    """RX 9070 与 RX 9070 GRE 是不同芯片，不能被当成同款。"""
    assert fetch_cross.match(_items(), fetch_cross.RULES["RX 9070 16G"]) is None


def test_match_5060_rejects_ti_variant():
    hit = fetch_cross.match(_items(), fetch_cross.RULES["RTX 5060 8G"])
    assert hit and hit["price"] == 2499


def test_match_5060_ti_16g_needs_capacity():
    hit = fetch_cross.match(_items(), fetch_cross.RULES["RTX 5060 Ti 16G"])
    assert hit and hit["price"] == 3599
    assert fetch_cross.match(_items(), fetch_cross.RULES["RTX 5060 Ti 8G"]) is None


def test_rules_only_cover_known_items():
    for name in fetch_cross.RULES:
        assert isinstance(name, str) and name


def _prices():
    return {"categories": [{"name": "显卡", "items": [
        {"name": "RTX 5070 12G", "cur": 5199},
        {"name": "RX 9070 16G", "cur": 5299},
    ]}]}


def test_apply_cross_never_touches_cur():
    import app
    prices = _prices()
    n = app.apply_cross(prices, {"RTX 5070 12G": {"price": 4599, "sku": "七彩虹战斧 RTX 5070 12GB",
                                                  "url": "https://x"}}, "2026-12-19 18:38")
    assert n == 1
    it = prices["categories"][0]["items"][0]
    assert it["cur"] == 5199
    assert it["cross"]["price"] == 4599
    assert "cross" not in prices["categories"][0]["items"][1]


class _Svc:
    esc = staticmethod(lambda s: s)


class _Model:
    def __init__(self, item):
        self.svc = _Svc()
        self._item = item

    def price_view(self):
        return [{"name": "显卡", "items": [self._item]}]


def _item(**kw):
    base = {"name": "RTX 5070 Ti 16G", "status": "4K入门", "cur": 8499,
            "low": 6299, "high": 10010, "trend": "涨", "link": "#",
            "pos": 60, "bar_color": "#ffb45c", "stars": "★★★☆☆",
            "buy_tip": "中位，不急", "star_color": "#ffb45c",
            "is_live": True, "plat": "ZOL", "src_raw": "ZOL",
            "basis_txt": "ZOL参考报价", "dealer_txt": "", "cross_txt": "",
            "nature_label": "性质未标注", "nature_tone": "muted",
            "bridge_text": ""}
    base.update(kw)
    return base


def test_report_shows_cross_line():
    html = sections_price.render(_Model(_item(cross_txt="6,299（七彩虹战斧 RTX 5070 Ti…）")))
    assert "另站对照 ¥6,299" in html


def test_report_without_cross_has_no_line():
    html = sections_price.render(_Model(_item()))
    assert "另站对照" not in html


def test_source_text_does_not_repeat_source_name():
    """口径本身带来源名时，来源列不能拼成「ZOL·ZOL参考报价」。"""
    import app
    assert app.App._price_source_text({"source": "ZOL", "price_basis": "ZOL参考报价"}) == "ZOL参考报价"
    assert app.App._price_source_text({"source": "京东", "price_basis": "电商挂价"}) == "京东·电商挂价"
    txt = app.App._price_source_text({"source": "京东", "price_basis": "电商挂价",
                                      "cross": {"price": 3749}})
    assert txt.endswith("另站 ¥3,749")