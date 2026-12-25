# -*- coding: utf-8 -*-
"""磁盘健康度与剩余空间评测规则测试。

只校验 perf_eval 输出的规则结构与判定口径；不依赖真实机器、不联网。
"""
import os
import sys
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hardware_db import perf_eval  # noqa: E402
import support  # noqa: E402

DB = support.official_db()


def _cfg(disks, partitions):
    return {
        "cpu": {"name": "12th Gen Intel(R) Core(TM) i5-12400F", "cores": 6, "threads": 12},
        "gpu": [{"name": "NVIDIA GeForce RTX 3060", "vram_bytes": 12 * 1024 ** 3}],
        "ram": {"total_gb": 32, "sticks": [{"memory_type": 26, "configured_mhz": 3200}]},
        "disks": disks,
        "partitions": partitions,
    }


def _disk(health="Healthy", model="WD SN570 1TB", op_status=None):
    return {"model": model, "size_bytes": 1_000_000_000_000, "bus_type": "NVMe",
            "media_type": "SSD", "health": health, "op_status": op_status}


def _part(drive, size_gb, free_gb):
    return {"drive": drive, "size_gb": size_gb, "free_gb": free_gb}


def _rules(rep):
    return {r["id"]: r for r in rep["bottlenecks"]}


def _eval(disks, partitions):
    return perf_eval.evaluate_config(DB, _cfg(disks, partitions),
                                     usage="日常办公", resolution="2560×1440")


class TestStorageHealthRules(unittest.TestCase):
    def test_healthy_disk_ok(self):
        rep = _eval([_disk("Healthy")], [_part("C", 500, 200)])
        rules = _rules(rep)
        self.assertIn("storage_health_ok", rules)
        self.assertNotIn("storage_health_bad", rules)
        self.assertNotIn("storage_health_warn", rules)

    def test_unhealthy_disk_flagged_high(self):
        rep = _eval([_disk("Unhealthy")], [_part("C", 500, 200)])
        rules = _rules(rep)
        bad = rules["storage_health_bad"]
        self.assertEqual(bad["severity"], "high")
        self.assertEqual(bad["status"], "inferred")
        self.assertNotIn("storage_health_ok", rules)

    def test_warning_disk_flagged_medium(self):
        rep = _eval([_disk("Warning")], [_part("C", 500, 200)])
        rules = _rules(rep)
        self.assertEqual(rules["storage_health_warn"]["severity"], "medium")

    def test_unknown_health_stays_unknown(self):
        rep = _eval([_disk("未知")], [_part("C", 500, 200)])
        rules = _rules(rep)
        r = rules["storage_health_unknown"]
        self.assertEqual(r["status"], "unknown")
        self.assertNotIn("storage_health_ok", rules)

    def test_missing_health_field_unknown(self):
        rep = _eval([{"model": "X", "bus_type": "NVMe", "media_type": "SSD"}],
                    [_part("C", 500, 200)])
        rules = _rules(rep)
        self.assertEqual(rules["storage_health_unknown"]["status"], "unknown")


class TestStorageSpaceRules(unittest.TestCase):
    def test_tight_volume_flagged_low(self):
        # D 盘剩余 8GB / 500GB（1.6%），同时低于 15% 与 15GB 阈值
        rep = _eval([_disk("Healthy")], [_part("C", 500, 200), _part("D", 500, 8)])
        rules = _rules(rep)
        low = rules["storage_space_low"]
        self.assertEqual(low["severity"], "medium")
        self.assertIn("D", low["evidence"][0])
        self.assertNotIn("storage_space_ok", rules)

    def test_spacious_volume_ok(self):
        rep = _eval([_disk("Healthy")], [_part("C", 500, 300), _part("D", 500, 260)])
        rules = _rules(rep)
        self.assertIn("storage_space_ok", rules)
        self.assertNotIn("storage_space_low", rules)

    def test_partial_threshold_ratio_alone(self):
        # 剩余 10GB 但占比 20%（>15%）：容量低于 15GB 仍判偏紧
        rep = _eval([_disk("Healthy")], [_part("C", 50, 10)])
        rules = _rules(rep)
        self.assertIn("storage_space_low", rules)

    def test_no_partitions_unknown(self):
        rep = _eval([_disk("Healthy")], [])
        rules = _rules(rep)
        self.assertEqual(rules["storage_space_unknown"]["status"], "unknown")
        self.assertNotIn("storage_space_low", rules)
        self.assertNotIn("storage_space_ok", rules)


class TestStorageRuleContract(unittest.TestCase):
    def test_rule_fields_and_sources(self):
        rep = _eval([_disk("Unhealthy")], [_part("D", 500, 8)])
        for r in rep["bottlenecks"]:
            self.assertIn(r["status"], ("data_supported", "inferred", "unknown"))
            self.assertTrue(r["conclusion"])
            self.assertTrue(r["evidence"])
            self.assertTrue(r["false_positive"])
            self.assertTrue(r["sources"] or r["status"] == "unknown")

    def test_storage_info_parses_volumes(self):
        info = perf_eval._storage_info(_cfg(
            [_disk("Healthy")], [_part("C", 500, 200), _part("D", 500, 60)]))
        self.assertEqual(len(info["volumes"]), 2)
        self.assertEqual(info["tight"]["drive"], "D")
        self.assertAlmostEqual(info["tight"]["free_pct"], 12.0, places=1)
        self.assertEqual(info["health"], "Healthy")


if __name__ == "__main__":
    unittest.main()
