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
    "RTX 4070 12G": "RTX 4070 12G 显卡",
    "RTX 5070 Ti 16G": "RTX 5070 Ti 16G 显卡",
    "RX 9070 16G": "RX 9070 16G 显卡",
    "RX 9070 XT 16G": "RX 9070 XT 16G 显卡",
    "i5-14400F 散片": "i5 14400F 散片",
    "i5-14600KF 盒装": "i5 14600KF",
    "i7-14700KF 盒装": "i7 14700KF",
    "AMD 7500F 盒装": "7500F 处理器",
    "AMD 9800X3D 盒装": "9800X3D 处理器",
    "DDR4 16G 单条": "DDR4 16G 台式机内存",
    "DDR4 3200 8G 单条": "DDR4 3200 8G 台式机内存",
    "DDR5 16G x2 (32G) 套条": "DDR5 32G 套条 台式机内存",
    "500G NVMe (PCIe3.0)": "500G NVMe 固态硬盘 PCIe3.0",
    "1TB NVMe (PCIe4.0)": "1TB NVMe 固态硬盘 PCIe4.0",
    "2TB NVMe (PCIe4.0)": "2TB NVMe 固态硬盘 PCIe4.0",
    "乔思伯 HX6280": "乔思伯 HX6280 风冷散热器",
    "乔思伯 CR-3000E": "乔思伯 CR-3000E 风冷散热器",
    "超频三 RZ500": "超频三 RZ500 风冷散热器",
    "利民 PA120 SE 青春版": "利民 PA120 SE 风冷散热器",
    # ---- v2.6.15 扩容条目（与 prices.json 型号一一对应） ----
    "RTX 5090 32G": "RTX 5090 32G 显卡",
    "RTX 5080 16G": "RTX 5080 16G 显卡",
    "Arc B580 12G": "Intel Arc B580 12G 显卡",
    "i5-12400F 盒装": "i5 12400F",
    "i5-13400F 盒装": "i5 13400F",
    "i7-13700KF 盒装": "i7 13700KF",
    "AMD 7800X3D 盒装": "7800X3D 处理器",
    "AMD 9700X 盒装": "9700X 处理器",
    "Ultra 9 285K 盒装": "Ultra 9 285K 处理器",
    "Ultra 5 250K Plus 盒装": "Ultra 5 250K Plus 处理器",
    "DDR4 3200 16G (8G×2) 套条": "DDR4 3200 16G 套条 台式机内存",
    "DDR5 6400 16G x2 (32G) 套条": "DDR5 6400 32G 套条 台式机内存",
    "航嘉 WD650K 650W 金牌": "航嘉 WD650K 650W 金牌电源",
    "利民 TG650 650W 金牌": "利民 TG650 650W 金牌电源",
    "海韵 FOCUS GX-750 750W 金牌": "海韵 FOCUS GX-750 750W 金牌电源",
    "微星 MPG A850GS 850W 金牌": "微星 MPG A850GS 850W 金牌电源",
    "利民 TG850 850W 金牌": "利民 TG850 850W 金牌电源",
}

# 行情库新增条目自动补齐电商搜索词（二手盘走闲鱼口径，不登记）
def _sync_shop_queries():
    import json
    import os
    try:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "data", "prices.json"), "r", encoding="utf-8-sig") as f:
            doc = json.load(f)
        suffix = {"显卡": "显卡", "CPU": "处理器", "内存": "内存条", "固态硬盘": "固态硬盘",
                  "电源": "电源", "风冷散热器": "风冷散热器", "散热器": "散热器",
                  "机箱": "机箱", "显示器": "显示器"}
        for cat in doc.get("categories") or []:
            cname = str(cat.get("name") or "")
            suf = suffix.get(cname, "")
            for it in cat.get("items") or []:
                name = str(it.get("name") or "")
                if not name or "二手" in name or name in SHOP_QUERY:
                    continue
                SHOP_QUERY[name] = (name + " " + suf).strip()
    except Exception:
        pass


_sync_shop_queries()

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

