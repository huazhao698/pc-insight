# -*- coding: utf-8 -*-
"""
天梯型号实时价采集（单文件、纯标准库、可打包）

口径：只采「ZOL 中关村在线详情页的参考报价」，标注为
      S2 / 媒体参考价（非实时成交价）。详情页的商家列表是 JS 渲染的，
      静态抓不到多店铺价，因此不承诺「全网最低成交价」。

真实性约束：
  1. 必须先在详情页标题里核对到型号关键词，对不上就判为未收录，返回 None；
  2. 解析不到价格就返回 None，绝不返回估算值；
  3. 价格必须落在 20 ~ 500000 元区间，明显异常判失败；
  4. 每次返回都带 url / raw / at，可回查。

时效性约束：全局单线程、固定间隔（默认 4.0s），只做增量，不做并发轰炸。
"""
import gzip
import io
import re
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime

try:
    from core.contract import get_logger, log_once
except Exception:      # 单独跑本模块时也能拿到一个可用日志器
    import logging
    def get_logger():
        return logging.getLogger("pc_config_helper")
    def log_once(key, msg, level=logging.WARNING, exc_info=False):
        get_logger().log(level, msg, exc_info=exc_info)
        return True

LOG = get_logger()

ZOL = "https://detail.zol.com.cn"
SEARCH = "https://search.zol.com.cn/s/all.php?kword=%s"

UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome /126.0 Safari/537.36".replace(" /", "/"),
    "Referer": "https://detail.zol.com.cn/",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9",
}

# 天梯分类 -> ZOL 详情页路径段；不确定的留空表示不限制
CAT_PATH = {"cpu": "cpu", "gpu": "vga", "mbo": "motherboard", "mem": "memory",
            "psu": "power", "ssd": "solid_state_drive", "cooler": "cooling_product", "case": "case", "lcd": "lcd"}

GAP = 4.0
TIMEOUT = 12
_last = [0.0]
_lock = threading.Lock()


def _throttle(gap=None):
    g = GAP if gap is None else gap
    with _lock:
        wait = g - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()


def _get(url, timeout=TIMEOUT, gap=None):
    _throttle(gap)
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            data = gzip.GzipFile(fileobj=io.BytesIO(data)).read()
        return data


def _dec(data):
    for enc in ("gbk", "utf-8"):
        try:
            return data.decode(enc, "ignore")
        except Exception:
            pass
    return data.decode("utf-8", "ignore")


def _flat(s):
    return re.sub(r"\s+", "", str(s or "")).lower()


def _tokens(name):
    """型号里最长的字母数字片段，用于在标题里核对，对不上就不采"""
    parts = re.findall(r"[0-9a-zA-Z]+", str(name or ""))
    parts = [p.lower() for p in parts if len(p) >= 4]
    if not parts:
        parts = [p.lower() for p in re.findall(r"[0-9a-zA-Z]+", str(name or "")) if len(p) >= 2]
    if not parts:
        return []
    longest = max(len(p) for p in parts)
    return [p for p in parts if len(p) >= max(4, longest - 1)]


def _title(html):
    m = re.search(r"<title>(.*?)</title>", html, re.S | re.I)
    return _flat(m.group(1)) if m else ""


def resolve_url(name, cat="", verify=True):
    """型号名 -> ZOL 详情页 URL；核对不上标题就返回 None（不猜）"""
    toks = _tokens(name)
    if not toks:
        return None
    # ZOL 搜索页按 GBK 解码查询词：中文词用 UTF-8 编码去查会返回空结果（中文型号永远搜不到）
    htmls = []
    for enc in ("gbk", "utf-8"):
        try:
            q = urllib.parse.quote(str(name), encoding=enc)
        except Exception:
            continue
        try:
            htmls.append(_dec(_get(SEARCH % q)))
        except Exception:
            # 批量采集里每个型号都可能失败一次，首次留堆栈，其余靠 price_errors.json 追溯
            log_once("price_live:search", "ZOL 搜索页请求失败，判定未收录", exc_info=True)
            continue
        if "detail.zol.com.cn" in htmls[-1]:
            break
    if not htmls:
        return None
    want_cat = CAT_PATH.get(cat, "")
    cands = []
    for html in htmls:
        for m in re.finditer(r'href="(?:https?:)?//detail\.zol\.com\.cn/([a-z_]+)/index(\d+)\.shtml"', html):
            path_cat, idx = m.group(1), m.group(2)
            if want_cat and path_cat != want_cat:
                continue
            url = "%s/%s/index%s.shtml" % (ZOL, path_cat, idx)
            if url not in cands:
                cands.append(url)
    for url in cands[:3]:
        if not verify:
            return url
        try:
            page = _dec(_get(url))
        except Exception:
            log_once("price_live:verify:%s" % url,
                     "详情页校验请求失败，跳过候选：%s" % url, exc_info=True)
            continue
        head = _title(page)
        if any(t in head for t in toks):
            return url
    return None


