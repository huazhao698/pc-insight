# -*- coding: utf-8 -*-
"""PCInsight-DEV-270-002：GUI 主路径自动化测试

两条业务主路径，全部用真实 Tk 主窗口 + 真实控件驱动（点按钮、敲文本框、读界面状态）：

  P0-1 硬件检测 → 生成评测报告
       检测结果进状态 → 评分引擎接收 → 报告落盘 → 报告内容与数据一致 → 页面状态正常
       另含：报告生成失败时的用户提示与日志、检测无数据时界面仍可用

  P0-2 外设粘贴导入 → 保存 → 重新读取
       正常导入 / 重复数据 / 空输入 / 非法格式 / 保存失败 + 内存态回滚

打桩口径（重要，别混淆）
  * 界面的：真实 tk.Tk 窗口、真实 App 全部页面、真实 tk.Button.invoke、真实 tk.Text 输入、
    真实 Toplevel 对话框 —— 没有一个是假的;
  * 数据与副作用的：run_detect 返回固定测试硬件数据（不依赖本机）、webbrowser 不开真浏览器、
    messagebox 记录弹框而不弹真人、数据目录与临时目录全部指向 pytest tmp_path。
  即：跑的是真界面，喂的是固定数据，写的是临时目录。
"""
import json
import logging
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import tkinter as tk                    # noqa: E402

import app as A                         # noqa: E402
import build_report as B                # noqa: E402
import periph_parse as PP               # noqa: E402
import support                          # noqa: E402
from gui_harness import Gui, by_text, of_type, toplevel   # noqa: E402

FIX = support.CONFIGS["A"]

PAYLOAD = ("电源 鑫谷 GM850W 850W 金牌全模组 ATX3.1 已装机\n"
           "显示器 雷神 JQ27F210 27寸 2K 210Hz | 办公副屏\n"
           "散热 瓦尔基里 EL125 双塔6热管 260W解热 高157mm 备注:压 14600KF 有余量")

GARBAGE = "今天天气不错\n明天也是"


@pytest.fixture(autouse=True)
def _clean_exc_state():
    A._EXC_RECENT.clear()
    yield
    A._EXC_RECENT.clear()


# ------------------------------------------------------------------ 小工具
def _open_paste(g):
    """点开「批量粘贴导入外设」，返回那个真实 Toplevel"""
    g.app.import_peripherals_by_paste()
    g.root.update()
    win = toplevel(g.root, "批量粘贴导入")
    assert win is not None, "没有弹出批量粘贴导入窗口"
    return win


def _paste(g, win, text):
    txts = of_type(win, tk.Text)
    assert txts, "粘贴框不存在"
    txt = txts[0]
    txt.delete("1.0", "end")
    txt.insert("1.0", text)
    g.root.update()


def _parse(g, win):
    btn = by_text(win, "识别预览", tk.Button)
    assert btn is not None, "找不到「识别预览」按钮"
    btn.invoke()
    g.root.update()


def _errors(g):
    return [r for r in g.mem.records if r.levelno >= logging.ERROR]


def _snapshot(path):
    """只快照「应用自己的数据」，跳过浏览器 profile 与登录快照。

    `browser\\站点` 与 `sessions\\` 归真实登录窗口所有：用户把登录窗口开着跑
    测试时，Edge 会一直在里面写 Cache / Extension State，mtime 必然变——那是
    产品正常行为，不是测试污染。测试代码本身从不碰这两个目录。
    """
    skip = {"browser", "sessions"}
    out = {}
    for base, dirs, files in os.walk(path):
        rel = os.path.relpath(base, path)
        top = rel.split(os.sep)[0]
        if top in skip:
            dirs[:] = []
            continue
        for fn in files:
            fp = os.path.join(base, fn)
            try:
                st = os.stat(fp)
                out[os.path.relpath(fp, path)] = (st.st_size, int(st.st_mtime))
            except OSError:
                out[os.path.relpath(fp, path)] = None
    return out


