# -*- coding: utf-8 -*-
"""Web 界面的数据接口。

原则：
- 不复制后端逻辑：全部调用 app / build_report / hardware_db / tier.data 的公开函数；
- 只做「取字段 + 贴标签」，不重算评分、不改价格性质、不给缺价补值；
- 长动作（检测 / 刷行情 / 生成报告）走后台线程 + job 轮询，接口本身不阻塞；
- 返回结构固定为 {"ok": bool, ...}，异常也只回错误字段，不抛 500 堆栈给界面。
"""
import json
import os
import shutil
import sys
import threading
import time
import traceback

_LOCK = threading.RLock()
_MODS = {}
_CFG = {"cfg": None, "at": "", "source": ""}
_DATA = {"prices": None, "periphs": None}
_JOBS = {}
_JOB_SEQ = [0]
_REPORT = {"html": None, "at": ""}
_STARTED = time.time()
_LOGIN = {"busy": None}
SHOP_SITES = (("taobao", "淘宝"), ("jd", "京东"))

CAT_KEYS = ("CPU", "显卡", "内存", "硬盘")


# ------------------------------------------------------------------ 模块装载
def _mod(name):
    """按完整模块路径取模块（tier.data 要拿到叶子模块，不是 tier 包）"""
    m = _MODS.get(name)
    if m is None:
        import importlib
        m = importlib.import_module(name)
        _MODS[name] = m
    return m


def _app():
    return _mod("app")


def _br():
    return _mod("build_report")


def _tier_data():
    m = _mod("tier.data")
    return m


# ------------------------------------------------------------------ 数据目录
def data_dir():
    """本机数据目录：`PCINSIGHT_DATA_DIR` 优先（测试与便携场景隔离），否则与经典界面一致用 `APP_DATA_DIR`。"""
    d = os.environ.get("PCINSIGHT_DATA_DIR")
    if d:
        return d
    return _app().APP_DATA_DIR


def db_path():
    """硬件库路径：用户库优先；首次运行从随包库复制，随包库缺失时按种子建库。

    与经典界面 `_hwdb_path()` 同口径：绝不把库建在程序目录或仓库里，
    测试用 `PCINSIGHT_DATA_DIR` 指到临时目录，避免污染工作区。
    """
    app = _app()
    d = data_dir()
    user = os.path.join(d, "hardware.db")
    import hardware_db
    try:
        os.makedirs(d, exist_ok=True)
        if not os.path.exists(user):
            bundled = app.resource_path(os.path.join("data", "hardware.db"))
            if os.path.exists(bundled):
                tmp = user + ".tmp"
                shutil.copy2(bundled, tmp)
                os.replace(tmp, user)
            else:
                seed = app.resource_path(os.path.join("scripts", "hardware_db", "seed_data.json"))
                if os.path.exists(seed):
                    hardware_db.build_database(user, seed)
        if os.path.exists(user):
            try:
                hardware_db.migrate(user)
            except Exception:
                pass
            return user
    except Exception:
        pass
    return app.resource_path(os.path.join("data", "hardware.db"))


# ------------------------------------------------------------------ 数据源
def cfg_cached(force=False):
    """返回 (cfg, at, source)。force=True 走真实检测并落缓存。"""
    app = _app()
    with _LOCK:
        if not force and _CFG["cfg"]:
            return _CFG["cfg"], _CFG["at"], _CFG["source"]
    if not force:
        try:
            with open(app.LAST_RESULT_PATH, "r", encoding="utf-8") as f:
                cache = json.load(f)
            cfg = cache.get("cfg")
            if isinstance(cfg, dict) and cfg.get("cpu"):
                if cache.get("host") == _hostname():
                    with _LOCK:
                        _CFG.update(cfg=cfg, at=str(cache.get("at") or ""), source="cache")
                    return cfg, str(cache.get("at") or ""), "cache"
        except Exception:
            pass
    cfg = app.run_detect()
    at = time.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(cfg, dict) and cfg:
        with _LOCK:
            _CFG.update(cfg=cfg, at=at, source="detect")
        try:
            app._save_last_result(cfg) if hasattr(app, "_save_last_result") else None
        except Exception:
            pass
    return cfg, at, "detect"


