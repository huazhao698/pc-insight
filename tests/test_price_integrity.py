# -*- coding: utf-8 -*-
"""DEV-270-003：价格匹配与价格数据可信度测试

覆盖四类要求：
1. 严格型号匹配——只认归一化后整串相等，禁止字符串包含，28 条原模糊命中逐条复核；
2. 来源语义——旧字段 (platform, store) 逐对映射到 source_type/source_name/store/price_type，
   映射表覆盖全部 609 条记录，媒体来源不进店铺字段；
3. 展示口径——媒体参考价 / 店铺挂牌价 / 成交记录价 / 待核实 / 无记录 五种文案；
4. 内置快照标识——离线快照、更新时间、在线失败回退文案，不伪造时间。
"""
import json
import os
import random
import sys
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from tier.data import TierData, CATS, detail_lines          # noqa: E402
from tier import pricemeta                                  # noqa: E402


# --------------------------------------------------------------- 夹具
@pytest.fixture(scope="module")
def data():
    # 空的本机目录：不读开发机 %APPDATA% 的电商价/采集历史。随包 prices.json 的并入仍在，
    # 它是产品行为，下面的用例按 live 标记分别断言。
    return TierData(ROOT, user_dir=tempfile.mkdtemp(prefix="pcinsight_integrity_"))


def _write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def build(tmp_path, prices, sources=None, aliases=None, updated_at="2026-11-30 03:00"):
    """造一个只有价格相关文件的最小工程目录，用于精确控制匹配场景"""
    proj = str(tmp_path / "proj")
    _write(os.path.join(proj, "data", "tier_hardware.json"),
           {"updatedAt": "2026-01-01", "cpu": [[1, "测试 CPU", 100, 4, 8, 3.0, 4.0, 10]],
            "gpu": [], "mbo": [], "mem": [], "psu": [], "cooler": []})
    _write(os.path.join(proj, "data", "tier_prices.json"),
           {"updatedAt": updated_at, "price": prices})
    _write(os.path.join(proj, "data", "price_sources.json"),
           dict({"_meta": {"version": "test"}}, **(sources or {})))
    _write(os.path.join(proj, "data", "price_aliases.json"),
           aliases or {"_meta": {"version": "test"}, "aliases": []})
    _write(os.path.join(proj, "data", "tier_sku_map.json"), {})
    for n in ("results", "definitions", "sources"):
        _write(os.path.join(proj, "data", "tier_bench", n + ".json"), {"results": []})
    _write(os.path.join(proj, "data", "tier_bench", "crosswalk.json"), {"mappings": []})
    return TierData(proj)


def rec(price, date="2026-10-01", price_ts="", platform="ZOL 参考价",
        store="媒体参考价（非实时成交价）", **kw):
    out = {"price": price, "date": date, "platform": platform, "store": store}
    if price_ts:
        out["price_ts"] = price_ts
    out.update(kw)
    return out


MEDIA_SRC = {"ZOL 参考价 || 媒体参考价（非实时成交价）": {
    "source_type": "media", "source_name": "ZOL", "store": "",
    "price_type": "media_reference", "price_scope": "sku", "status": "confirmed",
    "note": "媒体参考价"}}


# --------------------------------------------------------------- 1. 严格匹配
@pytest.mark.parametrize("tier_name, price_key", [
    ("Radeon RX 6900", "Radeon RX 6900 XT"),
    ("AMD Ryzen 9 3900", "AMD Ryzen 9 3900XT"),
    ("AMD Ryzen 5 3600", "AMD Ryzen 5 3600XT"),
    ("Intel Core i7-10700", "Intel Core i7-10700K"),
    ("Intel Core i3-14100", "Intel Core i3-14100F"),
    ("GeForce GTX 1080", "GeForce GTX 1080 Ti"),
])
def test_suffix_is_not_a_match(tmp_path, tier_name, price_key):
    """指令点名的三组防串价 + 三个不同后缀：只差一个后缀也必须判为不同型号"""
    d = build(tmp_path, {price_key: rec(5999)}, MEDIA_SRC)
    assert d.price_of(price_key)["price"] == 5999
    assert d.price_of(tier_name) is None
    assert d.price_cell(d.price_of(tier_name)) == "—"


