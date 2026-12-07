# -*- coding: utf-8 -*-
"""构建正式硬件数据库：scripts/hardware_db/seed_data.json -> data/hardware.db。"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from hardware_db import build_database  # noqa: E402


def main():
    db_path = os.path.join(ROOT, "data", "hardware.db")
    seed = os.path.join(ROOT, "scripts", "hardware_db", "seed_data.json")
    counts = build_database(db_path, seed)
    print("DB=%s" % db_path)
    print("SIZE=%d" % os.path.getsize(db_path))
    print("CPU=%d GPU=%d BENCH_DEFS=%d BENCH_RESULTS=%d" %
          (counts["cpus"], counts["gpus"], counts["benchmark_definitions"],
           counts["benchmark_results"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
