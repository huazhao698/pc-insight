# -*- coding: utf-8 -*-
"""天梯图数据域（并入电脑配置评测与升级助手）

只读加载六类硬件榜单与价格快照；不写程序目录，不改数据文件。
数据来源：硬件通天梯数据（data/tier_hardware.json、tier_prices.json、tier_sku_map.json、
tier_bench/*.json），随程序一起打包。
"""
import io
import json
import os
import re
from datetime import datetime

try:
    from . import pricemeta
except ImportError:      # 以脚本方式直接跑（tests 里 sys.path 指向 scripts）
    import pricemeta

# 行情库型号里的包装/品类词：匹配天梯榜名时先去掉，只留型号主体
PACK_WORDS = ("盒装", "散片", "单条", "套条", "套装", "青春版", "显卡", "处理器",
              "风冷散热器", "台式机内存", "内存条", "CPU")


def live_core(name):
    """型号主体：去空格大小写后，再剥掉包装/品类后缀，如 i5-14600KF 盒装 -> i514600kf"""
    s = pricemeta.normalize_model(name)
    for w in PACK_WORDS:
        s = s.replace(pricemeta.normalize_model(w), "")
    return s


def boundary_in(core, target):
    """core 必须作为完整型号出现在 target 里：后一位是字母数字即不算。

    「rtx5070」不能命中「geforcertx5070ti」，这与 price_live._matches 同一条边界规则。
    """
    if not core:
        return False
    pos = target.find(core)
    while pos >= 0:
        nxt = target[pos + len(core): pos + len(core) + 1]
        if not nxt or not nxt.isascii() or not nxt.isalnum():
            return True
        pos = target.find(core, pos + 1)
    return False


def _live_type(basis):
    """行情库口径 -> (price_type, source_name, store)"""
    b = str(basis or "")
    if b == "电商实时价":
        return "retail_listing", "淘宝/京东", ""
    if b == "电商挂价":
        return "retail_listing", "电商在售挂价", ""
    return "media_reference", "ZOL", "媒体参考价（非实时成交价）"

CATS = ("cpu", "gpu", "mbo", "mem", "psu", "cooler")
CAT_LABEL = {
    "cpu": "处理器", "gpu": "显卡", "mbo": "主板",
    "mem": "内存", "psu": "电源", "cooler": "散热器",
}

# 判定“同名是否多个规格”的字段：只在同品类内比较，缺字段时按整行名视为同一规格
SPEC_FIELDS = {
    "cpu": ("cores", "threads", "base", "boost"),
    "gpu": ("vram", "memtype", "arch", "year"),
    "mbo": ("chipset", "platform", "form"),
    "mem": ("gen", "cap", "freq"),
    "psu": ("watt", "cert"),
    "cooler": ("type", "radiator", "tdp"),
}

# 分数列的真实含义（不把两种口径混成一个“综合分”）
SCORE_LABEL = {
    "cpu": "CPU Mark",      # PassMark CPU Mark 公开成绩
    "gpu": "定位分",         # 0-100 档位估算
    "mbo": "定位分", "mem": "定位分", "psu": "定位分", "cooler": "定位分",
}