def test_all_28_fuzzy_hits_rejected(data):
    """28 条原模糊命中逐条复核：价格记录真实存在，但绝不能再被认成这个型号"""
    fuzzy = [
        ("cpu", "Intel Core Ultra 9 285", "Intel Core Ultra 9 285K"),
        ("cpu", "Intel Core Ultra 5 225", "Intel Core Ultra 5 225F"),
        ("cpu", "AMD Ryzen 9 3900X", "AMD Ryzen 9 3900XT"),
        ("cpu", "AMD Ryzen 9 3900", "AMD Ryzen 9 3900XT"),
        ("cpu", "Intel Core i7-10700", "Intel Core i7-10700K"),
        ("cpu", "Intel Core i3-14100", "Intel Core i3-14100F"),
        ("cpu", "Intel Core i7-9700", "Intel Core i7-9700F"),
        ("cpu", "AMD Ryzen 5 3600X", "AMD Ryzen 5 3600XT"),
        ("cpu", "AMD Ryzen 5 3600", "AMD Ryzen 5 3600XT"),
        ("cpu", "Intel Core i5-8500", "Intel Core i5-8500T"),
        ("gpu", "Radeon RX 6900", "Radeon RX 6900 XT"),
        ("gpu", "Radeon RX 7700", "Radeon RX 7700 XT"),
        ("gpu", "Radeon RX 6800", "Radeon RX 6800 XT"),
        ("gpu", "GeForce GTX 1080", "GeForce GTX 1080 Ti"),
        ("gpu", "Radeon RX 5500", "Radeon RX 5500 XT"),
        ("gpu", "Radeon RX 6500", "Radeon RX 6500 XT"),
        ("gpu", "T600", "RT600 TC"),
        ("gpu", "GeForce GTX 1050", "GeForce GTX 1050 Ti"),
        ("mbo", "H610MH", "H610M H DDR4"),
        ("mem", "光威 天策", "光威 天策Ⅱ RGB"),
        ("mem", "光威 天策", "光威 天策Ⅱ RGB"),
        ("mem", "光威 天策", "光威 天策Ⅱ RGB"),
        ("mem", "光威 天策", "光威 天策Ⅱ RGB"),
        ("mem", "光威 天策", "光威 天策Ⅱ RGB"),
        ("psu", "PQ1000P", "PQ1000P ATX3.1"),
        ("psu", "C1000 Gold", "C1000 Gold ATX3.1"),
        ("cooler", "ROG RYUJIN III 360", "ROG RYUJIN III 360 ARGB"),
        ("cooler", "A360", "DA360 PRO ARGB"),
    ]
    assert len(fuzzy) == 28
    for _cat, tier_name, would_be in fuzzy:
        assert would_be in data.price, "样本前提：价格表里确实有这条记录"
        p = data.price_of(tier_name)
        assert p is None or p.get("key") != would_be, \
            "%s 被串到了 %s" % (tier_name, would_be)


def test_capacity_generation_and_version_not_merged(tmp_path):
    """显存容量、内存代际、ATX 版本号、ARGB 版本都不能靠“少写几个字”合并"""
    prices = {
        "GeForce RTX 5060 16G": rec(3299),
        "DDR5 16G 单条": rec(499),
        "C1000 Gold ATX3.1": rec(999),
        "ROG RYUJIN III 360 ARGB": rec(3049),
        "PQ1000P ATX3.1": rec(654),
    }
    d = build(tmp_path, prices, MEDIA_SRC)
    for tier_name in ("GeForce RTX 5060 8G", "DDR4 16G 单条", "C1000 Gold",
                      "ROG RYUJIN III 360", "PQ1000P"):
        assert d.price_of(tier_name) is None, tier_name


def test_normalize_keeps_specs():
    """归一化只统一空白/大小写/全半角，不删任何规格"""
    assert pricemeta.normalize_model("Radeon RX 6900 XT") == "rx6900xt" or \
        pricemeta.normalize_model("Radeon RX 6900 XT") == "radeonrx6900xt"
    assert pricemeta.normalize_model("光威 天策Ⅱ") != pricemeta.normalize_model("光威 天策")
    assert pricemeta.normalize_model("i5-12400F") != pricemeta.normalize_model("i5-12400")
    assert pricemeta.normalize_model("１２４００Ｆ") == pricemeta.normalize_model("12400F")


