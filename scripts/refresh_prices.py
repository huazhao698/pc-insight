# -*- coding: utf-8 -*-
"""
行情刷新入口 (refresh_prices.py)
用于校验并展示 data/prices.json 的价格数据，不联网抓取。

用法:
  python scripts/refresh_prices.py            # 校验并显示快照（原有行为）
  python scripts/refresh_prices.py --stale    # 只显示超过 7 天未更新的条目
  python scripts/refresh_prices.py --stale --days 14   # 自定义阈值（默认 7 天）

日期口径（优先级从高到低）:
  item["updated"] > category["updated"] > meta["updated"]
无日期或日期无法解析时，按“无法证明新鲜”处理，计入过期列表并标注“日期缺失/无效”。
"""
import argparse
import datetime
import json
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRICES_PATH = os.path.join(BASE, "data", "prices.json")
DEFAULT_MAX_DAYS = 7


def load_prices(path=None):
    with open(path or PRICES_PATH, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def parse_date(value):
    """返回 date；无法解析返回 None。支持 YYYY-MM-DD / YYYY/MM/DD。"""
    if not value or not isinstance(value, str):
        return None
    for fmt in ("%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.datetime.strptime(value.strip(), fmt).date()
        except ValueError:
            continue
    return None


def effective_date(item, category, prices):
    """条目实际生效日期 + 来源层级。"""
    for level, holder in (("item", item), ("category", category),
                          ("meta", prices.get("meta") or {})):
        raw = holder.get("updated")
        if raw:
            return raw, level, parse_date(raw)
    return None, "missing", None


def find_stale(prices, today=None, max_days=DEFAULT_MAX_DAYS):
    """返回过期条目列表；每条含 category/name/date/days/reason。"""
    today = today or datetime.date.today()
    stale = []
    for cat in prices.get("categories") or []:
        for it in cat.get("items") or []:
            raw, level, d = effective_date(it, cat, prices)
            if d is None:
                stale.append({
                    "category": cat.get("name", ""), "name": it.get("name", ""),
                    "date": raw or "未标注", "days": None, "level": level,
                    "reason": "日期缺失/无效",
                })
                continue
            days = (today - d).days
            if days > max_days:
                stale.append({
                    "category": cat.get("name", ""), "name": it.get("name", ""),
                    "date": d.isoformat(), "days": days, "level": level,
                    "reason": f"超过 {max_days} 天",
                })
    return stale


def print_stale(prices, stale, max_days):
    if not stale:
        print(f"没有超过 {max_days} 天未更新的条目。")
        return
    print(f"超过 {max_days} 天未更新的条目: {len(stale)} 项")
    for s in stale:
        days = f"{s['days']} 天" if s["days"] is not None else s["reason"]
        print(f"  [{s['category']}] {s['name']:<24} 日期 {s['date']:<12} {days}")


def _fmt(val):
    """缺价/无历史样本统一显示 —（新增条目 low/high 可能为 null）。"""
    if val in (None, ""):
        return "—"
    if isinstance(val, (int, float)):
        return f"{int(val):,}"
    return str(val)


def main(argv=None):
    parser = argparse.ArgumentParser(add_help=True, description="行情校验/新鲜度检查（不联网）")
    parser.add_argument("--stale", action="store_true", help="只显示超过阈值未更新的条目")
    parser.add_argument("--days", type=int, default=DEFAULT_MAX_DAYS, help="过期阈值天数（默认 7）")
    args = parser.parse_args(argv)

    try:
        prices = load_prices()
    except Exception as e:
        print(f"读取 {PRICES_PATH} 失败: {e}")
        return 2

    updated = (prices.get("meta") or {}).get("updated", "未知")
    print(f"行情库更新日期: {updated}")
    d = parse_date(updated)
    if d:
        days = (datetime.date.today() - d).days
        flag = "新鲜" if days <= 3 else ("较旧" if days <= DEFAULT_MAX_DAYS else "过期")
        print(f"距今 {days} 天 ({flag})")

    if args.stale:
        print_stale(prices, find_stale(prices, max_days=args.days), args.days)
        return 0

    for cat in prices.get("categories") or []:
        print(f"\n=== {cat.get('name', '')} ===")
        for it in cat.get("items") or []:
            print(f"  {it.get('name', ''):<24} 现价¥{_fmt(it.get('cur')):<8} "
                  f"最低¥{_fmt(it.get('low')):<8} 最高¥{_fmt(it.get('high')):<8} "
                  f"涨跌:{_fmt(it.get('trend'))}")
    print("\n提示: 如需刷新行情, 请让豆包更新 prices.json (推荐), 或手动编辑该文件。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
