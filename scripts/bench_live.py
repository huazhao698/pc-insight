"""在线基准刷新：用 PassMark 公开页面的聚合数值刷新本机基准样本。

数据边界（与 docs/benchmark-semantics 一致）：
- 只取 CPU 页的「CPU Mark（多线程平均）」与「Single Thread Rating」，
  显卡页的「Average G3D Mark」；不抓明细、不复制数据集；
- 只刷新数据库里已有正式成绩的同一批型号（样本就是它们），不凭空新增型号；
- 每页都核对下载页标题与型号是否一致，PassMark 按名重定向到别的型号时直接丢弃；
- 任何一步失败都逐条记录原因，本机库数据保持不变，界面显示失败清单，
  绝不把抓不到的情况写成猜测值。
"""

import io
import json
import os
import re
import sqlite3
import tempfile
import threading
import time
import urllib.request
from urllib.parse import quote
from datetime import datetime

from core.contract import log_exception

CPU_BASE = "https://www.cpubenchmark.net/cpu.php?cpu=%s"
GPU_BASE = "https://www.videocardbenchmark.net/gpu.php?gpu=%s"
GPU_LIST = "https://www.videocardbenchmark.net/gpu_list.php"

UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

CACHE_NAME = "bench_live.json"
GAP = 1.5
TIMEOUT = 20

_lock = threading.Lock()
_last = [0.0]


def app_data_dir():
    base = os.environ.get("APPDATA") or tempfile.gettempdir()
    return os.path.join(base, "pc_config_helper")


def cache_path(directory=None):
    return os.path.join(directory or app_data_dir(), CACHE_NAME)


# ---------------------------------------------------------------- 抓取与解析
def _throttle(gap=None):
    g = GAP if gap is None else gap
    with _lock:
        wait = g - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()


def _get(url, timeout=TIMEOUT, gap=None):
    _throttle(gap)
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            import gzip
            raw = gzip.GzipFile(fileobj=io.BytesIO(raw)).read()
        return raw.decode("utf-8", "replace")


def _title(html):
    m = re.search(r"<title>(.*?)</title>", html or "", re.S)
    return re.sub(r"\s+", " ", m.group(1)).strip() if m else ""


def _num(m):
    try:
        return int(str(m).replace(",", "").strip())
    except Exception:
        return None


def parse_cpu(html):
    """CPU 页 -> {pm-cpu-multi, pm-cpu-single}；解析不到的项目不出现。"""
    out = {}
    m = re.search(r"Multithread Rating</div>[\s\S]{0,200}?>([\d,]{3,7})<", html or "")
    if m:
        v = _num(m.group(1))
        if v and 100 <= v <= 300000:
            out["pm-cpu-multi"] = v
    m = re.search(r"Single Thread Rating</div>[\s\S]{0,200}?>([\d,]{2,6})<", html or "")
    if m:
        v = _num(m.group(1))
        if v and 100 <= v <= 20000:
            out["pm-cpu-single"] = v
    return out


def parse_gpu(html):
    """显卡页 -> {pm-gpu-g3d}；页面没有 G3D 分数时不返回。"""
    out = {}
    m = re.search(r"Average G3D Mark[\s\S]{0,400}?>([\d,]{3,7})<", html or "")
    if not m:
        m = re.search(r"font-size:\s*44px[^>]*>([\d,]{3,7})<", html or "")
    if m:
        v = _num(m.group(1))
        if v and 100 <= v <= 300000:
            out["pm-gpu-g3d"] = v
    return out


_STRIP = ("intel core ", "amd ryzen ", "nvidia geforce ", "geforce ", "radeon ",
          "intel ", "core ", "ryzen ", "amd ")


def _norm(s):
    s = str(s or "").lower()
    for p in _STRIP:
        if s.startswith(p):
            s = s[len(p):]
    return re.sub(r"[\s\-_]+", "", s)


