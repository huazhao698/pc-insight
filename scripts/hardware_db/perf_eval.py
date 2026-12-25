# -*- coding: utf-8 -*-
"""性能评估与规则型瓶颈分析（PC-DEV-004）。

所有比较严格限定在同一个 benchmark_id + test_version 内；
不同软件、不同版本、不同 API 的分数不合并，也不相加成“综合分”。
无正式成绩时输出“未知”，不用规格参数或型号推断代替实测。
"""
import sqlite3

from . import query

CPU_FAMILIES = [
    ("single", "CPU 单核", ["pm-cpu-single", "cb-r23-single", "gb6-single"]),
    ("multi", "CPU 多核", ["pm-cpu-multi", "cb-r23-multi", "gb6-multi"]),
]
GPU_FAMILIES = [
    ("graphics", "GPU 图形", ["pm-gpu-g3d", "3dmark-timespy-graphics", "3dmark-steel-nomad"]),
    ("compute", "GPU 计算", ["pm-gpu-compute"]),
]
FAMILY_IDS = {k: ids for k, _, ids in CPU_FAMILIES + GPU_FAMILIES}

USAGES = ["日常办公", "多任务办公", "游戏", "视频剪辑", "三维设计", "AI 创作与推理"]


def _conn(path):
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    return c


def _defn(conn, bid):
    row = conn.execute("SELECT * FROM benchmark_definitions WHERE benchmark_id=?", (bid,)).fetchone()
    return dict(row) if row else None


def _primary_record(conn, hid, bid, version):
    rows = [dict(r) for r in conn.execute(
        "SELECT score, test_platform, conditions, source_id, collected_at, published_at, "
        "confidence, result_type, notes FROM benchmark_results "
        "WHERE hardware_id=? AND benchmark_id=? AND test_version=? AND is_test=0 "
        "ORDER BY CASE result_type WHEN 'measured' THEN 0 WHEN 'public_benchmark' THEN 1 ELSE 2 END, "
        "CASE confidence WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, collected_at DESC",
        (hid, bid, version))]
    return rows[0] if rows else None


def _sample(conn, bid, version, category):
    """同一基准+版本内，每个型号只取一条主记录，避免同型号多平台重复占位。"""
    rows = conn.execute(
        "SELECT b.hardware_id, h.model, b.score FROM benchmark_results b "
        "JOIN hardware h ON h.hardware_id=b.hardware_id "
        "WHERE b.benchmark_id=? AND b.test_version=? AND b.is_test=0 AND h.category=?",
        (bid, version, category)).fetchall()
    by_hw = {}
    for r in rows:
        by_hw.setdefault(r["hardware_id"], {"model": r["model"], "score": float(r["score"])})
    return [dict(v, hardware_id=k) for k, v in by_hw.items()]


def _stats(sample, my_id, direction):
    if not sample:
        return None
    ordered = sorted(sample, key=lambda x: x["score"], reverse=(direction == "higher"))
    me = next((x for x in ordered if x["hardware_id"] == my_id), None)
    if not me:
        return {"sample_size": len(ordered), "records": ordered, "me": None}
    better = [x for x in ordered if (x["score"] > me["score"] if direction == "higher"
                                     else x["score"] < me["score"])]
    worse = [x for x in ordered if (x["score"] < me["score"] if direction == "higher"
                                    else x["score"] > me["score"])]
    n = len(ordered)
    rank = 1 + len(better)
    beat = round(100.0 * len(worse) / n, 1) if n else 0.0
    best, worst = ordered[0], ordered[-1]
    median = _median([x["score"] for x in ordered])
    gap_best = round(100.0 * (me["score"] - best["score"]) / best["score"], 1)
    return {
        "sample_size": n, "records": ordered, "me": me, "rank": rank,
        "beat_pct": beat, "median": median,
        "best": best, "worst": worst, "gap_to_best_pct": gap_best,
        "position_label": "样本第 %d/%d（高于其余 %d 款）" % (rank, n, len(worse)),
    }


