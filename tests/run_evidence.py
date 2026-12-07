# -*- coding: utf-8 -*-
"""生成跨电脑测试证据：8 组配置 HTML + 异常数据 HTML + matrix.json（PASS/FAIL/BLOCKED）"""
import os, sys, json, re, datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import build_report
from core.contract import gpu_profile, ram_profile, platform_mature
import support

EVIDENCE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "evidence")
PRICES = support.load_prices()
EXPECT_GPU = {"A": 1, "B": 0, "C": 1, "D": 3, "E": 0, "F": -1, "G": 1, "H": 3}
EXPECT_RAM = {"A": "DDR4", "B": "DDR4", "C": "DDR4", "D": "DDR5", "E": "DDR4", "F": "DDR4", "G": "DDR5", "H": "DDR4"}
DEV_MARKERS = ["整机已成型", "1.5TB", "EL125", "开发者本机实测备注", "2400MHz"]


def check(fn):
    try:
        return fn(), None
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"


def row(cells):
    return " | ".join(str(c) for c in cells)


def main():
    os.makedirs(EVIDENCE, exist_ok=True)
    matrix = {"generated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
              "rows": [], "totals": {"PASS": 0, "FAIL": 0, "BLOCKED": 0, "N/A": 0}}

    def add(group, dim, status, detail, evidence=""):
        matrix["rows"].append({"group": group, "dim": dim, "status": status,
                               "detail": detail, "evidence": evidence})
        matrix["totals"][status] += 1

    print(f"{'组':<4}{'维度':<10}{'状态':<8}说明")
    for key, item in support.CONFIGS.items():
        cfg, per = item["cfg"], item["periphs"]
        html_path = os.path.join(EVIDENCE, f"{key}.html")

        # 1 配置读取
        v, err = check(lambda: cfg["cpu"]["name"] and len(cfg.get("gpu", [])) > 0)
        if err or not v:
            add(key, "配置读取", "FAIL", err or "CPU 型号为空")
        else:
            add(key, "配置读取", "PASS", cfg["cpu"]["name"])

        # 2 评分计算
        def _score():
            rows = build_report.evaluate(cfg, per)
            assert len(rows) >= 6, f"评测行数 {len(rows)}"
            assert all(isinstance(r[2], (int, float)) for r in rows)
            return len(rows)
        n, err = check(_score)
        add(key, "评分计算", "PASS" if n else "FAIL", f"{n} 行" if n else err)

        # 3 报告生成 + 内容检查
        def _report():
            html = build_report.generate_html(cfg, PRICES, per, budget=item["budget"])
            with open(html_path, "w", encoding="utf-8") as f:
                f.write(html)
            assert len(html) > 30_000, len(html)
            assert cfg["cpu"]["name"] in html
            assert "Traceback" not in html
            assert "当前配置评测" in html
            if key != "H":
                for m in DEV_MARKERS:
                    assert m not in html, f"污染：{m}"
            return len(html)
        size, err = check(_report)
        add(key, "报告生成", "PASS" if size else "FAIL",
            f"{size:,} 字符 → evidence/{key}.html" if size else err, f"evidence/{key}.html")

        # 4 GPU 分档
        rank, err = check(lambda: gpu_profile(build_report.gpu_name(cfg))["rank"])
        ok = rank == EXPECT_GPU[key]
        add(key, "GPU分档", "PASS" if ok else "FAIL",
            f"rank={rank} 期望 {EXPECT_GPU[key]}")

        # 5 内存代际
        rt, err = check(lambda: ram_profile(cfg["ram"])["type"])
        ok = rt == EXPECT_RAM[key]
        add(key, "内存代际", "PASS" if ok else "FAIL", f"{rt} 期望 {EXPECT_RAM[key]}")

        # 6 预算方案（5000 与 3000 两档对比，验证数值过滤真实生效）
        def _plan():
            psu = build_report.get_max_psu_watt(per)
            p5 = build_report.gen_upgrade_plan(cfg, PRICES, psu, budget="5000以内", usage="纯游戏", periphs=per)
            p3 = build_report.gen_upgrade_plan(cfg, PRICES, psu, budget="3000以内", usage="纯游戏", periphs=per)
            assert all(x["total"] <= 5000 for x in p5)
            assert all(x["total"] <= 3000 for x in p3)
            reason = build_report.plan_empty_reason(cfg, PRICES, psu, budget="3000以内", periphs=per)
            if not p3:
                assert "预算" in reason or "无强制升级" in reason or "没有需要升级" in reason
            return f"5000内 {len(p5)} 个 / 3000内 {len(p3)} 个"
        txt, err = check(_plan)
        add(key, "预算方案", "PASS" if txt else "FAIL", txt or err)

    # ---------------- 异常数据 ----------------
    anomalies = {
        "cpu_unknown": "CPU 未知",
        "gpu_unknown": "GPU 未知",
        "mb_unknown": "主板未知",
        "psu_unknown": "电源未知",
        "ram_missing": "内存缺失",
        "empty_prices": "价格库为空",
        "offline": "网络不可用（行情为空）",
        "detect_incomplete": "检测数据不完整",
    }
    for kind, label in anomalies.items():
        cfg = support.anomaly_cfg(kind if kind != "psu_unknown" else "mb_unknown")
        per = support.CONFIGS["A"]["periphs"]
        if kind == "psu_unknown":
            per = [p for p in per if "电源" not in p["part"]]
        prices = PRICES
        if kind in ("empty_prices", "offline"):
            prices = {"categories": [], "meta": {}}

        def _run():
            html = build_report.generate_html(cfg, prices, per)
            path = os.path.join(EVIDENCE, f"anomaly_{kind}.html")
            with open(path, "w", encoding="utf-8") as f:
                f.write(html)
            assert "Traceback" not in html
            assert len(html) > 15_000
            if kind == "psu_unknown":
                assert "未填写电源，无法评估" in html
                assert "偏紧，建议换更大电源" not in html
            if kind in ("empty_prices", "offline"):
                assert "行情库为空" in html
            if kind == "detect_incomplete":
                assert "请先运行硬件检测" in html
            if kind == "gpu_unknown":
                assert "型号未收录" in html
            return len(html)
        size, err = check(_run)
        add("异常", label, "PASS" if size else "FAIL",
            f"{size:,} 字符" if size else err, f"evidence/anomaly_{kind}.html")

    # 空行情下的预算价格维度：不属于“失败”，而是无价格可比较 → N/A。
    # 空行情的业务行为已由上一行 PASS 验证；数值预算逻辑由下面的“模拟价格”用例覆盖。
    add("异常", "行情为空·预算价格维度", "N/A",
        "没有任何价格，预算比较不适用；空行情行为已 PASS，预算数值逻辑由模拟价格用例覆盖")

    # 模拟价格（隔离夹具，明确非实时）验证预算边界：3000 内 1 个 / 2000 内 0 个
    def _mock_budget():
        cfg, per = support.CONFIGS["A"]["cfg"], support.CONFIGS["A"]["periphs"]
        prices = support.mock_prices()
        p1 = build_report.gen_upgrade_plan(cfg, prices, 650, budget="3000以内",
                                           usage="游戏", periphs=per)
        p2 = build_report.gen_upgrade_plan(cfg, prices, 650, budget="2000以内",
                                           usage="游戏", periphs=per)
        assert len(p1) == 1 and p1[0]["total"] <= 3000, f"3000 内应为 1 个，实际 {len(p1)}"
        assert len(p2) == 0, f"2000 内应为 0 个，实际 {len(p2)}"
        reason = build_report.plan_empty_reason(cfg, prices, 650, budget="2000以内",
                                                usage="游戏", periphs=per)
        assert "最低可行方案" in reason and "请先运行硬件检测" not in reason, reason
        html = build_report.generate_html(cfg, prices, per, budget="3000以内")
        assert "模拟数据（非实时）" in html, "模拟价格未标注来源"
        assert "ZOL实时" not in html, "模拟价格被标成了实时价"
        return f"模拟价格 3000内={len(p1)} / 2000内={len(p2)}，来源非实时"
    txt, err = check(_mock_budget)
    add("异常", "模拟价格·预算边界", "PASS" if txt else "FAIL", txt or err)

    with open(os.path.join(EVIDENCE, "matrix.json"), "w", encoding="utf-8") as f:
        json.dump(matrix, f, ensure_ascii=False, indent=2)

    for r in matrix["rows"]:
        print(row([r["group"], r["dim"], r["status"], r["detail"]]))
    print("\n汇总：", matrix["totals"])
    return 0 if matrix["totals"]["FAIL"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