def _hostname():
    try:
        import socket
        return socket.gethostname()
    except Exception:
        return ""


def data_cached():
    """(prices, periphs)，首次读内置数据，之后沿用内存里的（实时刷新会就地改）"""
    with _LOCK:
        if _DATA["prices"] is not None:
            return _DATA["prices"], _DATA["periphs"]
    prices, periphs = _app().load_builtin_data()
    with _LOCK:
        _DATA["prices"] = prices
        _DATA["periphs"] = periphs
    return prices, periphs


def _rows_of(cfg, periphs):
    if not cfg:
        return []
    try:
        return _br().evaluate(cfg, periphs) or []
    except Exception:
        return []


def _row_dicts(rows):
    out = []
    for r in rows or []:
        try:
            out.append({"part": str(r[0]), "model": str(r[1]),
                        "score": float(r[2]) if r[2] is not None else None,
                        "note": str(r[3] or ""), "color": str(r[4] or "")})
        except Exception:
            continue
    return out


def _core_avg(rows):
    """核心四项（CPU/显卡/内存/硬盘）的分项均值。

    这是界面上唯一一个聚合数字，口径写在返回值里，避免被当成厂商评测分。
    """
    vals = []
    for r in rows or []:
        part = str(r[0])
        if part in CAT_KEYS:
            try:
                vals.append(float(r[2]))
            except Exception:
                pass
    if not vals:
        return None
    return round(sum(vals) / len(vals), 1)


# ------------------------------------------------------------------ 机器快照
def _machine(cfg):
    if not cfg:
        return {}
    br = _br()
    cpu = cfg.get("cpu") or {}
    ram = cfg.get("ram") or {}
    mb = cfg.get("motherboard") or {}
    try:
        g = br.pick_gpu(cfg) or {}
    except Exception:
        g = (cfg.get("gpu") or [{}])[0]
    try:
        rp = br.ram_profile(ram)
    except Exception:
        rp = {"total_gb": ram.get("total_gb"), "type": "", "mhz": None}
    disks = []
    for d in cfg.get("disks") or []:
        disks.append({
            "model": d.get("model") or "",
            "bus": d.get("bus_type") or "",
            "media": d.get("media_type") or "",
            "health": d.get("health") or "",
            "size_gb": round((d.get("size_bytes") or 0) / (1024.0 ** 3)) if d.get("size_bytes") else None,
        })
    vol = []
    for p in cfg.get("partitions") or []:
        vol.append({"drive": p.get("drive"), "size_gb": p.get("size_gb"),
                    "free_gb": p.get("free_gb"), "free_pct": p.get("free_pct")})
    temp = cfg.get("temperature") or {}
    return {
        "cpu": {"name": cpu.get("name") or "", "cores": cpu.get("cores"),
                "threads": cpu.get("threads"), "base_ghz": cpu.get("base_ghz"),
                "socket": cpu.get("socket") or ""},
        "gpu": {"name": g.get("name") or "", "driver": g.get("driver") or "",
                "vram_gb": round((g.get("vram_bytes") or 0) / (1024.0 ** 3)) if g.get("vram_bytes") else None},
        "ram": {"total_gb": rp.get("total_gb"), "type": rp.get("type") or "",
                "mhz": rp.get("mhz"), "sticks": len(ram.get("sticks") or [])},
        "board": {"manufacturer": mb.get("manufacturer") or "", "product": mb.get("product") or ""},
        "disks": disks,
        "os": (cfg.get("os") or {}).get("name") or (cfg.get("os") or {}).get("caption") or "",
        "temp": temp,
        "volumes": vol,
    }


