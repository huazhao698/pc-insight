# -*- coding: utf-8 -*-
"""跨电脑测试用的模拟配置（不依赖任何真实机器；字段结构与 detect_config.ps1 输出一致）"""
import os, sys, json

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRICES_PATH = os.path.join(BASE, "data", "prices.json")


def load_prices():
    with open(PRICES_PATH, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def price_of(name):
    """取行情库里某型号的当前参考价。

    测试不硬编码价格：data/prices.json 刷新后，断言仍按库里真实值校验，
    既不因价格变动误报，也不放松「界面金额必须来自行情库」这条口径。
    """
    for cat in load_prices()["categories"]:
        for it in cat["items"]:
            if it["name"] == name:
                return it["cur"]
    raise KeyError(name)


def make_cfg(cpu, cores, threads, gpu, vram_gb, ram_gb, ram_type, mhz, sticks,
             disk_gb, disk_model, mb_manu, mb_prod, gpu_temp=45, board_temp=35):
    """构造一份检测结果；gpu=None 表示无独显（只有核显）"""
    mem_type = {"DDR4": 26, "DDR5": 34, "DDR3": 24}.get(ram_type, 0)
    per_stick = ram_gb / sticks if sticks else ram_gb
    ram_sticks = [{
        "slot": f"Controller0-Channel{'A' if i % 2 == 0 else 'B'}-Slot{i}",
        "capacity_gb": int(per_stick), "memory_type": mem_type,
        "configured_mhz": mhz, "speed_mhz": mhz,
    } for i in range(sticks)]
    gpus = []
    if gpu:
        gpus.append({"name": gpu, "vram_bytes": int(vram_gb * 1024 ** 3), "temp_c": gpu_temp})
    else:
        gpus.append({"name": "Intel(R) UHD Graphics 770", "vram_bytes": None, "temp_c": None})
    return {
        "os": {"name": "Microsoft Windows 10 专业版", "version": "10.0.19045"},
        "cpu": {"name": cpu, "cores": cores, "threads": threads, "base_ghz": 3.5},
        "motherboard": {"manufacturer": mb_manu, "product": mb_prod},
        "ram": {"total_gb": ram_gb, "sticks": ram_sticks},
        "gpu": gpus,
        "disks": [{"model": disk_model, "size_bytes": int(disk_gb * 1_000_000_000),
                   "health": "Healthy", "bus_type": "NVMe", "media_type": "SSD"}],
        "partitions": [],
        "temperature": {"board_temp_c": board_temp},
    }


def periph(part, model, spec, score=7.5, note=""):
    return {"part": part, "model": model, "spec": spec, "score": score, "note": note}


def base_periphs(psu=650, cooler_tdp=180, cooler_h=155, case_h=160, monitor="165Hz"):
    """通用外设：电源/散热/机箱/显示器，全部可被报告读取"""
    return [
        periph("电源", f"{psu}W 金牌", f"{psu}W金牌全模组", 8, "额定功率按铭牌"),
        periph("散热器", "单塔风冷", f"高{cooler_h}mm · {cooler_tdp}W解热", 6.5, "压制能力一般"),
        periph("机箱", "ATX 中塔", f"散热器限高{case_h}mm · 显卡限长330mm", 7, "风道正常"),
        periph("显示器", "27寸 2K", f"2560×1440 {monitor}", 8, "高刷"),
    ]


def h_periphs():
    """H 组（开发者基准回归）：含已装机的重复项，用于验证去重"""
    return [
        periph("电源", "850W 金牌全模组", "850W 金牌全模组", 8.5, ""),
        periph("散热器", "双塔6热管风冷", "双塔6热管 · 260W解热 · 高157mm", 8.5, "满载不撞墙"),
        periph("机箱", "M-ATX 中塔", "M-ATX · 散热器限高157mm · 显卡限长400mm", 7.5, ""),
        periph("显示器", "27寸 2K 210Hz", "2560×1440 210Hz", 8, ""),
        periph("CPU(已装机)", "i5-14600KF", "14核20线程", 8.5, ""),
        periph("显卡(已装机)", "RTX 5070 Ti", "16G GDDR7", 8.5, ""),
        periph("备用", "乔思伯 单塔散热器", "4热管", 6, "已换下"),
    ]


CONFIGS = {
    "A": {
        "name": "i5-12400F + RTX 3060",
        "cfg": make_cfg("12th Gen Intel(R) Core(TM) i5-12400F", 6, 12,
                        "NVIDIA GeForce RTX 3060", 12, 32, "DDR4", 3200, 2,
                        1000, "WD SN570 1TB", "ASUS", "PRIME B660M-K D4"),
        "periphs": base_periphs(psu=650),
        "budget": "不设限",
    },
    "B": {
        "name": "i3-12100F + RX 580",
        "cfg": make_cfg("12th Gen Intel(R) Core(TM) i3-12100F", 4, 8,
                        "AMD Radeon RX 580", 8, 16, "DDR4", 2666, 2,
                        500, "Kingston A2000 500G", "ASUS", "PRIME H610M-K D4"),
        "periphs": base_periphs(psu=500, cooler_tdp=150),
        "budget": "不设限",
    },
    "C": {
        "name": "Ryzen 5 5600 + RTX 4060",
        "cfg": make_cfg("AMD Ryzen 5 5600 6-Core Processor", 6, 12,
                        "NVIDIA GeForce RTX 4060", 8, 16, "DDR4", 3200, 2,
                        1000, "WD SN770 1TB", "MSI", "B550M PRO-VDH"),
        "periphs": base_periphs(psu=550),
        "budget": "不设限",
    },
    "D": {
        "name": "Ryzen 7 9800X3D + RTX 5070 Ti",
        "cfg": make_cfg("AMD Ryzen 7 9800X3D 8-Core Processor", 8, 16,
                        "NVIDIA GeForce RTX 5070 Ti", 16, 32, "DDR5", 6000, 2,
                        2000, "Samsung 990 PRO 2TB", "ASUS", "TUF B650M-PLUS"),
        "periphs": base_periphs(psu=850, cooler_tdp=260, cooler_h=157, case_h=165, monitor="240Hz"),
        "budget": "不设限",
    },
    "E": {
        "name": "i7-12700 + GTX 1650",
        "cfg": make_cfg("12th Gen Intel(R) Core(TM) i7-12700", 12, 20,
                        "NVIDIA GeForce GTX 1650", 4, 16, "DDR4", 3200, 2,
                        512, "Kingston NV2 500G", "GIGABYTE", "B660M DS3H"),
        "periphs": base_periphs(psu=500, cooler_tdp=150),
        "budget": "不设限",
    },
    "F": {
        "name": "Intel 核显平台（无独显）",
        "cfg": make_cfg("12th Gen Intel(R) Core(TM) i5-12400", 6, 12,
                        None, 0, 16, "DDR4", 3200, 2,
                        500, "WD SN570 500G", "ASUS", "PRIME B660M-K D4"),
        "periphs": base_periphs(psu=400, cooler_tdp=150),
        "budget": "不设限",
    },
    "G": {
        "name": "DDR5 平台（Ryzen 5 7600 + RTX 4060）",
        "cfg": make_cfg("AMD Ryzen 5 7600 6-Core Processor", 6, 12,
                        "NVIDIA GeForce RTX 4060", 8, 16, "DDR5", 4800, 2,
                        1000, "WD SN770 1TB", "ASUS", "TUF B650M-E"),
        "periphs": base_periphs(psu=550),
        "budget": "不设限",
    },
    "H": {
        "name": "14 代 i5 + RTX 50 系（原有基准回归）",
        "cfg": make_cfg("13th Gen Intel(R) Core(TM) i5-14600KF", 14, 20,
                        "NVIDIA GeForce RTX 5070 Ti", 16, 32, "DDR4", 2400, 4,
                        1500, "Generic NVMe 500G", "SampleVendor", "B760M D4"),
        "periphs": h_periphs(),
        "budget": "不设限",
    },
}


# 异常数据：只改一个维度，其余沿用 A
def anomaly_cfg(kind):
    cfg = json.loads(json.dumps(CONFIGS["A"]["cfg"]))
    if kind == "cpu_unknown":
        cfg["cpu"] = {"name": "未知处理器", "cores": 0, "threads": 0}
    elif kind == "gpu_unknown":
        cfg["gpu"] = [{"name": "NVIDIA GeForce RTX 9999", "vram_bytes": None}]
    elif kind == "mb_unknown":
        cfg["motherboard"] = {}
    elif kind == "ram_missing":
        cfg["ram"] = {}
    elif kind == "detect_incomplete":
        cfg = {}
    return cfg


def mock_prices():
    """隔离的模拟价格库：仅用于验证预算边界，source 明确标注“模拟数据（非实时）”。
    不写入 data/prices.json，不参与任何实时行情合并。"""
    src = "模拟数据（非实时）"
    return {
        "meta": {"name": "SIMULATED_FIXTURE", "updated": "2026-11-30",
                 "mode": "unit-test only, not realtime"},
        "categories": [
            {"name": "显卡", "items": [
                {"name": "RTX 5060 8G", "cur": 2500, "low": 2400, "high": 3000,
                 "trend": "—", "status": "测试", "source": src, "link": "#"},
                {"name": "RTX 5060 Ti 8G", "cur": 2900, "low": 2800, "high": 3300,
                 "trend": "—", "status": "测试", "source": src, "link": "#"},
            ]},
            {"name": "CPU", "items": [
                {"name": "i5-14600KF 盒装", "cur": 1300, "low": 1250, "high": 1500,
                 "trend": "—", "status": "测试", "source": src, "link": "#"},
            ]},
        ],
    }


# ---------------------------------------------------------------------------
# 正式库 data/hardware.db 属于本机数据，被 .gitignore 排除：干净的克隆里没有这个文件。
# 需要校验正式库的用例统一走 official_db()：仓库里有就用仓库的；没有（或空库/坏库）
# 就按 seed_data.json + benchmarks_pcdev004.json 现场构建一份等价库到临时目录，
# 保证任何机器 clone 下来都能跑通 pytest，且不在仓库里生成任何文件。
_OFFICIAL_DB_CACHE = {}


def official_db():
    """返回只读校验用的正式库路径（存在可用即用，缺失则从种子构建临时等价库）。"""
    import atexit
    import shutil
    import sqlite3
    import tempfile

    repo_db = os.path.join(BASE, "data", "hardware.db")
    if os.path.exists(repo_db):
        try:
            conn = sqlite3.connect(repo_db)
            try:
                conn.execute("SELECT COUNT(*) FROM hardware").fetchone()
                return repo_db
            finally:
                conn.close()
        except sqlite3.Error:
            pass  # 空库或损坏：按缺失处理，走种子构建

    if "path" in _OFFICIAL_DB_CACHE:
        return _OFFICIAL_DB_CACHE["path"]

    scripts = os.path.join(BASE, "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    from hardware_db import benchmark_import, import_seed

    tmp = tempfile.mkdtemp(prefix="pcinsight-official-")
    path = os.path.join(tmp, "hardware.db")
    import_seed.build_database(
        path, os.path.join(BASE, "scripts", "hardware_db", "seed_data.json"))
    payload = os.path.join(BASE, "data", "benchmarks_pcdev004.json")
    if os.path.exists(payload):
        benchmark_import.import_file(path, payload)
    atexit.register(shutil.rmtree, tmp, True)
    _OFFICIAL_DB_CACHE["path"] = path
    return path
