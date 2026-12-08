# -*- coding: utf-8 -*-
"""
电脑配置评测 + 升级方案 + 行情报告 生成器（通用版）
核心: generate_html(cfg, prices, periphs) -> html 字符串
原则:
  - 只引用当前被评测电脑的实际检测数据；
  - 识别不到就显示"未检测到/未提供"，不猜成某个具体型号；
  - 开发者本机经验隔离在 data/host_notes.json，条件不匹配时不出现。
"""
import json, os, html, datetime, webbrowser, sys, re, tempfile, math

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from core.contract import (
    normalize_config, pick_gpu, gpu_name, gpu_profile, gpu_short,
    cpu_profile, cpu_power_estimate, ram_profile, ram_type_name, ram_speed,
    platform_mature, host_notes, set_host_notes_path, get_logger,
)
from core.budget import budget_limit, plan_total, filter_plans, money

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


def get_cooler_info(periphs):
    for p in periphs or []:
        part = p.get("part", "")
        if "散热" not in part or "已退役" in part or "备用" in part:
            continue
        spec = p.get("spec", "")
        tdp = None
        m = re.search(r"(\d+)\s*W\s*解热", spec)
        if m:
            tdp = int(m.group(1))
        height = None
        m2 = re.search(r"高\s*(\d+)\s*mm", spec)
        if m2:
            height = int(m2.group(1))
        return {"model": p.get("model", ""), "tdp": tdp, "height": height,
                "label": f"{p.get('model','')} {spec}".strip(),
                "score": p.get("score", 5), "note": p.get("note", "")}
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
def evaluate(cfg, periphs):
    """分项评分，返回 list[(名称, 值, 评分, 评语, 颜色)]"""
    cfg = normalize_config(cfg)
    rows = []
    if not cfg:
        return rows

    os_name = cfg["os"].get("name") or ""
    rows.append(("操作系统", os_name or "未检测到", 6, "Windows 平台" if os_name else "未检测到系统信息", "#7ea6ff"))

    cpu = cfg["cpu"]
    cp = cpu_profile(cpu)
    cscore = {3: 8.5, 2: 7.0, 1: 5.5, 0: 3.5}.get(cp["rank"])
    if cscore is None:
        cscore = 5.0 if cp["cores"] >= 6 else 4.0
    cnote = f"{cp['cores'] or '?'}核{cp['threads'] or '?'}线程 · {cp['label']}"
    ccolor = "#2b8a3e" if cscore >= 8 else ("#3a6ea5" if cscore >= 5.5 else
                                            ("#b0582e" if cscore >= 4 else "#d9573a"))
    rows.append(("CPU", cp["name"] or "未检测到", cscore, cnote, ccolor))

    g = pick_gpu(cfg)
    if g:
        gname = g.get("name") or "未知"
        gp = gpu_profile(gname)
        gscore = {3: 8.5, 2: 7.0, 1: 6.0, 0: 3.0, -1: 2.5}.get(gp["rank"], 5.0)
        gnote = gp["label"]
        if not gp["known"]:
            gnote = "型号未收录，档位无法判断（评分仅供占位）"
        vb = g.get("vram_bytes")
        if vb:
            gnote += f" · 显存{int(vb / 1024 / 1024 / 1024) if vb >= 1024**3 else 0}GB"
        gcolor = "#2b8a3e" if gscore >= 8 else ("#3a6ea5" if gscore >= 6 else
                                                ("#b0582e" if gscore >= 4 else "#d9573a"))
        rows.append(("显卡", gname, gscore, gnote, gcolor))
    else:
        rows.append(("显卡", "未检测到独立显卡", 2, "核显或未安装独显", "#d9573a"))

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
        rscore, cap_note = 4, "未读取到容量"
    rtype, rspeed = rp["type"], rp["speed_mhz"]
    rows.append(("内存", f"{total}GB {rtype} {rspeed}MHz".replace("  MHz", " MHz").replace(" MHz", "MHz"),
                 rscore, f"{cap_note} · {ram_freq_note(rtype, rspeed)}", "#3a6ea5"))

    mb = cfg["motherboard"]
    mbname = (mb.get("manufacturer", "") + " " + mb.get("product", "")).strip()
    rows.append(("主板", mbname or "未检测到", 6,
                 "平台决定升级空间" if mbname else "未检测到主板信息（升级兼容性无法校验）", "#7ea6ff"))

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
            dscore, dnote, dcolor = 5, "容量未读取", "#3a6ea5"
        tags = sorted({f"{d.get('bus_type')} {d.get('media_type')}".strip()
                       for d in disks if d.get("bus_type") and d.get("media_type")})
        if tags:
            dnote += " · " + " / ".join(tags)
        rows.append(("硬盘", ", ".join(parts), dscore, dnote, dcolor))
    else:
        rows.append(("硬盘", "未检测到", 5, "未读取到硬盘信息", "#3a6ea5"))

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

    # 外设：跳过已退役/备用；"已装机"且系统已检测到同类部件时不再重复
    detected = {"CPU", "显卡", "主板", "内存", "硬盘"}
    for p in periphs or []:
        part = p.get("part", "")
        base = part.split("(")[0].strip()
        if "已退役" in part or "备用" in part:
            continue
        if base in detected and ("已装机" in part or "在用" in part):
            continue
        score = p.get("score", 5)
        try:
            score = float(score)
        except (TypeError, ValueError):
            score = 5.0
        color = "#2b8a3e" if score >= 8 else ("#3a6ea5" if score >= 6 else
                                              ("#b0582e" if score >= 4.5 else "#d9573a"))
        rows.append((part or "未命名外设", f"{p.get('model','')} {p.get('spec','')}".strip(),
                     score, p.get("note", ""), color))
    return rows


def detect_bottleneck(rows):
    """在役部件最小分项；排除固定基准、温度监测与已装机/已退役项"""
    if not rows:
        return "无明显短板"
    fixed = ("操作系统", "主板", "GPU温度", "温度")
    active = [r for r in rows
              if "已退役" not in r[0] and "备用" not in r[0] and "已装机" not in r[0]
              and r[0] not in fixed]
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


def _mk(part, model, price, link="#"):
    return {"part": part, "model": model, "price": price, "link": link}


