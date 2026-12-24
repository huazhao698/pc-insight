# -*- coding: utf-8 -*-
"""各目录页面的纯逻辑：筛选、CSV、状态改写、方案/评测导出文本。

这里不碰 Tk，也不读写任何界面对象，便于单测；界面只负责取值、调用、展示结果。
口径原则沿用项目既有约定：缺数据就留空并写明原因，不用推测值补位。
"""
import csv
import io

# 装机进度页可选的部件状态；顺序即界面上从「在用」到「放着」的排列
PART_STATES = ("在役", "已装机", "待装机", "已退役", "备用")

PRICE_HEADERS = ("分类", "型号", "现价", "历史最低", "历史最高", "涨跌",
                 "定位", "来源", "实时抓取时间", "链接")

PERIPH_HEADERS = ("部件", "型号", "规格", "评分", "备注")

STATUS_HEADERS = ("部件", "型号 / 规格", "状态", "能否修改")

PLAN_HEADERS = ("方案", "预算", "部件", "型号", "价格", "价格口径")

DB_HEADERS = ("型号", "厂商", "类别", "数据状态", "数据库 ID")


# ---------------------------------------------------------------- CSV
def csv_text(headers, rows):
    """表头 + 行 → CSV 文本（RFC4180，CRLF 换行，便于 Excel 直接打开）。"""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(list(headers))
    for row in rows or []:
        writer.writerow(["" if cell is None else cell for cell in row])
    return buf.getvalue()


def write_csv(path, headers, rows):
    """写 CSV 到 path（UTF-8 带 BOM，Excel 中文不乱码），返回写入路径。"""
    text = csv_text(headers, rows)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        f.write(text)
    return path


# ---------------------------------------------------------------- 行情
def is_live_item(item):
    """这一条是不是「今天真抓过」的价：实时抓取标记、来源带「实时」、或有电商成交价。"""
    if not isinstance(item, dict):
        return False
    if item.get("live_fetched_at"):
        return True
    if "实时" in str(item.get("source") or ""):
        return True
    shop = item.get("shop")
    if isinstance(shop, dict):
        for site in ("taobao", "jd"):
            hit = shop.get(site)
            if isinstance(hit, dict) and hit.get("price") not in (None, ""):
                return True
    return False


# 行情页排序方式；「默认」保持行情库本身的分类与排列顺序
PRICE_SORTS = ("默认", "价格低→高", "价格高→低", "名称")


def price_value(item):
    """条目现价的数值；没有价或不是数字时返回 None（排序时一律排在有价之后）。"""
    if not isinstance(item, dict):
        return None
    val = item.get("cur")
    if isinstance(val, bool) or val is None or val == "":
        return None
    if isinstance(val, (int, float)):
        return float(val) if val else None
    txt = str(val).replace(",", "").replace("¥", "").replace("元", "").strip()
    try:
        num = float(txt)
    except (TypeError, ValueError):
        return None
    return num if num > 0 else None


def sort_pairs(pairs, sort="默认"):
    """在每个分类内部排序，保证分类小标题仍然成段；缺价的排在本分类末尾。"""
    pairs = list(pairs or [])
    if sort not in ("价格低→高", "价格高→低", "名称"):
        return pairs
    order = []
    groups = {}
    for cname, it in pairs:
        if cname not in groups:
            groups[cname] = []
            order.append(cname)
        groups[cname].append((cname, it))
    for cname in order:
        group = groups[cname]
        if sort == "名称":
            group.sort(key=lambda pair: str(pair[1].get("name") or ""))
        else:
            priced = [pair for pair in group if price_value(pair[1]) is not None]
            unpriced = [pair for pair in group if price_value(pair[1]) is None]
            priced.sort(key=lambda pair: price_value(pair[1]), reverse=(sort == "价格高→低"))
            groups[cname] = priced + unpriced
    return [pair for cname in order for pair in groups[cname]]


def price_items(prices, category="全部", only_live=False, keyword="", sort="默认"):
    """按分类 / 是否实时 / 关键字筛出行情条目，返回 [(分类名, item), ...]。"""
    kw = str(keyword or "").strip().lower()
    out = []
    for cat in (prices or {}).get("categories") or []:
        if not isinstance(cat, dict):
            continue
        cname = str(cat.get("name") or "")
        if category and category != "全部" and cname != category:
            continue
        for item in cat.get("items") or []:
            if not isinstance(item, dict):
                continue
            if only_live and not is_live_item(item):
                continue
            if kw:
                hay = " ".join(str(item.get(k) or "") for k in ("name", "status", "source"))
                if kw not in hay.lower():
                    continue
            out.append((cname, item))
    return sort_pairs(out, sort)


