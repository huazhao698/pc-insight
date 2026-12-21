# -*- coding: utf-8 -*-
"""升级方案的平台兼容性校验与价格时效文案测试。"""
import os
import sys
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))

import build_report  # noqa: E402

PRICES = {
    "meta": {"updated": "2026-12-19", "live_fetched_at": "2026-12-22 01:28",
             "shop_fetched_at": "2026-12-22 01:28"},
    "categories": [
        {"name": "显卡", "items": [
            {"name": "RTX 5060 8G", "cur": 2699, "link": "https://x/1"},
            {"name": "RTX 5060 Ti 8G", "cur": 3649, "link": "https://x/2"},
            {"name": "RTX 5060 Ti 16G", "cur": 4099, "link": "https://x/3"},
        ]},
        {"name": "CPU", "items": [
            {"name": "i5-14600KF 盒装", "cur": 1299, "link": "https://x/4"},
            {"name": "AMD 9800X3D 盒装", "cur": 3299, "link": "https://x/5"},
        ]},
        {"name": "内存", "items": [
            {"name": "DDR5 16G x2 (32G) 套条", "cur": 1059, "link": "https://x/6"},
            {"name": "DDR4 16G 单条", "cur": 1089, "link": "https://x/7"},
        ]},
    ],
}


def _cfg(cpu, mb_maker, mb_product):
    return {"cpu": {"name": cpu, "cores": 6, "threads": 12},
            "motherboard": {"manufacturer": mb_maker, "product": mb_product},
            "gpu": [{"name": "NVIDIA GeForce RTX 5070 Ti"}],
            "ram": {"total_gb": 32,
                    "sticks": [{"capacity_gb": 16, "memory_type": 26, "speed_mhz": 2400}]},
            "disks": [{"size_bytes": 1000_000_000_000, "bus_type": "NVMe",
                       "media_type": "SSD"}]}


class SocketTest(unittest.TestCase):
    def test_board_socket(self):
        self.assertEqual(build_report.board_socket("Micro-Star PRO B760M-A DDR4")[0], "LGA1700")
        self.assertEqual(build_report.board_socket("ASUS TUF B550M-PLUS")[0], "AM4")
        self.assertEqual(build_report.board_socket("MSI MAG B850M")[0], "AM5")
        self.assertEqual(build_report.board_socket("MSI PRO Z890-A")[0], "LGA1851")
        self.assertEqual(build_report.board_socket("某某 H510M")[0], "LGA1200")
        self.assertIsNone(build_report.board_socket("")[0])
        self.assertIsNone(build_report.board_socket("未知主板 X99")[0])

    def test_cpu_socket(self):
        self.assertEqual(build_report.cpu_socket({"brand": "Intel", "gen": 12})[0], "LGA1700")
        self.assertEqual(build_report.cpu_socket({"brand": "Intel", "gen": 10})[0], "LGA1200")
        self.assertEqual(build_report.cpu_socket({"brand": "AMD", "gen": 7000})[0], "AM5")
        self.assertEqual(build_report.cpu_socket({"brand": "AMD", "gen": 5000})[0], "AM4")
        self.assertIsNone(build_report.cpu_socket({"brand": "unknown", "gen": None})[0])

    def test_platform_check_verdicts(self):
        same = build_report.platform_check(
            _cfg("Intel(R) Core(TM) i3-12100F", "Micro-Star", "PRO B760M-A DDR4"),
            "Intel", 14, 181)
        self.assertEqual(same[0], "same")
        self.assertIn("LGA1700", same[1])
        bad = build_report.platform_check(
            _cfg("AMD Ryzen 5 5600X", "ASUS", "TUF B550M-PLUS"), "AMD", 9000, 120)
        self.assertEqual(bad[0], "mismatch")
        self.assertIn("AM5", bad[1])
        unknown = build_report.platform_check(
            _cfg("Intel(R) Core(TM) i5-12400F", "", ""), "Intel", 14, 181)
        self.assertEqual(unknown[0], "unknown")


class PlanTest(unittest.TestCase):
    def test_same_platform_plan_says_socket_ok(self):
        plans = build_report.gen_upgrade_plan(
            _cfg("Intel(R) Core(TM) i3-12100F", "Micro-Star", "PRO B760M-A DDR4"),
            PRICES, 850, usage="游戏")
        cpu_plan = next(p for p in plans if "CPU" in p["title"])
        self.assertIn("LGA1700", cpu_plan["title"] + cpu_plan["note"])
        self.assertTrue(any(i["part"] == "CPU" for i in cpu_plan["items"]))

    def test_cross_socket_gives_bundle(self):
        plans = build_report.gen_upgrade_plan(
            _cfg("AMD Ryzen 5 5600X", "ASUS", "TUF B550M-PLUS"),
            PRICES, 850, usage="游戏")
        bundle = next(p for p in plans if "换平台" in p["title"])
        parts = {i["part"] for i in bundle["items"]}
        self.assertIn("CPU", parts)
        self.assertIn("主板", parts)
        board = next(i for i in bundle["items"] if i["part"] == "主板")
        self.assertTrue(board["est"])
        self.assertIn("单独换 CPU 装不上", bundle["note"])

    def test_unknown_platform_does_not_claim_same_board(self):
        plans = build_report.gen_upgrade_plan(
            _cfg("Intel(R) Core(TM) i5-12400F", "", ""), PRICES, 850, usage="游戏")
        cpu_plan = next(p for p in plans if "CPU" in p["title"])
        self.assertIn("确认插槽", cpu_plan["title"])
        self.assertNotIn("不必换主板", cpu_plan["note"])

    def test_price_freshness_text(self):
        txt = build_report.price_freshness(PRICES)
        self.assertIn("2026-12-19", txt)
        self.assertIn("2026-12-22 01:28", txt)
        self.assertIn("尚无实时抓取", build_report.price_freshness({}))


if __name__ == "__main__":
    unittest.main(verbosity=2)