# ================================================================== P0-1
def test_p0_1_detect_then_report_matches_data(tmp_path):
    """一键检测 → 报告：数据进状态、评分引擎吃到、报告内容与数据一致、页面状态正常"""
    periphs = [dict(p) for p in FIX["periphs"]]
    with Gui(tmp_path, cfg=FIX["cfg"], periphs=periphs) as g:
        ap = g.app
        assert ap.cfg is None, "测试应当从「未检测」起步"
        assert g.detect_calls == []

        ap.btn_detect.invoke()                      # 真实按钮点击
        assert g.pump(lambda: ap.last_report, 60), "报告没有在预期时间内生成"

        # 1) 检测结果进入应用状态（原样，不是改写后的）
        assert g.detect_calls == [1], "检测入口应当被调用一次"
        assert ap.cfg == FIX["cfg"]

        # 2) 评分引擎收到的是这份结果
        rows = B.evaluate(ap.cfg, ap.periphs)
        assert rows, "评分引擎没有产出任何行"
        assert ap._rows_n == len(rows)

        # 3) 报告确实落在本轮临时目录里
        path = ap.last_report
        assert path and os.path.exists(path)
        assert os.path.abspath(path).startswith(os.path.abspath(g.temp_dir))
        html = open(path, "r", encoding="utf-8").read()
        assert html.rstrip().endswith("</html>")
        assert len(html) > 20000, "报告过小，疑似生成不完整"

        # 4) 报告内容与检测数据一致
        for token in ("i5-12400F", "RTX 3060", "PRIME B660M-K D4", "SN570"):
            assert token in html, "报告里缺固定测试数据的 %s" % token
        score = {r[0]: r[2] for r in rows}
        assert ("%.1f" % score["CPU"]) in html
        assert ("%.1f" % score["显卡"]) in html
        assert ("%.1f" % score["内存"]) in html

        # 5) 页面状态正常
        assert "报告已生成" in g.status()
        assert str(ap.btn_detect["state"]) == "normal"
        assert str(ap.btn_open["state"]) == "normal"
        assert str(ap.btn_save["state"]) == "normal"
        assert ap.progress.winfo_manager() == "", "进度条应当收起"

        # 6) 浏览器只被要求打开这一份本地报告
        assert len(g.browser.opened) == 1
        assert g.browser.opened[0].startswith("file:///")
        assert os.path.basename(path) in g.browser.opened[0]
        assert g.box.calls == [], "正常流程不该弹任何提示框"

        # 7) 没有未处理异常
        assert A._EXC_RECENT == {}, "流程里出现了未处理异常：%r" % (A._EXC_RECENT,)
        assert _errors(g) == [], "日志里出现了 ERROR：%s" % [r.getMessage() for r in _errors(g)]

        # 8) 全程没碰真实用户目录
        assert g.real_user_data_untouched()
        assert ap.last_report.startswith(g.temp_dir)


def test_p0_1_report_failure_prompts_user_and_logs(tmp_path):
    """报告生成失败：用户看到明确提示，日志有堆栈，界面回到可重试状态"""
    with Gui(tmp_path, cfg=FIX["cfg"], periphs=[]) as g:
        ap = g.app

        def boom(*a, **kw):
            raise OSError("模拟：磁盘空间不足")

        g._patch(A, "generate_and_open", boom)
        ap.btn_detect.invoke()
        assert g.pump(lambda: "报告生成失败" in g.status(), 60)

        # 用户提示
        assert g.box.calls, "失败后必须有提示框"
        kind, title, msg = g.box.last()
        assert kind == "error" and title == "报告生成失败"
        assert "磁盘空间不足" in msg

        # 日志（类型 + 消息 + 堆栈）
        text = g.log_text()
        assert "报告生成失败" in text
        assert "OSError" in text and "磁盘空间不足" in text
        assert "Traceback" in text

        # 界面可重试
        assert ap.last_report is None
        assert str(ap.btn_detect["state"]) == "normal"
        assert ap.btn_detect["text"] == "一键检测并生成报告"
        assert ap.progress.winfo_manager() == ""
        assert A._EXC_RECENT == {}, "失败应走显式错误分支，而不是漏成未处理异常"


