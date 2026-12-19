# -*- coding: utf-8 -*-
"""行情口径：三档报价解析 + 取价优先级 + 报告展示。

背景：原实现把「经销商最低挂单价」当市价，系统性低于零售价（5070 Ti 取到 7,054，
而页面参考报价 8,499）。本组测试锁住：电商挂价优先、其次参考报价、经销商价永不进 cur。
全部离线，用内联 HTML 与构造数据，不联网、不写项目数据文件。
"""

import os
import sys

import pytest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))
sys.path.insert(0, os.path.join(BASE, "scripts", "report"))

import fetch_live  # noqa: E402
import sections_price  # noqa: E402


PAGE_GRAPHIC = """
<div class="price-box">
  <b class="price-type">8499</b>
  参考报价： &yen;8499
  商家报价： &yen;6714-7225 （共 14 家经销商）
  在售电商： 京东 &yen;8299 &yen;8299 去逛逛
</div>
"""

PAGE_DEALER_ONLY = """
<div class="price-box">参考报价： &yen;8499
商家报价： &yen;6714-7225 （共 14 家经销商）</div>
"""

PAGE_NO_REF = """
<div>参考报价： 暂无报价 商家报价： &yen;540-1115 （共 13 家经销商）</div>
"""


def test_extract_quotes_splits_three_bases():
    q = fetch_live.extract_quotes(PAGE_GRAPHIC)
    assert q["ref"] == 8499
    assert q["dealer"] == [6714, 7225, 14]
    assert q["retail"] == [["京东", 8299]]


def test_extract_quotes_dealer_only_has_no_retail():
    q = fetch_live.extract_quotes(PAGE_DEALER_ONLY)
    assert q["dealer"] == [6714, 7225, 14]
    assert q["retail"] == []


def test_extract_quotes_missing_ref():
    q = fetch_live.extract_quotes(PAGE_NO_REF)
    assert q["ref"] is None
    assert q["dealer"] == [540, 1115, 13]


def test_pick_price_prefers_retail_listing():
    q = fetch_live.extract_quotes(PAGE_GRAPHIC)
    assert fetch_live.pick_price(q) == (8299, "电商挂价", "京东")


def test_pick_price_falls_back_to_reference():
    q = fetch_live.extract_quotes(PAGE_DEALER_ONLY)
    assert fetch_live.pick_price(q) == (8499, "ZOL参考报价", "ZOL参考报价")


def test_pick_price_never_uses_dealer_lowest():
    """经销商挂单（「共 N 家经销商」区间里的最低价）不能当市价。"""
    q = fetch_live.extract_quotes(PAGE_NO_REF)          # 无参考报价、无电商挂价
    assert fetch_live.pick_price(q) is None
    # 内联商家价只有渠道名时同样返回 None
    assert fetch_live.pick_price({"ref": None, "retail": []},
                                 [("鼎好装机总店(北京总店)", 7054)]) is None


def test_pick_price_takes_inline_ecommerce_as_retail():
    q = {"ref": 4499, "retail": []}
    assert fetch_live.pick_price(q, [("京东", 3649)]) == (3649, "电商挂价", "京东")


def test_pick_price_picks_lowest_retail():
    q = {"ref": 9999, "retail": [["京东", 8299], ["天猫", 7999]]}
    assert fetch_live.pick_price(q) == (7999, "电商挂价", "天猫")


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
            "is_live": True, "plat": "京东", "src_raw": "京东",
            "basis_txt": "电商挂价", "dealer_txt": "",
            "nature_label": "性质未标注", "nature_tone": "muted",
            "bridge_text": ""}
    base.update(kw)
    return base


def test_report_shows_price_basis_and_dealer_range():
    html = sections_price.render(_Model(_item(dealer_txt="6,714–7,225（14 家）")))
    assert "电商挂价" in html
    assert "经销商 6,714–7,225（14 家）" in html


def test_report_baseline_still_says_builtin():
    html = sections_price.render(_Model(_item(is_live=False, plat="", src_raw="京东·金百达",
                                              basis_txt="", dealer_txt="")))
    assert "内置基线" in html
    assert "经销商" not in html
