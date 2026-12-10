# -*- coding: utf-8 -*-
"""
ZOL 中关村在线 实时行情抓取器（单文件、纯标准库，打包进 exe）
- 来源：detail.zol.com.cn 各硬件详情页的"商家报价"区（京东/天猫/淘宝等平台 + 店铺价，ZOL 每日更新）
- 机制：每个目标型号配置 [详情页URL] 优先；详情页失败时回退 [系列列表页 + 关键词] 动态找替代型号
- 频率控制：全局并发2、请求间隔4.0s、超时10s、重试2次，避免触发限流
- 名称约束：TARGETS 的 key 必须与 data/prices.json 的 item.name 完全一致，否则抓到也合不进去
- 失败容错：单型号失败不影响其他；整体失败由调用方回退内置行情
"""
import urllib.request
import gzip
import io
import re
import json
import threading
import time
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

ZOL_BASE = "https://detail.zol.com.cn"

UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
    "Referer": "https://detail.zol.com.cn/",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9",
}

# 目标型号 -> (详情页路径, 回退系列列表页, 回退关键词)
TARGETS = {
    "RTX 5060 8G": ("/vga/index2131426.shtml", "/vga/s11072/", "战斧"),
    "RTX 5060 Ti 8G": ("/vga/index2131017.shtml", "/vga/s11070/", "5060 Ti 豪华版 8GB"),
    "RTX 5060 Ti 16G": ("/vga/index2130983.shtml", "/vga/s11070/", "5060 Ti GAMING OC 16G"),
    "RTX 5070 12G": ("/vga/index2140374.shtml", "/vga/s11071/", "星云"),
    "RTX 5070 Ti 16G": ("/vga/index2121275.shtml", "/vga/s11069/", "TUF"),
    "RX 9070 16G": ("", "/vga/s11097/", "超合金PRO"),
    "RX 9070 XT 16G": ("/vga/index2141540.shtml", "/vga/s11098/", "超合金PRO"),
    "i5-14400F 散片": ("/cpu/index1972499.shtml", "/cpu/", "14400F"),
    "i5-14600KF 盒装": ("/cpu/index1995278.shtml", "/cpu/", "14600KF"),
    "i7-14700KF 盒装": ("", "/cpu/", "14700KF"),
    "AMD 7500F 盒装": ("/cpu/index1796349.shtml", "/cpu/", "7500F"),
    "AMD 9800X3D 盒装": ("", "/cpu/", "9800X3D"),
    "DDR4 16G 单条": ("/memory/index1403967.shtml", "/memory/", "银爵"),
    "DDR5 16G x2 (32G) 套条": ("/memory/index1440043.shtml", "/memory/", "银爵 32GB"),
    # SSD 列表页持续限流，暂回退内置行情（报告会标注"实时源暂缺"）
}

_lock = threading.Lock()
_last_req = 0.0
_MIN_GAP = 4.0


def _http_get(url, timeout=10, tries=2):
    global _last_req
    for attempt in range(tries):
        with _lock:
            wait = _MIN_GAP - (time.time() - _last_req)
            if wait > 0:
                time.sleep(wait)
            _last_req = time.time()
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    data = gzip.GzipFile(fileobj=io.BytesIO(data)).read()
                return data
        except Exception:
            if attempt == tries - 1:
                raise
            log_once("fetch_live:retry:%s" % url, "实时行情请求失败，%.1fs 后重试：%s" % (2.5, url),
                     exc_info=True)
            time.sleep(2.5)


def _decode(data):
    try:
        return data.decode("gbk", "ignore")
    except Exception:
        return data.decode("utf-8", "ignore")


def _list_detail_urls(list_path, keyword):
    """抓系列列表页，按关键词返回第一个匹配的详情页路径"""
    html = _decode(_http_get(ZOL_BASE + list_path))
    for m in re.finditer(r'href="(/(?:vga|cpu|memory|ssd)/index\d+\.shtml)"[^>]*title="([^"]{2,80})"', html):
        title, path = m.group(2), m.group(1)
        if keyword.lower() in title.lower():
            return path
    return None


def _parse_merchant_prices(html):
    """解析详情页【旧版内联】商家报价：返回 [(平台, 价格)]，按价格升序"""
    pairs = re.findall(
        r'class="m-name">\s*([^<]{1,20}?)\s*<span class="m-price _j_price_num">\s*[¥￥]\s*([\d,]+(?:\.\d+)?)\s*</span>',
        html,
    )
    out = []
    for name, price in pairs:
        try:
            p = int(price.replace(",", ""))
        except Exception:
            continue
        if 50 <= p <= 200000:
            out.append((name.strip(), p))
    out.sort(key=lambda x: x[1])
    return out