def bootstrap():
    cfg, at, source = cfg_cached()
    prices, periphs = data_cached()
    rows = _rows_of(cfg, periphs)
    bottleneck = ""
    try:
        bottleneck = _br().detect_bottleneck(rows) if rows else ""
    except Exception:
        bottleneck = ""
    meta = (prices or {}).get("meta") or {}
    cats = []
    total_items = 0
    for c in (prices or {}).get("categories") or []:
        n = len(c.get("items") or [])
        total_items += n
        cats.append({"name": c.get("name") or "", "count": n})
    fresh = ""
    try:
        fresh = _br().price_freshness(prices)
    except Exception:
        fresh = ""
    return {
        "ok": True,
        "version": getattr(_app(), "VERSION", ""),
        "name": getattr(_app(), "APP_NAME", ""),
        "tagline": getattr(_app(), "APP_TAGLINE", ""),
        "detected_at": at,
        "source": source,
        "machine": _machine(cfg),
        "rows": _row_dicts(rows),
        "core_avg": _core_avg(rows),
        "bottleneck": bottleneck,
        "periph_count": len(periphs or []),
        "price_meta": {
            "updated": meta.get("updated") or "",
            "live_fetched_at": meta.get("live_fetched_at") or "",
            "fresh": fresh,
            "categories": cats,
            "items": total_items,
        },
    }


# ------------------------------------------------------------------ 实时行情
def _nature(item):
    """价格性质：只认结构化字段（复用报告的判定，不猜测）"""
    try:
        from report.model import nature_of
        info = nature_of(item)
        return {"label": info.get("nature_label") or "性质未标注",
                "tone": info.get("tone") or "muted"}
    except Exception:
        return {"label": "性质未标注", "tone": "muted"}


def prices_payload():
    prices, _ = data_cached()
    meta = (prices or {}).get("meta") or {}
    cats = []
    for c in (prices or {}).get("categories") or []:
        items = []
        for it in c.get("items") or []:
            items.append({
                "name": it.get("name") or "",
                "cur": it.get("cur"),
                "low": it.get("low"),
                "high": it.get("high"),
                "trend": it.get("trend") or "",
                "status": it.get("status") or "",
                "source": it.get("source") or "",
                "basis": it.get("price_basis") or "",
                "zol_ref": it.get("zol_ref"),
                "live_at": it.get("live_fetched_at") or "",
                "link": it.get("link") or it.get("live_url") or "",
                "nature": _nature(it),
            })
        cats.append({"name": c.get("name") or "", "items": items})
    fresh = ""
    try:
        fresh = _br().price_freshness(prices)
    except Exception:
        pass
    return {"ok": True,
            "meta": {"updated": meta.get("updated") or "",
                     "live_fetched_at": meta.get("live_fetched_at") or "",
                     "disclaimer": meta.get("disclaimer") or "",
                     "live_note": meta.get("live_note") or "",
                     "fresh": fresh},
            "cats": cats}


# ------------------------------------------------------------------ 外设
def periphs_payload():
    _, periphs = data_cached()
    out = []
    for p in periphs or []:
        out.append({"part": p.get("part") or "", "model": p.get("model") or "",
                    "spec": p.get("spec") or "",
                    "score": p.get("score"), "note": p.get("note") or ""})
    psu = None
    try:
        psu = _br().get_max_psu_watt(periphs)
    except Exception:
        pass
    cooler = None
    try:
        cooler = _br().get_cooler_info(periphs)
    except Exception:
        pass
    return {"ok": True, "items": out, "psu_watt": psu,
            "cooler": cooler if isinstance(cooler, (str, dict, type(None))) else None}


