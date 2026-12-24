# -*- coding: utf-8 -*-
"""各目录页面的纯逻辑测试：筛选、CSV、状态改写、导出文本。

这些函数被界面按钮直接调用，所以这里只断言"可观察的输出"，
不涉及 Tk，也不联网。
"""
import csv
import io
import os
import sys

import pytest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))

import page_actions as pa  # noqa: E402


# ---------------------------------------------------------------- CSV
class TestCsv:
    def test_header_and_rows(self):
        text = pa.csv_text(("a", "b"), [(1, 2), ("三", "四")])
        rows = list(csv.reader(io.StringIO(text)))
        assert rows == [["a", "b"], ["1", "2"], ["三", "四"]]

    def test_none_becomes_empty(self):
        text = pa.csv_text(("a", "b"), [(None, "x")])
        assert list(csv.reader(io.StringIO(text)))[1] == ["", "x"]

    def test_commas_and_quotes_are_escaped(self):
        text = pa.csv_text(("型号",), [('RTX 5070 Ti, 16G "OC"',)])
        rows = list(csv.reader(io.StringIO(text)))
        assert rows[1][0] == 'RTX 5070 Ti, 16G "OC"'

    def test_crlf_line_endings(self):
        assert "\r\n" in pa.csv_text(("a",), [(1,)])

    def test_write_csv_has_bom_for_excel(self, tmp_path):
        path = tmp_path / "x.csv"
        pa.write_csv(str(path), ("a",), [("中",)])
        raw = path.read_bytes()
        assert raw.startswith(b"\xef\xbb\xbf")
        assert "中" in raw.decode("utf-8-sig")


# ---------------------------------------------------------------- 行情
def _item(**kw):
    base = {"name": "RTX 5070 Ti 16G", "cur": 6999, "low": 6199, "high": 8999,
            "trend": "跌", "status": "2K 高刷", "source": "ZOL", "link": ""}
    base.update(kw)
    return base


def _prices():
    return {"categories": [
        {"name": "显卡", "items": [_item(), _item(name="RTX 5060 8G", cur=2699)]},
        {"name": "CPU", "items": [_item(name="i5-14600KF", cur=1899, status="中高端")]},
    ]}


class TestPriceFilter:
    def test_all_by_default(self):
        assert len(pa.price_items(_prices())) == 3

    def test_category_filter(self):
        pairs = pa.price_items(_prices(), "CPU")
        assert [p[1]["name"] for p in pairs] == ["i5-14600KF"]

    def test_keyword_matches_name_and_status(self):
        assert len(pa.price_items(_prices(), keyword="5070")) == 1
        assert len(pa.price_items(_prices(), keyword="中高端")) == 1
        assert len(pa.price_items(_prices(), keyword="不存在的")) == 0

    def test_keyword_is_case_insensitive(self):
        assert len(pa.price_items(_prices(), keyword="rtx")) == 2

    def test_only_live_uses_live_marker(self):
        prices = _prices()
        prices["categories"][0]["items"][0]["live_fetched_at"] = "2026-12-22 10:00"
        assert len(pa.price_items(prices, only_live=True)) == 1

    def test_only_live_accepts_shop_price(self):
        prices = _prices()
        prices["categories"][1]["items"][0]["shop"] = {"jd": {"price": 1859}}
        pairs = pa.price_items(prices, only_live=True)
        assert [p[1]["name"] for p in pairs] == ["i5-14600KF"]

    def test_only_live_rejects_baseline(self):
        assert pa.price_items(_prices(), only_live=True) == []

    def test_category_list(self):
        assert pa.price_categories(_prices()) == ["显卡", "CPU"]

    def test_missing_prices_is_empty_not_error(self):
        assert pa.price_items(None) == []
        assert pa.price_categories({}) == []