# 详情页：等价格节点出现；价格与「已选规格」一起读回来，用来核对卡片价是不是
# 这个型号的价（同一条链接挂多型号时，卡片只显示最低 SKU 的起价）
DETAIL_READY = ("(function(){var h=document.querySelector('h1');"
                "if(h&&(h.innerText||'').trim().length>6)return true;"
                "return document.querySelector('.tb-selected,"
                "[class*=\"sku\" i] [class*=\"selected\" i],"
                "[class*=\"priceText\"],[class*=\"Price--\"]')!==null})()")

SKU_READY = ("(function(){var s=document.querySelector("
             "'.tb-selected,[class*=\"sku\" i] [class*=\"selected\" i]');"
             "return !!(s&&(s.innerText||'').trim().length>1)})()")

DETAIL_JS = r"""
(function(){
  function tx(el){return el?(el.innerText||'').replace(/\s+/g,' ').trim():''}
  var price='', i;
  var sels=['[class*="priceText"]','[class*="Price--priceText"]','[class*="Price--price"]',
            '.tm-price','.summary-price .price','.p-price .price'];
  for(i=0;i<sels.length && !price;i++){var e=document.querySelector(sels[i]); if(e) price=tx(e);}
  var skus=[], nodes=document.querySelectorAll('.tb-selected,[class*="sku" i] [class*="selected" i],[class*="Sku"] [class*="selected"]');
  for(i=0;i<nodes.length && skus.length<8;i++){var s=tx(nodes[i]); if(s && skus.indexOf(s)<0) skus.push(s);}
  var h1=document.querySelector('h1');
  return {t:(h1?tx(h1):(document.title||'')), sku:skus.join(' | '), price:price};
})()
"""

# ---- 京东详情页（item.jd.com）：标题 .sku-name、价格 .summary-price .p-price .price、
# 已选规格 .choose-attr .selected / .sku-item.selected。京东不带「已选：」字样时
# sku 为空，verify_detail 会退回按标题核对。
JD_DETAIL_READY = ("(function(){"
                   "return !!(document.querySelector('.sku-name,#name h1,"
                   ".summary-price .p-price .price,.p-price .price,#jd-price')"
                   "||(document.querySelector('h1')&&"
                   "(document.querySelector('h1').innerText||'').trim().length>6))})()")

JD_SKU_READY = ("(function(){var s=document.querySelector("
                "'.choose-attr .selected,.sku-item.selected,"
                "[class*=\"sku\" i] [class*=\"selected\" i]');"
                "return !!(s&&(s.innerText||'').trim().length>1)})()")

JD_DETAIL_JS = r"""
(function(){
  function tx(el){return el?(el.innerText||'').replace(/\s+/g,' ').trim():''}
  var title='', i;
  var ts=['#name h1','.sku-name','#itemName','h1'];
  for(i=0;i<ts.length && !title;i++){var e=document.querySelector(ts[i]); if(e) title=tx(e);}
  if(!title) title=(document.title||'').replace(/\s*-\s*京东.*$/,'');
  var price='';
  var ps=['.summary-price .p-price .price','.p-price .price','#jd-price',
          '.summary-price .price','.J-summary-price .price','.price'];
  for(i=0;i<ps.length && !price;i++){var pe=document.querySelector(ps[i]); if(pe) price=tx(pe);}
  var skus=[], nodes=document.querySelectorAll('.choose-attr .selected,.sku-item.selected,[class*="sku" i] [class*="selected" i]');
  for(i=0;i<nodes.length && skus.length<8;i++){
    var s=tx(nodes[i]); if(s && skus.indexOf(s)<0) skus.push(s);
  }
  return {t:title, sku:skus.join(' | '), price:price};
})()
"""

DETAIL_SPECS = {
    "taobao": {"ready": DETAIL_READY, "sku_ready": SKU_READY, "js": DETAIL_JS},
    "jd": {"ready": JD_DETAIL_READY, "sku_ready": JD_SKU_READY, "js": JD_DETAIL_JS},
}


def detail_spec(site):
    """取某站的详情页选择器；未知站点退回淘宝那套（选择器更宽松，能兜住）。"""
    return DETAIL_SPECS.get((site or "taobao").lower(), DETAIL_SPECS["taobao"])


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
RAM_BAD = ("笔记本", "sodimm", "so-dimm", "服务器", "ecc", "台式机内存条套装拆",
           "拆机", "二手", "翻新", "回收")

