# -*- coding: utf-8 -*-
"""DEV-270-004：HTML 评测报告引擎（scripts/report/）单元测试。

覆盖范围：文档完整性、空数据与缺失字段、主要硬件内容、评分一致性、
行情价格与来源标识、无脚本与图表完整、HTML 转义、UTF-8、保存路径兼容、
原有入口兼容、各代配置、异常输入、失败不破坏既有报告、模块边界。

原则：
- 只用 tests/support.py 的固定测试数据与 tmp_path，不碰用户真实配置与评测历史；
- 不写项目目录，不在项目里留任何产物；
- 评分/价格一律以既有引擎输出为准，不在测试里另算一套期望值。
"""
import inspect
import copy
import io
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import build_report as B                       # noqa: E402
import report as R                            # noqa: E402
import support                                # noqa: E402
from tier import pricemeta                    # noqa: E402

PRICES = support.load_prices()
TS = re.compile(r"生成时间 \d{4}-\d{2}-\d{2} \d{2}:\d{2}")


def no_ts(html):
    return TS.sub("生成时间 <TS>", html)


def build(cfg, prices, periphs, budget="不设限", usage="纯游戏"):
    """按生产调用链生成报告：evaluate → detect_bottleneck → gen_upgrade_plan → build_html"""
    rows = B.evaluate(cfg, periphs) if cfg else B.evaluate({}, periphs)
    bn = B.detect_bottleneck(rows)
    psu = B.get_max_psu_watt(periphs)
    plan = B.gen_upgrade_plan(cfg, prices, psu, budget=budget, usage=usage, periphs=periphs)
    html = B.build_html(cfg, prices, rows, bn, plan, psu, periphs, budget, usage)
    return html, rows, plan


def cfg_a():
    return support.CONFIGS["A"]["cfg"], support.base_periphs()


# ---------------------------------------------------------------- 文档完整性
def test_document_shell_complete():
    html, _, _ = build(cfg_a()[0], PRICES, cfg_a()[1])
    assert html.startswith('<!DOCTYPE html>\n<html lang="zh-CN"')
    assert html.rstrip().endswith("</html>")
    assert html.count("<body>") == 1 and html.count("</body>") == 1
    assert '<meta charset="UTF-8">' in html
    assert '<meta name="viewport"' in html
    assert "<title>电脑配置评测与升级报告</title>" in html
    assert 'rel="icon"' in html
    assert 'viewBox="0 0 440 330"' in html


def test_empty_data_still_renders_full_document():
    html = B.generate_html({}, {}, [])
    assert html.startswith("<!DOCTYPE html>")
    assert html.rstrip().endswith("</html>")
    assert "请先运行硬件检测" in html
    assert "行情库为空" in html
    assert len(html) > 8000
    assert "Traceback" not in html


def test_missing_field_variants_do_not_crash():
    per = support.base_periphs()
    for kind in ("cpu_unknown", "gpu_unknown", "mb_unknown", "ram_missing", "detect_incomplete"):
        html = B.generate_html(support.anomaly_cfg(kind), PRICES, per)
        assert html.rstrip().endswith("</html>"), kind
        assert "Traceback" not in html, kind
        assert len(html) > 15000, kind


def test_anomaly_gpu_without_kb_says_so():
    html = B.generate_html(support.anomaly_cfg("gpu_unknown"), PRICES, support.base_periphs())
    assert "型号未收录" in html
    assert "无法估算" in html


# ---------------------------------------------------------------- 硬件内容
def test_hardware_details_from_detection_only():
    cfg, per = cfg_a()
    html, _, _ = build(cfg, PRICES, per)
    for token in ("i5-12400F", "RTX 3060", "DDR4", "WD SN570 1TB", "PRIME B660M-K D4"):
        assert token in html, token
    assert "功耗测算与电源余量（估算）" in html
    assert "650W" in html                      # 电源额定来自外设库
    assert "≈90W" in html                      # 主板/内存/硬盘/风扇基础功耗
    assert "游戏帧率预估（2K 高画质 · 估算）" in html