class TestPriceRows:
    def test_rows_follow_headers(self):
        rows = pa.price_rows(pa.price_items(_prices(), "CPU"))
        assert rows[0][:3] == ("CPU", "i5-14600KF", 1899)
        assert len(rows[0]) == len(pa.PRICE_HEADERS)

    def test_rows_blank_instead_of_none(self):
        """新增条目没有历史样本时 low/high 是 None，导出不能变成字符串 "None"。"""
        it = {"name": "RTX 5090 32G", "cur": 24399, "low": None, "high": None,
              "trend": "新", "source": "ZOL参考报价"}
        rows = pa.price_rows([("显卡", it)])
        assert rows[0][3] == "" and rows[0][4] == ""
        assert all("None" not in str(cell) for cell in rows[0])

    def test_rows_blank_cur(self):
        rows = pa.price_rows([("电源", {"name": "某电源", "cur": None})])
        assert rows[0][2] == ""

    def test_detail_text_keeps_basis_and_warning(self):
        text = pa.price_detail_text("显卡", _item(price_basis="ZOL参考报价",
                                                live_fetched_at="2026-12-22 10:00"))
        assert "现价：6,999 元" in text
        assert "历史最低：6,199 元" in text
        assert "口径：ZOL参考报价" in text
        assert "不是市价承诺" in text

    def test_detail_text_without_price_shows_dash(self):
        text = pa.price_detail_text("显卡", {"name": "某型号", "cur": None})
        assert "现价：—" in text

    def test_link_prefers_live_url(self):
        assert pa.price_link({"live_url": "https://a", "link": "https://b"}) == "https://a"
        assert pa.price_link({"link": "https://b"}) == "https://b"
        assert pa.price_link({}) == ""

    def test_history_text_empty(self):
        assert "还没有本机历史价样本" in pa.price_history_text("RTX 5070 Ti", [])

    def test_history_text_lists_latest(self):
        recs = [("2026-12-20 10:00", 7100, "zol-ref"), ("2026-12-21 10:00", 6999, "zol-ref")]
        text = pa.price_history_text("RTX 5070 Ti", recs)
        assert "6,999 元" in text
        assert "最近 2 条" in text


# ---------------------------------------------------------------- 装机进度
class TestPartState:
    def test_base_name_strips_state_and_suffix(self):
        assert pa.base_part_name("散热器 待装机") == "散热器"
        assert pa.base_part_name("硬盘(待装)") == "硬盘"
        assert pa.base_part_name("电源(已装)") == "电源"
        assert pa.base_part_name("") == "部件"

    @pytest.mark.parametrize("state", pa.PART_STATES)
    def test_set_state_roundtrip(self, state):
        new = pa.set_part_state("散热器 待装机", state)
        assert pa.base_part_name(new) == "散热器"
        if state == "在役":
            assert new == "散热器"

    def test_set_state_replaces_old_state(self):
        assert pa.set_part_state("硬盘(待装)", "已退役") == "硬盘 已退役"

    def test_set_state_rejects_unknown(self):
        with pytest.raises(ValueError):
            pa.set_part_state("显卡", "在用中")

    def test_status_rows_marks_system_parts_readonly(self):
        rows = pa.status_rows([("CPU(在用)", "i5-14600KF", "使用中", "#fff"),
                               ("散热", "EL125", "待装机", "#ffb45c")])
        assert rows[0][3].startswith("只读")
        assert rows[1][3].startswith("可改")

    def test_status_counts(self):
        assert pa.status_counts([("a", "m", "待装机", ""), ("b", "n", "待装机", ""),
                                 ("c", "o", "备用", "")]) == {"待装机": 2, "备用": 1}


# ---------------------------------------------------------------- 升级方案
class TestPlanExport:
    PLAN = [{"title": "显卡升级", "budget": "8000以内",
             "items": [{"part": "显卡", "model": "RTX 5070 Ti", "price": 6999},
                       {"part": "电源", "model": "850W", "price": None, "est": True}],
             "note": "电源需 850W 以上"}]

    def test_rows_price_dash_and_basis(self):
        rows = pa.plan_rows(self.PLAN)
        assert rows[0][4] == 6999
        assert rows[1][4] == "—"
        assert rows[1][5] == "估算"

    def test_markdown_table_and_note(self):
        md = pa.plan_markdown(self.PLAN, meta="预算：8000以内", note="价格为参考价")
        assert "## 显卡升级（预算 8000以内）" in md
        assert "| 显卡 | RTX 5070 Ti | 6,999 元 | 采集/基线 |" in md
        assert "> 电源需 850W 以上" in md
        assert md.endswith("\n")

    def test_empty_plan_explains_itself(self):
        md = pa.plan_markdown([], meta="")
        assert "整机已成型" in md


