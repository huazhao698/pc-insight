# -*- coding: utf-8 -*-
"""硬件数据库命令行入口。

在项目 scripts 目录运行：
  python -m hardware_db.cli search --category cpu --model 14600
  python -m hardware_db.cli show cpu-intel-i5-14600kf
  python -m hardware_db.cli bench cpu-intel-i5-14600kf
  python -m hardware_db.cli compare --bench 3dmark-timespy-graphics --ids id1,id2
  python -m hardware_db.cli missing
  python -m hardware_db.cli sources
  python -m hardware_db.cli match "Intel Core i5-14600KF"
"""
import argparse
import json
import os
import sys

from . import db, query


def _default_db():
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(root, "data", "hardware.db")


def main(argv=None):
    p = argparse.ArgumentParser(description="pc-config-helper 硬件数据库查询")
    p.add_argument("--db", default=_default_db())
    p.add_argument("--json", action="store_true", help="输出 JSON")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("search")
    s.add_argument("--category", choices=["cpu", "gpu"])
    s.add_argument("--vendor")
    s.add_argument("--model")

    show = sub.add_parser("show")
    show.add_argument("hardware_id")
    bench = sub.add_parser("bench")
    bench.add_argument("hardware_id")
    bench.add_argument("--include-test", action="store_true")

    comp = sub.add_parser("compare")
    comp.add_argument("--bench", required=True)
    comp.add_argument("--ids", required=True, help="逗号分隔的 hardware_id")

    miss = sub.add_parser("missing")
    miss.add_argument("--category", choices=["cpu", "gpu"])
    sub.add_parser("sources")
    sub.add_parser("status")
    m = sub.add_parser("match")
    m.add_argument("name")
    m.add_argument("--category", choices=["cpu", "gpu"])

    args = p.parse_args(argv)
    if not os.path.exists(args.db):
        print("数据库不存在: %s" % args.db)
        return 2
    if args.cmd == "status":
        data = db.db_status(args.db)
    elif args.cmd == "search":
        data = query.search(args.db, args.category, args.vendor, args.model)
    elif args.cmd == "show":
        data = query.get_hardware(args.db, args.hardware_id)
    elif args.cmd == "bench":
        data = query.benchmarks_for(args.db, args.hardware_id, args.include_test)
    elif args.cmd == "compare":
        data = query.compare_benchmark(args.db, args.bench, [x.strip() for x in args.ids.split(",") if x.strip()])
    elif args.cmd == "missing":
        data = query.missing_data(args.db, args.category)
    elif args.cmd == "sources":
        data = query.sources_list(args.db)
    else:
        data = query.find_detected(args.db, args.name, args.category)

    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        _pretty(args.cmd, data)
    return 0


def _pretty(cmd, data):
    if cmd == "status":
        print("数据库: %(message)s 版本=%(version)s 记录=%(records)s" % data)
    elif cmd == "search":
        if not data:
            print("未找到匹配硬件")
        for r in data:
            print("%-32s %-5s %-8s %-14s %s" % (r["hardware_id"], r["category"],
                  r["vendor_name"], r["model"], r["status"]))
    elif cmd == "show":
        if not data:
            print("未知硬件")
            return
        print("%s | %s | %s" % (data["model"], data["vendor_name"], data["status"]))
        print("来源: %s %s" % (data["source_name"], data.get("source_url") or ""))
        for k, v in data["specs"].items():
            print("  %-24s %s" % (k, "—" if v is None else v))
        if data["missing_fields"]:
            print("缺失字段:", ", ".join(data["missing_fields"]))
    elif cmd == "bench":
        if not data["has_data"]:
            print("暂无基准数据（不代表性能较差）")
        for g in data["groups"]:
            print("%s / %s (%s)" % (g["benchmark_name"], g["test_item"], g["unit"]))
            for r in g["records"]:
                print("  %s  %s  %s  %s" % (r["score"], r["result_type_label"],
                                           r["test_platform"] or "", r["source_name"]))
    elif cmd == "compare":
        print("%s / %s（%s）" % (data["benchmark"]["name"], data["benchmark"]["test_item"],
                                data["benchmark"]["unit"]))
        for it in data["items"]:
            if not it["has_data"]:
                print("  %-28s 暂无数据" % it["model"])
            for r in it["records"]:
                print("  %-28s %s" % (it["model"], r["score"]))
    elif cmd == "missing":
        for r in data:
            print("%-32s %-5s %-14s %s" % (r["hardware_id"], r["category"], r["model"], r["status"]))
    elif cmd == "sources":
        for s in data:
            print("%-18s %-9s %s" % (s["source_id"], s["source_type"], s["name"]))
    elif cmd == "match":
        print(("已匹配: %s -> %s" % (data["raw"], data["model"])) if data["matched"]
              else ("数据库暂未收录: %s（%s）" % (data["raw"], data["reason"])))


if __name__ == "__main__":
    sys.exit(main())
