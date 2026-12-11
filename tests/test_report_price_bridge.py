# -*- coding: utf-8 -*-
"""DEV-270-004B：人工审核桥接表（data/report_price_bridge.json）专项测试。

规则（阶段 B 已裁定）：
- 桥接表只提供并列参考证据，不替换报告原价、不改来源、不参与排序/性价比/预算/总价；
- 记录必须齐备 report_name / report_cat / tier_key / price_scope / reason / reviewed，
  枚举或日期非法、缺审核理由、同名重复 → 整条忽略，并留下可诊断信息；
- 表为空时报告不得虚构对照（不发散、不猜同款）；
- 缺文件/坏 JSON 只降级为「无对照」，不让报告崩。

原则：桥接表一律写到 tmp_path，不碰项目 data/ 下的真实文件。
"""
import json
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import build_report as B                       # noqa: E402
import support                                 # noqa: E402
from report import model as M                  # noqa: E402
from report.model import ReportModel           # noqa: E402

PRICES = support.load_prices()
BASE = {"trend": "—", "status": "在售", "source": "内置", "link": "#"}
GOOD = {
    "report_name": "RTX 5060 8G",
    "report_cat": "显卡",
    "tier_key": "GeForce RTX 5060",
    "price_scope": "family",
    "reason": "人工复核：同芯片同显存档位，仅作量级参考",
    "reviewed": "2026-12-11",
    "evidence_price": 2499,
    "evidence_price_type": "media_reference",
    "evidence_source": "ZOL",
    "evidence_date": "2026-11-30",
}


def item(name, **kw):
    d = {"name": name}
    d.update(BASE)
    d.update(kw)
    return d


def cfg_a():
    return support.CONFIGS["A"]["cfg"], support.base_periphs()


def write_bridge(tmp_path, bridges, name="bridge.json"):
    p = tmp_path / name
    p.write_text(json.dumps({"_meta": {"version": "test"}, "bridges": bridges},
                            ensure_ascii=False), encoding="utf-8")
    return p


def build_with(tmp_path, bridges, prices=None, monkeypatch=None):
    """把桥接表指到 tmp_path 后生成报告；bridges=None 表示不写文件（模拟缺文件）。"""
    cfg, per = cfg_a()
    prices = prices or {"meta": {}, "categories": [{"name": "显卡", "items": [
        item("RTX 5060 8G", cur=2300, low=2199, high=3482)]}]}
    p = write_bridge(tmp_path, bridges) if bridges is not None else (tmp_path / "missing.json")
    monkeypatch.setattr(M, "bridge_path", lambda: str(p))
    rows = B.evaluate(cfg, per)
    bn = B.detect_bottleneck(rows)
    psu = B.get_max_psu_watt(per)
    plan = B.gen_upgrade_plan(cfg, prices, psu, periphs=per)
    html = B.build_html(cfg, prices, rows, bn, plan, psu, per)
    return html, plan


def model_with(tmp_path, bridges, monkeypatch, prices=None):
    cfg, per = cfg_a()
    prices = prices or {"meta": {}, "categories": [{"name": "显卡", "items": [
        item("RTX 5060 8G", cur=2300, low=2199, high=3482)]}]}
    p = write_bridge(tmp_path, bridges) if bridges is not None else (tmp_path / "missing.json")
    monkeypatch.setattr(M, "bridge_path", lambda: str(p))
    rows = B.evaluate(cfg, per)
    return ReportModel(cfg, prices, rows, B.detect_bottleneck(rows),
                       B.gen_upgrade_plan(cfg, prices, B.get_max_psu_watt(per), periphs=per),
                       B.get_max_psu_watt(per), per, "不设限", "纯游戏", B._report_services())