# ---------------------------------------------------------------- 数据库 / 评测
class TestDbPerf:
    def test_db_rows_pad_short_values(self):
        rows = pa.db_rows_from_tree([("14600KF", "Intel")])
        assert len(rows[0]) == len(pa.DB_HEADERS)
        assert rows[0][4] == ""

    def test_db_count_text_empty(self):
        text = pa.db_count_text([], "5070", "GPU")
        assert "没有匹配项" in text

    def test_db_count_text_counts_categories(self):
        rows = [("14600KF", "Intel", "CPU"), ("5070 Ti", "NVIDIA", "GPU")]
        text = pa.db_count_text(rows, "50", "全部")
        assert "命中 2 条" in text and "CPU 1" in text and "GPU 1" in text

    def test_perf_summary_text_assembles_blocks(self):
        text = pa.perf_summary_text("CPU…", "数据完整度 高", "基准数据…",
                                    ["CPU Cinebench：1200"], ["显卡是短板"], ["游戏：可 2K"])
        assert "【性能评测结论】" in text
        assert "瓶颈分析：" in text
        assert "适用场景：" in text
        assert "缺数据保持未知" in text

    def test_perf_summary_text_skips_empty_blocks(self):
        text = pa.perf_summary_text("只有结论", "", "", [], [], [])
        assert "瓶颈分析" not in text
        assert text.startswith("【性能评测结论】")

# ---------------------------------------------------------------- 行情排序
class TestPriceSort:
    def test_default_keeps_library_order(self):
        pairs = pa.price_items(_prices(), sort="默认")
        assert [p[1]["name"] for p in pairs] == ["RTX 5070 Ti 16G", "RTX 5060 8G", "i5-14600KF"]

    def test_price_asc_within_category(self):
        pairs = pa.price_items(_prices(), sort="价格低→高")
        assert [p[1]["name"] for p in pairs] == ["RTX 5060 8G", "RTX 5070 Ti 16G", "i5-14600KF"]

    def test_price_desc_within_category(self):
        pairs = pa.price_items(_prices(), sort="价格高→低")
        assert [p[1]["name"] for p in pairs] == ["RTX 5070 Ti 16G", "RTX 5060 8G", "i5-14600KF"]

    def test_categories_stay_grouped(self):
        pairs = pa.price_items(_prices(), sort="价格低→高")
        assert [c for c, _ in pairs] == ["显卡", "显卡", "CPU"]

    def test_name_sort(self):
        pairs = pa.price_items(_prices(), sort="名称")
        assert [p[1]["name"] for p in pairs] == ["RTX 5060 8G", "RTX 5070 Ti 16G", "i5-14600KF"]

    def test_unpriced_items_go_last(self):
        prices = {"categories": [{"name": "显卡", "items": [
            _item(name="没有价", cur=None), _item(name="有价", cur=3000)]}]}
        pairs = pa.price_items(prices, sort="价格低→高")
        assert [p[1]["name"] for p in pairs] == ["有价", "没有价"]

    @pytest.mark.parametrize("raw, want", [
        (6999, 6999.0), ("6,999 元", 6999.0), ("", None), (None, None), ("—", None), (0, None)])
    def test_price_value_parsing(self, raw, want):
        assert pa.price_value({"cur": raw}) == want

    def test_unknown_sort_falls_back_to_default(self):
        pairs = pa.price_items(_prices(), sort="随便")
        assert [p[1]["name"] for p in pairs] == ["RTX 5070 Ti 16G", "RTX 5060 8G", "i5-14600KF"]

    def test_sort_choices_exposed_for_ui(self):
        assert pa.PRICE_SORTS[0] == "默认" and "价格低→高" in pa.PRICE_SORTS

    def test_sort_with_filter_keeps_filter(self):
        pairs = pa.price_items(_prices(), "显卡", False, "5070", "价格低→高")
        assert [p[1]["name"] for p in pairs] == ["RTX 5070 Ti 16G"]
