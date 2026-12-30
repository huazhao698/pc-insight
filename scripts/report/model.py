# -*- coding: utf-8 -*-
"""报告数据准备。

把 ``build_html`` 的入参整理成各渲染模块直接可用的结构，并派生只用于展示的数值
（价格位置、星级、功耗余量、显示器刷新率、快照差异等）。

硬约束：
- 不重新计算评分，评分值一律来自传入的 ``rows``；
- 不改价格匹配结果与价格来源判断，行情条目原样取自传入的 ``prices``；
- 缺数据一律保留"未检测到/未提供/—"的既有表达，不猜具体型号。
"""
import datetime
import json
import math
import os
import re
import sys

CORE_NAMES = ("CPU", "显卡", "内存", "硬盘")
# 雷达图不参与的评测项：系统信息与温度不是性能维度
RADAR_EXCLUDE = ("操作系统", "主板", "温度", "GPU温度")


def price_num(v):
    """行情价格取数：只接受有限正数，其余一律返回 None（渲染为 —）。

    数据契约（DEV-270-004A 核对）：
    - ``data/prices.json`` 的 cur/low/high 是「当前参考价 / 历史最低 / 历史最高」，
      24 条记录全部为正整数；
    - 采集链路 ``fetch_live`` 只接受 50–200000 的整数报价，写不出 0；
    - ``app`` 合并实时价用 ``if hit and hit.get("cur")``，0 本身也不会被合并。

    所以 0、负数、NaN/Inf、空串、纯文本都无法表示一条真实报价，按「无可靠价格」
    处理；不把缺失值伪装成 ¥0，也不对真实正数做任何改写。
    """
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    if not math.isfinite(v) or v <= 0:
        return None
    return v


# ---------------------------------------------------------------- 价格性质（DEV-270-004B）
# 只有条目自带的结构化字段才决定价格性质；平台名、来源文字、数值大小、名称相似度
# 一律不参与判断。没有可信字段就是「性质未标注」，不猜、不降级、不冒充已确认。
PRICE_TYPE_LABEL = {
    "media_reference": "媒体参考价",
    "retail_listing": "店铺挂牌价",
    "retail_actual": "成交记录价",
}
VERIFY_STATUS_LABEL = {
    "confirmed": "",
    "downgraded": "来源已降级／性质未确认",
    "pending": "待核实",
}
SCOPE_TEXT = {
    "sku": "",
    "family": "同族/系列最低",
    "launch": "首发价",
}
# 只有 confirmed 才允许出现已确认性质；downgraded/pending 一律不给已确认标签。
CONFIRMED_STATUS = "confirmed"
# 合法性质与粒度口径的兼容矩阵：不兼容就保守显示「性质未标注」，不硬拼标签。
TYPE_SCOPES = {
    "media_reference": ("sku", "family", "launch"),
    "retail_listing": ("sku", "family", "launch"),
    "retail_actual": ("sku",),          # 成交记录只可能是单一型号，同族/首发不成立
}
DOWNGRADED_LABEL = "来源已降级／性质未确认"
UNLABELED = "性质未标注"
BRIDGE_FILE = "report_price_bridge.json"
BRIDGE_FIELDS = ("report_name", "report_cat", "tier_key", "price_scope", "reason", "reviewed")


def _valid_date(s):
    return bool(re.match(r"^\d{4}-\d{2}-\d{2}$", str(s or "")))