def _parse_price_subpage(html):
    """解析【新版】商家报价子页 (*/price.shtml)：按 merchant__item 块提取 (店铺名, 价格)"""
    out = []
    blocks = re.split(r'class="[^"]*merchant__item', html)
    for blk in blocks[1:]:
        blk = blk[:3000]
        mname = re.search(r'<h3>\s*<a[^>]*?(?:title="([^"]{2,30})")?[^>]*>([^<]{2,30})</a>', blk, re.S)
        mprice = re.search(r'price-href buy-btn">\s*[¥￥]\s*([\d,]+)', blk)
        if not mname or not mprice:
            continue
        shop = (mname.group(1) or mname.group(2) or "").strip()
        try:
            p = int(mprice.group(1).replace(",", ""))
        except Exception:
            continue
        if 50 <= p <= 200000:
            out.append((shop, p))
    out.sort(key=lambda x: x[1])
    return out


def _reference_price(html):
    """详情页参考报价兜底：返回 int 或 None"""
    m = re.search(r'<b class="price-type">\s*([\d,]+)\s*</b>', html)
    if m:
        try:
            return int(m.group(1).replace(",", ""))
        except Exception:
            return None
    return None


def _fetch_one(name, detail_path, list_path, keyword):
    """返回 dict 或 None"""
    paths = []
    if detail_path:
        paths.append(detail_path)
    elif list_path:
        # 先尝试用列表页找匹配型号
        try:
            p = _list_detail_urls(list_path, keyword)
            if p:
                paths.append(p)
        except Exception:
            log_once("fetch_live:list:%s" % list_path,
                     "系列列表页解析失败，改用列表页直抓：%s" % list_path, exc_info=True)
        # 无详情页路径时也直接抓列表页本身（部分列表页带商家价）
        paths.append(list_path)
    for path in paths:
        try:
            html = _decode(_http_get(ZOL_BASE + path))
            pairs = _parse_merchant_prices(html)  # 旧版内联商家价
            if not pairs:
                # 新版：商家报价在独立子页，找 _j_local_price 的 data-url
                m = re.search(r'id="_j_local_price"[^>]*data-url="([^"]+)"', html) \
                    or re.search(r'data-url="([^"]*?price\.shtml)"', html)
                if m:
                    sub = _decode(_http_get(ZOL_BASE + m.group(1)))
                    pairs = _parse_price_subpage(sub)
            if not pairs:
                # 最后兜底：详情页参考报价
                ref = _reference_price(html)
                if ref:
                    pairs = [("ZOL参考报价", ref)]
            if not pairs:
                # 列表页可能无商家价，继续尝试下一个候选
                continue
            platform, price = pairs[0]
            return {
                "name": name,
                "cur": price,
                "source": platform,
                "url": ZOL_BASE + path,
                "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            }
        except Exception:
            # 单个型号抓失败是常态（限流/页面改版），首次留堆栈、后续不重复刷日志
            log_once("fetch_live:one:%s" % name, "型号实时价抓取失败：%s" % name, exc_info=True)
            continue
    return None


def fetch_live_prices(targets=None, progress=None, stop=None):
    """
    并发抓取全部目标型号实时价。
    targets: 可选覆盖（默认 TARGETS）
    progress: 可选回调 func(done, total, name)
    stop: 可选 threading.Event，置位后停止派发新任务
    返回: {"items": {name: {...}}, "ok": int, "total": int, "ended_at": str}
    """
    tgt = targets if targets is not None else TARGETS
    names = list(tgt.keys())
    results = {}
    lock = threading.Lock()
    done = [0]

    def worker(offset):
        for i in range(offset, len(names), 2):  # 并发2，步长2
            if stop is not None and stop.is_set():
                break
            name = names[i]
            detail, lp, kw = tgt[name]
            try:
                r = _fetch_one(name, detail, lp, kw)
                if r:
                    with lock:
                        results[name] = r
            except Exception:
                # 线程里逃出来的异常会直接终止该 worker，必须留痕
                log_once("fetch_live:worker:%s" % name,
                         "行情抓取线程异常，型号 %s 记为未取到" % name, exc_info=True)
            with lock:
                done[0] += 1
            if progress:
                try:
                    progress(done[0], len(names), name)
                except Exception:
                    LOG.debug("行情进度回调失败（界面已关闭？）", exc_info=True)

    ts = [threading.Thread(target=worker, args=(0,)), threading.Thread(target=worker, args=(1,))]
    for t in ts:
        t.start()
    for t in ts:
        t.join()

    return {"items": results, "ok": len(results), "total": len(names),
            "ended_at": datetime.now().strftime("%Y-%m-%d %H:%M")}


if __name__ == "__main__":
    # 本地自测：完整跑一遍
    def prog(d, t, n):
        print(f"[{d}/{t}] {n}", flush=True)

    st = time.time()
    res = fetch_live_prices(progress=prog)
    print(f"\n===== 抓取完成: {res['ok']}/{res['total']}  耗时 {time.time()-st:.0f}s =====", flush=True)
    for name in res["items"]:
        it = res["items"][name]
        print(f"  {name:28s} ¥{it['cur']:,}  {it['source']}  @ {it['fetched_at']}", flush=True)
