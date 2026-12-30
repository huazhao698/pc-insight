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
import re
import shutil
import sys
import threading
import time
import traceback

_LOCK = threading.RLock()
_MODS = {}
_CFG = {"cfg": None, "at": "", "source": "", "error": ""}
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
    """返回 (cfg, at, source)。force=True 走真实检测并落缓存。

    source 取值：detect（本次实测）/ cache（同机且未过期）/ cache-stale（同机但已过期，
    只作临时展示、调用方应触发重测）/ failed（检测失败，cfg 为 None，原因在 _CFG["error"]）。
    """
    app = _app()
    if not force:
        with _LOCK:
            if _CFG["cfg"]:
                return _CFG["cfg"], _CFG["at"], _CFG["source"]
        info = None
        try:
            if hasattr(app, "load_last_result"):
                info = app.load_last_result()
        except Exception:
            info = None
        if info and isinstance(info.get("cfg"), dict):
            src = "cache-stale" if info.get("stale") else "cache"
            with _LOCK:
                _CFG.update(cfg=info["cfg"], at=str(info.get("at") or ""), source=src, error="")
            return info["cfg"], str(info.get("at") or ""), src
    cfg = app.run_detect()
    at = time.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(cfg, dict) and cfg:
        with _LOCK:
            _CFG.update(cfg=cfg, at=at, source="detect", error="")
        try:
            app._save_last_result(cfg) if hasattr(app, "_save_last_result") else None
        except Exception:
            pass
        return cfg, at, "detect"
    err = str(getattr(app, "LAST_DETECT_ERROR", "") or "检测没有返回配置")
    with _LOCK:
        _CFG.update(error=err, at=at, source="failed")
        if force:
            # 手动重测失败：不冒用旧数据假装成功
            _CFG["cfg"] = None
    return None, at, "failed"


def _hostname():
    try:
        import socket
        return socket.gethostname()
    except Exception:
        return ""


def data_cached():
    """(prices, periphs)，首次读内置数据，之后沿用内存里的（实时刷新会就地改）"""
    with _LOCK:
        if _DATA["prices"] is not None and _DATA["periphs"] is not None:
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
        g = {}
    if not g.get("name"):
        # 绝不让虚拟显卡/串流显卡顶替真实显卡
        skip = ("virtual", "gameviewer", "remote display", "basic microsoft", "continuous")
        cands = [x for x in (cfg.get("gpu") or []) if isinstance(x, dict)
                 and not any(k in str(x.get("name") or "").lower() for k in skip)]
        g = cands[0] if cands else {}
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
                "vram_gb": round((g.get("vram_bytes") or 0) / (1024.0 ** 3)) if g.get("vram_bytes") else None,
                "current_resolution": g.get("current_resolution") or "",
                "current_refresh_hz": g.get("current_refresh_hz") or None},
        "monitors": [m for m in (cfg.get("monitors") or []) if isinstance(m, dict)],
        "adapters": [a for a in (cfg.get("adapters") or []) if isinstance(a, dict)],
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
    try:
        shown_periphs = _app().combined_peripherals(cfg, periphs) if cfg else list(periphs or [])
    except Exception:
        shown_periphs = list(periphs or [])
    try:
        unrated_periphs = int(periphs_payload().get("unrated_count") or 0)
    except Exception:
        unrated_periphs = 0
    return {
        "ok": True,
        "version": getattr(_app(), "VERSION", ""),
        "name": getattr(_app(), "APP_NAME", ""),
        "tagline": getattr(_app(), "APP_TAGLINE", ""),
        "detected_at": at,
        "source": source,
        "stale": source == "cache-stale",
        "detect_error": _CFG.get("error") or "",
        "machine": _machine(cfg),
        "rows": _row_dicts(rows),
        "core_avg": _core_avg(rows),
        "bottleneck": bottleneck,
        "periph_count": len(shown_periphs),
        "unrated_periphs": unrated_periphs,
        "window": {"supported": os.name == "nt",
                   "desktop_shell": bool(_app_window())},
        "settings": {"has_token": bool(gh_token())},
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
    custom = []
    for it in load_user_prices():
        custom.append({"name": it.get("name") or "", "cur": it.get("cur"),
                       "low": it.get("low"), "high": it.get("high"),
                       "trend": it.get("trend") or "新", "status": it.get("status") or "用户添加",
                       "source": it.get("source") or "", "basis": it.get("basis") or "",
                       "zol_ref": None, "live_at": it.get("live_at") or "",
                       "link": it.get("link") or "",
                       "custom": True, "cat_label": it.get("cat_label") or "",
                       "nature": {"label": "用户添加" if it.get("source") else "性质未标注",
                                  "tone": "acc"}})
    if custom:
        cats.append({"name": "我的自定义", "items": custom, "custom": True})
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
                     "fresh": fresh,
                     "custom_count": len(custom)},
            "cats": cats}


def _cfg_peek():
    """不触发真实检测，只看内存/上次缓存里有没有配置（给非概览页快速取用）。"""
    with _LOCK:
        if _CFG["cfg"]:
            return _CFG["cfg"]
    try:
        info = _app().load_last_result()
        if info and isinstance(info.get("cfg"), dict):
            return info["cfg"]
    except Exception:
        pass
    return None


# ------------------------------------------------------------------ 外设
def periphs_payload():
    """我的外设：用户手动录入项 + 系统自动检测项（显示器 EDID、物理网卡，自动去重）。

    每项都带规格推导的真实评分与判断（score 可能为 None = 规格不足，界面显示「未评级」）；
    用户自填的 score 只作为「自评」原样回传，不参与评测。
    """
    app = _app()
    cfg = _cfg_peek()
    _, periphs = data_cached()
    try:
        import periph_eval
    except Exception:
        periph_eval = None
    combined = []
    try:
        if cfg:
            combined = app.combined_peripherals(cfg, periphs)
        else:
            combined = [p for p in (periphs or []) if isinstance(p, dict)]
    except Exception:
        combined = [p for p in (periphs or []) if isinstance(p, dict)]
    ctx = {}
    if periph_eval is not None:
        try:
            ctx = periph_eval.build_context(cfg or {}, combined)
        except Exception:
            ctx = {}
    out = []
    user_count = len([p for p in (periphs or []) if isinstance(p, dict)])
    for i, p in enumerate(combined):
        is_auto = bool(p.get("auto"))
        score = None
        judge_note = ""
        if periph_eval is not None:
            try:
                score, judge_note = periph_eval.judge(p.get("part") or "", p.get("spec") or "",
                                                      p.get("model") or "", ctx)
            except Exception:
                score, judge_note = None, ""
        self_score = p.get("score")
        if not is_auto and self_score in ("", None):
            self_score = None
        out.append({"i": i, "part": p.get("part") or "", "model": p.get("model") or "",
                    "spec": p.get("spec") or "",
                    "score": score, "note": judge_note or (p.get("note") or ""),
                    "judge": judge_note, "user_note": p.get("note") or "",
                    "self_score": self_score,
                    "user": bool(p.get("user_added")) and not is_auto,
                    "auto": is_auto, "source": p.get("source") or "",
                    "spec_source": p.get("spec_source") or None})
    psu = None
    try:
        psu = _br().get_max_psu_watt(periphs)
    except Exception:
        pass
    cooler = None
    try:
        cooler = _br().get_cooler_info(periphs, ctx or None)
    except Exception:
        try:
            cooler = _br().get_cooler_info(periphs)
        except Exception:
            pass
    return {"ok": True, "items": out, "psu_watt": psu,
            "user_count": user_count,
            "auto_count": max(0, len(out) - user_count),
            "unrated_count": sum(1 for x in out if not x["auto"] and x["score"] is None),
            "cooler": cooler if isinstance(cooler, (str, dict, type(None))) else None}