def _median(values):
    s = sorted(values)
    n = len(s)
    if n == 0:
        return None
    if n % 2:
        return s[n // 2]
    return round((s[n // 2 - 1] + s[n // 2]) / 2.0, 1)


def _family_eval(conn, hid, category, family_key, label, candidate_ids, live=None):
    """单个基准家族评估。

    live：在线刷新得到的同项目成绩 {"scores": {hid: {bid: 分数}}, ...}。
    联网取得的分数会覆盖样本里同项目、同型号的记录（含本机型号），
    这样「相对位置」用的是最新公开值；本次未取得在线值的型号继续用本机库记录，
    两者混用情况在 live_sample_size 里如实计数，界面据此说明。
    """
    live_scores = (live or {}).get("scores") or {}
    live_models = (live or {}).get("models") or {}
    live_at = (live or {}).get("at") or ""
    benchmarks = []
    any_data = False
    for bid in candidate_ids:
        defn = _defn(conn, bid)
        if not defn:
            continue
        sample = _sample(conn, bid, defn["test_version"], category)
        rec = _primary_record(conn, hid, bid, defn["test_version"])
        live_n = 0
        for row in sample:
            sc = (live_scores.get(row["hardware_id"]) or {}).get(bid)
            if sc:
                row["local_score"] = row["score"]
                row["score"] = float(sc)
                row["live"] = True
                live_n += 1
        my_live = (live_scores.get(hid) or {}).get(bid)
        live_entry = None
        if my_live:
            base = float(rec["score"]) if rec else None
            live_entry = {
                "score": float(my_live), "at": live_at,
                "url": (live_models.get(hid) or {}).get("url"),
                "local_score": base,
                "delta_pct": (round(100.0 * (float(my_live) - base) / base, 2)
                              if base else None),
            }
            if rec:
                rec = dict(rec, score=float(my_live),
                           notes="在线刷新（%s）" % live_at if live_at else "在线刷新")
            else:
                rec = {"score": float(my_live), "source_id": "src-live-passmark",
                       "collected_at": live_at[:10], "notes": "在线刷新（数据库原无该型号正式成绩）"}
        stats = _stats(sample, hid, defn.get("score_direction", "higher")) if sample else None
        entry = {
            "benchmark_id": bid, "name": defn["name"], "test_item": defn["test_item"],
            "unit": defn["unit"], "test_version": defn["test_version"],
            "score_direction": defn.get("score_direction", "higher"),
            "test_conditions": defn.get("test_conditions"),
            "sample_size": len(sample), "my_score": float(rec["score"]) if rec else None,
            "my_record": rec, "stats": stats, "live": live_entry,
            "live_sample_size": live_n,
        }
        if stats and stats.get("me"):
            any_data = True
            entry["confidence"] = _score_confidence(rec, stats["sample_size"])
        elif rec:
            entry["confidence"] = "low"
            entry["note"] = "该型号有成绩，但同项目样本不足，无法计算相对位置"
        else:
            entry["confidence"] = "unknown"
        benchmarks.append(entry)
    available = [b for b in benchmarks if b["my_score"] is not None]
    primary = next((b for b in available if b["benchmark_id"].startswith("pm-")),
                   available[0] if available else None)
    return {
        "key": family_key, "label": label,
        "status": "ok" if (primary and primary.get("stats") and primary["stats"].get("me"))
        else ("partial" if available else "unknown"),
        "benchmarks": benchmarks, "primary": primary,
        "reason": None if available else "该类别暂无正式基准成绩，保持未知，未用规格参数推算",
    }


def _score_confidence(rec, n):
    if not rec:
        return "unknown"
    base = {"high": 2, "medium": 1, "low": 0}.get(rec.get("confidence"), 0)
    if n < 3:
        return "low"
    if n < 8 and base > 0:
        return "medium" if base == 2 else "low"
    return {2: "high", 1: "medium", 0: "low"}[base]


def _evaluate(path, hardware_id, category, families, live=None):
    if not hardware_id:
        return {"status": "unknown", "category": category, "model": None,
                "reason": "未匹配到数据库型号", "families": []}
    hw = query.get_hardware(path, hardware_id)
    if not hw or hw.get("category") != category:
        return {"status": "unknown", "category": category, "model": None,
                "reason": "数据库中没有该型号", "families": []}
    conn = _conn(path)
    try:
        out_families = [_family_eval(conn, hardware_id, category, k, label, ids, live)
                        for k, label, ids in families]
    finally:
        conn.close()
    with_data = sum(1 for f in out_families if f["status"] != "unknown")
    return {
        "status": "ok" if with_data == len(out_families) else ("partial" if with_data else "unknown"),
        "category": category, "hardware_id": hardware_id, "model": hw["model"],
        "vendor": hw.get("vendor_name"), "families": out_families,
        "families_with_data": with_data, "families_total": len(out_families),
        "specs": hw.get("specs") or {}, "missing_specs": hw.get("missing_fields") or [],
        "source_name": hw.get("source_name"), "source_url": hw.get("source_url"),
    }


def evaluate_cpu(path, hardware_id, live=None):
    return _evaluate(path, hardware_id, "cpu", CPU_FAMILIES, live)


def evaluate_gpu(path, hardware_id, live=None):
    return _evaluate(path, hardware_id, "gpu", GPU_FAMILIES, live)


def data_dates(path):
    """本机库基准成绩的采集日期范围（界面用来标「数据截至」）。"""
    try:
        conn = _conn(path)
        try:
            row = conn.execute(
                "SELECT MIN(collected_at) AS lo, MAX(collected_at) AS hi, COUNT(*) AS n "
                "FROM benchmark_results WHERE is_test=0 AND benchmark_id LIKE 'pm-%'"
            ).fetchone()
        finally:
            conn.close()
        if row and row["n"]:
            return {"min": row["lo"] or "", "max": row["hi"] or "", "count": row["n"],
                    "at": row["hi"] or ""}
    except Exception:
        pass
    return {"min": "", "max": "", "count": 0, "at": ""}


def _family_of(result, key):
    return next((f for f in result.get("families", []) if f["key"] == key), None)


def _primary_stats(result, key):
    fam = _family_of(result, key)
    if not fam or not fam.get("primary"):
        return None
    return fam["primary"].get("stats")


def _source_list(entry):
    rec = entry.get("my_record") if entry else None
    if not rec:
        return []
    return [{"source_id": rec.get("source_id"), "url": rec.get("url"),
             "note": rec.get("notes")}]


def _bench_sources(path, result, key):
    """取当前主基准成绩对应的来源（用于可追溯展示）。"""
    fam = _family_of(result, key)
    if not fam or not fam.get("primary") or not fam["primary"].get("my_record"):
        return []
    rec = fam["primary"]["my_record"]
    conn = _conn(path)
    try:
        s = conn.execute("SELECT name, url, license_note FROM sources WHERE source_id=?",
                         (rec["source_id"],)).fetchone()
        return [dict(s)] if s else []
    finally:
        conn.close()


def _rule(rid, title, status, severity, conclusion, evidence, sources, confidence,
          false_positive):
    return {"id": rid, "title": title, "status": status, "severity": severity,
            "conclusion": conclusion, "evidence": evidence, "sources": sources,
            "confidence": confidence, "false_positive": false_positive}


def _ram_info(cfg):
    ram = (cfg or {}).get("ram") or {}
    sticks = ram.get("sticks") or []
    types = sorted({int(s.get("memory_type") or 0) for s in sticks})
    gen = None
    if types:
        t = types[0]
        gen = "DDR5" if t >= 30 else ("DDR4" if t >= 20 else "DDR3")
    mhz = max([int(s.get("configured_mhz") or s.get("speed_mhz") or 0) for s in sticks] or [0])
    return {"total_gb": ram.get("total_gb"), "sticks": len(sticks), "channels": len(sticks),
            "type": gen, "mhz": mhz or None}


def _storage_info(cfg):
    disks = (cfg or {}).get("disks") or []
    if not disks:
        return {"type": None, "count": 0, "model": None, "health": None,
                "op_status": None, "volumes": [], "tight": None}
    bus = (disks[0].get("bus_type") or "").upper()
    media = (disks[0].get("media_type") or "").upper()
    if "HDD" in media:
        t = "HDD"
    elif "NVME" in bus or "NVME" in media:
        t = "NVMe SSD"
    elif "SSD" in media or "SSD" in bus:
        t = "SATA SSD"
    else:
        t = "未知"
    health = next(((d.get("health") or "").strip() for d in disks
                   if (d.get("health") or "").strip() and d.get("health") != "未知"), None)
    op_status = next(((d.get("op_status") or "").strip() for d in disks
                      if (d.get("op_status") or "").strip()), None)
    volumes = []
    for p in (cfg or {}).get("partitions") or []:
        size, free = p.get("size_gb"), p.get("free_gb")
        if isinstance(size, (int, float)) and size > 0 and isinstance(free, (int, float)):
            free = max(float(free), 0.0)
            volumes.append({"drive": p.get("drive"), "size_gb": float(size),
                            "free_gb": free, "free_pct": round(100.0 * free / size, 1)})
    tight = min(volumes, key=lambda v: v["free_pct"]) if volumes else None
    return {"type": t, "count": len(disks), "model": disks[0].get("model"),
            "health": health, "op_status": op_status,
            "volumes": volumes, "tight": tight}


def _vram_gb(vb):
    """显存字节数 → 标称容量（整数 GB）；与 core.contract.vram_gb 同一规则。

    本模块为保持对 core 无依赖（与 Go 版对应）独立实现，两条路径的一致性
    由 tests/test_report_gpu_vram.py 交叉校验。
    """
    try:
        vb = float(vb)
    except (TypeError, ValueError):
        return None
    if vb <= 0:
        return None
    gb = vb / (1024 ** 3)
    if gb < 0.5:
        return None
    return int(round(gb))


def _gpu_info(cfg):
    gpus = (cfg or {}).get("gpu") or []
    if not gpus:
        return {"name": None, "vram_gb": None, "discrete": False}
    g = gpus[0]
    name = g.get("name") or ""
    vram = g.get("vram_bytes")
    igpu = any(k in name.lower() for k in ("uhd graphics", "iris", "vega", "radeon graphics"))
    return {"name": name, "vram_gb": _vram_gb(vram),
            "discrete": not igpu}


def _scenario(name, fit, basis, limits, confidence="low"):
    return {"name": name, "fit": fit, "basis": basis, "limits": limits,
            "confidence": confidence,
            "caveat": "通用基准只用于同项目相对比较，不能证明具体软件/游戏的实际帧率或体验"}


def evaluate_config(path, cfg, usage=None, resolution="2560×1440", live=None):
    cfg = cfg or {}
    cpu_name = ((cfg.get("cpu") or {}).get("name") or "").strip()
    gpus = cfg.get("gpu") or []
    gpu_name = ((gpus[0] or {}).get("name") or "").strip() if gpus else ""
    gpu_entry = gpus[0] if gpus else None
    gpu_match = {"matched": False}
    # 检测结果可能把虚拟显示器/远程显卡排在独显前面；优先选能在库中精确匹配的那一张
    for g in gpus:
        name = (g.get("name") or "").strip()
        if not name:
            continue
        m = query.find_detected(path, name, "gpu")
        if m.get("matched"):
            gpu_match, gpu_name, gpu_entry = m, name, g
            break
    else:
        if gpu_name:
            gpu_match = query.find_detected(path, gpu_name, "gpu")
    cpu_match = query.find_detected(path, cpu_name, "cpu") if cpu_name else {"matched": False}
    cpu = evaluate_cpu(path, cpu_match.get("hardware_id"), live) if cpu_match.get("matched") else {
        "status": "unknown", "category": "cpu", "model": cpu_name or None,
        "reason": cpu_match.get("reason", "未检测到 CPU"), "families": []}
    gpu = evaluate_gpu(path, gpu_match.get("hardware_id"), live) if gpu_match.get("matched") else {
        "status": "unknown", "category": "gpu", "model": gpu_name or None,
        "reason": gpu_match.get("reason", "未检测到独立 GPU"), "families": []}
    ram = _ram_info(cfg)
    storage = _storage_info(cfg)
    gpu_info = _gpu_info({"gpu": [gpu_entry]} if gpu_entry else cfg)

    completeness = [
        {"key": "cpu_single", "label": "CPU 单核基准", "ok": bool(_primary_stats(cpu, "single"))},
        {"key": "cpu_multi", "label": "CPU 多核基准", "ok": bool(_primary_stats(cpu, "multi"))},
        {"key": "gpu_graphics", "label": "GPU 图形基准", "ok": bool(_primary_stats(gpu, "graphics"))},
        {"key": "gpu_compute", "label": "GPU 计算基准", "ok": bool(_primary_stats(gpu, "compute"))},
        {"key": "ram", "label": "内存容量/通道/频率", "ok": bool(ram["total_gb"] and ram["sticks"])},
        {"key": "storage", "label": "存储设备类型", "ok": storage["type"] not in (None, "未知")},
    ]
    ok_n = sum(1 for x in completeness if x["ok"])

    single = _primary_stats(cpu, "single")
    multi = _primary_stats(cpu, "multi")
    graphics = _primary_stats(gpu, "graphics")
    compute = _primary_stats(gpu, "compute")
    cpu_src = _bench_sources(path, cpu, "multi")
    gpu_src = _bench_sources(path, gpu, "graphics")

    rules = []
    # 1) CPU 单核
    if single:
        rule_status = "data"
        if single["beat_pct"] < 25:
            rules.append(_rule(
                "cpu_single_weak", "CPU 单核性能可能偏弱", "data_supported", "medium",
                "当前 CPU 单核成绩处于同项目样本后 25%，在单线程敏感的办公、游戏与部分创作场景可能成为限制。",
                ["单核 %.0f，%s，超过样本 %.1f%%" %
                 (single["me"]["score"], single["position_label"], single["beat_pct"])],
                cpu_src, "low",
                ["PassMark 聚合平均不等于具体软件/游戏的单线程表现", "样本量小或平台不受控会影响位置"]))
        else:
            rules.append(_rule(
                "cpu_single_ok", "CPU 单核未发现数据支持的限制", "data_supported", "info",
                "当前 CPU 单核处于样本中游或以上，没有数据支持它构成主要瓶颈。",
                ["单核 %.0f，%s" % (single["me"]["score"], single["position_label"])],
                cpu_src, "low", ["仍可能受具体软件调度、内存延迟影响"]))
    else:
        rules.append(_rule(
            "cpu_single_unknown", "CPU 单核数据不足", "unknown", "info",
            "数据库没有当前 CPU 的单核正式成绩，暂时无法判断单核性能限制。",
            ["没有 pm-cpu-single / cb-r23-single / gb6-single 的正式成绩"],
            [], "unknown", ["不能用核心数、频率或型号代替实测单核性能"]))

    # 2) CPU 多核
    if multi:
        if multi["beat_pct"] < 25:
            rules.append(_rule(
                "cpu_multi_weak", "CPU 多核性能可能偏弱", "data_supported", "medium",
                "当前 CPU 多核成绩处于同项目样本后 25%，多任务、视频编码、三维渲染可能受限。",
                ["多核 %.0f，%s，超过样本 %.1f%%" %
                 (multi["me"]["score"], multi["position_label"], multi["beat_pct"])],
                cpu_src, "low",
                ["不同软件对多核利用率差异大，PassMark 多核不等于具体渲染器耗时"]))
        else:
            rules.append(_rule(
                "cpu_multi_ok", "CPU 多核未发现数据支持的限制", "data_supported", "info",
                "当前 CPU 多核处于样本中游或以上，没有数据支持它构成主要瓶颈。",
                ["多核 %.0f，%s" % (multi["me"]["score"], multi["position_label"])],
                cpu_src, "low", ["具体软件的多核加速比不同"]))
    else:
        rules.append(_rule(
            "cpu_multi_unknown", "CPU 多核数据不足", "unknown", "info",
            "数据库没有当前 CPU 的多核正式成绩，暂时无法判断多核性能限制。",
            ["没有 pm-cpu-multi / cb-r23-multi / gb6-multi 的正式成绩"],
            [], "unknown", ["不能用核心数/线程数推算多核性能"]))

    # 3) GPU 图形
    if graphics:
        if graphics["beat_pct"] < 25 or graphics["gap_to_best_pct"] <= -40:
            rules.append(_rule(
                "gpu_graphics_weak", "GPU 图形性能可能偏弱", "data_supported", "medium",
                "当前 GPU 图形成绩在同项目样本中靠后，或与最好样本差距超过 40%，游戏、三维视口可能受限。",
                ["G3D %.0f，%s，落后最好样本 %.1f%%" %
                 (graphics["me"]["score"], graphics["position_label"],
                  abs(graphics["gap_to_best_pct"]))],
                gpu_src, "low",
                ["G3D 是合成测试，不能直接换算成具体游戏 FPS", "分辨率、画质、驱动和 CPU 都会改变实际表现"]))
        else:
            rules.append(_rule(
                "gpu_graphics_ok", "GPU 图形未发现数据支持的限制", "data_supported", "info",
                "当前 GPU 图形成绩处于样本中游或以上，没有数据支持它构成主要瓶颈。",
                ["G3D %.0f，%s" % (graphics["me"]["score"], graphics["position_label"])],
                gpu_src, "low", ["合成分不等于具体游戏帧率"]))
    else:
        reason = "未检测到可匹配的独立 GPU" if not gpu_info["discrete"] else "数据库没有当前 GPU 的图形正式成绩"
        rules.append(_rule(
            "gpu_graphics_unknown", "GPU 图形数据不足", "unknown", "info",
            "无法用正式图形成绩判断当前 GPU 的图形性能限制。",
            [reason], [], "unknown",
            ["显存容量、位宽、核心数只能作为规格信息，不能代替图形性能"]))

    # 4) CPU/GPU 相对平衡（只在双方都有同项目相对位置时）
    if single and multi and graphics:
        delta = round(graphics["beat_pct"] - multi["beat_pct"], 1)
        if delta >= 35:
            rules.append(_rule(
                "balance_cpu_weak", "CPU 相对 GPU 偏弱，可能限制显卡发挥", "data_supported", "low",
                "GPU 图形样本位置明显高于 CPU 多核样本位置，在 CPU 密集的游戏中可能先触发 CPU 限制。",
                ["GPU 超过样本 %.1f%%，CPU 多核超过样本 %.1f%%，差 %.1f 个百分点" %
                 (graphics["beat_pct"], multi["beat_pct"], delta)],
                gpu_src + cpu_src, "low",
                ["两个基准样本不同、测试内容不同，百分位差不能直接换算成瓶颈程度"]))
        elif delta <= -35:
            rules.append(_rule(
                "balance_gpu_weak", "GPU 相对 CPU 偏弱，图形场景可能先受限", "data_supported", "low",
                "CPU 多核样本位置明显高于 GPU 图形样本位置，高分辨率/高画质下 GPU 可能先成为限制。",
                ["CPU 多核超过样本 %.1f%%，GPU 超过样本 %.1f%%" %
                 (multi["beat_pct"], graphics["beat_pct"])],
                gpu_src + cpu_src, "low",
                ["不同分辨率与画质会改变 GPU 压力，不能仅凭百分位判定"]))
        else:
            rules.append(_rule(
                "balance_ok", "CPU/GPU 相对位置未显示明显失衡", "data_supported", "info",
                "CPU 多核与 GPU 图形的样本位置差距小于 35 个百分点，没有数据支持明显的单向瓶颈。",
                ["CPU 多核 %.1f%%，GPU 图形 %.1f%%" % (multi["beat_pct"], graphics["beat_pct"])],
                gpu_src + cpu_src, "low", ["用途、分辨率和软件差异仍可能造成局部瓶颈"]))
    else:
        rules.append(_rule(
            "balance_unknown", "CPU/GPU 平衡无法判断", "unknown", "info",
            "缺少 CPU 或 GPU 的正式成绩，不能判断两者是否失衡。",
            ["需要同时具备 CPU 多核与 GPU 图形同项目成绩"], [], "unknown",
            ["不能仅凭型号档次或价格判断平衡"]))

    # 5) 内存容量
    total = ram["total_gb"]
    if not total:
        rules.append(_rule("ram_unknown", "内存容量未知", "unknown", "info",
                           "检测结果没有内存总容量，无法判断容量限制。", ["ram.total_gb 缺失"],
                           [], "unknown", ["需重新检测内存"]))
    elif total < 16:
        rules.append(_rule("ram_low", "内存容量可能存在限制", "inferred", "high",
                           "内存 %.0fGB 低于现代多任务/游戏/创作的常见舒适线，可能在多开、大型项目时受限。" % total,
                           ["总容量 %.0fGB，%d 条" % (total, ram["sticks"])], [], "medium",
                           ["轻量办公未必触发容量上限；需结合实际占用判断"]))
    elif total < 32:
        rules.append(_rule("ram_mid", "内存容量对重负载可能偏紧", "inferred", "medium",
                           "内存 %.0fGB 可满足多数日常与游戏，但视频剪辑、三维和本地 AI 的大项目可能吃紧。" % total,
                           ["总容量 %.0fGB，%d 条" % (total, ram["sticks"])], [], "medium",
                           ["是否受限取决于具体工程规模与后台程序，不能仅凭容量判定"]))
    else:
        rules.append(_rule("ram_ok", "内存容量未显示明显不足", "inferred", "info",
                           "内存 %.0fGB 达到常见 32GB 档位，没有规格层面的明显容量短板。" % total,
                           ["总容量 %.0fGB，%d 条" % (total, ram["sticks"])], [], "medium",
                           ["容量充足不等于带宽/延迟足够"]))

    # 6) 内存通道
    if ram["sticks"] and ram["sticks"] < 2:
        sev = "medium" if not gpu_info["discrete"] else "low"
        rules.append(_rule("ram_single_channel", "内存可能处于单通道", "inferred", sev,
                           "只检测到 1 条内存，单通道会降低内存带宽；核显与部分 CPU 密集任务更明显。",
                           ["内存条数 %d，类型 %s" % (ram["sticks"], ram["type"] or "未知")], [], "medium",
                           ["部分平台/主板可能有特殊通道设计，需以主板手册为准"]))
    elif ram["sticks"]:
        rules.append(_rule("ram_channel_ok", "内存通道数量未显示短板", "inferred", "info",
                           "检测到 %d 条内存，至少为双通道配置。" % ram["sticks"],
                           ["内存条数 %d，类型 %s" % (ram["sticks"], ram["type"] or "未知")], [], "medium",
                           ["通道模式仍需以主板插槽与 BIOS 为准"]))

    # 7) 内存频率（仅规格推断）
    if ram["mhz"] and ram["type"] == "DDR4" and ram["mhz"] <= 2666:
        rules.append(_rule("ram_speed_low", "DDR4 内存频率偏低", "inferred", "low",
                           "DDR4 运行在 %d MT/s，低于常见 3200 档；在 CPU 密集游戏/创作中可能带来带宽与延迟劣势。" % ram["mhz"],
                           ["%d 条 %s @ %d MT/s" % (ram["sticks"], ram["type"], ram["mhz"])], [], "low",
                           ["实际影响依软件与缓存命中率而定，不能仅凭频率判定瓶颈；XMP/EXPO 未开启也可能导致低频率"]))
    elif ram["mhz"]:
        rules.append(_rule("ram_speed_ok", "内存频率未显示明显短板", "inferred", "info",
                           "内存运行在 %d MT/s（%s），没有规格层面的明显低频问题。" % (ram["mhz"], ram["type"] or "未知"),
                           ["%d 条 @ %d MT/s" % (ram["sticks"], ram["mhz"])], [], "medium",
                           ["未核实 XMP/EXPO 与实际延迟"]))

    # 8) 存储
    st = storage["type"]
    if st == "HDD":
        rules.append(_rule("storage_hdd", "机械硬盘可能限制系统与加载速度", "inferred", "medium",
                           "系统/常用盘为 HDD，随机读写显著低于 SSD，开机、软件启动与大型项目加载可能受限。",
                           ["磁盘类型 HDD：%s" % (storage.get("model") or "未命名")], [], "medium",
                           ["若 HDD 仅作仓库盘、系统和软件在 SSD，则不构成主要瓶颈"]))
    elif st in ("NVMe SSD", "SATA SSD"):
        rules.append(_rule("storage_ok", "存储类型未显示明显短板", "inferred", "info",
                           "检测到 %s，顺序/随机访问通常优于 HDD，没有规格层面的明显存储瓶颈。" % st,
                           ["磁盘类型 %s：%s" % (st, storage.get("model") or "未命名")], [], "medium",
                           ["容量接近写满、老化或散热降速仍可能影响表现"]))
    else:
        rules.append(_rule("storage_unknown", "存储类型未知", "unknown", "info",
                           "检测结果没有可识别的磁盘类型，无法判断存储瓶颈。", ["disks 为空或类型未知"],
                           [], "unknown", ["需重新检测磁盘"]))

    # 8b) 磁盘健康度（来自系统存储报告，本机检测，不替代 SMART 细项）
    health = storage.get("health")
    if health in ("Unhealthy", "Failed", "Degraded"):
        rules.append(_rule("storage_health_bad", "磁盘健康度异常，建议先备份", "inferred", "high",
                           "系统存储报告该盘健康度为异常，存在掉盘或数据损坏风险；在更换/备份前不宜把重要数据只存这一块盘。",
                           ["健康度：%s%s" % (health, "（%s）" % (storage.get("model") or "未命名"))],
                           [], "medium",
                           ["健康度为系统聚合结果，不等同具体 SMART 重映射/坏道项；建议重启或换检测工具复核"]))
    elif health == "Warning":
        rules.append(_rule("storage_health_warn", "磁盘健康度提示警告", "inferred", "medium",
                           "系统存储报告该盘处于警告状态，建议尽早备份重要数据并留意后续是否转为异常。",
                           ["健康度：%s%s" % (health, "（%s）" % (storage.get("model") or "未命名"))],
                           [], "medium",
                           ["警告可能源于磨损或介质预警，具体程度需结合 SMART 通电/重映射项判断"]))
    elif health == "Healthy":
        rules.append(_rule("storage_health_ok", "磁盘健康度报告正常", "inferred", "info",
                           "系统存储报告该盘健康度正常，未发现健康度层面的告警。",
                           ["健康度：Healthy" + ("（%s）" % (storage.get("model") or "未命名"))],
                           [], "medium", ["健康度正常不代表无隐患，仍建议定期备份重要数据"]))
    else:
        rules.append(_rule("storage_health_unknown", "磁盘健康度未知", "unknown", "info",
                           "检测结果没有可读的磁盘健康度，无法判断健康状态。",
                           ["disks 缺少 health 字段或为未知"], [], "unknown",
                           ["健康度需系统存储接口上报，未取得时不臆断为正常或异常"]))

    # 8c) 分区剩余空间利用率（取最紧的固定盘分区）
    tight = storage.get("tight")
    if tight:
        drive = tight.get("drive") or "分区"
        space_txt = "%s：剩余 %.1f GB / 共 %.1f GB（%.1f%% 空闲）" % (
            drive, tight["free_gb"], tight["size_gb"], tight["free_pct"])
        if tight["free_pct"] < 15 or tight["free_gb"] < 15:
            rules.append(_rule("storage_space_low", "系统盘/常用盘剩余空间偏紧", "inferred", "medium",
                               "最紧的固定盘分区空闲不足 15% 或不足 15GB，系统更新、临时文件与大型软件缓存可能受影响，建议清理或扩容。",
                               [space_txt], [], "medium",
                               ["单分区占满不等于整机空间不足；仓库盘偏满一般不影响系统流畅度"]))
        else:
            rules.append(_rule("storage_space_ok", "各固定盘分区剩余空间充足", "inferred", "info",
                               "最紧的固定盘分区空闲占比与剩余容量均在安全区间，没有空间层面的明显短板。",
                               [space_txt], [], "medium",
                               ["剩余空间充足不等于写入速度或健康度良好，仍需关注盘体老化"]))
    else:
        rules.append(_rule("storage_space_unknown", "分区剩余空间未知", "unknown", "info",
                           "检测结果没有可用的分区容量/剩余空间，无法判断空间是否偏紧。",
                           ["partitions 为空或缺 size_gb/free_gb"], [], "unknown",
                           ["未取得分区容量时不臆断为充足或偏紧"]))

    # 9) 显存（按用途和分辨率，仅规格推断）
    vram = gpu_info["vram_gb"]
    if gpu_info["discrete"] and vram:
        if vram < 8:
            rules.append(_rule("vram_low", "显存容量可能限制高分辨率/大型场景", "inferred", "medium",
                               "独立显卡显存 %dGB，在 1440p 以上高画质或大型三维/AI 模型时可能先受显存限制。" % vram,
                               ["显存 %dGB，分辨率 %s" % (vram, resolution)], [], "low",
                               ["显存容量不等于带宽/性能；具体软件可能通过降级纹理避免爆显存"]))
        else:
            rules.append(_rule("vram_ok", "显存容量未显示明显不足", "inferred", "info",
                               "独立显卡显存 %dGB，在 %s 下没有规格层面的明显容量短板。" % (vram, resolution),
                               ["显存 %dGB" % vram], [], "medium",
                               ["大型 AI 模型/超高纹理仍可能超出，需按具体模型大小核算"]))
    elif not gpu_info["discrete"]:
        rules.append(_rule("no_discrete_gpu", "无独立显卡，图形性能无法用独显基准评估", "inferred", "medium",
                           "当前为核显/无独显平台，数据库中的独显 G3D 成绩不适用于它；游戏、三维和本地 AI 图形任务可能明显受限。",
                           ["GPU: %s" % (gpu_info["name"] or "未检测到")], [], "medium",
                           ["办公、视频播放等轻图形任务未必受限；核显性能需专门基准才能评估"]))

    # 10) 分辨率（仅在 GPU 有数据时定量提示）
    if graphics and resolution:
        high_res = any(x in resolution for x in ("3840", "4K", "2160"))
        if high_res and (graphics["beat_pct"] < 75 or (vram and vram < 12)):
            rules.append(_rule("resolution_gpu_pressure", "高分辨率下 GPU 压力可能偏高", "inferred", "medium",
                               "在 %s 下，当前 GPU 样本位置或显存容量不足以稳妥覆盖高画质需求。" % resolution,
                               ["G3D 超过样本 %.1f%%，显存 %sGB" % (graphics["beat_pct"], vram or "未知")],
                               gpu_src, "low",
                               ["降低画质/使用超分可缓解；G3D 非 4K 实测"]))
        else:
            rules.append(_rule("resolution_ok", "所选分辨率未显示明显 GPU 压力", "inferred", "info",
                               "在 %s 下，没有规格/基准位置支持明显的分辨率瓶颈。" % resolution,
                               ["G3D 超过样本 %.1f%%，显存 %sGB" % (graphics["beat_pct"], vram or "未知")],
                               gpu_src, "low", ["具体游戏/软件的画质设置差异很大"]))

    # 11) 用途与数据匹配（给出无法判断的项）
    for u in USAGES:
        need = []
        if u in ("游戏", "三维设计"):
            need = [("GPU 图形基准", graphics), ("CPU 单核基准", single)]
        elif u in ("视频剪辑", "多任务办公"):
            need = [("CPU 多核基准", multi)]
        elif u == "AI 创作与推理":
            need = [("GPU 计算基准", compute), ("GPU 图形基准", graphics)]
        elif u == "日常办公":
            need = [("CPU 单核基准", single)]
        missing = [n for n, s in need if not s]
        if missing:
            rules.append(_rule("usage_missing_%s" % u, "%s 的基准数据不足" % u, "unknown", "info",
                               "缺少 %s，无法对该用途做有数据支持的判断。" % "、".join(missing),
                               ["缺失：" + "、".join(missing)], [], "unknown",
                               ["不能用其他用途或其他测试项目的成绩替代"]))

    # 每一条判断都必须能给出数据来源；纯规格/本机检测结论标注为本机配置，不冒充实测基准
    for rule in rules:
        if not rule.get("sources"):
            rule["sources"] = [{
                "name": "本机配置检测结果",
                "url": None,
                "note": "来自本机自动检测或用户配置，仅作规格条件，不是基准实测成绩",
            }]

    # 场景评估
    scenarios = _scenarios(cpu, gpu, ram, storage, gpu_info, resolution, graphics, single, multi, compute)

    return {
        "cpu": cpu, "gpu": gpu, "ram": ram, "storage": storage, "gpu_info": gpu_info,
        "resolution": resolution, "usage": usage or "未指定",
        "completeness": {"items": completeness, "ok": ok_n, "total": len(completeness),
                          "label": "%d/%d" % (ok_n, len(completeness))},
        "bottlenecks": rules, "scenarios": scenarios,
        "notes": [
            "CPU 单核/多核、GPU 图形/计算均为独立项目，不合并成单一综合分。",
            "不同 benchmark_id 或 test_version 的分数不比较；无正式成绩时保持未知。",
            "通用基准不能证明具体软件/游戏的实际体验，场景结论仅为初步参考。",
        ],
    }


def _scenarios(cpu, gpu, ram, storage, gpu_info, resolution, graphics, single, multi, compute):
    total = ram.get("total_gb") or 0
    vram = gpu_info.get("vram_gb")
    st = storage.get("type")
    data_ok = bool(single or multi or graphics)
    out = []

    def fmt(stats):
        return "样本第 %d/%d，超过 %.1f%%" % (stats["rank"], stats["sample_size"], stats["beat_pct"])

    if not data_ok:
        for u in USAGES:
            out.append(_scenario(u, "数据不足", ["当前 CPU/GPU 均无正式基准成绩"],
                                 ["只能参考规格，无法给出性能定位"], "unknown"))
        return out

    # 日常办公
    basis = []
    if single:
        basis.append("CPU 单核 " + fmt(single))
    basis.append("内存 %.0fGB / %d 条" % (total, ram.get("sticks") or 0))
    if st:
        basis.append("存储 " + st)
    if single and single["beat_pct"] >= 25 and total >= 8 and st in ("NVMe SSD", "SATA SSD"):
        out.append(_scenario("日常办公", "较适合", basis, ["未发现数据支持的主要限制"], "low"))
    elif single and single["beat_pct"] < 25:
        out.append(_scenario("日常办公", "一般", basis, ["单核位置靠后，重后台/大型办公软件可能不够流畅"], "low"))
    else:
        out.append(_scenario("日常办公", "数据不足", basis, ["缺少单核或存储数据"], "unknown"))

    # 多任务办公
    basis = []
    if multi:
        basis.append("CPU 多核 " + fmt(multi))
    basis.append("内存 %.0fGB" % total)
    if multi and multi["beat_pct"] >= 25 and total >= 16:
        fit = "较适合" if total >= 32 else "一般（16GB 对大量多开偏紧）"
        out.append(_scenario("多任务办公", fit, basis, ["未发现数据支持的主要限制" if total >= 32 else "内存容量在大量多开时可能偏紧"], "low"))
    else:
        out.append(_scenario("多任务办公", "可能受限" if multi else "数据不足", basis,
                             ["多核位置靠后或内存不足"], "low" if multi else "unknown"))

    # 游戏
    basis = []
    if graphics:
        basis.append("GPU 图形 " + fmt(graphics))
    if single:
        basis.append("CPU 单核 " + fmt(single))
    basis.append("显存 %sGB / 分辨率 %s" % (vram or "未知", resolution))
    if graphics and single and graphics["beat_pct"] >= 33 and single["beat_pct"] >= 25 and total >= 16:
        fit = "较适合（初步参考）" if (vram or 0) >= 8 else "一般（显存可能偏紧）"
        out.append(_scenario("游戏", fit, basis, ["G3D/单核只代表合成测试，不能换算具体游戏 FPS"], "low"))
    elif graphics:
        out.append(_scenario("游戏", "可能受限", basis,
                             ["GPU 或 CPU 单核位置靠后，具体帧率需实测"], "low"))
    else:
        out.append(_scenario("游戏", "数据不足", basis, ["缺少 GPU 图形正式成绩"], "unknown"))

    # 视频剪辑
    basis = []
    if multi:
        basis.append("CPU 多核 " + fmt(multi))
    basis.append("内存 %.0fGB" % total)
    if st:
        basis.append("存储 " + st)
    if multi and multi["beat_pct"] >= 50 and total >= 32 and st in ("NVMe SSD", "SATA SSD"):
        out.append(_scenario("视频剪辑", "较适合（初步参考）", basis,
                             ["编码器、素材格式、代理流程会显著改变实际耗时"], "low"))
    elif multi:
        out.append(_scenario("视频剪辑", "一般" if multi["beat_pct"] >= 25 else "可能受限", basis,
                             ["多核位置或内存容量/存储速度可能拖慢长项目"], "low"))
    else:
        out.append(_scenario("视频剪辑", "数据不足", basis, ["缺少 CPU 多核成绩"], "unknown"))

    # 三维设计
    basis = []
    if graphics:
        basis.append("GPU 图形 " + fmt(graphics))
    if multi:
        basis.append("CPU 多核 " + fmt(multi))
    basis.append("显存 %sGB / 内存 %.0fGB" % (vram or "未知", total))
    if graphics and graphics["beat_pct"] >= 33 and (vram or 0) >= 12 and total >= 32:
        out.append(_scenario("三维设计", "较适合（初步参考）", basis,
                             ["视口与渲染器对 GPU/CPU 的依赖不同，需按软件实测"], "low"))
    elif graphics:
        out.append(_scenario("三维设计", "一般" if graphics["beat_pct"] >= 25 else "可能受限", basis,
                             ["显存、内存或 GPU 位置可能限制大型场景"], "low"))
    else:
        out.append(_scenario("三维设计", "数据不足", basis, ["缺少 GPU 图形成绩"], "unknown"))

    # AI 创作与推理
    basis = []
    if compute:
        basis.append("GPU 计算 " + fmt(compute) + "（样本仅 %d 款，参考性弱）" % compute["sample_size"])
    basis.append("显存 %sGB / 内存 %.0fGB" % (vram or "未知", total))
    if compute and compute["sample_size"] >= 5 and (vram or 0) >= 12 and total >= 32:
        out.append(_scenario("AI 创作与推理", "可作初步参考", basis,
                             ["模型大小、量化、框架与算子支持比综合算分更关键"], "low"))
    else:
        out.append(_scenario("AI 创作与推理", "数据不足/仅规格参考", basis,
                             ["计算基准样本过少，且显存/内存容量不能代表实际推理速度"], "unknown"))
    return out
