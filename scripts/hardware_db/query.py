# -*- coding: utf-8 -*-
"""硬件数据库查询接口：搜索、详情、基准、比较、缺失字段、来源、状态。

所有返回值均为普通 dict/list，便于 tkinter 与 CLI 复用。
"""
import re
import sqlite3

CATEGORY_LABELS = {"cpu": "CPU", "gpu": "GPU"}
RESULT_TYPE_LABELS = {
    "measured": "本地实测",
    "public_benchmark": "公开基准",
    "estimated": "估算",
    "calculated": "计算结果",
}
CONFIDENCE_LABELS = {"high": "高", "medium": "中", "low": "低"}
STATUS_LABELS = {"complete": "有可靠数据", "partial": "有部分数据", "none": "暂无数据"}

_STRIP_WORDS = re.compile(
    r"\b(intel|amd|nvidia|geforce|radeon|core|processor|cpu|gpu|graphics|"
    r"with|series|盒装|散片|正式版|es|qs)\b",
    re.IGNORECASE,
)


def normalize_model(s):
    """仅做确定性别名清洗，不做模糊/相似匹配。"""
    if not s:
        return ""
    s = str(s).replace("（", "(").replace("）", ")").replace("®", "").replace("™", "")
    s = s.replace("–", "-").replace("—", "-").replace("／", "/")
    s = re.sub(r"\([^)]*\)", "", s)          # 去掉括号注释
    s = re.sub(r"@\s*[\d.]+\s*ghz", "", s, flags=re.I)
    s = re.sub(r"\b\d+\s*(st|nd|rd|th)\s*gen\b", " ", s, flags=re.I)
    s = re.sub(r"\b\d+\s*[- ]?core\b", "", s, flags=re.I)
    s = re.sub(r"[\s]+", " ", s).strip().lower()
    s = _STRIP_WORDS.sub(" ", s)
    # 保留 rtx/rx/arc/ti/super 等型号词，仅压缩分隔符
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    return s


def _compact(s):
    return normalize_model(s).replace(" ", "")


def _rows(cur):
    return [dict(r) for r in cur.fetchall()]


def search(path, category=None, vendor=None, model=None, limit=50, include_test=False):
    """按类别/厂商/型号模糊搜索（只匹配型号字符串，不做性能推断）。"""
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        sql = ("SELECT h.*, v.name AS vendor_name, "
               "CASE WHEN h.category='cpu' THEN c.cores_total WHEN h.category='gpu' THEN g.memory_gb END AS headline "
               "FROM hardware h JOIN vendors v ON v.vendor_id=h.vendor_id "
               "LEFT JOIN cpu_specs c ON c.hardware_id=h.hardware_id "
               "LEFT JOIN gpu_specs g ON g.hardware_id=h.hardware_id WHERE 1=1")
        args = []
        if category:
            sql += " AND h.category=?"
            args.append(category)
        if vendor:
            sql += " AND h.vendor_id=?"
            args.append(vendor.lower())
        if model:
            sql += " AND h.model LIKE ?"
            args.append("%" + model + "%")
        sql += " ORDER BY h.category, h.vendor_id, h.model LIMIT ?"
        args.append(int(limit))
        cur = conn.execute(sql, args)
        rows = _rows(cur)
        for r in rows:
            r["status_code"] = _status_code(conn, r)
            r["status"] = STATUS_LABELS[r["status_code"]]
        return rows
    finally:
        conn.close()


def _required_fields(conn, hardware_id, category):
    if category == "cpu":
        cols = ["socket", "process_nm", "cores_total", "threads", "base_clock_ghz",
                "boost_clock_ghz", "l2_cache_mb", "l3_cache_mb", "tdp_w", "memory_types",
                "memory_channels", "memory_speed_mt_s"]
        table = "cpu_specs"
    elif category == "gpu":
        cols = ["architecture", "process_nm", "shader_units", "memory_gb", "memory_type",
                "memory_bus_bit", "memory_bandwidth_gbps", "tdp_w", "pcie_interface"]
        table = "gpu_specs"
    else:
        return []
    row = conn.execute("SELECT * FROM %s WHERE hardware_id=?" % table, (hardware_id,)).fetchone()
    if not row:
        return cols
    return [c for c in cols if row[c] is None]