def _pack(title, items, note):
    total = plan_total(items)
    return {"title": title, "items": items, "note": note, "total": total,
            "budget": money(total) if total is not None else "价格待补"}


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
    g5070 = _mk("显卡", "RTX 5070 12G", *_price_of(prices, "显卡", "RTX 5070 12G"))
    g9070 = _mk("显卡", "RX 9070 16G", *_price_of(prices, "显卡", "RX 9070 16G"))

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
        if cp["brand"] == "Intel" and (cp["gen"] or 0) >= 12:
            add("方案A · CPU 升级（同平台）", [_mk("CPU", "i5-14600KF 盒装", *_price_of(prices, "CPU", "i5-14600KF 盒装"))],
                "主板为 Intel 12 代及以后平台，可在不换主板的前提下升级 CPU；"
                "升级前确认主板供电与 BIOS 支持。")
        elif cp["brand"] == "AMD" and (cp["gen"] or 0) >= 7000:
            add("方案A · CPU 升级（AM5 平台）", [_mk("CPU", "AMD 9800X3D 盒装", *_price_of(prices, "CPU", "AMD 9800X3D 盒装"))],
                "AM5 平台可直接升级到 9800X3D（游戏帧率提升明显）；需确认主板 BIOS 与散热能力。")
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
                items = [_mk("散热器", c["name"], c["price"], "#") for c in rec["compatible_list"][:2]]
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


def _db_item(prices, catname, name, fallback):
    cur, link = _price_of(prices, catname, name)
    price = cur if isinstance(cur, (int, float)) else fallback
    return {"part": catname, "model": name, "price": price, "link": link}


def _ref_item(part, model):
    return {"part": part, "model": model, "price": SUPPORT_REF_PRICE[model], "link": "#"}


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
    m16_2 = {"part": "内存", "model": "DDR4 16G×2（共32G）", "price": m16["price"] * 2, "link": m16["link"]}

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
    """二手估价：由行情现价折价推算（标注估算），无行情则不出该行，不写死数字"""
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
        if isinstance(cur, (int, float)) and cp["rank"] is not None:
            lo, hi = int(cur * 0.55), int(cur * 0.7)
            out.append(("CPU(在用)", cpu, f"≈{lo:,}-{hi:,}元",
                        "估算：按行情现价约 5.5-7 折（二手）"))

    g = pick_gpu(cfg)
    if g:
        gname = g.get("name", "")
        short = gpu_short(gname)
        it = _match_price(prices, "显卡", short.split(" ")[0] + " " + " ".join(short.split(" ")[1:3]))
        cur = it.get("cur") if it else None
        if isinstance(cur, (int, float)) and gpu_profile(gname)["known"]:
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
        if isinstance(cur, (int, float)):
            out.append(("硬盘(在用)", d.get("model", ""), f"≈{int(cur * 0.35):,}-{int(cur * 0.5):,}元",
                        "估算：按行情现价约 3.5-5 折（二手）"))
    return out


# ---------------------------------------------------------------- HTML
def esc(s):
    return html.escape(str(s))


def _fmt_price(v):
    if v is None:
        return "待补"
    out = []
    for part in str(v).split('-'):
        part = part.strip().lstrip('¥')
        out.append(f"{int(part):,}" if part.isdigit() else part)
    return '-'.join(out)