def model_ok(title, model):
    """页标题必须包含型号主体，防止 PassMark 按名重定向到别的型号。"""
    t, m = _norm(title), _norm(model)
    if not t or not m:
        return False
    if m in t:
        return True
    # 显示型号可能带后缀（如「RTX 5070 Ti 16G」），退一步按去掉容量后缀的主体比对
    core = re.sub(r"(16g|12g|8g|24g|20g|10g|4g)$", "", m)
    return len(core) >= 5 and core in t


def search_url(model, category):
    base = CPU_BASE if category == "cpu" else GPU_BASE
    return base % quote(str(model).replace(" ", "+"))


def gpu_list_rows(html):
    """显卡列表页 -> [(归一化名称, 原始名称, G3D 分数)]；一页覆盖全部型号。"""
    out = []
    for m in re.finditer(
            r'HREF="video_lookup\.php\?[^"]*?id=\d+"[^>]*>([^<]{2,60})</A>\s*</TD>\s*<TD[^>]*>([\d,]+)<',
            html or "", re.I):
        name, score = m.group(1), _num(m.group(2))
        if name and score:
            out.append((_norm(name), name.strip(), score))
    return out


def match_gpu(rows, model):
    """列表页里按归一化名称精确匹配；没有精确项就不猜。"""
    key = _norm(model)
    for k, name, score in rows:
        if k == key:
            return {"name": name, "score": score}
    core = re.sub(r"(16g|12g|8g|24g|20g|10g|4g)$", "", key)
    hits = [(name, score) for k, name, score in rows if len(core) >= 5 and k == core]
    return {"name": hits[0][0], "score": hits[0][1]} if hits else None


# ---------------------------------------------------------------- 目标型号
def targets(db_path):
    """数据库里已有 PassMark 正式成绩的型号清单（同一型号只出现一次）。

    返回 [{hardware_id, model, category, url, benchmarks:[bid,...]}]
    """
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT b.hardware_id, h.model, h.category, b.benchmark_id, s.url "
            "FROM benchmark_results b "
            "JOIN hardware h ON h.hardware_id=b.hardware_id "
            "LEFT JOIN sources s ON s.source_id=b.source_id "
            "WHERE b.benchmark_id LIKE 'pm-%' AND b.is_test=0").fetchall()
    finally:
        conn.close()
    by_id = {}
    for r in rows:
        item = by_id.setdefault(r["hardware_id"], {
            "hardware_id": r["hardware_id"], "model": r["model"],
            "category": r["category"], "url": None, "benchmarks": []})
        if r["benchmark_id"] not in item["benchmarks"]:
            item["benchmarks"].append(r["benchmark_id"])
        url = r["url"] or ""
        if "benchmark.net" in url and not item["url"]:
            item["url"] = url
    out = []
    for item in by_id.values():
        if not item["url"]:
            item["url"] = search_url(item["model"], item["category"])
        out.append(item)
    return sorted(out, key=lambda x: (x["category"], x["model"]))


