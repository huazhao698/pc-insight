# -*- coding: utf-8 -*-
"""外设评测：按「规格」给出真实评分与判断，不采信手填分数。

口径：
  - 分数只由规格推出（电源看额定功率与认证、散热看解热功率、显示器看分辨率/刷新率/面板、
    机箱看限高/限长、网卡看速率/无线代际）；
  - 能结合本机检测结果的，就结合本机判断（电源是否够整机用、散热解热是否压得住当前 CPU、
    散热器高度是否超过机箱限高）；
  - 规格缺关键项时**不给分**（返回 None）并说明缺什么，绝不用占位分；
  - 用户自己填的 score 只当「自评」，不参与评测。
  - 系统能检测到的外设（显示器 EDID、物理网卡）由 auto_peripherals() 自动生成，
    与用户手动录入的去重，不重复计分。
"""
import re

# ---------------------------------------------------------------- 部件归一
_PART_ALIAS = {
    "散热": "散热器",
    "散热器": "散热器",
    "一体水冷": "散热器",
    "水冷": "散热器",
    "风扇": "风扇",
    "机箱风扇": "风扇",
    "电源": "电源",
    "psu": "电源",
    "机箱": "机箱",
    "显示器": "显示器",
    "显示屏": "显示器",
    "网卡": "网卡",
    "键盘": "键盘",
    "鼠标": "鼠标",
    "耳机": "耳机",
    "音箱": "音箱",
    "摄像头": "摄像头",
}
_NO_SCORE_PARTS = ("键盘", "鼠标", "耳机", "音箱", "摄像头", "风扇", "其他")


def base_part(part):
    """'电源(已装机)' → '电源'；'散热(当前在用)' → '散热器'"""
    raw = str(part or "").strip()
    base = re.split(r"[（(]", raw, 1)[0].strip()
    return _PART_ALIAS.get(base, base)


def is_user_item(p):
    """用户手动录入的外设（不是自动检测生成的）"""
    return isinstance(p, dict) and not p.get("auto")


def _num(pat, text, default=None, cast=int, flags=re.IGNORECASE):
    m = re.search(pat, text or "", flags)
    if not m:
        return default
    try:
        return cast(m.group(1))
    except Exception:
        return default


def _clamp(v, lo=1.0, hi=10.0):
    return round(max(lo, min(hi, v)), 1)


# ---------------------------------------------------------------- 电源
_CERT = ((re.compile(r"钛金"), 4, "钛金"), (re.compile(r"白金牌|白金"), 3, "白金牌"),
         (re.compile(r"金牌"), 2, "金牌"), (re.compile(r"银牌"), 1, "银牌"),
         (re.compile(r"铜牌"), 0.5, "铜牌"), (re.compile(r"白牌"), 0.2, "白牌"))


def _psu_cert(spec):
    if "非金牌" in spec:
        return 0.0, "非金牌"
    for pat, lvl, label in _CERT:
        if pat.search(spec):
            return lvl, label
    return 0.0, "未标认证"