def nature_of(it):
    """把条目自带的结构化性质字段翻成展示标签（DEV-270-004B / R1）。

    门禁顺序（R1 修正后）：
    1. ``verification_status`` 必须是合法字符串枚举，缺失、非法、类型错误 → 性质未标注；
    2. pending → 「待核实」，downgraded → 「来源已降级／性质未确认」，两者都**不显示**
       媒体参考价/店铺挂牌价/成交记录价；
    3. 只有 confirmed 才继续看 ``price_type``；price_type 缺失/非法/类型错误 → 性质未标注；
    4. ``price_scope`` 只补充粒度，不能把未确认变成已确认；scope 非法、或与性质语义不兼容
       （如成交记录 + 同族/首发）→ 性质未标注，不硬拼标签。

    不通过 source、平台名、live_fetched_at、价格数值或型号相似度推断性质。
    """
    info = {"nature_key": "unlabeled", "nature_label": UNLABELED,
            "scope_text": "", "status_text": "", "tone": "muted", "trusted": False}
    status = it.get("verification_status")
    if not isinstance(status, str) or status not in VERIFY_STATUS_LABEL:
        return info          # 状态缺失/非法/类型错误：不猜、不降级成已确认性质
    if status == "pending":
        info.update(nature_key="pending", nature_label="待核实",
                    status_text="待核实", tone="warn")
        return info
    if status == "downgraded":
        info.update(nature_key="downgraded", nature_label=DOWNGRADED_LABEL,
                    status_text=DOWNGRADED_LABEL, tone="warn")
        return info
    # 以下只可能是 confirmed
    ptype = it.get("price_type")
    if not isinstance(ptype, str) or ptype not in PRICE_TYPE_LABEL:
        return info
    scope = it.get("price_scope")
    if scope is None:
        scope = ""
    if not isinstance(scope, str) or (scope and scope not in SCOPE_TEXT):
        return info
    if scope and scope not in TYPE_SCOPES[ptype]:
        return info          # 性质与粒度语义不兼容：保守显示未标注
    label = PRICE_TYPE_LABEL[ptype]
    scope_text = SCOPE_TEXT.get(scope, "")
    if scope_text:
        label += "（%s）" % scope_text
    info.update(nature_key=ptype, nature_label=label, scope_text=scope_text,
                status_text="", tone="ok", trusted=True)
    return info


def bridge_path():
    """人工审核桥接表路径：优先打包资源目录，其次仓库根下的 data/。"""
    meipass = getattr(sys, "_MEIPASS", "")
    if meipass:
        packed = os.path.join(meipass, "data", BRIDGE_FILE)
        if os.path.exists(packed):
            return packed
    base = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, "data", BRIDGE_FILE)


def _bridge_evidence(rec, idx, errors):
    """桥接记录的价格证据（可选）。非法则整条忽略，不半信半疑地展示。"""
    price = rec.get("evidence_price")
    ptype = str(rec.get("evidence_price_type") or "").strip()
    if price is None and not ptype:
        return None
    v = price_num(price)
    if v is None:
        errors.append("第 %d 条 evidence_price 不是有限正数，已忽略" % idx)
        return False
    if ptype not in PRICE_TYPE_LABEL:
        errors.append("第 %d 条 evidence_price_type 不是合法性质枚举，已忽略" % idx)
        return False
    src = str(rec.get("evidence_source") or "").strip()
    date = str(rec.get("evidence_date") or "").strip()
    if date and not _valid_date(date):
        errors.append("第 %d 条 evidence_date 不是 YYYY-MM-DD，已忽略" % idx)
        return False
    return {"price": v, "price_type": ptype, "source": src, "date": date}


def load_bridge(path, categories, errors):
    """读取人工审核桥接表，返回 {(report_cat, report_name): 记录}。

    只接受同时具备 report_name / report_cat / tier_key / price_scope / reason /
    reviewed 且枚举与日期都合法的记录；其余整条忽略并写 errors（可诊断）。
    同名重复记录两条都不采用——宁可没有对照，也不制造对照。
    """
    out = {}
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            doc = json.load(f)
    except FileNotFoundError:
        errors.append("缺少 %s，报告不展示并列价格证据" % BRIDGE_FILE)
        return out
    except Exception as exc:
        errors.append("%s 读取失败：%s（报告不展示并列价格证据）" % (BRIDGE_FILE, exc))
        return out
    if not isinstance(doc, dict):
        errors.append("%s 顶层不是对象，整表忽略" % BRIDGE_FILE)
        return out
    rows = doc.get("bridges")
    if rows is None:
        rows = []
    if not isinstance(rows, list):
        errors.append("%s 的 bridges 不是列表，整表忽略" % BRIDGE_FILE)
        return out
    cats = {str(c) for c in (categories or [])}
    found = []
    for i, rec in enumerate(rows):
        idx = i + 1
        if not isinstance(rec, dict):
            errors.append("第 %d 条不是对象，已忽略" % idx)
            continue
        name = str(rec.get("report_name") or "").strip()
        cat = str(rec.get("report_cat") or "").strip()
        key = str(rec.get("tier_key") or "").strip()
        scope = str(rec.get("price_scope") or "").strip()
        reason = str(rec.get("reason") or "").strip()
        reviewed = str(rec.get("reviewed") or "").strip()
        if not name or not cat or not key:
            errors.append("第 %d 条缺少 report_name/report_cat/tier_key，已忽略" % idx)
            continue
        if cat not in cats:
            errors.append("第 %d 条 report_cat「%s」不在行情分类里，已忽略" % (idx, cat))
            continue
        if scope not in SCOPE_TEXT:
            errors.append("第 %d 条 price_scope「%s」非法，已忽略" % (idx, scope))
            continue
        if not reason:
            errors.append("第 %d 条缺少审核理由 reason，已忽略" % idx)
            continue
        if not _valid_date(reviewed):
            errors.append("第 %d 条 reviewed 不是 YYYY-MM-DD，已忽略" % idx)
            continue
        ev = _bridge_evidence(rec, idx, errors)
        if ev is False:
            continue
        found.append(((cat, name), {"tier_key": key, "price_scope": scope,
                                    "reason": reason, "reviewed": reviewed,
                                    "evidence": ev}))
    counts = {}
    for k, _rec in found:
        counts[k] = counts.get(k, 0) + 1
    for k, _rec in found:
        if counts[k] > 1:
            errors.append("桥接表里「%s / %s」出现 %d 次，同名重复，全部不采用"
                          % (k[0], k[1], counts[k]))
            continue
        out[k] = _rec
    return out