# 每类字段定义：(内部键, 显示名, 列宽, 对齐)
FIELDS = {
    "cpu": [
        ("name", "型号", 240, "w"),
        ("score", "定位分", 70, "e"),
        ("cores", "核心", 55, "center"),
        ("threads", "线程", 55, "center"),
        ("base", "基础频率", 85, "center"),
        ("boost", "加速频率", 85, "center"),
        ("tier", "阶位", 55, "center"),
    ],
    "gpu": [
        ("name", "型号", 240, "w"),
        ("score", "定位分", 70, "e"),
        ("platform", "平台", 60, "center"),
        ("arch", "架构", 110, "w"),
        ("year", "年份", 55, "center"),
        ("tdp", "TDP", 65, "center"),
        ("vram", "显存", 65, "center"),
        ("memtype", "显存类型", 80, "center"),
        ("cores", "核心数", 75, "e"),
        ("clock", "频率", 85, "center"),
    ],
    "mbo": [
        ("name", "型号", 250, "w"),
        ("score", "定位分", 70, "e"),
        ("chipset", "芯片组", 75, "center"),
        ("platform", "内存平台", 80, "center"),
        ("brand", "品牌", 95, "w"),
        ("vrm", "供电相数", 80, "center"),
        ("slots", "内存插槽", 80, "center"),
        ("maxmem", "最大内存", 85, "center"),
        ("form", "板型", 60, "center"),
        ("iface", "接口要点", 190, "w"),
    ],
    "mem": [
        ("name", "型号", 250, "w"),
        ("score", "定位分", 70, "e"),
        ("gen", "代际", 60, "center"),
        ("cap", "容量", 75, "center"),
        ("freq", "频率", 100, "center"),
        ("cl", "时序", 65, "center"),
        ("brand", "品牌", 100, "w"),
        ("hs", "类型", 70, "center"),
    ],
    "psu": [
        ("name", "型号", 240, "w"),
        ("score", "定位分", 70, "e"),
        ("watt", "额定功率", 90, "center"),
        ("cert", "认证", 80, "center"),
        ("mod", "模组", 70, "center"),
        ("brand", "品牌", 100, "w"),
        ("fan", "风扇", 70, "center"),
        ("atx3", "ATX3.0", 70, "center"),
        ("atx31", "ATX3.1", 70, "center"),
    ],
    "cooler": [
        ("name", "型号", 240, "w"),
        ("score", "定位分", 70, "e"),
        ("type", "类型", 60, "center"),
        ("brand", "品牌", 110, "w"),
        ("radiator", "规格", 150, "w"),
        ("socket", "支持接口", 220, "w"),
        ("tdp", "解热", 65, "center"),
    ],
}

# 榜表里只展示的短列（其余进详情）
SHORT_COLS = {
    "cpu": ("cores", "boost", "score"),
    "gpu": ("platform", "vram", "score"),
    "mbo": ("chipset", "platform", "score"),
    "mem": ("cap", "freq", "score"),
    "psu": ("watt", "cert", "score"),
    "cooler": ("type", "radiator", "score"),
}


def _vendor_of(name):
    """CPU/显卡行没有品牌字段，按型号前缀归厂商（只做归类，不改数据）"""
    n = str(name or "")
    low = n.lower()
    if low.startswith("intel") or "core" in low or "celeron" in low or "pentium" in low:
        if "radeon" in low or "ryzen" in low:
            return "AMD"
        return "Intel"
    if low.startswith("amd") or "ryzen" in low or "threadripper" in low or "athlon" in low \
            or "epyc" in low or "fx-" in low:
        return "AMD"
    if "geforce" in low or low.startswith("rtx") or "titan" in low or "quadro" in low \
            or "tesla" in low or "grid" in low:
        return "NVIDIA"
    if "radeon" in low or "firepro" in low or "instinct" in low:
        return "AMD"
    if "arc" in low or "iris" in low or "uhd" in low or "graphics" in low or "adreno" in low:
        return "Intel"
    return "其他"


def _dash(v):
    """空值统一显示为 —，不猜、不补 0"""
    if v is None or v == "" or v == "null":
        return "—"
    return v


def _flat(s):
    return re.sub(r"\s+", "", str(s or "")).lower()