def test_no_substring_fallback(tmp_path):
    """关键回归：价格表里只有长名字时，短名字不能再“唯一包含命中”"""
    d = build(tmp_path, {"Intel Core Ultra 9 285K": rec(4799)}, MEDIA_SRC)
    assert d.price_of("Intel Core Ultra 9 285") is None
    assert d.price_of("Intel Core Ultra 9 285K")["price"] == 4799


# --------------------------------------------------------------- 2. 别名表
def test_alias_only_when_reviewed(tmp_path):
    prices = {"H610M H DDR4": rec(699)}
    good = {"_meta": {"version": "test"}, "aliases": [{
        "cat": "mbo", "tier_name": "H610MH", "price_key": "H610M H DDR4",
        "reason": "厂商官网确认两者为同一 SKU 的两种写法", "reviewed": "2026-12-10"}]}
    d = build(tmp_path, prices, MEDIA_SRC, good)
    assert d.price_of("H610MH")["price"] == 699
    assert d.price_of_detail("H610MH")[1] == "alias"

    bad = {"_meta": {"version": "test"}, "aliases": [{
        "tier_name": "H610MH", "price_key": "H610M H DDR4"}]}   # 缺理由与审核日
    d2 = build(tmp_path / "b", prices, MEDIA_SRC, bad)
    assert d2.price_of("H610MH") is None
    assert d2.aliases.map == {}


def test_alias_file_in_repo_is_empty_and_documented():
    """仓库里的别名表必须是空表：本轮 28 条全部判为不同型号"""
    with open(os.path.join(ROOT, "data", "price_aliases.json"), encoding="utf-8") as f:
        j = json.load(f)
    assert j["aliases"] == []
    assert len(j["_meta"]["reviewed_this_round"]) >= 20


# --------------------------------------------------------------- 3. 多记录选择
def test_multi_record_selection_is_deterministic(tmp_path):
    prices = {
        "AMD Ryzen 7 5800X": rec(1599, date="2026-09-01", price_ts="2026-09-01 10:00"),
        "amd ryzen 7 5800x": rec(1499, date="2026-11-01", price_ts="2026-11-01 10:00"),
    }
    src = dict(MEDIA_SRC)
    src["京东 || 京东自营旗舰店"] = {
        "source_type": "retailer", "source_name": "京东", "store": "京东自营旗舰店",
        "price_type": "retail_listing", "price_scope": "sku", "status": "confirmed",
        "note": "店铺挂牌价"}
    prices["AMD Ryzen 7 5800X"]["platform"] = "京东"
    prices["AMD Ryzen 7 5800X"]["store"] = "京东自营旗舰店"
    d = build(tmp_path, prices, src)
    # 同型号两条：采集日期新者优先
    assert d.price_of("AMD Ryzen 7 5800X")["price"] == 1499
    # 顺序无关：pick 对输入顺序不敏感
    cands = list(d._price_index[pricemeta.normalize_model("AMD Ryzen 7 5800X")])
    picks = {pricemeta.pick(random.sample(cands, len(cands)))["price"] for _ in range(20)}
    assert picks == {1499}


def test_same_date_prefers_closer_to_real_deal(tmp_path):
    prices = {
        "Intel Core i5-12600K": rec(1299, date="2026-11-01", platform="ZOL 参考价",
                                    store="媒体参考价（非实时成交价）"),
    }
    src = dict(MEDIA_SRC)
    src["京东 || 京东真实成交价"] = {
        "source_type": "retailer", "source_name": "京东", "store": "",
        "price_type": "retail_actual", "price_scope": "sku", "status": "confirmed",
        "note": "成交价"}
    prices["INTEL CORE I5-12600K"] = rec(1199, date="2026-11-01", platform="京东",
                                         store="京东真实成交价")
    d = build(tmp_path, prices, src)
    p = d.price_of("Intel Core i5-12600K")
    assert p["price"] == 1199 and p["price_type"] == "retail_actual"


# --------------------------------------------------------------- 4. 来源语义
def test_old_format_enriched_from_source_table(tmp_path):
    d = build(tmp_path, {"Intel Core i5-12400F": rec(699)}, MEDIA_SRC)
    p = d.price_of("Intel Core i5-12400F")
    assert p["price"] == 699
    assert p["source_type"] == "media" and p["source_name"] == "ZOL"
    assert p["price_type"] == "media_reference" and p["store"] == ""
    assert p["platform_legacy"] == "ZOL 参考价"