def test_no_detected_config_is_stated_not_guessed():
    html = B.generate_html({}, PRICES, [])
    assert "未检测到配置（请先运行硬件检测）" in html
    assert "功耗测算与电源余量（估算）" not in html   # 没有配置就不编造功耗结论


# ---------------------------------------------------------------- 评分一致
def test_scores_match_evaluation_engine_exactly():
    cfg, per = cfg_a()
    html, rows, _ = build(cfg, PRICES, per)
    assert rows, "评分引擎不应在正常配置下返回空"
    for name, val, score, note, color in rows:
        assert f"{score:.1f}" in html, f"{name} 评分 {score:.1f} 未出现在报告"
        assert note in html or not note, f"{name} 评语丢失"
    assert html.count('class="bar"') == len(rows)


def test_radar_dimensions_match_title():
    cfg, per = cfg_a()
    html, rows, _ = build(cfg, PRICES, per)
    m = re.search(r"评分雷达图 · 核心(\d)维", html)
    assert m, "雷达卡片标题缺失"
    dims = html.count('font-size="12" text-anchor=')
    assert int(m.group(1)) == dims
    assert dims >= 4
    assert html.count("<polygon points=") >= 5      # 4 圈网格 + 1 数据多边形


# ---------------------------------------------------------------- 价格与行情
def test_price_values_and_source_labels_verbatim():
    prices = support.mock_prices()
    html, _, _ = build(cfg_a()[0], prices, cfg_a()[1])
    for token in ("¥2,500", "¥2,400", "¥3,000", "¥1,300", "¥1,250", "¥1,500"):
        assert token in html, token
    assert "模拟数据（非实时）" in html
    assert "内置基线" in html
    assert "硬件行情速览" in html


def test_live_zol_price_marked_realtime():
    prices = {"meta": {"updated": "2026-12-01"}, "categories": [{"name": "显卡", "items": [
        {"name": "RTX 4090", "cur": 15999, "low": 14999, "high": 18999, "trend": "涨",
         "status": "在售", "source": "中关村在线 ZOL", "link": "https://example.invalid/x",
         "live_fetched_at": "2026-12-01 10:00"}]}]}
    html, _, _ = build(cfg_a()[0], prices, cfg_a()[1])
    assert "<b style=\"color:#c3cbdb;font-weight:600;\">中关村在线</b>" in html
    assert "ZOL 实时" in html
    assert "¥15,999" in html


def test_price_position_and_stars_follow_position():
    low_item = {"name": "低位卡", "cur": 1000, "low": 1000, "high": 2000,
                "trend": "跌", "status": "在售", "source": "内置", "link": "#"}
    high_item = {"name": "高位卡", "cur": 2000, "low": 1000, "high": 2000,
                 "trend": "涨", "status": "在售", "source": "内置", "link": "#"}
    prices = {"meta": {}, "categories": [{"name": "显卡", "items": [low_item, high_item]}]}
    html, _, _ = build(cfg_a()[0], prices, cfg_a()[1])
    assert "★★★★★" in html and "历史低位，推荐入手" in html
    assert "★☆☆☆☆" in html and "高位，不建议现在买" in html
    assert "现价位置 0%" in html and "现价位置 100%" in html
    assert 'class="num up"' in html and 'class="num down"' in html


def test_price_missing_fields_degrade_without_crash():
    """缺 source/link/trend 时不崩：来源显示 —，比价回落到 #。

    缺 cur/low/high 的展示口径自 DEV-270-004A 起为 —（原先回退 ¥0），
    专项断言见 tests/test_report_price_missing.py；本用例只锁「不崩 + 结构在」。
    """
    prices = {"meta": {}, "categories": [{"name": "显卡", "items": [
        {"name": "无来源卡", "cur": None, "low": None, "high": None}]}]}
    html, _, _ = build(cfg_a()[0], prices, cfg_a()[1])
    assert "无来源卡" in html
    assert 'href="#"' in html
    assert '<span class="dim">内置基线</span>' in html