class TierData(object):
    """六类榜单 + 价格快照 + 公开基准成绩（只读）"""

    def __init__(self, base_dir, user_dir=None):
        self.base_dir = base_dir
        # 本机数据目录（默认 %APPDATA%\pc_config_helper）：电商实时价与采集历史在这里。
        # 测试传临时目录，避免读到开发机上的真实抓取结果。
        self.user_dir = user_dir or os.path.join(
            os.environ.get("APPDATA", ""), "pc_config_helper")
        self.cats = {}
        self.price = {}
        self.price_updated = ""
        self.sku = {}
        self.bench = {}
        self.load_errors = []
        self._price_index = {}          # 归一化型号 -> [价格记录]，严格整串匹配
        self._price_hit = {}            # 型号 -> 价格记录 查询结果缓存
        self._spec_variants = {}        # 归一化型号 -> {规格元组}，判定同名多规格
        self.source_map = None
        self.aliases = None
        self._load()

    # ---------------- 加载 ----------------
    def _path(self, *parts):
        return os.path.join(self.base_dir, *parts)

    def _read_json(self, path, default=None):
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                return json.load(f)
        except Exception as exc:
            self.load_errors.append("%s: %s" % (os.path.basename(path), exc))
            return default

    def _load(self):
        hw = self._read_json(self._path("data", "tier_hardware.json"), {}) or {}
        self.updated_at = hw.get("updatedAt") or "—"
        for cat in CATS:
            rows = hw.get(cat) or []
            self.cats[cat] = [self._norm(cat, r) for r in rows if isinstance(r, (list, tuple))]

        # 同名多规格：内存等品类同一型号名对应多个容量/频率版本，而价格快照只按
        # 型号名采集、不带规格，无法归属到具体某一行。这里只登记清单，不做猜测。
        self._spec_variants = {}
        for cat, rows in self.cats.items():
            fields = SPEC_FIELDS.get(cat) or ()
            for r in rows:
                k = pricemeta.normalize_model(r.get("name"))
                spec = tuple(r.get(f) for f in fields) if fields else (r.get("name"),)
                self._spec_variants.setdefault(k, set()).add(spec)

        pr = self._read_json(self._path("data", "tier_prices.json"), {}) or {}
        self.price = pr.get("price") or {}
        self.price_updated = pr.get("updatedAt") or "—"

        # 来源语义映射与人工审核别名：缺失时降级为“全部待核实”，不猜
        self.source_map = pricemeta.SourceMap(
            self._path("data", "price_sources.json"), self.load_errors)
        self.aliases = pricemeta.AliasTable(
            self._path("data", "price_aliases.json"), self.load_errors)

        # 价格索引：归一化后整串相等才归到同一个型号；不做包含匹配
        self._price_index = {}
        for key, rec in self.price.items():
            if not isinstance(rec, dict):
                continue
            ent = pricemeta.enrich(rec, key, self.source_map)
            self._price_index.setdefault(pricemeta.normalize_model(key), []).append(ent)

        self._attach_live_prices()

        self.sku = self._read_json(self._path("data", "tier_sku_map.json"), {}) or {}

        for name in ("results", "definitions", "sources"):
            j = self._read_json(self._path("data", "tier_bench", name + ".json"), None)
            if isinstance(j, dict) and isinstance(j.get("results"), list):
                self.bench[name] = j["results"]
            elif isinstance(j, list):
                self.bench[name] = j

        # crosswalk：电脑智评 slug -> 天梯型号名，用于把公开基准成绩挂到榜单行上
        cw = self._read_json(self._path("data", "tier_bench", "crosswalk.json"), {}) or {}
        self._cw = {}
        for m in (cw.get("mappings") or []):
            sid, model = m.get("source_id"), m.get("pcht_model")
            if sid and model:
                self._cw[sid] = model
        self._bench_by_model = {}
        for r in (self.bench.get("results") or []):
            if not isinstance(r, dict):
                continue
            model = self._cw.get(r.get("hardware_id"))
            self._bench_by_model.setdefault(model, []).append(r)

    def _norm(self, cat, r):
        g = lambda i: r[i] if i < len(r) else None
        d = {"cat": cat, "rank": g(0), "name": str(g(1) or "").strip()}
        if cat == "cpu":
            d.update(score=g(2), cores=g(3), threads=g(4),
                     base=_ghz(g(5)), boost=_ghz(g(6)), tier=g(7))
        elif cat == "gpu":
            d.update(platform=_dash(g(2)), score=g(3), arch=_dash(g(4)), year=_dash(g(5)),
                     tdp=("%sW" % g(6)) if g(6) else "—", vram=("%sGB" % g(7)) if g(7) else "—",
                     memtype=_dash(g(8)), cores=g(9),
                     clock=("%sMHz" % g(10)) if g(10) else "—")
        elif cat == "mbo":
            d.update(chipset=_dash(g(2)), platform=_dash(g(3)), brand=_dash(g(4)),
                     vrm=("%s 相" % g(5)) if g(5) else "—", slots=_dash(g(6)),
                     maxmem=("%sGB" % g(7)) if g(7) else "—", form=_dash(g(8)),
                     iface=_dash(g(9)), score=g(10))
        elif cat == "mem":
            d.update(gen=_dash(g(2)), cap=_dash(g(3)), freq=_dash(g(4)), cl=_dash(g(5)),
                     brand=_dash(g(6)), hs=("马甲条" if g(7) == 1 else "普条"), score=g(8))
        elif cat == "psu":
            d.update(watt=("%sW" % g(2)) if g(2) else "—", cert=_dash(g(3)), mod=_dash(g(4)),
                     brand=_dash(g(5)), fan=_dash(g(6)), atx3=_dash(g(7)), score=g(8),
                     atx31=_dash(g(9)))
        elif cat == "cooler":
            d.update(type=_dash(g(2)), brand=_dash(g(3)), radiator=_dash(g(4)),
                     socket=_dash(g(5)), tdp=("%sW" % g(6)) if g(6) else "—", score=g(7))
        return d

    # ---------------- 查询 ----------------
    def rows(self, cat):
        return self.cats.get(cat) or []

    def brands(self, cat):
        b = set()
        for r in self.rows(cat):
            v = r.get("brand")
            if v and v != "—":
                b.add(str(v))
            elif cat in ("cpu", "gpu"):
                v = _vendor_of(r.get("name"))
                if v:
                    b.add(v)
        return sorted(b)

    def row_brand(self, r):
        v = r.get("brand")
        if v and v != "—":
            return str(v)
        if r.get("cat") in ("cpu", "gpu"):
            return _vendor_of(r.get("name"))
        return ""

    def search(self, cat, keyword="", brand="", only_fav=None, order="rank"):
        kw = _flat(keyword)
        out = []
        for r in self.rows(cat):
            if brand and brand != "全部" and brand != "全部品牌" and self.row_brand(r) != brand:
                continue
            if kw and kw not in _flat(r.get("name")):
                continue
            if only_fav and (cat, r["name"]) not in only_fav:
                continue
            out.append(r)
        if order == "score":
            out.sort(key=lambda x: (-(x.get("score") or 0), x.get("rank") or 0))
        elif order == "price":
            def _pkey(x):
                p = self.price_for_row(x) or {}
                v = p.get("price")
                return (v if isinstance(v, (int, float)) else 10 ** 9, x.get("rank") or 0)
            out.sort(key=_pkey)
        else:
            out.sort(key=lambda x: (x.get("rank") or 10 ** 9))
        return out

    def find(self, cat, name):
        for r in self.rows(cat):
            if r["name"] == name:
                return r
        return None

    # ---------------- 价格 ----------------
    def spec_variants(self, name):
        """该型号名在库内对应的不同规格数；1 表示可唯一归属"""
        return len(self._spec_variants.get(pricemeta.normalize_model(name)) or ())

    def price_for_row(self, row):
        """行级价格：同名多规格时价格无法归属到具体一行，返回 None（显示 —）。

        price_of() 仍返回按型号名命中的那条记录，供“价格表里有没有这条”的检查与
        说明使用；能不能挂到某一行，由本函数判定（DEV-270-005B）。
        """
        if not row:
            return None
        if self.spec_variants(row.get("name")) > 1:
            return None
        return self.price_of(row.get("name"))

    def price_of(self, name):
        """取价格记录：只认归一化后整串相等的型号，绝不用字符串包含去“猜”同款。

        多条命中按 pricemeta.pick 的唯一规则选一条；确认不了就返回 None，界面显示 —。
        """
        if not name:
            return None
        if name in self._price_hit:
            return self._price_hit[name]
        key = pricemeta.normalize_model(name)
        cands = list(self._price_index.get(key) or [])
        if not cands:
            target = self.aliases.get(name) if self.aliases else None
            if target:
                cands = list(self._price_index.get(pricemeta.normalize_model(target)) or [])
        res = pricemeta.pick(cands) if cands else None
        self._price_hit[name] = res
        return res

    def price_of_detail(self, name):
        """(价格记录, 命中方式)；命中方式用于说明“靠别名命中”的情况"""
        p = self.price_of(name)
        if p is None:
            return None, "none"
        if pricemeta.normalize_model(p.get("key") or "") == pricemeta.normalize_model(name):
            return p, "exact"
        return p, "alias"

    def price_age(self, p):
        """快照距今天数；无法解析返回 None"""
        try:
            d = datetime.strptime(str(p.get("date") or "")[:10], "%Y-%m-%d")
            # 采集日可能因时区比本机日期晚一天，不显示负天数
            return max(0, (datetime.now() - d).days)
        except Exception:
            return None

    def price_note(self, p):
        """详情里的价格说明：价格 · 性质（含口径）· 来源 · 采集日 · 判定说明"""
        if not p:
            return "无价格快照（该型号未采集到公开报价，不估算）"
        return pricemeta.describe(p, self.price_age(p))

    def price_cell(self, p):
        """榜表价格单元格：334 元·参考 / 850 元·店铺 / 240 元·待核 / —"""
        return pricemeta.cell_text(p, self.price_age(p) if p else None)

    def price_nature(self, p):
        return pricemeta.nature_text(p)

    def price_source(self, p):
        return pricemeta.source_text(p)

    def price_type_short(self, p):
        return pricemeta.TYPE_SHORT.get((p or {}).get("price_type") or "unknown", "待核")

    def price_snapshot_base(self):
        """随包快照那一句（不含本机并入日期），状态栏自己排版用"""
        return pricemeta.snapshot_line(self.price_updated)

    def price_snapshot_text(self):
        base = self.price_snapshot_base()
        live = getattr(self, "price_live_at", "") or ""
        if live and live > str(self.price_updated or ""):
            return "%s｜本机价并至 %s" % (base, live)
        return base

    def price_fallback_text(self):
        return pricemeta.fallback_text(self.price_updated)

    def price_trend(self, p):
        t = (p or {}).get("trend") or []
        if len(t) < 2:
            return "无历史走势（仅有当前快照）"
        return " → ".join("%s %s元" % (str(x[0]), x[1]) for x in t if isinstance(x, (list, tuple)) and len(x) >= 2)


    # ---------------- 本机实时价并入（天梯不再只吃随包快照） ----------------
    def _attach_live_prices(self):
        """把行情库现价、电商实时价、本机采集历史并进价格候选。

        随包的 `tier_prices.json` 是打包那一刻的冻结快照，程序自己不会更新它，
        所以天梯页会出现「行情页已经是今天的价、天梯还停在采集日」的情况。
        这里不改快照文件，只在内存里追加候选记录，由 `pricemeta.pick`
        按（日期 → 价格性质）决定显示哪条；匹配不到的型号仍然显示 —。
        """
        self.price_live_dates = []
        for fn in (self._attach_pricebook, self._attach_shop_cache,
                   self._attach_history):
            try:
                fn()
            except Exception:
                continue
        dates = [d for d in self.price_live_dates if d]
        self.price_live_at = max(dates) if dates else ""

    def _live_insert(self, cats, name, rec):
        """按型号主体找唯一榜单行；找不到或多行命中都不猜，直接放弃。"""
        rows = []
        for cat in cats:
            rows.extend(self.cats.get(cat) or [])
        if not rows:
            return None
        keys = [live_core(name)]
        # 去掉容量后缀再试一次：`rtx50608g` 要砍成 `rtx5060`（不能砍成 `rtx506`），
        # `rtx5070ti16g` 要砍成 `rtx5070ti`。两段正则分别对付「4 位型号+容量」和「字母结尾+容量」。
        m = re.match(r"^(.*?[a-z])(\d{4})(\d{1,2})g$", keys[0])
        if m:
            keys.append(m.group(1) + m.group(2))
        else:
            m = re.search(r"[a-z](\d{1,2})g$", keys[0])
            if m:
                keys.append(keys[0][:m.start() + 1])
        # 行情库写「AMD 7500F 盒装」，天梯榜叫「AMD Ryzen 5 7500F」：再用型号数字段
        # 兜一次，且要求品牌词同时出现，避免把 7500F 挂到别的型号上
        brand = ""
        low = str(name).lower()
        if low.startswith("amd") or "锐龙" in str(name):
            brand = "amd"
        elif "intel" in low or re.match(r"i[3579][\s-]", low):
            brand = "intel"
        code = re.search(r"(\d{3,5}[a-z0-9]{0,4})", keys[0])
        for k in keys:
            hits = {r["name"] for r in rows
                    if boundary_in(k, pricemeta.normalize_model(r["name"]))
                    and (not brand or brand in pricemeta.normalize_model(r["name"]))}
            if len(hits) == 1:
                return self._live_put(hits.pop(), rec)
        if brand and code:
            hits = {r["name"] for r in rows
                    if boundary_in(code.group(1), pricemeta.normalize_model(r["name"]))
                    and brand in pricemeta.normalize_model(r["name"])}
            if len(hits) == 1:
                return self._live_put(hits.pop(), rec)
        return None

    def _live_put(self, row_name, rec):
        rec = dict(rec)
        rec["live"] = True
        ent = pricemeta.enrich(rec, row_name, self.source_map)
        self._price_index.setdefault(
            pricemeta.normalize_model(row_name), []).append(ent)
        self.price_live_dates.append(str(rec.get("date") or ""))
        return row_name

    def _attach_pricebook(self):
        """行情库现价：data/prices.json 的 cur（含价格口径与采集日）"""
        d = self._read_json(self._path("data", "prices.json"), {}) or {}
        meta = d.get("meta") or {}
        for cat in d.get("categories") or []:
            label = str(cat.get("name") or "")
            if "二手" in label:
                continue          # 二手是闲鱼口径，与天梯新件价不同口径
            cats = []
            if "显卡" in label:
                cats = ["gpu"]
            elif "CPU" in label:
                cats = ["cpu"]
            elif "散热" in label:
                cats = ["cooler"]
            elif "内存" in label:
                cats = ["mem"]
            if not cats:
                continue
            for it in cat.get("items") or []:
                if not isinstance(it, dict) or not it.get("cur"):
                    continue
                ptype, sname, store = _live_type(it.get("price_basis"))
                # 每条行情有自己的抓取时间（旧条目 12-19、本次扩容 12-31），
                # 不能统一用库级 updated，否则老价会被当成当日价压过本机电商实时价
                date = (it.get("live_fetched_at") or it.get("updated")
                        or cat.get("updated") or meta.get("updated") or "")
                rec = {"date": str(date)[:10], "price": int(it["cur"]),
                       "platform": it.get("source") or sname, "store": store,
                       "source_type": "retailer" if ptype == "retail_listing" else "media",
                       "source_name": sname, "price_type": ptype,
                       "price_scope": "sku", "status": "confirmed",
                       "note": "行情库现价（口径：%s）" % (it.get("price_basis") or "内置基线")}
                self._live_insert(cats, it.get("name") or "", rec)

    def _attach_shop_cache(self):
        r"""本机电商实时价：`%APPDATA%\pc_config_helper\shop_cache.json`（只收详情页核实过的）"""
        path = os.path.join(self.user_dir, "shop_cache.json")
        if not os.path.exists(path):
            return          # 没抓过电商价是常态，不算加载错误
        d = self._read_json(path, {}) or {}
        items = d.get("items") or {}
        ended = str(d.get("ended_at") or "")[:10]
        for name, hit in items.items():
            for site, rec in (hit or {}).items():
                if not isinstance(rec, dict):
                    continue
                det = rec.get("detail") or {}
                if det.get("status") not in (None, "", "ok"):
                    continue
                price = rec.get("price")
                if not isinstance(price, int) or price <= 0:
                    continue
                row = {"date": ended, "price": price,
                       # 同日并列时电商实时价优先于媒体参考价（本机实抓的挂牌价更接近市价）
                       "price_ts": (ended + " 23:59:59") if ended else "",
                       "platform": "淘宝" if site == "taobao" else "京东",
                       "store": rec.get("shop") or "",
                       "source_type": "retailer",
                       "source_name": "淘宝" if site == "taobao" else "京东",
                       "price_type": "retail_listing", "price_scope": "sku",
                       "status": "confirmed",
                       "note": "电商实时价（本机登录后抓取，已核对已选规格）"}
                self._live_insert(["cpu", "gpu", "cooler", "mem"], name, row)

    def _attach_history(self):
        r"""本机采集历史：`%APPDATA%\pc_config_helper\price_history.jsonl`（天梯采集按钮写入）"""
        path = os.path.join(self.user_dir, "price_history.jsonl")
        try:
            f = io.open(path, "r", encoding="utf-8")
        except Exception:
            return
        latest = {}
        with f:
            for line in f:
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                if not isinstance(r, dict) or not r.get("name"):
                    continue
                if not isinstance(r.get("price"), int):
                    continue
                cur = latest.get(r["name"])
                if cur is None or str(r.get("at") or "") >= str(cur.get("at") or ""):
                    latest[r["name"]] = r
        for name, r in latest.items():
            rec = {"date": str(r.get("at") or "")[:10], "price": r["price"],
                   "price_ts": str(r.get("at") or ""),
                   "platform": "ZOL 参考价", "store": "媒体参考价（非实时成交价）",
                   "source_type": "media", "source_name": "ZOL",
                   "price_type": "media_reference", "price_scope": "sku",
                   "status": "confirmed", "note": "本机天梯采集（ZOL 参考报价）"}
            self._live_insert(["cpu", "gpu", "mbo", "mem", "psu", "cooler"], name, rec)

    # ---------------- 基准成绩（详情用） ----------------
    def bench_for(self, cat, name):
        """按名称取公开基准成绩；只认同型号，不做模糊推测"""
        return list(self._bench_by_model.get(name) or [])


