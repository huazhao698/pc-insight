# -*- coding: utf-8 -*-
"""PC-DEV-004 基准导入与性能评估测试。

运行：python tests\\test_pcdev004.py
全部使用临时数据库；正式库只读校验。
"""
import hashlib
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hardware_db import benchmark_import, db, perf_eval, query  # noqa: E402
import support  # noqa: E402

# 正式库在干净克隆里不存在，交给 support 现场构建等价库（见 support.official_db）
OFFICIAL_DB = support.official_db()


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(65536), b""):
            h.update(b)
    return h.hexdigest()


def _payload(results, data_kind="formal"):
    meta = {"data_kind": data_kind, "collected_at": "2026-11-30"}
    if data_kind == "formal":
        meta["license_ack"] = "测试用最小摘录；不复制原始数据集"
    return {"meta": meta, "sources": [], "benchmarks": [], "results": results}


def _result(hid, bid, score, platform="TestBench", is_test=0, version="TV1",
            result_type="public_benchmark"):
    return {"hardware_id": hid, "benchmark_id": bid, "score": score,
            "test_platform": platform, "conditions": "测试条件",
            "source_id": "src-pub", "collected_at": "2026-11-30",
            "confidence": "medium", "result_type": result_type,
            "is_test": is_test, "test_version": version, "notes": "测试记录"}


