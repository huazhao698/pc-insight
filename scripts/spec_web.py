# -*- coding: utf-8 -*-
"""外设规格联网补全（单文件、纯标准库、可打包）。

口径（真实性约束）：
  1. 只从联网返回的原文里提取规格，不做任何推算或编造；提取不到就如实回「未找到」；
  2. 每条字段都带证据原文、来源链接与站点，可回查；界面上由用户确认后才回填；
  3. 型号里的字母数字片段（如 EL125 / JQ27F210 / GM850W）必须出现在证据里，否则丢弃；
     只在原文里找带明确单位/关键词的写法（如「260W 解热」「额定 850W」「210Hz」）；
  4. 多个不同站点给出同一个值才标「高置信」，单一来源标「中」；冲突值全部列出由用户选；
  5. 结果按 (部件, 型号) 缓存 7 天，避免重复联网；用户可强制刷新。
"""
import gzip
import io
import json
import os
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

SEARCH_360 = "https://www.so.com/s?q=%s"
UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/126.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9",
}
TIMEOUT = 12
GAP = 0.8
CACHE_TTL_DAYS = 7
CACHE_FILE = "spec_cache.json"

_last = [0.0]
_lock = threading.Lock()

# 部件 -> ZOL 分类键（与 price_live.CAT_PATH 对应）
_ZOL_CAT = {"电源": "psu", "散热器": "cooler", "机箱": "case", "显示器": "lcd"}

# 每类部件的检索词：只写规格维度词，不写具体数值（避免「引导式提问」把答案塞进查询里）
_QUERIES = {
    "散热器": ["{name} 解热", "{name} 高度 热管"],
    "电源": ["{name} 额定功率 金牌 全模组", "{name} 电源 参数"],
    "机箱": ["{name} 散热器限高 显卡限长", "{name} 机箱 参数"],
    "显示器": ["{name} 参数 分辨率 刷新率", "{name} 显示器 参数"],
}

_GENERIC = {"ATX", "MATX", "ITX", "WIFI", "WLAN", "USB", "HDMI", "DP", "RGB", "ARGB",
            "CPU", "GPU", "SSD", "HDD", "DDR", "DDR4", "DDR5", "PCI", "PCIe", "GOLD",
            "NVME", "SATA", "M2"}
_UNIT_ONLY = re.compile(r"^\d+(?:\.\d+)?(?:w|kw|g|gb|t|tb|mb|hz|khz|mm|cm|inch|in|k|p|fps|x)$", re.I)


def model_tokens(name):
    """型号里的字母数字片段（含数字、长度 ≥3），用于核对搜索结果是不是同一款。

    纯容量/功率（如 850W、1TB）不算型号：没有品牌与具体型号编号时无法核对是否同款。
    """
    parts = [p.lower() for p in re.findall(r"[0-9a-zA-Z]+", str(name or ""))]
    cand = [p for p in parts if len(p) >= 3 and re.search(r"\d", p)
            and p.upper() not in _GENERIC and not _UNIT_ONLY.match(p)]
    if not cand:
        cand = [p for p in parts if len(p) >= 4 and p.upper() not in _GENERIC
                and not _UNIT_ONLY.match(p)]
    out = []
    for p in sorted(set(cand), key=len, reverse=True):
        if not any(p in q for q in out):
            out.append(p)
    return out[:2]
def _data_dir():
    d = os.environ.get("PCINSIGHT_DATA_DIR")
    if not d:
        d = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "pc_config_helper")
    return d


def _throttle(gap=GAP):
    with _lock:
        wait = gap - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()


def _get(url, timeout=TIMEOUT):
    _throttle()
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            data = gzip.GzipFile(fileobj=io.BytesIO(data)).read()
        return data


