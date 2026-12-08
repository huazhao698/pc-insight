# -*- coding: utf-8 -*-
"""数据容错回归（v2.6.7）

真实故障场景：发行包里的 prices.json 被截断/被改成数组、实时行情缓存结构不对、
价格历史并发写入。这些都发生在「程序还没画出一个窗口」之前，一旦不挡就会直接闪退。
"""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import app as A  # noqa: E402
import price_hist as H  # noqa: E402


@pytest.fixture()
def tmp_prices(tmp_path, monkeypatch):
    """把 resource_path 指到临时目录，按内容写一个 prices.json"""
    def write(text):
        p = tmp_path / "prices.json"
        p.write_text(text, encoding="utf-8")
        monkeypatch.setattr(A, "resource_path", lambda rel: str(p))
        return p
    return write


def test_prices_json_array_falls_back(tmp_prices):
    tmp_prices('[{"bad": 1}]')
    prices, periphs = A.load_builtin_data()
    assert isinstance(prices, dict)
    assert prices["categories"] == []
    assert prices["meta"].get("load_error")
    assert isinstance(periphs, list)


def test_prices_json_truncated_falls_back(tmp_prices):
    tmp_prices('{"categories": [{"name": "CPU"')
    prices, _ = A.load_builtin_data()
    assert prices["categories"] == []
    assert "load_error" in prices["meta"]


def test_prices_json_missing_categories_falls_back(tmp_prices):
    tmp_prices('{"meta": {"updated": "2026-12-08"}}')
    prices, _ = A.load_builtin_data()
    assert prices["categories"] == []
    assert prices["meta"].get("load_error")


def test_prices_json_ok(tmp_prices):
    doc = {"categories": [{"name": "CPU", "items": [{"name": "x", "cur": 100}]}], "meta": {}}
    tmp_prices(json.dumps(doc, ensure_ascii=False))
    prices, _ = A.load_builtin_data()
    assert prices["categories"][0]["items"][0]["name"] == "x"
    assert "load_error" not in prices["meta"]


def test_apply_live_prices_rejects_bad_containers():
    assert A.apply_live_prices([], {"items": {"x": {"cur": 1}}}) == 0
    assert A.apply_live_prices(None, {"items": {"x": {"cur": 1}}}) == 0
    assert A.apply_live_prices({"categories": []}, []) == 0
    assert A.apply_live_prices({"categories": [1, None]}, {"items": {}}) == 0


def test_apply_live_prices_normal_merge():
    prices = {"categories": [{"name": "CPU", "items": [{"name": "x", "cur": 100}]}], "meta": {}}
    live = {"items": {"x": {"cur": 120, "source": "ZOL", "fetched_at": "2026-12-08 10:00"}},
            "ok": 1, "total": 1}
    n = A.apply_live_prices(prices, live)
    assert n == 1
    assert prices["categories"][0]["items"][0]["cur"] == 120
    assert prices["meta"]["live_ok"] == 1


def test_history_append_is_batch(tmp_path, monkeypatch):
    monkeypatch.setattr(H, "history_path", lambda: str(tmp_path / "h.jsonl"))
    recs = [{"name": "n%d" % i, "price": 100 + i, "at": "2026-12-08 10:0%d" % i} for i in range(5)]
    assert H.append(recs) == 5
    lines = (tmp_path / "h.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 5
    for line in lines:
        json.loads(line)  # 每行都是完整 JSON，没有被截半


def test_history_append_failure_returns_zero(tmp_path, monkeypatch):
    monkeypatch.setattr(H, "history_path", lambda: str(tmp_path / "no" / "h.jsonl"))
    assert H.append([{"name": "x"}]) == 0


def test_pick_least_recent_reads_once(tmp_path, monkeypatch):
    path = tmp_path / "h.jsonl"
    path.write_text(
        "\n".join([
            json.dumps({"name": "a", "price": 1, "at": "2026-12-01 10:00"}),
            json.dumps({"name": "b", "price": 1, "at": "2026-12-07 10:00"}),
            json.dumps({"name": "a", "price": 2, "at": "2026-11-01 10:00"}),
        ]) + "\n", encoding="utf-8")
    monkeypatch.setattr(H, "history_path", lambda: str(path))
    order = H.pick_least_recent(["a", "b"], 2)
    assert order[0] == "a"      # a 最新是 12-01，比 b 的 12-07 更久
    assert order[1] == "b"
    assert H.last_at_map()["a"] == "2026-12-01 10:00"



# ---- 命令行生成报告：坏文件不能让 b.py 直接崩 ----
def test_build_report_load_survives_broken_files(tmp_path, monkeypatch):
    import build_report as B
    (tmp_path / "config.json").write_text("{broken", encoding="utf-8")
    (tmp_path / "prices.json").write_text("[1, 2]", encoding="utf-8")
    (tmp_path / "peripherals.json").write_text('{"peripherals": {"a": 1}}', encoding="utf-8")
    monkeypatch.setattr(B, "CONFIG_PATH", str(tmp_path / "config.json"))
    monkeypatch.setattr(B, "PRICES_PATH", str(tmp_path / "prices.json"))
    monkeypatch.setattr(B, "PERIPH_PATH", str(tmp_path / "peripherals.json"))
    cfg, prices, periphs = B.load()
    assert cfg is None
    assert prices["categories"] == []
    assert prices["meta"] == {}
    assert periphs == []


def test_build_report_load_filters_non_dict_periphs(tmp_path, monkeypatch):
    import build_report as B
    (tmp_path / "peripherals.json").write_text(
        '{"peripherals": [{"part": "\u7535\u6e90 850W", "spec": "850W"}, "x", 3]}',
        encoding="utf-8")
    monkeypatch.setattr(B, "PERIPH_PATH", str(tmp_path / "peripherals.json"))
    cfg, prices, periphs = B.load()
    assert len(periphs) == 1 and isinstance(periphs[0], dict)
    assert B.get_max_psu_watt(periphs) == 850
