# -*- coding: utf-8 -*-
"""在线基准刷新（bench_live）与评测叠加的测试。

全部离线：网络请求被替换为固定 HTML，缓存写到临时目录。
"""
import os
import sqlite3
import sys
import tempfile
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bench_live  # noqa: E402
from hardware_db import benchmark_import, db, perf_eval  # noqa: E402

CPU_HTML = """
<html><head><title>Intel Core i5-14600KF Benchmark</title></head><body>
<div>Multithread Rating</div>
<div style="font-family: Arial;font-size: 44px;font-weight: bold;">38189</div>
<div style="font-size:10px;">Single Thread Rating</div>
<div style="font-family: Arial;font-size: 44px;font-weight: bold;">4250</div>
</body></html>
"""

GPU_LIST_HTML = """
<TABLE><TR id="gpu4606"><TD><A HREF="video_lookup.php?gpu=GeForce+RTX+4090&amp;id=4606">GeForce RTX 4090</A></TD><TD>38014</TD>
<TD>3</TD></TR>
<TR id="gpu4850"><TD><A HREF="video_lookup.php?gpu=GeForce+RTX+4060&amp;id=4850">GeForce RTX 4060</A></TD><TD>19474</TD>
<TD>3</TD></TR></TABLE>
"""

GPU_PAGE_HTML = """
<html><head><title>PassMark - GeForce RTX 5070 Ti - Price performance comparison</title></head>
<body><span>Average G3D Mark</span>
<span style="font-family: Arial, Helvetica, sans-serif;font-size: 44px;font-weight: bold;">32339</span>
</body></html>
"""


def _payload(results):
    return {"meta": {"data_kind": "formal", "collected_at": "2026-11-30",
                     "license_ack": "测试用最小摘录"},
            "sources": [], "benchmarks": [], "results": results}


def _result(hid, bid, score, version="TV1"):
    return {"hardware_id": hid, "benchmark_id": bid, "score": score,
            "test_platform": "TestBench", "conditions": "测试条件",
            "source_id": "src-pub", "collected_at": "2026-11-30",
            "confidence": "medium", "result_type": "public_benchmark",
            "is_test": 0, "test_version": version, "notes": "测试记录"}


class ParseTest(unittest.TestCase):
    def test_cpu_parse(self):
        got = bench_live.parse_cpu(CPU_HTML)
        self.assertEqual(got["pm-cpu-multi"], 38189)
        self.assertEqual(got["pm-cpu-single"], 4250)

    def test_cpu_parse_empty(self):
        self.assertEqual(bench_live.parse_cpu("<html></html>"), {})

    def test_gpu_parse(self):
        self.assertEqual(bench_live.parse_gpu(GPU_PAGE_HTML), {"pm-gpu-g3d": 32339})

    def test_gpu_list_and_match(self):
        rows = bench_live.gpu_list_rows(GPU_LIST_HTML)
        self.assertEqual(len(rows), 2)
        self.assertEqual(bench_live.match_gpu(rows, "RTX 4090")["score"], 38014)
        # 精确匹配不到就不猜
        self.assertIsNone(bench_live.match_gpu(rows, "RTX 5090"))

    def test_model_ok_blocks_redirect(self):
        self.assertTrue(bench_live.model_ok("Intel Core i5-14600KF Benchmark", "i5-14600KF"))
        self.assertFalse(bench_live.model_ok("PassMark - GeForce RTX 5070 Ti", "RTX 4060"))

    def test_summary_text(self):
        txt = bench_live.summary_text({"at": "2026-12-22 02:00:00", "ok": 12, "total": 13,
                                       "errors": [{"model": "RTX 4060", "reason": "x"}]})
        self.assertIn("12/13", txt)
        self.assertIn("RTX 4060", txt)
        self.assertIn("尚未联网刷新", bench_live.summary_text(None))


class CacheTest(unittest.TestCase):
    def test_save_load_roundtrip(self):
        tmp = tempfile.mkdtemp(prefix="benchlive-")
        data = {"at": "2026-12-22 02:00:00", "ok": 1, "total": 1,
                "scores": {"cpu-a": {"pm-cpu-multi": 123}}, "models": {}, "errors": []}
        path = bench_live.save(data, tmp)
        self.assertTrue(os.path.exists(path))
        self.assertEqual(bench_live.load(tmp)["scores"]["cpu-a"]["pm-cpu-multi"], 123)

    def test_load_missing_returns_none(self):
        self.assertIsNone(bench_live.load(tempfile.mkdtemp(prefix="benchlive-none-")))


class RefreshTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="benchlive-db-")
        self.db = os.path.join(self.tmp, "hardware.db")
        db.init_db(self.db)
        conn = sqlite3.connect(self.db)
        try:
            conn.executescript("""
            INSERT INTO vendors(vendor_id,name) VALUES('intel','Intel'),('nvidia','NVIDIA');
            INSERT INTO sources(source_id,source_type,name,url,accessed_at,license_note)
              VALUES('src-pub','public_benchmark','测试公开基准',
                     'https://www.cpubenchmark.net/cpu.php?cpu=Intel+Core+i5-14600KF',
                     '2026-11-30','仅测试，不复制原始数据集');
            INSERT INTO hardware(hardware_id,category,vendor_id,model,source_id,confidence,updated_at)
              VALUES('cpu-a','cpu','intel','i5-14600KF','src-pub','medium','2026-11-30'),
                    ('cpu-b','cpu','intel','i9-13900K','src-pub','medium','2026-11-30'),
                    ('gpu-a','gpu','nvidia','RTX 4090','src-pub','medium','2026-11-30');
            INSERT INTO benchmark_definitions(benchmark_id,name,test_item,metric,unit,
              test_version,score_direction,test_conditions,source_id)
              VALUES('pm-cpu-multi','CPU Mark','多核','rating','rating','TV1','higher','测试条件','src-pub'),
                    ('pm-cpu-single','CPU Single','单核','rating','rating','TV1','higher','测试条件','src-pub'),
                    ('pm-gpu-g3d','G3D Mark','图形','rating','rating','TV1','higher','测试条件','src-pub');
            """)
            conn.commit()
        finally:
            conn.close()
        benchmark_import.apply_import(self.db, _payload([
            _result("cpu-a", "pm-cpu-multi", 30000),
            _result("cpu-a", "pm-cpu-single", 4000),
            _result("cpu-b", "pm-cpu-multi", 50000),
            _result("cpu-b", "pm-cpu-single", 4500),
            _result("gpu-a", "pm-gpu-g3d", 37000),
        ]))
        self._orig_get = bench_live._get

    def tearDown(self):
        bench_live._get = self._orig_get

    def _fake_get(self, url, timeout=None, gap=None):
        if "gpu_list" in url:
            return GPU_LIST_HTML
        if "i5-14600KF" in url or "cpu.php" in url:
            return CPU_HTML
        raise RuntimeError("unreachable")

    def test_refresh_skips_mismatched_and_keeps_local(self):
        def fake(url, timeout=None, gap=None):
            if "gpu_list" in url:
                return GPU_LIST_HTML
            if "i5-14600KF" in url:
                return CPU_HTML
            # i9-13900K 的请求返回了别人的页面 -> 必须被丢弃
            return CPU_HTML
        bench_live._get = fake
        res = bench_live.refresh(self.db, gap=0)
        self.assertEqual(res["total"], 3)
        self.assertEqual(res["scores"]["cpu-a"]["pm-cpu-multi"], 38189)
        self.assertEqual(res["scores"]["gpu-a"]["pm-gpu-g3d"], 38014)
        self.assertNotIn("cpu-b", res["scores"])
        self.assertTrue(any(e["model"] == "i9-13900K" for e in res["errors"]))

        diff = {(c["hardware_id"], c["benchmark_id"]): c for c in bench_live.compare(res, self.db)}
        self.assertIn(("cpu-a", "pm-cpu-multi"), diff)
        self.assertAlmostEqual(diff[("cpu-a", "pm-cpu-multi")]["delta_pct"], 27.3, places=1)


class OverlayTest(unittest.TestCase):
    """在线值要进入相对位置计算，并且能被追溯到在线刷新时间。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="benchlive-overlay-")
        self.db = os.path.join(self.tmp, "hardware.db")
        db.init_db(self.db)
        conn = sqlite3.connect(self.db)
        try:
            conn.executescript("""
            INSERT INTO vendors(vendor_id,name) VALUES('intel','Intel');
            INSERT INTO sources(source_id,source_type,name,url,accessed_at,license_note)
              VALUES('src-pub','public_benchmark','测试公开基准','https://example.com',
                     '2026-11-30','仅测试');
            INSERT INTO hardware(hardware_id,category,vendor_id,model,source_id,confidence,updated_at)
              VALUES('cpu-a','cpu','intel','Test CPU A','src-pub','medium','2026-11-30'),
                    ('cpu-b','cpu','intel','Test CPU B','src-pub','medium','2026-11-30');
            INSERT INTO benchmark_definitions(benchmark_id,name,test_item,metric,unit,
              test_version,score_direction,test_conditions,source_id)
              VALUES('pm-cpu-multi','CPU Mark','多核','rating','rating','TV1','higher','测试条件','src-pub');
            """)
            conn.commit()
        finally:
            conn.close()
        benchmark_import.apply_import(self.db, _payload([
            _result("cpu-a", "pm-cpu-multi", 30000),
            _result("cpu-b", "pm-cpu-multi", 40000),
        ]))

    def _entry(self, result):
        fam = next(f for f in result["families"] if f["key"] == "multi")
        return next(b for b in fam["benchmarks"] if b["benchmark_id"] == "pm-cpu-multi")

    def test_overlay_changes_rank_and_keeps_library_intact(self):
        base = perf_eval.evaluate_cpu(self.db, "cpu-a")
        self.assertEqual(self._entry(base)["stats"]["rank"], 2)
        live = {"at": "2026-12-22 02:00:00",
                "scores": {"cpu-a": {"pm-cpu-multi": 45000}},
                "models": {"cpu-a": {"url": "https://example.com/a"}}}
        got = perf_eval.evaluate_cpu(self.db, "cpu-a", live)
        entry = self._entry(got)
        self.assertEqual(entry["my_score"], 45000)
        self.assertEqual(entry["stats"]["rank"], 1)
        self.assertEqual(entry["live"]["at"], "2026-12-22 02:00:00")
        self.assertEqual(entry["live"]["local_score"], 30000)
        self.assertEqual(entry["live_sample_size"], 1)
        # 本机库没被改写
        again = perf_eval.evaluate_cpu(self.db, "cpu-a")
        self.assertEqual(self._entry(again)["my_score"], 30000)

    def test_peer_overlay_also_applies(self):
        live = {"at": "2026-12-22 02:00:00",
                "scores": {"cpu-b": {"pm-cpu-multi": 20000}}, "models": {}}
        got = perf_eval.evaluate_cpu(self.db, "cpu-a", live)
        entry = self._entry(got)
        self.assertEqual(entry["live_sample_size"], 1)
        self.assertEqual(entry["stats"]["rank"], 1)
        self.assertIsNone(entry["live"])

    def test_data_dates(self):
        dates = perf_eval.data_dates(self.db)
        self.assertEqual(dates["max"], "2026-11-30")
        self.assertEqual(dates["count"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