def _dec(data):
    raw = data if isinstance(data, (bytes, bytearray)) else str(data).encode("utf-8", "ignore")
    for enc in ("utf-8", "gbk"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", "ignore")


def _strip_html(html):
    s = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html or "", flags=re.S | re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = (s.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<")
          .replace("&gt;", ">").replace("&quot;", '"').replace("&#39;", "'"))
    s = re.sub(r"&#\d+;", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _norm(s):
    return re.sub(r"\s+", "", str(s or "")).lower()


def _token_in(toks, text):
    n = _norm(text)
    return [t for t in toks if t in n]


def _token_windows(toks, text, radius=120, limit=16):
    """在长文本（整页搜索结果）里只截取型号编号前后的小窗口，避免把别款型号的参数张冠李戴。"""
    spans = []
    for tok in toks:
        pat = re.compile(r"\s*".join(re.escape(ch) for ch in tok), re.I)
        for m in pat.finditer(text):
            spans.append((max(0, m.start() - radius), min(len(text), m.end() + radius)))
    spans.sort()
    merged = []
    for s, e in spans:
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return [text[s:e] for s, e in merged[:limit]]


_ADJ = {"黑色", "白色", "黑", "白", "银色", "灰色", "粉色", "蓝色", "红色", "绿色",
        "版", "电竞", "双塔", "风冷", "水冷", "ARGB", "RGB", "静音"}


def name_variants(name, toks):
    """检索用名：去掉「黑色/白色/ARGB」等修饰，保留品牌 + 型号编号，减少搜索噪声。"""
    name = str(name or "").strip()
    out = [name]
    if not toks:
        return out
    m = re.search(re.escape(toks[0]), name, re.I)
    if not m:
        return out
    prefix = name[: m.start()].strip()
    token_txt = m.group(0)
    words = [w for w in re.split(r"\s+", prefix)
             if w and w.upper() not in {a.upper() for a in _ADJ}]
    brand = words[0] if words else ""
    short = (brand + " " + token_txt).strip()
    if short and _norm(short) != _norm(name):
        out.append(short)
    return out


def _around(text, raw, width=70):
    i = text.find(raw) if raw else -1
    if i < 0:
        return text[: width * 2]
    return text[max(0, i - width): i + len(raw) + width]


# ------------------------------------------------------------------ 联网检索
_BLOCK_UNTIL = {}
_BOT_MARK = ("访问异常", "安全验证", "验证码", "人机验证", "访问受限", "请输入验证码")
ENGINES = (
    ("baidu_m", "百度", "https://m.baidu.com/s?word=%s", "m.baidu.com"),
    ("sogou_m", "搜狗", "https://m.sogou.com/web/searchList.jsp?keyword=%s", "m.sogou.com"),
    ("toutiao", "头条", "https://so.toutiao.com/search?keyword=%s", "so.toutiao.com"),
)


def _blocked(name):
    return time.time() < _BLOCK_UNTIL.get(name, 0.0)


def _set_block(name, seconds=600):
    _BLOCK_UNTIL[name] = time.time() + seconds


def _bot_page(html):
    """整页很短又命中反爬关键词才判为被拦截（正常结果页里偶尔出现「验证码」不算）。"""
    return len(html) < 8000 and any(k in html for k in _BOT_MARK)


def search_360(query, limit=8):
    """360 搜索 → [{title, snippet, url, site, query}]；只做结果页解析，不猜内容。"""
    if _blocked("360"):
        return []
    url = SEARCH_360 % urllib.parse.quote(str(query))
    try:
        html = _dec(_get(url))
    except Exception:
        log_once("spec_web:search", "360 搜索请求失败，本次无结果", exc_info=True)
        return []
    if _bot_page(html):
        _set_block("360")
        return []
    out = []
    for m in re.finditer(r'<li class="res-list[^"]*".*?</li>', html, re.S):
        chunk = m.group(0)
        tm = re.search(r"<h3[^>]*>(.*?)</h3>", chunk, re.S)
        if not tm:
            continue
        title = _strip_html(tm.group(1))
        hm = re.search(r'href="([^"]+)"', tm.group(1)) or re.search(r'href="([^"]+)"', chunk)
        link = hm.group(1) if hm else ""
        if link.startswith("//"):
            link = "https:" + link
        text = _strip_html(chunk)
        if not title or "skeleton" in text.lower() or len(text) < 24:
            continue
        sites = re.findall(r'(?:[a-z0-9-]+\.)+(?:com\.cn|com|cn|net|org)', text)
        site = sites[-1] if sites else ""
        out.append({"title": title[:160], "snippet": text[:600], "url": link,
                    "site": site, "query": str(query)})
        if len(out) >= limit:
            break
    return out


def engine_page(key, query):
    """备用搜索引擎整页文本（360 被限流时接管）；返回一条 doc 或 None。"""
    for k, label, tpl, host in ENGINES:
        if k != key:
            continue
        if _blocked(key):
            return None
        url = tpl % urllib.parse.quote(str(query))
        try:
            html = _dec(_get(url))
        except Exception:
            log_once("spec_web:engine:%s" % key, "备用搜索引擎请求失败", exc_info=True)
            return None
        if _bot_page(html):
            _set_block(key)
            return None
        text = _strip_html(html)
        if len(text) < 80:
            return None
        return {"title": "%s搜索：%s" % (label, query), "snippet": text[:80000],
                "url": url, "site": host, "query": str(query)}
    return None


def zol_page(name, part):
    """ZOL 详情页参数区（能定位到同款才返回），作为直连权威来源。"""
    cat = _ZOL_CAT.get(part)
    if not cat:
        return None
    try:
        import price_live
        url = price_live.resolve_url(name, cat)
        if not url:
            return None
        html = _dec(_get(url))
        text = _strip_html(html)
        if not text:
            return None
        return {"title": name, "snippet": text[:4000], "url": url,
                "site": "detail.zol.com.cn", "query": "ZOL 参数页", "full": text}
    except Exception:
        log_once("spec_web:zol", "ZOL 详情页读取失败，跳过该来源", exc_info=True)
        return None


# ------------------------------------------------------------------ 规格提取
def _first(text, patterns, valfn):
    for pat in patterns:
        for m in re.finditer(pat, text, re.I):
            try:
                v = valfn(m)
            except Exception:
                continue
            if v is not None:
                return v, m.group(0)
    return None, ""


def _int_in(lo, hi):
    def fn(m):
        v = int(m.group(1))
        return v if lo <= v <= hi else None
    return fn


def _extract_cooler(text):
    out = {}
    v, raw = _first(text, [
        r"(\d{2,3})\s*W\s*(?:的)?\s*(?:解热|散热能力|压制能力|TDP)",
        r"(?:解热|TDP|散热功耗|解热功耗|解热能力|解热功率)[^0-9]{0,10}(\d{2,3})\s*W",
    ], _int_in(40, 600))
    if v is not None:
        out["tdp"] = (v, raw, "%dW 解热" % v)
    v, raw = _first(text, [
        r"(?:塔体|散热器)?高度\s*(?:为|约|[:：])?\s*(\d{2,3})\s*mm",
        r"(?:塔体|散热器)高\s*(\d{2,3})\s*mm",
    ], _int_in(80, 220))
    if v is not None:
        out["height"] = (v, raw, "高%dmm" % v)
    v, raw = _first(text, [r"(\d)\s*(?:根)?\s*(?:逆重力|镀镍)?\s*(?:6mm)?\s*热管"], _int_in(2, 8))
    if v is not None:
        out["heatpipes"] = (v, raw, "%d热管" % v)
    m = re.search(r"(双塔|单塔)", text)
    if m:
        out["tower"] = (m.group(1), m.group(0), m.group(1))
    return out


def _extract_psu(text):
    out = {}
    v, raw = _first(text, [
        r"额定(?:功率|输出)?\s*(?:为|[:：])?\s*(\d{3,4})\s*W",
        r"(\d{3,4})\s*W\s*(?:金牌|白金牌|铜牌|银牌|白牌|钛金|全模组|半模组|非模组|ATX)",
    ], _int_in(150, 2500))
    if v is not None:
        out["watt"] = (v, raw, "额定 %dW" % v)
    for w in ("钛金", "白金牌", "金牌", "银牌", "铜牌", "白牌"):
        m = re.search(w, text)
        if m:
            if w == "金牌" and m.start() > 0 and text[max(0, m.start() - 1): m.start()] == "白":
                continue
            out["cert"] = (w, m.group(0), w)
            break
    for w in ("全模组", "半模组", "非模组"):
        m = re.search(w, text)
        if m:
            out["modular"] = (w, m.group(0), w)
            break
    m = re.search(r"ATX\s*(3\.\d)", text, re.I)
    if m:
        s = "ATX%s" % m.group(1)
        out["atx"] = (s, m.group(0), s)
    return out


def _extract_case(text):
    out = {}
    v, raw = _first(text, [
        r"(?:CPU)?(?:散热器?)?限高\s*(?:为|[:：])?\s*(\d{2,3})\s*mm",
    ], _int_in(60, 220))
    if v is not None:
        out["cooler_mm"] = (v, raw, "限高%dmm" % v)
    v, raw = _first(text, [
        r"(?:显卡)?限长\s*(?:为|[:：])?\s*(\d{3,4})\s*mm",
    ], _int_in(150, 500))
    if v is not None:
        out["gpu_mm"] = (v, raw, "限长%dmm" % v)
    else:
        v, raw = _first(text, [r"(?:显卡)?限长\s*(?:为|[:：])?\s*(\d{1,2}(?:\.\d)?)\s*cm"],
                        lambda m: int(round(float(m.group(1)) * 10)) if 15 <= float(m.group(1)) <= 50 else None)
        if v is not None:
            out["gpu_mm"] = (v, raw, "限长%dmm" % v)
    for f in ("E-ATX", "M-ATX", "MATX", "ITX", "ATX"):
        m = re.search(re.escape(f), text, re.I)
        if m:
            out["form"] = (f.upper(), m.group(0), f.upper())
            break
    return out


def _extract_monitor(text):
    out = {}
    v, raw = _first(text, [r"(\d{2}(?:\.\d)?)\s*(?:英寸|寸)"],
                    lambda m: round(float(m.group(1)), 1) if 13 <= float(m.group(1)) <= 49 else None)
    if v is not None:
        out["size"] = (v, raw, "%g英寸" % v)
    got = False
    for m in re.finditer(r"(\d{3,4})\s*[×xX*]\s*(\d{3,4})", text):
        w, h = int(m.group(1)), int(m.group(2))
        if 1024 <= w <= 7680 and 600 <= h <= 4320:
            v = "%d×%d" % (w, h)
            out["resolution"] = (v, m.group(0), v)
            got = True
            break
    if not got:
        m = re.search(r"\b(4K|2K)\b", text, re.I)
        if m:
            v = m.group(1).upper()
            out["res_class"] = (v, m.group(0), v)
    v, raw = _first(text, [r"(\d{2,3})\s*Hz"], _int_in(30, 540))
    if v is not None:
        out["hz"] = (v, raw, "%dHz" % v)
    for pat, label in ((r"Fast[\s\-]*IPS", "Fast IPS"), (r"OLED", "OLED"), (r"Mini-?LED", "MiniLED"),
                       (r"IPS", "IPS"), (r"\bVA\b", "VA"), (r"\bTN\b", "TN")):
        m = re.search(pat, text, re.I)
        if m:
            out["panel"] = (label, m.group(0), label)
            break
    return out


_EXTRACTORS = {
    "散热器": _extract_cooler,
    "电源": _extract_psu,
    "机箱": _extract_case,
    "显示器": _extract_monitor,
}


def extract_fields(part, text):
    """从一段原文里提取该部件能识别的规格：{key: (value, raw, display)}"""
    fn = _EXTRACTORS.get(part)
    if not fn:
        return {}
    return fn(text or "")


def _build_spec(part, chosen):
    """chosen: {key: display} → 规格字符串（与 periph_eval 的识别口径一致）"""
    order = {
        "散热器": ["tdp", "tower", "heatpipes", "height"],
        "电源": ["watt", "cert", "modular", "atx"],
        "机箱": ["cooler_mm", "gpu_mm", "form"],
        "显示器": ["size", "resolution", "res_class", "hz", "panel"],
    }.get(part, [])
    parts = [chosen[k] for k in order if chosen.get(k)]
    return " · ".join(parts)


# ------------------------------------------------------------------ 缓存
def _cache_path():
    return os.path.join(_data_dir(), CACHE_FILE)


def _cache_read():
    try:
        with open(_cache_path(), "r", encoding="utf-8-sig") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _cache_write(d):
    try:
        os.makedirs(_data_dir(), exist_ok=True)
        p = _cache_path()
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, p)
    except Exception:
        LOG.debug("规格缓存写入失败", exc_info=True)


def _cache_get(key):
    d = _cache_read()
    hit = d.get(key)
    if not isinstance(hit, dict):
        return None
    try:
        t = datetime.strptime(str(hit.get("at") or "")[:19], "%Y-%m-%d %H:%M:%S")
        if (datetime.now() - t).total_seconds() > CACHE_TTL_DAYS * 86400:
            return None
    except Exception:
        return None
    return hit


def _cache_put(key, val):
    d = _cache_read()
    d[key] = val
    # 控制体积：最多留 200 条
    if len(d) > 200:
        for k in sorted(d, key=lambda k: str(d[k].get("at") or ""))[: len(d) - 200]:
            d.pop(k, None)
    _cache_write(d)


# ------------------------------------------------------------------ 主入口
def lookup(name, part="", force=False):
    """联网补全某条外设的规格。

    返回：
      {ok, found, part, model, spec, fields: {key: {display, confidence, count, evidence, alternatives}},
       sources: [{title, url, site}], message, cached}
    找不到就 found=False，spec 为空，不生成任何猜测值。
    """
    name = str(name or "").strip()
    part = str(part or "").strip()
    if not part or part not in _EXTRACTORS:
        return {"ok": True, "found": False, "part": part, "model": name, "spec": "",
                "fields": {}, "sources": [], "cached": False,
                "message": "该类部件暂不支持联网补全规格（支持：散热器 / 电源 / 机箱 / 显示器）"}
    if not name:
        return {"ok": False, "found": False, "part": part, "model": name, "spec": "",
                "fields": {}, "sources": [], "cached": False, "message": "型号为空"}
    toks = model_tokens(name)
    if not toks:
        return {"ok": True, "found": False, "part": part, "model": name, "spec": "",
                "fields": {}, "sources": [], "cached": False,
                "message": "型号里没有可核对的字母数字编号（如 EL125 / JQ27F210），无法确认搜到的是不是同款"}
    key = "%s|%s" % (part, _norm(name))
    if not force:
        hit = _cache_get(key)
        if hit and isinstance(hit.get("result"), dict):
            res = dict(hit["result"])
            res["cached"] = True
            return res

    docs = []
    z = zol_page(name, part)
    if z and _token_in(toks, z.get("full") or z.get("snippet") or ""):
        docs.append(z)
    qname = name_variants(name, toks)[-1]
    for q in _QUERIES.get(part, []):
        qq = q.replace("{name}", qname)
        hits = search_360(qq)
        for r in hits:
            if _token_in(toks, r.get("title", "") + " " + r.get("snippet", "")):
                docs.append(r)
        if not hits:
            # 360 被限流/无结果时由备用搜索引擎接管（整页文本，按型号窗口取规格）
            for k in ("baidu_m", "sogou_m"):
                page = engine_page(k, qq)
                if page and _token_in(toks, page.get("snippet", "")):
                    docs.append(page)
    # 去重（同 URL 只留一次）
    uniq, seen = [], set()
    for d in docs:
        u = d.get("url") or ""
        k = u or (d.get("site", "") + "|" + d.get("snippet", "")[:80])
        if k in seen:
            continue
        seen.add(k)
        uniq.append(d)
    docs = uniq

    # 聚合每个字段的候选值（长页面只取型号编号附近窗口，短摘要整条用）
    agg = {}
    for d in docs:
        text = d.get("full") or d.get("snippet") or ""
        if len(text) > 600:
            chunks = _token_windows(toks, text)
        else:
            chunks = [text] if _token_in(toks, text) else []
        for chunk in chunks:
            vals = extract_fields(part, chunk)
            for fk, (v, raw, disp) in vals.items():
                bucket = agg.setdefault(fk, {})
                ent = bucket.setdefault(v, {"value": v, "display": disp, "urls": [], "sites": [],
                                            "evidence": []})
                u = d.get("url") or ""
                if u and u not in ent["urls"]:
                    ent["urls"].append(u)
                site = d.get("site") or ""
                if site and site not in ent["sites"]:
                    ent["sites"].append(site)
                if len(ent["evidence"]) < 3:
                    ent["evidence"].append({"text": _around(chunk, raw)[:260], "url": u,
                                            "site": site, "title": d.get("title", "")[:80]})

    fields = {}
    chosen = {}
    for fk, bucket in agg.items():
        ranked = sorted(bucket.values(), key=lambda e: (-len(e["urls"]), -len(e["sites"])))
        top = ranked[0]
        sites = top["sites"] or [e for e in [top.get("site")] if e]
        conf = "high" if len(set(sites)) >= 2 else "medium"
        fields[fk] = {
            "display": top["display"],
            "confidence": conf,
            "count": len(top["urls"]),
            "evidence": top["evidence"],
            "alternatives": [{"value": e["value"], "display": e["display"],
                              "count": len(e["urls"])} for e in ranked[1:4]],
        }
        chosen[fk] = top["display"]

    spec = _build_spec(part, chosen)
    sources = []
    for d in docs[:8]:
        sources.append({"title": d.get("title", ""), "url": d.get("url", ""),
                        "site": d.get("site", "")})
    if spec:
        msg = "联网找到 %d 项规格（来自 %d 条结果）" % (len(fields), len(docs))
    elif docs:
        msg = "联网搜到 %d 条相关结果，但原文里没有可核对的规格参数；保持未评级，不猜测" % len(docs)
    else:
        msg = "联网没有搜到与「%s」匹配的同款结果（型号核对未通过）；保持未评级，不猜测" % name
    res = {"ok": True, "found": bool(spec), "part": part, "model": name, "spec": spec,
           "fields": fields, "sources": sources, "cached": False, "message": msg,
           "checked_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
    if docs:
        try:
            _cache_put(key, {"at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "result": res})
        except Exception:
            pass
    return res


def _has_num(flat, num):
    """数字是否作为独立数值出现过（避免 6 被 260 里的 6 误判为已有）。"""
    return bool(re.search(r"(?<!\d)%s(?!\d)" % re.escape(num), flat))


def merge_spec(old, new):
    """把联网查到的规格并入用户已有规格：已有同项不重复写，只补缺项。"""
    old = str(old or "").strip()
    out = old
    flat_old = _norm(old)
    for seg in [s.strip() for s in re.split(r"[·;；]", str(new or "")) if s.strip()]:
        k = _norm(seg)
        if not k or k in flat_old:
            continue
        # 旧规格已写「2K/4K」时，新查到的同口径分辨率不重复追加
        if "2k" in flat_old and k in ("2560×1440", "2560*1440", "2560x1440"):
            continue
        if "4k" in flat_old and k in ("3840×2160", "3840*2160", "3840x2160"):
            continue
        nums = re.findall(r"\d+(?:\.\d+)?", k)
        words = [w for w in re.findall(r"[\u4e00-\u9fff]{2,}|[a-z]{2,}", k)
                 if w not in ("额定", "最大", "功率")]
        dup = False
        if nums and all(_has_num(flat_old, n) for n in nums) and all(w in flat_old for w in words):
            dup = True
        elif words and all(w in flat_old for w in words) and not nums:
            dup = True
        if dup:
            continue
        out = (out + " · " + seg) if out else seg
        flat_old = _norm(out)
    return out[:120]