def add_periph(payload):
    """用户自己添加外设。写进 %APPDATA% 的用户文件，不合并任何内置库。"""
    p = payload or {}
    part = str(p.get("part") or "").strip()
    model = str(p.get("model") or "").strip()
    if not part or not model:
        return {"ok": False, "error": "「部件」和「型号」至少要填一个，不然记录没法用"}
    if len(part) > 24 or len(model) > 90:
        return {"ok": False, "error": "部件或型号太长（部件 ≤24 字、型号 ≤90 字）"}
    score = p.get("score")
    if score not in (None, ""):
        try:
            score = round(float(score), 1)
            if not (0 <= score <= 10):
                return {"ok": False, "error": "评分要在 0 ~ 10 之间（可以不填）"}
        except Exception:
            return {"ok": False, "error": "评分不是数字（可以不填）"}
    else:
        score = None
    app = _app()
    _, periphs = data_cached()
    items = [dict(x) for x in (periphs or []) if isinstance(x, dict)]
    for x in items:
        if str(x.get("part")) == part and str(x.get("model")) == model:
            return {"ok": False, "error": "这一条已经在列表里了（同部件同型号）"}
    items.append({"part": part, "model": model,
                  "spec": str(p.get("spec") or "").strip()[:120],
                  "score": score,
                  "note": str(p.get("note") or "").strip()[:300],
                  "user_added": True})
    try:
        app.save_peripheral_doc(items)
    except Exception as e:
        return {"ok": False, "error": "写入外设文件失败：%s" % e}
    with _LOCK:
        _DATA["periphs"] = None
        _REPORT["html"] = None
    return {"ok": True, "total": len(items)}


def del_periph(payload):
    p = payload or {}
    idx = p.get("i")
    part = str(p.get("part") or "").strip()
    model = str(p.get("model") or "").strip()
    app = _app()
    _, periphs = data_cached()
    items = [dict(x) for x in (periphs or []) if isinstance(x, dict)]
    if idx not in (None, ""):
        try:
            i = int(idx)
        except Exception:
            return {"ok": False, "error": "序号不对"}
        if i < 0 or i >= len(items):
            if i >= 0:
                return {"ok": False, "error": "系统自动检测到的外设不能手动删除（换硬件或重新检测会自动更新）"}
            return {"ok": False, "error": "这一条不存在（列表可能刚被改动，刷新看看）"}
        gone = items.pop(i)
        part, model = str(gone.get("part")), str(gone.get("model"))
    else:
        keep = [x for x in items if not (str(x.get("part")) == part and str(x.get("model")) == model)]
        if len(keep) == len(items):
            return {"ok": False, "error": "没有这条外设"}
        items = keep
    try:
        app.save_peripheral_doc(items)
    except Exception as e:
        return {"ok": False, "error": "写入外设文件失败：%s" % e}
    with _LOCK:
        _DATA["periphs"] = None
        _REPORT["html"] = None
    return {"ok": True, "total": len(items), "removed": part + " " + model}


def _periph_base_part(part):
    try:
        import periph_eval
        return periph_eval.base_part(part) or str(part or "")
    except Exception:
        return str(part or "")


def periph_lookup(payload):
    """联网查询某条外设的规格（只返回证据与建议，不直接改用户文件）。

    payload: {i} 指定手动录入项，或 {part, model} 直接查；force=True 跳过缓存强制刷新。
    """
    p = payload or {}
    idx = p.get("i")
    _, periphs = data_cached()
    items = [dict(x) for x in (periphs or []) if isinstance(x, dict)]
    if idx not in (None, ""):
        try:
            k = int(idx)
        except Exception:
            return {"ok": False, "error": "序号不对"}
        if k < 0 or k >= len(items):
            return {"ok": False, "error": "这一条不是手动录入的外设（系统自动检测项无需联网补全）"}
        it = items[k]
        part_raw, model = str(it.get("part") or ""), str(it.get("model") or "")
    else:
        part_raw, model = str(p.get("part") or ""), str(p.get("model") or "")
        k = None
    if not part_raw or not model:
        return {"ok": False, "error": "部件和型号都要有才能联网核对"}
    part = _periph_base_part(part_raw)
    try:
        sw = _mod("spec_web")
        res = dict(sw.lookup(model, part, force=bool(p.get("force"))) or {})
    except Exception as e:
        return {"ok": False, "error": "联网查询失败：%s: %s" % (type(e).__name__, e)}
    if k is not None:
        res["i"] = k
        cur = str(items[k].get("spec") or "")
        res["current_spec"] = cur
        if res.get("spec"):
            try:
                res["merged_spec"] = sw.merge_spec(cur, res.get("spec"))
            except Exception:
                res["merged_spec"] = res.get("spec")
    return res


