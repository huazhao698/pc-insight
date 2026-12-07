# -*- coding: utf-8 -*-
"""GUI 冒烟：构建窗口、切到硬件数据库页、搜索并读取详情（不进入 mainloop）。"""
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))
import tkinter as tk
import app as appmod

root = tk.Tk()
root.withdraw()
a = appmod.App(root, appmod.load_builtin_data()[0], appmod.load_builtin_data()[1])
root.update_idletasks()
a.show_page("db")
a.db_search_var.set("14600")
a._db_search()
root.update_idletasks()
rows = a.tree_db.get_children()
print("rows:", len(rows), rows[:3])
if rows:
    a.tree_db.selection_set(rows[0])
    root.update()
    print("detail chars:", len(a.txt_db.get("1.0", "end").strip()))
    print("detail head:", a.txt_db.get("1.0", "3.0").strip().replace("\n", " | "))
print("page:", a.current, "nav:", sorted(a.nav.keys()))
root.destroy()
