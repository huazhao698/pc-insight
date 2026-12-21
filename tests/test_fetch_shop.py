# -*- coding: utf-8 -*-
"""电商实时价（fetch_shop）回归：价格解析、型号匹配、选价、合并优先级。

这个模块直接决定行情库里那个数是不是"能买到的市价"，所以口径必须钉死：
  - 型号数字 / Ti / XT / 容量 / DDR 代次 / 单条套条 任一项不符，就不要这条；
  - 分期首付价、明显偏离的异常低价不能当现价；
  - 淘宝京东同型号都在时取较低的一侧，且两站明细都要留档；
  - 没登录就一条都不请求，也不写任何价。
"""
import os
import sys
import threading

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import fetch_shop as F  # noqa: E402


# --------------------------------------------------------------------------- #
# 价格文本
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("txt,want", [
    ("¥3,999.00", 3999), ("￥ 2 499", 2499), ("3999", 3999),
    ("¥ 15", 15), ("面议", None), ("", None), (None, None),
])
def test_parse_price_text(txt, want):
    assert F.parse_price_text(txt) == want


def test_parse_price_text_takes_first_number():
    assert F.parse_price_text("¥8499.00 已售 1.2万+") == 8499


# --------------------------------------------------------------------------- #
# 型号匹配：宁严勿宽
# --------------------------------------------------------------------------- #
MATCH_CASES = [
    ("RTX 5060 8G", "七彩虹 RTX 5060 8G 战斧 显卡", True),
    ("RTX 5060 8G", "七彩虹 RTX 5060 Ti 8G 战斧", False),
    ("RTX 5060 8G", "七彩虹 RTX 5070 12G 战斧", False),
    ("RTX 5060 Ti 8G", "影驰 RTX 5060 Ti 8G 金属大师", True),
    ("RTX 5060 Ti 16G", "华硕 RTX 5060 Ti 16G 巨齿鲨", True),
    ("RTX 5060 Ti 16G", "华硕 RTX 5060 Ti 8G 巨齿鲨", False),
    ("RTX 5070 12G", "微星 RTX 5070 12G 万图师", True),
    ("RTX 5070 12G", "微星 RTX 5070 Ti 16G 万图师", False),
    ("RTX 5070 Ti 16G", "索泰 RTX 5070 Ti 16G 天启", True),
    ("RX 9070 16G", "蓝宝石 RX 9070 16G 白金", True),
    ("RX 9070 16G", "蓝宝石 RX 9070 XT 16G 超白金", False),
    ("RX 9070 XT 16G", "蓝宝石 RX 9070 XT 16G 超白金", True),
    ("i5-14600KF 盒装", "英特尔 i5-14600KF 盒装 CPU", True),
    ("i5-14600KF 盒装", "英特尔 i5-14600KF 散片 CPU", False),
    ("i5-14600KF 盒装", "英特尔 i5-14600K 盒装 CPU", False),
    ("i5-14400F 散片", "i5-14400F 散片 处理器", True),
    ("i5-14400F 散片", "i5-14400F 盒装 处理器", False),
    ("i7-14700KF 盒装", "英特尔 i7-14700KF 盒装", True),
    ("AMD 9800X3D 盒装", "AMD 锐龙7 9800X3D 盒装", True),
    ("AMD 7500F 盒装", "AMD 锐龙5 7500F 盒装", True),
    ("AMD 7500F 盒装", "AMD 锐龙5 7600 盒装", False),
    ("DDR4 16G 单条", "金百达 DDR4 16G 3200 台式机内存", True),
    ("DDR4 16G 单条", "金百达 DDR5 16G 5600 台式机内存", False),
    ("DDR5 16G x2 (32G) 套条", "光威 DDR5 32G(16Gx2) 6000 套条", True),
    ("DDR5 16G x2 (32G) 套条", "光威 DDR5 16G 6000 单条", False),
    # 配件/水冷头不能当显卡价
    ("RTX 5070 Ti 16G", "RTX 5070 Ti 显卡水冷头 全覆盖", False),
    ("RTX 5070 Ti 16G", "RTX 5070 Ti 二手 拆机卡", False),
    ("RTX 5070 Ti 16G", "", False),
]


@pytest.mark.parametrize("model,title,want", MATCH_CASES)
def test_match_title(model, title, want):
    assert F.match_title(model, title) is want


