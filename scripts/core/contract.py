# -*- coding: utf-8 -*-
"""
统一数据契约层（core.contract）
- 配置归一化：任何残缺 / 未知字段都不会导致下游 KeyError
- GPU / CPU / 内存画像：型号识别、档位、功耗估算、平台成熟度
- 开发者本机备注：与通用结论隔离，仅当配置匹配时返回
- 日志：统一输出到系统临时目录，不写程序目录

原则：只做"识别与归一化"，不做渲染；识别不到就明确返回 unknown，绝不猜成某个具体型号。
"""
import os
import re
import json
import tempfile
import logging
from logging.handlers import RotatingFileHandler

SKIP_GPU = ("VIRTUAL", "GAMEVIEWER", "REMOTE DISPLAY", "BASIC MICROSOFT", "CONTINUOUS")

# ---------------------------------------------------------------- 日志
LOG_DIR = os.path.join(tempfile.gettempdir(), "pc_config_helper", "logs")
_LOG = None


def get_logger():
    """进程内单例日志器：%TEMP%\\pc_config_helper\\logs\\app.log（单文件 512KB 轮转）"""
    global _LOG
    if _LOG is not None:
        return _LOG
    logger = logging.getLogger("pc_config_helper")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        try:
            os.makedirs(LOG_DIR, exist_ok=True)
            h = RotatingFileHandler(os.path.join(LOG_DIR, "app.log"),
                                    maxBytes=512 * 1024, backupCount=2, encoding="utf-8")
            h.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
            logger.addHandler(h)
        except Exception:
            logger.addHandler(logging.NullHandler())
    _LOG = logger
    return logger


def log_exception(msg):
    """记录异常（含堆栈），供 GUI 静默分支使用"""
    try:
        get_logger().exception(msg)
    except Exception:
        pass


_SEEN_ONCE = set()


def log_once(key, msg, level=logging.WARNING, exc_info=False):
    """同一 key 每进程只记一次，返回本次是否真的写了日志。

    用于「一次批量操作几百次同类失败」的场景（如逐型号抓价）：
    首次带完整堆栈，后续明细交给 price_errors.json 等业务记录，
    既留下可追溯线索，又不会把 512KB 的轮转日志瞬间写满。
    """
    try:
        if key in _SEEN_ONCE:
            return False
        _SEEN_ONCE.add(key)
        get_logger().log(level, msg, exc_info=exc_info)
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- 基础工具
def _s(v):
    return "" if v is None else str(v)


def pick_gpu(cfg):
    """取主显卡 dict；过滤虚拟显示器/远程桌面；无独显返回 None"""
    if not cfg:
        return None
    for g in cfg.get("gpu", []) or []:
        name = _s(g.get("name"))
        if not name:
            continue
        if any(k in name.upper() for k in SKIP_GPU):
            continue
        return g
    return None


def gpu_name(cfg):
    g = pick_gpu(cfg)
    return _s(g.get("name")) if g else ""