class ReportModel:
    """一次报告渲染所需的全部数据快照。"""

    def __init__(self, cfg, prices, rows, bottleneck, plan, psu_watt, periphs,
                 budget, usage, svc):
        self.svc = svc
        cfg = svc.normalize_config(cfg)
        self.cfg = cfg
        self.prices = prices or {"categories": [], "meta": {}}
        self.meta = self.prices.get("meta", {}) or {}
        # 价格性质只来自条目自带字段 + 人工审核桥接表；不读天梯价格数值，不参与原价
        self.bridge_errors = []
        self.bridge_file = bridge_path()
        self.bridge_map = load_bridge(
            self.bridge_file,
            [c.get("name", "") for c in (self.prices.get("categories") or []) if isinstance(c, dict)],
            self.bridge_errors)
        self.rows = rows
        self.bottleneck = bottleneck
        self.plan = plan
        self.psu_watt = psu_watt
        self.periphs = periphs
        self.budget = budget
        self.usage = usage

        self.cp = svc.cpu_profile(cfg["cpu"]) if cfg else svc.cpu_profile({})
        self.gp = svc.gpu_profile(svc.gpu_name(cfg)) if cfg else svc.gpu_profile("")
        self.rp = svc.ram_profile(cfg["ram"]) if cfg else svc.ram_profile({})
        self.cooler = svc.get_cooler_info(periphs or [])
        self.cool_need = svc.cpu_cool_load(cfg["cpu"]) if cfg else 0
        self.cooler_adequate = bool(
            self.cooler and self.cooler.get("tdp") and self.cooler["tdp"] >= self.cool_need - 10)

        self.now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        self.cfg_status = "已检测到本机配置" if cfg else "未检测到配置（请先运行硬件检测）"
        live_at = self.meta.get("live_fetched_at", "")
        self.live_txt = live_at if live_at else "未获取（内置基线行情）"
        self.psu_txt = f"{psu_watt}W" if psu_watt else "未填写"
        self.gpu_drv = ""
        _g = svc.pick_gpu(cfg) if cfg else None
        if _g and _g.get("driver"):
            self.gpu_drv = str(_g["driver"])
            if _g.get("driver_date"):
                self.gpu_drv += f"（{_g['driver_date']}）"
        self.disclaimer = self.meta.get("disclaimer", "价格随行情波动，购买前请以电商页面为准。")

    # ---------------------------------------------------------------- 行情
    def price_view(self):
        """按分类整理行情条目，附带价格位置、性价比分档与价格性质（纯展示口径）。"""
        cats = []
        for cat in self.prices.get("categories", []):
            if not cat.get("items"):
                continue
            name = cat.get("name", "")
            items = [self._price_item(it, name) for it in cat["items"]]
            cats.append({"name": name, "items": items})
        return cats

    def _price_item(self, it, cat=""):
        cur = price_num(it.get("cur"))
        low = price_num(it.get("low"))
        high = price_num(it.get("high"))
        pos = None
        if cur is not None and low is not None and high is not None:
            if high > low:
                pos = int((cur - low) / (high - low) * 100)
                pos = max(0, min(100, pos))
            elif high == low:
                pos = 50          # 区间只有一档：仍按既有口径居中
            # high < low：区间本身异常，位置不可判断，保持 —（不猜）
        bar_color = ""
        stars = buy_tip = star_color = None
        if pos is not None:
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
        plat = src_raw.split("ZOL")[0].strip().strip("。·，、,.-") if is_live else ""
        # 价格口径与经销商区间：三种报价口径不同，必须让读者看得出用的是哪一种
        basis_txt = str(it.get("price_basis") or "")
        ref_v = it.get("zol_ref")
        try:
            ref_v = int(ref_v) if ref_v not in (None, "") else None
        except (TypeError, ValueError):
            ref_v = None
        if basis_txt and ref_v and ref_v != cur:
            basis_txt = f"{basis_txt} · 参考 ¥{ref_v:,}"
        elif not basis_txt and ref_v:
            basis_txt = f"参考 ¥{ref_v:,}"
        dealer_txt = ""
        d = it.get("dealer")
        if isinstance(d, (list, tuple)) and len(d) >= 2:
            try:
                lo, hi = int(d[0]), int(d[1])
                n = int(d[2]) if len(d) > 2 else 0
                dealer_txt = f"{lo:,}–{hi:,}" + (f"（{n} 家）" if n else "")
            except (TypeError, ValueError):
                dealer_txt = ""
        cross_txt = ""
        xc = it.get("cross")
        if isinstance(xc, dict) and xc.get("price") not in (None, ""):
            try:
                xp = int(xc["price"])
            except (TypeError, ValueError):
                xp = None
            if xp:
                sku = str(xc.get("sku") or "")
                if len(sku) > 17:
                    sku = sku[:17] + "…"
                cross_txt = f"{xp:,}" + (f"（{sku}）" if sku else "")
        # 电商实时价明细：两站都列，链接指向当前取价的那一条（点得进去自己核价）
        shop_txt = shop_link = ""
        shop_sites = []
        sh = it.get("shop")
        if isinstance(sh, dict) and sh:
            bits = []
            for key, label in (("taobao", "淘宝"), ("jd", "京东")):
                h = sh.get(key)
                if not isinstance(h, dict):
                    continue
                try:
                    p = int(h.get("price"))
                except (TypeError, ValueError):
                    continue
                if p <= 0:
                    continue
                bits.append((label, p, str(h.get("url") or "")))
            if bits:
                bits.sort(key=lambda b: b[1])
                shop_sites = [b[0] for b in bits]
                shop_txt = " / ".join("%s¥%s" % (l, format(p, ",")) for l, p, _ in bits)
                shop_link = bits[0][2]
        nature = nature_of(it)
        bridge = self.bridge_map.get((cat, str(it.get("name") or "")))
        return {
            "name": it.get("name", ""), "status": it.get("status", ""),
            "cur": cur, "low": low, "high": high,
            "trend": it.get("trend", ""), "link": it.get("link", "#"),
            "pos": pos, "bar_color": bar_color,
            "stars": stars, "buy_tip": buy_tip, "star_color": star_color,
            "is_live": is_live, "plat": plat, "src_raw": src_raw,
            "basis_txt": basis_txt, "dealer_txt": dealer_txt,
            "cross_txt": cross_txt,
            "shop_txt": shop_txt, "shop_link": shop_link, "shop_sites": shop_sites,
            "nature": nature, "nature_label": nature["nature_label"],
            "nature_tone": nature["tone"], "nature_trusted": nature["trusted"],
            "bridge_text": self._bridge_text(bridge), "bridge": bridge,
        }

    @staticmethod
    def _bridge_text(b):
        """桥接证据文案：并列参考，不参与原价、排序与总价。"""
        if not b:
            return ""
        scope = SCOPE_TEXT.get(b.get("price_scope") or "", "")
        ev = b.get("evidence")
        if not ev:
            txt = "已审核同款对照：%s" % (b.get("tier_key") or "")
            if scope:
                txt += "（%s）" % scope
            return txt + "，未附价格快照，不参与原价"
        txt = "已审核同款对照：¥%s（%s" % (format(ev["price"], ","), PRICE_TYPE_LABEL[ev["price_type"]])
        if scope:
            txt += "，%s" % scope
        if ev.get("source"):
            txt += "，%s" % ev["source"]
        if ev.get("date"):
            txt += "，%s" % ev["date"]
        return txt + "），不参与原价与总价"

    def price_shop_note(self):
        """电商实时价的站点/时间说明；本轮没有电商价时返回空串。"""
        at = str(self.meta.get("shop_fetched_at") or "")
        sites = self.meta.get("shop_sites") or []
        reason = str(self.meta.get("shop_reason") or "")
        if not at and not sites and not reason:
            return ""
        label = "、".join({"taobao": "淘宝", "jd": "京东"}.get(s, str(s)) for s in sites) or "淘宝/京东"
        txt = "现价口径：电商实时价 → ZOL 电商挂价 → ZOL 参考报价 → 内置基线。"
        txt += "电商实时价是你自己的 %s 账号登录后抓到的在售挂价" % label
        txt += ("（%s）" % at) if at else ""
        txt += "，两站都有价时取较低一侧，明细见来源格。"
        if reason:
            txt += "本次电商抓取未完成：%s。" % reason
        return txt

    # ---------------------------------------------------------------- 雷达
    def radar_view(self):
        """核心四维评分（有外设时补第五维外设均值），供雷达图与侧栏使用。"""
        names, vals, items = [], [], []
        for name, val, score, note, color in self.rows:
            if name in CORE_NAMES and score is not None:
                names.append(name)
                vals.append(round(score, 1))
                items.append((name, round(score, 1), color))
        ext = [r for r in self.rows if r[0] not in CORE_NAMES and r[0] not in RADAR_EXCLUDE
               and r[2] is not None]
        if ext:
            avg = round(sum(r[2] for r in ext) / len(ext), 1)
            names.append("外设")
            vals.append(avg)
            items.append(("外设", avg, "#7ea6ff"))
        if not names:
            names = ["CPU", "显卡", "内存", "硬盘"]
            vals = [0, 0, 0, 0]
        avg_score = round(sum(vals) / len(vals), 1) if vals else 0.0
        return {"names": names, "vals": vals, "items": items,
                "avg": avg_score, "dim_n": len(names)}

    # ---------------------------------------------------------------- 功耗
    def power_view(self):
        """功耗测算与电源余量（估算）。无配置时返回 None。"""
        if not self.cfg:
            return None
        gp = self.gp
        cpu_tdp = self.svc.cpu_power_estimate(self.cfg["cpu"])
        gpu_tdp = gp.get("tdp")
        gpu_tdp_txt = f"≈{gpu_tdp}W" if gp["rank"] in (0, 1, 2, 3) else "未识别/核显"
        base_w = 90
        total_tdp = cpu_tdp + (gpu_tdp if isinstance(gpu_tdp, (int, float)) and gp["rank"] not in (-1, -2, None) else 0) + base_w
        if isinstance(self.psu_watt, (int, float)) and self.psu_watt > 0:
            margin_pct = int((self.psu_watt - total_tdp) / self.psu_watt * 100)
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
        return {"cpu_tdp": cpu_tdp, "gpu_tdp_txt": gpu_tdp_txt, "base_w": base_w,
                "total_tdp": total_tdp, "margin_status": margin_status,
                "margin_color": margin_color, "margin_txt": margin_txt}

    # ---------------------------------------------------------------- 帧率
    def monitor_hz(self):
        """外设库里第一块显示器的刷新率；识别不到返回 None。"""
        for p in self.periphs or []:
            if "显示器" in p.get("part", ""):
                m = re.search(r"(\d{2,3})\s*Hz", p.get("spec", ""))
                return int(m.group(1)) if m else None
        return None

    # ---------------------------------------------------------------- 快照
    def snapshot_view(self):
        """上次配置快照（同名目录下取倒数第二份），无可用快照返回 None。"""
        svc = self.svc
        snap_dir = svc.snap_dir
        try:
            if not os.path.isdir(snap_dir):
                return None
            snaps = sorted([f for f in os.listdir(snap_dir) if f.startswith("snap_") and f.endswith(".json")])
            for old in snaps[:-10]:
                try:
                    os.remove(os.path.join(snap_dir, old))
                except Exception:
                    pass
            snaps = snaps[-10:]
            last_cfg = None
            if len(snaps) >= 2 and self.cfg:
                last_cfg = svc.safe_json(os.path.join(snap_dir, snaps[-2]))
            if not isinstance(last_cfg, dict):
                return None
            if not last_cfg:
                return None
            last_cpu = (last_cfg.get("cpu") or {}).get("name", "未知")
            last_gpu = svc.gpu_name(last_cfg) or "未知"
            cur_cpu = self.cfg["cpu"].get("name", "未知")
            cur_gpu = svc.gpu_name(self.cfg) or "未知"
            cpu_changed = "（已变化）" if last_cpu != cur_cpu and cur_cpu != "未知" else ""
            gpu_changed = "（已变化）" if last_gpu != cur_gpu and cur_gpu != "未知" else ""
            return {"date": snaps[-2][5:13], "last_cpu": last_cpu, "last_gpu": last_gpu,
                    "cur_cpu": cur_cpu, "cur_gpu": cur_gpu,
                    "cpu_changed": cpu_changed, "gpu_changed": gpu_changed}
        except Exception:
            svc.logger.exception("快照对比生成失败")
            return None