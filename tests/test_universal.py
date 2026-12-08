# -*- coding: utf-8 -*-
"""PC-DEV-001 跨电脑通用性测试（stdlib unittest，不依赖第三方库）
运行：python tests\\test_universal.py
"""
import os, sys, json, re, tempfile, unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import build_report
from core.contract import gpu_profile, ram_profile, platform_mature, cpu_profile
import support

EVIDENCE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "evidence")
PRICES = support.load_prices()


def gen(cfg, periphs, budget="不设限", usage="纯游戏"):
    return build_report.generate_html(cfg, PRICES, periphs, budget=budget, usage=usage)


def write_evidence(name, html):
    os.makedirs(EVIDENCE, exist_ok=True)
    path = os.path.join(EVIDENCE, f"{name}.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    return path


class TestEightConfigs(unittest.TestCase):
    """A-H 八组配置：读取 → 评分 → 报告 → 分档 → 内存代际 → 预算方案"""

    def test_all_configs(self):
        for key, item in support.CONFIGS.items():
            with self.subTest(config=key):
                cfg, periphs = item["cfg"], item["periphs"]
                rows = build_report.evaluate(cfg, periphs)
                self.assertTrue(rows, f"{key} 评分为空")
                html = gen(cfg, periphs, budget=item["budget"])
                path = write_evidence(key, html)
                self.assertTrue(os.path.exists(path) and os.path.getsize(path) > 30_000,
                                f"{key} 报告过小")
                self.assertIn("<html", html)
                self.assertIn("当前配置评测", html)
                self.assertIn("整机推荐配置单", html)
                self.assertIn(cfg["cpu"]["name"], html, f"{key} 报告未引用真实 CPU")
                self.assertNotIn("Traceback", html)

    def test_no_host_pollution(self):
        """非 H 配置不得出现开发者本机专属结论"""
        dev_markers = ["整机已成型", "1.5TB", "EL125", "开发者本机实测备注",
                       "2400MHz", "149mm 保守口径", "已换装（京东¥199档）"]
        for key, item in support.CONFIGS.items():
            if key == "H":
                continue
            with self.subTest(config=key):
                html = gen(item["cfg"], item["periphs"])
                for m in dev_markers:
                    self.assertNotIn(m, html, f"{key} 报告出现本机专属文案：{m}")

    def test_gpu_tier_priority(self):
        self.assertEqual(gpu_profile("NVIDIA GeForce RTX 5070 Ti")["rank"], 3)
        self.assertEqual(gpu_profile("NVIDIA GeForce RTX 5070")["rank"], 2)
        self.assertGreater(gpu_profile("RTX 5070 Ti")["rank"],
                           gpu_profile("RTX 5070")["rank"])
        self.assertEqual(gpu_profile("RTX 3060")["rank"], 1)
        self.assertIsNone(gpu_profile("RTX 9999")["rank"])

    def test_fps_by_tier(self):
        h = gen(support.CONFIGS["H"]["cfg"], support.CONFIGS["H"]["periphs"])
        a = gen(support.CONFIGS["A"]["cfg"], support.CONFIGS["A"]["periphs"])
        self.assertIn("180-220", h)
        self.assertNotIn("120-150", h)
        self.assertIn("80-100", a)
        self.assertIn("可吃满 210Hz", h)

    def test_ddr5_and_ddr4(self):
        g = gen(support.CONFIGS["G"]["cfg"], support.CONFIGS["G"]["periphs"])
        self.assertRegex(g, r"<b>内存</b></td><td>16GB DDR5")
        self.assertNotIn("32GB DDR4-2400", g)
        self.assertEqual(ram_profile(support.CONFIGS["G"]["cfg"]["ram"])["type"], "DDR5")
        self.assertEqual(ram_profile(support.CONFIGS["A"]["cfg"]["ram"])["type"], "DDR4")
        self.assertEqual(ram_profile({})["type"], "未知")

    def test_platform_not_by_core_count(self):
        # i7-12700（12核）+ GTX1650 不应被判为"平台已成型"
        self.assertFalse(platform_mature(support.CONFIGS["E"]["cfg"]))
        self.assertTrue(platform_mature(support.CONFIGS["H"]["cfg"]))


class TestBudgetFilter(unittest.TestCase):
    def test_numeric_filtering(self):
        cfg, per = support.CONFIGS["A"]["cfg"], support.CONFIGS["A"]["periphs"]
        psu = build_report.get_max_psu_watt(per)
        all_plans = build_report.gen_upgrade_plan(cfg, PRICES, psu)
        self.assertTrue(all_plans, "A 组应有方案")
        self.assertTrue(all(p["total"] and p["total"] > 0 for p in all_plans))
        limited = build_report.gen_upgrade_plan(cfg, PRICES, psu, budget="3000以内")
        self.assertEqual(limited, [], "3000 预算必须过滤掉 ≥3099 的方案")

    def test_usage_all_filtered(self):
        cfg, per = support.CONFIGS["A"]["cfg"], support.CONFIGS["A"]["periphs"]
        psu = build_report.get_max_psu_watt(per)
        for usage in ("纯游戏", "AI生图", "生产力"):
            plans = build_report.gen_upgrade_plan(cfg, PRICES, psu, budget="8000以内", usage=usage)
            self.assertTrue(all(p["total"] <= 8000 for p in plans), f"{usage} 预算未生效")
            self.assertTrue(plans, f"{usage} 在 8000 内应有方案")

    def test_empty_reason_not_detect_prompt(self):
        cfg, per = support.CONFIGS["A"]["cfg"], support.CONFIGS["A"]["periphs"]
        psu = build_report.get_max_psu_watt(per)
        reason = build_report.plan_empty_reason(cfg, PRICES, psu, budget="3000以内")
        self.assertIn("预算「3000以内」范围内暂无可行方案", reason)
        self.assertIn("最低可行方案", reason)
        self.assertNotIn("请先运行硬件检测", reason)


class TestRiskFixes(unittest.TestCase):
    def test_unknown_psu_not_judged_tight(self):
        per = [p for p in support.CONFIGS["A"]["periphs"] if "电源" not in p["part"]]
        html = gen(support.CONFIGS["A"]["cfg"], per)
        self.assertIn("未填写电源，无法评估", html)
        self.assertNotIn("偏紧，建议换更大电源", html)
        self.assertEqual(build_report.get_max_psu_watt(per), 0)

    def test_eval_rows_dedup(self):
        h = gen(support.CONFIGS["H"]["cfg"], support.CONFIGS["H"]["periphs"])
        sect = h.split("当前配置评测")[1].split("评分雷达图")[0]
        self.assertEqual(sect.count("<b>CPU</b>"), 1, "评测表 CPU 重复")
        self.assertEqual(sect.count("<b>显卡</b>"), 1, "评测表 显卡重复")

    def test_radar_dims_match_title(self):
        a = gen(support.CONFIGS["A"]["cfg"], support.CONFIGS["A"]["periphs"])
        m = re.search(r"核心(\d)维", a)
        self.assertIsNotNone(m)
        # 雷达图是内联 SVG，轴标签以 <text ... font-size="12"> 出现
        dims = a.count('font-size="12" text-anchor=')
        self.assertEqual(int(m.group(1)), dims, "雷达标题与轴数不一致")
        self.assertGreaterEqual(dims, 4)

    def test_radar_renders_offline(self):
        a = gen(support.CONFIGS["A"]["cfg"], support.CONFIGS["A"]["periphs"])
        self.assertIn('<svg viewBox="0 0 440 330"', a, "雷达图应为内联 SVG")
        self.assertNotIn("cdn.jsdelivr.net", a, "报告不应依赖外部 CDN")
        self.assertNotIn("echarts", a.lower(), "不应残留 ECharts 依赖")
        self.assertIn("<polygon points=", a)


    def test_temp_not_bottleneck(self):
        rows = [("CPU", "x", 8.0, "", "#fff"),
                ("温度", "主板 30°C", 1.0, "", "#fff"),
                ("GPU温度", "显卡 40°C", 1.0, "", "#fff"),
                ("内存", "16GB DDR4", 9.0, "", "#fff")]
        self.assertEqual(build_report.detect_bottleneck(rows), "CPU")

    def test_parts_status_labels(self):
        statuses = build_report.build_parts_status(support.CONFIGS["H"]["cfg"], support.CONFIGS["H"]["periphs"])
        labels = {s[2] for s in statuses}
        self.assertIn("在役", labels)
        self.assertTrue(labels <= {"使用中", "在役", "已装机", "待装机", "已退役", "备用"}, labels)

    def test_unknown_data_never_crashes(self):
        for kind in ("cpu_unknown", "gpu_unknown", "mb_unknown", "ram_missing", "detect_incomplete"):
            with self.subTest(kind=kind):
                cfg = support.anomaly_cfg(kind)
                html = gen(cfg, support.CONFIGS["A"]["periphs"])
                write_evidence(f"anomaly_{kind}", html)
                self.assertGreater(len(html), 15_000)
                self.assertNotIn("Traceback", html)
        unknown_gpu = gen(support.anomaly_cfg("gpu_unknown"), support.CONFIGS["A"]["periphs"])
        self.assertIn("型号未收录", unknown_gpu)
        self.assertIn("无法估算", unknown_gpu)

    def test_empty_prices_and_incomplete(self):
        empty = {"categories": [], "meta": {}}
        html = build_report.generate_html(support.CONFIGS["A"]["cfg"], empty,
                                          support.CONFIGS["A"]["periphs"])
        write_evidence("anomaly_empty_prices", html)
        self.assertIn("行情库为空", html)
        self.assertIn("无法计算升级成本", html)

        no_cfg = build_report.generate_html({}, PRICES, [])
        write_evidence("anomaly_no_config", no_cfg)
        self.assertIn("请先运行硬件检测", no_cfg)

    def test_offline_prices_still_reports(self):
        offline = {"categories": [], "meta": {"updated": "2026-01-01"}}
        html = build_report.generate_html(support.CONFIGS["C"]["cfg"], offline,
                                          support.CONFIGS["C"]["periphs"])
        self.assertIn("<html", html)
        self.assertIn("行情库为空", html)


class TestPersistenceAndLog(unittest.TestCase):
    def test_peripheral_persistence_preserves_fields(self):
        import app
        tmp = tempfile.mkdtemp(prefix="pcd_")
        app.APP_DATA_DIR = tmp
        app.USER_PERIPH_PATH = os.path.join(tmp, "peripherals.json")
        app.PERIPH_DOC = {
            "meta": {"name": "外设配置库", "updated": "2026-01-01"},
            "note": "原始说明必须保留",
            "power_supplies": [{"model": "GM850W", "watt": 850}],
            "peripherals": support.base_periphs(),
        }
        edited = support.base_periphs(psu=750)
        path = app.save_peripheral_doc(edited)
        self.assertTrue(os.path.exists(path))
        with open(path, "r", encoding="utf-8") as f:
            doc = json.load(f)
        self.assertEqual(len(doc["peripherals"]), 4)
        self.assertEqual(doc["note"], "原始说明必须保留")
        self.assertEqual(doc["power_supplies"], [{"model": "GM850W", "watt": 850}])
        self.assertTrue(doc["meta"]["user_edited"])

        loaded = app.load_peripheral_doc()
        self.assertEqual([p["spec"] for p in loaded], [p["spec"] for p in edited])

    def test_log_file_written(self):
        from core.contract import get_logger, LOG_DIR
        get_logger().info("PC-DEV-001 日志自检")
        path = os.path.join(LOG_DIR, "app.log")
        self.assertTrue(os.path.exists(path))
        self.assertGreater(os.path.getsize(path), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
