"""方案页「联网比价」的目标挑选（纯逻辑，不碰网络、不碰 UI）

两个原则：
1. 只收「有唯一型号」的条目。像「500G NVMe (PCIe3.0)」这种只有容量规格的品类泛称，
   一个详情页里挂着几十款不同产品，抓回来也证明不了是同一件东西 —— 归为品类价，
   不进联网比价名单（宁可缺价，也不拿错 SKU 的价格冒充市价）。
2. 优先复用已验证过的详情页地址：行情条目里的 live_url -> 实时价缓存里的 url ->
   条目 link（只认 detail.zol.com.cn 的详情页）。都没命中才回落到 ZOL 站内搜索。
"""
import re

_DETAIL_HOST = "detail.zol.com.cn/"
_SPEC_RE = re.compile(r"^\s*\d+\s*(?:G|T)B?\b", re.I)


def is_category_spec(name):
    """容量规格泛称（无品牌无型号）返回 True。"""
    s = str(name or "").strip()
    if not s:
        return True
    return bool(_SPEC_RE.match(s))


def detail_url(item):
    """从行情条目/实时价缓存里取已知的 ZOL 详情页地址；不是详情页返回空串。"""
    if not isinstance(item, dict):
        return ""
    for key in ("live_url", "url", "link"):
        u = str(item.get(key) or "").strip()
        if _DETAIL_HOST in u and "/index" in u:
            return u
    return ""


def build_targets(pairs, rows=None, cache_items=None):
    """方案里的 (型号, 类别) 序列 -> (targets, specs)

    targets: {name: (cat, 已知详情页地址或空串)}；specs: 被判为品类价的条目名列表（去重保序）。
    """
    rows = rows or {}
    cache_items = cache_items or {}
    targets, specs = {}, []
    for name, cat in pairs:
        name = str(name or "")
        if not name:
            continue
        if is_category_spec(name):
            if name not in specs:
                specs.append(name)
            continue
        url = detail_url(rows.get(name) or {}) or detail_url(cache_items.get(name) or {})
        targets.setdefault(name, (cat, url))
    return targets, specs