# ------------------------------------------------------------------ 升级方案
def plan_payload(budget="不设限", usage="纯游戏"):
    cfg, _, _ = cfg_cached()
    prices, periphs = data_cached()
    if not cfg:
        return {"ok": False, "error": "尚未检测本机配置"}
    psu = None
    try:
        psu = _br().get_max_psu_watt(periphs)
    except Exception:
        pass
    plans = []
    try:
        plans = _br().gen_upgrade_plan(cfg, prices, psu, budget, usage, periphs) or []
    except Exception:
        plans = []
    recs = []
    try:
        recs = _br().build_recommended_systems(prices) or []
    except Exception:
        recs = []
    empty = ""
    try:
        empty = _br().plan_empty_reason(cfg, prices, psu, budget, usage, periphs) or ""
    except Exception:
        empty = ""
    fresh = ""
    try:
        fresh = _br().price_freshness(prices)
    except Exception:
        pass
    def pack_items(items):
        out = []
        for it in items or []:
            out.append({"part": it.get("part") or "", "model": it.get("model") or "",
                        "price": it.get("price"), "link": it.get("link") or "",
                        "est": bool(it.get("est"))})
        return out
    return {"ok": True, "budget": budget, "usage": usage,
            "plans": [{"title": p.get("title") or "", "note": p.get("note") or "",
                       "total": p.get("total"), "budget": p.get("budget") or "",
                       "items": pack_items(p.get("items"))} for p in plans],
            "recs": [{"title": r.get("title") or "", "note": r.get("note") or "",
                      "total": r.get("total"), "budget": r.get("budget") or "",
                      "items": pack_items(r.get("items"))} for r in recs],
            "empty_reason": empty, "fresh": fresh}


# ------------------------------------------------------------------ 装机进度
def status_payload():
    cfg, _, _ = cfg_cached()
    _, periphs = data_cached()
    parts = []
    if cfg:
        try:
            for s in _br().build_parts_status(cfg, periphs) or []:
                parts.append({"part": str(s[0]), "model": str(s[1]),
                              "status": str(s[2]), "color": str(s[3] or "")})
        except Exception:
            parts = []
    resale = []
    if cfg:
        try:
            for r in _br().estimate_resale(cfg, periphs, data_cached()[0]) or []:
                if isinstance(r, (list, tuple)):
                    resale.append([str(x) for x in r])
        except Exception:
            resale = []
    return {"ok": bool(cfg), "parts": parts, "resale": resale,
            "detected_at": _CFG.get("at") or "",
            "error": "" if cfg else "尚未检测本机配置"}


# ------------------------------------------------------------------ 硬件数据库
def db_payload(cat="", q=""):
    app = _app()
    dbp = db_path()
    import hardware_db
    from hardware_db import query as hq
    status = {}
    try:
        status = hardware_db.db_status(dbp)
    except Exception:
        status = {"ok": False}
    cats = [{"key": "", "label": "全部"}, {"key": "cpu", "label": "处理器"},
            {"key": "gpu", "label": "显卡"}, {"key": "mbo", "label": "主板"},
            {"key": "mem", "label": "内存"}, {"key": "psu", "label": "电源"},
            {"key": "cooler", "label": "散热器"}]
    rows = []
    try:
        rows = hq.search(dbp, category=(cat or None), model=(q or None), limit=80) or []
    except Exception:
        rows = []
    out = []
    for r in rows:
        out.append({"id": r.get("hardware_id") or "", "cat": r.get("category") or "",
                    "vendor": r.get("vendor_name") or r.get("vendor_id") or "",
                    "model": r.get("model") or "", "series": r.get("series") or "",
                    "gen": r.get("generation") or "", "release": r.get("release_date") or "",
                    "headline": r.get("headline"), "conf": r.get("confidence") or "",
                    "status": r.get("status_code") or "", "notes": r.get("notes") or ""})
    return {"ok": True, "status": status, "cats": cats, "rows": out,
            "cat": cat, "q": q}


# ------------------------------------------------------------------ 硬件天梯
_TIER = {"data": None}


def _tier_obj():
    app = _app()
    if _TIER["data"] is None:
        # 打包后 app.py 在 _MEIPASS 里，「上一级目录」不再是项目根，天梯数据会读成空；
        # 统一走 app.resource_path（frozen 时指向 _MEIPASS，源码模式指向项目根）。
        base = app.resource_path("")
        _TIER["data"] = _tier_data().TierData(base, data_dir())
    return _TIER["data"]