class PcDev004Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pcdev004-")
        self.db = os.path.join(self.tmp, "hardware.db")
        db.init_db(self.db)
        conn = sqlite3.connect(self.db)
        try:
            conn.executescript("""
            INSERT INTO vendors(vendor_id,name) VALUES('intel','Intel'),('nvidia','NVIDIA');
            INSERT INTO sources(source_id,source_type,name,url,accessed_at,license_note)
              VALUES('src-pub','public_benchmark','测试公开基准','https://example.com',
                     '2026-11-30','仅测试，不复制原始数据集');
            INSERT INTO hardware(hardware_id,category,vendor_id,model,source_id,confidence,updated_at)
              VALUES('cpu-a','cpu','intel','Test CPU A','src-pub','medium','2026-11-30'),
                    ('cpu-b','cpu','intel','Test CPU B','src-pub','medium','2026-11-30'),
                    ('gpu-a','gpu','nvidia','Test GPU A','src-pub','medium','2026-11-30');
            INSERT INTO benchmark_definitions(benchmark_id,name,test_item,metric,unit,
              test_version,score_direction,test_conditions,source_id)
              VALUES('pm-cpu-single','CPU Single','单核','rating','rating','TV1','higher','测试条件','src-pub'),
                    ('pm-cpu-multi','CPU Mark','多核','rating','rating','TV1','higher','测试条件','src-pub'),
                    ('pm-gpu-g3d','G3D Mark','图形','rating','rating','TV1','higher','测试条件','src-pub');
            """)
            conn.commit()
        finally:
            conn.close()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_01_import_preview_and_apply(self):
        payload = _payload([_result("cpu-a", "pm-cpu-single", 250),
                            _result("cpu-a", "pm-cpu-multi", 1000),
                            _result("cpu-b", "pm-cpu-single", 200),
                            _result("gpu-a", "pm-gpu-g3d", 3000)])
        pv = benchmark_import.preview(self.db, payload)
        self.assertTrue(pv["ok"])
        self.assertEqual(pv["counts"]["would_insert"], 4)
        applied = benchmark_import.apply_import(self.db, payload)
        self.assertEqual(applied["inserted"], 4)
        self.assertTrue(os.path.exists(self.db + ".pre-import.bak"))
        conn = sqlite3.connect(self.db)
        try:
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM benchmark_results WHERE is_test=0").fetchone()[0], 4)
        finally:
            conn.close()

    def test_02_duplicate_is_skipped(self):
        payload = _payload([_result("cpu-a", "pm-cpu-single", 250)])
        benchmark_import.apply_import(self.db, payload)
        applied = benchmark_import.apply_import(self.db, payload)
        self.assertEqual(applied["inserted"], 0)
        self.assertEqual(applied["skipped"], 1)

    def test_03_abnormal_and_mismatch_rejected_without_damage(self):
        good = _payload([_result("cpu-a", "pm-cpu-single", 250)])
        benchmark_import.apply_import(self.db, good)
        conn = sqlite3.connect(self.db)
        try:
            before = conn.execute("SELECT COUNT(*) FROM benchmark_results").fetchone()[0]
        finally:
            conn.close()
        digest = _sha(self.db)
        for bad in (
            _payload([_result("cpu-a", "pm-cpu-single", -1)]),
            _payload([_result("cpu-x", "pm-cpu-single", 100)]),
            _payload([_result("cpu-a", "pm-cpu-single", 100, version="TV9")]),
            _payload([_result("cpu-a", "pm-cpu-single", 100, result_type="estimated")]),
        ):
            pv = benchmark_import.preview(self.db, bad)
            self.assertFalse(pv["ok"])
            with self.assertRaises(ValueError):
                benchmark_import.apply_import(self.db, bad)
            self.assertEqual(_sha(self.db), digest)
        conn = sqlite3.connect(self.db)
        try:
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM benchmark_results").fetchone()[0], before)
        finally:
            conn.close()

    def test_04_test_rows_isolated_from_formal_import(self):
        bad = _payload([_result("cpu-a", "pm-cpu-single", 100, is_test=1)], "formal")
        self.assertFalse(benchmark_import.preview(self.db, bad)["ok"])
        test = _payload([_result("cpu-a", "pm-cpu-single", 100, is_test=1)], "test")
        benchmark_import.apply_import(self.db, test)
        self.assertEqual(query.benchmarks_for(self.db, "cpu-a")["has_data"], False)
        self.assertEqual(query.benchmarks_for(self.db, "cpu-a", include_test=True)["has_data"], True)

    def test_05_cpu_eval_partial_and_unknown(self):
        benchmark_import.apply_import(self.db, _payload([
            _result("cpu-a", "pm-cpu-single", 250),
            _result("cpu-a", "pm-cpu-multi", 1000),
            _result("cpu-b", "pm-cpu-single", 200),
        ]))
        a = perf_eval.evaluate_cpu(self.db, "cpu-a")
        self.assertEqual(a["status"], "ok")
        self.assertEqual(a["families_with_data"], 2)
        single = next(f for f in a["families"] if f["key"] == "single")
        entry = next(b for b in single["benchmarks"] if b["benchmark_id"] == "pm-cpu-single")
        self.assertEqual(entry["stats"]["rank"], 1)
        self.assertEqual(entry["stats"]["sample_size"], 2)
        b = perf_eval.evaluate_cpu(self.db, "cpu-b")
        self.assertEqual(b["status"], "partial")
        unknown = perf_eval.evaluate_cpu(self.db, "cpu-none")
        self.assertEqual(unknown["status"], "unknown")
        self.assertIn("没有", unknown["reason"])

    def test_06_gpu_eval_and_no_mixing(self):
        benchmark_import.apply_import(self.db, _payload([
            _result("gpu-a", "pm-gpu-g3d", 3000),
        ]))
        g = perf_eval.evaluate_gpu(self.db, "gpu-a")
        self.assertEqual(g["status"], "partial")  # 仅有图形，计算未知
        graphics = next(f for f in g["families"] if f["key"] == "graphics")
        entry = next(b for b in graphics["benchmarks"] if b["benchmark_id"] == "pm-gpu-g3d")
        self.assertEqual(entry["stats"]["sample_size"], 1)
        compute = next(f for f in g["families"] if f["key"] == "compute")
        self.assertEqual(compute["status"], "unknown")
        # 同一 benchmark 的不同版本不能被混在一起：查询必须显式指定
        conn = sqlite3.connect(self.db)
        try:
            conn.execute("INSERT INTO benchmark_results(hardware_id,benchmark_id,score,"
                         "test_version,test_platform,source_id,collected_at,confidence,"
                         "result_type,is_test) VALUES('gpu-a','pm-gpu-g3d',2000,'TV2',"
                         "'Other','src-pub','2026-11-30','medium','public_benchmark',0)")
            conn.commit()
        finally:
            conn.close()
        with self.assertRaisesRegex(ValueError, "test_version"):
            query.compare_benchmark(self.db, "pm-gpu-g3d", ["gpu-a", "gpu-a"])
        cmp1 = query.compare_benchmark(self.db, "pm-gpu-g3d", ["gpu-a", "gpu-a"], test_version="TV1")
        self.assertEqual(cmp1["items"][0]["records"][0]["score"], 3000)

    def test_07_bottleneck_rules_explain_evidence(self):
        rep = perf_eval.evaluate_config(OFFICIAL_DB, support.CONFIGS["H"]["cfg"],
                                        usage="游戏", resolution="2560×1440")
        self.assertEqual(rep["completeness"]["ok"], 6)
        self.assertGreaterEqual(len(rep["bottlenecks"]), 8)
        for rule in rep["bottlenecks"]:
            self.assertIn(rule["status"], ("data_supported", "inferred", "unknown"))
            self.assertTrue(rule["conclusion"])
            self.assertTrue(rule["evidence"])
            self.assertTrue(rule["false_positive"])
            self.assertTrue(rule["sources"] or rule["status"] == "unknown")
        self.assertTrue(all(s["caveat"] for s in rep["scenarios"]))

    def test_08_unknown_config_keeps_unknown(self):
        cfg = {"cpu": {"name": "Imaginary CPU 9999"},
               "gpu": [{"name": "Imaginary GPU 9999", "vram_bytes": 8 * 1024 ** 3}],
               "ram": {"total_gb": 16, "sticks": [{"memory_type": 26, "configured_mhz": 3200}]},
               "disks": [{"bus_type": "NVME", "media_type": "SSD"}]}
        rep = perf_eval.evaluate_config(OFFICIAL_DB, cfg, usage="游戏", resolution="1920×1080")
        self.assertEqual(rep["cpu"]["status"], "unknown")
        self.assertEqual(rep["gpu"]["status"], "unknown")
        self.assertLess(rep["completeness"]["ok"], 6)
        self.assertTrue(any(r["status"] == "unknown" for r in rep["bottlenecks"]))
        self.assertTrue(all(isinstance(r["confidence"], str) for r in rep["bottlenecks"]))

    def test_09_official_db_formal_counts(self):
        conn = sqlite3.connect(OFFICIAL_DB)
        try:
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM benchmark_results WHERE is_test=0").fetchone()[0], 21)
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM benchmark_results WHERE is_test=1").fetchone()[0], 0)
            bad = conn.execute(
                "SELECT COUNT(*) FROM benchmark_results b LEFT JOIN sources s "
                "ON s.source_id=b.source_id WHERE s.source_id IS NULL").fetchone()[0]
            self.assertEqual(bad, 0)
        finally:
            conn.close()
        report = perf_eval.evaluate_config(OFFICIAL_DB, support.CONFIGS["H"]["cfg"])
        self.assertEqual(report["cpu"]["model"], "i5-14600KF")
        self.assertEqual(report["gpu"]["model"], "RTX 5070 Ti")

    def test_10_existing_query_regression(self):
        self.assertTrue(query.find_detected(OFFICIAL_DB, "Intel Core i5-14600KF", "cpu")["matched"])
        self.assertFalse(query.find_detected(OFFICIAL_DB, "Intel Core i5-14600K", "cpu")["matched"])
        self.assertTrue(query.find_detected(OFFICIAL_DB, "NVIDIA GeForce RTX 5070 Ti", "gpu")["matched"])


    def test_11_virtual_display_does_not_mask_discrete_gpu(self):
        cfg = dict(support.CONFIGS["H"]["cfg"])
        cfg = dict(cfg)
        cfg["gpu"] = [{"name": "GameViewer Virtual Display Adapter", "vram_bytes": 0}] + list(cfg["gpu"])
        rep = perf_eval.evaluate_config(OFFICIAL_DB, cfg)
        self.assertEqual(rep["gpu"]["model"], "RTX 5070 Ti")
        self.assertEqual(rep["completeness"]["ok"], 6)
        self.assertGreaterEqual(rep["gpu_info"]["vram_gb"], 8)

if __name__ == "__main__":
    unittest.main(verbosity=2)
