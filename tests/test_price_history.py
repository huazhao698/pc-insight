# -*- coding: utf-8 -*-
"""价格历史与采集口径回归（v2.6.5）

三条硬规则必须被测试锁死：
  1. 过期样本不参与「近 30 天最低」，也不进新基线计算窗口；
  2. 采集失败只记原因，不能覆盖或抹掉已有价格；
  3. 多来源/多次采集不取平均，最新一条就是「当前」，基线用中位数。
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import price_hist as H  # noqa: E402
import price_live as L  # noqa: E402


def _at(days_ago, hour=10):
    """相对今天的采集时间串：避免用例随日历漂移（12-21 之后 11-20 就过期了）"""
    from datetime import datetime, timedelta
    return (datetime.now() - timedelta(days=days_ago)).strftime("%Y-%m-%d ") + "%02d:00:00" % hour


@pytest.fixture()
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    return tmp_path


def _rec(name, price, at, source="zol-ref"):
    return {"name": name, "cat": "cpu", "price": price, "at": at,
            "source": source, "level": "S2", "url": "https://detail.zol.com.cn/cpu/index1.shtml",
            "raw": "<b class=\"price-type\">%d</b>" % price}


def test_expired_sample_excluded_from_low(sandbox):
    """40 天前的低价不能算「近 30 天最低」；90 天内的样本才进基线池"""
    H.append([_rec("X", 900, _at(85)),     # 过期
              _rec("X", 1200, _at(5)),
              _rec("X", 1300, _at(12)),
              _rec("X", 1400, _at(1, 9))])
    a = H.agg("X")
    assert a["low"] == 1200, "只允许 30 天内最小值"
    assert a["baseline"] is not None and a["samples_valid"] >= 3
    assert a["last_price"] == 1400


def test_failure_does_not_overwrite_price(sandbox):
    """抓取失败只进 errors 文件，已有价格与历史条数都不变"""
    H.append([_rec("Y", 1000, _at(7))])
    before = H.agg("Y")
    H.save_errors([{"name": "Y", "cat": "cpu", "reason": "未取到参考报价"}])
    after = H.agg("Y")
    assert after["last_price"] == before["last_price"] == 1000
    assert after["samples"] == before["samples"] == 1
    assert os.path.exists(H.errors_path())
    import json
    with open(H.errors_path(), encoding="utf-8") as f:
        err = json.load(f)
    assert err["cpu|Y"]["count"] == 1 and "未取到" in err["cpu|Y"]["reason"]


def test_sources_not_averaged(sandbox):
    """两条不同来源的记录：当前价取最新那条，不做平均"""
    H.append([_rec("Z", 1000, _at(9), source="zol-ref"),
              _rec("Z", 1200, _at(1, 9), source="jd-live")])
    a = H.agg("Z")
    assert a["last_price"] == 1200
    assert a["last_price"] != 1100


def test_baseline_needs_three_samples(sandbox):
    """样本不足 3 条时基线必须为 None（界面显示 —），不能拿两条凑"""
    H.append([_rec("W", 1000, _at(12)),
              _rec("W", 1100, _at(1, 9))])
    assert H.agg("W")["baseline"] is None


def test_describe_never_invents_value(sandbox):
    """没有记录时文案里不出现价格数字"""
    txt = H.describe(None)
    assert "未采集" in txt
    H.append([_rec("V", 1500, _at(1, 9))])
    t2 = H.describe(H.agg("V"))
    assert "1500" in t2 and "基线 —" in t2


def test_agg_all_matches_single(sandbox):
    H.append([_rec("A", 500, _at(9)),
              _rec("B", 800, _at(9))])
    allagg = H.agg_all()
    assert set(allagg) == {"A", "B"}
    assert allagg["A"]["last_price"] == H.agg("A")["last_price"]


def test_least_recent_rotation(sandbox):
    """轮转：最久没采的先采，从没采过的排最前"""
    H.append([_rec("OLD", 900, _at(30)),
              _rec("NEW", 900, _at(2, 8))])
    picked = H.pick_least_recent(["OLD", "NEW", "NEVER"], 2)
    assert picked[0] == "NEVER"
    assert "OLD" in picked and "NEW" not in picked


def test_model_match_boundary():
    """匹配边界：5070 不能配到 5070Ti，3060 不能配到 3060 骁将"""
    key = L._flat_key("GeForce RTX 5070")
    assert L._matches(key, "影驰GeForce RTX 5070 Ti") is False
    assert L._matches(key, "万丽雪狐GeForce RTX 5070") is True
    k2 = L._flat_key("GeForce RTX 3060")
    assert L._matches(k2, "影驰GeForce RTX 3060骁将") is False


def test_price_range_guard(monkeypatch):
    """区间外价格判失败：解析到 3 元这种明显异常值必须返回 None，不能当价格写库"""
    monkeypatch.setattr(L, "_get", lambda *a, **k: b"<b class=\"price-type\">3</b>")
    assert L.fetch_price("https://detail.zol.com.cn/cpu/index1.shtml") is None
    monkeypatch.setattr(L, "_get", lambda *a, **k: b"<b class=\"price-type\">1299</b>")
    rec = L.fetch_price("https://detail.zol.com.cn/cpu/index1.shtml")
    assert rec["price"] == 1299 and rec["url"].startswith("https://detail.zol.com.cn/")


def test_fetch_without_price_returns_none(monkeypatch):
    """页面里没有价格节点：返回 None，绝不估算"""
    monkeypatch.setattr(L, "_get", lambda *a, **k: b"<html><b class=\"price-type\"></b></html>")
    assert L.fetch_price("https://detail.zol.com.cn/cpu/index2.shtml") is None


def test_mapping_file_is_consistent():
    """映射表里每条都要有 zol_name / zol / cat，且 URL 属于 detail.zol.com.cn"""
    import json
    with open(os.path.join(ROOT, "data", "tier_price_urls.json"), encoding="utf-8") as f:
        m = json.load(f)
    assert m["models"], "映射表不能为空"
    for name, v in m["models"].items():
        assert v.get("zol_name") and v.get("zol") and v.get("cat")
        assert v["zol"].startswith("https://detail.zol.com.cn/")
        assert isinstance(m["coverage"], str)