def test_new_format_record_is_respected(tmp_path):
    """新格式记录自带来源语义：以其自身字段为准，不被映射表覆盖"""
    prices = {"Thermalright PA120": {
        "price": 219, "date": "2026-11-20",
        "source_type": "retailer", "source_name": "京东", "store": "利民京东自营旗舰店",
        "price_type": "retail_listing", "price_scope": "sku", "status": "confirmed",
        "note": "新格式记录"}}
    d = build(tmp_path, prices, {})
    p = d.price_of("Thermalright PA120")
    assert p["price_type"] == "retail_listing"
    assert p["store"] == "利民京东自营旗舰店"
    assert "店铺挂牌价" in d.price_nature(p)


def test_unmapped_source_is_pending_not_guessed(tmp_path):
    d = build(tmp_path, {"神秘型号 X1": rec(888, date="2026-12-01", platform="某测评站", store="某店铺")}, {})
    p = d.price_of("神秘型号 X1")
    assert p["price_type"] == "unknown" and p["status"] == "pending"
    assert "待核实" in p["note"]
    assert d.price_cell(p) == "888 元·待核"
    assert "来源待核实" in d.price_nature(p)


def test_price_and_legacy_fields_never_modified(data):
    """读取不得改动原始数值与旧字段（价格、日期、platform、store 原样保留）

    例外是本机行情库/电商价并入的那条：它比快照新，展示时按 newer 记录胜出，
    但快照文件本身仍必须一字不动（下面 raw 的 updatedAt 断言）。
    """
    raw = json.load(open(os.path.join(ROOT, "data", "tier_prices.json"), encoding="utf-8-sig"))
    for key in list(raw["price"])[:120]:
        p = data.price_of(key)
        assert p is not None
        if p.get("live"):
            assert p["date"] >= raw["price"][key]["date"]
            continue
        assert p["price"] == raw["price"][key]["price"]
        assert p["date"] == raw["price"][key]["date"]
        assert p["platform_legacy"] == raw["price"][key]["platform"]
        assert p["store_legacy"] == raw["price"][key]["store"]
    assert raw["updatedAt"] == data.price_updated


def test_source_table_covers_all_records(data):
    """118 个 (platform, store) 组合全覆盖，条数合计 609，枚举值合法，媒体不进店铺"""
    with open(os.path.join(ROOT, "data", "tier_prices.json"), encoding="utf-8-sig") as f:
        raw = json.load(f)
    pairs = {}
    for v in raw["price"].values():
        k = "%s || %s" % (v.get("platform"), v.get("store"))
        pairs[k] = pairs.get(k, 0) + 1
    sm = data.source_map
    assert len(sm.map) == len(pairs) == 118
    assert sum(pairs.values()) == 609
    for k, n in pairs.items():
        assert k in sm.map, "缺少来源判定：" + k
        assert sm.map[k]["legacy_count"] == n
    media_names = {"ZOL", "PConline", "ZOL+PConline", "快科技", "IT之家", "抖音评测"}
    for k, e in sm.map.items():
        assert e["source_type"] in ("media", "retailer", "unknown"), k
        assert e["price_type"] in pricemeta.PRICE_TYPES, k
        assert e["status"] in ("confirmed", "downgraded", "pending"), k
        if e["source_type"] == "media":
            assert e["store"] == "", "媒体来源不得填店铺：" + k
            assert e["source_name"] in media_names, k
        if e["status"] == "pending":
            assert e["note"], k
    assert len(sm.pending) >= 1


def test_media_price_never_called_deal(data):
    """334 元 · ZOL · 媒体参考价：文案里不能出现“成交”"""
    p = None
    for key in data.price:
        cand = data.price_of(key)
        if cand and cand["price_type"] == "media_reference" and cand.get("price") == 334:
            p = cand
            break
    if p is None:      # 数据更新后可能没有 334 这一条，退化为任取一条媒体记录
        p = next(data.price_of(k) for k in data.price
                 if (data.price_of(k) or {}).get("price_type") == "media_reference")
    cell = pricemeta.cell_text(p, 3)
    assert "参考" in cell and "成交" not in cell
    assert "成交" not in pricemeta.nature_text(p)
    assert pricemeta.nature_text(p).startswith("媒体参考价")
    assert "媒体参考价" in pricemeta.describe(p, 3)