def test_p0_1_no_detection_data_keeps_ui_usable(tmp_path):
    """检测没拿到数据：不生成报告、不崩，界面提示并允许重试"""
    with Gui(tmp_path, cfg=None, periphs=[]) as g:
        ap = g.app
        ap.btn_detect.invoke()
        assert g.pump(lambda: "检测未返回" in g.status(), 40)
        assert ap.cfg is None
        assert ap.last_report is None
        assert "检测未返回数据" in ap.hw_empty.cget("text")
        assert str(ap.btn_detect["state"]) == "normal"
        assert A._EXC_RECENT == {}


# ================================================================== P0-2
def test_p0_2_paste_import_save_reload_roundtrip(tmp_path):
    """正常导入：3 条 → 预览 → 添加 → 落盘 → 重新读取与内存完全一致"""
    with Gui(tmp_path, cfg=None, periphs=[]) as g:
        ap = g.app
        assert not os.path.exists(g.periph_path), "起始状态不该有外设文件"

        win = _open_paste(g)
        _paste(g, win, PAYLOAD)
        _parse(g, win)

        # 预览：3 行、每行一个勾选框，按钮上写明待加 3 项
        assert len(of_type(win, tk.Checkbutton)) == 3
        assert by_text(win, "添加选中项（3）", tk.Button) is not None
        assert by_text(win, "识别到 3 项", tk.Label) is not None

        by_text(win, "添加选中项", tk.Button).invoke()
        g.root.update()

        # 用户看到「已导入」并带路径
        assert g.box.last()[0] == "info"
        assert g.box.last()[1] == "已导入"
        assert "新增 3 项" in g.box.last()[2]
        assert g.periph_path in g.box.last()[2]

        # 内存态：型号 / 类型 / 规格 / 状态
        assert len(ap.periphs) == 3
        psu, monitor, cooler = ap.periphs
        assert psu["part"] == "电源(已装机)"          # 类型 + 状态
        assert psu["model"] == "鑫谷 GM850W"
        assert "850W" in psu["spec"] and "金牌" in psu["spec"]
        assert psu["score"] == 9.5
        assert monitor["part"] == "显示器"
        assert monitor["note"] == "办公副屏"
        assert cooler["part"] == "散热"
        assert "EL125" in cooler["model"]

        # 磁盘态
        assert os.path.exists(g.periph_path)
        with open(g.periph_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        assert raw["peripherals"] == ap.periphs
        assert raw["meta"]["user_edited"]

        # 界面表同步
        assert len(ap.tree_pe.get_children()) == 3

        # 重新读取：与保存前逐字段一致
        reloaded = A.load_peripheral_doc()
        assert reloaded == ap.periphs

        # 对话框已关闭，且没有留任何错误
        assert not win.winfo_exists()
        assert _errors(g) == []


def test_p0_2_paste_duplicate_is_skipped(tmp_path):
    """重复数据：默认不勾、按钮显示 0 项；只有新增项才写入"""
    seed = PP.parse_text("电源 鑫谷 GM850W 850W 金牌全模组 ATX3.1 已装机")[0][0]
    with Gui(tmp_path, cfg=None, periphs=[dict(seed)]) as g:
        ap = g.app
        win = _open_paste(g)
        _paste(g, win, "电源 鑫谷 GM850W 850W 金牌全模组 ATX3.1 已装机")
        _parse(g, win)

        assert by_text(win, "添加选中项（0）", tk.Button) is not None
        assert by_text(win, "已存在", tk.Label) is not None, "重复行应标注（已存在）"
        by_text(win, "添加选中项", tk.Button).invoke()
        g.root.update()

        assert g.box.last()[1] == "未添加"
        assert len(ap.periphs) == 1
        assert not os.path.exists(g.periph_path), "没有新增就不该写盘"

        # 返回修改，粘一条重复 + 一条新：只写新增的那条
        by_text(win, "返回修改", tk.Button).invoke()
        g.root.update()
        _paste(g, win, "电源 鑫谷 GM850W 850W 金牌全模组 ATX3.1 已装机\n"
                       "显示器 雷神 JQ27F210 27寸 2K 210Hz")
        _parse(g, win)
        assert by_text(win, "添加选中项（1）", tk.Button) is not None
        by_text(win, "添加选中项", tk.Button).invoke()
        g.root.update()

        assert g.box.last()[1] == "已导入"
        assert len(ap.periphs) == 2
        assert [p["part"] for p in ap.periphs] == ["电源(已装机)", "显示器"]
        assert A.load_peripheral_doc() == ap.periphs


def test_p0_2_paste_empty_and_invalid_input(tmp_path):
    """空输入与非法格式：只提示、不建预览、不写盘、不改内存态"""
    with Gui(tmp_path, cfg=None, periphs=[]) as g:
        ap = g.app
        win = _open_paste(g)

        _paste(g, win, "  \n\n")
        _parse(g, win)
        assert g.box.last()[0] == "warning"
        assert g.box.last()[1] == "没识别出外设"
        assert by_text(win, "添加选中项", tk.Button) is None, "空输入不该出现预览"
        assert ap.periphs == [] and not os.path.exists(g.periph_path)

        _paste(g, win, GARBAGE)
        _parse(g, win)
        assert g.box.last()[0] == "warning"
        assert by_text(win, "添加选中项", tk.Button) is None
        assert ap.periphs == [] and not os.path.exists(g.periph_path)
        assert len([c for c in g.box.calls if c[0] == "warning"]) == 2


def test_p0_2_paste_save_failure_rolls_back_memory(tmp_path):
    """保存失败：内存态回滚到导入前，界面/磁盘都不留半截数据"""
    with Gui(tmp_path, cfg=None, periphs=[]) as g:
        ap = g.app

        def boom(_periphs):
            raise PermissionError("模拟：目标目录只读")

        real_save = A.save_peripheral_doc
        g._patch(A, "save_peripheral_doc", boom)

        win = _open_paste(g)
        _paste(g, win, PAYLOAD)
        _parse(g, win)
        assert by_text(win, "添加选中项（3）", tk.Button) is not None

        by_text(win, "添加选中项", tk.Button).invoke()
        g.root.update()

        # 用户看到失败提示，并知道已撤销
        assert g.box.last()[0] == "error"
        assert g.box.last()[1] == "保存失败"
        assert "已撤销" in g.box.last()[2]

        # 内存态回滚，和磁盘（空）保持一致
        assert ap.periphs == [], "保存失败后内存里不该留下这 3 项"
        assert not os.path.exists(g.periph_path)

        # 界面表也回到空表占位行
        kids = ap.tree_pe.get_children()
        assert len(kids) == 1
        assert ap.tree_pe.item(kids[0], "values")[0] == "—"

        # 对话框不关，用户可以重试；日志留痕（含堆栈）
        assert win.winfo_exists()
        text = g.log_text()
        assert "已回滚" in text and "PermissionError" in text

        # 重试成功路径仍然可用
        g._patch(A, "save_peripheral_doc", real_save)
        by_text(win, "添加选中项", tk.Button).invoke()
        g.root.update()
        assert len(ap.periphs) == 3
        assert os.path.exists(g.periph_path)


# ================================================================== 隔离
def test_isolation_real_user_data_untouched(tmp_path):
    """隔离证据：所有写路径都指向 tmp；真实 %APPDATA%\\pc_config_helper 前后逐文件不变"""
    real = os.path.join(os.environ.get("APPDATA", ""), "pc_config_helper")
    before = _snapshot(real) if os.path.isdir(real) else None
    tmp_abs = os.path.abspath(str(tmp_path))

    with Gui(tmp_path, cfg=FIX["cfg"], periphs=[]) as g:
        assert os.path.abspath(A.APP_DATA_DIR) == os.path.join(tmp_abs, "appdata")
        assert os.path.abspath(A.USER_PERIPH_PATH).startswith(tmp_abs)
        assert os.path.abspath(A.LAST_RESULT_PATH).startswith(tmp_abs)
        assert os.path.abspath(A.LIVE_CACHE).startswith(tmp_abs)
        assert A.tempfile.gettempdir() == os.path.join(tmp_abs, "tmp")
        assert g.app._settings_file().startswith(tmp_abs)
        assert g.app._hwdb_path().startswith(tmp_abs)
        # 真跑一遍两条路径，确保写入发生在沙箱里
        g.app.btn_detect.invoke()
        assert g.pump(lambda: g.app.last_report, 60)
        assert g.app.last_report.startswith(os.path.join(tmp_abs, "tmp"))

    after = _snapshot(real) if os.path.isdir(real) else None
    assert before == after, "真实用户数据目录被改动了"