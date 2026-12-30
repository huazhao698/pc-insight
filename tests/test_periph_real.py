# -*- coding: utf-8 -*-
"""v3.2.2 整改回归：检测真实度 / 外设不内置 / 规格评分 / 自动检测外设。

锁住四件事：
1. 没有用户外设文件就是空列表，绝不回退到任何内置/示例/仓库里的个人外设；
2. 外设评分只按规格推导，规格不足返回 None（未评级），不采信手填分数、不用占位分；
3. 系统能检测到的外设（显示器 EDID / 物理网卡）自动生成，并与手动录入项去重；
4. 缓存过期 / 检测失败都能被接口如实标识，不静默冒用旧数据。
"""
import json
import os
import sys
import tempfile
import shutil
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(BASE, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import periph_eval  # noqa: E402
import build_report as B  # noqa: E402


def _clean_env(data_dir):
    os.environ["PCINSIGHT_DATA_DIR"] = data_dir


class PeriphStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pcinsight-periph-")
        self.old = os.environ.get("PCINSIGHT_DATA_DIR")
        _clean_env(self.tmp)

    def tearDown(self):
        if self.old is None:
            os.environ.pop("PCINSIGHT_DATA_DIR", None)
        else:
            os.environ["PCINSIGHT_DATA_DIR"] = self.old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_empty_user_dir_means_empty_list(self):
        """仓库里即使存在 data/peripherals.json，也不得被当成默认外设注入用户。"""
        import app
        self.assertEqual(app.load_peripheral_doc(), [])

    def test_saved_list_roundtrip_without_builtin(self):
        import app
        app.save_peripheral_doc([{"part": "电源", "model": "X", "spec": "额定 750W 金牌", "score": None}])
        got = app.load_peripheral_doc()
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["model"], "X")

    def test_auto_peripherals_dedupe_with_user(self):
        import app
        cfg = {"monitors": [{"name": "JQ27F210", "vendor_code": "TRG", "size_inch": 27.2,
                             "preferred_res": "2560x1440"}],
               "adapters": [{"name": "Realtek Gaming 2.5GbE Family Controller",
                             "conn": "以太网", "connected": True}],
               "gpu": [{"name": "NVIDIA GeForce RTX 5070 Ti", "current_refresh_hz": 209}]}
        autos = app.auto_peripherals(cfg)
        self.assertEqual(len(autos), 2)
        mon = [a for a in autos if a["part"] == "显示器"][0]
        self.assertIn("雷神", mon["model"])
        self.assertIn("2560×1440", mon["spec"])
        self.assertIn("209Hz", mon["spec"])
        # 用户手动录了同一台显示器 → 不重复出现
        user = [{"part": "显示器", "model": "雷神 JQ27F210", "spec": "27英寸 2560×1440 165Hz"}]
        comb = periph_eval.combined_items(cfg, user)
        self.assertEqual(sum(1 for p in comb if p["part"] == "显示器"), 1)


