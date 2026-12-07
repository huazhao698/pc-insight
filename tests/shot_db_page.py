# -*- coding: utf-8 -*-
"""生成 PC-DEV-003 硬件数据库页截图（仅测试证据，不写入正式数据）。"""
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))
import tkinter as tk
import app as appmod

root = tk.Tk()
a = appmod.App(root, appmod.load_builtin_data()[0], appmod.load_builtin_data()[1])
for aid in root.tk.splitlist(root.tk.call("after", "info")):
    try:
        root.after_cancel(aid)
    except Exception:
        pass
root.geometry("1280x820+40+40")
a.show_page("db")
a.db_search_var.set("14600")
a._db_search()
root.update()
rows = a.tree_db.get_children()
if rows:
    a.tree_db.selection_set(rows[0])
root.update()
try:
    from PIL import ImageGrab
    out = os.path.join(BASE, "tests", "evidence", "pcdev003_db_page.png")
    x, y = root.winfo_rootx(), root.winfo_rooty()
    w, h = root.winfo_width(), root.winfo_height()
    ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(out)
    print(out)
except Exception as e:
    print("screenshot failed:", e)
root.destroy()
