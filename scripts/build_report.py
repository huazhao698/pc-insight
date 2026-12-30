# -*- coding: utf-8 -*-
"""
电脑配置评测 + 升级方案 + 行情报告 生成器（通用版）
核心: generate_html(cfg, prices, periphs) -> html 字符串
原则:
  - 只引用当前被评测电脑的实际检测数据；
  - 识别不到就显示"未检测到/未提供"，不猜成某个具体型号；
  - 开发者本机经验隔离在 data/host_notes.json，条件不匹配时不出现。
"""
import json, os, html, webbrowser, sys, re, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from core.contract import (
    normalize_config, pick_gpu, gpu_name, gpu_profile, gpu_short,
    cpu_profile, cpu_power_estimate, ram_profile, ram_type_name, ram_speed,
    host_notes, set_host_notes_path, get_logger, vram_gb,
)
from core.budget import budget_limit, plan_total, filter_plans, money
from report import ReportServices, render_report
import periph_eval

BASE = os.environ.get("PC_HELPER_BASE", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONFIG_PATH = os.path.join(BASE, "data", "config.json")
PRICES_PATH = os.path.join(BASE, "data", "prices.json")
PERIPH_PATH = os.path.join(BASE, "data", "peripherals.json")
OUT_PATH = os.path.join(BASE, "output", "电脑配置评测与升级报告.html")
SNAP_DIR = os.path.join(tempfile.gettempdir(), "pc_config_helper", "snapshots")
set_host_notes_path(os.path.join(BASE, "data", "host_notes.json"))

LOG = get_logger()


def _safe_json(path, default=None):
    """读 JSON 出错时返回 default，命令行生成报告不会因为某个文件坏掉直接崩"""
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        LOG.exception("读取 %s 失败，按空数据继续" % os.path.basename(path))
        return default


def load():
    cfg = _safe_json(CONFIG_PATH) if os.path.exists(CONFIG_PATH) else None
    if not isinstance(cfg, dict):
        cfg = None
    prices = _safe_json(PRICES_PATH) if os.path.exists(PRICES_PATH) else None
    if not isinstance(prices, dict) or not isinstance(prices.get("categories"), list):
        prices = {"categories": [], "meta": {}}
    doc = _safe_json(PERIPH_PATH, {}) if os.path.exists(PERIPH_PATH) else {}
    periphs = doc.get("peripherals") if isinstance(doc, dict) else None
    if not isinstance(periphs, list):
        periphs = []
    periphs = [p for p in periphs if isinstance(p, dict)]
    return cfg, prices, periphs


# ---------------------------------------------------------------- 外设解析
def get_max_psu_watt(periphs):
    """取所有在用/备用电源的最高额定功率；未填写返回 0（不等于"电源不足"）"""
    max_w = 0
    for p in periphs or []:
        part = p.get("part", "")
        if "电源" not in part or "已退役" in part:
            continue
        m = re.search(r"(\d{3,4})\s*W", p.get("spec", ""))
        if m:
            max_w = max(max_w, int(m.group(1)))
    return max_w


def get_cooler_info(periphs, ctx=None):
    for p in periphs or []:
        part = p.get("part", "")
        if "散热" not in part or "已退役" in part or "备用" in part:
            continue
        spec = p.get("spec", "")
        tdp = periph_eval._cooler_tdp(spec)
        height = periph_eval._cooler_height(spec)
        jscore, jnote = periph_eval.judge("散热器", spec, p.get("model", ""), ctx)
        return {"model": p.get("model", ""), "tdp": tdp, "height": height,
                "label": f"{p.get('model','')} {spec}".strip(),
                "score": jscore, "note": jnote}
    return None


def cpu_cool_load(cpu):
    """该 CPU 满载散热需求估算 = 功耗估算 ×1.1，向上取整到 10W"""
    w = cpu_power_estimate(cpu)
    return int(((w * 1.1) + 9) // 10 * 10)


def ram_freq_note(rtype, mhz):
    if not mhz:
        return "频率未读取"
    if rtype == "DDR5":
        if mhz >= 6000:
            return "频率正常"
        if mhz >= 5200:
            return "频率一般（可在 BIOS 开 EXPO）"
        return "频率偏低（可在 BIOS 开 EXPO）"
    if rtype in ("DDR4", "DDR3"):
        if mhz >= 3200:
            return "频率正常"
        if mhz >= 2600:
            return "频率一般（可在 BIOS 开 XMP）"
        return "频率偏低（可在 BIOS 开 XMP）"
    return "代际未识别，频率仅供参考"


# ---------------------------------------------------------------- 评测
def vram_text(vb):
    """显存字节数 → 标称容量文字（如 "16GB"）；无效返回空串。

    口径来自 core.contract.vram_gb（按最近整数 GiB 取整），避免把 15.92 GiB 写成 15GB。
    """
    gb = vram_gb(vb)
    return "%dGB" % gb if gb else ""


# 芯片组档位（决定扩展与供电上限）：只对能识别的芯片组评分，认不出不猜
_CHIPSET_TIER = {}
for _c in ("Z890", "Z790", "Z690", "X870", "X670", "X570", "X470"):
    _CHIPSET_TIER[_c] = 8.5
for _c in ("H770", "H670", "H570", "B860", "B850", "B760", "B660", "B650", "B560", "B550",
           "B460", "B450"):
    _CHIPSET_TIER[_c] = 7.5
for _c in ("H610", "H510", "H410", "H810", "A620", "A520", "A320"):
    _CHIPSET_TIER[_c] = 6.0


def _judge_board(mbname, cfg=None):
    """主板评分：按芯片组档位 + 与当前 CPU 插槽是否匹配；识别不出芯片组就不评分。"""
    name = str(mbname or "").strip()
    if not name:
        return None, "未检测到主板信息（升级兼容性无法校验），未评分"
    up = name.upper()
    chip = None
    for c in sorted(_MB_SOCKET.keys(), key=len, reverse=True):
        if re.search(r"(?<![A-Z0-9])" + re.escape(c) + r"(?![0-9])", up):
            chip = c
            break
    if not chip:
        # 兼容 "B760M" 这类紧贴后缀的写法
        for c in sorted(_MB_SOCKET.keys(), key=len, reverse=True):
            if c in up:
                chip = c
                break
    if not chip:
        return None, "芯片组未识别，暂不评分（升级兼容性无法校验）"
    score = _CHIPSET_TIER.get(chip, 6.0)
    sock = _MB_SOCKET.get(chip)
    note = f"{chip} 芯片组"
    if sock:
        note += f" · 插槽 {sock}"
        cpu_sock = str(((cfg or {}).get("cpu") or {}).get("socket") or "").strip().upper()
        if cpu_sock:
            if cpu_sock == sock.upper():
                note += " · 与当前 CPU 匹配"
            else:
                score = min(score, 4.0)
                note += f" · 与当前 CPU 插槽（{cpu_sock}）不匹配"
    return score, note


def evaluate(cfg, periphs):
    """分项评分，返回 list[(名称, 值, 评分, 评语, 颜色)]"""
    cfg = normalize_config(cfg)
    rows = []
    if not cfg:
        return rows

    os_name = cfg["os"].get("name") or ""
    if not os_name:
        rows.append(("操作系统", "未检测到", None, "未检测到系统信息，未评分", "#8a93a6"))
    else:
        if "Windows 11" in os_name:
            oscore, osnote = 8.0, "Windows 11 · 主流支持中"
        elif "Windows 10" in os_name:
            oscore, osnote = 5.5, "Windows 10 · 官方支持已于 2025-10 结束，建议升级"
        elif "Windows 8" in os_name or "Windows 7" in os_name:
            oscore, osnote = 3.0, "已停止官方支持，存在安全与兼容风险"
        elif "Windows" in os_name:
            oscore, osnote = 6.0, "Windows 平台"
        else:
            oscore, osnote = None, "非 Windows 平台，暂无评分标准"
        ocolor = "#8a93a6" if oscore is None else (
            "#2b8a3e" if oscore >= 8 else ("#3a6ea5" if oscore >= 5.5 else
                                           ("#b0582e" if oscore >= 4 else "#d9573a")))
        rows.append(("操作系统", os_name, oscore, osnote, ocolor))

    cpu = cfg["cpu"]
    cp = cpu_profile(cpu)
    cscore = {3: 8.5, 2: 7.0, 1: 5.5, 0: 3.5}.get(cp["rank"])
    if cscore is None:
        if cp["cores"]:
            cscore = 5.0 if cp["cores"] >= 6 else 4.0
        else:
            cscore = None
    if not cp["name"]:
        cscore, cnote = None, "未检测到 CPU 信息，未评分"
    elif cscore is None:
        cnote = f"{cp['cores'] or '?'}核{cp['threads'] or '?'}线程 · 型号未收录且核心数不足，暂不评分"
    else:
        cnote = f"{cp['cores'] or '?'}核{cp['threads'] or '?'}线程 · {cp['label']}"
    ccolor = "#8a93a6" if cscore is None else (
        "#2b8a3e" if cscore >= 8 else ("#3a6ea5" if cscore >= 5.5 else
                                       ("#b0582e" if cscore >= 4 else "#d9573a")))
    rows.append(("CPU", cp["name"] or "未检测到", cscore, cnote, ccolor))

    g = pick_gpu(cfg)
    if g:
        gname = g.get("name") or "未知"
        gp = gpu_profile(gname)
        gscore = {3: 8.5, 2: 7.0, 1: 6.0, 0: 3.0, -1: 2.5}.get(gp["rank"])
        gnote = gp["label"]
        if not gp["known"]:
            # 型号未收录：不编造占位分
            gscore = None
            gnote = "型号未收录，天梯档位无法判断，暂不评分"
        vtxt = vram_text(g.get("vram_bytes"))
        if vtxt:
            gnote += " · 显存" + vtxt
        gcolor = "#8a93a6" if gscore is None else (
            "#2b8a3e" if gscore >= 8 else ("#3a6ea5" if gscore >= 6 else
                                           ("#b0582e" if gscore >= 4 else "#d9573a")))
        rows.append(("显卡", gname, gscore, gnote, gcolor))
    else:
        rows.append(("显卡", "未检测到独立显卡", None, "核显或未安装独显（单列项不参与评分）", "#8a93a6"))

    ram = cfg["ram"]
    rp = ram_profile(ram)
    total = rp["total_gb"]
    if total >= 64:
        rscore, cap_note = 8, "容量很充足"
    elif total >= 32:
        rscore, cap_note = 7, "容量充足"
    elif total >= 16:
        rscore, cap_note = 5.5, "容量够用"
    elif total > 0:
        rscore, cap_note = 4, "容量偏小"
    else:
        rscore, cap_note = None, "未读取到容量，未评分"
    rtype, rspeed = rp["type"], rp["speed_mhz"]
    rows.append(("内存", f"{total}GB {rtype} {rspeed}MHz".replace("  MHz", " MHz").replace(" MHz", "MHz"),
                 rscore, f"{cap_note} · {ram_freq_note(rtype, rspeed)}",
                 "#8a93a6" if rscore is None else "#3a6ea5"))

    mb = cfg["motherboard"]
    mbname = (mb.get("manufacturer", "") + " " + mb.get("product", "")).strip()
    mbscore, mbnote = _judge_board(mbname, cfg)
    rows.append(("主板", mbname or "未检测到", mbscore, mbnote,
                 "#8a93a6" if mbscore is None else ("#2b8a3e" if mbscore >= 8 else "#3a6ea5")))

    disks = cfg["disks"]
    if disks:
        hmap = {"Healthy": "正常", "Warning": "警告", "Unhealthy": "异常",
                "Failed": "故障", "Degraded": "降级"}
        parts = []
        for d in disks:
            m = d.get("model") or "未识别型号"
            h = d.get("health") or ""
            parts.append(f"{m} [{hmap.get(h, h)}]" if h and h != "未知" else m)
        has_bad = any(any(k in (d.get("health") or "") for k in
                           ("Failed", "Degraded", "Unhealthy", "Warning")) for d in disks)
        total_bytes = sum(d.get("size_bytes") or 0 for d in disks)
        if has_bad:
            dscore, dnote, dcolor = 2, "硬盘健康异常，建议立即备份", "#d9573a"
        elif total_bytes >= 1_400_000_000_000:
            dscore, dnote, dcolor = 7, f"{len(disks)}盘合计容量充足", "#3a6ea5"
        elif total_bytes >= 800_000_000_000:
            dscore, dnote, dcolor = 6, "容量够用", "#3a6ea5"
        elif total_bytes > 0:
            dscore, dnote, dcolor = 5, "容量可能偏紧", "#3a6ea5"
        else:
            dscore, dnote, dcolor = None, "容量未读取，未评分", "#8a93a6"
        tags = sorted({f"{d.get('bus_type')} {d.get('media_type')}".strip()
                       for d in disks if d.get("bus_type") and d.get("media_type")})
        if tags:
            dnote += " · " + " / ".join(tags)
        rows.append(("硬盘", ", ".join(parts), dscore, dnote, dcolor))
    else:
        rows.append(("硬盘", "未检测到", None, "未读取到硬盘信息，未评分", "#8a93a6"))

    t = cfg["temperature"]
    board_temp = t.get("board_temp_c")
    if board_temp is not None:
        if board_temp < 40:
            tscore, tnote = 8, f"主板温度 {board_temp}°C · 散热良好"
        elif board_temp < 60:
            tscore, tnote = 6, f"主板温度 {board_temp}°C · 正常"
        else:
            tscore, tnote = 4, f"主板温度 {board_temp}°C · 偏高"
        rows.append(("温度", f"主板 {board_temp}°C", tscore, tnote, "#3a6ea5"))

    gpu_temp = t.get("gpu_temp_c")
    if gpu_temp is None and g:
        gpu_temp = g.get("temp_c")
    if gpu_temp is not None:
        if gpu_temp < 60:
            gtscore, gtnote = 8, f"GPU 温度 {gpu_temp}°C · 散热良好"
        elif gpu_temp < 75:
            gtscore, gtnote = 6.5, f"GPU 温度 {gpu_temp}°C · 正常"
        else:
            gtscore, gtnote = 4, f"GPU 温度 {gpu_temp}°C · 偏高"
        rows.append(("GPU温度", f"显卡 {gpu_temp}°C", gtscore, gtnote, "#3a6ea5"))

    # 外设：先合并「系统自动检测到的外设」（显示器 EDID / 物理网卡，与手动项去重），
    # 跳过已退役/备用；"已装机"且系统已检测到同类部件时不再重复。
    # 分数只由规格推出（periph_eval.judge），规格不足就不给分（None），不用占位分。
    combined = periph_eval.combined_items(cfg, periphs)
    ctx = periph_eval.build_context(cfg, combined)
    detected = {"CPU", "显卡", "主板", "内存", "硬盘"}
    for p in combined:
        part = p.get("part", "")
        base = periph_eval.base_part(part)
        if "已退役" in part or "备用" in part:
            continue
        if base in detected and ("已装机" in part or "在用" in part):
            continue
        score, jnote = periph_eval.judge(part, p.get("spec", ""), p.get("model", ""), ctx)
        if score is None:
            color = "#8a93a6"
        else:
            color = "#2b8a3e" if score >= 8 else ("#3a6ea5" if score >= 6 else
                                                  ("#b0582e" if score >= 4.5 else "#d9573a"))
        rows.append((part or "未命名外设", f"{p.get('model','')} {p.get('spec','')}".strip(),
                     score, jnote, color))
    return rows


def detect_bottleneck(rows):
    """在役部件最小分项；排除固定基准、温度监测、已装机/已退役项与未评分的项"""
    if not rows:
        return "无明显短板"
    fixed = ("操作系统", "主板", "GPU温度", "温度")
    active = [r for r in rows
              if "已退役" not in r[0] and "备用" not in r[0] and "已装机" not in r[0]
              and r[0] not in fixed and r[2] is not None]
    if not active:
        return "无明显短板"
    return min(active, key=lambda r: r[2])[0]


# ---------------------------------------------------------------- 升级方案
def _cat(prices, name):
    for c in (prices or {}).get("categories", []):
        if c.get("name") == name:
            return list(c.get("items", []))
    return []


def _price_of(prices, cat, name):
    for it in _cat(prices, cat):
        if it.get("name") == name:
            return it.get("cur"), it.get("link", "#")
    return None, "#"


def _mk(part, model, price, link="#", est=False):
    """方案条目：est=True 表示这个价是内置参考价 / 回退估算，不是行情现价，
    展示层据此标「估算」，避免与真实行情价长得一模一样（DEV-270-005C）。"""
    return {"part": part, "model": model, "price": price, "link": link,
            "est": bool(est)}


def _pack(title, items, note):
    total = plan_total(items)
    return {"title": title, "items": items, "note": note, "total": total,
            "budget": money(total) if total is not None else "总价待补"}


# ---------------------------------------------------------------- 平台兼容性
# 主板芯片组 -> 插槽。只映射确定能对应的芯片组，认不出时返回 None（不猜）。
_MB_SOCKET = {
    "Z790": "LGA1700", "H770": "LGA1700", "B760": "LGA1700", "H610": "LGA1700",
    "Z690": "LGA1700", "B660": "LGA1700", "H670": "LGA1700",
    "Z890": "LGA1851", "B860": "LGA1851", "H810": "LGA1851",
    "X870": "AM5", "X670": "AM5", "B850": "AM5", "B650": "AM5", "A620": "AM5",
    "X570": "AM4", "B550": "AM4", "A520": "AM4", "B450": "AM4", "X470": "AM4",
    "H510": "LGA1200", "B560": "LGA1200", "H570": "LGA1200", "Z590": "LGA1200",
    "H410": "LGA1200", "B460": "LGA1200",
}


def board_socket(mbname):
    """主板名称 -> 插槽；认不出返回 (None, "未识别")。"""
    up = str(mbname or "").upper()
    for chip, sock in _MB_SOCKET.items():
        if re.search(r"(?<![A-Z0-9])" + chip + r"(?![0-9])", up):
            return sock, chip
    if "AM5" in up:
        return "AM5", "AM5"
    if "AM4" in up:
        return "AM4", "AM4"
    return None, "未识别"


def cpu_socket(cp):
    """CPU 画像 -> 插槽；只按品牌+代数判断，认不出返回 (None, "未识别")。"""
    brand, gen = cp.get("brand"), cp.get("gen")
    if brand == "Intel" and gen:
        if gen >= 12:
            return "LGA1700", "Intel %d 代" % gen
        if gen >= 10:
            return "LGA1200", "Intel %d 代" % gen
    if brand == "AMD" and gen:
        if gen >= 7000:
            return "AM5", "AMD %d 系" % gen
        if gen >= 3000:
            return "AM4", "AMD %d 系" % gen
    return None, "未识别"


def platform_check(cfg, target_brand, target_gen, target_tdp):
    """同平台换 CPU 的可行性：插槽一致才给「不换主板」的方案。

    返回 (verdict, text)：verdict ∈ {"same"(插槽一致), "mismatch"(不一致),
    "unknown"(有一方认不出)}；text 是要写进方案备注的结论与待确认项。
    """
    cfg = cfg or {}
    mb = cfg.get("motherboard") or {}
    mbname = ("%s %s" % (mb.get("manufacturer", ""), mb.get("product", ""))).strip()
    b_sock, b_chip = board_socket(mbname)
    cur = cpu_profile(cfg.get("cpu"))
    c_sock, c_desc = cpu_socket(cur)
    t_sock = cpu_socket({"brand": target_brand, "gen": target_gen})[0]
    psu = cfg.get("psu_watt")
    psu_txt = ""
    if isinstance(psu, (int, float)) and psu > 0:
        psu_txt = "；当前电源 %dW，新 CPU 满载约 %dW，装机后确认供电与散热余量" % (psu, target_tdp)
    if b_sock and t_sock and b_sock == t_sock:
        return "same", ("主板 %s（%s）与目标 CPU 同为 %s，插槽一致，不必换主板；"
                        "升级前确认主板 BIOS 已支持该型号%s。" % (mbname or "已识别", b_chip, b_sock, psu_txt))
    if b_sock and t_sock and b_sock != t_sock:
        return "mismatch", ("主板 %s 为 %s，目标 CPU 需要 %s，插槽不一致："
                            "该 CPU 需连同主板一起更换，单独换 CPU 装不上。" %
                            (mbname or "已识别", b_sock, t_sock))
    if b_sock and not c_sock:
        return "unknown", ("主板为 %s（%s），目标 CPU 插槽可对应，但当前 CPU 未能识别代际；"
                           "请先确认现用 CPU 与该主板同代再换%s。" % (mbname, b_sock, psu_txt))
    return "unknown", ("未识别到主板型号（或芯片组不在映射表内），无法确认插槽；"
                       "换 CPU 前请核对主板插槽与 BIOS 支持，避免买回装不上%s。" % psu_txt)


def price_freshness(prices):
    """方案页顶部的价格时效说明：基线日期 + 最近一次实时/电商抓取时间。"""
    meta = (prices or {}).get("meta") or {}
    baseline = meta.get("updated") or ""
    live_at = meta.get("live_fetched_at") or ""
    shop_at = meta.get("shop_fetched_at") or ""
    bits = []
    if baseline:
        bits.append("行情基线 %s" % baseline)
    if live_at:
        bits.append("最近 ZOL 实时 %s" % live_at)
    if shop_at:
        bits.append("最近电商实时 %s" % shop_at)
    if not bits:
        return "价格来源：内置基线（尚无实时抓取记录）"
    return "价格时效：" + " ｜ ".join(bits)


def gen_upgrade_plan(cfg, prices, psu_watt, budget="不设限", usage="纯游戏", periphs=None):
    """按显卡/CPU/内存/散热/存储的实际状态给出方案；全程数值总价 + 预算数值过滤。
    prices 为空或缺分类时返回 []（由 plan_empty_reason 给出真实原因）。"""
    cfg = normalize_config(cfg)
    periphs = periphs or []
    if not cfg:
        return []
    if not _cat(prices, "显卡") and not _cat(prices, "CPU"):
        return []

    plans = []
    gp = gpu_profile(gpu_name(cfg))
    cp = cpu_profile(cfg["cpu"])
    rp = ram_profile(cfg["ram"])
    psu_known = isinstance(psu_watt, (int, float)) and psu_watt > 0

    g5060 = _mk("显卡", "RTX 5060 8G", *_price_of(prices, "显卡", "RTX 5060 8G"))
    g5060ti = _mk("显卡", "RTX 5060 Ti 8G", *_price_of(prices, "显卡", "RTX 5060 Ti 8G"))
    g5060ti16 = _mk("显卡", "RTX 5060 Ti 16G", *_price_of(prices, "显卡", "RTX 5060 Ti 16G"))

    def add(title, items, note):
        if not items:
            return
        plans.append(_pack(title, items, note))

    # ① 显卡看不清 / 无独显 / 入门卡 / 主流卡
    if gp["tier"] == "unknown":
        plans.append(_pack("显卡型号未收录，无法判断档位",
                           [], "检测到的显卡型号不在知识库内，不能判断是否值得升级。"
                               "建议先跑一次常玩游戏看帧率，再决定是否换卡。"))
    elif gp["rank"] in (-2, -1):
        if psu_known and psu_watt >= 500:
            add("方案A · 加装独立显卡（2K 入门）", [g5060],
                "当前无独立显卡。RTX 5060 8G 适合 1080P 高画质/2K 中画质；"
                f"电源 {psu_watt}W 可带动，下单前确认机箱长度与供电接口。")
        elif psu_known:
            add("方案A · 加装独立显卡（需先换电源）", [g5060],
                f"当前无独立显卡，但电源仅 {psu_watt}W，带 RTX 5060（≈145W）余量偏紧；"
                "建议换 ≥500W 且带 8pin 的电源，再装显卡。")
        else:
            add("方案A · 加装独立显卡（需先确认电源）", [g5060],
                "当前无独立显卡。按 RTX 5060 推荐（约 145W），"
                "但未读取到电源额定功率，装机前请确认电源 ≥500W 且有 8pin 供电。")
    elif gp["rank"] == 0:
        add("方案A · 显卡升级（推荐）", [g5060],
            f"当前 {gpu_short(gpu_name(cfg))} 属入门/较老档位，换 RTX 5060 是最直接的一步；"
            "2K 中画质可流畅，电源需 ≥500W。")
    elif gp["rank"] == 1:
        target = g5060ti16 if (usage == "AI生图") else g5060ti
        add("方案A · 显卡进阶（可选）", [target],
            f"当前 {gpu_short(gpu_name(cfg))} 仍可满足 1080P 主流游戏；"
            "若追求 2K 高刷或大显存（AI 生图）再升级，非必须。")

    # ② 显卡够强，看 CPU
    if gp["rank"] is not None and gp["rank"] >= 2 and cp["rank"] is not None and cp["rank"] <= 2:
        mb = cfg.get("motherboard") or {}
        mbname = ("%s %s" % (mb.get("manufacturer", ""), mb.get("product", ""))).strip()
        b_sock, b_chip = board_socket(mbname)
        # 目标档位固定为 14600KF（LGA1700）/ 9800X3D（AM5）；按主板插槽先选平台，
        # 主板认不出时才退回 CPU 品牌+代际，并把「无法确认插槽」写进备注。
        cur_is_intel = cp.get("brand") == "Intel"
        if b_sock == "LGA1700" or (not b_sock and cur_is_intel and (cp.get("gen") or 0) >= 12):
            verdict, why = platform_check(cfg, "Intel", 14, 181)
            target = _mk("CPU", "i5-14600KF 盒装", *_price_of(prices, "CPU", "i5-14600KF 盒装"))
            if verdict == "same":
                add("方案A · CPU 升级（同平台 LGA1700）", [target],
                    "i5-14600KF 与现用主板同为 LGA1700，可不换主板。" + why)
            elif verdict == "mismatch":
                pass  # 主板为 LGA1700 时不会走到这里
            else:
                add("方案A · CPU 升级（需确认插槽）", [target],
                    "i5-14600KF 是 LGA1700 平台的高性价比选择，但未能完全确认现用主板插槽。" + why)
        elif b_sock == "AM5" or (not b_sock and cp.get("brand") == "AMD" and (cp.get("gen") or 0) >= 7000):
            verdict, why = platform_check(cfg, "AMD", 9000, 120)
            target = _mk("CPU", "AMD 9800X3D 盒装", *_price_of(prices, "CPU", "AMD 9800X3D 盒装"))
            if verdict in ("same", "unknown"):
                add("方案A · CPU 升级（AM5 平台）", [target],
                    "9800X3D 与现用平台同为 AM5（DDR5），可不换主板。" + why)
        elif b_sock in ("AM4", "LGA1200", "LGA1851"):
            # 插槽不一致：只给「换平台套装」，并把必须一起换的件列清楚（主板/内存为估算价）
            arch = "AM5 + DDR5" if b_sock == "AM4" else ("LGA1700 + DDR4/DDR5" if b_sock == "LGA1200" else "LGA1851 + DDR5")
            cpu_it = _mk("CPU", "i5-14600KF 盒装" if b_sock == "LGA1200" else "AMD 9800X3D 盒装",
                         *_price_of(prices, "CPU",
                                    "i5-14600KF 盒装" if b_sock == "LGA1200" else "AMD 9800X3D 盒装"))
            board_it = _mk("主板", ("B760M D4 主板(参考价)" if b_sock == "LGA1200"
                                   else "B850M 主板(AM5·参考价)"),
                           *(_ref_price("B760M D4 主板(参考价)") if b_sock == "LGA1200"
                             else _ref_price("B850M 主板(AM5·参考价)")), est=True)
            items = [cpu_it, board_it]
            if b_sock in ("AM4", "LGA1200"):
                mem_name = "DDR5 16G x2 (32G) 套条" if b_sock == "AM4" else "DDR4 16G 单条"
                mem = _mk("内存", "DDR5 16G×2 套条" if b_sock == "AM4" else "DDR4 16G 单条",
                          *_price_of(prices, "内存", mem_name))
                if mem.get("price") is not None:
                    items.append(mem)
            plans.append(_pack("方案B · 换平台（%s → %s）" % (b_sock, arch), items,
                               "现在的主板是 %s（%s），与目标 CPU 插槽不一致，单独换 CPU 装不上。"
                               "这套方案要 CPU + 主板%s一起换；主板与内存价格是内置估算，"
                               "下单前按实际型号核价。" % (mbname or "已识别", b_chip,
                                                          " + 内存（代际不同）" if len(items) > 2 else "")))
        else:
            plans.append(_pack("平台未识别，暂不给跨平台 CPU 方案", [],
                               "未能从 CPU 型号/主板判断插槽与代际，跨平台换 CPU 风险高。"
                               "建议先确认主板型号与插槽，再按同代 CPU 选型。"))

    # ③ 显卡与 CPU 都不弱：按真实短板给外设/存储方案
    if gp["rank"] is not None and gp["rank"] >= 2 and cp["rank"] is not None and cp["rank"] >= 3:
        if rp["total_gb"] and rp["total_gb"] < 32:
            if rp["type"] == "DDR5":
                add("方案A · 内存扩容到 32G", [_mk("内存", "DDR5 16G×2 套条", *_price_of(prices, "内存", "DDR5 16G x2 (32G) 套条"))],
                    f"当前 {rp['total_gb']}GB，加到 32GB 可缓解多任务/大型游戏卡顿；"
                    "DDR5 平台建议成套更换保证兼容。")
            else:
                add("方案A · 内存扩容到 32G", [_mk("内存", "DDR4 16G 单条", *_price_of(prices, "内存", "DDR4 16G 单条"))],
                    f"当前 {rp['total_gb']}GB，加装可缓解多任务压力；"
                    "混插时尽量同频同容量，避免掉通道。")
        elif rp["type"] == "DDR4" and rp["speed_mhz"] and rp["speed_mhz"] < 3200:
            p16 = _price_of(prices, "内存", "DDR4 16G 单条")[0]
            add("方案A · 内存提速（换 16G×2 3200）",
                [_mk("内存", "DDR4 16G×2 3200（替换现有）", (p16 * 2) if isinstance(p16, (int, float)) else None,
                     _price_of(prices, "内存", "DDR4 16G 单条")[1])],
                f"当前 {rp['speed_mhz']}MHz 偏低（DDR4 甜点 3200+）。换 16G×2 3200 并在 BIOS 开 XMP；"
                "若四槽已满则为替换，否则可保留原条加装。")

        cooler = get_cooler_info(periphs)
        need = cpu_cool_load(cfg["cpu"])
        case_h = get_case_cooler_height(periphs)
        if cooler and cooler.get("tdp") and cooler["tdp"] < need - 10 and case_h:
            rec, err = recommend_cooler(periphs, cpu_tdp=need)
            if rec:
                items = [_mk("散热器", c["name"], c["price"], "#", est=True)
                         for c in rec["compatible_list"][:2]]
                add("方案A · 更换散热器", items,
                    f"当前散热器解热 {cooler['tdp']}W，低于 {cp['name']} 满载需求的 ≈{need}W，"
                    f"机箱限高 {case_h}mm；下表按限高与解热匹配推荐。")

        disks = cfg["disks"]
        total_bytes = sum(d.get("size_bytes") or 0 for d in disks)
        if 0 < total_bytes < 900_000_000_000:
            add("方案A · 加装 1TB 固态", [_mk("固态硬盘", "1TB NVMe (PCIe4.0)", *_price_of(prices, "固态硬盘", "1TB NVMe (PCIe4.0)"))],
                "现有总容量偏紧，加装 1TB NVMe 可缓解游戏/素材存储压力。")

    # ④ 用途排序（只影响顺序，不改变真实性）
    if usage == "AI生图":
        plans.sort(key=lambda p: 0 if any("16G" in str(it.get("model", "")) for it in p["items"]) else 1)

    return filter_plans(plans, budget)


def plan_empty_reason(cfg, prices, psu_watt, budget="不设限", usage="纯游戏", periphs=None):
    """方案为空时给出真实原因，避免把"预算内无方案"说成"请先检测" """
    if not cfg:
        return "请先运行硬件检测（点「一键检测并生成报告」）后再生成方案。"
    if not _cat(prices, "显卡") and not _cat(prices, "CPU"):
        return "行情库为空或缺少显卡/CPU 分类，无法计算升级成本。"
    raw = gen_upgrade_plan(cfg, prices, psu_watt, budget="不设限", usage=usage, periphs=periphs)
    if raw:
        limit = budget_limit(budget)
        valid = [p["total"] for p in raw if isinstance(p.get("total"), (int, float))]
        if limit is not None and valid:
            cheapest = min(valid)
            return (f"预算「{budget}」范围内暂无可行方案；最低可行方案约 ¥{int(cheapest):,}"
                    f"（{raw[0]['title']}），可放宽预算或择机再升级。")
        if not valid:
            return ("方案已生成，但相关部件缺少行情价格，算不出总价；"
                    "请先刷新行情或补齐行情库后再看方案。")
        return "当前没有需要升级的部件：整机配置均衡，无强制升级项。"
    return "当前没有需要升级的部件：整机配置均衡，无强制升级项。"


# ---------------------------------------------------------------- 整机推荐
SUPPORT_REF_PRICE = {
    "B760M D4 主板(参考价)": 550,
    "B850M 主板(AM5·参考价)": 900,
    "650W 铜牌电源(参考价)": 280,
    "750W 金牌电源(参考价)": 400,
    "850W 金牌电源(参考价)": 550,
    "ATX 机箱(参考价)": 180,
}


def _ref_price(name):
    """内置参考价 -> (价格, 链接占位)；主板/电源/机箱没有行情条目时用。"""
    return SUPPORT_REF_PRICE.get(name), "#"


def _db_item(prices, catname, name, fallback):
    """行情里有价就用行情价；没有行情才用内置回退值，并标记 est（估算）。"""
    cur, link = _price_of(prices, catname, name)
    hit = isinstance(cur, (int, float))
    price = cur if hit else fallback
    return {"part": catname, "model": name, "price": price, "link": link,
            "est": not hit}


def _ref_item(part, model):
    """主板 / 电源 / 机箱没有行情条目，统一用内置参考价，一律标 est（估算）。"""
    return {"part": part, "model": model, "price": SUPPORT_REF_PRICE[model],
            "link": "#", "est": True}


def build_recommended_systems(prices):
    """四档整机推荐（全新装机参考）；价格为行情现价，主板/电源/机箱为参考估算"""
    if not prices or not prices.get("categories"):
        return []
    systems = []

    def add(title, items, note):
        items = [it for it in items if isinstance(it.get("price"), (int, float))]
        total = sum(it["price"] for it in items)
        systems.append({"title": title, "items": items, "total": total,
                        "budget": money(total), "note": note})

    m16 = _db_item(prices, "内存", "DDR4 16G 单条", 320)
    m16_2 = {"part": "内存", "model": "DDR4 16G×2（共32G）", "price": m16["price"] * 2,
             "link": m16["link"], "est": m16.get("est", False)}

    add("推荐配置一 · 入门游戏档（1080P 拉满 / 2K 入门）", [
        _db_item(prices, "CPU", "i5-14400F 散片", 899),
        _db_item(prices, "显卡", "RTX 5060 8G", 2300),
        _ref_item("主板", "B760M D4 主板(参考价)"),
        m16,
        _db_item(prices, "固态硬盘", "500G NVMe (PCIe3.0)", 200),
        _ref_item("电源", "650W 铜牌电源(参考价)"),
        _ref_item("机箱", "ATX 机箱(参考价)"),
    ], "1080P 高画质、2K 中画质；显卡/CPU/内存/硬盘为行情现价，主板/电源/机箱为参考估算价。")

    add("推荐配置二 · 2K 高刷均衡档（性价比首选）", [
        _db_item(prices, "CPU", "i5-14600KF 盒装", 1302),
        _db_item(prices, "显卡", "RTX 5060 Ti 16G", 4299),
        _ref_item("主板", "B760M D4 主板(参考价)"),
        m16_2,
        _db_item(prices, "固态硬盘", "1TB NVMe (PCIe4.0)", 399),
        _ref_item("电源", "750W 金牌电源(参考价)"),
        _ref_item("机箱", "ATX 机箱(参考价)"),
    ], "2K 高画质高刷，16G 显存兼顾 AI 生图；整套为全新装机参考，不含旧件折抵。")

    add("推荐配置三 · 旗舰游戏/生产力档（2K/4K）", [
        _db_item(prices, "CPU", "i5-14600KF 盒装", 1302),
        _db_item(prices, "显卡", "RTX 5070 Ti 16G", 8899),
        _ref_item("主板", "B760M D4 主板(参考价)"),
        m16_2,
        _db_item(prices, "固态硬盘", "1TB NVMe (PCIe4.0)", 399),
        _ref_item("电源", "850W 金牌电源(参考价)"),
        _ref_item("机箱", "ATX 机箱(参考价)"),
    ], "2K 天花板、4K 入门，生产力/AI 多任务通吃；价格按行情现价计算。")

    add("推荐配置四 · 游戏天花板（AM5·9800X3D）", [
        _db_item(prices, "CPU", "AMD 9800X3D 盒装", 3199),
        _db_item(prices, "显卡", "RTX 5070 12G", 5299),
        _ref_item("主板", "B850M 主板(AM5·参考价)"),
        _db_item(prices, "内存", "DDR5 16G x2 (32G) 套条", 799),
        _db_item(prices, "固态硬盘", "1TB NVMe (PCIe4.0)", 399),
        _ref_item("电源", "850W 金牌电源(参考价)"),
        _ref_item("机箱", "ATX 机箱(参考价)"),
    ], "9800X3D 是当前游戏帧率天花板，AM5/DDR5 平台升级空间大。")

    return systems


# ---------------------------------------------------------------- 散热器
def get_case_cooler_height(periphs):
    """优先取"限高 xxmm"，其次取机箱规格里第一个 mm 数（避免把显卡限长当成限高）"""
    for p in periphs or []:
        if "机箱" not in p.get("part", ""):
            continue
        spec = p.get("spec", "")
        m = re.search(r"限高\s*(\d+)\s*mm", spec)
        if m:
            return int(m.group(1))
        m = re.search(r"(\d+)\s*mm", spec)
        if m:
            return int(m.group(1))
    return None


COOLER_DB = [
    {"name": "乔思伯 HX6280", "height": 148, "tdp": 260, "price": 254, "type": "双塔六热管", "am5": True},
    {"name": "乔思伯 CR-3000E", "height": 155, "tdp": 260, "price": 129, "type": "双塔六热管", "am5": True},
    {"name": "利民 PA120 SE 青春版", "height": 155, "tdp": 245, "price": 179, "type": "双塔六热管", "am5": True},
    {"name": "利民 PA120 VISION ARGB", "height": 155, "tdp": 245, "price": 249, "type": "双塔六热管", "am5": True},
    {"name": "超频三 RZ620", "height": 154, "tdp": 260, "price": 269, "type": "双塔六热管", "am5": True},
    {"name": "九州风神 冰立方620数显版", "height": 160, "tdp": 260, "price": 319, "type": "双塔六热管", "am5": True},
    {"name": "雅浚 G6 PRO", "height": 155, "tdp": 280, "price": 349, "type": "双塔六热管", "am5": True},
    {"name": "超频三 RZ500", "height": 135, "tdp": 200, "price": 174, "type": "单塔六热管", "am5": True},
    {"name": "利民 AX120R SE", "height": 155, "tdp": 180, "price": 89, "type": "单塔四热管", "am5": False},
    {"name": "利民 PA90 SE", "height": 110, "tdp": 180, "price": 109, "type": "小塔四热管", "am5": True},
    {"name": "利民 PS120 EVO", "height": 155, "tdp": 275, "price": 329, "type": "双塔七热管", "am5": True},
]


def recommend_cooler(periphs, cpu_tdp=180):
    case_h = get_case_cooler_height(periphs)
    if not case_h:
        return None, "未检测到机箱限高参数（请在外设中填写机箱规格，如「限高157mm」）"
    usable_h = case_h - 8
    compatible = [c for c in COOLER_DB if c["height"] <= usable_h]
    if not compatible:
        compatible = [c for c in COOLER_DB if c["height"] <= case_h - 2]
        if not compatible:
            return None, f"机箱限高 {case_h}mm，没有兼容的风冷，建议换水冷或换机箱"
    compatible.sort(key=lambda x: (abs(x["tdp"] - cpu_tdp), -x["tdp"]))
    return {"case_height": case_h, "usable_height": usable_h,
            "recommended": compatible[0], "compatible_list": compatible[:6]}, ""


# ---------------------------------------------------------------- 装机进度
def _sig_tokens(model):
    drop = {"INTEL", "AMD", "NVIDIA", "GEFORCE", "RADEON", "RTX", "GTX", "RX", "TM",
            "GRAPHICS", "CORE", "CPU", "GPU"}
    toks = re.split(r"[\s/()\-]+", (model or "").upper())
    return {t for t in toks if len(t) >= 3 and t not in drop}


def build_parts_status(cfg, periphs):
    cfg = normalize_config(cfg)
    statuses = []
    if cfg:
        cpu = cfg["cpu"]
        if cpu.get("name"):
            statuses.append(("CPU(在用)", cpu["name"], "使用中", "#7ea6ff"))
        g = pick_gpu(cfg)
        if g:
            statuses.append(("显卡(在用)", g.get("name", ""), "使用中", "#7ea6ff"))
        mb = cfg["motherboard"]
        if mb.get("product"):
            statuses.append(("主板", f"{mb.get('manufacturer','')} {mb.get('product','')}".strip(), "使用中", "#7ea6ff"))
        rp = ram_profile(cfg["ram"])
        if rp["total_gb"]:
            statuses.append(("内存", f"{rp['total_gb']}GB {rp['type']}", "使用中", "#7ea6ff"))
        for d in cfg["disks"]:
            if d.get("model"):
                statuses.append(("硬盘", d["model"], "使用中", "#7ea6ff"))

    for p in periphs or []:
        part = p.get("part", "")
        model = p.get("model", "")
        spec = p.get("spec", "")
        label = f"{model} {spec}".strip()
        base_name = part.split("(")[0].strip()
        if "已装机" in part:
            mine = _sig_tokens(model)
            dup = False
            for _part, _model, _status, _c in statuses:
                if _status in ("使用中", "在役") and _model:
                    other = _sig_tokens(_model)
                    if mine and (len(mine & other) >= 2 or
                                 (model and model.upper() in _model.upper())):
                        dup = True
                        break
            if dup:
                continue
        if "已退役" in part:
            statuses.append((base_name, label, "已退役", "#5f6b83"))
        elif "待装机" in part or "等散热器" in part:
            statuses.append((base_name + "(待装)", label, "待装机", "#ffb45c"))
        elif "已装机" in part:
            statuses.append((base_name + "(已装)", label, "已装机", "#7ee0a3"))
        elif "备用" in part:
            statuses.append((base_name, label, "备用", "#5f6b83"))
        else:
            statuses.append((part, label, "在役", "#7ea6ff"))
    return statuses


def build_target_overview(cfg, periphs):
    """待装机部件 → 当前实际 vs 目标；全部来自真实外设与检测值，无写死机型"""
    cfg = normalize_config(cfg)
    target = []
    if not cfg:
        return target
    mb = cfg["motherboard"]
    mb_name = f"{mb.get('manufacturer', '')} {mb.get('product', '')}".strip() or "未检测到"
    cur_map = {
        "CPU": cfg["cpu"].get("name", "") or "未检测到",
        "显卡": (pick_gpu(cfg) or {}).get("name", "") or "未检测到",
        "主板": mb_name,
        "内存": f"{ram_profile(cfg['ram'])['total_gb']}GB {ram_profile(cfg['ram'])['type']}",
        "硬盘": ", ".join(d.get("model", "") for d in cfg["disks"] if d.get("model")) or "未检测到",
        "电源": "",
        "散热器": (get_cooler_info(periphs) or {}).get("model", ""),
    }
    # 当前电源
    for p in periphs or []:
        if "电源" in p.get("part", "") and "已退役" not in p.get("part", "") and "备用" not in p.get("part", ""):
            cur_map["电源"] = f"{p.get('model','')} {p.get('spec','')}".strip()
            break

    for p in periphs or []:
        part = p.get("part", "")
        if "待装机" not in part:
            continue
        base = part.split("(")[0].strip()
        goal = f"{p.get('model','')} {p.get('spec','')}".strip()
        cur = cur_map.get(base, "未检测到")
        if not cur or cur == "未检测到" or (p.get("model") and p["model"] not in cur):
            target.append((base, cur or "未检测到", goal))
    # 散热不足且没有待装散热器时，提示待换
    cooler = get_cooler_info(periphs)
    need = cpu_cool_load(cfg["cpu"])
    if cooler and cooler.get("tdp") and cooler["tdp"] < need - 10 and \
            not any("散热" in p.get("part", "") and "待装机" in p.get("part", "") for p in periphs or []):
        target.append(("散热器", cooler.get("label", ""), f"待更换（CPU 满载需求 ≈{need}W）"))
    return target


# ---------------------------------------------------------------- 二手残值
def _match_price(prices, cat, needle):
    best = None
    for it in _cat(prices, cat):
        if needle.upper() in (it.get("name") or "").upper():
            best = it
            break
    return best


def estimate_resale(cfg, periphs, prices=None):
    """二手估价：由行情现价折价推算（标注估算），无行情则不出该行，不写死数字

    DEV-270-004A：只有正数现价才参与估算；0/缺失/非法值不折算成「≈0 元」。
    """
    cfg = normalize_config(cfg)
    out = []
    if not cfg or not prices:
        return out

    cpu = cfg["cpu"]["name"]
    cp = cpu_profile(cfg["cpu"])
    if cpu and cp["brand"] == "Intel" and cp["gen"]:
        m = re.search(r"I\d-(\d{3,5})", cpu.upper())
        key = m.group(1) if m else ""
        it = _match_price(prices, "CPU", key) if key else None
        cur = it.get("cur") if it else None
        if isinstance(cur, (int, float)) and cur > 0 and cp["rank"] is not None:
            lo, hi = int(cur * 0.55), int(cur * 0.7)
            out.append(("CPU(在用)", cpu, f"≈{lo:,}-{hi:,}元",
                        "估算：按行情现价约 5.5-7 折（二手）"))

    g = pick_gpu(cfg)
    if g:
        gname = g.get("name", "")
        short = gpu_short(gname)
        it = _match_price(prices, "显卡", short.split(" ")[0] + " " + " ".join(short.split(" ")[1:3]))
        cur = it.get("cur") if it else None
        if isinstance(cur, (int, float)) and cur > 0 and gpu_profile(gname)["known"]:
            lo, hi = int(cur * 0.5), int(cur * 0.65)
            out.append(("显卡(在用)", gname, f"≈{lo:,}-{hi:,}元",
                        "估算：按行情现价约 5-6.5 折（二手）"))

    rp = ram_profile(cfg["ram"])
    if rp["total_gb"] and rp["type"] in ("DDR4", "DDR5"):
        if rp["type"] == "DDR4":
            it = _match_price(prices, "内存", "DDR4 16G")
            per16 = it.get("cur") if it else None
        else:
            it = _match_price(prices, "内存", "DDR5 16G")
            per16 = (it.get("cur") / 2) if it and isinstance(it.get("cur"), (int, float)) else None
        if isinstance(per16, (int, float)) and per16 > 0:
            val = per16 * (rp["total_gb"] / 16) * 0.5
            out.append(("内存(在用)", f"{rp['total_gb']}GB {rp['type']} {rp['speed_mhz']}MHz",
                        f"≈{int(val * 0.85):,}-{int(val * 1.1):,}元",
                        "估算：按行情单条价×容量，约 5 折（二手）"))

    disks = cfg["disks"]
    for d in disks[:2]:
        m = (d.get("model") or "").upper()
        cat = "固态硬盘"
        needle = "1TB" if ("1TB" in m or "1T" in m) else ("500G" if ("500G" in m or "512G" in m) else None)
        if not needle:
            continue
        it = _match_price(prices, cat, needle + " NVMe")
        cur = it.get("cur") if it else None
        if isinstance(cur, (int, float)) and cur > 0:
            out.append(("硬盘(在用)", d.get("model", ""), f"≈{int(cur * 0.35):,}-{int(cur * 0.5):,}元",
                        "估算：按行情现价约 3.5-5 折（二手）"))
    return out


# ---------------------------------------------------------------- HTML
def esc(s):
    return html.escape(str(s))


def _fmt_price(v):
    """价格单元格文本：有价带 ¥ 与千分位，缺价 / 空串统一 —（DEV-270-005B）。

    口径：单元格层只用「—」；聚合态（方案总价、预算胶囊、复制清单总额）用
    「总价待补」。不再出现 ¥待补、裸 ¥、价格待补三种写法并存。
    """
    if v is None or str(v).strip() == "":
        return "—"
    out = []
    for part in str(v).split('-'):
        part = part.strip().lstrip('¥')
        out.append(f"¥{int(part):,}" if part.isdigit() else part)
    return '-'.join(out)


# ---------------------------------------------------------------- 报告引擎
def _report_services():
    """报告引擎的运行期依赖：全部指向本模块既有实现，不复制第二套口径。"""
    return ReportServices(
        esc=esc,
        fmt_price=_fmt_price,
        normalize_config=normalize_config,
        cpu_profile=cpu_profile,
        gpu_profile=gpu_profile,
        ram_profile=ram_profile,
        gpu_name=gpu_name,
        gpu_short=gpu_short,
        pick_gpu=pick_gpu,
        cpu_power_estimate=cpu_power_estimate,
        cpu_cool_load=cpu_cool_load,
        get_cooler_info=get_cooler_info,
        ram_freq_note=ram_freq_note,
        recommend_cooler=recommend_cooler,
        estimate_resale=estimate_resale,
        build_parts_status=build_parts_status,
        build_target_overview=build_target_overview,
        build_recommended_systems=build_recommended_systems,
        host_notes=host_notes,
        plan_empty_reason=plan_empty_reason,
        safe_json=_safe_json,
        logger=LOG,
        snap_dir=SNAP_DIR,
    )


def build_html(cfg, prices, rows, bottleneck, plan, psu_watt, periphs,
               budget="不设限", usage="纯游戏"):
    """生成报告 HTML（兼容入口，签名与返回值和 DEV-270-004 重构前一致）。

    自 DEV-270-004 起渲染由 scripts/report/ 包完成：
    数据准备在 report.model，章节渲染在 report.sections_*，最终拼装在 report.layout。
    ``snap_dir`` 每次调用时从模块级 ``SNAP_DIR`` 读取，monkeypatch 该常量仍然生效。
    """
    return render_report(cfg, prices, rows, bottleneck, plan, psu_watt, periphs,
                         budget=budget, usage=usage, services=_report_services())


def generate_html(cfg, prices, periphs, budget="不设限", usage="纯游戏"):
    cfg = normalize_config(cfg) if cfg else {}
    rows = evaluate(cfg, periphs)
    bottleneck = detect_bottleneck(rows)
    # 报告用「用户外设 + 系统自动检测外设（显示器/网卡）」的合并列表，
    # 让报告里的显示器刷新率/网卡等信息与评测口径一致
    try:
        periphs_all = periph_eval.combined_items(cfg, periphs)
    except Exception:
        periphs_all = periphs
    psu_watt = get_max_psu_watt(periphs_all)
    plan = gen_upgrade_plan(cfg, prices, psu_watt, budget=budget, usage=usage, periphs=periphs_all)
    return build_html(cfg, prices, rows, bottleneck, plan, psu_watt, periphs_all, budget, usage)


def main():
    cfg, prices, periphs = load()
    html_out = generate_html(cfg, prices, periphs)
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        f.write(html_out)
    print(f"报告已生成: {OUT_PATH}")
    try:
        webbrowser.open(OUT_PATH)
    except Exception:
        pass


if __name__ == "__main__":
    main()
