# -*- coding: utf-8 -*-
"""外设清单文本解析：把用户粘贴的一段话拆成结构化的外设条目。

只做纯文本推断，不联网、不猜具体型号：识别不出的行会进 warnings，由界面提示用户。
"""
import re

# 部件类型关键词（按“在句中最早出现”判定，避免「机箱…散热器限高」被误判成散热）
TYPES = (
    ("电源", ("电源", "psu", "供电")),
    ("散热", ("散热器", "一体水", "水冷", "风冷", "塔式", "冷排", "散热")),
    ("显示器", ("显示器", "显示屏", "屏幕", "电竞屏")),
    ("机箱", ("机箱",)),
    ("风扇", ("机箱风扇", "风扇")),
)

STATUS_INSTALLED = ("已装机", "装机", "在用", "使用中", "现役")
STATUS_BACKUP = ("已退役", "退役", "闲置", "备用", "坏了", "故障", "吃灰")

# 规格里的常见记号：瓦数、80PLUS、模组、尺寸、分辨率、刷新率、解热、热管、板型等
SPEC_PATTERNS = (
    r"\d{3,4}\s*W\s*解热",
    r"解热\s*\d{3,4}\s*W",
    r"额定\s*\d{3,4}\s*W",
    r"\d{3,4}\s*W",
    r"白金牌|非金牌|金牌|银牌|铜牌|白牌",
    r"全模组|半模组|非模组",
    r"ATX\s*3\.\d",
    r"ATX\s*2\.\d",
    r"12V-2x6|12VHPWR|12V-2X6",
    r"双塔\s*\d*\s*热管|单塔\s*\d*\s*热管|\d+\s*热管",
    r"\d+\s*×\s*\d+\s*mm",
    r"\d+\s*-\s*\d+\s*mm",
    r"\d{2,3}\s*mm",
    r"ARGB|RGB",
    r"\d{2,4}\s*Hz",
    r"2K|4K|1080P|1440P|2160P",
    r"\d{2,3}\s*寸|\d{1,2}\.\d\s*寸",
    r"IPS|VA|TN|OLED|MiniLED",
    r"海景房|全塔|中塔|ITX|M-ATX|ATX",
    r"Type-C|HDMI\s*2\.\d|DP\s*1\.\d",
)

_SPEC_RE = re.compile("|".join(SPEC_PATTERNS), re.IGNORECASE)
_NOTE_RE = re.compile(r"(?:备注|说明)\s*[:：]\s*(.*)$")
_TOKEN_SEP = re.compile(r"[,\s;:，；：/()（）\[\]·|]+")
_QUALIFIER = re.compile(r"^(?:限高|高|长|宽|厚|深|重|约|额定)+$")


def _normalize(text):
    table = str.maketrans({
        "（": "(", "）": ")", "：": ":", "，": ",", "；": ";", "　": " ",
        "／": "/", "－": "-", "Ｗ": "W", "ｗ": "w",
    })
    return (text or "").translate(table).replace("\u00a0", " ")


def _strip_bullet(line):
    s = line.strip()
    s = re.sub(r"^[\s\-–—*•·]+", "", s)
    s = re.sub(r"^\d+\s*[.、)]\s*", "", s)
    return s.strip()


def _detect_type(text):
    """按最早出现的关键词判定类型，返回 (base, key, index)。"""
    best = None
    low = text.lower()
    for base, keys in TYPES:
        for k in keys:
            idx = low.find(k.lower())
            if idx < 0:
                continue
            if best is None or idx < best[2] or (idx == best[2] and len(k) > len(best[1])):
                best = (base, k, idx)
    if best is None:
        return None, "", -1
    return best


def _detect_status(text):
    for k in STATUS_BACKUP:
        if k in text:
            return "已退役/备用", k
    for k in STATUS_INSTALLED:
        if k in text:
            return "已装机", k
    return "在用", ""


def _part_label(base, status):
    if status == "已退役/备用":
        return "%s(已退役/备用)" % base
    if status == "已装机":
        return "%s(已装机)" % base
    return base


