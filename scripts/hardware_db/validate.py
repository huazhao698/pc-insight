# -*- coding: utf-8 -*-
"""硬件记录校验：不依赖第三方 jsonschema，规则与 docs/hardware_schema.md 对应。"""
import re
from datetime import datetime

CATEGORIES = {"cpu", "gpu", "motherboard", "ram", "storage", "psu", "cooler", "case"}
CONFIDENCE = {"high", "medium", "low"}
SOURCE_TYPES = {"official", "public_benchmark", "independent_review", "local", "estimate"}
RESULT_TYPES = {"measured", "public_benchmark", "estimated", "calculated"}
DATE_RE = re.compile(r"^\d{4}(-\d{2}(-\d{2})?|-Q[1-4])$")

CPU_REQUIRED = [
    "socket", "process_nm", "cores_total", "threads", "base_clock_ghz",
    "l2_cache_mb", "l3_cache_mb", "tdp_w", "memory_types",
    "memory_channels", "memory_speed_mt_s",
]
GPU_REQUIRED = [
    "architecture", "process_nm", "shader_units", "memory_gb", "memory_type",
    "memory_bus_bit", "memory_bandwidth_gbps", "tdp_w", "pcie_interface",
]
BASE_REQUIRED = [
    "hardware_id", "category", "vendor", "model", "source_id",
    "confidence", "updated_at",
]


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _check_positive(errors, rec, key, required=True, allow_none=False):
    if key not in rec or rec[key] is None:
        if required and not allow_none:
            errors.append("缺少字段 %s" % key)
        return
    if not _num(rec[key]) or rec[key] <= 0:
        errors.append("%s 必须为正数，实际 %r" % (key, rec[key]))


def validate_record(rec, category=None):
    """返回错误列表；空列表表示通过。"""
    errors = []
    if not isinstance(rec, dict):
        return ["记录不是对象"]
    cat = category or rec.get("category")
    if cat not in CATEGORIES:
        errors.append("category 非法: %r" % cat)
        return errors
    for k in BASE_REQUIRED:
        if rec.get(k) in (None, ""):
            errors.append("缺少字段 %s" % k)
    if rec.get("confidence") not in CONFIDENCE:
        errors.append("confidence 非法: %r" % rec.get("confidence"))
    if rec.get("updated_at") and not DATE_RE.match(str(rec["updated_at"])[:10]):
        errors.append("updated_at 日期格式非法: %r" % rec.get("updated_at"))
    for k in ("release_date",):
        if rec.get(k) and not DATE_RE.match(str(rec[k])[:10]):
            errors.append("%s 日期格式非法: %r" % (k, rec.get(k)))

    if cat == "cpu":
        for k in CPU_REQUIRED:
            if rec.get(k) in (None, ""):
                errors.append("CPU 缺少字段 %s" % k)
        for k in ("process_nm", "cores_total", "threads", "base_clock_ghz", "tdp_w"):
            _check_positive(errors, rec, k)
        if rec.get("boost_clock_ghz") is not None and rec["boost_clock_ghz"] < rec.get("base_clock_ghz", 0):
            errors.append("boost_clock_ghz 小于 base_clock_ghz")
        if rec.get("cores_total") and rec.get("threads") and rec["threads"] < rec["cores_total"]:
            errors.append("threads 小于 cores_total")
        if rec.get("p_cores") and rec.get("e_cores") and rec["p_cores"] + rec["e_cores"] != rec.get("cores_total"):
            errors.append("p_cores + e_cores 不等于 cores_total")
    elif cat == "gpu":
        for k in GPU_REQUIRED:
            if rec.get(k) in (None, ""):
                errors.append("GPU 缺少字段 %s" % k)
        for k in ("process_nm", "shader_units", "memory_gb", "memory_bus_bit", "tdp_w"):
            _check_positive(errors, rec, k)
        if rec.get("memory_bandwidth_gbps") is not None:
            _check_positive(errors, rec, "memory_bandwidth_gbps")
    return errors