def vram_gb(vb):
    """显存字节数 → 标称容量（整数 GB，按最近整数 GiB 取整）；无效返回 None。

    驱动与 nvidia-smi 上报的是可用显存：16GB 卡常见 16303 / 16376 MiB，
    换算成 GiB 是 15.92 / 15.99，直接截断会显示 15GB；12GB 卡常见 12282 MiB 同理。
    所有对外显示显存的地方都走这里，不再各算一套。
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


# ---------------------------------------------------------------- GPU 画像
# (型号关键字, 档位rank, 档位说明, 典型功耗W)  —— 按关键字长度倒序匹配，保证 "5070 Ti" 先于 "5070"
_GPU_TABLE = [
    ("RTX 5090", 3, "旗舰", 575),
    ("RTX 5080", 3, "高端", 360),
    ("RTX 5070 TI", 3, "高端", 285),
    ("RTX 5070", 2, "中高端", 250),
    ("RTX 5060 TI", 2, "中高端", 180),
    ("RTX 5060", 1, "主流", 145),
    ("RTX 4090", 3, "旗舰", 450),
    ("RTX 4080 SUPER", 3, "高端", 320),
    ("RTX 4080", 3, "高端", 320),
    ("RTX 4070 TI", 2, "中高端", 285),
    ("RTX 4070 SUPER", 2, "中高端", 220),
    ("RTX 4070", 2, "中高端", 200),
    ("RTX 4060 TI", 2, "中高端", 160),
    ("RTX 4060", 1, "主流", 115),
    ("RTX 3090", 3, "高端", 350),
    ("RTX 3080", 3, "高端", 320),
    ("RTX 3070 TI", 2, "中高端", 240),
    ("RTX 3070", 2, "中高端", 220),
    ("RTX 3060 TI", 2, "中高端", 200),
    ("RTX 3060", 1, "主流", 170),
    ("RTX 2080 TI", 3, "高端", 260),
    ("RTX 2080", 2, "中高端", 215),
    ("RTX 2070", 2, "中高端", 175),
    ("RTX 2060", 1, "主流", 160),
    ("GTX 1660 TI", 1, "主流", 120),
    ("GTX 1660", 1, "主流", 120),
    ("GTX 1650", 0, "入门/较老", 75),
    ("GTX 1080 TI", 2, "中高端", 250),
    ("GTX 1080", 1, "主流", 180),
    ("GTX 1070", 1, "主流", 150),
    ("GTX 1060", 0, "入门/较老", 120),
    ("GTX 1050 TI", 0, "入门/较老", 75),
    ("GTX 1050", 0, "入门/较老", 75),
    ("GTX 960", 0, "入门/较老", 120),
    ("RX 9070 XT", 3, "高端", 300),
    ("RX 9070", 2, "中高端", 220),
    ("RX 7900 XTX", 3, "高端", 355),
    ("RX 7900 XT", 3, "高端", 315),
    ("RX 7900 GRE", 3, "高端", 260),
    ("RX 7800 XT", 2, "中高端", 263),
    ("RX 7700 XT", 2, "中高端", 245),
    ("RX 7600", 1, "主流", 165),
    ("RX 6750 XT", 2, "中高端", 250),
    ("RX 6700 XT", 2, "中高端", 230),
    ("RX 6700", 1, "主流", 175),
    ("RX 6600 XT", 1, "主流", 160),
    ("RX 6600", 1, "主流", 130),
    ("RX 580", 0, "入门/较老", 185),
    ("RX 570", 0, "入门/较老", 150),
    ("RX 480", 0, "入门/较老", 150),
    ("ARC A770", 2, "中高端", 225),
    ("ARC A750", 1, "主流", 225),
]
_GPU_TABLE_SORTED = sorted(_GPU_TABLE, key=lambda x: len(x[0]), reverse=True)

_INTEGRATED = ("UHD GRAPHICS", "IRIS", "RADEON GRAPHICS", "VEGA", "INTEL(R) GRAPHICS",
               "HD GRAPHICS", "APPLE M1", "APPLE M2", "APPLE M3")


def gpu_profile(name):
    """型号 -> 档位画像。识别不到返回 unknown（rank=None），绝不默认成高端。"""
    name = _s(name).strip()
    if not name:
        return {"tier": "none", "rank": -2, "label": "未检测到独立显卡", "tdp": 30, "known": True}
    up = name.upper()
    if any(k in up for k in ("VIRTUAL", "GAMEVIEWER", "REMOTE DISPLAY", "BASIC MICROSOFT")):
        return {"tier": "none", "rank": -2, "label": "未检测到独立显卡", "tdp": 30, "known": True}
    for pat, rank, label, tdp in _GPU_TABLE_SORTED:
        if pat in up:
            return {"tier": {3: "high", 2: "upper", 1: "mainstream", 0: "legacy"}[rank],
                    "rank": rank, "label": label, "tdp": tdp, "known": True}
    if any(k in up for k in _INTEGRATED):
        return {"tier": "integrated", "rank": -1, "label": "核显", "tdp": 30, "known": True}
    return {"tier": "unknown", "rank": None, "label": "型号未收录", "tdp": None, "known": False}


def gpu_short(name):
    """去掉品牌前缀，用于展示"""
    n = _s(name).replace("NVIDIA GeForce ", "").replace("AMD Radeon ", "").replace("Radeon ", "")
    return n.strip() or "核显"


# ---------------------------------------------------------------- CPU 画像
def cpu_profile(cpu):
    """CPU -> 品牌/代数/档位。无法识别时 rank=None，但核心数仍可用。"""
    cpu = cpu or {}
    name = _s(cpu.get("name")).strip()
    cores = cpu.get("cores") or 0
    threads = cpu.get("threads") or 0
    brand, gen, tier, rank, x3d = "unknown", None, "unknown", None, False
    up = name.upper()
    if "INTEL" in up:
        brand = "Intel"
        m = re.search(r"I(\d)-(\d{3,5})", up)
        if m:
            tier = "I" + m.group(1)
            digits = m.group(2)
            gen = int(digits[:2]) if len(digits) >= 4 else int(digits[0])
    elif "RYZEN" in up or "AMD" in up:
        brand = "AMD"
        m = re.search(r"RYZEN\s+(\d)\s+(\d{3,4})", up)
        if m:
            tier = "R" + m.group(1)
            gen = int(m.group(2)[0]) * 1000
        x3d = "X3D" in up
    if rank is None:
        if brand == "Intel" and gen:
            if gen >= 13 and tier in ("I5", "I7", "I9"):
                rank = 3
            elif gen >= 12 and tier in ("I5", "I7", "I9"):
                rank = 2
            elif gen >= 10:
                rank = 1
            else:
                rank = 0
        elif brand == "AMD" and gen:
            if gen >= 7000 and (tier in ("R7", "R9") or x3d):
                rank = 3
            elif gen >= 5000 and tier in ("R5", "R7", "R9"):
                rank = 2
            elif gen >= 3000:
                rank = 1
            else:
                rank = 0
        else:
            if cores >= 16:
                rank = 3
            elif cores >= 8:
                rank = 2
            elif cores >= 6:
                rank = 1
            elif cores:
                rank = 0
    label = {3: "高性能", 2: "中高端", 1: "主流", 0: "入门/较老"}.get(rank, "型号未识别")
    return {"name": name, "brand": brand, "gen": gen, "tier": tier, "rank": rank,
            "cores": cores, "threads": threads, "x3d": x3d, "label": label}


def cpu_power_estimate(cpu):
    """CPU 满载功耗估算（标注为估算值，不是 TDP 实测）"""
    p = cpu_profile(cpu)
    name = p["name"].upper()
    for key, w in (("14900", 253), ("13900", 253), ("14700", 219), ("13700", 219),
                   ("14600", 181), ("13600", 181), ("14400", 148), ("13400", 148),
                   ("12400", 117), ("1340", 65), ("12100", 89), ("13100", 89)):
        if key in name:
            return w
    if p["brand"] == "AMD":
        if p["gen"] and p["gen"] >= 7000:
            return 120 if p["x3d"] else 105
        return 95
    return {3: 150, 2: 125, 1: 88}.get(p["rank"], 65)


# ---------------------------------------------------------------- 内存画像
_RAM_TYPES = {20: "DDR", 21: "DDR2", 22: "DDR2", 24: "DDR3", 26: "DDR4",
              27: "LPDDR", 28: "LPDDR2", 29: "LPDDR3", 30: "LPDDR4", 34: "DDR5", 35: "LPDDR5"}


def ram_profile(ram):
    """内存 -> 总容量/代际/频率/条数/通道线索。代际未知返回 '未知'，不默认 DDR4。"""
    ram = ram or {}
    sticks = ram.get("sticks") or []
    total = ram.get("total_gb")
    if not isinstance(total, (int, float)) or total <= 0:
        total = sum((s.get("capacity_gb") or 0) for s in sticks)
    rtype = "未知"
    for s in sticks:
        t = _RAM_TYPES.get(s.get("memory_type"))
        if t:
            rtype = t
            break
    speed = 0
    for s in sticks:
        speed = s.get("configured_mhz") or s.get("speed_mhz") or 0
        if speed:
            break
    channels = set()
    for s in sticks:
        m = re.search(r"CHANNEL([A-Z])", _s(s.get("slot")).upper())
        if m:
            channels.add(m.group(1))
    return {"total_gb": total or 0, "type": rtype, "speed_mhz": int(speed) if speed else 0,
            "sticks": len(sticks), "channels": len(channels) if channels else 0}


def ram_speed(ram):
    return ram_profile(ram)["speed_mhz"] or 2400


def ram_type_name(ram):
    return ram_profile(ram)["type"]


# ---------------------------------------------------------------- 平台成熟度
def platform_mature(cfg):
    """CPU 与显卡都达到较高档位，才算"平台已成型"。
    不再用"核心数>=12"这种粗规则（i7-12700 配 GTX1650 不该被判定为已成型）。"""
    c = cpu_profile((cfg or {}).get("cpu", {}))
    g = gpu_profile(gpu_name(cfg))
    return bool(c["rank"] is not None and c["rank"] >= 3 and g["rank"] is not None and g["rank"] >= 3)


def normalize_config(cfg):
    """把检测结果归一化成稳定结构；缺失字段给安全默认值，供 GUI / 评测 / 报告共用。
    空配置返回 {}（下游据此判断"尚未检测"，而不是伪造出一台未知机器）。"""
    if not cfg:
        return {}
    cfg = dict(cfg or {})
    cfg["os"] = dict(cfg.get("os") or {})
    cpu = dict(cfg.get("cpu") or {})
    cpu["name"] = _s(cpu.get("name")) or "未知"
    for k in ("cores", "threads", "base_ghz"):
        v = cpu.get(k)
        cpu[k] = v if isinstance(v, (int, float)) else (0 if k != "base_ghz" else None)
    cfg["cpu"] = cpu
    mb = dict(cfg.get("motherboard") or {})
    mb["manufacturer"] = _s(mb.get("manufacturer"))
    mb["product"] = _s(mb.get("product"))
    cfg["motherboard"] = mb
    ram = dict(cfg.get("ram") or {})
    ram["sticks"] = [dict(x or {}) for x in (ram.get("sticks") or [])]
    cfg["ram"] = ram
    cfg["gpu"] = [dict(g or {}) for g in (cfg.get("gpu") or []) if isinstance(g, dict)]
    cfg["disks"] = [dict(d or {}) for d in (cfg.get("disks") or []) if isinstance(d, dict)]
    cfg["partitions"] = [dict(p or {}) for p in (cfg.get("partitions") or []) if isinstance(p, dict)]
    cfg["temperature"] = dict(cfg.get("temperature") or {})
    return cfg


# ---------------------------------------------------------------- 开发者本机备注（隔离）
HOST_NOTES_PATH = None


def set_host_notes_path(path):
    global HOST_NOTES_PATH
    HOST_NOTES_PATH = path


def host_notes(cfg):
    """读取 data/host_notes.json，仅返回适用条件全部匹配的备注。
    条件示例：{"cpu_contains": ["i5-12400"], "gpu_contains": ["RTX 4060"]}
    任一条件缺失即视为不匹配；文件缺失/损坏返回 []（不影响报告）。"""
    if not HOST_NOTES_PATH or not os.path.exists(HOST_NOTES_PATH) or not cfg:
        return []
    try:
        with open(HOST_NOTES_PATH, "r", encoding="utf-8-sig") as f:
            doc = json.load(f)
    except Exception:
        log_exception("host_notes 读取失败")
        return []
    cpu_n = _s((cfg.get("cpu") or {}).get("name")).upper()
    gpu_n = gpu_name(cfg).upper()
    out = []
    for note in doc.get("notes", []) or []:
        app = note.get("applies") or {}
        ok = True
        for key, target in (("cpu_contains", cpu_n), ("gpu_contains", gpu_n)):
            conds = app.get(key)
            if conds:
                if not all(_s(c).upper() in target for c in conds):
                    ok = False
                    break
        if ok:
            out.append(note)
    return out