def reset_caches():
    """清空模块级缓存（测试切换 `PCINSIGHT_DATA_DIR` 之后调用）。"""
    with _LOCK:
        _TIER["data"] = None
        _DATA["prices"] = None
        _DATA["periphs"] = None
        _CFG.update({"cfg": None, "at": "", "source": ""})


def tier_payload(cat="cpu", q="", vendor=""):
    td = _tier_data()
    data = _tier_obj()
    fields = [{"key": k, "label": lab} for (k, lab, _w, _a) in td.FIELDS.get(cat) or []]
    cats = [{"key": c, "label": td.CAT_LABEL[c], "count": len(data.cats.get(c) or [])}
            for c in td.CATS]
    rows = data.cats.get(cat) or []
    qn = (q or "").strip().lower()
    vn = (vendor or "").strip()
    picked = []
    vendors = set()
    for r in rows:
        name = r.get("name") or ""
        v = td._vendor_of(name)
        if v:
            vendors.add(v)
        if qn and qn not in name.lower():
            continue
        if vn and v != vn:
            continue
        picked.append(r)
    out = []
    for r in picked[:400]:
        item = {"rank": r.get("rank"), "name": r.get("name") or "",
                "vendor": td._vendor_of(r.get("name") or "")}
        for f in fields:
            k = f["key"]
            if k in ("rank", "name"):
                continue
            item[k] = r.get(k)
        out.append(item)
    return {"ok": True, "cats": cats, "cat": cat, "fields": fields,
            "rows": out, "total": len(picked), "vendors": sorted(vendors),
            "updated": getattr(data, "updated_at", "—"),
            "score_label": td.SCORE_LABEL.get(cat, "定位分")}


# ------------------------------------------------------------------ 性能评测
def _perf_side(side):
    """把 perf_eval 的单侧结果压平成界面需要的形状。

    注意：primary 挂在每个 families 元素上，不在顶层——这里取"第一个有数据的家族"
    作为主口径，其余家族保留在 families 里做分项。
    """
    if not isinstance(side, dict):
        return None
    fams_raw = side.get("families") or []
    prim = side.get("primary") if isinstance(side.get("primary"), dict) else None
    if not prim:
        for f in fams_raw:
            if isinstance(f.get("primary"), dict):
                prim = f["primary"]
                break
    prim = prim or {}
    stats = prim.get("stats") or {}
    best = stats.get("best") or {}
    worst = stats.get("worst") or {}
    fams = []
    for f in fams_raw:
        p = f.get("primary") or {}
        s = p.get("stats") or {}
        if not p:
            continue
        fams.append({"label": f.get("label") or "", "status": f.get("status") or "",
                     "bench": p.get("test_item") or p.get("name") or "",
                     "unit": p.get("unit") or "",
                     "my": p.get("my_score"),
                     "rank": s.get("rank"), "n": s.get("sample_size"),
                     "beat": s.get("beat_pct"), "median": s.get("median"),
                     "pos": s.get("position_label") or "",
                     "best": (s.get("best") or {}).get("model") or "",
                     "best_score": (s.get("best") or {}).get("score")})
    return {"model": side.get("model") or "", "status": side.get("status") or "",
            "reason": side.get("reason"),
            "bench": prim.get("test_item") or prim.get("name") or "",
            "unit": prim.get("unit") or "",
            "my": prim.get("my_score"), "rank": stats.get("rank"),
            "n": stats.get("sample_size"), "beat": stats.get("beat_pct"),
            "median": stats.get("median"),
            "best": best.get("model"), "best_score": best.get("score"),
            "worst": worst.get("model"), "worst_score": worst.get("score"),
            "pos": stats.get("position_label") or "",
            "gap": stats.get("gap_to_best_pct"),
            "families": fams,
            "specs": side.get("specs") or {},
            "source": side.get("source_name") or "",
            "source_url": side.get("source_url") or ""}