# 「一条链接挂多个型号/整套机器」的信号。这类链接卡片上显示的是最低 SKU 的
# 起价——实测 9800X3D 会显示 2,420、DDR4 16G 会显示 110，全是别的 SKU 的价，
# 所以只要命中就整条丢掉，宁可缺价也不能拿错价冒充市价。
COMBO_BAD = ("主机", "整机", "整装", "整台", "搭配", "套餐", "组合", "全套",
             "整包", "板u", "板U", "散件", "装机", "套机", "含显卡", "带显卡")

PRICE_RANGE = {"gpu": (500, 40000), "cpu": (150, 30000), "ram": (80, 12000),
               "ssd": (60, 6000), "cooler": (40, 2000)}


COOLER_BRANDS = {"乔思伯": "jonsbo", "超频三": "pcooler", "利民": "thermalright",
                 "九州风神": "deepcool", "瓦尔基里": "valkyrie", "猫头鹰": "noctua"}
COOLER_BAD = ("水冷", "一体式", "冷排", "冷头", "风扇", "机箱", "硅脂", "扣具", "显卡")
SSD_BAD = ("移动", "外置", "硬盘盒", "u盘", "优盘", "sata", "msata", "扩容盘",
           "矿盘", "拆机", "二手")


def _cooler_model(model):
    """散热器型号：返回 (品牌英文名, 型号代码)，如 ('jonsbo','hx6280')。"""
    for zh, en in COOLER_BRANDS.items():
        if zh in model:
            rest = model.replace(zh, " ")
            code = re.sub(r"[^a-z0-9]", "", rest.lower())
            return en, code
    code = re.sub(r"[^a-z0-9]", "", str(model).lower())
    return "", code


def _ssd_parts(model):
    """固态：返回 (容量键, 代数键)，如 ('500g', '3')。"""
    n = _norm(model)
    if "2tb" in n or "2000g" in n:
        cap = "2t"
    elif "1tb" in n or "1000g" in n:
        cap = "1t"
    else:
        m = re.search(r"(\d{3})g", n)
        cap = (m.group(1) + "g") if m else ""
    if re.search(r"pcie\s*4|gen\s*4|\b4\.0\b", model, re.I) or "pcie40" in n:
        gen = "4"
    elif re.search(r"pcie\s*3|gen\s*3|\b3\.0\b", model, re.I) or "pcie30" in n:
        gen = "3"
    else:
        gen = ""
    return cap, gen


