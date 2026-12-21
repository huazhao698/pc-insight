"""方案页联网比价目标挑选（scripts/plan_prices.py）的单元测试。"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import plan_prices as pp  # noqa: E402

DETAIL = "https://detail.zol.com.cn/vga/index2131426.shtml"


def test_category_spec_flags_capacity_only_names():
    assert pp.is_category_spec("500G NVMe (PCIe3.0)") is True
    assert pp.is_category_spec("1TB NVMe (PCIe4.0)") is True
    assert pp.is_category_spec("2TB NVMe (PCIe4.0)") is True
    assert pp.is_category_spec("") is True
    assert pp.is_category_spec(None) is True


def test_category_spec_keeps_real_models():
    assert pp.is_category_spec("RTX 5060 8G") is False
    assert pp.is_category_spec("i5-14400F 散片") is False
    assert pp.is_category_spec("DDR4 16G 单条") is False
    assert pp.is_category_spec("AMD 9800X3D 盒装") is False


def test_detail_url_prefers_live_url_then_url_then_link():
    assert pp.detail_url({"live_url": DETAIL,
                          "url": "https://detail.zol.com.cn/cpu/index1.shtml"}) == DETAIL
    assert pp.detail_url({"url": DETAIL,
                          "link": "https://search.jd.com/Search?keyword=i5-14600KF"}) == DETAIL
    assert pp.detail_url({"link": DETAIL}) == DETAIL


def test_detail_url_ignores_non_detail_pages():
    assert pp.detail_url({"link": "https://search.jd.com/Search?keyword=i5-14600KF"}) == ""
    assert pp.detail_url({"url": "https://detail.zol.com.cn/vga/"}) == ""
    assert pp.detail_url({}) == ""
    assert pp.detail_url(None) == ""


def test_build_targets_skips_specs_and_reuses_known_url():
    pairs = [("RTX 5060 8G", "显卡"), ("500G NVMe (PCIe3.0)", "固态硬盘"),
             ("i5-14400F 散片", "CPU")]
    rows = {"RTX 5060 8G": {"live_url": DETAIL},
            "i5-14400F 散片": {"link": "https://search.jd.com/Search?keyword=i5-14400F"}}
    cache = {"i5-14400F 散片": {"url": "https://detail.zol.com.cn/cpu/index1972499.shtml"}}
    targets, specs = pp.build_targets(pairs, rows, cache)
    assert specs == ["500G NVMe (PCIe3.0)"]
    assert set(targets) == {"RTX 5060 8G", "i5-14400F 散片"}
    assert targets["RTX 5060 8G"] == ("显卡", DETAIL)
    # 行情条目没有详情页时，回落用实时价缓存里验证过的详情页
    assert targets["i5-14400F 散片"] == (
        "CPU", "https://detail.zol.com.cn/cpu/index1972499.shtml")


def test_build_targets_without_known_url_leaves_blank_for_search():
    targets, specs = pp.build_targets([("RTX 5070 12G", "显卡")], {}, {})
    assert specs == []
    assert targets == {"RTX 5070 12G": ("显卡", "")}


def test_build_targets_dedupes_and_keeps_order():
    pairs = [("RTX 5060 8G", "显卡"), ("RTX 5060 8G", "显卡"),
             ("500G NVMe (PCIe3.0)", "固态硬盘"), ("500G NVMe (PCIe3.0)", "固态硬盘")]
    targets, specs = pp.build_targets(pairs, {}, {})
    assert list(targets) == ["RTX 5060 8G"]
    assert specs == ["500G NVMe (PCIe3.0)"]