def perf_payload():
    app = _app()
    cfg, _, _ = cfg_cached()
    if not cfg:
        return {"ok": False, "error": "尚未检测本机配置"}
    dbp = app.resource_path(os.path.join("data", "hardware.db"))
    from hardware_db import perf_eval
    dates = {}
    try:
        dates = perf_eval.data_dates(dbp)
    except Exception:
        dates = {}
    live = None
    try:
        import bench_live
        live = bench_live.load()
    except Exception:
        live = None
    ev = {}
    try:
        ev = perf_eval.evaluate_config(dbp, cfg, usage="游戏", resolution="2560×1440", live=live) or {}
    except Exception as e:
        return {"ok": False, "error": "%s: %s" % (type(e).__name__, e), "dates": dates}
    return {"ok": True, "dates": dates,
            "resolution": ev.get("resolution") or "",
            "usage": ev.get("usage") or "",
            "completeness": ev.get("completeness") or {},
            "cpu": _perf_side(ev.get("cpu")),
            "gpu": _perf_side(ev.get("gpu")),
            "ram": ev.get("ram") or {}, "storage": ev.get("storage") or {},
            "bottlenecks": ev.get("bottlenecks") or [],
            "scenarios": ev.get("scenarios") or [],
            "notes": ev.get("notes") or []}


# ------------------------------------------------------------------ 后台任务
def _job_new(kind):
    with _LOCK:
        _JOB_SEQ[0] += 1
        jid = "%s-%d" % (kind, _JOB_SEQ[0])
        _JOBS[jid] = {"id": jid, "kind": kind, "state": "running", "at": time.time(),
                      "done": 0, "total": 0, "msg": "", "result": None, "error": ""}
    return jid


def _job_set(jid, **kw):
    with _LOCK:
        j = _JOBS.get(jid)
        if j:
            j.update(kw)


def job_get(jid):
    with _LOCK:
        j = _JOBS.get(jid)
        return dict(j) if j else None


def _run_detect_job(jid):
    try:
        app = _app()
        _job_set(jid, msg="正在读取本机硬件信息…")
        cfg = app.run_detect()
        if not cfg:
            return _job_set(jid, state="error", error="检测失败：检测脚本没有返回配置")
        at = time.strftime("%Y-%m-%d %H:%M:%S")
        with _LOCK:
            _CFG.update(cfg=cfg, at=at, source="detect")
        try:
            app._save_last_result(cfg)
        except Exception:
            pass
        _job_set(jid, state="done", done=1, total=1, msg="检测完成", result={"at": at})
    except Exception as e:
        _job_set(jid, state="error", error="%s: %s" % (type(e).__name__, e),
                 trace=traceback.format_exc()[-800:])


def _run_refresh_job(jid):
    try:
        app = _app()
        prices, _ = data_cached()
        def prog(d, t):
            _job_set(jid, done=d, total=t, msg="已刷新 %d/%d" % (d, t))
        _job_set(jid, msg="正在抓取电商/ZOL 报价…")
        res = app.refresh_live_prices(prices, progress=prog)
        ok = True
        total = 0
        ts = ""
        if isinstance(res, tuple) and len(res) >= 3:
            ok, total, ts = res[0], res[1], res[2]
        _job_set(jid, state="done" if ok else "error",
                 msg="刷新完成" if ok else "刷新失败（保留上次数据）",
                 done=total, total=total,
                 error="" if ok else "实时行情抓取失败",
                 result={"total": total, "at": ts})
    except Exception as e:
        _job_set(jid, state="error", error="%s: %s" % (type(e).__name__, e),
                 trace=traceback.format_exc()[-800:])


def _spawn(fn, jid):
    t = threading.Thread(target=fn, args=(jid,), name="job-" + jid, daemon=True)
    t.start()


# ------------------------------------------------------------------ 报告
def report_html(force=False):
    with _LOCK:
        if _REPORT["html"] and not force:
            return _REPORT["html"]
    cfg, _, _ = cfg_cached()
    if not cfg:
        return None
    prices, periphs = data_cached()
    html = _br().generate_html(cfg, prices, periphs)
    with _LOCK:
        _REPORT.update(html=html, at=time.strftime("%Y-%m-%d %H:%M:%S"))
    return html


