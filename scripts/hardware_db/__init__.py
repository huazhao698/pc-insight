# -*- coding: utf-8 -*-
"""硬件数据库 V2：SQLite + 可追溯来源 + 规格/成绩分离 + 性能评估。"""
from .db import SCHEMA_VERSION, init_db, migrate, schema_version, db_status
from .query import (search, get_hardware, benchmarks_for, compare_benchmark,
                    missing_data, sources_list, find_detected, normalize_model,
                    benchmark_definitions)
from .import_seed import build_database, load_seed
from . import benchmark_import, perf_eval

__all__ = [
    "SCHEMA_VERSION", "init_db", "migrate", "schema_version", "db_status",
    "search", "get_hardware", "benchmarks_for", "compare_benchmark",
    "missing_data", "sources_list", "find_detected", "normalize_model",
    "benchmark_definitions", "build_database", "load_seed",
    "benchmark_import", "perf_eval",
]
