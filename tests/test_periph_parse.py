# -*- coding: utf-8 -*-
"""外设粘贴解析的回归测试（v2.6.9）。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import periph_parse as P  # noqa: E402


class ParseLineTests(unittest.TestCase):
    def test_power_supply_model_not_mangled(self):
        item, warn = P.parse_line("电源 鑫谷 GM850W 850W 金牌全模组 ATX3.1 已装机")
        self.assertEqual(warn, "")
        self.assertEqual(item["part"], "电源(已装机)")
        self.assertIn("GM850W", item["model"])
        self.assertIn("850W", item["spec"])
        self.assertIn("ATX3.1", item["spec"])
        self.assertNotIn("8 金", item["model"])

    def test_chassis_not_misread_as_cooler(self):
        item, _ = P.parse_line("机箱 玩嘉孤勇者 海景房 M-ATX 散热器限高157mm")
        self.assertEqual(item["part"], "机箱")
        self.assertIn("玩嘉孤勇者", item["model"])
        self.assertNotIn("散热器", item["model"])
        self.assertIn("157mm", item["spec"])

    def test_monitor_model_keeps_alnum(self):
        item, _ = P.parse_line("显示器 雷神 JQ27F210 27寸 2K 210Hz")
        self.assertEqual(item["model"], "雷神 JQ27F210")
        self.assertIn("2K", item["spec"])
        self.assertIn("210Hz", item["spec"])

    def test_non_gold_not_scored_as_gold(self):
        item, _ = P.parse_line("备用电源 爱国者 650DK 额定500W 非金牌 已退役 备注:老平台备用")
        self.assertIn("已退役", item["part"])
        self.assertIn("非金牌", item["spec"])
        self.assertNotIn("金牌 非", item["spec"])
        self.assertIn("650DK", item["model"])
        self.assertEqual(item["note"], "老平台备用")

    def test_two_digit_refresh_rate_is_spec(self):
        item, _ = P.parse_line("显示器 飞利浦 24寸 1080P 60Hz | 办公用")
        self.assertEqual(item["model"], "飞利浦")
        self.assertIn("60Hz", item["spec"])
        self.assertEqual(item["note"], "办公用")

    def test_spec_only_line_allows_empty_model(self):
        item, _ = P.parse_line("电源 750W 金牌")
        self.assertEqual(item["model"], "")
        self.assertIn("750W", item["spec"])

    def test_unknown_line_returns_warning(self):
        item, warn = P.parse_line("随便写点什么 123")
        self.assertIsNone(item)
        self.assertIn("无法识别", warn)

    def test_compound_type_prefix_stripped(self):
        item, _ = P.parse_line("电源鑫谷GM850W 850W金牌全模组 ATX3.1")
        self.assertEqual(item["part"], "电源")
        self.assertIn("鑫谷GM850W", item["model"])


class ParseTextTests(unittest.TestCase):
    def test_multiline_and_semicolon(self):
        items, warns = P.parse_text(
            "电源 鑫谷 GM850W 850W 金牌全模组 ATX3.1\n"
            "显示器 雷神 JQ27F210 27寸 2K 210Hz；散热 瓦尔基里 EL125 双塔6热管 260W解热"
        )
        self.assertEqual(len(items), 3)
        self.assertEqual(warns, [])
        self.assertEqual([i["part"].split("(")[0] for i in items], ["电源", "显示器", "散热"])

    def test_notes_are_blank_by_default(self):
        items, _ = P.parse_text("机箱 玩嘉孤勇者 海景房 M-ATX 散热器限高157mm")
        self.assertEqual(items[0]["note"], "")

    def test_dedupe_key_ignores_spaces_and_status(self):
        a = {"part": "电源(已装机)", "model": "鑫谷 GM850W"}
        b = {"part": "电源", "model": "鑫谷GM850W"}
        self.assertEqual(P.dedupe_key(a), P.dedupe_key(b))

    def test_empty_input(self):
        items, warns = P.parse_text("")
        self.assertEqual((items, warns), ([], []))


if __name__ == "__main__":
    unittest.main()