def periph_apply(payload):
    """把联网查到的规格回填到用户外设（只接受与最近一次联网查询结果一致的内容）。"""
    p = payload or {}
    idx = p.get("i")
    spec = str(p.get("spec") or "").strip()
    if idx in (None, ""):
        return {"ok": False, "error": "缺少外设序号"}
    if not spec:
        return {"ok": False, "error": "没有可回填的规格"}
    app = _app()
    _, periphs = data_cached()
    items = [dict(x) for x in (periphs or []) if isinstance(x, dict)]
    try:
        k = int(idx)
    except Exception:
        return {"ok": False, "error": "序号不对"}
    if k < 0 or k >= len(items):
        return {"ok": False, "error": "这一条不存在或不是手动录入项"}
    it = items[k]
    part = _periph_base_part(it.get("part") or "")
    model = str(it.get("model") or "")
    try:
        sw = _mod("spec_web")
        cached = sw.lookup(model, part, force=False)
    except Exception as e:
        return {"ok": False, "error": "校验联网结果失败：%s" % e}
    allowed = str(cached.get("spec") or "")
    allowed_segs = {s.replace(" ", "").lower() for s in allowed.split("·") if s.strip()}
    chosen = [s.strip() for s in spec.split("·")
              if s.strip() and s.strip().replace(" ", "").lower() in allowed_segs]
    if not chosen:
        return {"ok": False, "error": "回填规格与最近联网查询结果不一致，请重新点「联网补全」"}
    query_spec = " · ".join(chosen)
    old = str(it.get("spec") or "")
    merged = sw.merge_spec(old, query_spec)
    merged = str(merged or "")[:120]
    if not merged or merged == old:
        return {"ok": False, "error": "已有规格已包含这些信息，无需重复回填"}
    it["spec"] = merged
    src = dict(it.get("spec_source") or {})
    src.update({"from": "联网补全", "at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "query_spec": query_spec, "sources": (cached.get("sources") or [])[:4]})
    it["spec_source"] = src
    items[k] = it
    try:
        app.save_peripheral_doc(items)
    except Exception as e:
        return {"ok": False, "error": "写入外设文件失败：%s" % e}
    with _LOCK:
        _DATA["periphs"] = None
        _REPORT["html"] = None
    return {"ok": True, "i": k, "spec": merged, "query_spec": query_spec}


def _run_enrich_job(jid, only_unrated=False):
    """后台任务：对所有手动录入的 散热器/电源/机箱/显示器 逐条联网补全规格。"""
    try:
        sw = _mod("spec_web")
        app = _app()
        _, periphs = data_cached()
        items = [dict(x) for x in (periphs or []) if isinstance(x, dict)]
        ctx = {}
        periph_eval = None
        try:
            import periph_eval
        except Exception:
            periph_eval = None
        if periph_eval is not None:
            try:
                ctx = periph_eval.build_context(_cfg_peek() or {}, items)
            except Exception:
                ctx = {}
        targets = []
        for k, it in enumerate(items):
            part = _periph_base_part(it.get("part") or "")
            if part not in ("散热器", "电源", "机箱", "显示器"):
                continue
            if only_unrated and periph_eval is not None:
                try:
                    sc, _ = periph_eval.judge(it.get("part") or "", it.get("spec") or "",
                                              it.get("model") or "", ctx)
                except Exception:
                    sc = None
                if sc is not None:
                    continue
            targets.append(k)
        results, changed = [], False
        done = 0
        _job_set(jid, done=0, total=len(targets), msg="准备联网核对…")
        for k in targets:
            it = items[k]
            part = _periph_base_part(it.get("part") or "")
            model = str(it.get("model") or "")
            _job_set(jid, msg="正在联网核对 %s %s…" % (part, model))
            try:
                r = sw.lookup(model, part) or {}
            except Exception as e:
                results.append({"part": part, "model": model, "ok": False, "spec": "",
                                "message": "查询失败：%s" % e})
                done += 1
                _job_set(jid, done=done)
                continue
            if r.get("found") and r.get("spec"):
                old = str(it.get("spec") or "")
                merged = sw.merge_spec(old, r.get("spec") or "")[:120]
                if merged and merged != old:
                    it["spec"] = merged
                    src = dict(it.get("spec_source") or {})
                    src.update({"from": "联网补全", "at": time.strftime("%Y-%m-%d %H:%M:%S"),
                                "query_spec": r.get("spec"), "sources": (r.get("sources") or [])[:4]})
                    it["spec_source"] = src
                    items[k] = it
                    changed = True
                    results.append({"part": part, "model": model, "ok": True, "spec": merged,
                                    "message": r.get("message") or ""})
                else:
                    results.append({"part": part, "model": model, "ok": True, "spec": "",
                                    "message": "已有规格已覆盖，无需回填"})
            else:
                results.append({"part": part, "model": model, "ok": False, "spec": "",
                                "message": r.get("message") or "未找到可靠规格"})
            done += 1
            _job_set(jid, done=done)
        if changed:
            app.save_peripheral_doc(items)
            with _LOCK:
                _DATA["periphs"] = None
                _REPORT["html"] = None
        n_ok = sum(1 for x in results if x.get("spec"))
        _job_set(jid, state="done", msg="联网补全完成：%d 条回填，%d 条未找到" % (n_ok, len(results) - n_ok),
                 result={"items": results, "filled": n_ok, "total": len(results)})
    except Exception as e:
        _job_set(jid, state="error", error="%s: %s" % (type(e).__name__, e),
                 trace=traceback.format_exc()[-800:])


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
def _periph_status_map(periphs):
    """外设条目 → 在 build_parts_status 里的行；同名同型号重复时返回 None，避免改错。"""
    pmap, dup = {}, set()
    for idx, p in enumerate(periphs or []):
        if not isinstance(p, dict):
            continue
        base = str(p.get("part", "")).split("(")[0].strip()
        label = ("%s %s" % (p.get("model", ""), p.get("spec", ""))).strip()
        key = (base, label)
        if key in pmap:
            dup.add(key)
        else:
            pmap[key] = idx
    for key in dup:
        pmap[key] = None
    return pmap


def _status_statuses(cfg, periphs):
    try:
        return _br().build_parts_status(cfg, periphs) or []
    except Exception:
        return []


def _resale_rows(cfg, periphs, prices):
    rows = []
    if cfg:
        try:
            for r in _br().estimate_resale(cfg, periphs, prices) or []:
                if isinstance(r, (list, tuple)):
                    rows.append([str(x) for x in r])
        except Exception:
            rows = []
    return rows


def _range_of(text):
    """从「≈1,200-1,800元」里读出区间数字；读不出返回 None，不硬编。"""
    nums = re.findall(r"\d[\d,]*", str(text or ""))
    if len(nums) < 2:
        return None
    try:
        return int(nums[0].replace(",", "")), int(nums[1].replace(",", ""))
    except Exception:
        return None


def _status_summary(statuses, counts, resale, target, detected_at):
    lines = ["电脑智评 · 装机进度摘要", "检测时间：%s" % (detected_at or "—")]
    if not statuses:
        lines.append("尚未检测到本机配置。")
        return "\n".join(lines)
    order = ("使用中", "在役", "已装机", "待装机", "已退役", "备用")
    parts = ["%s %d" % (k, counts.get(k, 0)) for k in order if counts.get(k)]
    lines.append("部件 %d 项：%s" % (len(statuses), "，".join(parts) if parts else "—"))
    lo = hi = 0
    has = False
    for r in resale or []:
        rg = _range_of(r[2] if len(r) > 2 else "")
        if rg:
            lo += rg[0]
            hi += rg[1]
            has = True
    if has:
        lines.append("二手残值估算：≈%s-%s元（按行情现价折算，仅供参考）" % (format(lo, ","), format(hi, ",")))
    else:
        lines.append("二手残值估算：暂无可用行情样本")
    if target:
        lines.append("待装 / 待换目标：")
        for t in target:
            lines.append("  · %s：%s → %s" % (t.get("part") or "—", t.get("current") or "—", t.get("goal") or "—"))
    else:
        lines.append("待装 / 待换目标：无")
    lines.append("在役与备用清单：")
    for p in statuses:
        lines.append("  · [%s] %s %s" % (p.get("status") or "—", p.get("part") or "", p.get("model") or ""))
    if resale:
        lines.append("二手残值明细：")
        for r in resale:
            lines.append("  · %s（%s）：%s — %s" % (r[0] if len(r) > 0 else "", r[1] if len(r) > 1 else "",
                                                r[2] if len(r) > 2 else "", r[3] if len(r) > 3 else ""))
    return "\n".join(lines)


def status_payload():
    cfg, at, _src = cfg_cached()
    prices, periphs = data_cached()
    statuses = _status_statuses(cfg, periphs)
    pmap = _periph_status_map(periphs)
    parts = []
    for s in statuses:
        try:
            part, model, st, color = str(s[0]), str(s[1]), str(s[2]), str(s[3] or "")
        except Exception:
            continue
        base = part.split("(")[0].strip()
        idx = pmap.get((base, model))
        parts.append({"part": part, "model": model, "status": st, "color": color,
                      "idx": idx if isinstance(idx, int) else None,
                      "editable": isinstance(idx, int)})
    resale = _resale_rows(cfg, periphs, prices)
    target = []
    if cfg:
        try:
            for t in _br().build_target_overview(cfg, periphs) or []:
                if isinstance(t, (list, tuple)) and len(t) >= 3:
                    target.append({"part": str(t[0]), "current": str(t[1]), "goal": str(t[2])})
        except Exception:
            target = []
    try:
        import page_actions
        counts = page_actions.status_counts(statuses)
    except Exception:
        counts = {}
    lo = hi = 0
    has_total = False
    for r in resale:
        rg = _range_of(r[2] if len(r) > 2 else "")
        if rg:
            lo += rg[0]
            hi += rg[1]
            has_total = True
    stats = {
        "total": len(parts),
        "editable": sum(1 for p in parts if p.get("editable")),
        "readonly": sum(1 for p in parts if not p.get("editable")),
        "in_use": counts.get("使用中", 0) + counts.get("在役", 0) + counts.get("已装机", 0),
        "pending": counts.get("待装机", 0),
        "retired": counts.get("已退役", 0),
        "spare": counts.get("备用", 0),
        "resale_low": lo if has_total else None,
        "resale_high": hi if has_total else None,
        "resale_count": len(resale),
        "target_count": len(target),
    }
    detected_at = _CFG.get("at") or at or ""
    summary = _status_summary(parts, counts, resale, target, detected_at)
    return {"ok": bool(cfg), "parts": parts, "resale": resale, "target": target,
            "counts": counts, "stats": stats, "summary": summary,
            "detected_at": detected_at,
            "error": "" if cfg else "尚未检测本机配置"}


def status_export_payload():
    """装机进度 + 残值参考导出为 CSV 文本（前端用 Blob 下载）。"""
    import page_actions
    cfg, _at, _src = cfg_cached()
    prices, periphs = data_cached()
    statuses = _status_statuses(cfg, periphs)
    rows = page_actions.status_rows(statuses)
    csv_status = page_actions.csv_text(page_actions.STATUS_HEADERS, rows)
    resale = _resale_rows(cfg, periphs, prices)
    csv_resale = ""
    if resale:
        rr = []
        for r in resale:
            rr.append((r[0] if len(r) > 0 else "", r[1] if len(r) > 1 else "",
                       r[2] if len(r) > 2 else "", r[3] if len(r) > 3 else ""))
        csv_resale = "\r\n二手残值参考（按行情现价折算，仅供参考）\r\n" + page_actions.csv_text(
            ("部件", "型号", "估价", "说明"), rr)
    return {"ok": True, "filename": "电脑智评-装机进度.csv",
            "csv": csv_status + csv_resale, "rows": len(rows),
            "resale_rows": len(resale)}


def set_status(index, state):
    """修改手动外设条目的装机状态（系统检测件只读）。写回用户外设文件。"""
    import page_actions
    state = str(state or "").strip()
    if state not in page_actions.PART_STATES:
        return {"ok": False, "error": "不支持的状态：%s" % state}
    try:
        i = int(index)
    except Exception:
        return {"ok": False, "error": "序号不对"}
    app = _app()
    try:
        periphs = app.load_peripheral_doc()
    except Exception as e:
        return {"ok": False, "error": "读取外设文件失败：%s" % e}
    items = [dict(x) for x in (periphs or []) if isinstance(x, dict)]
    if i < 0 or i >= len(items):
        return {"ok": False, "error": "这条状态来自系统检测结果，不能手改（可先在外设里登记实际型号）"}
    p = items[i]
    old = str(p.get("part") or "")
    try:
        p["part"] = page_actions.set_part_state(old, state)
        app.save_peripheral_doc(items)
    except Exception as e:
        return {"ok": False, "error": "保存状态失败：%s" % e}
    with _LOCK:
        _DATA["periphs"] = None
        _REPORT["html"] = None
    return {"ok": True, "index": i, "state": state, "old": old, "part": p["part"],
            "msg": "「%s」→「%s」" % (old, p["part"])}


# ------------------------------------------------------------------ 硬件数据库
TIER_CAT_TO_DB = {"cpu": "cpu", "gpu": "gpu", "mbo": "motherboard",
                  "mem": "ram", "psu": "psu", "cooler": "cooler"}
DB_CAT_LABEL = (("", "全部"), ("cpu", "处理器"), ("gpu", "显卡"), ("motherboard", "主板"),
                ("ram", "内存"), ("storage", "固态 / 硬盘"), ("psu", "电源"),
                ("cooler", "散热器"), ("case", "机箱"), ("display", "显示器"))
DB_CAT_NAMES = dict(DB_CAT_LABEL)
_EXTRA = {"rows": None}


def _tier_spec_text(cat, row):
    """把天梯行里的规格字段拼成一行摘要（详情面板里再给全量字段）。"""
    td = _tier_data()
    bits = []
    for (key, label, _w, _a) in (td.FIELDS.get(cat) or []):
        if key in ("name", "score", "rank"):
            continue
        v = row.get(key)
        if v in (None, ""):
            continue
        if key in ("base", "boost", "clock", "freq"):
            bits.append("%s %s" % (label, v))
        else:
            bits.append("%s %s" % (label, v))
    return " · ".join(bits[:5])


def _tier_catalog_rows(cat="", q=""):
    """天梯目录（2000+ 条真实型号）作为数据库的补充来源，带名次与定位分。"""
    td = _tier_data()
    data = _tier_obj()
    qn = (q or "").strip().lower()
    rows = []
    for tcat, dbcat in TIER_CAT_TO_DB.items():
        if cat and dbcat != cat:
            continue
        for r in (data.cats.get(tcat) or []):
            name = r.get("name") or ""
            if qn and qn not in name.lower():
                continue
            rows.append({"id": "tier|%s|%s" % (tcat, name), "src": "tier", "cat": dbcat,
                         "vendor": td._vendor_of(name), "model": name,
                         "series": td.CAT_LABEL.get(tcat, ""),
                         "gen": "", "release": str(r.get("year") or ""),
                         "headline": r.get("score"), "conf": "公开目录",
                         "status": "catalog", "rank": r.get("rank"),
                         "spec": _tier_spec_text(tcat, r), "notes": ""})
    return rows


def _extra_catalog_all():
    """ZOL 热门排行扩展目录（7 品类 × 约 50 条，含参考价与详情链接）。"""
    if _EXTRA["rows"] is None:
        rows = []
        try:
            app = _app()
            path = app.resource_path(os.path.join("data", "hardware_extra.json"))
            with open(path, "r", encoding="utf-8-sig") as f:
                doc = json.load(f)
            if isinstance(doc, list):
                rows = [r for r in doc if isinstance(r, dict) and r.get("name")]
        except Exception:
            rows = []
        _EXTRA["rows"] = rows
    return _EXTRA["rows"]


def _extra_catalog_rows(cat="", q=""):
    qn = (q or "").strip().lower()
    rows = []
    for i, r in enumerate(_extra_catalog_all()):
        rc = r.get("cat") or ""
        if cat and rc != cat:
            continue
        name = str(r.get("name") or "")
        brand = str(r.get("brand") or "")
        if qn and qn not in (name + " " + brand).lower():
            continue
        price = r.get("price")
        rank = r.get("rank")
        try:
            spec = "参考价 ¥%s · ZOL 热门排行 #%s" % (format(int(price), ","), rank)
        except Exception:
            spec = "ZOL 热门排行 #%s" % (rank or "—")
        rows.append({"id": "extra|%d" % i, "src": "extra", "cat": rc,
                     "vendor": brand, "model": name,
                     "series": "", "gen": "", "release": "",
                     "headline": price, "conf": "公开目录", "status": "ok",
                     "rank": rank, "spec": spec, "notes": ""})
    return rows


def db_payload(cat="", q="", limit=120, offset=0):
    app = _app()
    dbp = db_path()
    import hardware_db
    from hardware_db import query as hq
    status = {}
    try:
        status = hardware_db.db_status(dbp)
    except Exception:
        status = {"ok": False}
    all_rows = []
    try:
        rows = hq.search(dbp, limit=1000) or []
    except Exception:
        rows = []
    for r in rows:
        all_rows.append({"id": "db|" + (r.get("hardware_id") or ""), "src": "db",
                         "cat": r.get("category") or "",
                         "vendor": r.get("vendor_name") or r.get("vendor_id") or "",
                         "model": r.get("model") or "", "series": r.get("series") or "",
                         "gen": r.get("generation") or "", "release": r.get("release_date") or "",
                         "headline": r.get("headline"), "conf": r.get("confidence") or "",
                         "status": r.get("status_code") or "", "rank": None,
                         "spec": "", "notes": r.get("notes") or ""})
    try:
        all_rows.extend(_tier_catalog_rows("", ""))
    except Exception:
        pass
    try:
        all_rows.extend(_extra_catalog_rows("", ""))
    except Exception:
        pass
    counts = {}
    for r in all_rows:
        key = r.get("cat") or ""
        counts[key] = counts.get(key, 0) + 1
    cats = [{"key": k, "label": v, "count": (len(all_rows) if k == "" else counts.get(k, 0))}
            for (k, v) in DB_CAT_LABEL]
    qn = (q or "").strip().lower()
    filtered = []
    for r in all_rows:
        if cat and (r.get("cat") or "") != cat:
            continue
        if qn:
            hay = ((r.get("model") or "") + " " + (r.get("vendor") or "")).lower()
            if qn not in hay:
                continue
        filtered.append(r)
    matched = len(filtered)
    try:
        off = max(0, int(offset or 0))
    except Exception:
        off = 0
    try:
        cap = max(20, min(int(limit or 120), 3000))
    except Exception:
        cap = 120
    page = filtered[off:off + cap]
    for r in page:
        if not r.get("notes"):
            r.pop("notes", None)
    return {"ok": True, "status": status, "cats": cats, "rows": page,
            "cat": cat, "q": q, "total": matched, "shown": len(page),
            "offset": off, "limit": cap, "all_total": len(all_rows),
            "counts": counts}


def db_item(item_id):
    """单条硬件详情：db 记录给规格 + 基准成绩；天梯目录给全量参数 + 价格快照。"""
    item_id = str(item_id or "")
    if item_id.startswith("tier|"):
        parts = item_id.split("|", 2)
        if len(parts) != 3:
            return {"ok": False, "error": "记录编号不对"}
        tcat, name = parts[1], parts[2]
        td = _tier_data()
        data = _tier_obj()
        row = None
        for r in (data.cats.get(tcat) or []):
            if (r.get("name") or "") == name:
                row = r
                break
        if not row:
            return {"ok": False, "error": "天梯里没有这条记录（数据可能已随版本更新，刷新重试）"}
        row = dict(row)
        row["cat"] = tcat
        try:
            lines = td.detail_lines(row, data)
        except Exception as e:
            return {"ok": False, "error": "生成详情失败：%s" % e}
        return {"ok": True, "kind": "天梯目录", "title": name,
                "vendor": td._vendor_of(name), "cat": td.CAT_LABEL.get(tcat, ""),
                "lines": lines}
    if item_id.startswith("extra|"):
        try:
            idx = int(item_id.split("|", 1)[1])
            rows = _extra_catalog_all()
            r = rows[idx]
        except Exception:
            return {"ok": False, "error": "扩展目录里没有这条记录（数据可能已更新，刷新重试）"}
        cat_key = r.get("cat") or ""
        cat_name = DB_CAT_NAMES.get(cat_key, cat_key or "硬件")
        title = str(r.get("name") or "")
        brand = str(r.get("brand") or "—")
        price = r.get("price")
        try:
            price_txt = "¥%s" % format(int(price), ",")
        except Exception:
            price_txt = "—"
        lines = [
            "【%s】%s" % (cat_name, title),
            "厂商：%s" % brand,
            "参考价：%s（ZOL 参考报价 · %s）" % (price_txt, r.get("fetched_at") or "—"),
            "排行：ZOL 热门排行 第 %s 名" % (r.get("rank") or "—"),
            "来源：%s" % (r.get("url") or "—"),
            "",
            "说明：数据来自 ZOL 公开排行榜页面，价格为媒体参考报价，随市场波动，仅作装机与行情参考；下单前请以电商页面实时价为准。",
        ]
        return {"ok": True, "kind": "热门目录", "title": title,
                "vendor": brand, "cat": cat_name, "lines": lines}
    if item_id.startswith("db|"):
        hid = item_id[3:]
        dbp = db_path()
        from hardware_db import query as hq
        try:
            d = hq.get_hardware(dbp, hid)
        except Exception as e:
            return {"ok": False, "error": "读库失败：%s" % e}
        if not d:
            return {"ok": False, "error": "数据库里没有这条记录"}
        lines = ["【%s】%s %s" % (d.get("category"), d.get("vendor_name") or "", d.get("model") or "")]
        lines.append("")
        for k, label in (("series", "系列"), ("generation", "世代"), ("release_date", "发布"),
                         ("confidence", "置信度"), ("status", "完整度"), ("notes", "备注")):
            if d.get(k):
                lines.append("  %s：%s" % (label, d.get(k)))
        specs = d.get("specs") or {}
        if specs:
            lines.append("")
            lines.append("— 规格 —")
            for k, v in specs.items():
                if k == "hardware_id" or v in (None, ""):
                    continue
                lines.append("  %s：%s" % (k, v))
        try:
            b = hq.benchmarks_for(dbp, hid, include_test=False)
            groups = b.get("groups") or []
            if groups:
                lines.append("")
                lines.append("— 基准成绩（同一基准同一版本内比较）—")
                for g in groups[:6]:
                    for rec in (g.get("records") or [])[:2]:
                        lines.append("  %s %s（%s）：%s %s [%s]" % (
                            g.get("benchmark_name") or "", g.get("test_version") or "",
                            rec.get("test_platform") or "—", rec.get("score"),
                            g.get("unit") or "", rec.get("confidence_label") or ""))
        except Exception:
            pass
        return {"ok": True, "kind": "数据库", "title": "%s %s" % (d.get("vendor_name") or "", d.get("model") or ""),
                "vendor": d.get("vendor_name") or "", "cat": d.get("category") or "",
                "lines": lines}
    return {"ok": False, "error": "记录编号不对"}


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
        _CFG.update({"cfg": None, "at": "", "source": "", "error": ""})
        _REPORT.update({"html": None, "at": ""})


# ------------------------------------------------------------------ 窗口控制
def _dpi_aware():
    """让本进程按物理像素操作窗口。

    打包后的进程默认是 DPI 不感知的，SetWindowPos 传进去的宽高会被系统按 125% 缩放成
    0.8 倍（1460 变成 1168），窗口永远缩不到想要的尺寸。这里显式切到 per-monitor v2，
    失败再退回 system aware；只影响坐标换算，不影响 Edge 子进程。
    """
    if os.name != "nt":
        return False
    import ctypes
    u = ctypes.windll.user32
    try:
        if hasattr(u, "SetProcessDpiAwarenessContext"):
            if u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
                return True
    except Exception:
        pass
    try:
        return bool(u.SetProcessDPIAware())
    except Exception:
        return False


def _sys_scale():
    """系统 DPI 缩放比（96=100%）。进程仍不感知 DPI 时，SetWindowPos 的坐标会被系统按此缩放。"""
    if os.name != "nt":
        return 1.0
    try:
        import ctypes
        u = ctypes.windll.user32
        dpi = 0
        try:
            dpi = int(u.GetDpiForSystem())
        except Exception:
            dpi = 0
        if not dpi:
            hdc = u.GetDC(0)
            dpi = int(ctypes.windll.gdi32.GetDeviceCaps(hdc, 88)) or 96
            u.ReleaseDC(0, hdc)
        return max(0.5, min(4.0, dpi / 96.0))
    except Exception:
        return 1.0


def _app_window():
    """找本程序的 Chromium 应用窗口（标题含「电脑智评」），返回 HWND 或 0。"""
    if os.name != "nt":
        return 0
    import ctypes
    try:
        import ctypes.wintypes as wt
    except Exception:
        return 0
    u = ctypes.windll.user32
    found = []

    def _cb(hwnd, _lp):
        try:
            if not u.IsWindowVisible(hwnd):
                return True
            cls = ctypes.create_unicode_buffer(64)
            u.GetClassNameW(hwnd, cls, 64)
            if cls.value != "Chrome_WidgetWin_1":
                return True
            n = u.GetWindowTextLengthW(hwnd)
            if n <= 0:
                return True
            buf = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(hwnd, buf, n + 1)
            if "电脑智评" in (buf.value or ""):
                found.append(int(hwnd))
        except Exception:
            pass
        return True

    try:
        u.EnumWindows(ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)(_cb), 0)
    except Exception:
        return 0
    return found[0] if found else 0


def _is_maximized():
    h = _app_window()
    if not h:
        return False
    try:
        import ctypes
        return bool(ctypes.windll.user32.IsZoomed(h))
    except Exception:
        return False


def window_payload():
    return {"ok": True, "supported": os.name == "nt",
            "hwnd": _app_window(), "maximized": _is_maximized()}


def window_action(op, dpr=None):
    """最小化 / 最大化 / 还原 / 居中 / 按页面缩放对齐尺寸。窗口不在（例如浏览器直接打开）时如实回报。"""
    if os.name != "nt":
        return {"ok": False, "error": "窗口控制只在 Windows 桌面外壳里可用"}
    h = _app_window()
    if not h:
        return {"ok": False, "error": "没找到程序窗口（也可能是用浏览器直接打开的页面）"}
    try:
        import ctypes
        import ctypes.wintypes as wt
        aware = _dpi_aware()
        u = ctypes.windll.user32
        sc = 1.0 if aware else _sys_scale()   # 进程不感知 DPI 时坐标要先放大，系统再缩回去
        if op == "min":
            u.ShowWindow(h, 6)
        elif op == "max":
            u.ShowWindow(h, 3)
        elif op == "restore":
            u.ShowWindow(h, 9)
        elif op == "toggle":
            u.ShowWindow(h, 9 if u.IsZoomed(h) else 3)
        elif op == "fitcss":
            # 浏览器缩放（Ctrl +/-）会改写 CSS 视口宽度；按页面实际的 devicePixelRatio 反算物理尺寸，
            # 保证布局拿到设计宽度 1460，不会把右上角按钮裁掉。
            try:
                k = float(dpr or 0)
            except Exception:
                k = 0.0
            if not (0.5 <= k <= 4.0):
                return {"ok": False, "error": "缩放比不合理：%s" % dpr}
            r = wt.RECT()
            u.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0)
            area_w, area_h = r.right - r.left, r.bottom - r.top
            left, top = r.left, r.top
            if sc != 1.0:                      # 系统给的是逻辑坐标，换算回物理像素再算布局
                area_w, area_h = int(area_w * sc), int(area_h * sc)
                left, top = int(left * sc), int(top * sc)
            cw = int(min(max(980, 1460 * k), area_w - 16))
            chh = int(min(max(680, 920 * k), area_h - 16))
            x = left + max(0, (area_w - cw) // 2)
            y = top + max(0, (area_h - chh) // 2)
            if u.IsZoomed(h):
                u.ShowWindow(h, 9)
            u.SetWindowPos(h, 0, int(x * sc), int(y * sc), int(cw * sc), int(chh * sc),
                           0x0004 | 0x0010)
            return {"ok": True, "op": op, "size": [cw, chh], "dpr": k,
                    "maximized": _is_maximized()}
        elif op == "center":
            r = wt.RECT()
            u.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0)
            w, hh = r.right - r.left, r.bottom - r.top
            left, top = r.left, r.top
            if sc != 1.0:
                w, hh = int(w * sc), int(hh * sc)
                left, top = int(left * sc), int(top * sc)
            cw = int(min(1360, max(980, w * 0.76)))
            ch = int(min(880, max(680, hh * 0.84)))
            x = left + max(0, (w - cw) // 2)
            y = top + max(0, (hh - ch) // 2)
            u.ShowWindow(h, 9)
            u.SetWindowPos(h, 0, int(x * sc), int(y * sc), int(cw * sc), int(ch * sc), 0x0004)
        else:
            return {"ok": False, "error": "未知窗口操作 %s" % op}
    except Exception as e:
        return {"ok": False, "error": "%s: %s" % (type(e).__name__, e)}
    return {"ok": True, "op": op, "maximized": _is_maximized()}


# ------------------------------------------------------------------ 本机设置（GitHub 令牌等）
def settings_path():
    return os.path.join(data_dir(), "settings.json")


def _read_settings():
    try:
        with open(settings_path(), "r", encoding="utf-8-sig") as f:
            doc = json.load(f)
        return doc if isinstance(doc, dict) else {}
    except Exception:
        return {}


def _write_settings(doc):
    d = data_dir()
    os.makedirs(d, exist_ok=True)
    p = settings_path()
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)
    return p


def gh_token():
    """令牌优先级：本机设置 → 环境变量（与 updater 的变量名一致）。"""
    tok = str(_read_settings().get("github_token") or "").strip()
    if tok:
        return tok
    for k in ("PCINSIGHT_GH_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"):
        v = str(os.environ.get(k) or "").strip()
        if v:
            return v
    return ""


def settings_payload():
    doc = _read_settings()
    tok = str(doc.get("github_token") or "")
    masked = ""
    if tok:
        masked = (tok[:4] + "…" + tok[-4:]) if len(tok) >= 12 else "已保存"
    return {"ok": True, "has_token": bool(tok), "token_masked": masked,
            "path": settings_path(),
            "help": "受限流时在 https://github.com/settings/tokens 建一个只读令牌（无需勾选任何权限），"
                    "粘贴到「设置令牌」里保存即可，令牌只存在本机，不会上传到任何地方。"}


def save_settings(payload):
    p = payload or {}
    doc = _read_settings()
    tok = str(p.get("github_token") or "").strip()
    if tok == "__clear__":
        doc.pop("github_token", None)
    elif tok:
        if len(tok) < 20 or " " in tok:
            return {"ok": False, "error": "这个令牌看起来不对（GitHub 令牌通常 40 位以上，且不含空格）"}
        doc["github_token"] = tok
    if "gh_token_hint_seen" in p:
        doc["gh_token_hint_seen"] = bool(p.get("gh_token_hint_seen"))
    try:
        path = _write_settings(doc)
    except Exception as e:
        return {"ok": False, "error": "写入设置失败：%s" % e}
    if doc.get("github_token"):
        os.environ["PCINSIGHT_GH_TOKEN"] = doc["github_token"]
    return {"ok": True, "path": path, "has_token": bool(doc.get("github_token"))}


# ------------------------------------------------------------------ 自定义行情（用户添加的型号）
def user_prices_path():
    return os.path.join(data_dir(), "user_prices.json")


def load_user_prices():
    try:
        with open(user_prices_path(), "r", encoding="utf-8-sig") as f:
            doc = json.load(f)
        items = doc.get("items") if isinstance(doc, dict) else None
        return items if isinstance(items, list) else []
    except Exception:
        return []


def save_user_prices(items):
    d = data_dir()
    os.makedirs(d, exist_ok=True)
    p = user_prices_path()
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"items": items,
                   "updated": time.strftime("%Y-%m-%d %H:%M:%S")}, f,
                  ensure_ascii=False, indent=2)
    os.replace(tmp, p)
    return p


