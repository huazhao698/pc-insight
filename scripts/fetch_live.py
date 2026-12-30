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
import html as html_mod
import io
import re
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
    "RTX 4070 12G": ("/vga/index1406873.shtml", "/vga/", "4070 12G"),
    "RX 9070 16G": ("", "/vga/s11097/", "超合金PRO"),
    "RX 9070 XT 16G": ("/vga/index2141540.shtml", "/vga/s11098/", "超合金PRO"),
    "i5-14400F 散片": ("/cpu/index1972499.shtml", "/cpu/", "14400F"),
    "i5-14600KF 盒装": ("/cpu/index1995278.shtml", "/cpu/", "14600KF"),
    "i7-14700KF 盒装": ("", "/cpu/", "14700KF"),
    "AMD 7500F 盒装": ("/cpu/index1796349.shtml", "/cpu/", "7500F"),
    "AMD 9800X3D 盒装": ("", "/cpu/", "9800X3D"),
    # 1403967 是金百达银爵 16GB(2×8GB) DDR4 3200 套条，不是单条 16G：
    # 之前挂在这里会把套条价写到「DDR4 16G 单条」上（串仓），故不再给单条挂详情页。
    "DDR5 16G x2 (32G) 套条": ("/memory/index1440043.shtml", "/memory/", "银爵 32GB"),
    # SSD 列表页持续限流，暂回退内置行情（报告会标注"实时源暂缺"）

    # ---- v2.6.15 扩容：以下详情页均于 2026-12-24 逐页核对过 SKU 标题 ----
    "RTX 5090 32G": ("/vga/index2118113.shtml", "", ""),
    "RTX 5080 16G": ("/vga/index2118117.shtml", "", ""),
    "Arc B580 12G": ("/vga/index2116592.shtml", "", ""),
    "i5-12400F 盒装": ("/cpu/index1338644.shtml", "", ""),
    "i5-13400F 盒装": ("/cpu/index1440555.shtml", "", ""),
    "i7-13700KF 盒装": ("/cpu/index1429329.shtml", "", ""),
    "AMD 7800X3D 盒装": ("/cpu/index1440585.shtml", "", ""),
    "AMD 9700X 盒装": ("/cpu/index2018966.shtml", "", ""),
    "Ultra 9 285K 盒装": ("/cpu/index2110066.shtml", "", ""),
    "Ultra 5 250K Plus 盒装": ("/cpu/index2162061.shtml", "", ""),
    "DDR4 3200 16G (8G×2) 套条": ("/memory/index1403967.shtml", "", ""),
    "DDR5 6400 16G x2 (32G) 套条": ("/memory/index1447494.shtml", "", ""),
    "航嘉 WD650K 650W 金牌": ("/power/index1319776.shtml", "", ""),
    "利民 TG650 650W 金牌": ("/power/index1913301.shtml", "", ""),
    "海韵 FOCUS GX-750 750W 金牌": ("/power/index1379618.shtml", "", ""),
    "微星 MPG A850GS 850W 金牌": ("/power/index2124581.shtml", "", ""),
    "利民 TG850 850W 金牌": ("/power/index1913264.shtml", "", ""),
}

# 行情库后续扩容的条目自动登记为刷新目标：有 live_url 就用详情页路径（后台按该页刷新），
# 不再需要手工逐条维护；仅从内置 prices.json 读取，不触碰用户数据。
def _sync_targets_from_prices():
    import json
    import os
    try:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "data", "prices.json"), "r", encoding="utf-8-sig") as f:
            doc = json.load(f)
        for cat in doc.get("categories") or []:
            for it in cat.get("items") or []:
                name = str(it.get("name") or "")
                url = str(it.get("live_url") or "")
                if not name or name in TARGETS or not url:
                    continue
                marker = "detail.zol.com.cn"
                if marker not in url:
                    continue
                path = "/" + url.split(marker, 1)[1].lstrip("/")
                TARGETS[name] = (path, "", "")
    except Exception:
        LOG.debug("自动登记刷新目标失败", exc_info=True)


_sync_targets_from_prices()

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
    for m in re.finditer(r'href="(/(?:vga|cpu|memory|ssd|power)/index\d+\.shtml)"[^>]*title="([^"]{2,80})"', html):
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


RETAIL_PLATFORMS = ("京东", "天猫", "淘宝", "苏宁", "拼多多")


