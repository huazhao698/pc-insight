# -*- coding: utf-8 -*-
"""天梯并入本机实时价的回归测试

天梯页原来只读随包 `data/tier_prices.json`，本机抓到的电商实时价和 ZOL 采集历史
进不了榜单。用临时 user_dir 造数据，验证四条规则：

1. 同一型号同一天，电商实时价压过媒体参考价；
2. 容量后缀要砍干净：`RTX 5060 8G` 命中 5060，不能命中 5060 Ti；
3. 电商标题带品牌、榜单叫 `AMD Ryzen 7 9800X3D` 时，用型号数字段兜底；
4. 详情页没核实（detail.status != ok）的价格一律不进榜单。
"""
import json
import os
import sys
import tempfile
from datetime import date

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from tier.data import TierData  # noqa: E402

# 与行情库的最新采集日对齐（而不是读机器本地日期）：CI 在 UTC 晚上跑时本地日期
# 会比北京时间慢一天，写 date.today() 会把「同一天」测成跨日比较。
with open(os.path.join(ROOT, "data", "prices.json"), "r", encoding="utf-8-sig") as _f:
    _PRICES = json.load(_f)
_LIVE_DATES = [
    str(it.get("live_fetched_at") or "")[:10]
    for cat in _PRICES.get("categories") or []
    for it in cat.get("items") or []
    if it.get("live_fetched_at")
]
TODAY = max(_LIVE_DATES) if _LIVE_DATES else str((_PRICES.get("meta") or {}).get("updated") or "")[:10]


def _shop(tmp, items, ended=None):
    ended = ended or TODAY
    d = {"ended_at": ended + " 01:28", "ok": len(items), "items": items}
    with open(os.path.join(tmp, "shop_cache.json"), "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)


def _hist(tmp, rows):
    with open(os.path.join(tmp, "price_history.jsonl"), "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def _rec(price, status="ok", shop="测试店"):
    return {"price": price, "shop": shop, "detail": {"status": status}}


@pytest.fixture()
def tmp_dir():
    return tempfile.mkdtemp(prefix="pcinsight_live_")


def test_retail_beats_media_same_day(tmp_dir):
    _shop(tmp_dir, {"RTX 5070 Ti 16G": {"taobao": _rec(9800)}})
    _hist(tmp_dir, [{"name": "RTX 5070 Ti 16G", "price": 8499, "cat": "gpu",
                     "at": TODAY + " 00:40:13"}])
    d = TierData(ROOT, user_dir=tmp_dir)
    p = d.price_of("GeForce RTX 5070 Ti")
    assert p and p["price"] == 9800
    assert p["price_type"] == "retail_listing"
    note = d.price_note(p)
    assert "本机电商实时价" in note and "离线快照" not in note


def test_capacity_suffix_keeps_model_number(tmp_dir):
    _shop(tmp_dir, {"RTX 5060 8G": {"taobao": _rec(3229)}})
    d = TierData(ROOT, user_dir=tmp_dir)
    assert d.price_of("GeForce RTX 5060")["price"] == 3229
    ti = d.price_of("GeForce RTX 5060 Ti")
    assert not ti or ti["price"] != 3229


def test_cpu_code_alias_fallback(tmp_dir):
    _shop(tmp_dir, {"AMD 9800X3D 盒装": {"taobao": _rec(2999)}})
    d = TierData(ROOT, user_dir=tmp_dir)
    p = d.price_of("AMD Ryzen 7 9800X3D")
    assert p and p["price"] == 2999


def test_unverified_detail_is_ignored(tmp_dir):
    _shop(tmp_dir, {"RTX 5070 Ti 16G": {"taobao": _rec(1200, status="unverified")}})
    d = TierData(ROOT, user_dir=tmp_dir)
    p = d.price_of("GeForce RTX 5070 Ti")
    assert not p or p["price"] != 1200


def test_snapshot_text_mentions_merged_date(tmp_dir):
    _shop(tmp_dir, {"RTX 5070 Ti 16G": {"taobao": _rec(9800)}})
    d = TierData(ROOT, user_dir=tmp_dir)
    txt = d.price_snapshot_text()
    assert TODAY in txt and "本机价并至" in txt
