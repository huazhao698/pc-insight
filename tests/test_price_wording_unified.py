# -*- coding: utf-8 -*-
"""DEV-270-005B：缺价写法统一（单元格 — / 汇总态 总价待补）。

背景：同一件“没有可靠价格”的事有三种写法——报告方案卡条目 `¥待补`、预算胶囊与
复制清单 `价格待补`、GUI 方案条目 `—`；空串价格在报告里还会渲染成裸 `¥`。
本文件锁定已确认的口径：单个价格位一律 `—`，汇总态（方案总价 / 预算胶囊 /
复制清单总额）一律 `总价待补`，价格数值本身不做任何换算。
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import build_report as B                       # noqa: E402
import support                                 # noqa: E402
from core import budget                        # noqa: E402


# ---------------------------------------------------------------- 单元格层
def test_fmt_price_cell_missing_is_dash():
    assert B._fmt_price(None) == "—"
    assert B._fmt_price("") == "—"
    assert B._fmt_price("   ") == "—"


def test_fmt_price_cell_keeps_number_and_yen():
    assert B._fmt_price(2300) == "¥2,300"
    assert B._fmt_price("2300") == "¥2,300"
    assert B._fmt_price("¥2300") == "¥2,300"
    assert B._fmt_price("2300-4299") == "¥2,300-¥4,299"


def test_fmt_price_cell_non_numeric_text_untouched():
    """非数字文本原样返回，不加 ¥、不改字（不把“约两千”伪装成精确价）。"""
    assert B._fmt_price("约两千") == "约两千"


# ---------------------------------------------------------------- 汇总态
def test_money_missing_is_total_pending():
    assert budget.money(None) == "总价待补"
    assert budget.money("2300") == "总价待补"


def test_money_number_unchanged():
    assert budget.money(12345) == "≈12,345元"
    assert budget.money(0) == "≈0元"


def test_pack_budget_uses_total_pending():
    empty = B._pack("方案X", [{"part": "显卡", "model": "M"}], "备注")
    assert empty["total"] is None and empty["budget"] == "总价待补"

    priced = B._pack("方案Y", [{"part": "显卡", "model": "M", "price": 2300}], "备注")
    assert priced["budget"] == "≈2,300元"


# ---------------------------------------------------------------- 报告渲染
def _render(plan):
    cfg = support.CONFIGS["A"]["cfg"]
    per = support.base_periphs()
    prices = support.load_prices()
    rows = B.evaluate(cfg, per)
    bn = B.detect_bottleneck(rows)
    psu = B.get_max_psu_watt(per)
    return B.build_html(cfg, prices, rows, bn, plan, psu, per)


def test_plan_card_cells_and_budget_wording():
    plan = [{"title": "方案X", "note": "n", "total": None, "budget": "总价待补",
             "items": [
                 {"part": "显卡", "model": "M1", "link": "#"},
                 {"part": "内存", "model": "M2", "price": "", "link": "#"},
                 {"part": "固态硬盘", "model": "M3", "price": 2300, "link": "#"},
             ]}]
    html = _render(plan)

    assert "¥待补" not in html
    assert "价格待补" not in html
    assert "总价待补" in html
    assert "¥</span>" not in html          # 裸 ¥（空串价格回退）

    # 只看方案X 这一张卡（整机推荐等区块也有同结构的 price 单元格）
    card = html.split("方案X", 1)[1].split("价格性质", 1)[0]
    cells = re.findall(r'<span class="price">(.*?)</span>', card)
    assert cells == ["—", "—", "¥2,300"]


def test_plan_card_budget_number_unchanged():
    plan = [{"title": "方案Y", "note": "n", "total": 2300, "budget": "≈2,300元",
             "items": [{"part": "显卡", "model": "M1", "price": 2300, "link": "#"}]}]
    html = _render(plan)
    assert "≈2,300元" in html
    assert "总价待补" not in html