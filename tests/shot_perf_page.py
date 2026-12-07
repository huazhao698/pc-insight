# -*- coding: utf-8 -*-
"""生成 PC-DEV-004 性能评测页截图（仅测试证据，不写入正式数据）。"""
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))
sys.path.insert(0, BASE)
import tkinter as tk
import app as appmod
from tests import support

root = tk.Tk()
prices, periphs = appmod.load_builtin_data()
a = appmod.App(root, prices, periphs)
for aid in root.tk.splitlist(root.tk.call("after", "info")):
    try:
        root.after_cancel(aid)
    except Exception:
        pass
root.geometry("1200x780+0+0")
a.cfg = support.CONFIGS["H"]["cfg"]
a.periphs = support.CONFIGS["H"]["periphs"]
a.perf_resolution_var.set("2560×1440")
a.perf_usage_var.set("游戏")
a.show_page("perf")
a._update_perf_tab()
root.update()
from PIL import ImageGrab
x, y = root.winfo_rootx(), root.winfo_rooty()
w, h = root.winfo_width(), root.winfo_height()
out = os.path.join(BASE, "tests", "evidence", "pcdev004_perf_page.png")
ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(out)
print(out)
a.perf_canvas.update_idletasks()
a.perf_canvas.yview_moveto(1.0)
root.update()
out2 = os.path.join(BASE, "tests", "evidence", "pcdev004_perf_page_bottom.png")
ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(out2)
print(out2)
print("summary:", a.lbl_perf_summary.cget("text"))
print("complete:", a.lbl_perf_complete.cget("text"))
print("rows:", len(a.tree_perf.get_children()), "scenes:", len(a.tree_perf_scene.get_children()))
root.destroy()