def test_retail_listing_shows_store_and_nature(tmp_path):
    src = {"京东 || 某旗舰店": {
        "source_type": "retailer", "source_name": "京东", "store": "某旗舰店",
        "price_type": "retail_listing", "price_scope": "sku", "status": "confirmed",
        "note": "店铺挂牌价"}}
    d = build(tmp_path, {"华硕 PRIME B760M-K": rec(850, date="2026-12-01", platform="京东", store="某旗舰店")}, src)
    p = d.price_of("华硕 PRIME B760M-K")
    assert d.price_cell(p) == "850 元·店铺"
    assert pricemeta.nature_text(p) == "店铺挂牌价"
    assert pricemeta.source_text(p) == "京东 · 某旗舰店"
    assert "店铺挂牌价" in pricemeta.describe(p)


def test_family_scope_is_labelled(tmp_path):
    src = {"ZOL 排行榜参考价 || ZOL 排行榜参考价（同族取最低）": {
        "source_type": "media", "source_name": "ZOL", "store": "",
        "price_type": "media_reference", "price_scope": "family", "status": "confirmed",
        "note": "同族最低"}}
    d = build(tmp_path, {"Radeon RX 9070": rec(4599, platform="ZOL 排行榜参考价",
                                               store="ZOL 排行榜参考价（同族取最低）")}, src)
    p = d.price_of("Radeon RX 9070")
    assert "同族" in pricemeta.nature_text(p)
    assert "同族" in pricemeta.describe(p)


def test_missing_price_shows_dash(data):
    assert data.price_of("这台机器不存在的型号 XZ-999") is None
    assert data.price_cell(None) == "—"
    assert data.price_nature(None) == "无价格记录"
    assert data.price_note(None).startswith("无价格快照")
    assert "不估算" in data.price_note(None)


# --------------------------------------------------------------- 5. 快照标识
def test_snapshot_is_marked_offline_and_timed(data):
    txt = data.price_snapshot_text()
    assert data.price_updated in txt
    assert "离线快照" in txt and "非实时" in txt
    assert "实时行情" not in txt.replace("非实时行情", "")


def test_fallback_text_names_update_time(data):
    txt = data.price_fallback_text()
    assert "回退" in txt and data.price_updated in txt and "非实时" in txt


def test_snapshot_time_not_invented(tmp_path):
    d = build(tmp_path, {"测试 CPU": rec(100)}, MEDIA_SRC, updated_at="2025-01-02 03:00")
    assert "2025-01-02 03:00" in d.price_snapshot_text()
    assert d.price_updated == "2025-01-02 03:00"


def test_detail_lines_shows_nature_and_offline(data):
    row = data.find("cpu", "Intel Core i5-14600KF")
    txt = detail_lines(row, data)
    assert "价格快照（内置离线数据，非实时行情）" in txt
    assert ("媒体参考价" in txt) or ("成交记录价" in txt) or ("店铺挂牌价" in txt)
    assert "None" not in txt


# --------------------------------------------------------------- 6. 界面
def test_gui_tier_price_column_and_status(tmp_path):
    """真实 Tk 窗口：价格列带性质标签，状态栏写明离线快照"""
    from gui_harness import Gui
    import support

    with Gui(tmp_path, cfg=support.CONFIGS["A"]["cfg"]) as g:
        g.app.show_page("tier")
        tp = getattr(g.app, "tier_page", None)
        assert tp is not None
        tp.cat = "cpu"
        tp.refresh()
        g.root.update()
        assert tp.tree.heading("price")["text"] == "价格"
        kids = tp.tree.get_children()
        assert kids
        cells = [tp.tree.item(k)["values"][2] for k in kids[:40]]
        assert all(("元·" in str(c)) or str(c) == "—" for c in cells), cells[:5]
        assert any("参考" in str(c) for c in cells), "至少有一条媒体参考价带性质标签"
        assert "离线快照" in tp.lbl_status.cget("text")
        assert "非实时" in tp.lbl_status.cget("text")