def _status_code(conn, hw):
    missing = _required_fields(conn, hw["hardware_id"], hw["category"])
    if len(missing) == _required_len(hw["category"]):
        return "none"
    bench = conn.execute(
        "SELECT COUNT(*) FROM benchmark_results WHERE hardware_id=? AND is_test=0",
        (hw["hardware_id"],)).fetchone()[0]
    if missing or bench == 0:
        return "partial"
    return "complete"


def _required_len(category):
    return 12 if category == "cpu" else 9


def get_hardware(path, hardware_id):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        hw = conn.execute(
            "SELECT h.*, v.name AS vendor_name, s.name AS source_name, s.url AS source_url, "
            "s.source_type, s.accessed_at AS source_accessed_at "
            "FROM hardware h JOIN vendors v ON v.vendor_id=h.vendor_id "
            "JOIN sources s ON s.source_id=h.source_id WHERE h.hardware_id=?",
            (hardware_id,)).fetchone()
        if not hw:
            return None
        d = dict(hw)
        if d["category"] == "cpu":
            spec = conn.execute("SELECT * FROM cpu_specs WHERE hardware_id=?", (hardware_id,)).fetchone()
        elif d["category"] == "gpu":
            spec = conn.execute("SELECT * FROM gpu_specs WHERE hardware_id=?", (hardware_id,)).fetchone()
        else:
            spec = None
        d["specs"] = dict(spec) if spec else {}
        d["missing_fields"] = _required_fields(conn, hardware_id, d["category"])
        d["status_code"] = _status_code(conn, d)
        d["status"] = STATUS_LABELS[d["status_code"]]
        d["data_kind"] = "规格" if d["status_code"] != "none" else "暂无规格"
        return d
    finally:
        conn.close()


def benchmarks_for(path, hardware_id, include_test=False):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        sql = ("SELECT b.*, d.name AS benchmark_name, d.test_item, d.metric, d.unit, "
               "d.test_version AS definition_version, d.score_direction, d.test_conditions, "
               "s.name AS source_name, s.url AS source_url, s.source_type "
               "FROM benchmark_results b JOIN benchmark_definitions d ON d.benchmark_id=b.benchmark_id "
               "JOIN sources s ON s.source_id=b.source_id WHERE b.hardware_id=?")
        args = [hardware_id]
        if not include_test:
            sql += " AND b.is_test=0"
        sql += " ORDER BY d.name, b.test_version, b.test_platform, b.score DESC"
        rows = _rows(conn.execute(sql, args))
        for r in rows:
            r["result_type_label"] = RESULT_TYPE_LABELS.get(r["result_type"], r["result_type"])
            r["confidence_label"] = CONFIDENCE_LABELS.get(r["confidence"], r["confidence"])
        groups = {}
        for r in rows:
            key = (r["benchmark_id"], r["test_version"])
            groups.setdefault(key, []).append(r)
        out = []
        for (bid, version), items in groups.items():
            out.append({"benchmark_id": bid, "benchmark_name": items[0]["benchmark_name"],
                        "test_item": items[0]["test_item"], "metric": items[0]["metric"],
                        "unit": items[0]["unit"], "test_version": version,
                        "score_direction": items[0]["score_direction"],
                        "test_conditions": items[0]["test_conditions"],
                        "records": items})
        return {"hardware_id": hardware_id, "groups": out, "has_data": bool(out)}
    finally:
        conn.close()


def compare_benchmark(path, benchmark_id, hardware_ids, test_version=None, include_test=False):
    """同一基准项目、同一测试版本内比较；不接受跨软件/跨版本汇总。"""
    if len(hardware_ids) < 2:
        raise ValueError("至少选择两个硬件")
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        defn = conn.execute(
            "SELECT * FROM benchmark_definitions WHERE benchmark_id=?", (benchmark_id,)).fetchone()
        if not defn:
            raise ValueError("未知基准项目: %s" % benchmark_id)
        versions = [r[0] for r in conn.execute(
            "SELECT DISTINCT test_version FROM benchmark_results WHERE benchmark_id=? AND is_test=0",
            (benchmark_id,))]
        if not versions:
            versions = [defn["test_version"]]
        if test_version is None:
            if len(versions) > 1:
                raise ValueError("该基准存在多个测试版本（%s），必须指定 test_version" %
                                 ", ".join(str(v) for v in versions))
            test_version = versions[0]
        if test_version not in versions:
            raise ValueError("该基准没有测试版本 %s 的正式成绩" % test_version)
        items = []
        for hid in hardware_ids:
            hw = conn.execute("SELECT model, category FROM hardware WHERE hardware_id=?", (hid,)).fetchone()
            if not hw:
                raise ValueError("未知硬件: %s" % hid)
            sql = ("SELECT score, test_version, test_platform, result_type, source_id, confidence, is_test "
                   "FROM benchmark_results WHERE hardware_id=? AND benchmark_id=? AND test_version=?")
            args = [hid, benchmark_id, test_version]
            if not include_test:
                sql += " AND is_test=0"
            rows = _rows(conn.execute(sql, args))
            items.append({"hardware_id": hid, "model": hw["model"], "category": hw["category"],
                          "records": rows, "has_data": bool(rows)})
        return {"benchmark": dict(defn), "test_version": test_version, "items": items,
                "note": "仅比较同一 benchmark_id + test_version 下的分数，不同软件/版本不合并"}
    finally:
        conn.close()


