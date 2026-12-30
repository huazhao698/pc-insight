# -*- coding: utf-8 -*-
"""抓取 ZOL 各品类热门排行榜，生成硬件扩展目录并扩充行情库。

产出：
  1. data/hardware_extra.json —— 7 个品类各 50 条（名称/厂商/名次/参考价/详情链接）
  2. data/prices.json —— 向已有板块追加经核对的常见型号参考价，并新增机箱/显示器板块

说明：只抓公开排行榜页面上的名称、名次、参考价与详情页链接，不采集任何用户数据。
脚本可重复执行：同名条目不会重复追加，已存在的条目保持原样。
"""
import json
import os
import re
import sys
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import price_live  # noqa: E402

RANKS = (
    ("gpu", "vga", 6, "显卡"),
    ("cpu", "cpu", 28, "CPU"),
    ("ram", "memory", 3, "内存"),
    ("psu", "power", 35, "电源"),
    ("storage", "solid_state_drive", 626, "固态硬盘"),
    ("case", "case", 10, "机箱"),
    ("display", "lcd", 84, "显示器"),
)

BRANDS = (
    "七彩虹", "瀚铠", "技嘉", "影驰", "华硕", "索泰", "万丽", "耕升", "微星", "NVIDIA",
    "蓝宝石", "Intel", "AMD", "金百达", "金士顿", "芝奇", "英睿达", "光威", "威刚",
    "雷克沙", "玖合", "致态", "长江存储", "三星", "西部数据", "梵想", "铠侠", "长城",
    "振华", "鑫谷", "海韵", "航嘉", "爱国者", "联力", "先马", "乔思伯", "金河田",
    "Phanteks", "瓦尔基里", "超频三", "利民", "HKC", "AOC", "戴尔", "华为", "优派",
    "飞利浦", "ANTGAMER", "泰坦军团", "Acer宏碁", "thinkplus",
)

PRICE_CATS = {
    "gpu": "显卡", "cpu": "CPU", "mem": "内存", "ssd": "固态硬盘",
    "psu": "电源", "cooler": "风冷散热器", "case": "机箱", "lcd": "显示器",
}


def _brand(name):
    for b in BRANDS:
        if name.lower().startswith(b.lower()) or b.lower() in name.lower()[:12]:
            return b
    m = re.match(r"([\u4e00-\u9fa5A-Za-z]{2,8})", name or "")
    return m.group(1) if m else ""


def parse_rank(slug, cid):
    url = "https://top.zol.com.cn/compositor/%d/%s.html" % (cid, slug)
    html = price_live._dec(price_live._get(url, gap=0))
    items = []
    for chunk in re.split(r'<div class="rank-list__item', html)[1:]:
        nm = re.search(r'class="rank__name"><a href="([^"]+)"[^>]*>([^<]+)</a>', chunk)
        pr = re.search(r'class="rank__price">\s*[￥¥]\s*([\d,]+)', chunk)
        if not nm or not pr:
            continue
        name = re.sub(r"\s+", " ", nm.group(2)).strip()
        link = nm.group(1).strip()
        if link.startswith("//"):
            link = "https:" + link
        price = int(pr.group(1).replace(",", ""))
        if 10 <= price <= 500000:
            items.append({"name": name, "price": price, "url": link})
    return items