# ------------------------------------------------------------------ 淘宝 / 京东 扫码登录
def login_payload():
    """两个站的登录态：只回是否已登录与保存时间，不回任何 Cookie 内容。"""
    try:
        import session_login
        sites = []
        for site, fallback in SHOP_SITES:
            try:
                st = session_login.status(site)
            except Exception:
                st = {}
            sites.append({"site": site,
                          "label": st.get("label") or fallback,
                          "logged_in": bool(st.get("logged_in")),
                          "saved_at": st.get("saved_at") or ""})
        return {"ok": True, "sites": sites, "busy": _LOGIN["busy"] or ""}
    except Exception as e:
        return {"ok": False, "sites": [], "busy": "", "error": "登录组件不可用：%s" % e}


def _drop_shop_site(site):
    """退出登录后把该站命中从快照里摘掉；已抓到的价格留在行情里（与经典界面一致）。"""
    app = _app()
    try:
        shop = app._load_shop_cache()
        if not shop:
            return
        for name, hits in list((shop.get("items") or {}).items()):
            if isinstance(hits, dict):
                hits.pop(site, None)
            if not hits:
                shop["items"].pop(name, None)
        shop["sites"] = [s for s in (shop.get("sites") or []) if s != site]
        shop["ok"] = len(shop.get("items") or {})
        app._save_shop_cache(shop)
    except Exception:
        pass


def _run_login_job(jid, site):
    app = _app()
    br = None
    label = dict(SHOP_SITES).get(site, site)
    try:
        import session_login
        import fetch_shop
        label = session_login.site_label(site) or label
        if not _mod("browser_cdp").find_browser():
            _job_set(jid, state="error", error="未找到 Edge/Chrome，无法打开登录窗口")
            return
        _job_set(jid, msg="已打开%s登录窗口，请在窗口里扫码（最多等 10 分钟）" % label)
        res = session_login.open_login(site, timeout=600)
        br = res.get("browser")
        if not res.get("ok"):
            _job_set(jid, state="error",
                     error="%s登录未完成：%s" % (label, res.get("reason") or "已取消"))
            return
        tick = {"d": 0, "t": 0, "n": ""}
        _job_set(jid, msg="%s登录成功，正在抓实时价…" % label)

        def prog(d, t, name=""):
            tick.update(d=d, t=t, n=name or "")
            _job_set(jid, done=int(d or 0), total=int(t or 0),
                     msg="已抓 %d/%d %s" % (int(d or 0), int(t or 0), name or ""))

        shop = fetch_shop.fetch_shop_prices(sites=[site], browser=br, progress=prog)
        n = 0
        if shop.get("items"):
            prices, _ = data_cached()
            keep = [s for s in session_login.logged_in_sites() if s != site]
            merged = app.merge_shop(app._load_shop_cache(), shop, keep_sites=keep)
            n = app.apply_shop(prices, merged)
            app._save_shop_cache(merged)
            with _LOCK:
                _REPORT.update(html=None)
        msg = ("%s登录成功，已合并 %d 项实时价" % (label, n)) if n else \
              ("%s登录成功，但本次没抓到可用的电商价" % label)
        _job_set(jid, state="done", done=n, total=n, msg=msg,
                 result={"site": site, "label": label, "n": n,
                         "reason": shop.get("reason") or ""})
    except Exception as e:
        _job_set(jid, state="error", error="%s: %s" % (type(e).__name__, e),
                 trace=traceback.format_exc()[-800:])
    finally:
        _LOGIN["busy"] = None
        if br is not None:
            try:
                br.close()
            except Exception:
                pass