def price_categories(prices):
    """行情库里出现过的分类名（给筛选下拉用）。"""
    names = []
    for cat in (prices or {}).get("categories") or []:
        if isinstance(cat, dict) and cat.get("name"):
            names.append(str(cat["name"]))
    return names


def _csv_cell(val):
    """空值统一成空串：新增条目没有历史样本时 low/high 为 None，不能导出成 "None"。"""
    return "" if val is None else val


def price_rows(pairs):
    """把 [(分类, item)] 转成 CSV 行。"""
    rows = []
    for cname, it in pairs:
        rows.append((cname, it.get("name", ""), _csv_cell(it.get("cur")),
                     _csv_cell(it.get("low")), _csv_cell(it.get("high")), _csv_cell(it.get("trend")),
                     it.get("status", ""), it.get("source", ""),
                     it.get("live_fetched_at", ""), it.get("link", "")))
    return rows


def price_detail_text(cname, it):
    """双击/详情用的多行说明：把这一条的口径一次讲清。"""
    lines = ["%s · %s" % (cname or "未分类", it.get("name", ""))]
    cur = it.get("cur")
    lines.append("现价：%s" % (("%s 元" % format(int(cur), ",")) if isinstance(cur, (int, float))
                               and cur else "—"))
    for label, key in (("历史最低", "low"), ("历史最高", "high")):
        val = it.get(key)
        if isinstance(val, (int, float)) and val:
            lines.append("%s：%s 元" % (label, format(int(val), ",")))
    if it.get("trend"):
        lines.append("涨跌：%s" % it["trend"])
    if it.get("status"):
        lines.append("定位：%s" % it["status"])
    if it.get("source"):
        lines.append("来源：%s" % it["source"])
    if it.get("price_basis"):
        lines.append("口径：%s" % it["price_basis"])
    shop = it.get("shop")
    if isinstance(shop, dict):
        for site, label in (("taobao", "淘宝"), ("jd", "京东")):
            hit = shop.get(site)
            if isinstance(hit, dict) and hit.get("price") not in (None, ""):
                lines.append("%s 实时：%s 元%s" % (
                    label, format(int(hit["price"]), ","),
                    "（%s）" % hit.get("fetched_at", "") if hit.get("fetched_at") else ""))
    if it.get("live_fetched_at"):
        lines.append("ZOL 实时抓取：%s" % it["live_fetched_at"])
    lines.append("实时价取自本次抓取，行情基线价不是市价承诺；下单前请看电商页面。")
    return "\n".join(lines)


def price_link(it):
    """条目对应的可打开链接：优先电商实时链接，其次行情库的比价链接。"""
    if not isinstance(it, dict):
        return ""
    return str(it.get("live_url") or it.get("link") or "")


def price_history_text(name, records, limit=12):
    """历史价摘要：records 是 price_hist 读出的 [(时间, 价格, 来源), ...]。"""
    rows = [r for r in (records or []) if r and r[0] is not None]
    if not rows:
        return "%s：还没有本机历史价样本（抓过实时价后会自动累积）。" % (name or "")
    rows = rows[-limit:]
    lines = ["%s 本机历史价（最近 %d 条）：" % (name or "", len(rows))]
    for r in rows:
        ts, price, src = (list(r) + ["", "", ""])[:3]
        try:
            price_txt = "%s 元" % format(int(price), ",")
        except (TypeError, ValueError):
            price_txt = str(price)
        lines.append("  %s  %s  %s" % (ts, price_txt, src))
    return "\n".join(lines)


# ---------------------------------------------------------------- 装机进度
def base_part_name(part):
    """从 `散热器 待装机` / `硬盘(待装)` 这类文本里剥出部件名。"""
    text = str(part or "").strip()
    for junk in ("（待装）", "(待装)", "（已装）", "(已装)", "（在役）", "(在役)"):
        text = text.replace(junk, "")
    for state in ("已装机", "待装机", "已退役", "备用", "在役"):
        text = text.replace(state, "")
    return text.strip() or "部件"


def set_part_state(part, state):
    """把 part 文本里的状态词换掉；`在役` 不带状态词（build_parts_status 的默认分支）。"""
    state = str(state or "").strip()
    if state not in PART_STATES:
        raise ValueError("不支持的状态：%r" % (state,))
    base = base_part_name(part)
    return base if state == "在役" else "%s %s" % (base, state)