def fetch_price(url, gap=None):
    """详情页 -> {"price", "raw", "url", "at"}；解析不到返回 None

    gap：请求间隔（秒）。整页行情抓取用默认 GAP；方案页只抓少数型号时可传更小的值。
    """
    try:
        html = _dec(_get(url, gap=gap))
    except Exception:
        log_once("price_live:detail", "详情页请求失败，本次无价", exc_info=True)
        return None
    m = re.search(r'<b class="price-type">\s*[¥￥]?\s*([\d,]+)\s*</b>', html)
    if not m:
        m = re.search(r'class="price-type">\s*[¥￥]?\s*([\d,]+)', html)
    if not m:
        return None
    try:
        price = int(m.group(1).replace(",", ""))
    except Exception:
        return None
    if not (20 <= price <= 500000):
        return None
    raw = re.sub(r"\s+", " ", m.group(0))[:80]
    return {"price": price, "raw": raw, "url": url,
            "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}


TOP = "https://top.zol.com.cn/compositor/%s.html"
TOP_CAT = {"cpu": "cpu", "gpu": "vga", "mbo": "motherboard", "mem": "memory",
           "psu": "power", "cooler": "sanreqi"}


def _flat_key(s):
    """去掉空格与常见分隔符，保留中文与字母数字：中文尾部修饰词必须参与边界判断，
    否则「GeForce RTX 3060」会把「影驰 RTX 3060 骁将」当成同一款。"""
    return re.sub(r"[ \t\-_/·（）()【】\[\]]+", "", str(s or "")).lower()


CAPACITY = ("8g", "12g", "16g", "24g", "32g", "48g", "64g", "1t", "2t", "4t", "500g", "480g")


def tier_keys(name):
    """由天梯名称生成若干候选 key（去掉容量/包装等后缀），用于严格匹配"""
    flat = _flat_key(name)
    keys = [flat] if len(flat) >= 6 else []
    for cap in CAPACITY:
        if flat.endswith(cap) and len(flat) - len(cap) >= 6:
            keys.append(flat[: -len(cap)])
    return keys


def _matches(key, zol_name):
    """key 必须完整出现在 zol 名称里，且后一位不能是字母（防 5070 误配 5070Ti）"""
    f = _flat_key(zol_name)
    start = 0
    while True:
        pos = f.find(key, start)
        if pos < 0:
            return False
        nxt = f[pos + len(key): pos + len(key) + 1]
        if not nxt:
            return True
        if nxt.isascii() and nxt.isalnum():
            return False
        if not nxt.isascii():
            return False          # 中文修饰词跟着，说明是另一款
        start = pos + 1


def build_index(cat, pages=1, gap=GAP):
    """
    排行榜页 -> [(zol 名称, 详情页 URL)]；只取锚文本与详情链接成对的条目。
    只做「型号名 + 链接」索引，不取价（排行榜页价格是 JS 渲染的）。
    """
    slug = TOP_CAT.get(cat)
    if not slug:
        return []
    out, seen = [], set()
    for p in range(1, pages + 1):
        url = TOP % slug if p == 1 else (TOP % slug).replace(".html", "/%d.html" % p)
        try:
            html = _dec(_get(url, gap=gap))
        except Exception:
            continue
        for m in re.finditer(
                r'href="(?:https?:)?//detail\.zol\.com\.cn/([a-z]+)/index(\d+)\.shtml"[^>]*>([^<]{2,60})<', html):
            pcat, idx, nm = m.group(1), m.group(2), m.group(3).strip()
            u = "%s/%s/index%s.shtml" % (ZOL, pcat, idx)
            if u in seen or not nm:
                continue
            seen.add(u)
            out.append((nm, u))
    return out


def map_models(tier_rows, index, cat):
    """
    tier_rows: [{"name":...}]；index: build_index 结果
    返回 {tier 名称: {"zol_name":..., "zol": url}}
    只有 key 严格命中且边界合法才写入，宁缺不错。
    """
    mapping = {}
    for row in tier_rows:
        name = row.get("name") or ""
        keys = tier_keys(name)
        if not keys:
            continue
        best = None
        for zname, zurl in index:
            for k in keys:
                if _matches(k, zname):
                    best = (zname, zurl)
                    break
            if best:
                break
        if best:
            mapping[name] = {"zol_name": best[0], "zol": best[1], "cat": cat}
    return mapping


def collect_one(name, cat, url=None):
    """单个型号完整流程，返回 (record, outcome)；outcome 说明失败原因"""
    u = url or resolve_url(name, cat)
    if not u:
        return None, "未收录（ZOL 搜索结果里没有标题对得上的型号）"
    p = fetch_price(u)
    if not p:
        return None, "未取到参考报价"
    p.update({"name": name, "cat": cat, "source": "zol-ref",
              "level": "S2", "platform": "ZOL 参考报价（媒体参考价，非成交价）"})
    return p, ""


def collect(batch, gap=GAP, progress=None, stop=None):
    """
    batch: [(name, cat, url_or_None)]
    串行、限速；失败不写记录。返回 (records, failures)
    """
    recs, fails = [], []
    for i, item in enumerate(batch):
        if stop is not None and stop.is_set():
            break
        name, cat = item[0], item[1]
        url = item[2] if len(item) > 2 else None
        try:
            rec, why = collect_one(name, cat, url)
        except Exception as exc:
            rec, why = None, "异常：%s" % type(exc).__name__
        if rec:
            recs.append(rec)
        else:
            fails.append({"name": name, "cat": cat, "reason": why})
        if progress:
            try:
                progress(i + 1, len(batch), name, bool(rec))
            except Exception:
                LOG.debug("采集进度回调失败（界面已关闭？）", exc_info=True)
    return recs, fails
