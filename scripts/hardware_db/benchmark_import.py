# -*- coding: utf-8 -*-
"""受校验的基准成绩导入（PC-DEV-004）。

设计原则：
- 先预览、后写入；任何一条错误都拒绝整份导入，不产生半成品。
- 型号只做规范化精确匹配，失败即拒绝，不猜测相似型号。
- 正式导入只接受 public_benchmark / independent_review / local 来源；
  estimated/calculated 不得作为正式公开成绩导入。
- 重复键为 hardware_id + benchmark_id + test_version + test_platform + source_id。
- 写入使用单事务，失败回滚；正式库写入前保留一份 .pre-import.bak。
"""
import json
import math
import os
import shutil
import sqlite3
from datetime import datetime

from . import db, query
from .validate import validate_benchmark_definition, validate_benchmark_result, DATE_RE

SOURCE_TYPES_FOR_RESULT = {
    "public_benchmark": {"public_benchmark", "independent_review"},
    "measured": {"local"},
    "estimated": {"estimate"},
    "calculated": {"estimate"},
}
FORMAL_RESULT_TYPES = {"public_benchmark", "measured"}


def load_payload(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _date_ok(value):
    return bool(value) and bool(DATE_RE.match(str(value)[:10]))


def _definition_from_row(row):
    return dict(row) if row else None


def preview(db_path, payload):
    """校验整份数据并返回预览；不写入数据库。"""
    errors = []
    warnings = []
    meta = payload.get("meta") or {}
    data_kind = meta.get("data_kind")
    if data_kind not in ("formal", "test"):
        errors.append("meta.data_kind 必须为 formal 或 test")
    if data_kind == "formal" and not meta.get("license_ack"):
        errors.append("正式导入必须在 meta.license_ack 声明来源使用边界")
    if not _date_ok(meta.get("collected_at")):
        errors.append("meta.collected_at 日期格式非法")

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        source_ids = {r["source_id"] for r in conn.execute("SELECT source_id FROM sources")}
        hardware = {r["hardware_id"]: dict(r) for r in conn.execute(
            "SELECT hardware_id, category, model FROM hardware")}
        defs = {r["benchmark_id"]: dict(r) for r in conn.execute(
            "SELECT * FROM benchmark_definitions")}
        existing = {}
        for r in conn.execute(
                "SELECT hardware_id, benchmark_id, test_version, test_platform, source_id, score "
                "FROM benchmark_results"):
            key = (r["hardware_id"], r["benchmark_id"], r["test_version"],
                   r["test_platform"] or "", r["source_id"])
            existing[key] = r["score"]

        new_sources = payload.get("sources", [])
        for s in new_sources:
            if s.get("source_id") in source_ids:
                warnings.append("来源已存在，沿用现有记录：%s" % s.get("source_id"))
                continue
            from .validate import validate_source
            errors.extend(["来源 %s: %s" % (s.get("source_id", "?"), e)
                           for e in validate_source(s)])
            source_ids.add(s.get("source_id"))

        definitions = payload.get("benchmarks", [])
        for d in definitions:
            errors.extend(["基准 %s: %s" % (d.get("benchmark_id", "?"), e)
                           for e in validate_benchmark_definition(d)])
            if d.get("benchmark_id") in defs:
                old = defs[d["benchmark_id"]]
                for k in ("name", "test_item", "metric", "unit", "test_version",
                          "score_direction"):
                    if str(old.get(k) or "") != str(d.get(k) or ""):
                        errors.append("基准定义冲突 %s: %s 不一致" % (d["benchmark_id"], k))
            else:
                defs[d["benchmark_id"]] = dict(d)

        planned = []
        duplicate_keys = set()
        for i, r in enumerate(payload.get("results", []), 1):
            label = "成绩 #%d" % i
            errors.extend(["%s: %s" % (label, e)
                           for e in validate_benchmark_result(r, set(hardware), set(defs))])
            if r.get("hardware_id") not in hardware:
                errors.append("%s: hardware_id 不存在" % label)
                continue
            if r.get("benchmark_id") not in defs:
                errors.append("%s: benchmark_id 不存在" % label)
                continue
            if r.get("source_id") not in source_ids:
                errors.append("%s: source_id 不存在" % label)
                continue
            if not _date_ok(r.get("collected_at")):
                errors.append("%s: collected_at 日期格式非法" % label)
            if r.get("published_at") and not _date_ok(r.get("published_at")):
                errors.append("%s: published_at 日期格式非法" % label)
            if not isinstance(r.get("score"), (int, float)) or isinstance(r.get("score"), bool):
                errors.append("%s: score 不是数值" % label)
            elif not math.isfinite(float(r["score"])) or float(r["score"]) <= 0:
                errors.append("%s: score 必须为有限正数" % label)
            if int(r.get("is_test", 0)) not in (0, 1):
                errors.append("%s: is_test 非法" % label)
            if data_kind == "formal" and int(r.get("is_test", 0)) == 1:
                errors.append("%s: 正式导入不得包含 is_test=1" % label)
            if data_kind == "test" and int(r.get("is_test", 0)) != 1:
                errors.append("%s: 测试导入必须显式 is_test=1" % label)
            if data_kind == "formal" and r.get("result_type") not in FORMAL_RESULT_TYPES:
                errors.append("%s: 正式导入不接受估算/计算结果" % label)

            source_type = None
            for s in payload.get("sources", []):
                if s.get("source_id") == r.get("source_id"):
                    source_type = s.get("source_type")
                    break
            if source_type is None:
                row = conn.execute("SELECT source_type FROM sources WHERE source_id=?",
                                   (r.get("source_id"),)).fetchone()
                source_type = row["source_type"] if row else None
            allowed = SOURCE_TYPES_FOR_RESULT.get(r.get("result_type"), set())
            if source_type not in allowed:
                errors.append("%s: result_type=%s 与来源类型=%s 不匹配" %
                              (label, r.get("result_type"), source_type))

            defn = defs.get(r.get("benchmark_id"))
            if defn and r.get("test_version") != defn.get("test_version"):
                errors.append("%s: test_version 与基准定义不一致（%r != %r）" %
                              (label, r.get("test_version"), defn.get("test_version")))

            key = (r.get("hardware_id"), r.get("benchmark_id"), r.get("test_version"),
                   r.get("test_platform") or "", r.get("source_id"))
            if key in duplicate_keys:
                errors.append("%s: 文件内重复记录 %r" % (label, key))
            duplicate_keys.add(key)
            if key in existing:
                if float(existing[key]) == float(r["score"]):
                    warnings.append("%s: 与库内记录完全重复，将跳过" % label)
                    continue
                errors.append("%s: 与库内同键记录分数冲突，拒绝覆盖" % label)
            planned.append(r)

        if not payload.get("results") and not definitions:
            errors.append("没有可导入的成绩或基准定义")
        counts = {"sources": len(new_sources), "definitions": len(definitions),
                  "results": len(payload.get("results", [])), "would_insert": len(planned),
                  "duplicates_skipped": len(payload.get("results", [])) - len(planned)}
        return {
            "ok": not errors, "errors": errors, "warnings": warnings,
            "counts": counts, "planned": planned,
            "meta": meta,
            "db_before": _snapshot(conn),
        }
    finally:
        conn.close()


def _snapshot(conn):
    return {
        "hardware": conn.execute("SELECT COUNT(*) FROM hardware").fetchone()[0],
        "sources": conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0],
        "definitions": conn.execute("SELECT COUNT(*) FROM benchmark_definitions").fetchone()[0],
        "results": conn.execute("SELECT COUNT(*) FROM benchmark_results WHERE is_test=0").fetchone()[0],
        "integrity": conn.execute("PRAGMA quick_check").fetchone()[0],
    }


