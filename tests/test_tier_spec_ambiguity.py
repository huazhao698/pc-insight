# -*- coding: utf-8 -*-
"""DEV-270-005B：天梯同名多规格的价格归属。

内存品类里同一型号名会对应多个容量 / 频率版本（如“金百达 银爵”有 DDR4 8GB×2、
DDR4 16GB×2、DDR5 32GB×2、DDR5 64GB×2 等六个规格），而价格快照只按型号名采集，
记录里没有规格字段。旧实现把一条价格挂到每个同名行，低端 DDR4 8GB×2 也会显示
高容量套条的价格，看起来像数据错。

现在的口径：price_of() 仍返回按型号名命中的那条记录（记录与数值都不改），
price_for_row() 对同名多规格返回 None，界面显示 —，详情写明原因；
只有唯一规格的型号照常显示价格。
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from tier.data import TierData, detail_lines          # noqa: E402

MEDIA_SRC = {"ZOL 参考价 || 媒体参考价（非实时成交价）": {
    "source_type": "media", "source_name": "ZOL", "store": "",
    "price_type": "media_reference", "price_scope": "sku", "status": "confirmed",
    "note": "媒体参考价"}}


def _write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def build(tmp_path, mem_rows, prices):
    proj = str(tmp_path / "proj")
    _write(os.path.join(proj, "data", "tier_hardware.json"),
           {"updatedAt": "2026-01-01", "cpu": [], "gpu": [], "mbo": [],
            "mem": mem_rows, "psu": [], "cooler": []})
    _write(os.path.join(proj, "data", "tier_prices.json"),
           {"updatedAt": "2026-11-30 03:00", "price": prices})
    _write(os.path.join(proj, "data", "price_sources.json"),
           dict({"_meta": {"version": "test"}}, **MEDIA_SRC))
    _write(os.path.join(proj, "data", "price_aliases.json"),
           {"_meta": {"version": "test"}, "aliases": []})
    _write(os.path.join(proj, "data", "tier_sku_map.json"), {})
    for n in ("results", "definitions", "sources"):
        _write(os.path.join(proj, "data", "tier_bench", n + ".json"), {"results": []})
    _write(os.path.join(proj, "data", "tier_bench", "crosswalk.json"), {"mappings": []})
    return TierData(proj)


def _rec(price=4519):
    return {"price": price, "date": "2026-10-05", "platform": "ZOL 参考价",
            "store": "媒体参考价（非实时成交价）"}


YINJUE = [
    [1, "金百达 银爵", "DDR4", "8GB×2", "DDR4-3600", "CL18", "金百达KingBank", 1, 80],
    [2, "金百达 银爵", "DDR4", "16GB×2", "DDR4-3200", "CL16", "金百达KingBank", 1, 76],
    [3, "金百达 银爵", "DDR5", "64GB×2", "DDR5-6400", "CL32", "金百达KingBank", 1, 78],
]


def test_same_name_multi_spec_hides_price_per_row(tmp_path):
    d = build(tmp_path, YINJUE, {"金百达 银爵": _rec()})
    rows = d.rows("mem")

    assert d.spec_variants("金百达 银爵") == 3
    # 记录本身与数值都还在（本功能不删价、不改价）
    assert d.price_of("金百达 银爵")["price"] == 4519
    # 但任何一行都不能把这条价格认成自己的价
    for r in rows:
        assert d.price_for_row(r) is None
        assert d.price_cell(d.price_for_row(r)) == "—"


def test_detail_explains_why_price_hidden(tmp_path):
    d = build(tmp_path, YINJUE, {"金百达 银爵": _rec()})
    txt = detail_lines(d.rows("mem")[0], d)

    assert "同名多规格" in txt
    assert "3 个规格" in txt
    assert "无法确认归属" in txt
    assert "记录值：4519 元" in txt and "不代表本行规格" in txt
    assert "走势：—" in txt


def test_ambiguous_without_record_has_no_value_line(tmp_path):
    """同名多规格、但价格表里根本没有这条型号：详情不编造记录值。"""
    d = build(tmp_path, YINJUE, {})
    txt = detail_lines(d.rows("mem")[0], d)

    assert "同名多规格" in txt
    assert "记录值" not in txt


def test_unique_spec_keeps_price(tmp_path):
    one = [YINJUE[2]]
    d = build(tmp_path, one, {"金百达 银爵": _rec()})
    r = d.rows("mem")[0]

    assert d.spec_variants("金百达 银爵") == 1
    assert d.price_for_row(r)["price"] == 4519
    assert d.price_cell(d.price_for_row(r)).startswith("4519 元·参考")
    assert "同名多规格" not in detail_lines(r, d)


def test_same_name_same_spec_is_not_ambiguous(tmp_path):
    """同名但规格完全相同的两行（重复行）仍可显示价格。"""
    dup = [YINJUE[2], [4, "金百达 银爵", "DDR5", "64GB×2", "DDR5-6400", "CL32",
                       "金百达KingBank", 1, 70]]
    d = build(tmp_path, dup, {"金百达 银爵": _rec()})
    rows = d.rows("mem")

    assert d.spec_variants("金百达 银爵") == 1
    assert all(d.price_for_row(r)["price"] == 4519 for r in rows)


def test_price_sort_uses_row_attribution(tmp_path):
    """按价格排序时，同名多规格行按“无价”排到最后，不按 4519 参与排序。"""
    d = build(tmp_path, YINJUE, {"金百达 银爵": _rec()})
    rows = d.search("mem", order="price")

    assert len(rows) == 3
    assert all(d.price_for_row(r) is None for r in rows)


def test_other_category_single_spec_unaffected(tmp_path):
    """只影响同名多规格；无关型号（唯一名）照常按名命中。"""
    d = build(tmp_path, [YINJUE[2]], {"金百达 银爵": _rec(),
                                     "海盗船 复仇者 LPX": _rec(260)})
    assert d.price_of("海盗船 复仇者 LPX")["price"] == 260
    assert d.spec_variants("海盗船 复仇者 LPX") == 0
    assert d.price_for_row({"name": "海盗船 复仇者 LPX"})["price"] == 260