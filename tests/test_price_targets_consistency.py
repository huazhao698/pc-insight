# -*- coding: utf-8 -*-
"""行情库条目与实时刷新目标的一致性门禁。

背景缺陷（v2.6.15 修复）：``fetch_live.TARGETS`` 里「DDR4 16G 单条」曾挂到
``/memory/index1403967.shtml``，而该页其实是「金百达银爵 16GB（2×8GB）DDR4 3200」套条，
后台刷新会把套条价写到单条上（串仓），并在详情里链到错误 SKU。

这里把「一个条目 ↔ 一个详情页」的对应关系固化成测试：型号必须在库里、路径必须与
条目自身 live_url 一致、不同条目不许共用同一个详情页。
"""
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import fetch_live  # noqa: E402

PRICES = os.path.join(ROOT, "data", "prices.json")


def _load():
    with io.open(PRICES, encoding="utf-8-sig") as f:
        return json.load(f)


def _items(prices):
    out = {}
    for cat in prices.get("categories") or []:
        for it in cat.get("items") or []:
            out[it.get("name")] = (cat.get("name"), it)
    return out


def test_targets_all_exist_in_prices():
    items = _items(_load())
    missing = [k for k in fetch_live.TARGETS if k not in items]
    assert missing == [], "TARGETS 里有行情库不存在的型号：%s" % missing


def test_no_shared_detail_page():
    paths = [v[0] for v in fetch_live.TARGETS.values() if v[0]]
    dup = sorted({p for p in paths if paths.count(p) > 1})
    assert dup == [], "多个型号共用同一个 ZOL 详情页（串仓风险）：%s" % dup


def test_live_url_matches_target_path():
    items = _items(_load())
    bad = []
    for name, (_cat, it) in items.items():
        url = it.get("live_url") or ""
        if not url:
            continue
        if name not in fetch_live.TARGETS:
            bad.append((name, "条目有 live_url 却不在刷新目标里", url))
            continue
        path = fetch_live.TARGETS[name][0]
        if path and not url.endswith(path):
            bad.append((name, path, url))
    assert bad == [], "条目 live_url 与刷新目标不一致：%s" % bad


def test_every_item_has_price_or_none():
    items = _items(_load())
    for name, (_cat, it) in items.items():
        cur = it.get("cur")
        assert cur is None or (isinstance(cur, int) and cur > 0), "%s 的 cur 非法：%r" % (name, cur)


def test_categories_and_meta():
    prices = _load()
    names = [c.get("name") for c in prices.get("categories") or []]
    assert "电源" in names, "电源板块缺失"
    assert len(names) == len(set(names)), "板块名重复：%s" % names
    assert (prices.get("meta") or {}).get("updated"), "meta.updated 缺失"