def test_family_and_parts():
    assert F.family_of("RTX 5070 Ti 16G") == "gpu"
    assert F.family_of("i5-14600KF 盒装") == "cpu"
    assert F.family_of("DDR5 16G x2 (32G) 套条") == "ram"
    assert F._gpu_parts("RTX 5060 8G") == ("5060", False, "8g")
    assert F._gpu_parts("RTX 5070 Ti 16G") == ("5070", True, "16g")
    assert F._cpu_key("i5-14600KF 盒装") == "14600kf"
    assert F._cpu_key("AMD 9800X3D 盒装") == "9800x3d"
    assert F._ram_parts("DDR5 16G x2 (32G) 套条") == ("ddr5", 32)


def test_every_query_name_exists_in_price_library():
    """抓取目标的 key 必须和行情库条目名一致，否则抓到也合不进去。"""
    import json
    path = os.path.join(ROOT, "data", "prices.json")
    with open(path, "r", encoding="utf-8-sig") as f:
        doc = json.load(f)
    names = {it.get("name") for c in doc.get("categories", []) for it in c.get("items", [])}
    missing = [n for n in F.SHOP_QUERY if n not in names]
    assert not missing, "行情库里没有这些条目：%s" % missing


# --------------------------------------------------------------------------- #
# 选价：分期价、异常低价、取最低
# --------------------------------------------------------------------------- #
def test_pick_candidate_skips_installment_and_outlier():
    cands = [
        {"t": "索泰 RTX 5070 Ti 16G 显卡", "p": "¥8,499.00", "u": "u1"},
        {"t": "索泰 RTX 5070 Ti 16G 分期 月供", "p": "¥699.00", "u": "u2"},
        {"t": "索泰 RTX 5070 Ti 16G 显卡", "p": "¥8,299.00", "u": "u3"},
        {"t": "索泰 RTX 5070 Ti 16G 显卡", "p": "¥99.00", "u": "u4"},
    ]
    hit = F.pick_candidate("RTX 5070 Ti 16G", cands)
    assert hit["price"] == 8299 and hit["url"] == "u3"


def test_pick_candidate_returns_none_when_nothing_matches():
    assert F.pick_candidate("RTX 5070 Ti 16G",
                            [{"t": "RTX 5070 12G 显卡", "p": "¥5,199"}]) is None
    assert F.pick_candidate("RTX 5070 Ti 16G", []) is None


def test_price_range_guard():
    assert F.price_in_range("gpu", 8499) is True
    assert F.price_in_range("gpu", 1) is False
    assert F.price_in_range("ram", 50) is False
    assert F.price_in_range("cpu", 1299) is True


# --------------------------------------------------------------------------- #
# 一链多型号 / 便宜 SKU 起价：2026-12-21 真实抓取翻车的原样标题
# --------------------------------------------------------------------------- #
BAD_TITLES = [
    ("RTX 5060 Ti 8G", "影驰RTX 5060 8G魔刃圣刃金属大师DLSS 4.5主机RTX 5060Ti16G显卡", 2749),
    ("RTX 5070 12G", "AX电竞叛客 RTX 5060Ti 16G/5070 12GB台式电脑电竞游戏显卡", 4499),
    ("RTX 5070 Ti 16G", "全新RTX5070 5070ti 12G 16G RX9070XT 显卡 下单立减", 6750),
    ("RX 9070 XT 16G", "AMD R7 9800X3D搭配技嘉RTX5060TI 16G显卡主板CPU套装", 3658),
    ("i5-14400F 散片", "I5 13400F 13600KF I5 14400F 14600KF 处理器 散片", 459),
    ("i5-14600KF 盒装", "【自营】Intel i5 12490F/12600KF/14600KF 盒装CPU", 719),
    ("i7-14700KF 盒装", "英特尔i5 14600KF/12600KF/i7 14700KF 处理器", 1335),
    ("AMD 7500F 盒装", "AMD R5 5500GT 5600X 5600GT 7500F 8500G 盒装", 259),
    ("AMD 9800X3D 盒装", "7500F 7600 8400F 7900X 7800X3D 9800X3D 散片", 2420),
    ("DDR4 16G 单条", "三星原装台式机内存DDR4 8G 16G 2133 2400 2666", 110),
    ("DDR5 16G x2 (32G) 套条", "七彩虹/酷芯客DDR5内存条16G/32G 6000 C36 台式机", 649),
    # 斜杠并列「5070/Ti 12G」= 同一链接挂 5070 与 5070 Ti 两个 SKU
    ("RTX 5070 Ti 16G", "华硕RTX5070/Ti 12G雪豹大师/微星万图师七彩虹战斧技嘉16G显卡", 7299),
]


