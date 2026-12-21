# -*- coding: utf-8 -*-
"""淘宝 / 京东 实时零售价抓取（登录态下用真实浏览器渲染，再读 DOM）。

为什么不用 urllib 直接请求
------------------------
实测（2026-12-21）：
- `s.taobao.com/search?q=...` 服务端只回骨架屏 + 前端 JS，商品数据由登录后的
  签名接口带出，纯 HTML 抓不到一条价格；
- `search.jd.com/Search` 未登录直接 302 到 `cfe.m.jd.com/.../risk_handler` 验证页。
所以这里把「渲染」交给已登录的 Edge（见 `session_login.py`），本模块只负责：
发搜索词 → 等商品节点出现 → 让页面内的 JS 把「标题 / 价格文本 / 店铺 / 链接」
摊平回传 → Python 侧做严格型号匹配与选价。

口径
----
- 抓到的是**用户账号可见的在售挂价**，属于「电商实时价」，是现价最高优先级；
- 同一型号在两站都有价时取较低的一侧（同口径、都是能下单的价，取低的才代表
  用户实际可买到的市价），两站都记进 `shop` 字段备查；
- 匹配宁严勿宽：型号数字、Ti/Super 后缀、容量、DDR 代次、单条/套条任一项不符
  就不要这条，避免拿 5070 Ti 的价冒充 5070。

节流与自保
----------
单线程、逐条、每条之间随机停 6–10 秒；一旦识别出验证页/登录墙立即停止该站，
已抓到的保留但不覆盖其他站；全程只读，不下单、不加购、不评价、不聊天。
"""
import random
import re
import time
import urllib.parse
from datetime import datetime

try:
    from core.contract import get_logger
except Exception:
    import logging

    def get_logger():
        return logging.getLogger("pc_config_helper")

LOG = get_logger()

# 与 data/prices.json 的 item.name 严格一致，否则合并时对不上
SHOP_QUERY = {
    "RTX 5060 8G": "RTX 5060 8G 显卡",
    "RTX 5060 Ti 8G": "RTX 5060 Ti 8G 显卡",
    "RTX 5060 Ti 16G": "RTX 5060 Ti 16G 显卡",
    "RTX 5070 12G": "RTX 5070 12G 显卡",
    "RTX 5070 Ti 16G": "RTX 5070 Ti 16G 显卡",
    "RX 9070 16G": "RX 9070 16G 显卡",
    "RX 9070 XT 16G": "RX 9070 XT 16G 显卡",
    "i5-14400F 散片": "i5 14400F 散片",
    "i5-14600KF 盒装": "i5 14600KF",
    "i7-14700KF 盒装": "i7 14700KF",
    "AMD 7500F 盒装": "7500F 处理器",
    "AMD 9800X3D 盒装": "9800X3D 处理器",
    "DDR4 16G 单条": "DDR4 16G 台式机内存",
    "DDR5 16G x2 (32G) 套条": "DDR5 32G 套条 台式机内存",
}

SEARCH_URL = {
    "taobao": "https://s.taobao.com/search?q={q}",
    "jd": "https://search.jd.com/Search?keyword={q}&enc=utf-8",
}

# 等「商品节点出现」的判据：京东用列表项，淘宝/天猫用商品详情链接
READY_EXPR = {
    "jd": "document.querySelectorAll('li.gl-item').length >= 3",
    "taobao": ("document.querySelectorAll('a[href*=\"item.taobao.com\"],"
               "a[href*=\"detail.tmall.com\"]').length >= 3"),
}

BLOCK_WORDS = ("京东验证", "risk_handler", "安全验证", "滑动验证", "验证码",
               "访问受限", "当前人数过多", "请登录", "亲，请登录")

