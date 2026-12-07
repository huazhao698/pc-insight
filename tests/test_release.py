# -*- coding: utf-8 -*-
"""PC-DEV-002 发布候选测试：--stale、检测脚本单一契约、模拟预算边界。"""
import datetime
import io
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "tests"))

import refresh_prices
import support
import build_report


class TestStale(unittest.TestCase):
    def test_find_stale_boundary(self):
        today = datetime.date(2026, 11, 30)
        prices = {
            "meta": {"updated": "2026-11-01"},
            "categories": [
                {"name": "显卡", "items": [
                    {"name": "旧卡", "cur": 1},                       # 继承 meta，29 天
                    {"name": "新卡", "cur": 2, "updated": "2026-11-28"},  # 2 天
                    {"name": "刚好7天", "cur": 3, "updated": "2026-11-23"},
                ]},
                {"name": "CPU", "updated": "2026-11-10", "items": [{"name": "旧U", "cur": 4}]},
            ],
        }
        stale = refresh_prices.find_stale(prices, today=today, max_days=7)
        names = {s["name"] for s in stale}
        self.assertEqual(names, {"旧卡", "旧U"})  # 7 天整不算过期
        self.assertTrue(all(s["days"] > 7 for s in stale))

    def test_invalid_or_missing_date_counts_as_stale(self):
        prices = {"meta": {}, "categories": [{"name": "内存", "items": [
            {"name": "无日期", "cur": 1}, {"name": "坏日期", "cur": 2, "updated": "上周"}]}]}
        stale = refresh_prices.find_stale(prices, today=datetime.date(2026, 11, 30))
        self.assertEqual(len(stale), 2)
        self.assertTrue(all(s["days"] is None for s in stale))

    def test_stale_none_message(self):
        prices = {"meta": {"updated": "2026-11-29"},
                  "categories": [{"name": "显卡", "items": [{"name": "新卡", "cur": 1}]}]}
        stale = refresh_prices.find_stale(prices, today=datetime.date(2026, 11, 30))
        self.assertEqual(stale, [])
        buf = io.StringIO()
        old = sys.stdout
        sys.stdout = buf
        try:
            refresh_prices.print_stale(prices, stale, 7)
        finally:
            sys.stdout = old
        self.assertIn("没有超过 7 天未更新的条目", buf.getvalue())

    def test_real_cli_stale_runs_without_network(self):
        # 只读本地 prices.json；断言不触发异常并给出条目数或“无过期”提示
        buf = io.StringIO()
        old = sys.stdout
        sys.stdout = buf
        try:
            code = refresh_prices.main(["--stale"])
        finally:
            sys.stdout = old
        self.assertEqual(code, 0)
        out = buf.getvalue()
        self.assertTrue("超过 7 天未更新的条目" in out or "没有超过 7 天未更新的条目" in out)


class TestDetectContract(unittest.TestCase):
    REQUIRED = {"os": dict, "cpu": dict, "motherboard": dict, "ram": dict,
                "gpu": list, "disks": list, "partitions": list,
                "network": list, "temperature": dict}

    def test_single_source_no_embedded_copy(self):
        with io.open(os.path.join(ROOT, "scripts", "app.py"), encoding="utf-8") as f:
            app_py = f.read()
        self.assertNotIn("DETECT_PS1", app_py, "app.py 仍保留内嵌检测脚本副本")
        self.assertIn("detect_config.ps1", app_py)
        with io.open(os.path.join(ROOT, "detect_config.ps1"), encoding="utf-8-sig") as f:
            ps1 = f.read()
        self.assertIn("[switch]$Base64", ps1)
        self.assertIn("op_status", ps1)
        self.assertIn("$OutFile", ps1)

    def test_detect_contract_live(self):
        import app
        cfg = app.run_detect()
        self.assertIsInstance(cfg, dict, "检测脚本未返回 JSON")
        for key, typ in self.REQUIRED.items():
            self.assertIn(key, cfg, f"缺少字段 {key}")
            self.assertIsInstance(cfg[key], typ, f"{key} 类型应为 {typ}")
        self.assertIsInstance(cfg["cpu"].get("cores"), int)
        self.assertIsInstance(cfg["ram"].get("total_gb"), int)
        for g in cfg["gpu"]:
            self.assertIn("name", g)
            self.assertIn("vram_bytes", g)
        for d in cfg["disks"]:
            self.assertIn("op_status", d)
            self.assertIn("bus_type", d)
        self.assertTrue(cfg["os"].get("name"))


class TestMockBudget(unittest.TestCase):
    def test_mock_prices_budget_and_label(self):
        cfg, per = support.CONFIGS["A"]["cfg"], support.CONFIGS["A"]["periphs"]
        prices = support.mock_prices()
        p3000 = build_report.gen_upgrade_plan(cfg, prices, 650, budget="3000以内", periphs=per)
        p2000 = build_report.gen_upgrade_plan(cfg, prices, 650, budget="2000以内", periphs=per)
        self.assertEqual(len(p3000), 1)
        self.assertLessEqual(p3000[0]["total"], 3000)
        self.assertEqual(len(p2000), 0)
        html = build_report.generate_html(cfg, prices, per, budget="3000以内")
        self.assertIn("模拟数据（非实时）", html)
        self.assertNotIn("ZOL实时", html)


class TestSnapshotSection(unittest.TestCase):
    def test_snapshot_section_uses_defined_dir(self):
        """回归：build_html 曾引用未定义的 SNAP_DIR，导致每次报告都记录异常。"""
        import tempfile, shutil, json as _json
        cfg = support.CONFIGS["A"]["cfg"]
        prices = support.load_prices()
        per = support.CONFIGS["A"]["periphs"]
        tmp = tempfile.mkdtemp(prefix="pc_snap_")
        old = build_report.SNAP_DIR
        build_report.SNAP_DIR = tmp
        try:
            for i, cpu in enumerate(("旧CPU", "中CPU")):
                with open(os.path.join(tmp, f"snap_2026110{i+1}.json"), "w", encoding="utf-8") as f:
                    _json.dump({"cpu": {"name": cpu}, "gpu": []}, f)
            html = build_report.generate_html(cfg, prices, per)
            self.assertIn("配置快照对比", html)
            self.assertNotIn("SNAP_DIR", html)
        finally:
            build_report.SNAP_DIR = old
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
