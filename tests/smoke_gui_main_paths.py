# -*- coding: utf-8 -*-
"""手工冒烟：可见的真实 Tk 主窗口，把两条业务主路径完整走一遍（DEV-270-002）

和 pytest 用例的区别：
  * 窗口是**可见**的（不 withdraw），你能亲眼看到页面在动、对话框弹出；
  * 每一步都打印可核对的证据（窗口尺寸、报告路径与大小、外设文件内容、状态栏文案）；
  * 会顺手截一张窗口截图，放到 %TEMP%\\pcinsight_gui_smoke\\ 下便于人工核对。

数据隔离与 pytest 用例一致：所有写入都落在本次临时目录，跑完即删除，
不碰 %APPDATA%\\pc_config_helper，不联网，不开真浏览器。

跑法：python tests/smoke_gui_main_paths.py
成功判据（脚本自己打印 OK/FAIL）：两条路径全部检查项为 True。
"""
import os
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import tkinter as tk                       # noqa: E402

import app as A                            # noqa: E402
import build_report as B                   # noqa: E402
import support                             # noqa: E402
from gui_harness import Gui, by_text, of_type, toplevel    # noqa: E402

FIX = support.CONFIGS["A"]
PAYLOAD = ("电源 鑫谷 GM850W 850W 金牌全模组 ATX3.1 已装机\n"
           "显示器 雷神 JQ27F210 27寸 2K 210Hz | 办公副屏\n"
           "散热 瓦尔基里 EL125 双塔6热管 260W解热 高157mm 备注:压 14600KF 有余量")


def shot(root, path):
    """截当前窗口（可见窗口才有意义）；失败返回 None，不影响结论。

    Tk 报的是逻辑坐标，屏幕截图是物理像素，系统缩放比例各处不一致；
    先整屏截图，再用「截图宽 / Tk 屏宽」算出真实缩放比，按比例裁窗口区域。
    """
    try:
        from PIL import ImageGrab
        root.update()
        full = ImageGrab.grab()
        k = full.width / float(root.winfo_screenwidth())
        x, y = root.winfo_rootx(), root.winfo_rooty()
        w, h = root.winfo_width(), root.winfo_height()
        box = (int(x * k), int(y * k), int((x + w) * k), int((y + h) * k))
        full.crop(box).save(path)
        print("  截图: %s（缩放比 %.3f, 区域 %s）" % (path, k, box))
        return path
    except Exception as exc:
        print("  截图失败（不影响结论）：", exc)
        return None


