# -*- coding: utf-8 -*-
"""天梯模块回归测试

覆盖：六类数据加载、搜索/筛选/排序、价格快照与快照年龄、基准成绩按 crosswalk 挂接、
收藏与联动对比规则、价格提醒（含无效目标价）、本机快照记录去重、详情文本口径。
"""
import os
import sys
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from tier.data import TierData, CATS, CAT_LABEL, SCORE_LABEL, detail_lines  # noqa: E402
from tier.store import TierStore  # noqa: E402


@pytest.fixture(scope="module")
def data():
    # 传空的本机目录：测试不读开发机 %APPDATA% 里的真实电商价/采集历史，保证可重复
    return TierData(ROOT, user_dir=tempfile.mkdtemp(prefix="pcinsight_tier_"))


def test_six_categories_loaded(data):
    assert data.load_errors == []
    expect = {"cpu": 509, "gpu": 513, "mbo": 406, "mem": 289, "psu": 249, "cooler": 150}
    for cat in CATS:
        assert len(data.rows(cat)) == expect[cat], cat
        assert CAT_LABEL[cat]


def test_rows_have_rank_and_name(data):
    for cat in CATS:
        for r in data.rows(cat)[:30]:
            assert isinstance(r["rank"], int)
            assert r["name"] and r["name"].strip() == r["name"]


def test_cpu_gpu_key_specs(data):
    cpu = data.find("cpu", "Intel Core i5-14600KF")
    assert cpu and cpu["cores"] == 14 and cpu["threads"] == 20 and cpu["boost"] == "5.3GHz"
    gpu = data.find("gpu", "GeForce RTX 5070 Ti")
    assert gpu and gpu["vram"] == "16GB" and gpu["memtype"] == "GDDR7"


def test_brands_derived_for_cpu_gpu(data):
    assert data.brands("cpu") == ["AMD", "Intel"]
    assert "NVIDIA" in data.brands("gpu")
    assert len(data.brands("psu")) > 10


def test_search_keyword_and_brand(data):
    hit = data.search("cpu", "14600")
    assert hit and all("14600" in r["name"] for r in hit)
    amd = data.search("cpu", "", "AMD")
    assert amd and all(data.row_brand(r) == "AMD" for r in amd)
    assert len(amd) < len(data.rows("cpu"))


def test_search_order_by_score_and_price(data):
    by_rank = data.search("gpu", "", "", order="rank")
    assert by_rank[0]["rank"] == 1
    by_score = data.search("gpu", "", "", order="score")
    scores = [r.get("score") or 0 for r in by_score]
    assert scores == sorted(scores, reverse=True)
    by_price = data.search("psu", "", "", order="price")
    first = data.price_of(by_price[0]["name"])
    assert first and first.get("price") == min(
        data.price_of(r["name"])["price"] for r in by_price if data.price_of(r["name"]))


def test_only_fav_filter(data):
    favs = {("cpu", "Intel Core i5-14600KF")}
    rows = data.search("cpu", "", "", only_fav=favs)
    assert [r["name"] for r in rows] == ["Intel Core i5-14600KF"]


def test_price_lookup_and_note(data):
    p = data.price_of("Intel Core i5-14600KF")
    # 具体数值随 data/prices.json 的采集更新会变，这里只断言「有价、口径与日期写清楚」
    assert p and isinstance(p["price"], int) and p["price"] > 100
    note = data.price_note(p)
    assert str(p["price"]) in note and "采集" in note
    # 采集来源必须写清是随包快照还是本机实时/行情库，不能一律标「离线快照」
    assert any(t in note for t in ("本机电商实时价", "本机行情库", "本机采集", "离线快照"))
    assert data.price_note(None).startswith("无价格快照")
    age = data.price_age(p)
    assert age is None or age >= 0


def test_price_missing_is_none_not_guess(data):
    assert data.price_of("这台机器不存在的型号 XZ-000") is None


def test_bench_attached_by_crosswalk(data):
    rows = data.bench_for("cpu", "Intel Core i5-14600KF")
    assert rows and all(r.get("score") for r in rows)
    ids = {r["benchmark_id"] for r in rows}
    assert "pm-cpu-single" in ids
    assert data.bench_for("cpu", "不存在的型号 YY-999") == []


def test_detail_lines_has_scope_and_no_none(data):
    txt = detail_lines(data.find("cpu", "Intel Core i5-14600KF"), data)
    assert "CPU Mark：858726" in txt
    assert "不是本机实测" in txt
    assert "不合成单一总分" in txt
    assert "None" not in txt
    assert "价格快照" in txt


def test_detail_gpu_uses_positioning_score(data):
    txt = detail_lines(data.find("gpu", "GeForce RTX 5070 Ti"), data)
    assert SCORE_LABEL["gpu"] + "：82.6" in txt


def test_store_fav_and_compare(tmp_path):
    st = TierStore(str(tmp_path))
    assert st.toggle_fav("cpu", "Intel Core i5-14600KF") is True
    assert st.is_fav("cpu", "Intel Core i5-14600KF")
    assert st.toggle_fav("cpu", "Intel Core i5-14600KF") is False
    assert st.favs() == []

    ok, msg = st.compare_add("cpu", "A")
    assert ok and "1/4" in msg
    ok, msg = st.compare_add("cpu", "A")
    assert not ok and "已在对比栏" in msg
    ok, msg = st.compare_add("gpu", "B")
    assert not ok and "跨类别" in msg
    for n in ("B0", "B1", "B2"):
        st.compare_add("cpu", n)
    ok, msg = st.compare_add("cpu", "B3")
    assert not ok and "已满" in msg
    st.compare_clear()
    assert st.compare() == []


def test_store_alert_rules(tmp_path):
    st = TierStore(str(tmp_path))
    ok, msg = st.set_alert("cpu", "X", "abc")
    assert not ok and "整数" in msg
    ok, msg = st.set_alert("cpu", "X", 0)
    assert not ok and "大于 0" in msg
    ok, msg = st.set_alert("cpu", "X", 1200)
    assert ok and st.alert_for("cpu", "X")["target"] == 1200
    st.log_alert("cpu", "X", 1150, 1200)
    assert st.log()[0]["price"] == 1150
    st.remove_alert("cpu", "X")
    assert st.alert_for("cpu", "X") is None


def test_store_snapshot_dedupe(tmp_path):
    st = TierStore(str(tmp_path))
    st.record_snapshot("X", 100, "2026-12-01", "京东")
    st.record_snapshot("X", 100, "2026-12-01", "京东")
    st.record_snapshot("X", 90, "2026-12-06", "京东")
    snaps = st.snapshots("X")
    assert len(snaps) == 2 and snaps[-1]["price"] == 90


def test_store_persists_and_reloads(tmp_path):
    st = TierStore(str(tmp_path))
    st.toggle_fav("gpu", "GeForce RTX 5070 Ti")
    st.set_alert("gpu", "GeForce RTX 5070 Ti", 3000)
    st2 = TierStore(str(tmp_path))
    assert st2.is_fav("gpu", "GeForce RTX 5070 Ti")
    assert st2.alert_for("gpu", "GeForce RTX 5070 Ti")["target"] == 3000
    assert st2.load_error == ""