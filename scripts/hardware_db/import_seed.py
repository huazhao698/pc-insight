# -*- coding: utf-8 -*-
"""从可审计 JSON 种子构建正式库。

- 构建前整份校验，任何非法记录整体拒绝，不产生半成品库；
- 测试成绩（is_test=1）不得写入正式库；
- 先写临时文件，成功后原子替换，避免中断留下损坏文件。
"""
import json
import os
import sqlite3
import tempfile
from datetime import datetime

from . import db
from .validate import validate_seed, validate_benchmark_result


def load_seed(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


CPU_COLUMNS = [
    "socket", "platform", "process_nm", "cores_total", "p_cores", "e_cores", "threads",
    "base_clock_ghz", "boost_clock_ghz", "l2_cache_mb", "l3_cache_mb", "tdp_w",
    "max_power_w", "memory_types", "memory_channels", "memory_speed_mt_s", "igpu_model",
]
GPU_COLUMNS = [
    "architecture", "process_nm", "die", "shader_units", "rt_cores", "tensor_cores",
    "base_clock_mhz", "boost_clock_mhz", "memory_gb", "memory_type", "memory_bus_bit",
    "memory_bandwidth_gbps", "tdp_w", "recommended_psu_w", "power_connectors",
    "pcie_interface", "outputs", "length_mm", "slots",
]


def insert_seed(conn, seed):
    errors, counts = validate_seed(seed)
    if errors:
        raise ValueError("种子校验失败（%d 项）: %s" % (len(errors), "; ".join(errors[:8])))
    if any(r.get("is_test") for r in seed.get("benchmark_results", [])):
        raise ValueError("正式库种子不得包含 is_test=1 的测试成绩")

    vendors = {}
    for rec in seed.get("cpus", []) + seed.get("gpus", []):
        vendors[rec["vendor"].lower()] = rec["vendor"]
    for vid, name in vendors.items():
        conn.execute("INSERT OR IGNORE INTO vendors(vendor_id,name) VALUES(?,?)", (vid, name))

    for s in seed.get("sources", []):
        conn.execute(
            "INSERT OR IGNORE INTO sources(source_id,source_type,name,url,accessed_at,license_note) "
            "VALUES(?,?,?,?,?,?)",
            (s["source_id"], s["source_type"], s["name"], s.get("url"),
             s["accessed_at"], s["license_note"]))

    for rec in seed.get("cpus", []) + seed.get("gpus", []):
        conn.execute(
            "INSERT INTO hardware(hardware_id,category,vendor_id,model,series,generation,"
            "release_date,source_id,confidence,updated_at,notes) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (rec["hardware_id"], rec["category"], rec["vendor"].lower(), rec["model"],
             rec.get("series"), rec.get("generation"), rec.get("release_date"),
             rec["source_id"], rec["confidence"], rec["updated_at"], rec.get("notes")))
        if rec["category"] == "cpu":
            vals = [rec.get(c) for c in CPU_COLUMNS]
            conn.execute("INSERT INTO cpu_specs(hardware_id,%s) VALUES(?,%s)" %
                         (",".join(CPU_COLUMNS), ",".join("?" * len(CPU_COLUMNS))),
                         [rec["hardware_id"]] + vals)
        elif rec["category"] == "gpu":
            vals = [rec.get(c) for c in GPU_COLUMNS]
            conn.execute("INSERT INTO gpu_specs(hardware_id,%s) VALUES(?,%s)" %
                         (",".join(GPU_COLUMNS), ",".join("?" * len(GPU_COLUMNS))),
                         [rec["hardware_id"]] + vals)

    for d in seed.get("benchmarks", []):
        conn.execute(
            "INSERT INTO benchmark_definitions(benchmark_id,name,test_item,metric,unit,"
            "test_version,score_direction,test_conditions,description,source_id) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (d["benchmark_id"], d["name"], d["test_item"], d["metric"], d["unit"],
             d.get("test_version"), d.get("score_direction") or "higher",
             d.get("test_conditions"), d.get("description"), d.get("source_id")))

    for r in seed.get("benchmark_results", []):
        insert_result(conn, r, commit=False)
    return counts


def insert_result(conn, r, commit=True):
    """供测试/独立评测录入；生产种子中 is_test 必须为 0。"""
    errors = validate_benchmark_result(r)
    if errors:
        raise ValueError("成绩校验失败: " + "; ".join(errors))
    conn.execute(
        "INSERT INTO benchmark_results(hardware_id,benchmark_id,score,test_version,test_platform,"
        "conditions,source_id,collected_at,published_at,confidence,result_type,is_test,notes) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (r["hardware_id"], r["benchmark_id"], r["score"], r["test_version"],
         r.get("test_platform"), r.get("conditions"), r["source_id"], r["collected_at"],
         r.get("published_at"), r["confidence"], r["result_type"], int(r["is_test"]),
         r.get("notes")))
    if commit:
        conn.commit()


def build_database(db_path, seed_path):
    seed = load_seed(seed_path)
    d = os.path.dirname(os.path.abspath(db_path))
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(suffix=".db", prefix="hardware-", dir=d)
    os.close(fd)
    try:
        db.init_db(tmp, reset=True)
        conn = sqlite3.connect(tmp)
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            conn.execute("BEGIN")
            counts = insert_seed(conn, seed)
            conn.execute(
                "INSERT OR REPLACE INTO schema_version(version,applied_at,description) VALUES(?,?,?)",
                (db.SCHEMA_VERSION, datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                 "V2 种子构建：%d CPU / %d GPU / %d 基准定义 / %d 正式成绩" %
                 (counts["cpus"], counts["gpus"], counts["benchmark_definitions"],
                  counts["benchmark_results"])))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
        os.replace(tmp, db_path)
        return counts
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