PRICE_CATS = (("gpu", "显卡"), ("cpu", "CPU"), ("mem", "内存"), ("ssd", "固态硬盘"),
              ("psu", "电源"), ("cooler", "散热器"), ("case", "机箱"), ("lcd", "显示器"),
              ("", "其他 / 不确定"))


def add_custom_price(name, cat="", manual=None):
    """按型号名去 ZOL 搜同款并抓参考价；抓不到时允许手动价（会明确标注口径）。"""
    name = str(name or "").strip()
    if not name or len(name) < 3:
        return {"ok": False, "error": "型号名太短，至少填 3 个字（例如「RTX 5060 Ti 16G」）"}
    cat = str(cat or "").strip()
    if cat not in dict(PRICE_CATS):
        return {"ok": False, "error": "分类不认识"}
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    item = {"name": name, "cat": cat,
            "cat_label": dict(PRICE_CATS).get(cat, "其他"),
            "cur": None, "low": None, "high": None, "trend": "新",
            "status": "用户添加", "source": "", "basis": "",
            "link": "", "live_at": "", "custom": True}
    try:
        import price_live
        url = price_live.resolve_url(name, cat, verify=True)
        if url:
            got = price_live.fetch_price(url)
            if got and got.get("price"):
                item.update({"cur": int(got["price"]), "source": "ZOL 参考报价（实时抓取）",
                             "basis": "ZOL 参考报价", "link": url,
                             "live_at": str(got.get("at") or now)})
    except Exception as e:
        item["fetch_error"] = "%s: %s" % (type(e).__name__, e)
    if item["cur"] is None and manual:
        try:
            v = int(float(str(manual).replace(",", "")))
            if 20 <= v <= 500000:
                item.update({"cur": v, "source": "用户手动录入",
                             "basis": "手动录入", "live_at": now})
            else:
                return {"ok": False, "error": "手动价格不像真实数字（20 ~ 500000 元之间）"}
        except Exception:
            return {"ok": False, "error": "手动价格不是数字"}
    if item["cur"] is None:
        return {"ok": False,
                "error": "没在 ZOL 搜到「%s」的报价。可能是型号写法不同（可先在硬件天梯 / 数据库里搜到准确名称），"
                         "也可以直接填一个手动参考价再添加。" % name}
    items = [x for x in load_user_prices() if str(x.get("name")) != name]
    items.append(item)
    save_user_prices(items)
    return {"ok": True, "item": item, "total": len(items)}