def status_rows(statuses):
    """[(part, model, status, color)] → CSV 行 + 是否可改（系统件由检测结果决定）。"""
    rows = []
    for item in statuses or []:
        part, model, status = (list(item) + ["", "", ""])[:3]
        editable = "可改（外设条目）" if "在用" not in str(part) and "已装" not in str(part) \
            else "只读（检测结果）"
        rows.append((part, model, status, editable))
    return rows


def status_counts(statuses):
    """各状态计数，给顶部色标用。"""
    counts = {}
    for item in statuses or []:
        status = (list(item) + ["", "", ""])[2]
        counts[status] = counts.get(status, 0) + 1
    return counts


# ---------------------------------------------------------------- 升级方案
def plan_rows(plan):
    """[方案 dict] → CSV 行；价格缺失写「—」，估算标注写在价格口径列。"""
    rows = []
    for p in plan or []:
        title = p.get("title", "")
        budget = p.get("budget", "")
        for it in p.get("items") or []:
            price = it.get("price")
            if isinstance(price, (int, float)) and price:
                price_txt = int(price)
            elif price in (None, "", 0):
                price_txt = "—"
            else:
                price_txt = price
            basis = "估算" if it.get("est") else "采集/基线"
            rows.append((title, budget, it.get("part", ""), it.get("model", ""),
                         price_txt, basis))
    return rows


def plan_markdown(plan, meta="", note=""):
    """升级方案导出为 Markdown（人可读，粘进聊天/文档都行）。"""
    lines = ["# 电脑智评 · 升级方案", ""]
    if meta:
        lines += [meta, ""]
    if not plan:
        lines += ["（当前没有可执行的升级方案：整机已成型，或缺少必要数据）", ""]
    for p in plan or []:
        lines.append("## %s（预算 %s）" % (p.get("title", ""), p.get("budget", "")))
        lines.append("")
        lines.append("| 部件 | 型号 | 价格 | 口径 |")
        lines.append("| --- | --- | --- | --- |")
        for it in p.get("items") or []:
            price = it.get("price")
            price_txt = ("%s 元" % format(int(price), ",")) if isinstance(price, (int, float)) \
                and price else "—"
            basis = "估算" if it.get("est") else "采集/基线"
            lines.append("| %s | %s | %s | %s |" % (
                it.get("part", ""), it.get("model", ""), price_txt, basis))
        if p.get("note"):
            lines += ["", "> %s" % p["note"]]
        lines.append("")
    if note:
        lines += [note, ""]
    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------- 硬件数据库
def db_rows_from_tree(values):
    """[(型号, 厂商, 类别, 数据状态, ID)] → CSV 行（原样搬，只做缺列保护）。"""
    rows = []
    for v in values or []:
        v = list(v) + [""] * (len(DB_HEADERS) - len(v))
        rows.append(tuple(v[:len(DB_HEADERS)]))
    return rows


def db_count_text(rows, keyword="", category="全部"):
    """搜索结果的计数说明，替代以前一片空白的状态行。"""
    n = len(rows or [])
    if not n:
        return "没有匹配项（关键字：%s，类别：%s）；可换关键字或点「匹配本机配置」" % (
            keyword or "空", category or "全部")
    cpu = sum(1 for r in rows if len(r) > 2 and str(r[2]).upper() == "CPU")
    gpu = sum(1 for r in rows if len(r) > 2 and str(r[2]).upper() == "GPU")
    return "命中 %d 条（CPU %d / GPU %d）· 关键字：%s · 类别：%s" % (
        n, cpu, gpu, keyword or "空", category or "全部")


# ---------------------------------------------------------------- 性能评测
def perf_summary_text(summary, complete, data, items, bottlenecks, scenarios):
    """把性能评测页现成的几段文字拼成可复制文本（不改写内容）。"""
    blocks = ["【性能评测结论】", summary or ""]
    if complete:
        blocks.append("数据完整度：" + complete)
    if data:
        blocks.append(data)
    if items:
        blocks += ["", "分项目成绩："] + ["  " + line for line in items]
    if bottlenecks:
        blocks += ["", "瓶颈分析："] + ["  " + line for line in bottlenecks]
    if scenarios:
        blocks += ["", "适用场景："] + ["  " + line for line in scenarios]
    blocks += ["", "口径：只用已收录的正式成绩比较，缺数据保持未知，不用规格推算代替实测。"]
    return "\n".join([b for b in blocks if b is not None]).strip() + "\n"
