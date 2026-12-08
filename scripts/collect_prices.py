# -*- coding: utf-8 -*-
"""
命令行价格采集（后台/计划任务用，界面里也有「抓最新价」按钮）

用法：
  python collect_prices.py --cat cpu --limit 20
  python collect_prices.py --limit 10 --dry-run
  python collect_prices.py --gap 6

规则：只采 data/tier_price_urls.json 里已对齐的型号；串行限速；失败只记原因，
      绝不写假价、绝不覆盖已有记录；最久没采的优先，保证全库轮转有上限。
"""
import argparse
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import price_hist  # noqa: E402
import price_live  # noqa: E402

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load_map():
    path = os.path.join(BASE, "data", "tier_price_urls.json")
    with io.open(path, "r", encoding="utf-8") as f:
        return (json.load(f).get("models") or {})


def main(argv=None):
    ap = argparse.ArgumentParser(description="电脑智评 · 天梯价格采集")
    ap.add_argument("--cat", default="", help="只采某一类：cpu/mbo/mem/psu/cooler")
    ap.add_argument("--limit", type=int, default=20, help="本次最多采多少个型号")
    ap.add_argument("--gap", type=float, default=price_live.GAP, help="请求间隔秒数")
    ap.add_argument("--dry-run", action="store_true", help="只列出要采的型号，不联网")
    args = ap.parse_args(argv)

    m = _load_map()
    if args.cat:
        m = {k: v for k, v in m.items() if (v.get("cat") or "") == args.cat}
    if not m:
        print("没有可采型号（映射表为空或分类不匹配）")
        return 0
    names = price_hist.pick_least_recent(list(m.keys()), args.limit)
    print("已接入 %d 款，本次选 %d 款" % (len(m), len(names)))
    if args.dry_run:
        for n in names:
            a = price_hist.agg(n)
            print("  %-28s %s" % (n, price_hist.describe(a)))
        return 0

    def progress(i, total, name, ok):
        print("  [%d/%d] %-26s %s" % (i, total, name, "成功" if ok else "失败"))
        sys.stdout.flush()

    recs, fails = price_live.collect(
        [(n, (m[n].get("cat") or args.cat or ""), m[n].get("zol")) for n in names],
        gap=args.gap, progress=progress)
    if recs:
        price_hist.append(recs)
    if fails:
        price_hist.save_errors(fails)
    print("完成：成功 %d / 失败 %d；历史写入 %s" % (len(recs), len(fails), price_hist.history_path()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