@pytest.mark.parametrize("model,title,bad_price", BAD_TITLES)
def test_multi_model_titles_never_become_current_price(model, title, bad_price):
    """这些链接的卡片价是「最低 SKU 起价」，整条必须丢，不能拿来冒充市价。"""
    cands = [{"t": title, "p": "¥%d" % bad_price, "u": "u"}]
    assert F.is_multi_model(model, title) is True
    assert F.pick_candidate(model, cands) is None


def test_single_model_title_passes_multi_model_gate():
    assert F.is_multi_model("RTX 5070 Ti 16G", "索泰 RTX 5070 Ti 16G 天启 显卡") is False
    assert F.is_multi_model("i5-14600KF 盒装", "英特尔 i5-14600KF 盒装 CPU") is False
    assert F.is_multi_model("DDR5 16G x2 (32G) 套条", "光威 DDR5 32G(16Gx2) 6000 套条") is False


def test_combo_words_blocked():
    for fam, t in (("gpu", "RTX 5070 Ti 16G 显卡 整机 主机"),
                   ("cpu", "i5-14600KF 搭配 主板 套装"),
                   ("gpu", "RX 9070 XT 16G 装机 套餐")):
        assert F.title_blocked(fam, t) is True
    assert F.title_blocked("gpu", "索泰 RTX 5070 Ti 16G 天启 显卡") is False


def test_price_plausible_band():
    assert F.price_plausible(8299, 8499) is True
    assert F.price_plausible(110, 1089) is False      # DDR4 16G 报 110：是 4G/8G 的价
    assert F.price_plausible(259, 849) is False       # 7500F 报 259：是别的 CPU
    assert F.price_plausible(19999, 8499) is False
    assert F.price_plausible(8299, 0) is True         # 没锚点就不卡


def test_pick_candidate_uses_reference_band():
    cands = [{"t": "三星 DDR4 16G 3200 台式机内存", "p": "¥110"}]
    assert F.pick_candidate("DDR4 16G 单条", cands) is not None      # 无锚点：不卡
    assert F.pick_candidate("DDR4 16G 单条", cands, ref=1089) is None  # 有锚点：丢掉


def test_load_reference_prices_reads_zol_ref():
    refs = F.load_reference_prices()
    assert refs.get("RTX 5070 Ti 16G") == 8499
    # 锚点用现价 cur，不用滞后的 zol_ref（DDR4 16G 的 zol_ref 只有 359）
    assert refs.get("DDR4 16G 单条") == 1089


# --------------------------------------------------------------------------- #
# 合并：现价最高优先级
# --------------------------------------------------------------------------- #
def _lib():
    return {"categories": [{"name": "显卡", "items": [
        {"name": "RTX 5070 Ti 16G", "cur": 8499, "source": "ZOL",
         "price_basis": "ZOL参考报价", "zol_ref": 8499, "dealer": [6714, 7225, 14]},
        {"name": "RTX 5070 12G", "cur": 5199, "source": "京东", "price_basis": "电商挂价"},
    ]}], "meta": {"updated": "2026-12-13"}}


def test_summarize_prefers_lower_of_two_sites():
    s = F.summarize({"taobao": {"price": 8299, "title": "A"},
                     "jd": {"price": 8199, "title": "B"}})
    assert s["cur"] == 8199 and s["shop_site"] == "jd"
    assert s["price_basis"] == "电商实时价" and s["source"] == "京东·实时"
    assert set(s["shop"]) == {"taobao", "jd"}


def test_summarize_ignores_bad_hits():
    assert F.summarize({"taobao": {"price": "abc"}, "jd": {"price": 0}}) is None
    assert F.summarize(None) is None


def test_apply_shop_sets_cur_and_keeps_zol_fields():
    prices = _lib()
    shop = {"items": {"RTX 5070 Ti 16G": {
        "taobao": {"price": 8299, "title": "索泰 5070Ti", "url": "https://x", "shop": "索泰旗舰店"},
        "jd": {"price": 8399, "title": "索泰 5070Ti", "url": "https://y", "shop": "索泰京东自营"}}},
        "ok": 1, "total": 14, "sites": ["taobao", "jd"], "ended_at": "2026-12-21 15:00"}
    n = F.apply_shop(prices, shop)
    assert n == 1
    it = prices["categories"][0]["items"][0]
    assert it["cur"] == 8299 and it["price_basis"] == "电商实时价"
    assert it["source"] == "淘宝·实时"
    assert it["zol_ref"] == 8499 and it["dealer"] == [6714, 7225, 14], "ZOL 口径不能被抹掉"
    assert it["shop"]["jd"]["price"] == 8399
    meta = prices["meta"]
    assert meta["shop_ok"] == 1 and meta["shop_fetched_at"] == "2026-12-21 15:00"
    assert meta["shop_sites"] == ["taobao", "jd"]