class SpecJudgeTest(unittest.TestCase):
    def test_psu_scored_from_spec_not_self_score(self):
        s, note = periph_eval.judge("电源", "额定 850W 金牌 全模组 ATX3.1",
                                    ctx={"cpu_power": 181, "gpu_tdp": 300})
        self.assertIsNotNone(s)
        self.assertGreaterEqual(s, 8.5)
        self.assertIn("850W", note)
        low, n2 = periph_eval.judge("电源", "额定 400W 铜牌", ctx={"cpu_power": 181, "gpu_tdp": 300})
        self.assertLess(low, 5.0)
        self.assertIn("不足", n2)

    def test_psu_missing_watt_not_scored(self):
        s, note = periph_eval.judge("电源", "金牌 全模组")
        self.assertIsNone(s)
        self.assertIn("额定功率", note)

    def test_cooler_needs_tdp_and_respects_case_height(self):
        s, note = periph_eval.judge("散热", "双塔6热管 · 260W · 157mm",
                                    ctx={"cpu_cool_load": 200, "case_height": 157})
        self.assertIsNotNone(s)
        self.assertGreaterEqual(s, 8.0)
        none_score, n2 = periph_eval.judge("散热器", "双塔6热管 · 高157mm")
        self.assertIsNone(none_score)
        self.assertIn("解热功率", n2)
        # 散热器比机箱限高还高 → 判定装不下
        bad, n3 = periph_eval.judge("散热器", "解热 260W 高 170mm",
                                    ctx={"cpu_cool_load": 200, "case_height": 157})
        self.assertLess(bad, 5.0)
        self.assertIn("装不下", n3)

    def test_monitor_and_nic_and_case(self):
        s, _ = periph_eval.judge("显示器", "27英寸 2560×1440 210Hz IPS")
        self.assertGreater(s, 8.0)
        self.assertIsNone(periph_eval.judge("显示器", "IPS 面板")[0])
        s2, _ = periph_eval.judge("网卡", "2.5GbE 有线", model="Realtek Gaming 2.5GbE")
        self.assertGreater(s2, 7.5)
        s3, _ = periph_eval.judge("网卡", "无线网卡 · WLAN", model="Intel(R) Wi-Fi 6E AX211 160MHz")
        self.assertGreater(s3, 8.0)
        s4, _ = periph_eval.judge("机箱", "限高 157mm 限长 400mm", ctx={"cooler_height": 149})
        self.assertIsNotNone(s4)
        self.assertIsNone(periph_eval.judge("机箱", "ATX 中塔")[0])

    def test_other_parts_not_scored(self):
        self.assertIsNone(periph_eval.judge("键盘", "机械 87 键")[0])
        self.assertIsNone(periph_eval.judge("风扇", "12cm")[0])


class EvaluateAndReportTest(unittest.TestCase):
    def test_user_self_score_not_used(self):
        cfg = {"cpu": {"name": "Intel Core i5-14600KF", "cores": 14, "threads": 20, "socket": "LGA1700"},
               "gpu": [{"name": "NVIDIA GeForce RTX 5070 Ti", "vram_bytes": 16 * 1024 ** 3}],
               "ram": {"total_gb": 32, "type": "DDR4", "speed_mhz": 2400, "sticks": []},
               "motherboard": {"manufacturer": "MSI", "product": "B760M D4"},
               "disks": [{"model": "M450 1TB", "bus_type": "NVMe", "media_type": "SSD",
                          "size_bytes": 10 ** 12, "health": "Healthy"}],
               "os": {"name": "Windows 10"}, "temperature": {}}
        # 用户自评 9.9 但规格里没有额定功率 → 未评级
        periphs = [{"part": "电源", "model": "某电源", "spec": "金牌 全模组", "score": 9.9,
                    "note": "京东 ¥199 买的", "user_added": True}]
        rows = B.evaluate(cfg, periphs)
        psu = [r for r in rows if r[0] == "电源"][0]
        self.assertIsNone(psu[2])
        self.assertNotIn("京东", psu[3])

    def test_unknown_gpu_not_placeholder_scored(self):
        cfg = {"cpu": {"name": "Intel Core i5-14600KF", "cores": 14, "threads": 20},
               "gpu": [{"name": "XYZ Phantom 9999"}], "ram": {}, "motherboard": {}, "disks": [],
               "os": {}, "temperature": {}}
        rows = B.evaluate(cfg, [])
        g = [r for r in rows if r[0] == "显卡"][0]
        self.assertIsNone(g[2])
        self.assertIn("型号未收录", g[3])

    def test_report_html_with_unscored_rows(self):
        cfg = {"cpu": {"name": "Intel Core i5-14600KF", "cores": 14, "threads": 20},
               "gpu": [{"name": "XYZ Phantom 9999"}], "ram": {"total_gb": 16, "type": "DDR4"},
               "motherboard": {"manufacturer": "", "product": ""}, "disks": [],
               "os": {"name": "Windows 11"}, "temperature": {}}
        periphs = [{"part": "电源", "model": "某电源", "spec": "金牌", "score": None},
                   {"part": "显示器", "model": "某屏", "spec": "27英寸 2560×1440 165Hz"}]
        prices = {"categories": [], "meta": {}}
        html = B.generate_html(cfg, prices, periphs)
        self.assertIn("<html", html)
        self.assertNotIn("Traceback", html)
        self.assertIn("未评分", html)
        self.assertIn("165Hz", html)


class ApiRealnessTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pcinsight-api-")
        self.old = os.environ.get("PCINSIGHT_DATA_DIR")
        os.environ["PCINSIGHT_DATA_DIR"] = self.tmp
        from webui import api as web_api
        self.api = web_api
        web_api.reset_caches()

    def tearDown(self):
        self.api.reset_caches()
        if self.old is None:
            os.environ.pop("PCINSIGHT_DATA_DIR", None)
        else:
            os.environ["PCINSIGHT_DATA_DIR"] = self.old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_cache(self, at):
        import socket
        cfg = {"cpu": {"name": "Intel Core i5-14600KF", "cores": 14, "threads": 20},
               "gpu": [{"name": "NVIDIA GeForce RTX 5070 Ti"}], "ram": {"total_gb": 32},
               "motherboard": {}, "disks": [], "os": {"name": "Windows 10"},
               "temperature": {},
               "monitors": [{"name": "JQ27F210", "vendor_code": "TRG", "size_inch": 27.2,
                             "preferred_res": "2560x1440"}],
               "adapters": [{"name": "Realtek Gaming 2.5GbE Family Controller",
                             "conn": "以太网", "connected": True}]}
        with open(os.path.join(self.tmp, "last_result.json"), "w", encoding="utf-8") as f:
            json.dump({"host": socket.gethostname(), "at": at, "cfg": cfg}, f, ensure_ascii=False)
        return cfg

    def test_fresh_cache_used(self):
        self._write_cache("2999-01-01 00:00:00")
        cfg, at, src = self.api.cfg_cached()
        self.assertTrue(cfg)
        self.assertEqual(src, "cache")

    def test_stale_cache_flagged(self):
        self._write_cache("2020-01-01 00:00:00")
        cfg, at, src = self.api.cfg_cached()
        self.assertTrue(cfg)
        self.assertEqual(src, "cache-stale")
        b = self.api.bootstrap()
        self.assertTrue(b.get("stale"))

    def test_detect_failure_is_reported(self):
        import app
        old_run = app.run_detect
        old_err = getattr(app, "LAST_DETECT_ERROR", "")
        try:
            def fake():
                app.LAST_DETECT_ERROR = "模拟：检测脚本退出码 1"
                return None
            app.run_detect = fake
            cfg, at, src = self.api.cfg_cached(force=True)
            self.assertIsNone(cfg)
            self.assertEqual(src, "failed")
            b = self.api.bootstrap()
            self.assertEqual(b.get("source"), "failed")
            self.assertIn("模拟", b.get("detect_error") or "")
        finally:
            app.run_detect = old_run
            app.LAST_DETECT_ERROR = old_err

    def test_periph_payload_auto_and_spec_score(self):
        self._write_cache("2999-01-01 00:00:00")
        self.api.cfg_cached()
        d = self.api.periphs_payload()
        self.assertTrue(d.get("ok"))
        parts = [x["part"] for x in d["items"]]
        self.assertIn("显示器", parts)
        self.assertIn("网卡", parts)
        mon = [x for x in d["items"] if x["part"] == "显示器"][0]
        self.assertTrue(mon["auto"])
        self.assertGreater(mon["score"], 7.0)

    def test_add_periph_no_builtin_merge(self):
        self._write_cache("2999-01-01 00:00:00")
        self.api.cfg_cached()
        r = self.api.add_periph({"part": "电源", "model": "测试电源", "spec": "额定 750W 金牌",
                                 "score": "9.9"})
        self.assertTrue(r.get("ok"), r.get("error"))
        d = self.api.periphs_payload()
        mine = [x for x in d["items"] if x["model"] == "测试电源"][0]
        self.assertEqual(mine["self_score"], 9.9)
        self.assertGreater(mine["score"], 7.0)
        self.assertLess(mine["score"], 9.9, "应以规格评分为准，不能直接采用自评 9.9")
        self.assertEqual(d["user_count"], 1)
        # 删掉自动检测项应被拒绝
        auto = [x for x in d["items"] if x["auto"]][0]
        bad = self.api.del_periph({"i": auto["i"]})
        self.assertFalse(bad.get("ok"))


if __name__ == "__main__":
    unittest.main()