def del_custom_price(name):
    name = str(name or "").strip()
    items = load_user_prices()
    keep = [x for x in items if str(x.get("name")) != name]
    if len(keep) == len(items):
        return {"ok": False, "error": "没有这条自定义行情"}
    save_user_prices(keep)
    return {"ok": True, "total": len(keep)}


def tier_payload(cat="cpu", q="", vendor="", limit=800):
    td = _tier_data()
    data = _tier_obj()
    fields = [{"key": k, "label": lab, "w": w, "a": a}
              for (k, lab, w, a) in td.FIELDS.get(cat) or []]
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
    try:
        cap = max(50, min(int(limit or 800), 1200))
    except Exception:
        cap = 800
    for r in picked[:cap]:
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
def _tier_hit(model, cat):
    """按型号名在天梯里找同款，返回公开榜单成绩（不是本机实测）。找不到给 None。"""
    model = str(model or "")
    if not model or cat not in ("cpu", "gpu"):
        return None
    def norm(x):
        x = str(x or "")
        for junk in ("(R)", "(TM)", "(r)", "(tm)", " Processor", " processor", " 8-Core", " 16-Core",
                     " 24-Core", " 32-Core", " 20-Core", " 12-Core", " 6-Core", " 4-Core", " 10-Core", " 14-Core"):
            x = x.replace(junk, "")
        x = x.replace("Intel Core ", "Intel ").replace("AMD ", "")
        return " ".join(x.split()).lower()
    nm = norm(model)
    best = None
    try:
        data = _tier_obj()
        rows = data.cats.get(cat) or []
    except Exception:
        return None
    for r in rows:
        rn = norm(r.get("name"))
        if not rn:
            continue
        if nm == rn or nm.startswith(rn + " ") or (" " + rn + " ") in (" " + nm + " "):
            if best is None or len(rn) > len(best[0]):
                best = (rn, r)
    if not best:
        return None
    r = best[1]
    try:
        td = _tier_data()
        label = td.SCORE_LABEL.get(cat, "定位分")
        total = len(rows)
        return {"score": r.get("score"), "label": label, "rank": r.get("rank"),
                "total": total, "name": r.get("name"), "cat": cat,
                "updated": getattr(data, "updated_at", "")}
    except Exception:
        return None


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