def family_of(model):
    n = _norm(model)
    if n.startswith("rtx") or n.startswith("rx"):
        return "gpu"
    if n.startswith("ddr"):
        return "ram"
    if "nvme" in n or n.endswith("ssd") or "固态" in model:
        return "ssd"
    if any(zh in model for zh in COOLER_BRANDS):
        return "cooler"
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
    bad = {"gpu": GPU_BAD, "cpu": CPU_BAD, "ram": RAM_BAD,
           "ssd": SSD_BAD, "cooler": COOLER_BAD}[family]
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
    t_raw = str(title or "")
    if re.search(r"i[3579]\s*[/、]\s*i[3579]", t_raw, re.IGNORECASE):
        # 「酷睿14代i5/i7/i9系列」= 一条链接挂多个档位，卡片价是最低档
        return True
    if re.search(r"\d{3,5}[a-z]{0,4}\s*[/、]\s*(?:ti|xt|super|\d{3,5})",
                 t_raw, re.IGNORECASE):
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
    if fam == "ssd":
        caps = set(re.findall(r"(\d{3,4})\s*(?:g|gb|t|tb)\b", str(title or ""), re.I))
        cap, _ = _ssd_parts(model)
        want = {"500g": {"500", "512"}, "1t": {"1", "1000"}, "2t": {"2", "2000"}}.get(cap, set())
        norm_caps = {c if c.isdigit() else c for c in caps}
        if want and norm_caps and not (norm_caps & want):
            return True
        return len(norm_caps) > 1 and bool(norm_caps - want)

    if fam == "cooler":
        return False

    gen, total = _ram_parts(model)
    gens, caps = _ram_tokens(title)
    if gens and len(gens) > 1:
        return True
    speeds = set(re.findall(r"(?<![0-9])(?:4[0-9]{3}|5[0-9]{3}|6[0-9]{3}|7[0-9]{3})(?![0-9])",
                            str(title or "")))
    if len(speeds) > 1:
        return True           # 「4800 5200 5600 6000」并列＝多 SKU 起价
    if re.search(r"\d{1,2}g?(?:[/、]\d{1,2}g?)+",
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

    if fam == "ssd":
        cap, gen = _ssd_parts(model)
        if "nvme" not in t and "ssd" not in t:
            return False
        aliases = {"500g": ("500g", "512g"), "1t": ("1tb", "1000g"),
                   "2t": ("2tb", "2000g")}.get(cap, (cap,) if cap else ())
        if aliases and not any(a in t for a in aliases):
            return False
        if gen:
            if gen == "4" and not re.search(r"pcie40|pcie4|gen4|4\.0", t):
                return False
            if gen == "3" and not re.search(r"pcie30|pcie3|gen3|3\.0", t):
                return False
        return True

    if fam == "cooler":
        brand_en, code = _cooler_model(model)
        if not code:
            return False
        if code not in t:
            # 型号代码带连字符/空格时归一后会粘在一起，改用去符号比对
            if code not in re.sub(r"[^a-z0-9]", "", t):
                return False
        if brand_en and brand_en not in re.sub(r"[^a-z]", "", t):
            # 品牌可能只写中文，中文名已在 title_blocked 之外，放宽为不强制
            pass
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


def rank_candidates(model, cands, ref=None):
    """把候选按可信度排好序（价低优先），返回 hit 字典列表。"""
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
        return []
    if len(rows) >= 3:
        prices = sorted(r[0] for r in rows)
        mid = prices[len(prices) // 2]
        kept = [r for r in rows if r[0] * 2 >= mid]
        if kept:
            rows = kept
    rows.sort(key=lambda r: r[0])
    return [{"price": p, "title": t, "url": c.get("u", ""),
             "shop": c.get("s", ""), "site": c.get("site", "")}
            for p, t, c in rows]


def pick_candidate(model, cands, ref=None):
    """从候选里挑最可信的一条：型号匹配 + 价格在品类合理区间，取最低价。

    返回 {'price','title','url','shop','site'} 或 None。

    四道闸门（都是被真实搜索结果逼出来的）：
    - 标题含「分期/首付/定金」的直接丢：卡片第一个价常是分期月供，不是全价；
    - 标题同时挂着别的型号（一链多 SKU）直接丢：卡片显示的是最低 SKU 起价；
    - 与 ZOL 参考价差出 0.7–1.5 倍区间直接丢：那是错标或别的规格；
    - 同型号候选 ≥3 条时，低于中位数一半的丢掉。
    """
    rows = rank_candidates(model, cands, ref=ref)
    return rows[0] if rows else None


def _cap_tokens(text):
    """取文本里出现的容量数（16G / 16GB / 32G），返回整数集合。"""
    out = set()
    for m in re.finditer(r"(\d{2,3})\s*(?:GB|G|gb|g)(?![A-Za-z0-9])", text or ""):
        out.add(int(m.group(1)))
    return out


def sku_check(model, sku):
    """核对「已选规格」文字是否就是这个型号，返回 (ok, reason)。

    详情页标题常把所有型号并列写一遍（整条链接的卖点），真正决定价格的只有
    已选规格那几行。实测踩过的坑：DDR5 32G 套条的链接，已选规格是
    「16G 单条」，页面标题却写着 32G——只看标题就会把单条价当成套条价。
    """
    if not sku:
        return True, ""
    fam = family_of(model)
    t = _norm(sku)

    if fam == "ram":
        _, total = _ram_parts(model)
        kit = ("x2" in _norm(model)) or ("套条" in model) or ("*2" in _norm(model))
        per = total // 2 if (total and total % 2 == 0) else None
        has_kit_word = any(w in t for w in ("套条", "x2", "*2", "×2", "双条", "两条"))
        solo = any(w in t for w in ("单条", "单根", "x1", "*1", "×1"))
        if kit:
            caps = _cap_tokens(sku)
            if solo and not has_kit_word:
                return False, "已选规格是单条，不是套条"
            if total and total not in caps and not has_kit_word:
                if per and per in caps:
                    return False, "已选规格是单条 %dG，不是 %dG 套条" % (per, total)
        else:
            if has_kit_word and not solo:
                return False, "已选规格是套条，不是单条"
        return True, ""

    if fam == "ssd":
        cap, gen = _ssd_parts(model)
        if cap:
            aliases = {"500g": ("500g", "512g"), "1t": ("1tb", "1000g"),
                       "2t": ("2tb", "2000g")}.get(cap, (cap,))
            if not any(a in t for a in aliases):
                return False, "已选规格容量不是 %s" % cap.upper()
        return True, ""

    if fam == "cooler":
        _, code = _cooler_model(model)
        flat = re.sub(r"[^a-z0-9]", "", t)
        if code and code not in flat:
            return False, "已选规格是别的散热器型号"
        return True, ""

    if fam == "gpu":
        base, _, cap = _gpu_parts(model)
        m = re.search(r"(?:rtx|rx)\s?(\d{4})", t)
        if m and base and m.group(1) != base:
            return False, "已选规格是别的显卡（%s）" % m.group(1)
        caps = _cap_tokens(sku)
        want = int(cap[:-1]) if cap and cap.endswith("g") and cap[:-1].isdigit() else None
        if len(caps) > 1:
            return False, "已选规格同时列出多个显存（%s），不能确认" % "/".join(
                str(c) for c in sorted(caps))
        if want and caps and want not in caps:
            return False, "已选规格显存 %sG，不是 %sG" % (
                "/".join(str(c) for c in sorted(caps)), want)
        return True, ""

    key = _cpu_key(model)
    if key and key not in t:
        m = re.search(r"(?:i[3579][\s-]?)?\d{4,5}[a-z]{1,3}", sku or "", re.I)
        if m:
            return False, "已选规格是别的 CPU（%s）" % m.group(0)
    if "散片" in model and "盒装" in sku:
        return False, "已选规格是盒装，不是散片"
    if "盒装" in model and "散片" in sku:
        return False, "已选规格是散片，不是盒装"
    return True, ""


def _detail_blocked(text):
    """详情页本身是登录页 / 验证页：不能当规格证据。"""
    t = str(text or "")
    if not t:
        return False
    return any(w in t for w in ("欢迎登录", "请登录", "安全验证", "滑动验证",
                                "risk_handler", "访问受限"))


def verify_detail(page, model, hit, settle=12.0, site=None):
    """打开商品详情页，核对「已选规格 + 当前价」是不是这个型号。

    商家常把多个型号挂一条链接，外面只显示最低价那个型号的价。搜索结果侧只能靠
    标题猜，这一步才是直接看详情页的规格文字与成交价。

    返回 {'status': 'ok'|'reject'|'unverified', 'reason', 'sku', 'price'}
    """
    url = (hit or {}).get("url") or ""
    if not url:
        return {"status": "unverified", "reason": "没有商品链接"}
    spec = detail_spec(site or (hit or {}).get("site"))
    try:
        page.navigate(url)
    except Exception as e:
        return {"status": "unverified", "reason": "详情页打不开：%s" % e}

    data = None
    for attempt in range(3):
        try:
            page.wait_for(spec["ready"], timeout=settle)
        except Exception:
            pass
        if attempt == 0:
            try:
                page.wait_for(spec["sku_ready"], timeout=min(12.0, settle))
            except Exception:
                pass
        try:
            data = page.eval(spec["js"])
        except Exception:
            data = None
        if isinstance(data, dict) and (data.get("sku") or "").strip():
            break
        if isinstance(data, dict) and (data.get("t") or "").strip() and attempt >= 2:
            break
        time.sleep(4.0)

    if not isinstance(data, dict):
        return {"status": "unverified", "reason": "详情页没渲染出规格"}
    title = (data.get("t") or "").strip()
    sku = (data.get("sku") or "").strip()
    if _detail_blocked("%s %s" % (title, sku)):
        # 京东未登录时商品页会直接跳「京东-欢迎登录」，淘宝偶尔会跳验证页
        return {"status": "unverified", "reason": "详情页要求登录或验证", "sku": sku}
    if not title and not sku:
        return {"status": "unverified", "reason": "详情页没有标题与规格"}

    if family_of(model) == "cpu" and not sku:
        # 「适用 AMD 锐龙7 9800X3D…」这类标题常是散片/无包装，价格明显低于盒装
        return {"status": "unverified", "reason": "详情页没有已选规格（担心是散片）",
                "sku": sku}

    ok, why = sku_check(model, sku)
    if not ok:
        return {"status": "reject", "reason": why, "sku": sku}

    if not sku and is_multi_model(model, title):
        return {"status": "reject", "reason": "详情页标题同时挂着别的型号", "sku": sku}

    detail_price = parse_price_text(data.get("price"))
    card = hit.get("price")
    if not (match_title(model, sku) if sku else False) and not match_title(model, title):
        # 页面没把型号写全（只写「8GB」之类）时不敢当证据，标成未核实
        return {"status": "unverified", "reason": "详情页没标清型号",
                "sku": sku, "price": detail_price}
    if detail_price and isinstance(card, int):
        if not (0.85 * card <= detail_price <= 1.15 * card):
            return {"status": "reject",
                    "reason": "详情页价 ¥%s 与卡片价 ¥%s 不一致" % (detail_price, card),
                    "sku": sku, "price": detail_price}
    return {"status": "ok", "reason": "", "sku": sku,
            "price": detail_price or card}


# --------------------------------------------------------------------------- #
# 浏览器侧：逐条搜索
# --------------------------------------------------------------------------- #
def _blocked(text):
    return any(w in (text or "") for w in BLOCK_WORDS)


def _wait_user_verification(page, site, stop, progress, idx, total, timeout=180.0):
    """弹出人机验证时不要直接放弃：把窗口留给用户拖滑块，验证过了就继续。

    返回 True 表示页面已恢复出商品，False 表示等待超时或被停止。
    """
    label = {"taobao": "淘宝", "jd": "京东"}.get(site, site)
    _tick(progress, idx, total,
          "⚠ %s 弹出人机验证：请在窗口里拖滑块，验证完自动继续" % label)
    deadline = time.time() + timeout
    while time.time() < deadline:
        if stop is not None and stop.is_set():
            return False
        time.sleep(3.0)
        try:
            if page.wait_for(READY_EXPR[site], timeout=3.0):
                return True
        except Exception:
            pass
    return False


def fetch_site(browser, site, names, progress=None, stop=None,
               gap=(8.0, 14.0), settle=15.0, refs=None, verify=True,
               verify_wait=180.0):
    """在一个已登录的浏览器里逐条搜索。

    返回 (result: {name: {price,title,url,shop,detail}}, reason: str)
    reason 非空表示中途自行停止（验证页 / 登录失效），已抓到的保留。

    人机验证：搜索页弹滑块时先等用户处理（最多 `verify_wait` 秒），处理完继续；
    等不到才停这一站。选中的候选还会进详情页核对「已选规格 + 成交价」。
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
                if _wait_user_verification(page, site, stop, progress,
                                           i + 1, total, timeout=verify_wait):
                    try:
                        page.navigate(url)
                        page.wait_for(READY_EXPR[site], timeout=settle)
                    except Exception:
                        pass
                    ready = True
                else:
                    reason = "出现%s，已停止该站抓取" % (
                        "验证页" if ("验证" in txt or "risk_handler" in txt) else "登录要求")
                    LOG.warning("%s 命中风控页且等待期内未完成验证，停止抓取", site)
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
            rows = rank_candidates(name, cands, ref=(refs or {}).get(name))
            for hit in rows[:3]:
                if stop is not None and stop.is_set():
                    break
                if verify:
                    v = verify_detail(page, name, hit, settle=settle, site=site)
                    if v.get("status") != "ok":
                        LOG.info("详情页否决 %s：%s（%s）", name, v.get("reason"),
                                 hit.get("url"))
                        continue
                    hit["detail"] = {"status": v.get("status"),
                                     "reason": v.get("reason", ""),
                                     "sku": v.get("sku", ""),
                                     "price": v.get("price")}
                out[name] = hit
                break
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
                      gap=(8.0, 14.0), settle=15.0, verify=True,
                      verify_wait=180.0):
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
                                     stop=stop, gap=gap, settle=settle, refs=refs,
                                     verify=verify, verify_wait=verify_wait)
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
        det = hit.get("detail")
        if isinstance(det, dict) and det.get("status") not in (None, "", "ok"):
            # 详情页没核实（未渲染/被拦/规格不符）的价不能冒充市价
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
                     "url": h.get("url", ""), "shop": h.get("shop", ""),
                     "detail": h.get("detail")}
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