def _page_text(html):
    """去标签、解实体、压空白，得到可正则的正文。"""
    s = re.sub(r"<script.*?</script>", " ", html, flags=re.S)
    s = re.sub(r"<style.*?</style>", " ", s, flags=re.S)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html_mod.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def extract_quotes(html):
    """从详情页正文取三档报价（纯函数，可离线测试）。

    - ref：页面「参考报价」，ZOL 编辑维护的媒体参考价
    - dealer：[最低, 最高, 家数]，「商家报价」区间的经销商挂单
    - retail：[[平台, 价], ...]，页面「在售电商」列出的电商在售挂价

    三者是三种不同口径：经销商区间常低于零售（批量/无货挂单），不能当市价。
    """
    txt = _page_text(html)
    out = {"ref": None, "dealer": None, "retail": []}
    m = re.search(r"参考报价：\s*[￥¥]?\s*([\d,]+)", txt)
    if m:
        out["ref"] = int(m.group(1).replace(",", ""))
    m = re.search(r"商家报价：\s*[￥¥]?\s*([\d,]+)\s*(?:-\s*([\d,]+))?\s*（共\s*(\d+)\s*家", txt)
    if m:
        lo = int(m.group(1).replace(",", ""))
        hi = int((m.group(2) or m.group(1)).replace(",", ""))
        out["dealer"] = [lo, hi, int(m.group(3))]
    m = re.search(r"在售电商：(.{0,200})", txt)
    if m:
        for plat, val in re.findall(r"(京东|天猫|淘宝|苏宁|拼多多)\s*[￥¥]\s*([\d,]+)", m.group(1)):
            p = int(val.replace(",", ""))
            if 50 <= p <= 200000:
                out["retail"].append([plat, p])
    return out


def pick_price(quotes, pairs=()):
    """按来源优先级定价，返回 (cur, basis, source) 或 None。

    1) 电商在售挂价（京东/天猫/淘宝/苏宁/拼多多）——用户实际能下单的价
    2) ZOL 参考报价——页面头部的媒体参考价
    3) 两者都没有 → None，调用方保留内置基线

    经销商挂单（如「鼎好装机总店」）不进 cur：那是最低渠道挂单价，
    常为批量价或无货挂单，比零售低一截，当市价会系统性低估（本模块原缺陷）。
    """
    retail = [list(x) for x in (quotes.get("retail") or [])]
    for plat, price in pairs or ():
        if any(k in plat for k in RETAIL_PLATFORMS):
            retail.append([plat, price])
    if retail:
        plat, price = min(retail, key=lambda x: x[1])
        return price, "电商挂价", plat
    if quotes.get("ref"):
        return quotes["ref"], "ZOL参考报价", "ZOL参考报价"
    return None


def _fetch_one(name, detail_path, list_path, keyword):
    """返回 dict 或 None。

    取价优先级：电商在售挂价 → ZOL 参考报价。经销商最低价不再当市价，
    没有前两者时返回 None（调用方保留内置基线），不拿渠道挂单冒充零售价。
    """
    paths = []
    if detail_path:
        paths.append(detail_path)
    elif list_path:
        try:
            p = _list_detail_urls(list_path, keyword)
            if p:
                paths.append(p)
        except Exception:
            log_once("fetch_live:list:%s" % list_path,
                     "系列列表页解析失败，改用列表页直抓：%s" % list_path, exc_info=True)
        paths.append(list_path)
    for path in paths:
        try:
            html = _decode(_http_get(ZOL_BASE + path))
            quotes = extract_quotes(html)
            pairs = _parse_merchant_prices(html)   # 旧版内联商家价
            if not pairs:
                m = re.search(r'id="_j_local_price"[^>]*data-url="([^"]+)"', html) \
                    or re.search(r'data-url="([^"]*?price\.shtml)"', html)
                if m:
                    sub = _decode(_http_get(ZOL_BASE + m.group(1)))
                    pairs = _parse_price_subpage(sub)

            dealer_prices = [p for plat, p in pairs
                             if not any(k in plat for k in RETAIL_PLATFORMS)]
            picked = pick_price(quotes, pairs)
            if not picked:
                # 只有经销商挂单：不作为市价，交给内置基线
                continue
            cur, basis, src = picked

            dealer = quotes["dealer"]
            if not dealer and dealer_prices:
                dealer = [min(dealer_prices), max(dealer_prices), len(dealer_prices)]
            return {
                "name": name,
                "cur": cur,
                "source": src,
                "url": ZOL_BASE + path,
                "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "price_basis": basis,
                "zol_ref": quotes["ref"],
                "dealer": dealer,
            }
        except Exception:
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