def _ghz(v):
    if v is None:
        return "—"
    try:
        return "%.1fGHz" % float(v)
    except Exception:
        return str(v)


def detail_lines(row, data):
    """详情面板文本：参数 + 价格快照 + 基准成绩 + 口径备注"""
    cat = row["cat"]
    lines = []
    lines.append("【%s · 第 %s 名】%s" % (CAT_LABEL[cat], _dash(row.get("rank")), row["name"]))
    lines.append("")
    lines.append("— 参数（厂商公开规格）—")
    for key, label, _w, _a in FIELDS[cat]:
        if key == "name":
            continue
        if key == "score":
            label = SCORE_LABEL[cat]
        lines.append("  %s：%s" % (label, _dash(row.get(key))))
    p = data.price_for_row(row)
    nv = data.spec_variants(row["name"])
    lines.append("")
    lines.append("— 价格快照（内置离线数据，非实时行情）—")
    if nv > 1:
        lines.append("  同名多规格：该型号名在库内有 %d 个规格（容量 / 频率等不同），" % nv)
        lines.append("  价格记录按型号名采集、未标规格，无法确认归属到本行，故不显示价格。")
        rec = data.price_of(row["name"])
        v = (rec or {}).get("price")
        if isinstance(v, (int, float)):
            lines.append("  记录值：%d 元（%s，%s），仅为同名系列的记录价，不代表本行规格。" % (
                int(v), str(rec.get("date") or "—"), data.price_nature(rec)))
        lines.append("  走势：—")
    else:
        for ln in str(data.price_note(p)).splitlines():
            lines.append("  " + ln)
        lines.append("  走势：" + data.price_trend(p))
    b = data.bench_for(cat, row["name"])
    if b:
        lines.append("")
        lines.append("— 公开基准成绩（同项目同版本内比较，不是本机实测）—")
        for x in b:
            lines.append("  %s · %s：%s 分（可信度 %s，采集 %s）" % (
                _dash(x.get("benchmark_id")), _dash(x.get("test_version")),
                _dash(x.get("score")), _dash(x.get("confidence")), _dash(x.get("collected_at"))))
    lines.append("")
    lines.append("口径：CPU 的 CPU Mark 是 PassMark 公开聚合成绩；显卡与其余五类是 0-100 档位定位分，"
                 "两者都≠本机实测跑分，也不合成单一总分。价格均为采集快照，随市场波动，非实时。")
    return "\n".join(lines)