# ---------------------------------------------------------------- 刷新与缓存
def refresh(db_path, progress=None, stop=None, gap=GAP):
    """联网刷新基准样本；返回缓存结构（不落盘，由调用方决定是否保存）。

    显卡走列表页（一次请求拿到全部型号的 G3D 分数，按名称精确匹配），
    CPU 走单型号页（标题必须与型号一致）。任一路径失败只记原因，不猜分数。
    """
    items = targets(db_path)
    total = len(items)
    scores, models, errors = {}, {}, []
    ok = 0
    gpu_rows, gpu_list_err = [], None
    if any(it["category"] == "gpu" for it in items):
        try:
            gpu_rows = gpu_list_rows(_get(GPU_LIST, gap=gap))
        except Exception as e:
            gpu_list_err = "显卡列表页请求失败：%s" % e
    for i, it in enumerate(items, 1):
        if stop is not None and stop():
            errors.append({"model": it["model"], "reason": "已取消"})
            continue
        if progress:
            progress(i, total, it["model"])
        if it["category"] == "gpu" and "pm-gpu-g3d" in it["benchmarks"]:
            hit = match_gpu(gpu_rows, it["model"]) if gpu_rows else None
            if hit:
                scores[it["hardware_id"]] = {"pm-gpu-g3d": hit["score"]}
                models[it["hardware_id"]] = {
                    "model": it["model"], "category": "gpu", "url": GPU_LIST,
                    "title": hit["name"], "via": "list",
                    "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
                ok += 1
                continue
            errors.append({"model": it["model"], "url": GPU_LIST,
                           "reason": gpu_list_err or "显卡列表页没有同名型号，已跳过"})
            continue
        try:
            html = _get(it["url"], gap=gap)
        except Exception as e:
            errors.append({"model": it["model"], "url": it["url"],
                           "reason": "请求失败：%s" % e})
            continue
        title = _title(html)
        if not model_ok(title, it["model"]):
            errors.append({"model": it["model"], "url": it["url"],
                           "reason": "页面型号不符（%s），已丢弃" % (title or "无标题")})
            continue
        parsed = parse_cpu(html) if it["category"] == "cpu" else parse_gpu(html)
        parsed = {k: v for k, v in parsed.items() if k in it["benchmarks"]}
        if not parsed:
            errors.append({"model": it["model"], "url": it["url"],
                           "reason": "页面未解析到可用分数"})
            continue
        scores[it["hardware_id"]] = parsed
        models[it["hardware_id"]] = {"model": it["model"], "category": it["category"],
                                     "url": it["url"], "title": title, "via": "page",
                                     "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
        ok += 1
    return {"at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "ok": ok, "total": total, "scores": scores, "models": models,
            "errors": errors}


def save(cache, directory=None):
    path = cache_path(directory)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False)
        os.replace(tmp, path)
        return path
    except Exception:
        log_exception("基准在线缓存写入失败：%s" % path)
        return None


def load(directory=None):
    """读上次在线刷新缓存；没有/损坏返回 None（界面据此说明「尚未联网刷新」）"""
    try:
        with open(cache_path(directory), "r", encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("scores"), dict):
            return d
    except Exception:
        pass
    return None


def compare(cache, db_path):
    """在线值与本机库记录的差异（用于界面「一致性」提示，不改库）。"""
    if not isinstance(cache, dict) or not cache.get("scores"):
        return []
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT b.hardware_id, b.benchmark_id, b.score FROM benchmark_results b "
            "WHERE b.is_test=0 AND b.benchmark_id LIKE 'pm-%'").fetchall()
    finally:
        conn.close()
    local = {}
    for r in rows:
        local.setdefault(r["hardware_id"], {})[r["benchmark_id"]] = float(r["score"])
    out = []
    for hid, sc in cache["scores"].items():
        for bid, val in sc.items():
            base = local.get(hid, {}).get(bid)
            if not base:
                continue
            delta = round(100.0 * (float(val) - base) / base, 2)
            out.append({"hardware_id": hid, "benchmark_id": bid, "local": base,
                        "live": float(val), "delta_pct": delta})
    return out


def summary_text(cache):
    """一行摘要：抓取时间 / 成功数 / 失败清单（给状态栏与页面标签用）"""
    if not isinstance(cache, dict) or not cache.get("at"):
        return "尚未联网刷新基准，当前使用随包基准库"
    txt = "在线基准 %s ｜ 成功 %d/%d 型号" % (cache["at"], cache.get("ok", 0),
                                            cache.get("total", 0))
    errs = cache.get("errors") or []
    if errs:
        names = "、".join(str(e.get("model", "")) for e in errs[:3])
        more = "等 %d 个" % len(errs) if len(errs) > 3 else ""
        txt += " ｜ 未更新：%s%s" % (names, more)
    return txt