# ------------------------------------------------------------------ 路由
def handle_get(path, query):
    def q1(k, d=""):
        v = query.get(k)
        return (v[0] if v else d)
    if path == "/api/ping":
        # 心跳：前端每 20s 打一次，用来判断本地服务是否还活着。
        # 只回版本与运行时长，不触发任何检测/读盘，避免心跳把机器叫醒。
        return 200, {"ok": True, "version": getattr(_app(), "VERSION", ""),
                     "uptime": round(time.time() - _STARTED, 1)}
    if path == "/api/bootstrap":
        return 200, bootstrap()
    if path == "/api/prices":
        return 200, prices_payload()
    if path == "/api/periphs":
        return 200, periphs_payload()
    if path == "/api/plan":
        return 200, plan_payload(q1("budget", "不设限") or "不设限",
                                 q1("usage", "纯游戏") or "纯游戏")
    if path == "/api/status":
        return 200, status_payload()
    if path == "/api/db":
        return 200, db_payload(q1("cat"), q1("q"))
    if path == "/api/tier":
        return 200, tier_payload(q1("cat", "cpu") or "cpu", q1("q"), q1("vendor"))
    if path == "/api/perf":
        return 200, perf_payload()
    if path == "/api/login":
        return 200, login_payload()
    if path == "/api/job":
        j = job_get(q1("id"))
        if not j:
            return 404, {"ok": False, "error": "任务不存在"}
        return 200, {"ok": True, "job": j}
    if path == "/api/env":
        app = _app()
        return 200, {"ok": True, "version": app.VERSION,
                     "appdata": app.APP_DATA_DIR,
                     "exe": sys.executable, "frozen": bool(getattr(sys, "frozen", False))}
    return 404, {"ok": False, "error": "未知接口 %s" % path}


def handle_post(path, payload):
    if path == "/api/action/detect":
        jid = _job_new("detect")
        _spawn(_run_detect_job, jid)
        return 200, {"ok": True, "job": jid}
    if path == "/api/action/refresh":
        jid = _job_new("refresh")
        _spawn(_run_refresh_job, jid)
        return 200, {"ok": True, "job": jid}
    if path == "/api/action/login":
        site = (payload or {}).get("site") or ""
        if site not in dict(SHOP_SITES):
            return 400, {"ok": False, "error": "站点参数不对，只支持 taobao / jd"}
        if _LOGIN["busy"]:
            return 409, {"ok": False, "error": "已有一个登录窗口在等你扫码，请先完成它"}
        try:
            import session_login
            st = session_login.status(site)
        except Exception as e:
            return 500, {"ok": False, "error": "登录组件不可用：%s" % e}
        if st.get("logged_in"):
            return 200, {"ok": True, "already": True,
                         "msg": "%s 已是登录态" % (st.get("label") or site)}
        _LOGIN["busy"] = site
        jid = _job_new("login-" + site)
        _spawn(lambda j: _run_login_job(j, site), jid)
        return 200, {"ok": True, "job": jid}
    if path == "/api/action/logout":
        site = (payload or {}).get("site") or ""
        if site not in dict(SHOP_SITES):
            return 400, {"ok": False, "error": "站点参数不对，只支持 taobao / jd"}
        if _LOGIN["busy"] == site:
            return 409, {"ok": False, "error": "该站正在登录中，等它结束再退出"}
        try:
            import session_login
            session_login.clear_session(site, remove_profile=True)
        except Exception as e:
            return 500, {"ok": False, "error": "退出登录失败：%s" % e}
        _drop_shop_site(site)
        label = dict(SHOP_SITES).get(site, site)
        return 200, {"ok": True, "msg": "%s 已退出登录，本机凭据与专用浏览器缓存已删除" % label}
    if path == "/api/action/report":
        try:
            html = report_html(force=True)
            if html is None:
                return 400, {"ok": False, "error": "尚未检测本机配置，无法生成报告"}
            return 200, {"ok": True, "url": "/report/latest.html", "size": len(html)}
        except Exception as e:
            return 500, {"ok": False, "error": "%s: %s" % (type(e).__name__, e)}
    if path == "/api/action/update":
        try:
            import updater
            info = updater.check_latest() if hasattr(updater, "check_latest") else None
            return 200, {"ok": True, "info": info}
        except Exception as e:
            return 200, {"ok": False, "error": "%s: %s" % (type(e).__name__, e)}
    return 404, {"ok": False, "error": "未知动作 %s" % path}