def validate_source(src):
    errors = []
    for k in ("source_id", "source_type", "name", "accessed_at", "license_note"):
        if not src.get(k):
            errors.append("来源缺少字段 %s" % k)
    if src.get("source_type") not in SOURCE_TYPES:
        errors.append("source_type 非法: %r" % src.get("source_type"))
    if src.get("accessed_at") and not DATE_RE.match(str(src["accessed_at"])[:10]):
        errors.append("accessed_at 日期非法: %r" % src.get("accessed_at"))
    return errors


def validate_benchmark_definition(defn):
    errors = []
    for k in ("benchmark_id", "name", "test_item", "metric", "unit", "test_version"):
        if not defn.get(k):
            errors.append("基准定义缺少字段 %s" % k)
    if defn.get("score_direction") not in ("higher", "lower"):
        errors.append("score_direction 必须为 higher/lower")
    return errors


def validate_benchmark_result(row, hardware_ids=None, benchmark_ids=None):
    errors = []
    for k in ("hardware_id", "benchmark_id", "score", "test_version", "source_id",
              "collected_at", "confidence", "result_type", "is_test"):
        if row.get(k) in (None, ""):
            errors.append("成绩缺少字段 %s" % k)
    if not _num(row.get("score")) or row.get("score") <= 0:
        errors.append("score 必须为正数")
    if row.get("result_type") not in RESULT_TYPES:
        errors.append("result_type 非法: %r" % row.get("result_type"))
    if row.get("confidence") not in CONFIDENCE:
        errors.append("confidence 非法: %r" % row.get("confidence"))
    if row.get("is_test") not in (0, 1):
        errors.append("is_test 只能为 0/1")
    if hardware_ids and row.get("hardware_id") not in hardware_ids:
        errors.append("hardware_id 不存在: %r" % row.get("hardware_id"))
    if benchmark_ids and row.get("benchmark_id") not in benchmark_ids:
        errors.append("benchmark_id 不存在: %r" % row.get("benchmark_id"))
    return errors


def validate_seed(seed):
    """整份种子校验；返回 (errors, counts)。"""
    errors = []
    sources = seed.get("sources", [])
    cpus = seed.get("cpus", [])
    gpus = seed.get("gpus", [])
    defs = seed.get("benchmarks", [])
    results = seed.get("benchmark_results", [])

    source_ids = set()
    for s in sources:
        errors.extend(["来源 %s: %s" % (s.get("source_id", "?"), e) for e in validate_source(s)])
        if s.get("source_id") in source_ids:
            errors.append("来源 ID 重复: %s" % s.get("source_id"))
        source_ids.add(s.get("source_id"))

    hardware_ids = set()
    models = set()
    for rec in list(cpus) + list(gpus):
        cat = rec.get("category")
        errors.extend(["%s: %s" % (rec.get("model", "?"), e) for e in validate_record(rec)])
        if rec.get("source_id") not in source_ids:
            errors.append("%s 的 source_id 不存在: %r" % (rec.get("model"), rec.get("source_id")))
        key = (cat, str(rec.get("vendor", "")).lower(), str(rec.get("model", "")).lower())
        if key in models:
            errors.append("同类型号重复: %s / %s" % (rec.get("vendor"), rec.get("model")))
        models.add(key)
        if rec.get("hardware_id") in hardware_ids:
            errors.append("hardware_id 重复: %s" % rec.get("hardware_id"))
        hardware_ids.add(rec.get("hardware_id"))

    bench_ids = set()
    for d in defs:
        errors.extend(["基准 %s: %s" % (d.get("benchmark_id", "?"), e) for e in validate_benchmark_definition(d)])
        if d.get("benchmark_id") in bench_ids:
            errors.append("benchmark_id 重复: %s" % d.get("benchmark_id"))
        bench_ids.add(d.get("benchmark_id"))

    for r in results:
        errors.extend(validate_benchmark_result(r, hardware_ids, bench_ids))
        if r.get("source_id") not in source_ids:
            errors.append("成绩 source_id 不存在: %r" % r.get("source_id"))
    return errors, {"cpus": len(cpus), "gpus": len(gpus),
                    "benchmark_definitions": len(defs), "benchmark_results": len(results)}
