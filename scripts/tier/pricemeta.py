# -*- coding: utf-8 -*-
"""价格匹配与价格元数据（DEV-270-003）

解决三件事：
1. 严格型号匹配——只认归一化后整串相等，绝不靠字符串包含命中，宁可返回 None 显示 —。
2. 来源语义——把旧数据的 platform / store 拆成 source_type / source_name / store /
   price_type / price_scope，映射表见 data/price_sources.json（逐对核对，不猜）。
3. 展示口径——媒体参考价、店铺挂牌价、成交价、无记录四种文案例。

本模块只做读取与文本生成，不写文件、不改价格数值。
"""
import json
import os
import unicodedata

# 价格性质：从"最接近成交"到"最不可靠"排序，多记录命中时优先取前者
PRICE_TYPES = ("retail_actual", "retail_listing", "media_reference", "unknown")
TYPE_RANK = {"retail_actual": 3, "retail_listing": 2, "media_reference": 1, "unknown": 0}
TYPE_LABEL = {
    "retail_actual": "成交记录价",
    "retail_listing": "店铺挂牌价",
    "media_reference": "媒体参考价",
    "unknown": "来源待核实",
}
TYPE_SHORT = {
    "retail_actual": "成交",
    "retail_listing": "店铺",
    "media_reference": "参考",
    "unknown": "待核",
}
SCOPE_LABEL = {
    "family": "同族/同系列最低",
    "launch": "首发价",
    "sku": "",
}
STATUS_LABEL = {
    "confirmed": "已确认",
    "downgraded": "旧数据混写，已降级",
    "pending": "待核实",
}

UNKNOWN_ENTRY = {
    "source_type": "unknown", "source_name": "", "store": "",
    "price_type": "unknown", "price_scope": "", "status": "pending",
    "note": "来源映射表里没有这一组合，按待核实处理",
}


def normalize_model(name):
    """型号归一化：只统一全半角、大小写与空白，不删任何后缀/容量/代际/功率。

    "RX 6900" 归一化后仍是 "rx6900"，"RX 6900 XT" 是 "rx6900xt"，两者永不相等。
    """
    s = unicodedata.normalize("NFKC", str(name or ""))
    s = s.replace("×", "x").replace("✕", "x")
    s = "".join(s.split())
    return s.lower()