def judge_psu(spec, ctx=None):
    watts = [int(x) for x in re.findall(r"(\d{3,4})\s*W", spec, re.I) if 100 <= int(x) <= 2500]
    if not watts:
        return None, "规格里没有额定功率（例：额定 850W 金牌 全模组），无法判断"
    watt = max(watts)
    lvl, cert = _psu_cert(spec)
    parts = ["额定 %dW" % watt]
    if cert != "未标认证":
        parts.append(cert)
    if "全模组" in spec:
        mod_bonus, mod_txt = 0.15, "全模组"
    elif "半模组" in spec:
        mod_bonus, mod_txt = 0.0, "半模组"
    elif "非模组" in spec or "直出" in spec:
        mod_bonus, mod_txt = -0.15, "非模组"
    else:
        mod_bonus, mod_txt = 0.0, ""
    if mod_txt:
        parts.append(mod_txt)
    atx3 = bool(re.search(r"ATX\s*3\.\d", spec, re.I))
    if atx3:
        parts.append("ATX3.x")
    nv = bool(re.search(r"12V-2x6|12VHPWR|12V-2X6", spec, re.I))
    if nv:
        parts.append("原生 12V-2x6")

    base = 3.0
    for lo, sc in ((1000, 9.2), (850, 8.8), (750, 8.2), (650, 7.5),
                   (550, 6.8), (450, 5.8), (350, 4.5)):
        if watt >= lo:
            base = sc
            break
    score = base + lvl * 0.15 + mod_bonus + (0.15 if atx3 else 0) + (0.1 if nv else 0)

    verdict = ""
    if ctx and ctx.get("cpu_power") and ctx.get("gpu_tdp"):
        need = int(ctx["cpu_power"]) + int(ctx["gpu_tdp"]) + 100
        rec = ((int(need * 1.5) + 49) // 50) * 50
        if watt >= rec:
            verdict = "整机估算满载约 %dW，余量充足" % need
        elif watt >= int(need * 1.2):
            verdict = "整机估算满载约 %dW，够用" % need
        elif watt >= need:
            verdict = "整机估算满载约 %dW，偏紧，高负载下余量不足" % need
        else:
            verdict = "整机估算满载约 %dW，功率不足，建议至少 %dW" % (need, rec)
            score = min(score, 4.0)
    note = " · ".join(parts) + ("；" + verdict if verdict else "")
    return _clamp(score), note


# ---------------------------------------------------------------- 散热器
def _cooler_tdp(spec):
    tdp = _num(r"解热\s*(\d{2,3})\s*W", spec)
    if tdp is None:
        tdp = _num(r"(\d{2,3})\s*W\s*解热", spec)
    if tdp is None:
        w = [int(x) for x in re.findall(r"(\d{2,3})\s*W", spec, re.I) if 40 <= int(x) <= 600]
        tdp = max(w) if w else None
    return tdp


def _cooler_height(spec):
    h = _num(r"(?:高|高度)\s*(\d{2,3})\s*mm", spec)
    if h is None:
        h = _num(r"(\d{2,3})\s*mm", spec)
    return h


def judge_cooler(spec, ctx=None):
    tdp = _cooler_tdp(spec)
    h = _cooler_height(spec)
    if tdp is None:
        return None, "规格缺少解热功率（例：260W解热），无法判断压制能力"
    parts = ["解热 %dW" % tdp]
    m = re.search(r"(双塔|单塔)", spec)
    if m:
        parts.append(m.group(1))
    hp = _num(r"(\d)\s*(?:根)?热管", spec)
    if hp:
        parts.append("%d热管" % hp)
    if h:
        parts.append("高%dmm" % h)

    need = None
    if ctx and ctx.get("cpu_cool_load"):
        need = int(ctx["cpu_cool_load"])
        ratio = tdp / float(need)
        if ratio >= 1.4:
            score, verdict = 9.0, "相对本机 CPU 满载需求 ≈%dW 余量充足" % need
        elif ratio >= 1.2:
            score, verdict = 8.5, "相对本机 CPU 满载需求 ≈%dW 余量充足" % need
        elif ratio >= 1.0:
            score, verdict = 7.8, "够用（本机 CPU 满载需求 ≈%dW）" % need
        elif ratio >= 0.9:
            score, verdict = 6.5, "接近本机 CPU 满载需求 ≈%dW，高负载可能贴近温度墙" % need
        elif ratio >= 0.75:
            score, verdict = 5.0, "低于本机 CPU 满载需求 ≈%dW，满载容易降频" % need
        else:
            score, verdict = 3.5, "明显压不住本机 CPU（满载需求 ≈%dW）" % need
    else:
        if tdp >= 260:
            score, verdict = 8.8, "高规格风冷/水冷"
        elif tdp >= 220:
            score, verdict = 8.2, "中高规格"
        elif tdp >= 180:
            score, verdict = 7.4, "主流规格"
        elif tdp >= 150:
            score, verdict = 6.5, "中端规格"
        elif tdp >= 120:
            score, verdict = 5.5, "入门规格"
        else:
            score, verdict = 4.0, "低规格"
    case_h = (ctx or {}).get("case_height")
    if h and case_h:
        if h > case_h:
            score = min(score, 4.0)
            verdict += "；但高 %dmm 超过机箱限高 %dmm，装不下" % (h, case_h)
        elif case_h - h < 5:
            score -= 0.3
            verdict += "；高 %dmm 距机箱限高 %dmm 仅 %dmm 余量" % (h, case_h, case_h - h)
        else:
            verdict += "；机箱限高 %dmm，装得下" % case_h
    return _clamp(score), " · ".join(parts) + "；" + verdict


# ---------------------------------------------------------------- 显示器
def _mon_res(spec):
    """返回 (宽, 高) 或 (None, None)"""
    m = re.search(r"(\d{3,4})\s*[x×*]\s*(\d{3,4})", spec, re.I)
    if m:
        return int(m.group(1)), int(m.group(2))
    if re.search(r"\b4K\b|2160", spec, re.I):
        return 3840, 2160
    if re.search(r"\b2K\b|1440", spec, re.I):
        return 2560, 1440
    if re.search(r"1080|FHD", spec, re.I):
        return 1920, 1080
    if re.search(r"\b720", spec, re.I):
        return 1280, 720
    return None, None


def judge_monitor(spec, ctx=None):
    rw, rh = _mon_res(spec)
    hz = [int(x) for x in re.findall(r"(\d{2,4})\s*Hz", spec, re.I) if 30 <= int(x) <= 600]
    hz = max(hz) if hz else None
    size = _num(r"(\d{2}(?:\.\d)?)\s*(?:英寸|寸)", spec, cast=float)
    if rw is None and hz is None:
        return None, "规格缺少分辨率与刷新率（例：27英寸 2560×1440 210Hz），无法评估"

    parts = []
    if size:
        parts.append("%s英寸" % (("%g" % size)))
    if rw and rh:
        if rh >= 2160:
            res_txt = "4K"
            base = 8.6
        elif rh >= 1440:
            res_txt = "2K"
            base = 8.0
        elif rh >= 1080:
            res_txt = "1080P"
            base = 6.6
        else:
            res_txt = "%d×%d" % (rw, rh)
            base = 4.5
        parts.append("%s（%d×%d）" % (res_txt, rw, rh))
    else:
        res_txt, base = "分辨率未知", 6.0

    score = base
    hz_txt = ""
    if hz is not None:
        if hz >= 240:
            score += 0.9
        elif hz >= 165:
            score += 0.6
        elif hz >= 144:
            score += 0.45
        elif hz >= 120:
            score += 0.25
        elif hz >= 100:
            score += 0.1
        elif hz < 60:
            score -= 0.3
        parts.append("%dHz" % hz)
        hz_txt = "%dHz" % hz

    panel = ""
    for pat, bonus in ((r"OLED", 0.5), (r"MiniLED", 0.35), (r"IPS", 0.15), (r"VA", 0.0), (r"TN", -0.35)):
        if re.search(pat, spec, re.I):
            panel = pat.replace("MiniLED", "MiniLED")
            score += bonus
            parts.append(panel)
            break

    if rh and rh >= 1440 and hz and hz >= 144:
        verdict = "高分高刷，规格均衡"
    elif rh and rh >= 1440:
        verdict = "分辨率高，刷新率一般（更适合办公/观影）"
    elif hz and hz >= 144:
        verdict = "高刷，分辨率一般（更适合竞技游戏）"
    else:
        verdict = "入门规格"
    return _clamp(score), " · ".join(parts) + "；" + verdict


# ---------------------------------------------------------------- 机箱
def judge_case(spec, ctx=None):
    ch = _num(r"限高\s*(\d{2,3})\s*mm", spec)
    cl = _num(r"限长\s*(\d{2,3})\s*mm", spec)
    if ch is None and cl is None:
        return None, "规格缺少散热器限高/显卡限长（例：限高 157mm 限长 400mm），无法评估"
    parts = []
    score = 7.0
    if ch is not None:
        parts.append("限高 %dmm" % ch)
        if ch >= 170:
            score += 1.0
        elif ch >= 160:
            score += 0.6
        elif ch >= 155:
            score += 0.3
        elif ch < 140:
            score -= 1.5
        elif ch < 150:
            score -= 0.8
    if cl is not None:
        parts.append("限长 %dmm" % cl)
        if cl >= 360:
            score += 0.5
        elif cl >= 330:
            score += 0.2
        elif cl < 280:
            score -= 1.2
        elif cl < 300:
            score -= 0.6
    m = re.search(r"(E-ATX|M-ATX|MATX|ITX|ATX)", spec, re.I)
    if m:
        parts.append(m.group(1).upper())

    verdict = ""
    cooler_h = (ctx or {}).get("cooler_height")
    if ch is not None and cooler_h:
        if cooler_h > ch:
            score = min(score, 3.5)
            verdict = "当前散热器高 %dmm 超过限高 %dmm，装不下" % (cooler_h, ch)
        elif ch - cooler_h < 5:
            verdict = "当前散热器高 %dmm，距限高仅 %dmm 余量" % (cooler_h, ch - cooler_h)
        else:
            verdict = "可容纳当前散热器（余量 %dmm）" % (ch - cooler_h)
    elif ch is not None:
        verdict = "散热器限高 %dmm" % ch
    return _clamp(score), " · ".join(parts) + ("；" + verdict if verdict else "")


# ---------------------------------------------------------------- 网卡
def judge_nic(spec, ctx=None):
    s = spec or ""
    scores = []
    bits = []
    # 无线
    wifi = None
    for pat, sc, label in ((r"Wi-?Fi\s*7|BE\d{3}|\bBE\b", 9.0, "Wi-Fi 7"),
                           (r"Wi-?Fi\s*6E|AX2\d{2}", 8.6, "Wi-Fi 6E"),
                           (r"Wi-?Fi\s*6\b|AX\d{3}|AX2\d{2}", 7.8, "Wi-Fi 6"),
                           (r"Wi-?Fi\s*5|802\.11ac", 6.2, "Wi-Fi 5"),
                           (r"Wi-?Fi\s*4|802\.11n", 4.5, "Wi-Fi 4")):
        if re.search(pat, s, re.I):
            wifi = (sc, label)
            break
    wireless_hint = bool(re.search(r"无线|WLAN|Wi-?Fi|Wireless|蓝牙", s, re.I))
    # 有线速率
    wired = None
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:G|GbE|Gbps)", s, re.I)
    if m:
        v = float(m.group(1))
        if v >= 10:
            wired = (9.2, "10GbE 有线")
        elif v >= 5:
            wired = (8.8, "5GbE 有线")
        elif v >= 2.5:
            wired = (8.2, "2.5GbE 有线")
        else:
            wired = (6.8, "%gGbE 有线" % v)
    elif re.search(r"1000M|千兆|Gigabit", s, re.I):
        wired = (6.8, "千兆有线")
    elif re.search(r"100M|百兆", s, re.I):
        wired = (3.5, "百兆有线")

    if wifi:
        scores.append(wifi[0]); bits.append(wifi[1])
    if wired:
        scores.append(wired[0]); bits.append(wired[1])
    if not scores:
        if wireless_hint:
            return None, "规格缺少无线代际（例：Wi-Fi 6E 或 AX211），无法评估"
        if re.search(r"以太网|有线|Ethernet|Realtek|Intel\(R\)", s, re.I):
            return None, "规格缺少有线速率（例：2.5GbE 或 1000M），无法评估"
        return None, "规格缺少速率/无线代际（例：2.5GbE 有线 / Wi-Fi 6E），无法评估"
    score = max(scores)
    return _clamp(score), " · ".join(bits) + ("；" + ("高速有线/无线网卡" if score >= 7.5 else "常规网卡"))