# 页面内提取：结构化选择器优先，再用「商品链接锚点 + 就近价格」兜底抗改版
EXTRACT_JS = r"""
(function(){
  var out=[], seen={}, i, j;
  function clean(s){ return (s||'').replace(/\s+/g,' ').trim(); }
  function add(t,p,s,u){
    t=clean(t); p=clean(p);
    if(!t || !p || t.length<4) return;
    var k=t.slice(0,50)+'|'+p;
    if(seen[k]) return; seen[k]=1;
    out.push({t:t, p:p, s:clean(s), u:u||''});
  }
  var li=document.querySelectorAll('li.gl-item');
  for(i=0;i<li.length;i++){
    var a=li[i].querySelector('.p-name a')||li[i].querySelector('a[href*="item.jd.com"]');
    var em=li[i].querySelector('.p-name em');
    var pr=li[i].querySelector('.p-price i')||li[i].querySelector('.p-price strong');
    var sh=li[i].querySelector('.p-shop a')||li[i].querySelector('.p-shop');
    if(em||a) add(em?em.innerText:(a?a.innerText:''), pr?pr.innerText:'',
                  sh?sh.innerText:'', a?a.href:'');
  }
  var links=document.querySelectorAll('a[href*="item.taobao.com"],a[href*="detail.tmall.com"],a[href*="item.jd.com"]');
  for(j=0;j<links.length;j++){
    var lk=links[j], node=lk, price='', txt='', d;
    for(d=0; d<6 && node; d++){
      txt=node.innerText||'';
      var m=txt.match(/[¥￥]\s*([0-9]{2,6}(?:\.[0-9]{1,2})?)/);
      if(m){ price=m[0]; break; }
      node=node.parentElement;
    }
    if(!price) continue;
    var title=lk.getAttribute('title')||'';
    if(title.length<4){ title=(node?node.innerText:'').split('\n')[0]||''; }
    if(title.length<4){ var im=lk.querySelector('img'); title=im?(im.getAttribute('alt')||''):''; }
    var shopEl=node?node.querySelector('[class*="Shop"],[class*="shop"],[class*="nick"]'):null;
    add(title, price, shopEl?shopEl.innerText:'', lk.href);
  }
  return out.slice(0,120);
})()
"""


# --------------------------------------------------------------------------- #
# 纯函数：价格文本、型号匹配、选价（全部离线可测）
# --------------------------------------------------------------------------- #
_PRICE_RE = re.compile(r"([0-9][0-9,]{1,7})(?:\.([0-9]{1,2}))?")