def _read_json(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


class SourceMap(object):
    """旧字段 (platform, store) -> 来源语义；查不到就是 unknown，不猜。"""

    def __init__(self, path, errors=None):
        self.path = path
        self.map = {}
        self.meta = {}
        self.error = ""
        self.pending = []          # 待核实组合（供界面/报告列出）
        try:
            d = _read_json(path)
            self.meta = d.get("_meta") or {}
            for k, v in d.items():
                if k == "_meta" or not isinstance(v, dict):
                    continue
                self.map[k] = v
                if v.get("status") == "pending":
                    self.pending.append(v)
        except FileNotFoundError:
            self.error = "缺少 data/price_sources.json，全部价格按待核实显示"
        except Exception as exc:
            self.error = "来源映射表读取失败：%s（全部价格按待核实显示）" % exc
        if self.error and errors is not None:
            errors.append(self.error)

    @staticmethod
    def key_of(platform, store):
        return "%s || %s" % (platform or "", store or "")

    def get(self, platform, store):
        e = self.map.get(self.key_of(platform, store))
        if e:
            return dict(e)
        out = dict(UNKNOWN_ENTRY)
        out["note"] = "来源映射表里没有 “%s”，按待核实处理" % self.key_of(platform, store)
        return out

    def stats(self):
        s = {}
        for e in self.map.values():
            k = "%s/%s" % (e.get("price_type"), e.get("status"))
            s[k] = s.get(k, 0) + 1
        return s


class AliasTable(object):
    """人工审核过的别名：天梯型号 -> 价格表型号。

    只接受 data/price_aliases.json 里明确写出理由与审核日的条目，
    程序不推断、不自动生成，也不把同族关系当别名。
    """

    def __init__(self, path, errors=None):
        self.path = path
        self.map = {}
        self.items = []
        self.error = ""
        try:
            d = _read_json(path)
            for x in (d.get("aliases") or []):
                if not isinstance(x, dict):
                    continue
                src = str(x.get("tier_name") or "").strip()
                dst = str(x.get("price_key") or "").strip()
                if not src or not dst or not x.get("reason") or not x.get("reviewed"):
                    continue      # 缺理由或缺审核日的一律不用
                self.map[src] = dst
                self.items.append(x)
        except FileNotFoundError:
            self.error = "缺少 data/price_aliases.json，别名匹配关闭"
        except Exception as exc:
            self.error = "别名表读取失败：%s（别名匹配关闭）" % exc
        if self.error and errors is not None:
            errors.append(self.error)

    def get(self, name):
        return self.map.get(name)


def enrich(rec, key, source_map):
    """把一条价格记录补全成带来源语义的字典（不改 price / date 等原值）

    新格式记录（自带 source_type / price_type）以自己的字段为准；
    旧格式记录（只有 platform + store）走映射表；映射表查不到就是待核实。
    """
    out = dict(rec)
    out["key"] = key
    if rec.get("source_type") or rec.get("price_type"):
        e = {
            "source_type": rec.get("source_type") or "unknown",
            "source_name": rec.get("source_name") or "",
            "store": rec.get("store") or "",
            "price_type": rec.get("price_type") or "unknown",
            "price_scope": rec.get("price_scope") or "",
            "status": rec.get("status") or "confirmed",
            "note": rec.get("note") or "记录自带来源语义",
        }
    else:
        e = source_map.get(rec.get("platform"), rec.get("store"))
    for f in ("source_type", "source_name", "store", "price_type", "price_scope", "status", "note"):
        out[f] = e.get(f, "")
    out["platform_legacy"] = rec.get("platform") or ""
    out["store_legacy"] = rec.get("store") or ""
    return out


def pick(records):
    """同一型号命中多条记录时的唯一选择规则。

    采集日期新者优先 → price_ts 新者优先 → 价格性质更接近成交者优先 → 价格低者优先
    → 原始键字典序（保证完全确定，不随 dict 顺序抖动）。
    """
    if not records:
        return None
    def k(r):
        try:
            price = float(r.get("price"))
        except (TypeError, ValueError):
            price = 10 ** 9
        return (str(r.get("date") or ""),
                str(r.get("price_ts") or ""),
                TYPE_RANK.get(r.get("price_type"), 0),
                -price,
                str(r.get("key") or ""))
    return sorted(records, key=k)[-1]


def source_text(rec):
    """来源短语：ZOL / 京东 · 某旗舰店 / 待核实"""
    if not rec:
        return "—"
    name = rec.get("source_name") or ""
    store = rec.get("store") or ""
    if store and store not in name:
        return "%s · %s" % (name or "来源未知", store)
    return name or "来源未知"


def nature_text(rec):
    if not rec:
        return "无价格记录"
    t = rec.get("price_type") or "unknown"
    label = TYPE_LABEL.get(t, "来源待核实")
    scope = SCOPE_LABEL.get(rec.get("price_scope") or "", "")
    if scope:
        return "%s（%s）" % (label, scope)
    return label


def cell_text(rec, age=None, stale_days=30):
    """榜表价格单元格：334 元·参考 / 850 元·店铺 / 240 元·待核 / —"""
    if not rec:
        return "—"
    v = rec.get("price")
    if not isinstance(v, (int, float)):
        return "—"
    tag = TYPE_SHORT.get(rec.get("price_type") or "unknown", "待核")
    s = "%d 元·%s" % (int(v), tag)
    if age is not None and age > stale_days:
        s += "*"
    return s


def describe(rec, age=None, stale_days=30):
    """详情面板里的价格说明（多行，口径写清楚）"""
    if not rec:
        return ("无价格记录\n"
                "  该型号没有通过严格型号匹配的价格快照；不估算、不用相近型号代替。")
    v = rec.get("price")
    price = ("%d 元" % int(v)) if isinstance(v, (int, float)) else "—"
    lines = ["%s · %s" % (price, nature_text(rec))]
    lines.append("  来源：%s" % source_text(rec))
    d = rec.get("date") or ""
    # 本机电商实时价/行情库价不是随包快照，说明里不能写成「离线快照」
    note0 = str(rec.get("note") or "")
    live = bool(rec.get("live")) or note0.startswith(
        ("电商实时价", "行情库现价", "本机天梯采集"))
    if note0.startswith("电商实时价"):
        tag = "本机电商实时价"
    elif note0.startswith("行情库现价"):
        tag = "本机行情库"
    elif note0.startswith("本机天梯采集"):
        tag = "本机采集"
    else:
        tag = "本机实时价" if live else "离线快照"
    if d:
        if age is None:
            lines.append("  采集：%s（%s）" % (d, tag))
        elif age > stale_days:
            lines.append("  采集：%s（%s，%d 天前，已超过 %d 天）" % (d, tag, age, stale_days))
        else:
            lines.append("  采集：%s（%s，%d 天前）" % (d, tag, age))
    note = rec.get("note") or ""
    if note:
        lines.append("  说明：%s" % note)
    t = rec.get("price_type")
    if t == "media_reference":
        lines.append("  口径：媒体参考价只用于量级参考，不等于任何店铺的成交价")
    elif t == "retail_listing":
        lines.append("  口径：店铺挂牌价是标价，不等于成交价，也未扣除活动与补贴")
    elif t == "retail_actual":
        lines.append("  口径：成交记录价来自旧数据标注，未逐单复核")
    elif t == "unknown":
        lines.append("  口径：来源无法确认，价格仅供参考，不视为成交价")
    return "\n".join(lines)


def snapshot_line(updated_at):
    """状态栏/提示用的快照标识"""
    if not updated_at or updated_at == "—":
        return "价格快照：无（离线数据缺失）"
    return "价格快照 %s（离线快照，非实时）" % updated_at


def fallback_text(updated_at):
    """在线采价失败时的回退说明"""
    if not updated_at or updated_at == "—":
        return "在线采价失败，且没有可用的离线快照"
    return "在线采价失败，已回退内置离线快照（更新 %s，非实时行情）" % updated_at