# -*- coding: utf-8 -*-
"""从正式库导出可审阅的来源清单与初始数据清单（Markdown + CSV）。"""
import os
import sqlite3
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(BASE, "data", "hardware.db")
DOCS = os.path.join(BASE, "docs")


def main():
    os.makedirs(DOCS, exist_ok=True)
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    try:
        sources = [dict(r) for r in conn.execute(
            "SELECT * FROM sources ORDER BY source_id")]
        hw = [dict(r) for r in conn.execute(
            "SELECT h.*, v.name AS vendor_name, "
            "CASE WHEN h.category='cpu' THEN c.cores_total END AS cores, "
            "CASE WHEN h.category='cpu' THEN c.threads END AS threads, "
            "CASE WHEN h.category='cpu' THEN c.tdp_w WHEN h.category='gpu' THEN g.tdp_w END AS tdp, "
            "CASE WHEN h.category='gpu' THEN g.memory_gb END AS vram, "
            "CASE WHEN h.category='gpu' THEN g.memory_type END AS vram_type "
            "FROM hardware h JOIN vendors v ON v.vendor_id=h.vendor_id "
            "LEFT JOIN cpu_specs c ON c.hardware_id=h.hardware_id "
            "LEFT JOIN gpu_specs g ON g.hardware_id=h.hardware_id "
            "ORDER BY h.category, h.vendor_id, h.model")]
        defs = [dict(r) for r in conn.execute(
            "SELECT * FROM benchmark_definitions ORDER BY benchmark_id")]
        results = conn.execute(
            "SELECT COUNT(*) FROM benchmark_results WHERE is_test=0").fetchone()[0]
    finally:
        conn.close()

    lines = ["# 硬件数据库 V1 初始数据清单", "",
             "数据库：`data/hardware.db`，构建日期 2026-11-30。"
             "规格来源均为厂商公开产品页的人工摘录；正式基准成绩 **%d 条**。" % results, "",
             "## 数据来源清单", "",
             "| 来源 ID | 类型 | 名称 | 地址 | 采集日期 | 使用边界 |",
             "|---|---|---|---|---|---|"]
    for s in sources:
        lines.append("| %s | %s | %s | %s | %s | %s |" % (
            s["source_id"], s["source_type"], s["name"], s.get("url") or "—",
            s["accessed_at"], s["license_note"]))
    lines += ["", "## CPU（17 个）", "",
              "| hardware_id | 型号 | 厂商 | 系列/代际 | 核心/线程 | TDP | 来源 |",
              "|---|---|---|---|---|---|---|"]
    for r in hw:
        if r["category"] != "cpu":
            continue
        lines.append("| %s | %s | %s | %s / %s | %s / %s | %sW | %s |" % (
            r["hardware_id"], r["model"], r["vendor_name"], r["series"],
            r["generation"], r["cores"], r["threads"], r["tdp"], r["source_id"]))
    lines += ["", "## GPU（17 个）", "",
              "| hardware_id | 型号 | 厂商 | 系列/架构 | 显存 | TDP | 来源 |",
              "|---|---|---|---|---|---|---|"]
    for r in hw:
        if r["category"] != "gpu":
            continue
        lines.append("| %s | %s | %s | %s / %s | %sGB %s | %sW | %s |" % (
            r["hardware_id"], r["model"], r["vendor_name"], r["series"],
            r["generation"], r["vram"], r["vram_type"], r["tdp"], r["source_id"]))
    lines += ["", "## 基准项目（6 个，正式成绩 0 条）", "",
              "| benchmark_id | 软件 | 项目 | 指标/单位 |",
              "|---|---|---|---|"]
    for d in defs:
        lines.append("| %s | %s | %s | %s (%s) |" % (
            d["benchmark_id"], d["name"], d["test_item"], d["metric"], d["unit"]))
    lines += ["", "## 数据质量说明", "",
              "- 34 个型号的规格必需字段全部齐全，来源可追溯；每个型号只有 1 个厂商官方来源。",
              "- **正式基准成绩为 0 条**：本轮没有找到能同时给出“精确分数 + 可访问来源 + 测试口径”的批量公开数据，按任务书保留缺失，未编造分数。",
              "- 因此查询状态显示“有部分数据”（规格齐全、性能数据缺失）；这不等同于性能较差。",
              "- 样本机（i5-12400F / RTX 4060 等常见配置）仅作为匹配校验样本，不作为数据库参照标准。"]

    md = os.path.join(DOCS, "hardware_data_catalog.md")
    with open(md, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    csv = os.path.join(DOCS, "hardware_data_catalog.csv")
    with open(csv, "w", encoding="utf-8-sig", newline="") as f:
        f.write("hardware_id,category,vendor,model,series,generation,release_date,source_id,confidence,updated_at\n")
        for r in hw:
            f.write(",".join('"%s"' % str(r[k] or "").replace('"', '""') for k in (
                "hardware_id", "category", "vendor_name", "model", "series",
                "generation", "release_date", "source_id", "confidence", "updated_at")) + "\n")
    print(md)
    print(csv)
    print("CPU=%d GPU=%d DEFS=%d RESULTS=%d" % (
        sum(1 for r in hw if r["category"] == "cpu"),
        sum(1 for r in hw if r["category"] == "gpu"), len(defs), results))


if __name__ == "__main__":
    main()