def test_unknown_price_never_substituted():
    """没匹配到价格的型号不允许显示成别的型号的价格。"""
    prices = {"meta": {}, "categories": [{"name": "显卡", "items": [
        {"name": "已知卡", "cur": 8888, "low": 8000, "high": 9000,
         "trend": "—", "status": "在售", "source": "内置", "link": "#"}]}]}
    html, _, _ = build(cfg_a()[0], prices, cfg_a()[1])
    assert "¥8,888" in html
    assert "未知卡" not in html


def test_dev_270_003_price_semantics_unchanged():
    """DEV-270-003 的价格性质口径仍在：参考/店铺/成交/待核实 + 超期星标。"""
    for ptype, tag in (("media_reference", "参考"), ("retail_listing", "店铺"),
                       ("retail_actual", "成交"), ("unknown", "待核")):
        assert pricemeta.cell_text({"price": 334, "price_type": ptype}) == "334 元·%s" % tag
    assert pricemeta.cell_text({"price": 334, "price_type": "media_reference"}, age=45) == "334 元·参考*"
    assert pricemeta.nature_text({"price_type": "media_reference"}) == "媒体参考价"
    assert pricemeta.nature_text({"price_type": "retail_listing"}) == "店铺挂牌价"
    assert pricemeta.nature_text({"price_type": "retail_actual"}) == "成交记录价"
    assert pricemeta.nature_text({"price_type": "unknown"}) == "来源待核实"


def test_report_does_not_consume_tier_cell_format():
    """报告页价格来自 data/prices.json，不消费天梯页的「334 元·参考」单元格格式。

    若后续轮次把天梯价格性质并入报告，需要先改这条断言（有意变更，不做静默兼容）。
    """
    html, _, _ = build(cfg_a()[0], PRICES, cfg_a()[1])
    assert "元·参考" not in html
    assert "元·店铺" not in html
    assert "元·成交" not in html
    assert "元·待核" not in html


# ---------------------------------------------------------------- 样式与脚本
def test_no_javascript_and_css_complete():
    html, _, _ = build(cfg_a()[0], PRICES, cfg_a()[1])
    assert "<script" not in html.lower()
    assert "cdn.jsdelivr.net" not in html
    assert "echarts" not in html.lower()
    for css in ("* { box-sizing:border-box; }", ".card {", ".pt a, .plan-item a {",
                "@media(max-width:640px)", ".rs-bar i {", "#radar-chart { width:100%; height:300px; }"):
        assert css in html, css


def test_interaction_links_preserved():
    prices = {"meta": {}, "categories": [{"name": "显卡", "items": [
        {"name": "链接卡", "cur": 1000, "low": 900, "high": 1200,
         "trend": "—", "status": "", "source": "内置", "link": "https://example.invalid/p"}]}]}
    html, _, _ = build(cfg_a()[0], prices, cfg_a()[1])
    assert '<a href="https://example.invalid/p" target="_blank">比价</a>' in html


# ---------------------------------------------------------------- 转义与编码
def test_html_escaping_blocks_injection():
    cfg = copy.deepcopy(support.CONFIGS["A"]["cfg"])
    cfg["cpu"]["name"] = "<script>alert('cpu')</script>"
    cfg["motherboard"]["product"] = "</td><td>注入"
    cfg["os"]["name"] = "Windows <img src=x onerror=alert(1)>"
    prices = {"meta": {}, "categories": [{"name": "<script>alert('c')</script>", "items": [
        {"name": "<b onmouseover=alert(1)>X</b>", "cur": 1000, "low": 900, "high": 1100,
         "trend": "<i>涨</i>", "status": "<u>s</u>", "source": "<script>s</script>",
         "link": 'javascript:alert(1)" onmouseover="x'}]}]}
    html, _, _ = build(cfg, prices, cfg_a()[1])
    assert "<script>alert" not in html
    assert "<img src=x" not in html
    assert "&lt;script&gt;alert(&#x27;cpu&#x27;)&lt;/script&gt;" in html
    assert "&lt;b onmouseover=alert(1)&gt;X&lt;/b&gt;" in html
    assert 'javascript:alert(1)" onmouseover="x' not in html
    assert "&quot; onmouseover=&quot;x" in html


