# -*- coding: utf-8 -*-
"""第二来源交叉核对：太平洋电脑网产品报价（另一站的口径，只作对照，不参与定价）。

设计约束（与项目既定规则一致）：
- 不做相似度猜同款：按「必须词 / 容量词 / 排除词」三组硬规则匹配，任何一条不满足就不采用；
- 不参与 cur：只记录 cross = {source, sku, price, url}，报告与界面以「另一站参考价（SKU）」并列显示；
- 抓不到就留空，不用估算填补。
"""

import gzip
import io
import re
import ssl
import urllib.request

from datetime import datetime

BASE = "https://product.pconline.com.cn"
PAGES = {
    "显卡": BASE + "/vga/",
    "CPU": BASE + "/cpu/",
    "内存": BASE + "/memory/",
}

UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/126.0 Safari/537.36",
    "Accept-Language": "zh-CN,zh;q=0.9",
}

# (分类, 必须词, 容量/规格词, 排除词)
RULES = {
    "RTX 5060 8G": ("显卡", ["5060"], ["8G", "8GB"], ["Ti", "16G", "16GB"]),
    "RTX 5060 Ti 8G": ("显卡", ["5060", "Ti"], ["8G", "8GB"], ["16G", "16GB"]),
    "RTX 5060 Ti 16G": ("显卡", ["5060", "Ti"], ["16G", "16GB"], ["8G", "8GB"]),
    "RTX 5070 12G": ("显卡", ["5070"], ["12G", "12GB"], ["Ti", "16G", "16GB"]),
    "RTX 5070 Ti 16G": ("显卡", ["5070", "Ti"], ["16G", "16GB"], []),
    "RX 9070 16G": ("显卡", ["9070"], ["16G", "16GB"], ["XT", "GRE"]),
    "RX 9070 XT 16G": ("显卡", ["9070", "XT"], ["16G", "16GB"], ["GRE"]),
    "i5-14400F 散片": ("CPU", ["14400F"], [], ["14600"]),
    "i5-14600KF 盒装": ("CPU", ["14600KF"], [], ["14400"]),
    "i7-14700KF 盒装": ("CPU", ["14700KF"], [], []),
    "AMD 7500F 盒装": ("CPU", ["7500F"], [], []),
    "AMD 9800X3D 盒装": ("CPU", ["9800X3D"], [], []),
    "DDR4 16G 单条": ("内存", ["DDR4"], ["16GB", "16G"], ["32GB", "8GB", "×2"]),
    "DDR5 16G x2 (32G) 套条": ("内存", ["DDR5"], ["32GB", "16GB×2", "16G×2"], []),
}

ITEM_PAT = re.compile(
    r'href="(//product\.pconline\.com\.cn/[^"]*?price\.html)"[^>]*?title="([^"]{4,90})"[^>]*?>\s*￥\s?(\d{3,6})')


def _fetch(url, timeout=20):
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            raw = gzip.GzipFile(fileobj=io.BytesIO(raw)).read()
    return raw.decode("gb18030", "ignore")


def parse_page(html, category):
    """返回 [(sku, price, url)]；sku 去掉末尾的「报价」。"""
    out = []
    for href, title, price in ITEM_PAT.findall(html):
        sku = title.replace("报价", "").strip()
        p = int(price)
        if 50 <= p <= 200000:
            out.append((sku, p, "https:" + href, category))
    return out


def match(items, rule):
    """按规则挑第一个匹配（SKU 名最长者优先：名字越长说明限定的版本越具体）。"""
    _cat, must, also, forbid = rule
    ok = []
    for sku, price, url, cat in items:
        low = sku.lower()
        if any(m.lower() not in low for m in must):
            continue
        if also and not any(a.lower() in low for a in also):
            continue
        if any(f.lower() in low for f in forbid):
            continue
        ok.append((len(sku), sku, price, url, cat))
    if not ok:
        return None
    ok.sort(key=lambda x: (-x[0], x[2]))          # 名字具体优先，其次价低
    _n, sku, price, url, cat = ok[0]
    return {"sku": sku, "price": price, "url": url, "category": cat}


def fetch_cross(pages=None):
    """抓各频道页并建索引，返回 (result, fetched_at)。"""
    pages = pages or PAGES
    items = []
    for cat, url in pages.items():
        try:
            items.extend(parse_page(_fetch(url), cat))
        except Exception:
            continue
    res = {}
    for name, rule in RULES.items():
        hit = match(items, rule)
        if hit:
            res[name] = hit
    return res, datetime.now().strftime("%Y-%m-%d %H:%M")


if __name__ == "__main__":
    res, at = fetch_cross()
    print("抓到 %d 条" % len(res), at)
    for k, v in res.items():
        print("  %-24s ￥%-6d %s" % (k, v["price"], v["sku"]))