def _perf_analysis(side, label):
    """把一侧的数据压成一句可核对的结论（不编造分数，只说样本位置）。"""
    if not isinstance(side, dict) or side.get("my") is None:
        return ""
    n = side.get("n") or 0
    rank = side.get("rank")
    beat = side.get("beat")
    gap = side.get("gap")
    pos = side.get("pos") or ""
    bits = ["%s %s 分（%s）" % (label, num_or_dash(side.get("my")), side.get("bench") or "公开基准")]
    if rank and n:
        bits.append("在同一基准、同版本的 %d 条公开样本里排第 %d" % (n, rank))
    if beat is not None:
        bits.append("超过 %.1f%% 的样本" % float(beat) if isinstance(beat, (int, float)) else "")
    if gap is not None:
        bits.append("距最强样本还差 %.1f%%" % float(gap))
    if pos:
        bits.append(pos)
    return "；".join([b for b in bits if b])


def num_or_dash(v):
    try:
        f = float(v)
    except Exception:
        return "—"
    return ("%.1f" % f).rstrip("0").rstrip(".") if abs(f) < 1000 else "{:,.0f}".format(f)


PERF_STANDARDS = [
    {"k": "处理器", "t": "PassMark CPU Mark 公开成绩",
     "d": "单核 / 多核分项，同一测试版本内比较；不同版本不混算。样本含桌面主流型号，排名按同项目内位置给出。"},
    {"k": "显卡", "t": "3DMark Time Spy / Steel Nomad 图形分",
     "d": "以 2560×1440 为默认分辨率口径；光追分与光栅分分开看，不合成一个「综合分」。"},
    {"k": "内存", "t": "容量 + 频率 + 通道",
     "d": "先看总量是否够用（游戏 16G 起、AI 生图 32G 起），再看是否双通道满配与频率档位。"},
    {"k": "硬盘", "t": "顺序读写 + 系统盘余量",
     "d": "系统盘剩余低于 10% 会拖慢读写与更新；机械盘只作仓库盘，不作系统盘。"},
    {"k": "整机", "t": "核心评分（0~10）",
     "d": "CPU / 显卡 / 内存 / 硬盘四项分数取等权简单平均，缺项或未评级的项不参与；分数用于横向比较，不等于游戏帧数。"},
]