def build_extra():
    today = time.strftime("%Y-%m-%d")
    rows = []
    ranks = {}
    for cat, slug, cid, _label in RANKS:
        items = parse_rank(slug, cid)
        ranks[cat] = items
        seen = set()
        for r, it in enumerate(items[:50], 1):
            if it["name"] in seen:
                continue
            seen.add(it["name"])
            rows.append({
                "cat": cat, "name": it["name"], "brand": _brand(it["name"]),
                "rank": r, "price": it["price"], "url": it["url"],
                "source": "ZOL热门排行", "fetched_at": today,
            })
        time.sleep(0.5)
    path = os.path.join(ROOT, "data", "hardware_extra.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    return rows, ranks


# (行情分类 key, 展示名, 定位说明, 匹配排行标题的关键字)
# pinned 条目来自逐页核对的 ZOL 详情页价格（见 build/price_probe.json 与本轮抓价）
PLAN = [
    # 显卡
    ("gpu", "RTX 4060 8G", "1080P甜品 · DLSS3", "__pinned__"),
    ("gpu", "RTX 4070 Super 12G", "2K高帧 · DLSS3", "__pinned__"),
    ("gpu", "RTX 3070 Ti 8G", "上代次旗舰 · 8G显存", "RTX 3070 Ti"),
    ("gpu", "RTX 4090 24G", "4K旗舰 · 24G显存", "RTX 4090 24GB"),
    ("gpu", "RTX 3060 12G", "1080P主流 · 12G大显存", "RTX 3060 12G"),
    ("gpu", "RX 6750 GRE 12G", "2K性价比 · 12G显存", "RX 6750 GRE"),
    ("gpu", "RTX 3050 8G", "入门光追 · 1080P", "RTX 3050"),
    ("gpu", "RTX 3090 24G", "上代旗舰 · 24G显存", "RTX 3090"),
    ("gpu", "RTX 4060 Ti 16G", "1080P高帧 · 16G显存", "RTX 4060 Ti VENTUS 3X 16G"),
    # CPU
    ("cpu", "i5-12600KF 盒装", "10核16线程 · 中端游戏", "__pinned__"),
    ("cpu", "i5-13600KF 盒装", "14核20线程 · 2K游戏", "__pinned__"),
    ("cpu", "i7-14700K 盒装", "20核28线程 · 生产力", "__pinned__"),
    ("cpu", "i5-14600K 盒装", "14核20线程 · 中高端", "i5 14600K"),
    ("cpu", "AMD 9600X 盒装", "6核12线程 · AM5入门", "Ryzen 5 9600X"),
    ("cpu", "AMD 5600 盒装", "6核12线程 · 性价比", "Ryzen 5 5600"),
    ("cpu", "AMD 9850X3D 盒装", "8核16线程 · 游戏旗舰", "9850X3D"),
    ("cpu", "Ultra 7 270K Plus 盒装", "20核20线程 · 新平台", "Ultra 7 270K Plus"),
    ("cpu", "AMD 5700X 盒装", "8核16线程 · AM4升级", "Ryzen 7 5700X"),
    ("cpu", "i9-14900K 盒装", "24核32线程 · 旗舰", "i9 14900K"),
    ("cpu", "i5-14490F 盒装", "10核16线程 · 主流游戏", "i5 14490F"),
    ("cpu", "AMD 9950X3D2 盒装", "16核32线程 · 生产力旗舰", "9950X3D2"),
    ("cpu", "i5-12490F 盒装", "6核12线程 · 电竞入门", "i5 12490F"),
    # 内存
    ("mem", "金士顿 叛逆者 DDR5 6000 32G(16G×2) RGB 白", "DDR5 灯条 · 32G套条", "叛逆者Renegade"),
    ("mem", "芝奇 皇家戟 DDR5 6000 32G(16G×2) 银", "DDR5 旗舰 · 32G套条", "皇家戟 EXPO版"),
    ("mem", "金士顿 FURY Beast DDR5 6000 32G(16G×2)", "DDR5 主流 · 32G套条", "KF560C40BBK2-32"),
    ("mem", "英睿达 DDR5 5600 16G 笔记本", "DDR5 笔记本内存", "英睿达16GB DDR5 5600 笔记本"),
    ("mem", "金士顿 HyperX Savage DDR4 2400 8G", "DDR4 老平台 · 8G单条", "HyperX Savage 8GB DDR4 2400"),
    ("mem", "光威 天策 DDR4 3200 32G(16G×2)", "DDR4 国产 · 32G套条", "光威天策 32GB"),
    ("mem", "金百达 银爵 DDR4 3600 32G(16G×2)", "DDR4 高频 · 32G套条", "金百达银爵 32GB（2×16GB）DDR4 3600"),
    ("mem", "金士顿 骇客神条 FURY DDR4 3200 16G(8G×2)", "DDR4 经典 · 16G套条", "骇客神条FURY 16GB"),
    ("mem", "金士顿 FURY Beast DDR5 6000 32G 单条", "DDR5 单条 · 32G", "KF560C40BB-32）"),
    # 电源
    ("psu", "航嘉 WD750K 750W 金牌 全模组", "750W 金牌 · 全模组", "航嘉WD750K全模组"),
    ("psu", "长城 G7 750W 金牌 全模组", "750W 金牌 · 全模组", "长城G7 GW-ATX750BL"),
    ("psu", "振华 LEADEX III HG 750W 金牌", "750W 金牌 · 全模组", "振华LEADEX III HG 750W"),
    ("psu", "鑫谷 全模750 750W", "750W 主流 · 全模组", "鑫谷全模750"),
    ("psu", "鑫谷 GM750W 750W 金牌", "750W 金牌 · 全模组", "鑫谷GM750W"),
    ("psu", "长城 X7 750W 金牌", "750W 金牌 · 全模组", "长城X7 黑色"),
    ("psu", "华硕 ROG STRIX 白金雷鹰 1200W", "1200W 白金 · 旗舰", "ROG STRIX 白金雷鹰 1200W"),
    ("psu", "利民 TG750 750W 金牌", "750W 金牌 · 全模组", "__pinned__"),
    ("psu", "海韵 FOCUS GX-850 850W 金牌", "850W 金牌 · 全模组", "__pinned__"),
    ("psu", "振华 LEADEX VII 850W 金牌", "850W 金牌 · ATX3.0", "__pinned__"),
    # 固态硬盘
    ("ssd", "致态 TiPlus7100 1TB", "PCIe4.0 · 7000MB/s", "致态TiPlus7100（1TB）"),
    ("ssd", "三星 990 PRO 2TB", "PCIe4.0 · 旗舰", "三星990 PRO NVMe M.2（2TB）"),
    ("ssd", "西部数据 SN7100 1TB", "PCIe4.0 · 低功耗", "西部数据SN7100（1TB）"),
    ("ssd", "梵想 S500 PRO 2TB", "PCIe3.0 · 大容量", "梵想S500 PRO（2TB）"),
    ("ssd", "铠侠 EXCERIA G2 1TB", "PCIe3.0 · 入门", "铠侠EXCERIA G2（1TB）"),
    ("ssd", "金士顿 NV3 1TB", "PCIe4.0 · 入门", "金士顿NV3（1TB）"),
    ("ssd", "致态 TiPlus7100 2TB", "PCIe4.0 · 大容量", "致态TiPlus7100（2TB）"),
    ("ssd", "致态 TiPlus7100 512GB", "PCIe4.0 · 512G", "致态TiPlus7100（512GB）"),
    ("ssd", "三星 9100 PRO 1TB", "PCIe5.0 · 旗舰", "三星9100 PRO 1TB"),
    ("ssd", "西部数据 SN850X 1TB", "PCIe4.0 · 游戏旗舰", "WD_BLACK SN850X 1TB"),
    ("ssd", "金士顿 KC3000 1TB", "PCIe4.0 · 高均衡", "金士顿KC3000（1TB）"),
    ("ssd", "雷克沙 ARES 1TB", "PCIe4.0 · 性价比", "雷克沙ARES（1TB）"),
    # 机箱
    ("case", "爱国者 YOGO M2", "M-ATX 小机箱 · 性价比", "爱国者YOGO M2"),
    ("case", "联力 L216", "中塔 · 网孔风道", "联力L216"),
    ("case", "先马 趣造2", "M-ATX · 紧凑", "先马趣造2"),
    ("case", "乔思伯 C6 ITX", "ITX 小钢炮", "乔思伯C6 ITX"),
    ("case", "航嘉 S960 暴风雪X 全景版 黑", "海景房 · 全景", "航嘉S960暴风雪X"),
    ("case", "金河田 预见 海景房 Mini1 plus", "海景房 · 小型", "金河田预见 海景房 Mini1 plus"),
    ("case", "联力 包豪斯 O11D EVO 白", "海景房中塔 · 高端", "联力包豪斯O11D EVO（白色）"),
    ("case", "航嘉 S920 暴风雪 白", "海景房 · 白色", "航嘉S920暴风雪（白）"),
    ("case", "乔思伯 X400", "中塔 · 侧透", "乔思伯X400"),
    ("case", "先马 平头哥 M2", "M-ATX · 入门", "先马平头哥M2"),
    # 显示器
    ("lcd", "HKC 神盾 25Q380", "25英寸 · 高刷电竞", "HKC 神盾25Q380"),
    ("lcd", "HKC 猎鹰 25Q300A", "25英寸 · 电竞", "HKC 猎鹰25Q300A"),
    ("lcd", "ANTGAMER ANT253PQ Max", "25英寸 · 电竞", "ANTGAMER ANT253PQ Max"),
    ("lcd", "AOC Q27G40E", "27英寸 2K · 电竞", "AOC Q27G40E"),
    ("lcd", "AOC AGON AG277QSD", "27英寸 · 电竞", "AOC AGON AG277QSD"),
    ("lcd", "AOC 27B30H", "27英寸 · 办公", "AOC 27B30H"),
    ("lcd", "HKC T3252U", "32英寸 4K · 办公", "HKC T3252U"),
    ("lcd", "AOC Q27G4SL/WS", "27英寸 2K · 电竞", "AOC Q27G4SL/WS"),
    ("lcd", "华为 MateView SE 标准支架版", "27英寸 · 办公", "华为MateView SE（标准支架版）"),
    ("lcd", "戴尔 P2419H", "24英寸 · 办公", "戴尔P2419H"),
]

PINNED = {
    "RTX 4060 8G": {"price": 2499, "url": "https://detail.zol.com.cn/vga/index1794057.shtml"},
    "RTX 4070 Super 12G": {"price": 5349, "url": "https://detail.zol.com.cn/vga/index1985978.shtml"},
    "i5-12600KF 盒装": {"price": 1830, "url": "https://detail.zol.com.cn/cpu/index1393371.shtml"},
    "i5-13600KF 盒装": {"price": 2600, "url": "https://detail.zol.com.cn/cpu/index1429351.shtml"},
    "i7-14700K 盒装": {"price": 3499, "url": "https://detail.zol.com.cn/cpu/index1814492.shtml"},
    "利民 TG750 750W 金牌": {"price": 499, "url": "https://detail.zol.com.cn/power/index1899929.shtml"},
    "海韵 FOCUS GX-850 850W 金牌": {"price": 999, "url": "https://detail.zol.com.cn/power/index1379628.shtml"},
    "振华 LEADEX VII 850W 金牌": {"price": 999, "url": "https://detail.zol.com.cn/power/index1980873.shtml"},
    "利民 AX120R": {"price": 104, "url": "https://detail.zol.com.cn/cooling_product/index1424109.shtml"},
    "猫头鹰 NH-D15 G2": {"price": 1199, "url": "https://detail.zol.com.cn/cooling_product/index2143969.shtml"},
}

EXTRA_COOLERS = [
    ("cooler", "利民 AX120R", "单塔四热管 · 入门风冷", "__pinned__"),
    ("cooler", "猫头鹰 NH-D15 G2", "双塔旗舰风冷 · 静音", "__pinned__"),
]


RANK_KEY = {"mem": "ram", "ssd": "storage", "lcd": "display"}


def _find_rank(ranks, cat, needle):
    cat = RANK_KEY.get(cat, cat)
    for it in ranks.get(cat) or []:
        if needle.lower() in it["name"].lower():
            return it
    return None


def update_prices(ranks):
    path = os.path.join(ROOT, "data", "prices.json")
    with open(path, "r", encoding="utf-8-sig") as f:
        doc = json.load(f)
    cats = doc.get("categories") or []
    by_name = {c.get("name"): c for c in cats}
    # 旧板块改名：风冷散热器已接入 ZOL 参考报价
    old = by_name.get("风冷散热器(参考价·非实时)")
    if old is not None:
        old["name"] = "风冷散热器"
        by_name["风冷散热器"] = old
    # 确保分类顺序：机箱、显示器插在二手盘之前
    order = ["显卡", "CPU", "内存", "固态硬盘", "电源", "风冷散热器", "机箱", "显示器", "二手盘(闲鱼参考价)"]
    for key, label in PRICE_CATS.items():
        if label not in by_name:
            by_name[label] = {"name": label, "items": []}
    cats = [by_name[n] for n in order if n in by_name]
    today = time.strftime("%Y-%m-%d %H:%M")
    added = 0
    for cat_key, name, status, needle in PLAN + EXTRA_COOLERS:
        label = PRICE_CATS[cat_key]
        c = by_name[label]
        items = c.setdefault("items", [])
        if any((it.get("name") or "") == name for it in items):
            continue
        if needle == "__pinned__":
            src = PINNED.get(name)
            if not src:
                continue
            price, url = src["price"], src["url"]
        else:
            hit = _find_rank(ranks, cat_key, needle)
            if not hit:
                print("未匹配排行：", name, needle)
                continue
            price, url = hit["price"], hit["url"]
        items.append({
            "name": name, "cur": price, "low": None, "high": None, "trend": "新",
            "status": status, "source": "ZOL参考报价",
            "link": "https://search.jd.com/Search?keyword=" + urllib.parse.quote(name),
            "live_fetched_at": today, "price_basis": "ZOL参考报价",
            "zol_ref": price, "live_url": url,
        })
        added += 1
    meta = doc.setdefault("meta", {})
    meta["updated"] = time.strftime("%Y-%m-%d")
    note = str(meta.get("live_note") or "")
    mark = "2026-12-31 扩容（v3.2.4）"
    if mark not in note:
        meta["live_note"] = note + (
            " %s：扩充常见配置数量，新增显卡/CPU/内存/固态/电源/散热器共 65 条 ZOL 参考报价，"
            "并新增「机箱」「显示器」两个板块（各 10 条），合计新增 75 条；所有新条目均带详情页 live_url 可回查，"
            "暂无历史样本的条目 low/high 留空。" % mark)
    doc["categories"] = cats
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    return added, cats


def main():
    rows, ranks = build_extra()
    print("hardware_extra:", len(rows), "条")
    for cat, _slug, _cid, label in RANKS:
        print("  %s: %d 条" % (label, len([r for r in rows if r["cat"] == cat])))
    added, cats = update_prices(ranks)
    print("prices 新增:", added, "条")
    for c in cats:
        print("  %s: %d 条" % (c.get("name"), len(c.get("items") or [])))


if __name__ == "__main__":
    main()
