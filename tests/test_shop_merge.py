# -*- coding: utf-8 -*-
"""跨站合并 + 报告电商口径：只登录一个站，不能把另一个站的价冲掉。

起因：登录淘宝后只抓淘宝，旧实现用单站结果覆盖 `it["shop"]`，
京东那条价直接从条目里消失，`summarize` 只能拿淘宝价当现价——
即使京东更低。这里锁住按站合并的语义与报告里的呈现。
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "scripts", "report"),
           os.path.join(ROOT, "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import fetch_shop as F        # noqa: E402
import sections_price         # noqa: E402


def _hit(price, site=None, title="某卡", url="https://x/item"):
    return {"price": price, "title": title, "url": url, "shop": "旗舰店", "site": site}


def _snapshot(items, sites, at="2026-12-21 18:00"):
    return {"items": items, "sites": sites, "ok": len(items), "total": 14,
            "ended_at": at, "reason": "", "notes": {}}


def test_merge_keeps_other_site_price():
    old = _snapshot({"RTX 5070 Ti 16G": {"taobao": _hit(8299), "jd": _hit(8399)}},
                    ["taobao", "jd"], at="2026-12-21 17:00")
    new = _snapshot({"RTX 5070 Ti 16G": {"taobao": _hit(8199)}}, ["taobao"], at="2026-12-21 18:00")
    merged = F.merge_shop(old, new, keep_sites=["jd"])
    hits = merged["items"]["RTX 5070 Ti 16G"]
    assert hits["taobao"]["price"] == 8199      # 本轮抓的站以本轮为准
    assert hits["jd"]["price"] == 8399          # 没抓的站保留旧价
    assert merged["sites"] == ["taobao", "jd"]
    assert merged["ended_at"] == "2026-12-21 18:00"
    assert merged["carried"] == 1


def test_merge_drops_site_not_kept():
    old = _snapshot({"RTX 5070 Ti 16G": {"taobao": _hit(8299), "jd": _hit(8399)}}, ["taobao", "jd"])
    new = _snapshot({"RTX 5070 Ti 16G": {"taobao": _hit(8199)}}, ["taobao"])
    merged = F.merge_shop(old, new, keep_sites=[])
    hits = merged["items"]["RTX 5070 Ti 16G"]
    assert "jd" not in hits and merged["sites"] == ["taobao"]


def test_merge_keeps_lower_price_after_second_login():
    """先登淘宝、再登京东：现价必须仍是两站较低那个，不是最后一次抓的。"""
    prices = {"metadata": {}, "categories": [{"name": "显卡", "items": [
        {"name": "RTX 5070 Ti 16G", "cur": 8499, "source": "ZOL参考报价",
         "low": 6299, "high": 10010}]}], "meta": {}}
    old = _snapshot({"RTX 5070 Ti 16G": {"taobao": _hit(8299)}}, ["taobao"])
    new = _snapshot({"RTX 5070 Ti 16G": {"jd": _hit(8399)}}, ["jd"], at="2026-12-21 19:00")
    merged = F.merge_shop(old, new, keep_sites=["taobao"])
    assert F.apply_shop(prices, merged) == 1
    it = prices["categories"][0]["items"][0]
    assert it["cur"] == 8299
    assert it["source"] == "淘宝·实时"
    assert set(it["shop"]) == {"taobao", "jd"}


def test_merge_of_empty_old_is_identity():
    new = _snapshot({"i5-14600KF 盒装": {"jd": _hit(1299)}}, ["jd"])
    merged = F.merge_shop(None, new, keep_sites=["taobao"])
    assert merged["items"] == new["items"]
    assert merged["sites"] == ["jd"] and merged["carried"] == 0


def test_merge_handles_garbage_old():
    new = _snapshot({"i5-14600KF 盒装": {"jd": _hit(1299)}}, ["jd"])
    assert F.merge_shop({"items": "坏数据"}, new)["items"] == new["items"]


# ------------------------------------------------------------------ 报告呈现
class _Svc:
    esc = staticmethod(lambda s: s)


class _Model:
    def __init__(self, item, meta=None):
        self.svc = _Svc()
        self._item = item
        self.meta = meta or {}

    def price_view(self):
        return [{"name": "显卡", "items": [self._item]}]

    def price_shop_note(self):
        from report.model import ReportModel
        return ReportModel.price_shop_note(self)


def _row(**kw):
    base = {"name": "RTX 5070 Ti 16G", "status": "4K入门", "cur": 8299,
            "low": 6299, "high": 10010, "trend": "涨", "link": "#",
            "pos": 60, "bar_color": "#ffb45c", "stars": "★★★☆☆",
            "buy_tip": "中位，不急", "star_color": "#ffb45c",
            "is_live": True, "plat": "淘宝·实时", "src_raw": "淘宝·实时",
            "basis_txt": "电商实时价", "dealer_txt": "", "cross_txt": "",
            "shop_txt": "", "shop_link": "", "shop_sites": [],
            "nature_label": "性质未标注", "nature_tone": "muted",
            "bridge_text": ""}
    base.update(kw)
    return base


def test_report_shows_both_site_prices_with_link():
    html = sections_price.render(_Model(_row(
        shop_txt="淘宝¥8,299 / 京东¥8,399", shop_link="https://x/item",
        shop_sites=["淘宝", "京东"])))
    assert "淘宝¥8,299 / 京东¥8,399" in html
    assert 'href="https://x/item"' in html
    assert "电商实时 <a" in html


def test_report_without_shop_has_no_ecommerce_line():
    html = sections_price.render(_Model(_row()))
    assert "电商实时 <a" not in html
    assert "电商实时 淘宝" not in html


def test_report_note_mentions_priority_and_time():
    note = _Model(_row(), meta={"shop_fetched_at": "2026-12-21 19:00",
                                "shop_sites": ["taobao", "jd"]}).price_shop_note()
    assert "电商实时价 → ZOL 电商挂价 → ZOL 参考报价 → 内置基线" in note
    assert "淘宝、京东" in note and "2026-12-21 19:00" in note


def test_report_note_empty_without_shop_meta():
    assert _Model(_row()).price_shop_note() == ""


def test_report_note_reports_failure_reason():
    note = _Model(_row(), meta={"shop_fetched_at": "2026-12-21 19:00",
                                "shop_sites": ["jd"],
                                "shop_reason": "京东：出现验证页，已停止该站抓取"}).price_shop_note()
    assert "未完成" in note and "验证页" in note