def missing_data(path, category=None):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        sql = "SELECT hardware_id, model, category FROM hardware"
        args = []
        if category:
            sql += " WHERE category=?"
            args.append(category)
        rows = _rows(conn.execute(sql + " ORDER BY category, model", args))
        out = []
        for hw in rows:
            missing = _required_fields(conn, hw["hardware_id"], hw["category"])
            bench = conn.execute(
                "SELECT COUNT(*) FROM benchmark_results WHERE hardware_id=? AND is_test=0",
                (hw["hardware_id"],)).fetchone()[0]
            out.append({"hardware_id": hw["hardware_id"], "model": hw["model"],
                        "category": hw["category"], "missing_specs": missing,
                        "benchmark_records": bench,
                        "status": STATUS_LABELS[_status_code(conn, hw)]})
        return out
    finally:
        conn.close()


def benchmark_definitions(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        return _rows(conn.execute(
            "SELECT benchmark_id, name, test_item, metric, unit, test_version, "
            "score_direction, test_conditions, description, source_id "
            "FROM benchmark_definitions ORDER BY name, test_item"))
    finally:
        conn.close()


def sources_list(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        return _rows(conn.execute(
            "SELECT s.*, (SELECT COUNT(*) FROM hardware h WHERE h.source_id=s.source_id) AS hardware_count, "
            "(SELECT COUNT(*) FROM benchmark_results b WHERE b.source_id=s.source_id) AS benchmark_count "
            "FROM sources s ORDER BY s.source_id"))
    finally:
        conn.close()


def hardware_status(path, hardware_id):
    hw = get_hardware(path, hardware_id)
    if not hw:
        return {"code": "none", "label": "暂无数据"}
    return {"code": hw["status_code"], "label": hw["status"]}


def find_detected(path, name, category=None):
    """把检测到的型号匹配到数据库。

    只做规范化后的精确匹配；失败返回 matched=False，保留原名，绝不匹配相似型号。
    """
    raw = (name or "").strip()
    if not raw:
        return {"matched": False, "raw": raw, "reason": "空型号", "hardware": None}
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        cats = [category] if category in ("cpu", "gpu") else _guess_category(raw)
        norm = normalize_model(raw)
        compact = _compact(raw)
        for cat in cats:
            rows = _rows(conn.execute(
                "SELECT hardware_id, model, category FROM hardware WHERE category=?", (cat,)))
            exact = [r for r in rows if normalize_model(r["model"]) == norm or _compact(r["model"]) == compact]
            if len(exact) == 1:
                return {"matched": True, "raw": raw, "normalized": norm,
                        "hardware_id": exact[0]["hardware_id"], "model": exact[0]["model"],
                        "category": exact[0]["category"], "reason": "规范化精确匹配"}
            if len(exact) > 1:
                return {"matched": False, "raw": raw, "normalized": norm, "hardware": None,
                        "reason": "匹配到多个同类型号，需人工确认"}
        return {"matched": False, "raw": raw, "normalized": norm, "hardware": None,
                "reason": "数据库暂未收录"}
    finally:
        conn.close()


def _guess_category(name):
    s = name.lower()
    if any(k in s for k in ("rtx", "gtx", "radeon", "rx ", "arc ", "geforce", "显卡")):
        return ["gpu"]
    if any(k in s for k in ("i3", "i5", "i7", "i9", "ryzen", "cpu", "处理器")):
        return ["cpu"]
    return ["cpu", "gpu"]