def build_html(cfg, prices, rows, bottleneck, plan, psu_watt, periphs,
               budget="不设限", usage="纯游戏"):
    cfg = normalize_config(cfg)
    prices = prices or {"categories": [], "meta": {}}
    meta = prices.get("meta", {}) or {}
    mature = platform_mature(cfg)
    cp = cpu_profile(cfg["cpu"]) if cfg else cpu_profile({})
    gp = gpu_profile(gpu_name(cfg)) if cfg else gpu_profile("")
    rp = ram_profile(cfg["ram"]) if cfg else ram_profile({})
    cooler = get_cooler_info(periphs or [])
    cool_need = cpu_cool_load(cfg["cpu"]) if cfg else 0
    cooler_adequate = bool(cooler and cooler.get("tdp") and cooler["tdp"] >= cool_need - 10)

    # 行情卡片
    price_cards = ""
    for cat in prices.get("categories", []):
        if not cat.get("items"):
            continue
        items_html = ""
        for it in cat["items"]:
            cur = it.get("cur")
            low = it.get("low")
            high = it.get("high")
            if not all(isinstance(x, (int, float)) for x in (cur, low, high)):
                cur = cur if isinstance(cur, (int, float)) else 0
                low = low if isinstance(low, (int, float)) else cur
                high = high if isinstance(high, (int, float)) else cur
            pos = int((cur - low) / (high - low) * 100) if high > low else 50
            pos = max(0, min(100, pos))
            bar_color = "#7ee0a3" if pos < 33 else ("#ffb45c" if pos < 66 else "#ff8a8a")
            if pos < 20:
                stars, buy_tip, star_color = "★★★★★", "历史低位，推荐入手", "#7ee0a3"
            elif pos < 40:
                stars, buy_tip, star_color = "★★★★☆", "偏低，可入手", "#7ee0a3"
            elif pos < 60:
                stars, buy_tip, star_color = "★★★☆☆", "中位，不急", "#ffb45c"
            elif pos < 80:
                stars, buy_tip, star_color = "★★☆☆☆", "偏高，建议观望", "#ff8a8a"
            else:
                stars, buy_tip, star_color = "★☆☆☆☆", "高位，不建议现在买", "#ff8a8a"
            src_raw = str(it.get("source", "—"))
            is_live = bool(it.get("live_fetched_at")) or ("ZOL" in src_raw)
            if is_live:
                plat = src_raw.split("ZOL")[0].strip().strip("。·，、,.-")
                src_cell = (f'<b style="color:#c3cbdb;font-weight:600;">{esc(plat)}</b><br>'
                            f'<span class="dim">ZOL 实时</span>') if plat else '<span class="dim">ZOL 参考报价</span>'
            else:
                src_cell = (f'<b style="color:#c3cbdb;font-weight:600;">{esc(src_raw)}</b><br>'
                            f'<span class="dim">内置基线</span>')
            items_html += f"""
            <tr>
              <td><b>{esc(it.get('name',''))}</b><br><span class="dim">{esc(it.get('status',''))}</span></td>
              <td class="num">¥{cur:,}</td>
              <td class="num low">¥{low:,}</td>
              <td class="num high">¥{high:,}</td>
              <td class="num {('up' if it.get('trend') in ('涨','暴涨') else ('down' if it.get('trend') == '跌' else 'flat'))}">{esc(it.get('trend',''))}</td>
              <td><div style="background:#1b2233;border-radius:3px;height:6px;width:100%;position:relative;"><div style="background:{bar_color};border-radius:3px;height:6px;width:{pos}%;"></div></div><span class="dim">现价位置 {pos}%</span></td>
              <td style="color:{star_color};font-weight:700;">{stars}<br><span class="dim" style="color:{star_color};">{buy_tip}</span></td>
              <td>{src_cell}</td>
              <td><a href="{esc(it.get('link','#'))}" target="_blank">比价</a></td>
            </tr>"""
        price_cards += f"""
        <div class="card">
          <div class="card-title">{esc(cat.get('name',''))}</div>
          <table class="pt">
            <colgroup><col style="width:21%"><col style="width:8%"><col style="width:8%"><col style="width:8%"><col style="width:7%"><col style="width:14%"><col style="width:12%"><col style="width:15%"><col style="width:7%"></colgroup>
            <thead><tr><th>型号</th><th>现价</th><th>历史最低</th><th>历史最高</th><th>涨跌</th><th>价格位置</th><th>性价比</th><th>平台/店铺</th><th>比价</th></tr></thead>
            <tbody>{items_html}</tbody>
          </table>
        </div>"""
    if not price_cards:
        price_cards = '<div class="card">行情库为空，暂时无法展示行情。</div>'

    ev_rows = ""
    for name, val, score, note, color in rows:
        pct = int(score * 10)
        ev_rows += f"""
        <tr>
          <td><b>{esc(name)}</b></td>
          <td>{esc(val)}</td>
          <td class="bar"><div class="barwrap"><div class="barfill" style="width:{pct}%;background:{color}"></div></div></td>
          <td class="num">{score:.1f}</td>
          <td>{esc(note)}</td>
        </tr>"""

    # 雷达：核心四维 + 有外设时补第五维（外设均值）
    # 内联 SVG 直接写进 HTML：不依赖 CDN、不依赖浏览器执行 JS，离线双击也能看到图
    radar_names, radar_vals, radar_items = [], [], []
    core_names = ("CPU", "显卡", "内存", "硬盘")
    for name, val, score, note, color in rows:
        if name in core_names:
            radar_names.append(name)
            radar_vals.append(round(score, 1))
            radar_items.append((name, round(score, 1), color))
    ext = [r for r in rows if r[0] not in core_names and r[0] not in ("操作系统", "主板", "温度", "GPU温度")]
    if ext:
        avg = round(sum(r[2] for r in ext) / len(ext), 1)
        radar_names.append("外设")
        radar_vals.append(avg)
        radar_items.append(("外设", avg, "#7ea6ff"))
    if not radar_names:
        radar_names = ["CPU", "显卡", "内存", "硬盘"]
        radar_vals = [0, 0, 0, 0]
    avg_score = round(sum(radar_vals) / len(radar_vals), 1) if radar_vals else 0.0
    dim_n = len(radar_names)

    rc_x, rc_y, rc_r = 210.0, 165.0, 120.0
    rc_step = 2 * math.pi / dim_n
    rc_angles = [math.pi / 2 - k * rc_step for k in range(dim_n)]

    def _rc_pt(angle, radius):
        return (rc_x + radius * math.cos(angle), rc_y - radius * math.sin(angle))

    radar_grid = ""
    for frac in (0.25, 0.5, 0.75, 1.0):
        ring = " ".join("%.1f,%.1f" % _rc_pt(a, rc_r * frac) for a in rc_angles)
        radar_grid += '<polygon points="%s" fill="none" stroke="#243049" stroke-width="1"/>' % ring
    for a in rc_angles:
        x1, y1 = _rc_pt(a, 0)
        x2, y2 = _rc_pt(a, rc_r)
        radar_grid += ('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#243049" '
                       'stroke-width="1"/>' % (x1, y1, x2, y2))
    radar_grid += '<circle cx="%.1f" cy="%.1f" r="2.4" fill="#3a4a66"/>' % (rc_x, rc_y)

    def _rc_norm(v):
        return rc_r * max(0.0, min(10.0, float(v))) / 10.0

    radar_shape = " ".join("%.1f,%.1f" % _rc_pt(a, _rc_norm(v))
                           for a, v in zip(rc_angles, radar_vals))
    radar_dots = "".join('<circle cx="%.1f" cy="%.1f" r="3.2" fill="#7ea6ff"/>' % _rc_pt(a, _rc_norm(v))
                         for a, v in zip(rc_angles, radar_vals))
    radar_labels = ""
    for a, nm in zip(rc_angles, radar_names):
        lx, ly = _rc_pt(a, rc_r + 20)
        cos_a = math.cos(a)
        anchor = "middle"
        if cos_a > 0.35:
            anchor = "start"
        elif cos_a < -0.35:
            anchor = "end"
        radar_labels += ('<text x="%.1f" y="%.1f" fill="#aab4c8" font-size="12" text-anchor="%s" '
                         'dominant-baseline="middle">%s</text>' % (lx, ly, anchor, esc(nm)))
    radar_alt = esc("、".join("%s %.1f" % (n, v) for n, v in zip(radar_names, radar_vals)))
    radar_svg = ('<svg viewBox="0 0 440 330" preserveAspectRatio="xMidYMid meet" '
                 'style="width:100%%;height:300px;display:block" role="img" '
                 'aria-label="评分雷达图：%s">'
                 '%s<circle cx="%.1f" cy="%.1f" r="0" fill="none"/>'
                 '<polygon points="%s" fill="rgba(126,166,255,0.28)" stroke="#7ea6ff" stroke-width="1.6"/>'
                 '%s%s'
                 '</svg>' % (radar_alt, radar_grid, rc_x, rc_y, radar_shape, radar_dots, radar_labels))
    radar_side_rows = ""
    for name, score, color in radar_items:
        radar_side_rows += f"""
        <div class="rs-row">
          <span class="rs-name">{esc(name)}</span>
          <span class="rs-bar"><i style="width:{min(score * 10, 100):.0f}%;background:{color or '#7ea6ff'};"></i></span>
          <span class="rs-val">{score:.1f}</span>
        </div>"""

    # 升级前后对比：只展示方案里真实存在的 CPU/显卡项
    upgrade_compare = ""
    if plan:
        changed = {}
        for it in plan[0].get("items", []):
            if it.get("part") in ("显卡", "CPU"):
                changed.setdefault(it["part"], it)
        if changed:
            comp_rows = ""
            if "CPU" in changed:
                old_cp, new_cp = cp, cpu_profile({"name": changed["CPU"]["model"]})
                delta = (f"档位 {old_cp['label']} → {new_cp['label']}" if new_cp["rank"] is not None
                         else "目标型号档位未收录，性能以实测为准")
                comp_rows += f"""<tr><td><b>CPU</b></td><td>{esc(old_cp['name'])}</td><td>{esc(changed['CPU']['model'])}</td><td class="dim">{esc(delta)}</td></tr>"""
            if "显卡" in changed:
                old_gp = gp
                new_gp = gpu_profile(changed["显卡"]["model"])
                delta = (f"档位 {old_gp['label']} → {new_gp['label']}" if (new_gp["rank"] is not None and old_gp["rank"] is not None)
                         else "目标型号档位未收录，性能以实测为准")
                comp_rows += f"""<tr><td><b>显卡</b></td><td>{esc(gpu_short(gpu_name(cfg)) or '未检测到')}</td><td>{esc(changed['显卡']['model'])}</td><td class="dim">{esc(delta)}</td></tr>"""
            upgrade_compare = f"""
        <div class="card">
          <div class="card-title">升级前后对比（{esc(plan[0]['title'])}）</div>
          <table class="pt">
            <colgroup><col style="width:14%"><col style="width:32%"><col style="width:30%"><col style="width:24%"></colgroup>
            <thead><tr><th>项目</th><th>当前</th><th>升级后</th><th>档位变化（估算）</th></tr></thead>
            <tbody>{comp_rows}</tbody>
          </table>
          <div class="plan-note">档位变化为型号识别的定性判断，不是跑分；实际帧率受 CPU、内存、散热与游戏设置影响。</div>
        </div>"""

    # 功耗
    power_section = ""
    if cfg:
        cpu_tdp = cpu_power_estimate(cfg["cpu"])
        gpu_tdp = gp.get("tdp")
        gpu_tdp_txt = f"≈{gpu_tdp}W" if gp["rank"] in (0, 1, 2, 3) else "未识别/核显"
        base_w = 90
        total_tdp = cpu_tdp + (gpu_tdp if isinstance(gpu_tdp, (int, float)) and gp["rank"] not in (-1, -2, None) else 0) + base_w
        if isinstance(psu_watt, (int, float)) and psu_watt > 0:
            margin_pct = int((psu_watt - total_tdp) / psu_watt * 100)
        else:
            margin_pct = None
        if margin_pct is None:
            margin_status, margin_color, margin_txt = "未填写电源，无法评估", "#ffb45c", "—"
        elif margin_pct >= 40:
            margin_status, margin_color, margin_txt = "非常充足", "#7ee0a3", f"{margin_pct}%"
        elif margin_pct >= 20:
            margin_status, margin_color, margin_txt = "充足", "#7ee0a3", f"{margin_pct}%"
        elif margin_pct >= 10:
            margin_status, margin_color, margin_txt = "够用", "#ffb45c", f"{margin_pct}%"
        else:
            margin_status, margin_color, margin_txt = "偏紧，建议换更大电源", "#ff8a8a", f"{margin_pct}%"
        power_section = f"""
        <div class="card">
          <div class="card-title">功耗测算与电源余量（估算）</div>
          <table class="pt">
            <colgroup><col style="width:30%"><col style="width:35%"><col style="width:35%"></colgroup>
            <thead><tr><th>部件</th><th>满载功耗估算</th><th>备注</th></tr></thead>
            <tbody>
              <tr><td><b>CPU</b></td><td class="num">≈{cpu_tdp}W</td><td>{esc(cp['name'])}（按型号/核心估算）</td></tr>
              <tr><td><b>显卡</b></td><td class="num">{gpu_tdp_txt}</td><td>{esc(gpu_short(gpu_name(cfg))) if gpu_name(cfg) else '核显或无独显'}</td></tr>
              <tr><td><b>主板/内存/硬盘/风扇</b></td><td class="num">≈{base_w}W</td><td>基础功耗</td></tr>
              <tr style="background:#1b2233;"><td><b>整机满载</b></td><td class="num"><b>≈{total_tdp}W</b></td><td>瞬时峰值可能更高</td></tr>
              <tr><td><b>电源额定</b></td><td class="num">{f'{psu_watt}W' if psu_watt else '未填写'}</td><td>来自外设配置</td></tr>
              <tr style="background:#1b2233;"><td><b>电源余量</b></td><td class="num" style="color:{margin_color};font-weight:700;">{margin_txt}</td><td style="color:{margin_color};">{margin_status}</td></tr>
            </tbody>
          </table>
        </div>"""

    # 帧率（按档位估算，非实测）
    game_section = ""
    if cfg:
        monitor_hz = None
        for p in periphs or []:
            if "显示器" in p.get("part", ""):
                m = re.search(r"(\d{2,3})\s*Hz", p.get("spec", ""))
                if m:
                    monitor_hz = int(m.group(1))
                break
        fps_map = {
            3: {"三角洲行动": "180-220", "地平线5": "180-210", "赛博朋克2077": "90-120"},
            2: {"三角洲行动": "120-150", "地平线5": "140-160", "赛博朋克2077": "65-85"},
            1: {"三角洲行动": "80-100", "地平线5": "100-120", "赛博朋克2077": "40-55"},
            0: {"三角洲行动": "40-55", "地平线5": "50-60", "赛博朋克2077": "20-30"},
            -1: {"三角洲行动": "25-35", "地平线5": "30-40", "赛博朋克2077": "10-18"},
        }
        cur_fps = fps_map.get(gp["rank"])
        game_rows = ""
        if cur_fps:
            for gkey, val in cur_fps.items():
                if monitor_hz:
                    top = int(val.split("-")[1])
                    verdict = (f"可吃满 {monitor_hz}Hz" if top >= monitor_hz else
                               (f"接近 {monitor_hz}Hz" if top >= monitor_hz * 0.8 else "需降画质"))
                    hook = f"{verdict}"
                else:
                    hook = "未检测到显示器刷新率"
                game_rows += f"""
              <tr><td><b>{esc(gkey)}</b></td><td class="num">{val} fps</td>
                  <td class="dim">{esc(hook)}</td><td class="dim">2K 高画质，估算值</td></tr>"""
            game_note = ("注：帧率为按显卡档位给出的估算区间（非实测），不同游戏/驱动/画质差异较大；"
                         "未识别或核显平台不提供估算。")
        else:
            game_rows = f"""
              <tr><td><b>—</b></td><td class="num">无法估算</td>
                  <td class="dim">显卡型号未收录</td><td class="dim">请提供具体型号或实测帧率</td></tr>"""
            game_note = "注：当前显卡型号不在知识库内，无法给出帧率估算，不做猜测。"
        game_section = f"""
        <div class="card">
          <div class="card-title">游戏帧率预估（2K 高画质 · 估算）</div>
          <table class="pt">
            <colgroup><col style="width:24%"><col style="width:22%"><col style="width:26%"><col style="width:28%"></colgroup>
            <thead><tr><th>游戏</th><th>当前帧率</th><th>显示器匹配</th><th>画质设定</th></tr></thead>
            <tbody>{game_rows}</tbody>
          </table>
          <div class="plan-note">{game_note}</div>
        </div>"""

    # 快照对比
    snapshot_section = ""
    try:
        snap_dir = SNAP_DIR
        if os.path.isdir(snap_dir):
            snaps = sorted([f for f in os.listdir(snap_dir) if f.startswith("snap_") and f.endswith(".json")])
            for old in snaps[:-10]:
                try:
                    os.remove(os.path.join(snap_dir, old))
                except Exception:
                    pass
            snaps = snaps[-10:]
            last_cfg = None
            if len(snaps) >= 2 and cfg:
                last_cfg = _safe_json(os.path.join(snap_dir, snaps[-2]))
            if not isinstance(last_cfg, dict):
                last_cfg = None
            if last_cfg:
                last_cpu = (last_cfg.get("cpu") or {}).get("name", "未知")
                last_gpu = gpu_name(last_cfg) or "未知"
                cur_cpu = cfg["cpu"].get("name", "未知")
                cur_gpu = gpu_name(cfg) or "未知"
                cpu_changed = "（已变化）" if last_cpu != cur_cpu and cur_cpu != "未知" else ""
                gpu_changed = "（已变化）" if last_gpu != cur_gpu and cur_gpu != "未知" else ""
                last_date = snaps[-2][5:13]
                snapshot_section = f"""
        <div class="card">
          <div class="card-title">配置快照对比（上次：{last_date}）</div>
          <table class="pt">
            <colgroup><col style="width:20%"><col style="width:40%"><col style="width:40%"></colgroup>
            <thead><tr><th>部件</th><th>上次配置</th><th>当前配置</th></tr></thead>
            <tbody>
              <tr><td><b>CPU</b></td><td>{esc(last_cpu)}</td><td>{esc(cur_cpu)}{cpu_changed}</td></tr>
              <tr><td><b>显卡</b></td><td>{esc(last_gpu)}</td><td>{esc(cur_gpu)}{gpu_changed}</td></tr>
            </tbody>
          </table>
        </div>"""
    except Exception:
        LOG.exception("快照对比生成失败")

    # 散热器
    cooler_section = ""
    cpu_tdp_est = cool_need or 180
    for p in periphs or []:
        if "待装机" in p.get("part", "") and p.get("model"):
            cpu_tdp_est = max(cpu_tdp_est, cpu_cool_load({"name": p.get("model", "")}))
    cooler_rec, cooler_err = recommend_cooler(periphs or [], cpu_tdp=cpu_tdp_est)
    if cooler_rec:
        best = cooler_rec["recommended"]
        case_h = cooler_rec["case_height"]
        usable_h = cooler_rec.get("usable_height", case_h - 8)
        rows_html = ""
        for c in cooler_rec["compatible_list"]:
            is_best = "★" if c["name"] == best["name"] else ""
            rows_html += f"""
            <tr>
              <td>{is_best} <b>{esc(c['name'])}</b></td>
              <td class="dim">{esc(c['type'])}</td>
              <td class="num">{c['height']}mm</td>
              <td class="num">{c['tdp']}W</td>
              <td class="num low">¥{c['price']}</td>
              <td class="dim">余量{case_h - c['height']}mm</td>
              <td>{'✅ 兼容' if c.get('am5') else '—'}</td>
            </tr>"""
        if cooler_adequate and cooler:
            status_note = (f"当前在用 <b>{esc(cooler['model'])}</b>，标称解热 {cooler.get('tdp')}W，"
                           f"CPU 满载需求估算 ≈{cool_need}W —— 已覆盖，无需更换。"
                           f"下表仅为未来换平台时的备选参考。")
        else:
            status_note = (f"未检测到可用的在用散热器信息，或解热不足 ≈{cool_need}W；"
                           f"按机箱限高 {case_h}mm（保守可用 {usable_h}mm）推荐下表型号，实际以扣具与机箱为准。")
        cooler_section = f"""
        <div class="card">
          <div class="card-title">散热器状态与兼容核对（机箱限高 {case_h}mm · 保守可用 ≈{usable_h}mm）</div>
          <table class="pt">
            <colgroup><col style="width:26%"><col style="width:16%"><col style="width:10%"><col style="width:10%"><col style="width:10%"><col style="width:12%"><col style="width:16%"></colgroup>
            <thead><tr><th>型号</th><th>类型</th><th>高度</th><th>压制</th><th>价格</th><th>侧板余量</th><th>AM5</th></tr></thead>
            <tbody>{rows_html}</tbody>
          </table>
          <div class="plan-note">{status_note}</div>
        </div>"""
    elif cooler_err:
        cooler_section = f"""
        <div class="card">
          <div class="card-title">散热器兼容性检测</div>
          <div class="plan-note">{esc(cooler_err)}</div>
        </div>"""

    # 残值
    resale_data = estimate_resale(cfg, periphs, prices)
    resale_section = ""
    if resale_data:
        rr = ""
        for part, model, price, note in resale_data:
            rr += f"""
            <tr><td><b>{esc(part)}</b></td><td>{esc(model)}</td>
                <td class="num low">{esc(price)}</td><td class="dim">{esc(note)}</td></tr>"""
        resale_section = f"""
        <div class="card">
          <div class="card-title">二手残值估算（升级可回收）</div>
          <table class="pt">
            <colgroup><col style="width:14%"><col style="width:40%"><col style="width:22%"><col style="width:24%"></colgroup>
            <thead><tr><th>部件</th><th>型号</th><th>二手估价</th><th>备注</th></tr></thead>
            <tbody>{rr}</tbody>
          </table>
          <div class="plan-note">注：以上为按行情现价折价的估算区间，实际成色/箱说/保修影响浮动 ±20%。</div>
        </div>"""

    # 装机进度
    parts_status = build_parts_status(cfg, periphs)
    status_section = ""
    if parts_status:
        sr = ""
        for part, model, status, color in parts_status:
            sr += f"""
            <tr><td><b>{esc(part)}</b></td><td>{esc(model)}</td>
                <td><span style="color:{color};font-weight:700;">{esc(status)}</span></td></tr>"""
        status_section = f"""
        <div class="card">
          <div class="card-title">装机进度看板</div>
          <table class="pt">
            <colgroup><col style="width:22%"><col style="width:56%"><col style="width:22%"></colgroup>
            <thead><tr><th>部件</th><th>型号</th><th>状态</th></tr></thead>
            <tbody>{sr}</tbody>
          </table>
          <div class="plan-note">图例：使用中/在役（蓝）· 已装机（绿）· 待装机（橙）· 已退役/备用（灰）。</div>
        </div>"""

    # 目标总览
    target_overview = build_target_overview(cfg, periphs)
    target_section = ""
    if target_overview:
        tr = ""
        for part, cur, goal in target_overview:
            tr += f"""
            <tr><td><b>{esc(part)}</b></td><td>{esc(cur)}</td>
                <td class="low">{esc(goal)}</td></tr>"""
        target_section = f"""
        <div class="card">
          <div class="card-title">目标配置总览（当前 → 升级完成）</div>
          <table class="pt">
            <colgroup><col style="width:14%"><col style="width:43%"><col style="width:43%"></colgroup>
            <thead><tr><th>部件</th><th>当前实际</th><th>升级完成</th></tr></thead>
            <tbody>{tr}</tbody>
          </table>
          <div class="plan-note">仅列出外设库中标记为「待装机」且与当前检测不一致的部件。</div>
        </div>"""
    else:
        target_section = f"""
        <div class="card">
          <div class="card-title">目标配置总览（未检测到待装机部件）</div>
          <div class="plan-note" style="font-size:13.5px;line-height:1.9;">
            未在外设库中发现「待装机」项，因此没有"当前 → 目标"的差异可对比。<br>
            当前可关注项：<b>{esc(bottleneck)}</b>；如需规划整机目标，可在「我的外设」中把待装部件标记为「待装机」。
          </div>
        </div>"""

    # 结论
    if plan:
        conclusion_html = f"""
  <div style="background:linear-gradient(135deg,#11241a,#161c2c);border:1px solid #2b8a3e;border-radius:12px;padding:18px 22px;margin-bottom:22px;">
    <div style="font-size:13px;color:#7ee0a3;font-weight:700;margin-bottom:8px;">📌 核心结论</div>
    <div style="font-size:15px;line-height:1.8;">
      当前最大短板是 <b style="color:#ff8a8a;">{esc(bottleneck)}</b>。<br>
      最推荐方案：<b style="color:#ffb45c;">{esc(plan[0]['title'])}</b>（<b style="color:#7ee0a3;">{esc(plan[0]['budget'])}</b>）。<br>
      内存现状：{rp['total_gb']}GB {esc(rp['type'])} {rp['speed_mhz']}MHz —— {esc(ram_freq_note(rp['type'], rp['speed_mhz']))}。
    </div>
  </div>"""
    else:
        reason = plan_empty_reason(cfg, prices, psu_watt, budget, usage, periphs)
        conclusion_html = f"""
  <div style="background:linear-gradient(135deg,#161c2c,#131c2e);border:1px solid #26314a;border-radius:12px;padding:18px 22px;margin-bottom:22px;">
    <div style="font-size:13px;color:#8fb3ff;font-weight:700;margin-bottom:8px;">📌 核心结论</div>
    <div style="font-size:15px;line-height:1.8;">{esc(reason)}</div>
  </div>"""

    # 开发者备注（隔离）
    notes = host_notes(cfg)
    host_section = ""
    if notes:
        blocks = ""
        for n in notes:
            bullets = "".join(f"<li>{esc(b)}</li>" for b in (n.get("bullets") or []))
            blocks += f"""<div style="margin-bottom:10px;"><b>{esc(n.get('title','开发者实测备注'))}</b><ul style="margin:6px 0 0 18px;padding:0;line-height:1.85;">{bullets}</ul></div>"""
        host_section = f"""
        <div class="card">
          <div class="card-title">开发者本机实测备注（仅当配置匹配时显示）</div>
          <div class="plan-note" style="font-size:13px;">{blocks}</div>
        </div>"""

    plank = ""
    for p in plan:
        items = ""
        for it in p.get("items", []):
            items += f"""<div class="plan-item"><span>{esc(it['part'])}</span><b>{esc(it['model'])}</b><span class="price">¥{_fmt_price(it.get('price'))}</span><a href="{esc(it.get('link','#'))}" target="_blank">比价</a></div>"""
        plank += f"""
        <div class="card plan">
          <div class="plan-head"><span class="plan-title">{esc(p['title'])}</span><span class="plan-budget">{esc(p['budget'])}</span></div>
          {items}
          <div class="plan-note">{esc(p['note'])}</div>
        </div>"""
    if not plank:
        plank = f'<div class="card">{esc(plan_empty_reason(cfg, prices, psu_watt, budget, usage, periphs))}</div>'

    recommended_html = ""
    try:
        for p in build_recommended_systems(prices):
            ritems = ""
            for it in p["items"]:
                ritems += f"""<div class="plan-item"><span>{esc(it['part'])}</span><b>{esc(it['model'])}</b><span class="price">¥{_fmt_price(it.get('price'))}</span><a href="{esc(it.get('link','#'))}" target="_blank">比价</a></div>"""
            recommended_html += f"""
        <div class="card plan">
          <div class="plan-head"><span class="plan-title">{esc(p['title'])}</span><span class="plan-budget">{esc(p['budget'])}</span></div>
          {ritems}
          <div class="plan-note">{esc(p['note'])}</div>
        </div>"""
    except Exception:
        LOG.exception("整机推荐生成失败")
        recommended_html = ""
    if not recommended_html:
        recommended_html = '<div class="card">行情库为空或推荐配置生成失败，请检查 data/prices.json。</div>'

    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    cfg_status = "已检测到本机配置" if cfg else "未检测到配置（请先运行硬件检测）"
    live_at = meta.get("live_fetched_at", "")
    live_txt = live_at if live_at else "未获取（内置基线行情）"
    psu_txt = f"{psu_watt}W" if psu_watt else "未填写"
    gpu_drv = ""
    _g = pick_gpu(cfg) if cfg else None
    if _g and _g.get("driver"):
        gpu_drv = str(_g["driver"])
        if _g.get("driver_date"):
            gpu_drv += f"（{_g['driver_date']}）"
    driver_chip = ('<span class="chip">显卡驱动 <b>%s</b></span>' % esc(gpu_drv)) if gpu_drv else ""
    disclaimer = meta.get("disclaimer", "价格随行情波动，购买前请以电商页面为准。")

    return f"""<!DOCTYPE html>
<html lang="zh-CN" style="margin:0;padding:0;">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>电脑配置评测与升级报告</title>
<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' rx='14' fill='%230F766E'/%3E%3Ctext x='32' y='45' font-size='38' text-anchor='middle' fill='white'%3EP%3C/text%3E%3C/svg%3E">
<style>
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:#0b1018 radial-gradient(900px 500px at 15% -10%, #16233d 0%, rgba(11,16,24,0) 60%) no-repeat;
          color:#e9effb; font-family:'Microsoft YaHei','Segoe UI',system-ui,sans-serif; -webkit-font-smoothing:antialiased; }}
  .wrap {{ max-width:1120px; margin:0 auto; padding:30px 22px 64px; }}
  .hero {{ background:linear-gradient(135deg,#18253f 0%,#131c2e 55%,#101724 100%);
           border:1px solid #26314a; border-radius:18px; padding:26px 26px 20px; margin-bottom:26px;
           box-shadow:0 18px 40px rgba(0,0,0,.35); }}
  .hero-top {{ display:flex; align-items:center; gap:16px; }}
  .logo {{ width:52px; height:52px; border-radius:12px; background:#6f9cff; color:#0a1020;
           font-size:17px; font-weight:800; display:flex; align-items:center; justify-content:center; flex:0 0 auto; }}
  h1 {{ font-size:26px; color:#ffffff; margin:0 0 4px; letter-spacing:.3px; }}
  .sub {{ color:#8a94a8; font-size:12.5px; }}
  .chips {{ display:flex; flex-wrap:wrap; gap:10px; margin-top:18px; }}
  .chip {{ background:#1b2536; border:1px solid #26314a; color:#b9c3d6; font-size:12px;
           padding:7px 13px; border-radius:999px; }}
  .chip b {{ color:#6f9cff; font-weight:700; }}
  .sec {{ display:flex; align-items:center; gap:10px; margin:32px 0 14px; }}
  .sec::before {{ content:""; width:4px; height:18px; border-radius:2px; background:#6f9cff; }}
  .sec span {{ font-size:16px; font-weight:700; color:#e9effb; }}
  .card {{ background:#151d2c; border:1px solid #26314a; border-radius:14px; padding:22px; margin-bottom:18px; }}
  .card-title {{ font-size:15px; font-weight:700; color:#8fb3ff; margin-bottom:16px; }}
  table {{ width:100%; border-collapse:collapse; font-size:13px; }}
  .pt {{ table-layout:fixed; }}
  th, td {{ padding:10px 9px; text-align:left; border-bottom:1px solid #1d2637; vertical-align:top; }}
  th:last-child, td:last-child {{ padding-right:16px; }}
  tbody tr:nth-child(even) td {{ background:#17202f; }}
  th {{ color:#8a94a8; font-weight:600; background:#1a2334; font-size:12px; letter-spacing:.4px; }}
  .num {{ text-align:right; }}
  .low {{ color:#4dd6b6; }}
  .high {{ color:#ff8080; }}
  .up {{ color:#ff8080; font-weight:700; }}
  .down {{ color:#4dd6b6; font-weight:700; }}
  .flat {{ color:#ffb45c; }}
  .dim {{ color:#5f6b83; font-size:11px; }}
  a {{ color:#8fb3ff; text-decoration:none; }}
  a:hover {{ text-decoration:underline; }}
  .pt a, .plan-item a {{ display:inline-block; min-width:48px; min-height:26px; line-height:26px; text-align:center;
                        padding:0 8px; border:1px solid #26314a; border-radius:8px; background:#1b2536; }}
  .pt a:hover, .plan-item a:hover {{ background:#22324f; text-decoration:none; }}
  .barwrap {{ background:#1b2233; border-radius:5px; height:9px; width:100%; }}
  .barfill {{ height:9px; border-radius:5px; }}
  .bar td {{ width:22%; }}
  .bottleneck {{ background:#1a2136; border:1px solid #26314a; border-left:4px solid #ffb45c;
                 border-radius:12px; padding:15px 20px; margin-bottom:22px; font-size:14px; color:#c9d3e5; }}
  .bottleneck b {{ color:#ffb45c; }}
  .plan-head {{ display:flex; justify-content:space-between; align-items:center; margin-bottom:12px; }}
  .plan-title {{ font-weight:700; font-size:15px; color:#ffb45c; }}
  .plan-budget {{ color:#ffb45c; font-weight:700; background:#241f14; border:1px solid #4a3a1c;
                  border-radius:999px; padding:4px 12px; }}
  .plan-item {{ display:flex; align-items:center; gap:10px; padding:9px 0; border-bottom:1px solid #1d2637; font-size:13px; }}
  .plan-item span:first-child {{ color:#8a94a8; width:64px; flex:0 0 64px; }}
  .plan-item .price {{ color:#4dd6b6; margin-left:auto; font-weight:700; }}
  .plan-item a {{ margin-left:12px; }}
  .plan-note {{ color:#a3aec2; font-size:12.5px; margin-top:12px; line-height:1.75; }}
  .banner {{ background:#131b2a; border:1px solid #26314a; border-radius:12px; padding:16px 20px;
             margin-top:24px; font-size:12.5px; color:#a3aec2; line-height:1.9; }}
  .banner b {{ color:#ffb45c; }}
  #radar-chart {{ width:100%; height:300px; }}
  .radar-wrap {{ display:flex; align-items:center; justify-content:center; gap:36px; }}
  .radar-wrap #radar-chart {{ flex:0 0 auto; width:min(100%, 520px); display:flex; align-items:center; justify-content:center; }}
  .radar-side {{ flex:0 0 288px; padding-left:26px; border-left:1px solid #1d2637; }}
  .rs-avg {{ display:flex; align-items:baseline; gap:6px; margin-bottom:16px; }}
  .rs-avg span {{ color:#8a94a8; font-size:12.5px; }}
  .rs-avg b {{ color:#6f9cff; font-size:26px; font-weight:800; line-height:1; }}
  .rs-avg i {{ color:#5f6b83; font-size:12px; font-style:normal; }}
  .rs-row {{ display:flex; align-items:center; gap:10px; margin-bottom:11px; }}
  .rs-name {{ flex:0 0 48px; color:#c3cbdb; font-size:12.5px; }}
  .rs-bar {{ flex:1 1 auto; height:7px; background:#1b2233; border-radius:4px; overflow:hidden; }}
  .rs-bar i {{ display:block; height:7px; border-radius:4px; }}
  .rs-val {{ flex:0 0 30px; text-align:right; color:#e9effb; font-weight:700; font-size:12.5px; }}
  .rs-tip {{ margin-top:14px; color:#5f6b83; font-size:11.5px; line-height:1.7; }}
  @media(max-width:640px){{ .wrap{{padding:18px 12px 40px;}} h1{{font-size:20px;}} .plan-head{{flex-direction:column;align-items:flex-start;gap:6px;}}
                           th,td{{padding:8px 5px;font-size:11px;}} #radar-chart{{height:260px;}}
                           .radar-wrap{{flex-direction:column;gap:16px;}} .radar-side{{flex:1 1 auto;width:100%;padding-left:0;border-left:0;border-top:1px solid #1d2637;padding-top:16px;}} }}
</style>
</head>
<body>
<div class="wrap">
  <div class="hero">
    <div class="hero-top">
      <div class="logo">PC</div>
      <div>
        <h1>电脑配置评测与升级报告</h1>
        <div class="sub">生成时间 {now} ｜ {cfg_status}</div>
      </div>
    </div>
    <div class="chips">
      <span class="chip">行情基线 <b>{esc(meta.get('updated','未提供'))}</b></span>
      <span class="chip">实时抓取 <b>{esc(live_txt)}</b></span>
      <span class="chip">可用电源 <b>{esc(psu_txt)}</b></span>
      {driver_chip}
      <span class="chip">最大短板 <b>{esc(bottleneck)}</b></span>
    </div>
  </div>

  {conclusion_html}
  {host_section}
  {snapshot_section}
  {status_section}
  {target_section}
  {cooler_section}
  {resale_section}

  <div class="card">
    <div class="card-title">当前配置评测</div>
    <table class="pt">
      <colgroup><col style="width:14%"><col style="width:34%"><col style="width:22%"><col style="width:8%"><col style="width:22%"></colgroup>
      <thead><tr><th>部件</th><th>型号</th><th>评分</th><th>分数</th><th>评语</th></tr></thead>
      <tbody>{ev_rows}</tbody>
    </table>
  </div>

  <div class="card">
    <div class="card-title">评分雷达图 · 核心{dim_n}维</div>
    <div class="radar-wrap">
      <div id="radar-chart">{radar_svg}</div>
      <div class="radar-side">
        <div class="rs-avg"><span>核心平均</span><b>{avg_score}</b><i>/ 10</i></div>
        {radar_side_rows}
        <div class="rs-tip">条形长度 = 该项评分占比，满分 10 分；短板项越短，升级收益越直接。</div>
      </div>
    </div>
  </div>

  <div class="bottleneck">
    检测到当前<b>最大短板：{esc(bottleneck)}</b> —— 升级第一刀优先考虑它，性价比最高。
  </div>

  {upgrade_compare}
  {power_section}
  {game_section}

  <div class="sec"><span>推荐升级方案</span></div>
  {plank}

  <div class="sec"><span>整机推荐配置单</span></div>
  {recommended_html}

  <div class="sec"><span>硬件行情速览 · {esc(meta.get('updated','未提供'))} · ZOL 报价 + 内置基线</span></div>
  {price_cards}

  <div class="banner">
    <b>电源约束：</b>读取到的可用电源最大 <b>{esc(psu_txt)}</b> —— 决定显卡升级上限；未填写时不判断"电源不足"。<br>
    <b>行情来源：</b>现价列优先为 ZOL 商家实时报价，未抓取到的条目使用内置基线（每行标注"实时/基线"）；基线日期 {esc(meta.get('updated','未提供'))}。<br>
    <b>行情警示：</b>{esc(disclaimer)}<br>
    购买前请点「比价」链接确认电商实时价。
  </div>
</div>
</body>
</html>"""


def generate_html(cfg, prices, periphs, budget="不设限", usage="纯游戏"):
    cfg = normalize_config(cfg) if cfg else {}
    rows = evaluate(cfg, periphs)
    bottleneck = detect_bottleneck(rows)
    psu_watt = get_max_psu_watt(periphs)
    plan = gen_upgrade_plan(cfg, prices, psu_watt, budget=budget, usage=usage, periphs=periphs)
    return build_html(cfg, prices, rows, bottleneck, plan, psu_watt, periphs, budget, usage)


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