def parse_price_text(txt):
    """从「¥3,999.00」「3999」「￥ 2 499」这类文本取整数价；取不到返回 None。

    只取文本里的第一个数：搜索结果卡片的第一个价就是到手价，
    后面的「月销」「评价数」不参与。少数页面会把千分位写成空格，先并回去。
    """
    if txt is None:
        return None
    s = str(txt).replace("\u00a0", " ").strip()
    s = re.sub(r"(?<=\d)\s+(?=\d)", "", s)
    m = _PRICE_RE.search(s)
    if not m:
        return None
    try:
        return int(m.group(1).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _norm(s):
    return re.sub(r"[\s\-_/·]+", "", str(s or "")).lower()


GPU_BAD = ("二手", "拆机", "矿", "翻新", "水冷", "散热器", "冷头", "整机",
           "笔记本", "准系统", "主板", "电源", "机箱", "支架", "延长线", "转接")
CPU_BAD = ("二手", "拆机", "笔记本", "整机", "主板", "套装", "准系统", "工作站")
RAM_BAD = ("笔记本", "sodimm", "so-dimm", "服务器", "ecc", "台式机内存条套装拆")

# 「一条链接挂多个型号/整套机器」的信号。这类链接卡片上显示的是最低 SKU 的
# 起价——实测 9800X3D 会显示 2,420、DDR4 16G 会显示 110，全是别的 SKU 的价，
# 所以只要命中就整条丢掉，宁可缺价也不能拿错价冒充市价。
COMBO_BAD = ("主机", "整机", "整装", "整台", "搭配", "套餐", "组合", "全套",
             "整包", "板u", "板U", "散件", "装机", "套机", "含显卡", "带显卡")

PRICE_RANGE = {"gpu": (500, 40000), "cpu": (150, 30000), "ram": (80, 12000)}


def family_of(model):
    n = _norm(model)
    if n.startswith("rtx") or n.startswith("rx"):
        return "gpu"
    if n.startswith("ddr"):
        return "ram"
    return "cpu"


def _gpu_parts(model):
    n = _norm(model)
    base = re.search(r"(50\d0|40\d0|90\d0)", n)
    base = base.group(1) if base else ""
    # 容量取最右一处（型号里 "5070ti16g" 只有 16G 一个容量，但 "5060 8G" 归一后
    # 是 "50608g"，正则若贪到 "08g" 就永远匹配不上页面上的 "8G"，故按整数归一
    caps = [str(int(c)) + "g" for c in re.findall(r"(\d{1,2})g", n)
            if 1 <= int(c) <= 48]
    return base, bool(re.search(r"ti", n)), (caps[-1] if caps else "")


def _cpu_key(model):
    # 用带连字符的原串取数字段：i5-14600KF 若先去掉空格再正则，会把 "i5" 的 5
    # 和 "14600" 连成 "51460"，键就错了
    n = str(model or "").replace(" ", "")
    m = re.search(r"\d{4,5}", n)
    if not m:
        return ""
    tail = re.match(r"[a-z]{0,2}\d?[a-z]?", n[m.end():].lower())
    return m.group(0) + (tail.group(0) if tail else "")


def _ram_parts(model):
    n = _norm(model)
    gen = "ddr5" if "ddr5" in n else ("ddr4" if "ddr4" in n else "")
    caps = re.findall(r"(\d{1,2})g", n)
    total = 0
    for c in caps:
        total = max(total, int(c))
    if "x2" in n or "×2" in str(model) or "套条" in n:
        total = max(total, 2 * (int(caps[0]) if caps else 0))
    return gen, total


def title_blocked(family, title):
    t = _norm(title)
    bad = {"gpu": GPU_BAD, "cpu": CPU_BAD, "ram": RAM_BAD}[family]
    if any(_norm(w) in t for w in bad):
        return True
    if any(_norm(w) in t for w in COMBO_BAD):
        return True
    return False


def _gpu_tokens(title):
    """标题里出现的所有显卡型号（base + ti/xt），用于识别「一链多型号」。"""
    t = _norm(title)
    out = set()
    for m in re.finditer(r"(50\d0|40\d0|30\d0|90\d0)(ti|xt)?", t):
        out.add(m.group(1) + (m.group(2) or ""))
    return out


_CPU_SOCKETS = {"1150", "1151", "1155", "1156", "1200", "1700", "1701", "1851",
                "2011", "2066", "4189", "4677", "3647"}


def _cpu_tokens(title):
    t = str(title or "").lower()
    toks = set()
    for m in re.finditer(r"(?<!\d)(\d{4,5})(kf|ks|x3d|k|f|x|g)?(?!\d)", t):
        num = m.group(1)
        if num in _CPU_SOCKETS:      # 1700/1851 是接口，不是型号
            continue
        toks.add(num + (m.group(2) or ""))
    return toks


def _ram_tokens(title):
    t = _norm(title)
    caps = set(str(int(c)) for c in re.findall(r"(\d{1,2})g", t) if 1 <= int(c) <= 64)
    gens = set(g for g in ("ddr3", "ddr4", "ddr5") if g in t)
    return gens, caps


def is_multi_model(model, title):
    """标题同时挂着别的型号 → 卡片价是最低 SKU 起价，不能当这个型号的价。"""
    if re.search(r"\d{3,5}\s*/\s*(?:ti|xt|super|\d{3,5})", str(title or ""), re.IGNORECASE):
        # 「RTX 5070/Ti 12G」「i5 12490F/12600KF」这种斜杠并列就是多 SKU
        return True
    fam = family_of(model)
    if fam == "gpu":
        base, ti, cap = _gpu_parts(model)
        want = base + ("ti" if ti else "")
        toks = _gpu_tokens(title)
        if toks and want not in toks:
            return True
        return len(toks) > 1
    if fam == "cpu":
        key = _cpu_key(model)
        nums = _cpu_tokens(title)
        return bool(nums) and (key not in nums or len(nums) > 1)
    gen, total = _ram_parts(model)
    gens, caps = _ram_tokens(title)
    if gens and len(gens) > 1:
        return True
    if re.search(r"\d{1,2}\s*g\s*[/、]\s*\d{1,2}\s*g",
                 re.sub(r"\s+", "", str(title)), re.IGNORECASE):
        return True           # 「16G/32G」是两条 SKU 的起价，不是套条
    allowed = set()
    if total:
        allowed.add(str(total))
        if total % 2 == 0:
            allowed.add(str(total // 2))
    extra = set(caps) - allowed
    return bool(extra)


def price_plausible(price, ref):
    """与 ZOL 参考价做一次量级校验：低于 0.7 倍或高于 1.5 倍都当错标。"""
    try:
        price = int(price)
        ref = int(ref)
    except (TypeError, ValueError):
        return True
    if ref <= 0:
        return True
    return 0.7 * ref <= price <= 1.5 * ref


def load_reference_prices():
    """从 data/prices.json 取各型号的 ZOL 参考价，作为「量级校验」的锚点。"""
    import json
    import os
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(base, "data", "prices.json")
    out = {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        for cat in data.get("categories") or []:
            for item in cat.get("items") or []:
                name = item.get("name")
                # 以现价 cur 为锚：ZOL 参考价在内存这种暴涨品类上严重滞后
                # （DDR4 16G 的 zol_ref 还是 359，市价已 1,089），拿它卡会把真价丢掉
                ref = item.get("cur") or item.get("zol_ref")
                if name and ref:
                    out[name] = int(ref)
    except Exception:
        LOG.debug("参考价读取失败（不做量级校验）", exc_info=True)
    return out


def match_title(model, title):
    """判断一条搜索结果是否为该型号，宁严勿宽（纯函数）。"""
    if not title:
        return False
    fam = family_of(model)
    t = _norm(title)
    if title_blocked(fam, title):
        return False

    if fam == "gpu":
        base, ti, cap = _gpu_parts(model)
        if not base or base not in t:
            return False
        # 5070 不能吃 5070 Ti 的价；9070 同理；Super 也是另一个产品
        if ti and (base + "ti") not in t:
            return False
        if not ti and (base + "ti") in t:
            return False
        if "super" in t and "super" not in _norm(model):
            return False
        if "xt" in _norm(model) and "xt" not in t:
            return False
        if "xt" not in _norm(model) and re.search(re.escape(base) + r"xt", t):
            return False
        if cap and cap not in t:
            return False
        return True

    if fam == "ram":
        gen, total = _ram_parts(model)
        if gen and gen not in t:
            return False
        if total:
            # 套条 32G 也常写成 16G*2 / 16Gx2
            alt = "%dgx2" % (total // 2) if total % 2 == 0 else ""
            alt2 = "%dg*2" % (total // 2) if total % 2 == 0 else ""
            if ("%dg" % total) not in t and not (alt and alt in t) and not (alt2 and alt2 in t):
                return False
        return True

    key = _cpu_key(model)
    if not key or key not in t:
        return False
    if "散片" in model and "盒装" in t:
        return False
    if "盒装" in model and "散片" in t:
        return False
    return True


def price_in_range(family, price):
    lo, hi = PRICE_RANGE.get(family, (1, 10 ** 9))
    return isinstance(price, int) and lo <= price <= hi


INSTALLMENT_WORDS = ("分期", "首付", "月供", "定金", "租赁", "租机", "回收",
                     "维修", "换新补贴", "抵扣")


def pick_candidate(model, cands, ref=None):
    """从候选里挑最可信的一条：型号匹配 + 价格在品类合理区间，取最低价。

    返回 {'price','title','url','shop','site'} 或 None。

    四道闸门（都是被真实搜索结果逼出来的）：
    - 标题含「分期/首付/定金」的直接丢：卡片第一个价常是分期月供，不是全价；
    - 标题同时挂着别的型号（一链多 SKU）直接丢：卡片显示的是最低 SKU 起价；
    - 与 ZOL 参考价差出 0.7–1.5 倍区间直接丢：那是错标或别的规格；
    - 同型号候选 ≥3 条时，低于中位数一半的丢掉。
    """
    fam = family_of(model)
    rows = []
    for c in cands or []:
        title = (c.get("t") or "").strip()
        if not match_title(model, title):
            continue
        if any(w in title for w in INSTALLMENT_WORDS):
            continue
        if is_multi_model(model, title):
            continue
        price = parse_price_text(c.get("p"))
        if not price_in_range(fam, price):
            continue
        if ref and not price_plausible(price, ref):
            continue
        rows.append((price, title, c))
    if not rows:
        return None
    if len(rows) >= 3:
        prices = sorted(r[0] for r in rows)
        mid = prices[len(prices) // 2]
        kept = [r for r in rows if r[0] * 2 >= mid]
        if kept:
            rows = kept
    price, title, c = min(rows, key=lambda r: r[0])
    return {"price": price, "title": title, "url": c.get("u", ""),
            "shop": c.get("s", ""), "site": c.get("site", "")}


# --------------------------------------------------------------------------- #
# 浏览器侧：逐条搜索
# --------------------------------------------------------------------------- #
def _blocked(text):
    return any(w in (text or "") for w in BLOCK_WORDS)


def fetch_site(browser, site, names, progress=None, stop=None,
               gap=(6.0, 10.0), settle=15.0, refs=None):
    """在一个已登录的浏览器里逐条搜索。

    返回 (result: {name: {price,title,url,shop}}, reason: str)
    reason 非空表示中途自行停止（验证页 / 登录失效），已抓到的保留。
    """
    out = {}
    reason = ""
    page = browser.page()
    try:
        total = len(names)
        for i, name in enumerate(names):
            if stop is not None and stop.is_set():
                reason = "已停止"
                break
            q = SHOP_QUERY.get(name) or name
            url = SEARCH_URL[site].format(q=urllib.parse.quote(q))
            try:
                page.navigate(url)
            except Exception as e:
                LOG.warning("导航失败 %s %s: %s", site, name, e)
                reason = "页面打开失败"
                break
            ready = page.wait_for(READY_EXPR[site], timeout=settle)
            txt = page.text()
            if not ready and _blocked(txt):
                # 只在「没渲染出商品」时才判风控：登录后页面导航里也可能带
                # 「请登录」字样，有商品就说明这次是正常的
                reason = "出现%s，已停止该站抓取" % (
                    "验证页" if ("验证" in txt or "risk_handler" in txt) else "登录要求")
                LOG.warning("%s 命中风控页，停止抓取", site)
                break
            if not ready:
                reason = reason or "搜索页未渲染出商品"
                _sleep_gap(gap)
                _tick(progress, i + 1, total, name)
                continue
            try:
                cands = page.eval(EXTRACT_JS) or []
            except Exception:
                LOG.warning("%s 提取脚本失败：%s", site, name, exc_info=True)
                cands = []
            for c in cands:
                if isinstance(c, dict):
                    c["site"] = site
            hit = pick_candidate(name, cands, ref=(refs or {}).get(name))
            if hit:
                out[name] = hit
            _sleep_gap(gap)
            _tick(progress, i + 1, total, name)
    finally:
        try:
            page.close()
        except Exception:
            pass
    return out, reason


def _sleep_gap(gap):
    try:
        lo, hi = gap
        time.sleep(random.uniform(float(lo), float(hi)))
    except Exception:
        time.sleep(6.0)


def _tick(progress, done, total, name):
    if not progress:
        return
    try:
        progress(done, total, name)
    except Exception:
        LOG.debug("抓取进度回调失败（界面已关闭？）", exc_info=True)


def fetch_shop_prices(sites=None, browser=None, progress=None, stop=None,
                      gap=(6.0, 10.0), settle=15.0):
    """抓淘宝/京东实时价。

    sites: 站点列表，默认取已登录的站；一站在抓失败不影响另一站
    browser: 可传入已打开的 Browser（登录窗口那个），避免同 profile 二次启动冲突
    返回 {'items': {name: {site: {...}}}, 'ok', 'total', 'sites', 'ended_at',
          'reason', 'notes': {site: reason}}
    """
    import session_login

    names = list(SHOP_QUERY)
    refs = load_reference_prices()
    sites = list(sites or session_login.logged_in_sites())
    res = {"items": {}, "ok": 0, "total": len(names), "sites": sites,
           "ended_at": "", "reason": "", "notes": {}}
    if not sites:
        res["reason"] = "未登录淘宝/京东"
        return res

    own_browser = browser is None
    browsers = {}
    try:
        for idx, site in enumerate(sites):
            br = browser or browsers.get(site)
            if br is None:
                from browser_cdp import Browser
                try:
                    br = Browser(session_login.profile_dir(site),
                                 start_url=session_login.SITES[site]["home"])
                except Exception as e:
                    res["notes"][site] = "浏览器启动失败：%s" % e
                    continue
                browsers[site] = br
            got, reason = fetch_site(br, site, names, progress=progress,
                                     stop=stop, gap=gap, settle=settle, refs=refs)
            if reason:
                res["notes"][site] = reason
            for name in got:
                res["items"].setdefault(name, {})[site] = got[name]
        res["ok"] = len(res["items"])
        res["ended_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
        if res["ok"] == 0 and res["notes"]:
            res["reason"] = "；".join("%s：%s" % (session_login.site_label(s), r)
                                      for s, r in res["notes"].items())
    finally:
        if own_browser:
            for br in browsers.values():
                try:
                    br.close()
                except Exception:
                    pass
    return res


# --------------------------------------------------------------------------- #
# 合并进行情库：现价最高优先级
# --------------------------------------------------------------------------- #
def summarize(item_hits):
    """一站或多站命中 → {price, source, shop, ...}，同口径取低价。

    item_hits: {'taobao': {...}, 'jd': {...}}
    返回 None 表示没有可用价。
    """
    if not isinstance(item_hits, dict):
        return None
    usable = []
    for site, hit in item_hits.items():
        if not isinstance(hit, dict):
            continue
        try:
            price = int(hit.get("price"))
        except (TypeError, ValueError):
            continue
        if price <= 0:
            continue
        usable.append((site, price, hit))
    if not usable:
        return None
    usable.sort(key=lambda x: x[1])
    site, price, hit = usable[0]
    label = {"taobao": "淘宝", "jd": "京东"}.get(site, site)
    return {
        "cur": price,
        "source": "%s·实时" % label,
        "price_basis": "电商实时价",
        "shop": {s: {"price": p, "title": h.get("title", ""),
                     "url": h.get("url", ""), "shop": h.get("shop", "")}
                 for s, p, h in usable},
        "shop_site": site,
    }


def merge_shop(old, new, keep_sites=None):
    """把本轮抓取并进旧快照，避免「只登录一个站就把另一站的价冲掉」。

    起因：登录淘宝后只抓淘宝，`apply_shop` 会用单站结果覆盖 `shop` 字段，
    于是京东那条价从条目里消失，`summarize` 也就只能拿淘宝价当现价——
    即使京东更低。合并语义按站划分：

    - 本轮抓过的站：以本轮为准（该站这轮没抓到就不再有价，不保留陈旧值）；
    - ``keep_sites``（本轮没抓、登录态仍在的站）：保留旧命中；
    - 其余旧站：丢弃（已退出登录）。

    返回与 `fetch_shop_prices` 同构的字典，可直接交给 `apply_shop`。
    """
    new = new if isinstance(new, dict) else {}
    old = old if isinstance(old, dict) else {}
    new_items = new.get("items") if isinstance(new.get("items"), dict) else {}
    old_items = old.get("items") if isinstance(old.get("items"), dict) else {}
    fetched = [s for s in (new.get("sites") or []) if s]
    keep = [s for s in (keep_sites or []) if s and s not in fetched]

    items = {}
    carried = 0
    for name in list(old_items.keys()) + [n for n in new_items if n not in old_items]:
        hits = {}
        oh = old_items.get(name) if isinstance(old_items.get(name), dict) else {}
        nh = new_items.get(name) if isinstance(new_items.get(name), dict) else {}
        for site in keep:
            if isinstance(oh.get(site), dict):
                hits[site] = oh[site]
                carried += 1
        for site, hit in nh.items():
            if isinstance(hit, dict):
                hits[site] = hit
        if hits:
            items[name] = hits

    sites = []
    for s in ("taobao", "jd"):
        if any(s in h for h in items.values()):
            sites.append(s)
    for s in list(new.get("sites") or []):
        if s and s not in sites:
            sites.append(s)
    res = dict(new)
    res.update({
        "items": items,
        "sites": sites,
        "ok": len(items),
        "total": new.get("total") or old.get("total") or 0,
        "ended_at": new.get("ended_at") or old.get("ended_at", ""),
        "notes": dict(new.get("notes") or {}),
        "carried": carried,
    })
    return res


def apply_shop(prices, shop):
    """把电商实时价写回行情库：覆盖 cur，并把淘宝/京东明细放进 shop 字段。

    优先级最高：实时零售价 > ZOL 电商挂价 > ZOL 参考报价 > 内置基线。
    调用方须在 apply_live_prices / apply_cross 之后调用本函数。
    """
    if not isinstance(prices, dict) or not isinstance(shop, dict):
        return 0
    items = shop.get("items")
    if not isinstance(items, dict):
        return 0
    n = 0
    for cat in prices.get("categories") or []:
        if not isinstance(cat, dict):
            continue
        for it in cat.get("items") or []:
            if not isinstance(it, dict) or not it.get("name"):
                continue
            hit = items.get(it["name"])
            summ = summarize(hit)
            if not summ:
                continue
            it["cur"] = summ["cur"]
            it["source"] = summ["source"]
            it["price_basis"] = summ["price_basis"]
            it["shop"] = summ["shop"]
            it["shop_fetched_at"] = shop.get("ended_at", "")
            n += 1
    meta = prices.setdefault("meta", {})
    meta["shop_fetched_at"] = shop.get("ended_at", "")
    meta["shop_ok"] = shop.get("ok", 0)
    meta["shop_total"] = shop.get("total", 0)
    meta["shop_sites"] = shop.get("sites", [])
    if shop.get("reason"):
        meta["shop_reason"] = shop["reason"]
    else:
        meta.pop("shop_reason", None)
    return n