def apply_import(db_path, payload):
    """应用已校验的导入；任何失败回滚，已有数据不变。"""
    preview_data = preview(db_path, payload)
    if not preview_data["ok"]:
        raise ValueError("导入校验失败（%d 项）: %s" %
                         (len(preview_data["errors"]), "; ".join(preview_data["errors"][:8])))
    if not preview_data["planned"]:
        return {"inserted": 0, "skipped": preview_data["counts"]["duplicates_skipped"],
                "preview": preview_data, "db_after": preview_data["db_before"]}

    backup = db_path + ".pre-import.bak"
    shutil.copy2(db_path, backup)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        conn.execute("BEGIN IMMEDIATE")
        for s in payload.get("sources", []):
            if conn.execute("SELECT 1 FROM sources WHERE source_id=?",
                            (s["source_id"],)).fetchone():
                continue
            conn.execute(
                "INSERT INTO sources(source_id,source_type,name,url,accessed_at,license_note) "
                "VALUES(?,?,?,?,?,?)",
                (s["source_id"], s["source_type"], s["name"], s.get("url"),
                 s["accessed_at"], s["license_note"]))
        for d in payload.get("benchmarks", []):
            if conn.execute("SELECT 1 FROM benchmark_definitions WHERE benchmark_id=?",
                            (d["benchmark_id"],)).fetchone():
                continue
            conn.execute(
                "INSERT INTO benchmark_definitions(benchmark_id,name,test_item,metric,unit,"
                "test_version,score_direction,test_conditions,description,source_id) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)",
                (d["benchmark_id"], d["name"], d["test_item"], d["metric"], d["unit"],
                 d["test_version"], d["score_direction"], d.get("test_conditions"),
                 d.get("description"), d.get("source_id")))
        for r in preview_data["planned"]:
            conn.execute(
                "INSERT INTO benchmark_results(hardware_id,benchmark_id,score,test_version,"
                "test_platform,conditions,source_id,collected_at,published_at,confidence,"
                "result_type,is_test,notes) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (r["hardware_id"], r["benchmark_id"], r["score"], r["test_version"],
                 r.get("test_platform"), r.get("conditions"), r["source_id"],
                 r["collected_at"], r.get("published_at"), r["confidence"],
                 r["result_type"], int(r["is_test"]), r.get("notes")))
        integrity = conn.execute("PRAGMA quick_check").fetchone()[0]
        if integrity != "ok":
            raise RuntimeError("写入后完整性检查失败: %s" % integrity)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        after = _snapshot(conn)
    finally:
        conn.close()
    return {"inserted": len(preview_data["planned"]),
            "skipped": preview_data["counts"]["duplicates_skipped"],
            "backup": backup, "preview": preview_data, "db_after": after,
            "imported_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}


def import_file(db_path, payload_path):
    payload = load_payload(payload_path)
    return apply_import(db_path, payload)