def test_apply_shop_without_hit_changes_nothing():
    prices = _lib()
    before = prices["categories"][0]["items"][0]["cur"]
    n = F.apply_shop(prices, {"items": {}, "ok": 0, "total": 14,
                              "reason": "出现验证页，已停止该站抓取"})
    assert n == 0
    assert prices["categories"][0]["items"][0]["cur"] == before
    assert "验证页" in prices["meta"]["shop_reason"]


# --------------------------------------------------------------------------- #
# 抓取流程：无登录不发请求；风控即停
# --------------------------------------------------------------------------- #
def test_fetch_shop_prices_without_login_does_nothing(monkeypatch):
    import session_login
    monkeypatch.setattr(session_login, "logged_in_sites", lambda: [])
    res = F.fetch_shop_prices()
    assert res["ok"] == 0 and res["items"] == {}
    assert "未登录" in res["reason"]


class _FakePage:
    def __init__(self, script, ready=True):
        self.script = list(script)
        self.ready = ready
        self.urls = []
        self.closed = False

    def navigate(self, url):
        self.urls.append(url)

    def wait_for(self, expr, timeout=15):
        return self.ready

    def text(self):
        return self.script.pop(0) if self.script else ""

    def eval(self, expr):
        return [{"t": "索泰 RTX 5070 Ti 16G 显卡", "p": "¥8,299.00", "u": "u1"},
                {"t": "索泰 RTX 5070 12G 显卡", "p": "¥5,199.00", "u": "u2"}]

    def close(self):
        self.closed = True


class _FakeBrowser:
    def __init__(self, page):
        self.page_obj = page

    def page(self):
        return self.page_obj


def test_fetch_site_collects_and_rate_limits():
    pg = _FakePage(["正常页面", "正常页面"])
    ticks = []
    got, reason = F.fetch_site(_FakeBrowser(pg), "jd", ["RTX 5070 Ti 16G", "RTX 5070 12G"],
                               progress=lambda d, t, n: ticks.append((d, t)),
                               gap=(0, 0))
    assert reason == ""
    assert got["RTX 5070 Ti 16G"]["price"] == 8299
    assert got["RTX 5070 12G"]["price"] == 5199
    assert ticks == [(1, 2), (2, 2)]
    assert len(pg.urls) == 2 and "search.jd.com" in pg.urls[0]
    assert pg.closed is True


def test_fetch_site_stops_on_risk_page():
    pg = _FakePage(["京东验证 请完成安全验证"], ready=False)
    got, reason = F.fetch_site(_FakeBrowser(pg), "jd", ["RTX 5070 Ti 16G", "RTX 5070 12G"],
                               gap=(0, 0))
    assert got == {} and "验证页" in reason
    assert len(pg.urls) == 1, "命中风控后不能再发下一条搜索"


def test_fetch_site_keeps_going_when_page_has_login_word_but_items():
    """登录后页面导航里也可能出现「请登录」字样：有商品就说明是正常页。"""
    pg = _FakePage(["我的淘宝 请登录 退出 商品列表"], ready=True)
    got, reason = F.fetch_site(_FakeBrowser(pg), "taobao", ["RTX 5070 Ti 16G"], gap=(0, 0))
    assert reason == "" and got["RTX 5070 Ti 16G"]["price"] == 8299


def test_fetch_site_respects_stop_event():
    ev = threading.Event()
    ev.set()
    pg = _FakePage([])
    got, reason = F.fetch_site(_FakeBrowser(pg), "taobao", ["RTX 5070 Ti 16G"],
                               stop=ev, gap=(0, 0))
    assert got == {} and reason == "已停止" and pg.urls == []


def test_search_urls_are_encoded():
    import urllib.parse
    q = urllib.parse.quote("5070 Ti")
    assert "5070%20Ti" in F.SEARCH_URL["jd"].format(q=q)
    assert F.SEARCH_URL["taobao"].format(q=q).startswith(
        "https://s.taobao.com/search?q=5070%20Ti")