def test_chinese_and_utf8_roundtrip(tmp_path):
    html, _, _ = build(cfg_a()[0], PRICES, cfg_a()[1])
    p = tmp_path / "报告.html"
    p.write_text(html, encoding="utf-8")
    raw = p.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf"), "报告文件不应带 BOM"
    assert p.read_text(encoding="utf-8") == html
    assert "当前配置评测" in p.read_text(encoding="utf-8")


# ---------------------------------------------------------------- 保存与入口
def test_output_path_unchanged():
    assert B.OUT_PATH.endswith(os.path.join("output", "电脑配置评测与升级报告.html"))
    assert os.path.dirname(B.OUT_PATH) == os.path.join(B.BASE, "output")


def test_main_writes_report_and_opens_browser(tmp_path, monkeypatch):
    out = tmp_path / "电脑配置评测与升级报告.html"
    opened = []
    cfg, per = cfg_a()
    monkeypatch.setattr(B, "OUT_PATH", str(out))
    monkeypatch.setattr(B, "load", lambda: (cfg, PRICES, per))
    monkeypatch.setattr(B.webbrowser, "open", lambda *a, **k: opened.append(a))
    B.main()
    assert out.exists()
    text = out.read_text(encoding="utf-8")
    assert text.startswith("<!DOCTYPE html>")
    assert "i5-12400F" in text
    assert len(opened) == 1


def test_generation_failure_keeps_previous_report_intact(tmp_path, monkeypatch):
    out = tmp_path / "电脑配置评测与升级报告.html"
    out.write_text("OLD-REPORT", encoding="utf-8")
    cfg, per = cfg_a()
    monkeypatch.setattr(B, "OUT_PATH", str(out))
    monkeypatch.setattr(B, "load", lambda: (cfg, PRICES, per))

    def boom(*a, **k):
        raise RuntimeError("模拟渲染失败")

    monkeypatch.setattr(B, "generate_html", boom)
    with pytest.raises(RuntimeError):
        B.main()
    assert out.read_text(encoding="utf-8") == "OLD-REPORT"
    assert [p.name for p in tmp_path.iterdir()] == ["电脑配置评测与升级报告.html"]


def test_public_entry_compatible():
    sig = inspect.signature(B.build_html)
    params = list(sig.parameters)
    assert params == ["cfg", "prices", "rows", "bottleneck", "plan", "psu_watt",
                      "periphs", "budget", "usage"]
    assert sig.parameters["budget"].default == "不设限"
    assert sig.parameters["usage"].default == "纯游戏"

    cfg, per = cfg_a()
    rows = B.evaluate(cfg, per)
    bn = B.detect_bottleneck(rows)
    psu = B.get_max_psu_watt(per)
    plan = B.gen_upgrade_plan(cfg, PRICES, psu, periphs=per)
    a = B.build_html(cfg, PRICES, rows, bn, plan, psu, per)
    b = B.generate_html(cfg, PRICES, per)
    c = R.render_report(cfg, PRICES, rows, bn, plan, psu, per, services=B._report_services())
    assert no_ts(a) == no_ts(b) == no_ts(c)


def test_render_is_deterministic():
    cfg, per = cfg_a()
    first = no_ts(B.generate_html(cfg, PRICES, per))
    second = no_ts(B.generate_html(cfg, PRICES, per))
    assert first == second


def test_all_configs_render():
    for key in sorted(support.CONFIGS):
        c = support.CONFIGS[key]
        with pytest.MonkeyPatch.context():
            html = B.generate_html(c["cfg"], PRICES, c["periphs"])
        assert len(html) > 20000, key
        assert c["cfg"]["cpu"]["name"] in html, key
        assert html.rstrip().endswith("</html>"), key