def main():
    tmp = tempfile.mkdtemp(prefix="pcinsight_gui_smoke_")
    shot_dir = os.path.join(tempfile.gettempdir(), "pcinsight_gui_smoke")
    os.makedirs(shot_dir, exist_ok=True)
    real = os.path.join(os.environ.get("APPDATA", ""), "pc_config_helper")
    real_before = sorted(os.listdir(real)) if os.path.isdir(real) else []
    checks = {}
    print("沙箱目录:", tmp)
    print("真实用户目录（不写）:", real)

    try:
        with Gui(tmp, cfg=FIX["cfg"], periphs=[dict(p) for p in FIX["periphs"]], show=True) as g:
            ap = g.app
            g.root.deiconify()
            g.root.geometry("+0+0")      # 挪到左上角，保证截图能装下整个窗口
            g.root.lift()
            g.root.update()
            time.sleep(0.2)
            g.root.update()
            print("\n[窗口] 尺寸 %dx%d  已映射=%s  页面数=%d" %
                  (g.root.winfo_width(), g.root.winfo_height(),
                   bool(g.root.winfo_ismapped()), len(ap.pages)))
            checks["窗口可见"] = bool(g.root.winfo_ismapped()) and g.root.winfo_width() > 900
            checks["八个页面都建好"] = len(ap.pages) == 8

            # ---------------- P0-1 检测 → 报告
            print("\n[P0-1] 点「一键检测并生成报告」…")
            ap.btn_detect.invoke()
            got = g.pump(lambda: ap.last_report, 90)
            checks["报告生成"] = bool(got and ap.last_report and os.path.exists(ap.last_report))
            print("  状态栏:", g.status())
            print("  检测数据进入状态:", bool(ap.cfg), "CPU =", (ap.cfg or {}).get("cpu", {}).get("name"))
            if checks["报告生成"]:
                size = os.path.getsize(ap.last_report)
                html = open(ap.last_report, "r", encoding="utf-8").read()
                rows = {r[0]: r[2] for r in B.evaluate(ap.cfg, ap.periphs)}
                print("  报告:", ap.last_report)
                print("  大小: %.1f KB" % (size / 1024.0))
                print("  含 i5-12400F:", "i5-12400F" in html,
                      "| 含 RTX 3060:", "RTX 3060" in html,
                      "| CPU 评分 %.1f 在报告中:" % rows["CPU"], ("%.1f" % rows["CPU"]) in html)
                checks["报告大小正常"] = size > 20000
                checks["报告含检测数据"] = ("i5-12400F" in html and "RTX 3060" in html)
                checks["报告评分一致"] = ("%.1f" % rows["CPU"]) in html
            checks["检测后按钮回到可点"] = str(ap.btn_detect["state"]) == "normal"
            checks["进度条已收起"] = ap.progress.winfo_manager() == ""
            checks["浏览器只开一次"] = len(g.browser.opened) == 1
            shot(g.root, os.path.join(shot_dir, "p0_1_report.png"))

            # ---------------- P0-2 粘贴导入 → 保存 → 重读
            print("\n[P0-2] 打开「批量粘贴导入外设」…")
            n0 = len(ap.periphs)
            print("  导入前外设条数:", n0)
            ap.import_peripherals_by_paste()
            g.root.update()
            win = toplevel(g.root, "批量粘贴导入")
            checks["导入对话框弹出"] = win is not None
            if win:
                win.lift()
                win.update()
                txt = of_type(win, tk.Text)[0]
                txt.delete("1.0", "end")
                txt.insert("1.0", PAYLOAD)
                win.update()
                by_text(win, "识别预览", tk.Button).invoke()
                win.update()
                rows_n = len(of_type(win, tk.Checkbutton))
                add_btn = by_text(win, "添加选中项", tk.Button)
                print("  预览行数:", rows_n, "| 按钮文案:", add_btn.cget("text") if add_btn else None)
                checks["预览识别 3 条"] = rows_n == 3
                shot(win, os.path.join(shot_dir, "p0_2_preview.png"))
                by_text(win, "添加选中项", tk.Button).invoke()
                g.root.update()
                print("  提示框:", g.box.last()[1] if g.box.calls else None)
                print("  外设文件:", g.periph_path, "存在:", os.path.exists(g.periph_path))
                reloaded = A.load_peripheral_doc()
                print("  重读条数:", len(reloaded), "| 与内存一致:", reloaded == ap.periphs)
                for p in reloaded:
                    print("    -", p.get("part"), "/", p.get("model"), "/", p.get("spec"))
                checks["保存成功提示"] = bool(g.box.calls and g.box.last()[1] == "已导入")
                checks["外设文件落盘"] = os.path.exists(g.periph_path)
                checks["重读与内存一致"] = (reloaded == ap.periphs and len(reloaded) == n0 + 3)
                checks["外设表已刷新"] = len(ap.tree_pe.get_children()) == n0 + 3

            checks["无未处理异常"] = A._EXC_RECENT == {}
            shot(g.root, os.path.join(shot_dir, "main_window.png"))
            print("\n[隔离] 写入均发生在沙箱:", g.real_user_data_untouched())
            checks["真实用户目录未被指向"] = g.real_user_data_untouched()
    finally:
        real_after = sorted(os.listdir(real)) if os.path.isdir(real) else []
        print("\n[隔离] 真实用户目录文件清单前后一致:", real_before == real_after)
        checks["真实用户目录未变"] = real_before == real_after
        shutil.rmtree(tmp, ignore_errors=True)
        print("[清理] 沙箱已删除:", not os.path.exists(tmp))
        checks["沙箱已清理"] = not os.path.exists(tmp)
        print("[截图] 目录:", shot_dir)

    print("\n---- 逐项结果 ----")
    for k, v in checks.items():
        print("  %-22s %s" % (k, "PASS" if v else "FAIL"))
    ok = all(checks.values())
    print("结果:", "OK" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())