def _auto_score(base, spec, status):
    """按可读规格给一个保守默认分，用户可在界面里改。"""
    if status == "已退役/备用":
        return 4.0
    s = spec.lower()
    watt = 0
    m = re.search(r"(\d{3,4})\s*W", spec, re.IGNORECASE)
    if m:
        watt = int(m.group(1))
    if base == "电源":
        if watt >= 1000:
            score = 9.5
        elif watt >= 850:
            score = 9.0
        elif watt >= 750:
            score = 8.5
        elif watt >= 650:
            score = 8.0
        elif watt >= 550:
            score = 7.0
        elif watt >= 450:
            score = 6.0
        elif watt:
            score = 4.5
        else:
            score = 7.0
        if "非金牌" in spec or "白牌" in spec:
            score -= 0.5
        elif "金牌" in spec:
            score += 0.5
        return round(max(1.0, min(10.0, score)), 1)
    if base == "散热":
        if "水冷" in spec or "冷排" in spec:
            score = 8.5
        elif "双塔" in spec:
            score = 8.5
        elif "单塔" in spec or "塔式" in spec:
            score = 7.5
        else:
            score = 7.0
        if watt >= 250:
            score += 0.5
        elif watt and watt < 150:
            score -= 0.5
        return round(max(1.0, min(10.0, score)), 1)
    if base == "显示器":
        hz = 0
        m = re.search(r"(\d{3,4})\s*Hz", spec, re.IGNORECASE)
        if m:
            hz = int(m.group(1))
        hi = "2K" in spec or "4K" in spec
        if hi and hz >= 144:
            return 9.0
        if hi:
            return 8.5
        if hz >= 144:
            return 8.0
        return 7.0
    if base == "机箱":
        score = 7.5
        if "海景房" in spec or "全塔" in spec:
            score += 0.5
        return round(min(10.0, score), 1)
    if base == "风扇":
        return 7.0
    return 7.0


def parse_line(raw):
    """解析一行，返回 (item, warning)。识别不出类型时 item 为 None。"""
    text = _normalize(raw).strip()
    if not text:
        return None, ""
    text = _strip_bullet(text)

    note = ""
    m = _NOTE_RE.search(text)
    if m:
        note = m.group(1).strip()
        text = text[:m.start()].strip()
    elif "|" in text:
        left, right = text.split("|", 1)
        text, note = left.strip(), right.strip()

    base, type_key, idx = _detect_type(text)
    if not base:
        return None, "无法识别部件类型（需含电源/散热/机箱/显示器/风扇）：%s" % text[:40]

    status, status_key = _detect_status(text)

    specs, model_parts = [], []
    for tok in _TOKEN_SEP.split(text):
        tok = tok.strip()
        if not tok:
            continue
        # 类型词：整词等于类型词就丢掉；在 token 开头时剥掉，剩下的（如「电源鑫谷GM850W」）当型号
        if tok.lower() == type_key.lower():
            continue
        if tok.lower().startswith(type_key.lower()) and len(tok) > len(type_key):
            tok = tok[len(type_key):]
        for sk in STATUS_INSTALLED + STATUS_BACKUP:
            tok = tok.replace(sk, "")
        if not tok.strip():
            continue
        found = _SPEC_RE.findall(tok)
        leftover = _SPEC_RE.sub(" ", tok)
        leftover = re.sub(r"[^\w\u4e00-\u9fa5]+", " ", leftover)
        leftover_tokens = [x for x in leftover.split() if x]
        if found:
            for f in found:
                f = re.sub(r"\s+", " ", f.strip())
                if f and f.lower() not in [x.lower() for x in specs]:
                    specs.append(f)
        if not leftover_tokens:
            continue
        if found:
            # 剩余全是中文限定/后缀（如「限高157mm」的「限高」、「非金牌」的「非」）：
            # 整块当规格描述，不进型号
            tail = "".join(leftover_tokens)
            if len(tail) <= 6 and all("\u4e00" <= ch <= "\u9fff" for ch in tail):
                tok2 = re.sub(r"\s+", " ", tok)
                if tok2.lower() not in [x.lower() for x in specs]:
                    specs.append(tok2)
                continue
        model_parts.append(tok)

    spec = " ".join(specs)
    model = " ".join(model_parts)
    model = re.sub(r"\s+", " ", model).strip(" -·,;")
    if not model and not spec:
        model = text

    item = {
        "part": _part_label(base, status),
        "model": model,
        "spec": spec,
        "score": _auto_score(base, spec, status),
        "note": note,
    }
    return item, ""


def parse_text(text):
    """解析整段粘贴内容，返回 (items, warnings)。

    支持每行一个部件，也支持用分号（；/;）分隔同一行的多个部件。
    """
    items, warnings = [], []
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        segments = [line]
        if len(line) > 12 and (";" in line or "；" in line):
            segments = [seg for seg in re.split(r"[;；]", line) if seg.strip()]
        for seg in segments:
            item, warn = parse_line(seg)
            if item:
                items.append(item)
            elif warn:
                warnings.append(warn)
    return items, warnings


def dedupe_key(item):
    """判断重复用的键：同类型 + 型号（忽略空格与大小写）。"""
    part = (item.get("part") or "").split("(")[0].strip().lower()
    model = re.sub(r"\s+", "", item.get("model") or "").lower()
    return part, model