def test_render_creates_no_files_in_project(tmp_path, monkeypatch):
    out_dir = tmp_path / "output"
    monkeypatch.setattr(B, "OUT_PATH", str(out_dir / "x.html"))
    before = set(os.listdir(os.path.join(B.BASE, "output"))) if os.path.isdir(os.path.join(B.BASE, "output")) else set()
    B.generate_html(*cfg_a()[:1], PRICES, cfg_a()[1])
    after = set(os.listdir(os.path.join(B.BASE, "output"))) if os.path.isdir(os.path.join(B.BASE, "output")) else set()
    assert before == after
    assert not out_dir.exists()


# ---------------------------------------------------------------- 章节组合
def test_plan_sections_present_with_plan():
    cfg, per = cfg_a()
    html, _, plan = build(cfg, PRICES, per)
    assert plan, "该配置应能生成升级方案"
    assert "推荐升级方案" in html
    assert "整机推荐配置单" in html
    parts = {it["part"] for it in plan[0].get("items", [])}
    if parts & {"CPU", "显卡"}:
        assert "升级前后对比" in html
    assert "核心结论" in html


def test_empty_plan_explains_reason():
    cfg, per = cfg_a()
    html, _, plan = build(cfg, {"categories": [], "meta": {}}, per, budget="1")
    assert not plan
    assert "核心结论" in html
    assert "行情库为空或推荐配置生成失败" in html


def test_snapshot_section_uses_snapshot_dir(tmp_path, monkeypatch):
    import json as _json
    monkeypatch.setattr(B, "SNAP_DIR", str(tmp_path))
    for i, cpu in enumerate(("旧CPU", "中CPU")):
        (tmp_path / f"snap_2026110{i+1}_0900.json").write_text(
            _json.dumps({"cpu": {"name": cpu}, "gpu": []}), encoding="utf-8")
    html = B.generate_html(cfg_a()[0], PRICES, cfg_a()[1])
    assert "配置快照对比（上次：20261101）" in html
    assert "旧CPU" in html


def test_peripheral_sections_render():
    cfg = support.CONFIGS["H"]["cfg"]
    per = support.CONFIGS["H"]["periphs"]
    html = B.generate_html(cfg, PRICES, per)
    assert "装机进度看板" in html
    assert ("散热器状态与兼容核对" in html) or ("散热器兼容性检测" in html)
    assert "二手残值估算（升级可回收）" in html
    assert "目标配置总览" in html


# ---------------------------------------------------------------- 模块边界
def test_report_package_has_no_back_dependency():
    pkg = os.path.join(ROOT, "scripts", "report")
    for name in sorted(os.listdir(pkg)):
        if not name.endswith(".py"):
            continue
        src = io.open(os.path.join(pkg, name), encoding="utf-8").read()
        assert not re.search(r"^\s*(import|from)\s+build_report", src, re.M), name


def test_build_html_is_thin_coordinator():
    src = io.open(os.path.join(ROOT, "scripts", "build_report.py"), encoding="utf-8").read()
    start = src.index("def build_html(")
    end = src.index("def generate_html(")
    body = src[start:end]
    assert len(body.splitlines()) <= 25, "build_html 应只剩兼容入口，不应再承担渲染职责"
    assert "render_report(" in body


def test_engine_modules_export_expected_sections():
    from report import model as M
    from report import layout as L
    from report import sections_eval, sections_hardware, sections_plan, sections_price, sections_system
    assert hasattr(M, "ReportModel")
    assert hasattr(L, "render_document")
    for mod in (sections_price, sections_eval, sections_hardware, sections_plan, sections_system):
        assert inspect.ismodule(mod)
    assert hasattr(sections_price, "render")
    assert hasattr(sections_eval, "radar")
    assert hasattr(sections_hardware, "power_section")
    assert hasattr(sections_plan, "upgrade_compare")
    assert hasattr(sections_system, "conclusion")