def rows_of(html):
    sec = html.split("硬件行情速览", 1)[1].split('<div class="banner">', 1)[0]
    out = []
    for tr in re.findall(r"<tr>(.*?)</tr>", sec, re.S):
        cells = [re.sub(r"<[^>]+>", "", c).strip()
                 for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if cells:
            out.append(cells)
    return out


def plan_section(html):
    return html.split("推荐升级方案", 1)[1].split("整机推荐配置单", 1)[0]


# ---------------------------------------------------------------- 仓库自带桥接表
def test_shipped_bridge_table_is_empty_and_valid():
    path = os.path.join(ROOT, "data", "report_price_bridge.json")
    with open(path, encoding="utf-8-sig") as f:
        doc = json.load(f)
    assert doc.get("bridges") == []
    assert doc["_meta"]["record_count"] == 0


def test_repo_bridge_loads_without_errors():
    cfg, per = cfg_a()
    prices = {"meta": {}, "categories": [{"name": "显卡", "items": [
        item("RTX 5060 8G", cur=2300)]}]}
    rows = B.evaluate(cfg, per)
    m = ReportModel(cfg, prices, rows, B.detect_bottleneck(rows),
                    B.gen_upgrade_plan(cfg, prices, B.get_max_psu_watt(per), periphs=per),
                    B.get_max_psu_watt(per), per, "不设限", "纯游戏", B._report_services())
    assert m.bridge_errors == []
    assert m.bridge_map == {}


# ---------------------------------------------------------------- 空表 / 缺文件
def test_empty_bridge_produces_no_fake_comparison(tmp_path, monkeypatch):
    html, _ = build_with(tmp_path, [], monkeypatch=monkeypatch)
    assert "已审核同款对照：" not in html
    assert rows_of(html)[0][1] == "¥2,300"


def test_missing_bridge_file_is_diagnosed_not_fatal(tmp_path, monkeypatch):
    html, _ = build_with(tmp_path, None, monkeypatch=monkeypatch)
    m = model_with(tmp_path, None, monkeypatch)
    assert m.bridge_map == {}
    assert m.bridge_errors and "report_price_bridge.json" in m.bridge_errors[0]
    assert "已审核同款对照：" not in html


def test_broken_json_is_diagnosed(tmp_path, monkeypatch):
    p = tmp_path / "broken.json"
    p.write_text("{ not json", encoding="utf-8")
    monkeypatch.setattr(M, "bridge_path", lambda: str(p))
    cfg, per = cfg_a()
    prices = {"meta": {}, "categories": [{"name": "显卡", "items": [item("RTX 5060 8G", cur=2300)]}]}
    rows = B.evaluate(cfg, per)
    m = ReportModel(cfg, prices, rows, B.detect_bottleneck(rows),
                    B.gen_upgrade_plan(cfg, prices, B.get_max_psu_watt(per), periphs=per),
                    B.get_max_psu_watt(per), per, "不设限", "纯游戏", B._report_services())
    assert m.bridge_map == {}
    assert any("读取失败" in e for e in m.bridge_errors)


# ---------------------------------------------------------------- 合法记录 = 并列证据
def test_valid_bridge_is_parallel_evidence_only(tmp_path, monkeypatch):
    html, _ = build_with(tmp_path, [GOOD], monkeypatch=monkeypatch)
    row = rows_of(html)[0]
    assert row[1] == "¥2,300"                      # 原价不变
    assert "性质未标注" in row[7]                   # 性质仍按条目自身字段
    assert "媒体参考价" not in row[7].split("已审核同款对照")[0]
    assert "已审核同款对照" in row[7]
    assert "¥2,499" in row[7] and row[7].count("媒体参考价") == 1
    assert "不参与原价与总价" in row[7]


def test_bridge_without_evidence_shows_pair_only(tmp_path, monkeypatch):
    rec = dict(GOOD)
    for k in ("evidence_price", "evidence_price_type", "evidence_source", "evidence_date"):
        rec.pop(k)
    html, _ = build_with(tmp_path, [rec], monkeypatch=monkeypatch)
    assert "已审核同款对照：GeForce RTX 5060" in html
    assert "未附价格快照" in html


def test_bridge_does_not_change_price_order_or_plan(tmp_path, monkeypatch):
    prices = {"meta": {}, "categories": [{"name": "显卡", "items": [
        item("RTX 5060 8G", cur=2300, low=2199, high=3482),
        item("RTX 5070 12G", cur=5299, low=4599, high=7199)]}]}
    plain, plan_a = build_with(tmp_path, [], prices, monkeypatch=monkeypatch)
    withb, plan_b = build_with(tmp_path, [GOOD], prices, monkeypatch=monkeypatch)
    assert [r[0] for r in rows_of(plain)] == [r[0] for r in rows_of(withb)]
    assert [[c for c in r[1:7]] for r in rows_of(plain)] == \
           [[c for c in r[1:7]] for r in rows_of(withb)]
    assert [p["total"] for p in plan_a] == [p["total"] for p in plan_b]
    assert plan_section(plain).replace("价格性质：方案条目未带结构化性质字段，标注为性质未标注；总价按报告行情原价相加，不区分价格性质。", "") == \
           plan_section(withb).replace("价格性质：方案条目未带结构化性质字段，标注为性质未标注；总价按报告行情原价相加，不区分价格性质。", "")


def test_bridge_does_not_change_html_outside_source_cell(tmp_path, monkeypatch):
    plain, _ = build_with(tmp_path, [], monkeypatch=monkeypatch)
    withb, _ = build_with(tmp_path, [GOOD], monkeypatch=monkeypatch)
    a = [r[:7] + [r[7].replace("已审核同款对照", "")] for r in rows_of(plain)]
    b = [r[:7] for r in rows_of(withb)]
    assert [[c for c in r[:7]] for r in a] == b


# ---------------------------------------------------------------- 非法记录被忽略
@pytest.mark.parametrize("field,value,expect", [
    ("reason", "", "审核理由"),
    ("reason", "   ", "审核理由"),
    ("reviewed", "", "reviewed"),
    ("reviewed", "2026/12/11", "reviewed"),
    ("price_scope", "kit", "price_scope"),
    ("report_cat", "固态硬盘", "report_cat"),
    ("tier_key", "", "report_name/report_cat/tier_key"),
    ("report_name", "", "report_name/report_cat/tier_key"),
])
def test_invalid_bridge_records_are_ignored(tmp_path, monkeypatch, field, value, expect):
    rec = dict(GOOD)
    rec[field] = value
    m = model_with(tmp_path, [rec], monkeypatch)
    assert m.bridge_map == {}
    assert any(expect in e for e in m.bridge_errors), m.bridge_errors


@pytest.mark.parametrize("patch", [
    {"evidence_price": -1},
    {"evidence_price": 0},
    {"evidence_price": "2499"},
    {"evidence_price": float("nan")},
    {"evidence_price_type": "媒体价"},
    {"evidence_price_type": ""},
    {"evidence_date": "2026/11/30"},
])
def test_invalid_evidence_is_ignored(tmp_path, monkeypatch, patch):
    rec = dict(GOOD)
    rec.update(patch)
    m = model_with(tmp_path, [rec], monkeypatch)
    assert m.bridge_map == {}


def test_duplicate_entries_are_all_dropped(tmp_path, monkeypatch):
    m = model_with(tmp_path, [GOOD, dict(GOOD)], monkeypatch)
    assert m.bridge_map == {}
    assert any("同名重复" in e for e in m.bridge_errors)


def test_non_dict_entry_is_ignored(tmp_path, monkeypatch):
    m = model_with(tmp_path, ["RTX 5060 8G"], monkeypatch)
    assert m.bridge_map == {}
    assert any("不是对象" in e for e in m.bridge_errors)


def test_bridge_root_not_object(tmp_path, monkeypatch):
    p = tmp_path / "list.json"
    p.write_text("[]", encoding="utf-8")
    monkeypatch.setattr(M, "bridge_path", lambda: str(p))
    cfg, per = cfg_a()
    prices = {"meta": {}, "categories": [{"name": "显卡", "items": [item("RTX 5060 8G", cur=2300)]}]}
    rows = B.evaluate(cfg, per)
    m = ReportModel(cfg, prices, rows, B.detect_bottleneck(rows),
                    B.gen_upgrade_plan(cfg, prices, B.get_max_psu_watt(per), periphs=per),
                    B.get_max_psu_watt(per), per, "不设限", "纯游戏", B._report_services())
    assert m.bridge_map == {}
    assert any("顶层不是对象" in e for e in m.bridge_errors)