# ---------------------------------------------------------------- 统一入口
def judge(part, spec, model="", ctx=None):
    """按部件类型与规格给出 (score 或 None, 判断说明)。"""
    base = base_part(part)
    spec = str(spec or "")
    if base == "电源":
        return judge_psu(spec, ctx)
    if base == "散热器":
        return judge_cooler(spec, ctx)
    if base == "显示器":
        return judge_monitor(spec, ctx)
    if base == "机箱":
        return judge_case(spec, ctx)
    if base == "网卡":
        return judge_nic((spec or "") + " " + (model or ""), ctx)
    if base in _NO_SCORE_PARTS:
        return None, "该类部件暂无统一评分标准，仅记录型号与规格"
    return None, "该部件暂无评分标准，仅记录型号与规格"


# ---------------------------------------------------------------- 本机上下文
def cpu_cool_load(cpu_power):
    """该 CPU 满载散热需求估算 = 功耗估算 ×1.1，向上取整到 10W（与 build_report 同口径）"""
    if not cpu_power:
        return None
    return int((cpu_power * 1.1 + 9) // 10 * 10)


def build_context(cfg, periphs):
    """从检测结果 + 用户外设里取出做「结合本机判断」需要的量。"""
    ctx = {}
    try:
        from core.contract import cpu_power_estimate, gpu_profile, gpu_name
        cpu_power = cpu_power_estimate((cfg or {}).get("cpu") or {})
        gp = gpu_profile(gpu_name(cfg or {}))
        ctx["cpu_power"] = cpu_power
        ctx["gpu_tdp"] = gp.get("tdp") if gp.get("rank") in (0, 1, 2, 3) else 0
        ctx["cpu_cool_load"] = cpu_cool_load(cpu_power)
    except Exception:
        pass
    psu_w = 0
    case_h = None
    cooler_h = None
    cooler_tdp = None
    for p in periphs or []:
        if not isinstance(p, dict):
            continue
        part = str(p.get("part") or "")
        if "已退役" in part or "备用" in part:
            continue
        base = base_part(part)
        spec = str(p.get("spec") or "")
        if base == "电源":
            w = [int(x) for x in re.findall(r"(\d{3,4})\s*W", spec, re.I) if 100 <= int(x) <= 2500]
            if w:
                psu_w = max(psu_w, max(w))
        elif base == "机箱":
            h = _num(r"限高\s*(\d{2,3})\s*mm", spec)
            if h and (case_h is None or h > case_h):
                case_h = h
        elif base == "散热器":
            h = _cooler_height(spec)
            t = _cooler_tdp(spec)
            if h and cooler_h is None:
                cooler_h = h
            if t and cooler_tdp is None:
                cooler_tdp = t
    ctx["psu_watt"] = psu_w
    ctx["case_height"] = case_h
    ctx["cooler_height"] = cooler_h
    ctx["cooler_tdp"] = cooler_tdp
    return ctx


# ---------------------------------------------------------------- 自动检测填入
_GPU_VIRTUAL_KEYS = ("VIRTUAL", "GAMEVIEWER", "REMOTE DISPLAY", "BASIC MICROSOFT", "CONTINUOUS")

# EDID 厂商代码（PNP ID）→ 常见品牌；认不出就只用代码本身，不猜
_VENDOR = {
    "DEL": "戴尔", "GSM": "LG", "SAM": "三星", "ACR": "宏碁", "AOC": "AOC",
    "PHL": "飞利浦", "PHC": "飞利浦", "HWP": "惠普", "BNQ": "明基", "MSI": "微星",
    "AUS": "华硕", "ASU": "华硕", "LEN": "联想", "XMI": "小米", "INN": "联合创新",
    "KTC": "KTC", "TCL": "TCL", "SKY": "创维", "VSC": "优派", "IVM": "iiyama",
    "GIG": "技嘉", "TRG": "雷神", "HKC": "HKC", "SAC": "SANC", "TXV": "泰坦军团",
}


def _norm_model(s):
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", str(s or "").lower())


def _monitor_model(m):
    name = str(m.get("name") or "").strip()
    code = str(m.get("vendor_code") or "").strip().upper()
    brand = _VENDOR.get(code, "")
    if brand and name and brand.lower() not in name.lower():
        return "%s %s" % (brand, name)
    return name or brand


def auto_peripherals(cfg):
    """系统能检测到的外设（显示器 EDID、物理网卡）→ 自动填入，不让用户重填。"""
    cfg = cfg or {}
    out = []
    mons = [m for m in (cfg.get("monitors") or []) if isinstance(m, dict) and (m.get("name") or m.get("vendor_code"))]
    gpus = [g for g in (cfg.get("gpu") or []) if isinstance(g, dict)
            and not any(k in str(g.get("name") or "").upper() for k in _GPU_VIRTUAL_KEYS)]
    refresh = None
    if len(mons) == 1 and gpus:
        hs = [g.get("current_refresh_hz") for g in gpus if g.get("current_refresh_hz")]
        if hs:
            refresh = max(hs)
    seen = set()
    for m in mons:
        model = _monitor_model(m)
        if not model:
            continue
        key = _norm_model(model)
        if key in seen:
            continue
        seen.add(key)
        bits = []
        if m.get("size_inch"):
            try:
                bits.append("%g英寸" % round(float(m["size_inch"]), 1))
            except Exception:
                pass
        if m.get("preferred_res"):
            bits.append(str(m["preferred_res"]).replace("x", "×").replace("X", "×"))
        if refresh:
            bits.append("当前%dHz" % refresh)
        out.append({
            "part": "显示器", "model": model, "spec": " · ".join(bits),
            "auto": True, "source": "检测（EDID 显示器信息）",
        })

    adapters = [a for a in (cfg.get("adapters") or []) if isinstance(a, dict) and a.get("name")]
    if not adapters:
        # 兼容旧版检测结果：只有已连接网卡的 network 列表
        for line in (cfg.get("network") or []):
            s = str(line or "").strip()
            if not s:
                continue
            mm = re.match(r"^(.+?)\s*\((.+)\)\s*$", s)
            if mm:
                adapters.append({"name": mm.group(2).strip(), "conn": mm.group(1).strip(), "connected": True})
            else:
                adapters.append({"name": s, "conn": "", "connected": True})
    for a in adapters:
        name = str(a.get("name") or "").strip()
        if not name:
            continue
        key = _norm_model(name)
        if key in seen:
            continue
        seen.add(key)
        conn = str(a.get("conn") or "").strip()
        wireless = bool(re.search(r"Wi-?Fi|Wireless|WLAN|无线", name + " " + conn, re.I))
        bits = ["无线网卡" if wireless else "有线网卡"]
        if conn:
            bits.append(conn)
        if a.get("connected") is False:
            bits.append("未连接")
        out.append({
            "part": "网卡", "model": name, "spec": " · ".join(bits),
            "auto": True, "source": "检测（系统网络适配器）",
        })
    return out


def is_duplicate(auto_item, user_item):
    """自动检测项与用户手动录入项是否同一条（同部件 + 型号互相包含）。"""
    if base_part(auto_item.get("part")) != base_part(user_item.get("part")):
        return False
    a = _norm_model(auto_item.get("model"))
    u = _norm_model(user_item.get("model"))
    if not a or not u:
        return False
    return a in u or u in a


def combined_items(cfg, periphs):
    """用户外设 + 自动检测外设（去重），按用户在前、自动在后排列。"""
    users = [dict(p) for p in (periphs or []) if isinstance(p, dict)]
    autos = auto_peripherals(cfg)
    merged = []
    for a in autos:
        if any(is_duplicate(a, u) for u in users):
            continue
        merged.append(a)
    return users + merged
