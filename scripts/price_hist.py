# -*- coding: utf-8 -*-
"""
天梯价格历史（append-only JSONL）+ 时效/基线/最低 聚合

三条硬规则（与界面口径一致）：
  1. 只追加成功采到的记录；失败只进 last_error，绝不覆盖或抹掉既有价格；
  2. 基线 = 近 90 天样本的中位数，样本 < 3 条就返回 None（界面显示「—」）；
  3. 最低 = 近 30 天有效样本的最小值；超过 30 天的最新记录标「过期」，不参与基线/最低。

反转要求：任何对外字段拿不到就返回 None，调用方必须显示「—」，不得估算。
"""
import json
import os
import statistics
import time
from datetime import datetime

try:
    from core.contract import get_logger, log_once
except Exception:      # 单独跑本模块时也能拿到一个可用日志器
    import logging
    def get_logger():
        return logging.getLogger("pc_config_helper")
    def log_once(key, msg, level=logging.WARNING, exc_info=False):
        get_logger().log(level, msg, exc_info=exc_info)
        return True

LOG = get_logger()

FRESH_DAYS = 7          # 7 天内算「新鲜」
VALID_DAYS = 30         # 30 天外算「过期」，不参与最低/基线
BASELINE_DAYS = 90      # 基线窗口
BASELINE_MIN = 3        # 基线至少 3 个样本


def _dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    d = os.path.join(base, "pc_config_helper")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        log_once("price_hist:mkdir", "价格历史目录创建失败，本次写盘会失败", exc_info=True)
    return d


def history_path():
    return os.path.join(_dir(), "price_history.jsonl")


def urls_path():
    return os.path.join(_dir(), "price_urls.json")


def errors_path():
    return os.path.join(_dir(), "price_errors.json")


# ---------------- 写入 ----------------
def append(records):
    """追加成功记录（每行一条 JSON），返回写入条数

    整批拼成一次 write，避免多行被拆成多次调用后与另一进程的行交错成半行；
    Windows 上偶发共享冲突时退避重试，仍失败返回 0（调用方可提示「写入失败」）。
    """
    if not records:
        return 0
    path = history_path()
    payload = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in records)
    for attempt in range(4):
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write(payload)
            return len(records)
        except PermissionError:
            time.sleep(0.05 * (attempt + 1))
        except Exception:
            # 写盘失败等于丢掉本轮采到的价，必须留痕（调用方据此提示「写入失败」）
            LOG.warning("价格历史写入失败，本轮 %d 条未落盘：%s", len(records), path, exc_info=True)
            return 0
    LOG.warning("价格历史写入连续 %d 次被占用，本轮 %d 条未落盘：%s", 4, len(records), path)
    return 0


def save_errors(fails, stamp=None):
    """失败只记原因与时间，不写价格、不动历史"""
    if not fails:
        return
    path = errors_path()
    data = {}
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f) or {}
        except Exception:
            data = {}
            LOG.debug("price_errors.json 读取失败，按空表重建：%s", path, exc_info=True)
    at = stamp or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for f in fails:
        key = "%s|%s" % (f.get("cat", ""), f.get("name", ""))
        old = data.get(key) or {}
        data[key] = {"name": f.get("name"), "cat": f.get("cat"),
                     "reason": f.get("reason", ""), "at": at,
                     "count": int(old.get("count", 0)) + 1}
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def load_urls():
    try:
        with open(urls_path(), "r", encoding="utf-8") as f:
            return json.load(f) or {}
    except Exception:
        return {}


def save_urls(d):
    path = urls_path()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, path)


# ---------------- 读取 ----------------
def load(name=None):
    """读取历史；name 给定时只返回该型号的记录（按时间升序）"""
    path = history_path()
    if not os.path.exists(path):
        return []
    out = []
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                except Exception:
                    LOG.debug("价格历史存在损坏行，已跳过：%s", path, exc_info=True)
                    continue
                if name is not None and r.get("name") != name:
                    continue
                out.append(r)
    except Exception:
        LOG.warning("价格历史读取中断，返回已读到的 %d 条：%s", len(out), path, exc_info=True)
        return out
    out.sort(key=lambda r: str(r.get("at", "")))
    return out


