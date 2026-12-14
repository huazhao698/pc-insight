# -*- coding: utf-8 -*-
"""PC-DEV-003 硬件数据库测试。

运行：python tests\\test_hardware_db.py
测试全部使用临时数据库；写入的基准成绩均标记 is_test=1，不进入正式库。
"""
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hardware_db import db, query, import_seed, validate  # noqa: E402
import support  # noqa: E402

# 正式库在干净克隆里不存在，交给 support 现场构建等价库（见 support.official_db）
OFFICIAL_DB = support.official_db()
SEED = os.path.join(BASE, "scripts", "hardware_db", "seed_data.json")


class HardwareDbTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="hwdb-test-")
        self.db = os.path.join(self.tmp, "hardware.db")
        self._make()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _make(self):
        db.init_db(self.db)
        conn = sqlite3.connect(self.db)
        conn.row_factory = sqlite3.Row
        try:
            conn.executescript("""
            INSERT INTO vendors(vendor_id,name) VALUES('intel','Intel');
            INSERT INTO sources(source_id,source_type,name,url,accessed_at,license_note)
              VALUES('src-test','official','测试来源','https://example.com','2026-11-30','仅测试');
            INSERT INTO hardware(hardware_id,category,vendor_id,model,series,generation,release_date,
              source_id,confidence,updated_at,notes)
              VALUES('cpu-t','cpu','intel','Test CPU 100','T','G','2026-Q1','src-test','medium','2026-11-30','测试数据');
            INSERT INTO cpu_specs(hardware_id,socket,platform,process_nm,cores_total,p_cores,e_cores,
              threads,base_clock_ghz,boost_clock_ghz,l2_cache_mb,l3_cache_mb,tdp_w,max_power_w,
              memory_types,memory_channels,memory_speed_mt_s,igpu_model)
              VALUES('cpu-t','LGA-T','Desktop',10,6,6,0,12,2.5,4.4,7.5,18,65,117,'DDR5',2,4800,NULL);
            INSERT INTO benchmark_definitions(benchmark_id,name,test_item,metric,unit,
              test_version,score_direction,test_conditions)
              VALUES('bench-a','Bench A','多核','score','pts','TV1','higher','测试条件'),
                     ('bench-b','Bench B','图形','score','points','TV1','higher','测试条件');
            """)
            conn.commit()
        finally:
            conn.close()

    def _good_result(self, bench="bench-a", platform="TestBoard", score=1000, is_test=1):
        return {"hardware_id": "cpu-t", "benchmark_id": bench, "score": score,
                "test_platform": platform, "source_id": "src-test",
                "collected_at": "2026-11-30", "confidence": "medium",
                "result_type": "measured", "is_test": is_test, "test_version": "TV1"}

    def test_01_init_and_idempotent(self):
        self.assertEqual(db.schema_version(self.db), 2)
        db.init_db(self.db)
        db.init_db(self.db)
        self.assertEqual(db.schema_version(self.db), 2)
        conn = sqlite3.connect(self.db)
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM hardware").fetchone()[0], 1)
        finally:
            conn.close()

    def test_02_schema_fields(self):
        conn = sqlite3.connect(self.db)
        try:
            cols = {r[1] for r in conn.execute("PRAGMA table_info(cpu_specs)")}
            for k in ("socket", "cores_total", "threads", "base_clock_ghz", "tdp_w",
                      "memory_types", "memory_channels", "memory_speed_mt_s"):
                self.assertIn(k, cols)
            cols = {r[1] for r in conn.execute("PRAGMA table_info(benchmark_results)")}
            for k in ("benchmark_id", "score", "test_platform", "source_id",
                      "collected_at", "result_type", "confidence", "is_test", "test_version"):
                self.assertIn(k, cols)
            cols = {r[1] for r in conn.execute("PRAGMA table_info(benchmark_definitions)")}
            for k in ("test_version", "score_direction", "test_conditions"):
                self.assertIn(k, cols)
            cols = {r[1] for r in conn.execute("PRAGMA table_info(hardware_attributes)")}
            self.assertIn("attr_key", cols)
        finally:
            conn.close()

    def test_03_invalid_data_rejected(self):
        bad = {"hardware_id": "cpu-x", "category": "cpu", "vendor": "Intel",
               "model": "Bad CPU", "source_id": "src-test", "confidence": "high",
               "updated_at": "2026-11-30", "socket": "LGA", "process_nm": -1,
               "cores_total": 0, "threads": 0, "base_clock_ghz": 0, "tdp_w": 65}
        self.assertTrue(validate.validate_record(bad))
        conn = sqlite3.connect(self.db)
        try:
            with self.assertRaises(ValueError):
                import_seed.insert_result(conn, self._good_result(score=-5))
        finally:
            conn.close()

    def test_04_cpu_gpu_model_unique(self):
        conn = sqlite3.connect(self.db)
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("INSERT INTO hardware(hardware_id,category,vendor_id,model,"
                             "source_id,confidence,updated_at) "
                             "VALUES('cpu-t2','cpu','intel','Test CPU 100','src-test','medium','2026-11-30')")
        finally:
            conn.close()

    def test_05_multiple_benchmarks_same_hardware(self):
        conn = sqlite3.connect(self.db)
        try:
            import_seed.insert_result(conn, self._good_result("bench-a", "Platform-1", 1000))
            import_seed.insert_result(conn, self._good_result("bench-a", "Platform-2", 1100))
            import_seed.insert_result(conn, self._good_result("bench-b", "Platform-1", 5000))
        finally:
            conn.close()
        data = query.benchmarks_for(self.db, "cpu-t", include_test=True)
        ids = {g["benchmark_id"] for g in data["groups"]}
        self.assertEqual(ids, {"bench-a", "bench-b"})
        a = [g for g in data["groups"] if g["benchmark_id"] == "bench-a"][0]
        self.assertEqual(len(a["records"]), 2)

    def test_06_benchmarks_not_mixed(self):
        conn = sqlite3.connect(self.db)
        try:
            import_seed.insert_result(conn, self._good_result("bench-a", "P", 1000))
            import_seed.insert_result(conn, self._good_result("bench-b", "P", 5000))
        finally:
            conn.close()
        cmp_a = query.compare_benchmark(self.db, "bench-a", ["cpu-t", "cpu-t"], include_test=True)
        self.assertEqual(cmp_a["benchmark"]["benchmark_id"], "bench-a")
        # 比较接口只接受单一 benchmark_id；不会出现跨软件总分
        self.assertTrue(all("score" in r for it in cmp_a["items"] for r in it["records"]))
        self.assertIn("不合并", cmp_a["note"])

    def test_07_missing_benchmark_is_unknown(self):
        data = query.benchmarks_for(self.db, "cpu-t")
        self.assertFalse(data["has_data"])
        with self.assertRaisesRegex(ValueError, "未知基准"):
            query.compare_benchmark(self.db, "nope", ["cpu-t", "cpu-t"])

    def test_08_migration(self):
        conn = sqlite3.connect(self.db)
        try:
            conn.execute("DELETE FROM schema_version")
            conn.commit()
        finally:
            conn.close()
        self.assertEqual(db.schema_version(self.db), 0)
        self.assertEqual(db.migrate(self.db), 2)
        self.assertEqual(db.schema_version(self.db), 2)
        conn = sqlite3.connect(self.db)
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM hardware").fetchone()[0], 1)
        finally:
            conn.close()

    def test_09_test_data_isolated(self):
        conn = sqlite3.connect(self.db)
        try:
            import_seed.insert_result(conn, self._good_result(is_test=1))
        finally:
            conn.close()
        self.assertFalse(query.benchmarks_for(self.db, "cpu-t")["has_data"])
        self.assertTrue(query.benchmarks_for(self.db, "cpu-t", include_test=True)["has_data"])

    def test_10_detection_match_and_degrade(self):
        cfg = support.CONFIGS["H"]["cfg"]
        res = query.find_detected(OFFICIAL_DB, cfg["cpu"]["name"], "cpu")
        self.assertTrue(res["matched"])
        self.assertEqual(res["model"], "i5-14600KF")
        res = query.find_detected(OFFICIAL_DB, cfg["gpu"][0]["name"], "gpu")
        self.assertTrue(res["matched"])
        self.assertEqual(res["model"], "RTX 5070 Ti")
        miss = query.find_detected(OFFICIAL_DB, "NVIDIA GeForce RTX 9999", "gpu")
        self.assertFalse(miss["matched"])
        self.assertEqual(miss["raw"], "NVIDIA GeForce RTX 9999")
        # 不做相似匹配：14600K 不应命中 14600KF
        near = query.find_detected(OFFICIAL_DB, "Intel Core i5-14600K", "cpu")
        self.assertFalse(near["matched"])

    def test_11_official_db_counts_and_sources(self):
        conn = sqlite3.connect(OFFICIAL_DB)
        conn.row_factory = sqlite3.Row
        try:
            self.assertGreaterEqual(conn.execute(
                "SELECT COUNT(*) FROM hardware WHERE category='cpu'").fetchone()[0], 15)
            self.assertGreaterEqual(conn.execute(
                "SELECT COUNT(*) FROM hardware WHERE category='gpu'").fetchone()[0], 15)
            missing_src = conn.execute(
                "SELECT COUNT(*) FROM hardware h LEFT JOIN sources s ON s.source_id=h.source_id "
                "WHERE s.source_id IS NULL").fetchone()[0]
            self.assertEqual(missing_src, 0)
            self.assertGreaterEqual(conn.execute(
                "SELECT COUNT(*) FROM benchmark_results WHERE is_test=0 AND "
                "source_id IN (SELECT source_id FROM sources)").fetchone()[0], 20)
        finally:
            conn.close()

    def test_12_seed_rejects_test_rows(self):
        seed = import_seed.load_seed(SEED)
        seed.setdefault("benchmark_results", []).append({
            "hardware_id": seed["cpus"][0]["hardware_id"],
            "benchmark_id": seed["benchmarks"][0]["benchmark_id"],
            "score": 1000, "source_id": seed["sources"][0]["source_id"],
            "collected_at": "2026-11-30", "confidence": "medium",
            "result_type": "measured", "is_test": 1, "test_version": "TV1",
        })
        with self.assertRaises(ValueError):
            conn = sqlite3.connect(self.db)
            try:
                import_seed.insert_seed(conn, seed)
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