def perf_payload():
    app = _app()
    cfg, _, source = cfg_cached()
    if not cfg:
        err = _CFG.get("error") or ""
        return {"ok": False,
                "error": ("尚未检测本机配置" + ("（上次检测失败：%s）" % err if err else ""))}
    dbp = db_path()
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
    cpu = _perf_side(ev.get("cpu"))
    gpu = _perf_side(ev.get("gpu"))
    for side, cat in ((cpu, "cpu"), (gpu, "gpu")):
        if side and side.get("my") is None:
            side["tier"] = _tier_hit(side.get("model"), cat)
    return {"ok": True, "dates": dates,
            "resolution": ev.get("resolution") or "",
            "usage": ev.get("usage") or "",
            "completeness": ev.get("completeness") or {},
            "cpu": cpu, "gpu": gpu,
            "analysis": {"cpu": _perf_analysis(cpu, "处理器"),
                         "gpu": _perf_analysis(gpu, "显卡")},
            "standards": PERF_STANDARDS,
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
            err = str(getattr(app, "LAST_DETECT_ERROR", "") or "检测没有返回配置")
            with _LOCK:
                _CFG.update(error=err, source="failed")
            return _job_set(jid, state="error", error="检测失败：%s" % err)
        at = time.strftime("%Y-%m-%d %H:%M:%S")
        with _LOCK:
            _CFG.update(cfg=cfg, at=at, source="detect", error="")
            _REPORT["html"] = None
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


def _run_update_job(jid, token=""):
    """页面里点「立即更新」：后台查 + 下载 + 校验 + 热覆盖，不阻塞其它页面。"""
    try:
        import updater
        if token:
            os.environ["PCINSIGHT_GH_TOKEN"] = token
        cur = str(getattr(_app(), "VERSION", "") or "")
        exe = updater.current_exe()
        if not exe:
            raise RuntimeError("当前是源码运行，没有可覆盖的 exe；请用安装版")
        _job_set(jid, state="run", msg="正在检查并下载…", done=0, total=0)

        def _prog(done, total):
            pct = int((done or 0) * 100 / total) if total else 0
            _job_set(jid, done=int(done or 0), total=int(total or 0),
                     msg=("已下载 %d%%" % pct) if total else "下载中…")

        res = updater.update(cur, exe, progress=_prog)
        msg = res.get("message") or ""
        if res.get("updated"):
            msg += "（重启程序后生效，旧文件保留为 .old）"
        _job_set(jid, state="done", msg=msg, result=res, done=1, total=1)
    except Exception as e:
        _job_set(jid, state="error", error="%s: %s" % (type(e).__name__, e))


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
    if path == "/api/status_export":
        return 200, status_export_payload()
    if path == "/api/db":
        return 200, db_payload(q1("cat"), q1("q"), q1("limit", "120") or "120",
                               q1("offset", "0") or "0")
    if path == "/api/db_item":
        return 200, db_item(q1("id"))
    if path == "/api/window":
        return 200, window_payload()
    if path == "/api/settings":
        return 200, settings_payload()
    if path == "/api/tier":
        return 200, tier_payload(q1("cat", "cpu") or "cpu", q1("q"), q1("vendor"),
                                 q1("limit", "800") or "800")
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
            tok = gh_token()
            if tok:
                os.environ["PCINSIGHT_GH_TOKEN"] = tok
            mode = str((payload or {}).get("mode") or "check")
            if mode == "apply":
                jid = _job_new("update")
                _spawn(lambda j: _run_update_job(j, tok), jid)
                return 200, {"ok": True, "job": jid}
            cur = str(getattr(_app(), "VERSION", "") or "")
            info = updater.check(cur, with_asset=True)
            return 200, {"ok": bool(info.get("ok")), "info": info, "current": cur,
                         "message": info.get("message") or "",
                         "error": info.get("message") if not info.get("ok") else "",
                         "has_token": bool(tok)}
        except Exception as e:
            return 200, {"ok": False, "error": "%s: %s" % (type(e).__name__, e),
                         "has_token": bool(gh_token())}
    if path == "/api/action/window":
        _pl = payload or {}
        return 200, window_action(str(_pl.get("op") or "toggle"), _pl.get("dpr"))
    if path == "/api/action/settings":
        return 200, save_settings(payload or {})
    if path == "/api/action/price_add":
        p = payload or {}
        return 200, add_custom_price(p.get("name"), p.get("cat"), p.get("manual_price"))
    if path == "/api/action/price_del":
        return 200, del_custom_price((payload or {}).get("name"))
    if path == "/api/action/status_set":
        pl = payload or {}
        return 200, set_status(pl.get("i"), pl.get("state"))
    if path == "/api/action/periph_add":
        return 200, add_periph(payload or {})
    if path == "/api/action/periph_del":
        return 200, del_periph(payload or {})
    if path == "/api/action/periph_lookup":
        return 200, periph_lookup(payload or {})
    if path == "/api/action/periph_apply":
        return 200, periph_apply(payload or {})
    if path == "/api/action/periph_enrich":
        jid = _job_new("enrich")
        _spawn(lambda j: _run_enrich_job(j, bool((payload or {}).get("only_unrated"))), jid)
        return 200, {"ok": True, "job": jid}
    return 404, {"ok": False, "error": "未知动作 %s" % path}