def _parse_at(s):
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(s)[:19], fmt)
        except Exception:
            continue
    return None


def _days(r, now):
    dt = _parse_at(r.get("at"))
    if dt is None:
        return None
    return (now - dt).total_seconds() / 86400.0


def _agg_from(recs, now):
    recs = [r for r in recs if isinstance(r.get("price"), int) and r.get("price") > 0]
    if not recs:
        return None
    last = recs[-1]
    age = _days(last, now)
    if age is None:
        state = "expired"
    elif age <= FRESH_DAYS:
        state = "fresh"
    elif age <= VALID_DAYS:
        state = "stale"
    else:
        state = "expired"
    valid = [r for r in recs if (_days(r, now) is not None and _days(r, now) <= VALID_DAYS)]
    pool = [r for r in recs if (_days(r, now) is not None and _days(r, now) <= BASELINE_DAYS)]
    baseline = None
    if len(pool) >= BASELINE_MIN:
        baseline = int(round(statistics.median([r["price"] for r in pool])))
    low, low_at = None, ""
    if valid:
        cheap = min(valid, key=lambda r: r["price"])
        low, low_at = cheap["price"], str(cheap.get("at", ""))[:10]
    return {
        "last": last, "last_price": last["price"], "last_at": last.get("at", ""),
        "age_days": None if age is None else round(age, 2), "state": state,
        "baseline": baseline, "low": low, "low_at": low_at,
        "samples": len(recs), "samples_valid": len(valid),
    }


def agg(name, now=None):
    """单型号聚合；没有记录返回 None"""
    return _agg_from(load(name), now or datetime.now())


def agg_all(now=None):
    """一次读盘、按型号分组聚合：天梯一屏 500 行必须走这个，避免 500 次读文件"""
    now = now or datetime.now()
    groups = {}
    for r in load():
        n = r.get("name")
        if not n:
            continue
        groups.setdefault(n, []).append(r)
    return {k: _agg_from(v, now) for k, v in groups.items()}


def last_at(name):
    recs = load(name)
    return str(recs[-1].get("at", "")) if recs else ""


def last_at_map():
    """一次读盘算出每个型号的最新采集时间（按型号分组的字符串时间）"""
    groups = {}
    for r in load():
        n = r.get("name")
        if not n:
            continue
        cur = groups.get(n)
        at = str(r.get("at", ""))
        if cur is None or at >= cur:
            groups[n] = at
    return groups


def pick_least_recent(names, limit, now=None):
    """按「最久没采到」排序取前 N 个，保证全库轮转有上限

    只读一次历史文件（旧实现每个型号各读一遍，41 款要扫 41 次磁盘），
    型号数量继续增长时不再变慢。
    """
    now = now or datetime.now()
    last_map = last_at_map()
    rows = []
    for n in names:
        dt = _parse_at(last_map.get(n, ""))
        key = (now - dt).total_seconds() if dt else 10 ** 12
        rows.append((key, n))
    rows.sort(key=lambda x: -x[0])
    return [n for _k, n in rows[:limit]]


def describe(agg_dict):
    """给界面用的短文案；缺值一律「—」"""
    if not agg_dict:
        return "本机未采集到该型号价格"
    state = agg_dict.get("state", "expired")
    age = agg_dict.get("age_days")
    if age is None:
        when = "时间未知"
    elif age * 24 < 1:
        when = "刚刚"
    elif age < 1:
        when = "%d 小时前" % int(round(age * 24))
    else:
        when = "%d 天前" % int(age)
    tag = {"fresh": "", "stale": "（较旧）", "expired": "（过期，仅供参考）"}.get(state, "")
    base = "最近采集 %s · %s 元%s" % (when, agg_dict.get("last_price"), tag)
    baseline = agg_dict.get("baseline")
    low = agg_dict.get("low")
    base += " · 基线 %s" % (("%d 元" % baseline) if baseline else "—")
    base += " · 近 30 天低 %s" % (("%d 元（%s）" % (low, agg_dict.get("low_at"))) if low else "—")
    return base
