# -*- coding: utf-8 -*-
"""硬件天梯页（并入电脑配置评测与升级助手）

一块页面把天梯图的四件事装进来：
  1. 六类榜单（处理器 / 显卡 / 主板 / 内存 / 电源 / 散热器）+ 搜索 + 品牌筛选 + 排序
  2. 联动对比：同类别最多 4 款并排看参数差异
  3. 我的收藏：收藏清单持久化到用户目录，可按收藏筛选榜单
  4. 价格快照与提醒：详情里给快照价 / 采集日 / 是否较旧 / 走势，本机记录历史快照；
     收藏或任意型号可设目标价，后台定时比对，跌破目标价弹提示并记日志
"""
import json
import os
import sys
import threading
import tkinter as tk
from tkinter import ttk, simpledialog, messagebox
import tkinter.font as tkfont

from . import data as tier_data
from . import store as tier_store

try:
    import page_actions
except Exception:      # 单独跑本模块时没有页面纯逻辑层，导出/复制按钮降级
    page_actions = None

try:
    import price_hist
except Exception:  # 打包环境缺模块时降级为「未接入采集」
    price_hist = None
try:
    import price_live
except Exception:
    price_live = None

try:
    from core.contract import get_logger
except Exception:      # 单独跑本模块时也能拿到一个可用日志器
    import logging
    def get_logger():
        return logging.getLogger("pc_config_helper")

LOG = get_logger()

DEFAULTS = {
    "FONT": "Microsoft YaHei UI", "C_BG": "#191a1d", "C_PANEL": "#1f2024",
    "C_CARD": "#25262b", "C_CARD2": "#2c2d33", "C_BORDER": "#3a3b42",
    "C_TEXT": "#ece9ee", "C_MUTED": "#aeaeb6", "C_ACCENT": "#93a6f2",
    "C_ACCENT2": "#f0bf86", "C_GREEN": "#7fd6b8", "C_RED": "#ec8b8b",
    "C_ROW_ALT": "#282930", "C_ACCENT_HOV": "#a7b6f6", "C_ON_ACCENT": "#1b1d28",
    "C_DETAIL_KEY": "#9a99a3", "C_TEXT_SOFT": "#d1cfd8", "C_CAT_ROW": "#2e2f36",
}


def _short_name(name):
    """对比表头用的短型号：去掉厂商标识前缀，避免列头被省略号截断"""
    s = name or ""
    for p in ("GeForce ", "NVIDIA ", "AMD ", "Intel ", "Core ", "Radeon "):
        if s.startswith(p):
            s = s[len(p):]
    return s


class TierPage(object):
    def __init__(self, parent, app):
        self.app = app
        mod = sys.modules.get(type(app).__module__)
        for k, v in DEFAULTS.items():
            setattr(self, k, getattr(mod, k, v) if mod else v)
        self.mk_button = getattr(mod, "mk_button", None) if mod else None
        self.slim_scroll = getattr(mod, "slim_scroll", None) if mod else None
        self._fnt = getattr(mod, "fnt", None) if mod else None

        rp = getattr(mod, "resource_path", None) if mod else None
        if rp:
            base = rp("")
        else:
            base = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.data = tier_data.TierData(base)
        app_dir = (getattr(mod, "APP_DATA_DIR", "") if mod else "") or \
            os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "pc_config_helper")
        self.store = tier_store.TierStore(app_dir)
        self.cat = "cpu"
        self._alert_job = None
        self._rows_cache = []
        self._urls = None          # 型号 -> ZOL 详情页（可自动采集范围）
        self._aggs = {}            # 型号 -> 本机采集历史聚合
        self._collecting = False
        self._collect_msg = ""

        self.frame = self._build(parent)
        # 后台自动补价：界面稳定 25 秒后再静默采 3 个「最久没采」的型号，
        # 全程无窗口、无按钮阻塞；用户手动点「抓最新价」会接管这一轮
        try:
            self.app.root.after(25000, self._auto_collect_once)
        except Exception:
            LOG.debug("后台自动补价定时器注册失败（不影响手动采集）", exc_info=True)

    def _auto_collect_once(self):
        if self._collecting:
            return
        try:
            self._load_price_side()
            if not self._urls:
                return
            names = price_hist.pick_least_recent(list(self._urls.keys()), 3)
            if not names:
                return
            self._collect_batch(names, quiet=True)
        except Exception:
            # 自动补价是静默的，失败更要知道：否则用户只会觉得「价格一直不更新」
            LOG.warning("后台自动补价启动失败（不影响手动采集）", exc_info=True)

    # ---------------- 小工具 ----------------
    def btn(self, parent, text, cmd, kind="ghost"):
        if self.mk_button:
            return self.mk_button(parent, text, cmd, kind=kind)
        return tk.Button(parent, text=text, command=cmd)

    def card(self, parent):
        f = tk.Frame(parent, bg=self.C_CARD, highlightbackground=self.C_BORDER,
                     highlightthickness=1)
        return f

    def _ph_enter(self, ent):
        """占位提示：获得焦点即清空并转为正文颜色"""
        ent.configure(fg=self.C_TEXT)
        if self.kw_var.get() == self.PH:
            self.kw_var.set("")

    def _ph_leave(self, ent):
        if not self.kw_var.get().strip():
            self.kw_var.set(self.PH)
            ent.configure(fg=self.C_MUTED)

    def _kw(self):
        v = self.kw_var.get().strip()
        return "" if v == self.PH else v

    def scroll(self, parent, orient, command):
        """细滚动条：优先用主程序的 ttk 样式版，退化时用 tk.Scrollbar"""
        if getattr(self, "slim_scroll", None):
            return self.slim_scroll(parent, orient, command)
        return tk.Scrollbar(parent, orient=orient, command=command)

    def fnt(self, size, style=None):
        """字体描述：优先用主程序的 fnt()，与主界面共用同一套字号倍率"""
        fn = getattr(self, "_fnt", None)
        if fn:
            return fn(size, style) if style else fn(size)
        return (self.FONT, size, style) if style else (self.FONT, size)

    def apply_palette(self):
        """主题切换后把新的颜色取值同步到实例属性：后续新建的控件才拿得到新主题颜色"""
        mod = sys.modules.get(type(self.app).__module__)
        if not mod:
            return
        for k in DEFAULTS:
            v = getattr(mod, k, None)
            if isinstance(v, str):
                setattr(self, k, v)

    def _tree(self, parent, cols, height=6, selectmode="browse"):
        t = ttk.Treeview(parent, columns=[c[0] for c in cols], show="headings",
                         height=height, style="Treeview", selectmode=selectmode)
        for key, label, width, anchor in cols:
            t.heading(key, text=label)
            t.column(key, width=width, anchor=anchor, stretch=False)
        t.tag_configure("z0", background=self.C_CARD)
        t.tag_configure("z1", background=self.C_ROW_ALT)
        t.tag_configure("fav", foreground=self.C_ACCENT2)
        return t

    # ---------------- 布局 ----------------
    def _build(self, parent):
        page, acts = self.app._page_shell(
            "tier", "硬件天梯",
            "六类榜单 · 搜索 / 联动对比 / 我的收藏 / 价格快照与提醒；定位分为档位估算，价格是采集快照")
        self.page = page

        self.cat_var = tk.StringVar(value="处理器")
        cb_cat = ttk.Combobox(acts, textvariable=self.cat_var, width=10, state="readonly",
                              values=[tier_data.CAT_LABEL[c] for c in tier_data.CATS])
        cb_cat.pack(side="left", padx=(0, 8))
        cb_cat.bind("<<ComboboxSelected>>", lambda e: self._on_cat_change())

        self.order_var = tk.StringVar(value="按名次")
        cb_order = ttk.Combobox(acts, textvariable=self.order_var, width=9, state="readonly",
                                values=["按名次", "按定位分", "按价格"])
        cb_order.pack(side="left", padx=(0, 8))
        cb_order.bind("<<ComboboxSelected>>", lambda e: self.refresh())

        self.only_fav_var = tk.BooleanVar(value=False)
        tk.Checkbutton(acts, text="只看收藏", variable=self.only_fav_var,
                       command=self.refresh, bg=self.C_BG, fg=self.C_TEXT,
                       selectcolor=self.C_CARD2, activebackground=self.C_BG,
                       activeforeground=self.C_TEXT, font=self.fnt(10),
                       bd=0, highlightthickness=0).pack(side="left", padx=(0, 10))

        self.btn(acts, "刷新列表", self.refresh, kind="soft").pack(side="left", padx=(0, 8))
        self.btn_collect = self.btn(acts, "抓最新价", self._collect_prices, kind="soft")
        self.btn_collect.pack(side="left", padx=(0, 8))
        self.btn(acts, "导出榜单", self.export_csv, kind="ghost").pack(side="left", padx=(0, 8))
        self.btn(acts, "复制型号", self.copy_model, kind="ghost").pack(side="left")

        # 搜索条
        bar = tk.Frame(page, bg=self.C_BG)
        bar.pack(fill="x", padx=28, pady=(0, 10))
        self.PH = "搜索型号：如 4060、12400F、B760M、DDR5 6000"
        self.kw_var = tk.StringVar(value=self.PH)
        ent = tk.Entry(bar, textvariable=self.kw_var, bg=self.C_CARD2, fg=self.C_MUTED,
                       insertbackground=self.C_TEXT, relief="flat", font=self.fnt(11))
        ent.pack(side="left", fill="x", expand=True, ipady=7, padx=(0, 8))
        ent.bind("<Return>", lambda e: self.refresh())
        ent.bind("<FocusIn>", lambda e: self._ph_enter(ent))
        ent.bind("<FocusOut>", lambda e: self._ph_leave(ent))
        ent.bind("<Button-1>", lambda e: self._ph_enter(ent), add="+")
        self.brand_var = tk.StringVar(value="全部品牌")
        self.cb_brand = ttk.Combobox(bar, textvariable=self.brand_var, width=16, state="readonly")
        self.cb_brand.pack(side="left", padx=(0, 8))
        self.cb_brand.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        self.btn(bar, "搜索", self.refresh, kind="primary").pack(side="left")

        self.lbl_status = tk.Label(page, text="", bg=self.C_BG, fg=self.C_MUTED,
                                   font=self.fnt(10), anchor="w")
        self.lbl_status.pack(fill="x", padx=28, pady=(0, 8))

        # 主体
        body = tk.Frame(page, bg=self.C_BG)
        body.pack(fill="both", expand=True, padx=28, pady=(0, 20))
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=5)
        body.grid_columnconfigure(1, weight=0, minsize=300)

        left = self.card(body)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        head = tk.Frame(left, bg=self.C_CARD)
        head.pack(fill="x", padx=12, pady=(10, 4))
        self.lbl_list_title = tk.Label(head, text="处理器榜单", bg=self.C_CARD, fg=self.C_TEXT,
                                       font=self.fnt(11, "bold"))
        self.lbl_list_title.pack(side="left")
        self.btn(head, "收藏 ★", self._toggle_fav, kind="ghost").pack(side="right")
        self.btn(head, "加入对比", self._add_compare, kind="ghost").pack(side="right", padx=(0, 6))

        self.tree = self._tree(left, [], height=14)
        sb = self.scroll(left, "vertical", self.tree.yview)
        sby = self.scroll(left, "horizontal", self.tree.xview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y", pady=(0, 12), padx=(0, 6))
        sby.pack(side="bottom", fill="x", padx=(12, 6), pady=(0, 6))
        self.tree.pack(fill="both", expand=True, padx=(12, 0), pady=(4, 6))

        def _xscroll(first, last):
            """只有列宽真的超出时才显示横向滚动条，避免空条成为视觉噪音"""
            if float(first) <= 0.0 and float(last) >= 1.0:
                if sby.winfo_ismapped():
                    sby.pack_forget()
            elif not sby.winfo_ismapped():
                sby.pack(side="bottom", fill="x", padx=(12, 6), pady=(0, 6),
                          before=self.tree)
        self.tree.configure(xscrollcommand=_xscroll)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._show_selected())
        # 双击行直接跳行情页比价：榜单看到价格想核对现价，不必自己回去改关键字
        self.tree.bind("<Double-1>", self._open_in_prices)
        self.tree.bind("<Configure>", lambda e: self._autosize_name(), add="+")

        right = tk.Frame(body, bg=self.C_BG, width=300, height=200)
        right.pack_propagate(False)
        right.grid(row=0, column=1, sticky="nsew")
        self.nb = ttk.Notebook(right)
        self.nb.pack(fill="both", expand=True)
        self._build_detail_tab()
        self._build_compare_tab()
        self._build_fav_tab()

        self._on_cat_change(first=True)
        self._schedule_alert_check()
        if self.data.load_errors:
            self.app.toast("天梯数据有文件未读到：" + self.data.load_errors[0], "warn", 5000)
        return page

    def _build_detail_tab(self):
        tab = tk.Frame(self.nb, bg=self.C_CARD)
        self.nb.add(tab, text="详情")
        self.txt_detail = tk.Text(tab, bg=self.C_CARD, fg=self.C_TEXT, relief="flat",
                                  font=self.fnt(10), wrap="char", width=1,
                                  padx=16, pady=12, spacing1=5, spacing3=5,
                                  insertwidth=0, cursor="arrow")
        sbd = self.scroll(tab, "vertical", self.txt_detail.yview)
        self.txt_detail.configure(yscrollcommand=sbd.set)
        sbd.pack(side="right", fill="y")
        self.txt_detail.pack(fill="both", expand=True)
        self.txt_detail.tag_configure("h", foreground=self.C_ACCENT,
                                      font=self.fnt(10, "bold"), spacing1=10, spacing3=2)
        self.txt_detail.tag_configure("k", foreground=self.C_DETAIL_KEY, font=self.fnt(10))
        self.txt_detail.tag_configure("v", foreground=self.C_TEXT, font=self.fnt(10))
        self.txt_detail.tag_configure("warn", foreground=self.C_ACCENT2, font=self.fnt(10))
        self.txt_detail.configure(state="disabled")
        self._fill_detail("— 使用说明 —\n"
                          "从左栏榜单点选一个型号，这里依次显示：\n"
                          "参数（厂商公开规格）\n"
                          "价格快照（采集日期与近期走势）\n"
                          "公开基准成绩（映射得到才显示，不推测）\n\n"
                          "切换上方分类可查看处理器 / 显卡 / 主板 / 内存 / 电源 / 散热器六类榜单。")

    def _fill_detail(self, txt):
        """按行上色：小节标题加粗高亮，字段名与取值分色，长句走正文样式"""
        w = self.txt_detail
        w.configure(state="normal")
        w.delete("1.0", "end")
        for line in txt.split("\n"):
            s = line.strip()
            if s.startswith("—") and s.endswith("—") and len(s) < 60:
                w.insert("end", s + "\n", ("h",))
                continue
            if "：" in s:
                k, v = s.split("：", 1)
                if 0 < len(k.strip()) <= 8:
                    w.insert("end", "  " + k.strip() + "：", ("k",))
                    tag = ("warn",) if ("较旧" in v or "无快照" in v) else ("v",)
                    w.insert("end", v.strip() + "\n", tag)
                    continue
            w.insert("end", line + "\n", ("v",))
        w.configure(state="disabled")

    def _build_compare_tab(self):
        tab = tk.Frame(self.nb, bg=self.C_CARD)
        self.nb.add(tab, text="联动对比")
        head = tk.Frame(tab, bg=self.C_CARD)
        head.pack(fill="x", padx=12, pady=(10, 4))
        tk.Label(head, text="同类别最多 4 款并排", bg=self.C_CARD, fg=self.C_MUTED,
                 font=self.fnt(9)).pack(side="left")
        self.btn(head, "清空", self._clear_compare, kind="ghost").pack(side="right")
        self.tree_cmp = self._tree(tab, [], height=12)
        sb = self.scroll(tab, "vertical", self.tree_cmp.yview)
        sby = self.scroll(tab, "horizontal", self.tree_cmp.xview)
        self.tree_cmp.configure(yscrollcommand=sb.set, xscrollcommand=sby.set)
        sb.pack(side="right", fill="y", pady=(0, 4), padx=(0, 6))
        sby.pack(side="bottom", fill="x", padx=(12, 6), pady=(0, 8))
        self.tree_cmp.pack(fill="both", expand=True, padx=(12, 0), pady=(2, 4))

    def _build_fav_tab(self):
        tab = tk.Frame(self.nb, bg=self.C_CARD)
        self.nb.add(tab, text="收藏与提醒")
        head = tk.Frame(tab, bg=self.C_CARD)
        head.pack(fill="x", padx=12, pady=(10, 4))
        self.btn(head, "设目标价", self._set_alert, kind="soft").pack(side="left")
        self.btn(head, "删除提醒", self._remove_alert, kind="ghost").pack(side="left", padx=6)
        self.btn(head, "立即检查", self._check_alerts_manual, kind="ghost").pack(side="left")

        self.tree_fav = self._tree(tab, [
            ("cat", "类别", 40, "center"), ("name", "型号", 90, "w"),
            ("price", "快照价", 62, "e"), ("nature", "性质", 44, "center"),
            ("target", "目标价", 56, "e"), ("state", "状态", 70, "center"),
        ], height=9)
        sb = self.scroll(tab, "vertical", self.tree_fav.yview)
        self.tree_fav.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y", pady=(0, 8), padx=(0, 6))
        self.tree_fav.pack(fill="both", expand=True, padx=(12, 0), pady=(2, 8))
        self.tree_fav.tag_configure("hit", foreground=self.C_GREEN)
        self.tree_fav.tag_configure("wait", foreground=self.C_MUTED)

        self.txt_log = tk.Text(tab, height=4, width=1, bg=self.C_CARD2, fg=self.C_MUTED, relief="flat",
                               font=self.fnt(9), wrap="char", padx=10, pady=8, spacing1=3)
        self.txt_log.pack(fill="x", padx=12, pady=(0, 10))
        self.txt_log.configure(state="disabled")

    # ---------------- 榜单 ----------------
    def _on_cat_change(self, first=False):
        label = self.cat_var.get()
        for k, v in tier_data.CAT_LABEL.items():
            if v == label:
                self.cat = k
                break
        brands = ["全部品牌"] + self.data.brands(self.cat)
        self.cb_brand.configure(values=brands)
        if self.brand_var.get() not in brands:
            self.brand_var.set("全部品牌")
        self._rebuild_columns()
        self.refresh()

    def _rebuild_columns(self):
        cols = [("pos", "名次", 48, "center"), ("name", "型号", 150, "w")]
        short = tier_data.SHORT_COLS[self.cat]
        widths = {"cores": 54, "boost": 66, "score": 62, "platform": 54, "vram": 54,
                  "chipset": 68, "cap": 64, "freq": 76, "watt": 64, "cert": 58,
                  "type": 54, "radiator": 86}
        if self.cat == "cpu":
            widths["score"] = 80
        labels = {}
        for key, lbl, _w, _a in tier_data.FIELDS[self.cat]:
            labels[key] = lbl
        # 表头文字按当前字号实测，取「设计宽度」与「文字宽度+内边距」的较大者，
        # 避免字号放大后出现 "CPU Marl""加速频" 这类被裁字
        head_font = tkfont.Font(font=self.fnt(10, "bold"))
        ratio = float(getattr(self.app, "font_ratio", 1.0) or 1.0)
        pad = 26
        def fit(label, w):
            base = int(round(w * ratio))
            try:
                need = head_font.measure(label) + pad
            except Exception:
                need = base
            return max(base, need)
        # 价格三列紧跟型号：窄窗口下先保证「型号 + 今日价 + 基线 + 30 天低」可见，
        # 参数列排在后面，需要时横向滚动查看
        # 价格列宽度按最长的实际单元格文字实测（如「88888 元·参考*」），
        # 既不裁掉性质标签，也不白白挤占型号列
        try:
            cell_font = tkfont.Font(font=self.fnt(10))
            price_w = max(96, cell_font.measure("88888 元·参考*") + 16)
        except Exception:
            price_w = 110
        cols.append(("price", "价格", price_w, "e"))
        cols.append(("baseline", "基线", fit("基线", 50), "e"))
        cols.append(("low30", "30天低", fit("30天低", 58), "e"))
        for key in short:
            label = labels.get(key, key)
            if key == "score":
                label = tier_data.SCORE_LABEL[self.cat]
            cols.append((key, label, fit(label, widths.get(key, 84)), "center"))
        # 收藏不单占一列：收藏项在名次前打 ★，列数少一列，窄窗口下型号能多显示 8 个字
        cols[0] = ("pos", "名次", fit("名次", 48), "center")
        self.tree.configure(columns=[c[0] for c in cols])
        for key, label, width, anchor in cols:
            self.tree.heading(key, text=label)
            # 型号列不参与拉伸：宽度由 _autosize_name 保证可读，其余列平分剩余空间
            self.tree.column(key, width=width, anchor=anchor, stretch=False)
        self._col_widths = {c[0]: c[2] for c in cols}
        self.lbl_list_title.configure(text=tier_data.CAT_LABEL[self.cat] + "榜单")

    def _tree_avail(self):
        """算表格可用宽度：优先按页面宽度推算，避免首次 refresh 时表格还没映射、宽度是 1"""
        try:
            pw = self.page.winfo_width()
        except Exception:
            pw = 0
        if pw > 700:
            return pw - 56 - 12 - 300 - 30
        try:
            return self.tree.winfo_width()
        except Exception:
            return 0

    def _autosize_name(self):
        """按最长的可见型号测量宽度，能放下就完整显示，空间不够再留给横向滚动"""
        rows = getattr(self, "_rows_cache", None) or []
        try:
            f = tkfont.Font(font=self.fnt(10))
            need = max([f.measure(r["name"]) for r in rows] or [150]) + 22
        except Exception:
            need = 200
        other = sum(w for k, w in getattr(self, "_col_widths", {}).items() if k != "name")
        avail = self._tree_avail()
        if avail > 200:
            # 型号列吃掉剩余空间：既不留右侧空白，也不让「收藏」被挤出窗口。
            # 只有在空间实在不够时才降到 150px 以下并交给横向滚动。
            room = avail - other - 8
            width = max(150, min(room, 480))
        else:
            width = max(130, min(need, 240))
        try:
            self.tree.column("name", width=int(width))
        except Exception:
            pass        # 纯列宽微调：控件未映射时 ttk 会拒绝，重绘后会再调一次

    def _name_font(self):
        if not hasattr(self, "_nf"):
            try:
                self._nf = tkfont.Font(font=self.fnt(10))
            except Exception:
                self._nf = None
        return self._nf

    def _clip_name(self, name, px):
        """列宽放不下就在末尾加省略号：宁可少几个字，也不要半个字母"""
        f = self._name_font()
        if not f:
            return name
        limit = int(px) - 14
        if limit <= 20 or f.measure(name) <= limit:
            return name
        lo, hi = 1, len(name)
        while lo < hi:
            mid = (lo + hi) // 2
            if f.measure(name[:mid] + "…") <= limit:
                lo = mid + 1
            else:
                hi = mid
        return name[:max(1, lo - 1)] + "…"

    def refresh(self):
        order = {"按名次": "rank", "按定位分": "score", "按价格": "price"}.get(self.order_var.get(), "rank")
        brand = self.brand_var.get()
        favs = self.store.fav_set(self.cat)
        self._load_price_side()
        rows = self.data.search(self.cat, self._kw(), brand,
                                only_fav=(favs if self.only_fav_var.get() else None),
                                order=order)
        self.tree.delete(*self.tree.get_children())
        self._rows_cache = rows
        self._autosize_name()
        try:
            name_px = int(self.tree.column("name", "width"))
        except Exception:
            name_px = 220
        short = tier_data.SHORT_COLS[self.cat]
        for i, r in enumerate(rows):
            p = self.data.price_for_row(r)
            a = self._aggs.get(r["name"]) or {}
            # 价格单元格必须带性质标签：参考=媒体参考价，店铺=店铺挂牌价，成交=成交记录价，
            # 待核=来源无法确认。本机 30 天内的采集样本本身就是 ZOL 参考价，同样标“参考”；
            # 离线快照超 30 天加 *，让人一眼看出不是现价
            ambiguous = self.data.spec_variants(r["name"]) > 1
            price_txt = None
            if (not ambiguous) and a.get("last_price") and a.get("state") in ("fresh", "stale"):
                price_txt = "%d 元·参考%s" % (a["last_price"], "*" if a.get("state") == "stale" else "")
            # 本机电商实时价、或比历史聚合更晚的并入价，优先于历史聚合显示；
            # 否则「抓最新价」写进历史的旧参考价会把刚抓到的挂牌价盖回去
            if p and (p.get("price_type") == "retail_listing"
                      or str(p.get("date") or "") > str(a.get("last_at") or "")[:10]):
                price_txt = self.data.price_cell(p)
            if price_txt is None:
                price_txt = self.data.price_cell(p)
            b, lo = a.get("baseline"), a.get("low")
            vals = [r.get("rank") or "—", self._clip_name(r["name"], name_px), price_txt,
                    ("%d" % b) if b else "—", ("%d" % lo) if lo else "—"]
            for key in short:
                vals.append(r.get(key) if r.get(key) not in (None, "") else "—")
            is_fav = (r["cat"], r["name"]) in favs
            if is_fav:
                vals[0] = "★ " + str(vals[0])
            tag = (("z0",) if i % 2 == 0 else ("z1",)) + (("fav",) if is_fav else ())
            self.tree.insert("", "end", iid="%s|%s|%d" % (r["cat"], r["name"], i),
                             values=vals, tags=tag)
        # 初次建列时表格还没映射，ttk 会把列宽重置成默认 200；映射后按设计宽度再落一次，
        # 否则 9 列各 200px 会把左侧卡片撑到把右侧详情面板挤出窗口
        for k, w in getattr(self, "_col_widths", {}).items():
            try:
                self.tree.column(k, width=w)
            except Exception:
                pass    # 同上：列宽微调失败无害，不阻断整表渲染
        self._autosize_name()
        tip = "共 %d 款" % len(rows)
        if self.data.load_errors:
            tip += " · 数据有缺：" + self.data.load_errors[0]
        tip += " · 已接入实时采集 %d 款 / 全库 %d 款" % (len(self._urls), self._total_models())
        if self._aggs:
            tip += " · 本机价格样本 %d 条" % sum((v or {}).get("samples", 0) for v in self._aggs.values())
        # 这行是单行状态提示，太长会被窗口右边缘裁掉：只留标签与最要紧的一句
        tip += " · 价格列：参考 / 店铺 / 成交 / 待核"
        tip += " · 带 * = 快照超 30 天"
        if self._collect_msg:
            tip += " · " + self._collect_msg
        self.lbl_status.configure(text=self._status_text(tip))
        self._refresh_fav_tab()
        self._refresh_compare_tab()

    # ---------------- 价格采集（本机历史 + ZOL 实时） ----------------
    def _total_models(self):
        try:
            return sum(len(v) for v in (self.data.cats or {}).values())
        except Exception:
            return 0

    def _load_price_side(self):
        """读采集映射与历史聚合；两者都缺时静默降级，不阻塞天梯页"""
        if self._urls is None:
            self._urls = {}
            try:
                path = os.path.join(self.data.base_dir, "data", "tier_price_urls.json")
                with open(path, "r", encoding="utf-8") as f:
                    self._urls = (json.load(f).get("models") or {})
            except Exception:
                self._urls = {}
        if price_hist:
            try:
                self._aggs = price_hist.agg_all() or {}
            except Exception:
                self._aggs = {}
                LOG.warning("天梯历史价格聚合失败，本次按空历史显示", exc_info=True)

    def _collect_prices(self):
        if self._collecting:
            self.app.toast("正在采集，稍等这一轮结束", "warn")
            return
        if not price_live:
            self.app.toast("采集模块缺失，仅显示已有历史", "warn")
            return
        self._load_price_side()
        if not self._urls:
            self.app.toast("没有可采集的型号映射（data/tier_price_urls.json 为空）", "warn")
            return
        # 只采当前分类里已接入的型号，且最久没采的优先，单次上限 20 个控制时长
        names = [r["name"] for r in self.data.search(self.cat, "", "全部品牌") if r["name"] in self._urls]
        if not names:
            self.app.toast("当前分类还没有接入采集的型号", "warn")
            return
        try:
            names = price_hist.pick_least_recent(names, 20) if price_hist else names[:20]
        except Exception:
            names = names[:20]
        self._collect_batch(names, quiet=False)

    def _post(self, fn, *args):
        """后台线程把界面更新交给主线程执行（唯一出口）。

        绝不在这里回退到 root.after：Tk 解释器不是线程安全的，子线程直接调
        会在窗口销毁或高并发时偶发 RuntimeError / 界面卡死。旧代码正是这么做的，
        外面还套了 except: pass，于是失败连日志都没有。
        """
        push = getattr(self.app, "push_ui", None)
        if not callable(push):
            LOG.warning("主程序缺少 push_ui，放弃本次界面更新：%s", getattr(fn, "__name__", fn))
            return False
        try:
            return push(fn, *args)
        except Exception:
            LOG.warning("界面更新投递失败：%s", getattr(fn, "__name__", fn), exc_info=True)
            return False

    def _collect_batch(self, names, quiet=False):
        """采集线程：quiet=True 时只写历史与状态栏，不弹提示、不禁用按钮"""
        self._collecting = True
        self._collect_msg = "采集中 0/%d" % len(names)
        if not quiet:
            try:
                self.btn_collect.configure(state="disabled")
            except Exception:
                LOG.debug("采集按钮禁用失败（窗口可能已关闭）", exc_info=True)
        self.refresh()
        names = list(names)
        urls = dict(self._urls)
        cat = self.cat
        total = len(names)

        def work():
            ok, fail, aborted = 0, 0, False
            for i, n in enumerate(names, 1):
                if getattr(self.app, "_closing", False):
                    aborted = True
                    break
                try:
                    m = urls.get(n) or {}
                    rec, why = price_live.collect_one(
                        n, m.get("cat") or cat, m.get("zol"))
                    if rec:
                        price_hist.append([rec])
                        ok += 1
                    else:
                        fail += 1
                        price_hist.save_errors([{"name": n, "cat": m.get("cat") or cat,
                                                 "reason": why or "未取到"}])
                except Exception as e:
                    fail += 1
                    LOG.warning("型号 %s 采集异常（已跳过，本轮继续）", n, exc_info=True)
                    try:
                        price_hist.save_errors([{"name": n, "cat": cat,
                                                 "reason": str(e)[:80]}])
                    except Exception:
                        LOG.warning("采集失败原因写入 price_errors.json 失败：%s", n,
                                    exc_info=True)
                self._collect_msg = "采集中 %d/%d（成功 %d）" % (i, total, ok)
                self._post(self._collect_tick)
            if aborted:
                self._collect_msg = "采集已中断（程序退出）：已完成 %d/%d" % (ok + fail, total)
                LOG.info("天梯采集在退出过程中中断：%d/%d", ok + fail, total)
            else:
                self._collect_msg = "本轮采集完成：成功 %d / 失败 %d" % (ok, fail)
                if fail and not ok:
                    # 在线全失败：明确告知已回退离线快照，不假装价格是新的
                    fb = getattr(self.data, "price_fallback_text", None)
                    try:
                        fb = fb() if callable(fb) else ""
                    except Exception:
                        fb = ""
                    self._collect_msg += "；" + (fb or "在线采价失败，界面价格来自内置离线快照（%s，非实时行情）"
                                                 % getattr(self.data, "price_updated", "时间未知"))
                LOG.info("天梯采集完成：成功 %d / 失败 %d / 共 %d", ok, fail, total)
            self._collecting = False
            self._post(self._collect_done, quiet)

        threading.Thread(target=work, daemon=True).start()

    def _status_text(self, tip):
        """状态栏两行：本机并入日期放最前面——标签是单行不换行，放末尾会被窗口右缘切掉"""
        live = getattr(self.data, "price_live_at", "") or ""
        head = ("本机价并至 %s   ·   " % live) if live else ""
        return "%s\n%s数据更新 %s   ·   %s" % (
            tip, head, self.data.updated_at, self.data.price_snapshot_base())

    def _collect_tick(self):
        try:
            self.lbl_status.configure(text=self._status_text(
                "共 %d 款 · %s" % (len(self._rows_cache), self._collect_msg)))
        except Exception:
            LOG.debug("天梯状态栏刷新失败（窗口可能已关闭）", exc_info=True)

    def _collect_done(self, quiet=False):
        try:
            self.btn_collect.configure(state="normal")
        except Exception:
            LOG.debug("采集按钮恢复失败（窗口可能已关闭）", exc_info=True)
        self.refresh()
        if not quiet:
            self.app.toast(self._collect_msg, "ok")

    def _selected(self):
        sel = self.tree.selection()
        if not sel:
            return None
        parts = sel[0].split("|")
        if len(parts) < 2:
            return None
        return self.data.find(parts[0], parts[1])

    # ---------------- 导出 / 复制 / 跳行情 ----------------
    def _csv_snapshot(self):
        """把当前榜单按界面列快照成 (表头, 行)；型号列用全名，不用被截断的显示名。"""
        cols = tuple(self.tree["columns"])
        headers = []
        for c in cols:
            try:
                headers.append(str(self.tree.heading(c).get("text") or c))
            except Exception:
                headers.append(c)
        name_idx = cols.index("name") if "name" in cols else None
        rows = []
        for iid in self.tree.get_children():
            vals = list(self.tree.item(iid, "values"))
            if name_idx is not None:
                parts = str(iid).split("|")
                full = self.data.find(parts[0], parts[1]) if len(parts) >= 2 else None
                if full and full.get("name"):
                    vals[name_idx] = full["name"]
            rows.append(tuple(vals))
        return headers, rows

    def export_csv(self):
        """导出当前筛选后的榜单（CSV，UTF-8 BOM，Excel 直接打开不乱码）。"""
        if page_actions is None:
            self.app.toast("导出模块缺失，无法导出", "warn")
            return
        headers, rows = self._csv_snapshot()
        if not rows:
            self.app.toast("当前榜单没有可导出的行", "warn")
            return
        from tkinter import filedialog
        default = "电脑智评-天梯-%s.csv" % str(self.cat_var.get() or "榜单")
        try:
            path = filedialog.asksaveasfilename(title="导出天梯榜单", defaultextension=".csv",
                                                initialfile=default,
                                                filetypes=[("CSV 文件", "*.csv")])
            if not path:
                return
            page_actions.write_csv(path, headers, rows)
            self.app.set_status("天梯榜单已导出 %d 行：%s" % (len(rows), path))
            self.app.toast("已导出 %d 行（当前分类与筛选）" % len(rows), "ok")
        except Exception as e:
            self.app._on_error("导出榜单失败", str(e))

    def copy_model(self):
        """复制选中型号全名（显示名可能被列宽截断，这里给完整型号）。"""
        r = self._selected()
        if not r:
            self.app.toast("先在左侧选一个型号", "warn")
            return
        name = str(r.get("name") or "")
        try:
            self.app.root.clipboard_clear()
            self.app.root.clipboard_append(name)
            self.app.set_status("已复制型号：%s" % name)
            self.app.toast("已复制：%s" % name, "ok")
        except Exception as e:
            self.app._on_error("复制型号失败", str(e))

    def _open_in_prices(self, event=None):
        """双击榜单行：切到行情页，用这个型号当关键字筛出可比价的条目。"""
        r = self._selected()
        if not r:
            return
        name = str(r.get("name") or "")
        show = getattr(self.app, "show_price_for", None)
        if not callable(show):
            self.app.toast("当前版本没有行情联动入口", "warn")
            return
        show(name)
        return "break"

    def _show_selected(self):
        r = self._selected()
        if not r:
            return
        p_sel = self.data.price_for_row(r) or {}
        self.store.record_snapshot(r["name"], p_sel.get("price"), p_sel.get("date"),
                                   p_sel.get("source_name"))
        txt = tier_data.detail_lines(r, self.data)
        snap = self.store.snapshots(r["name"])
        if snap:
            txt += "\n\n— 本机记录的价格快照（每次查看/检查时记一条）—\n  " + \
                   " → ".join("%s %s元" % (s.get("date"), s.get("price")) for s in snap[-10:])
        txt += self._price_side_text(r["name"])
        self._fill_detail(txt)

    def _price_side_text(self, name):
        """把「这条价格从哪来、什么时候采的、样本够不够」写进详情，便于复核"""
        out = []
        m = (self._urls or {}).get(name)
        if m:
            out.append("价格采集（来源 ZOL 媒体参考价，非店铺成交价；内置快照亦非实时行情）")
            out.append("  采集对象：" + str(m.get("zol_name") or name))
            out.append("  详情页：" + str(m.get("zol") or "—"))
        else:
            out.append("价格采集：该型号未接入自动采集（不推算、不用同族价顶替）")
        a = (self._aggs or {}).get(name)
        if a:
            out.append("  " + (price_hist.describe(a) if price_hist else ""))
            out.append("  有效样本 %d / 累计 %d 条；基线取近 90 天中位数（样本≥3 才给），"
                       "近 30 天低只统计 30 天内的采集值" % (
                           a.get("samples_valid", 0), a.get("samples", 0)))
        else:
            out.append("  本机尚无该型号采集记录：基线 / 30 天低显示 —")
        return "\n\n— " + "\n  ".join(out) if out else ""

    # ---------------- 收藏 ----------------
    def _toggle_fav(self):
        r = self._selected()
        if not r:
            self.app.toast("先在左侧选一个型号", "warn")
            return
        on = self.store.toggle_fav(r["cat"], r["name"])
        self.app.toast(("已收藏：" if on else "已取消收藏：") + r["name"], "ok")
        self.refresh()
        try:
            self.tree.selection_set("%s|%s" % (r["cat"], r["name"]))
        except Exception:
            pass        # 只是把刚收藏的行选中，行已刷新时可能不存在，属正常

    def _refresh_fav_tab(self):
        self.tree_fav.delete(*self.tree_fav.get_children())
        for i, f in enumerate(self.store.favs()):
            cat, name = f.get("cat"), f.get("name")
            if cat not in tier_data.CATS:
                continue
            p = self.data.price_for_row({"name": name}) or {}
            a = self.store.alert_for(cat, name) or {}
            price = p.get("price")
            state = "—"
            if a:
                if price is not None and a.get("target") and price <= a["target"]:
                    state = "已达目标价"
                else:
                    state = "等待降价"
            self.tree_fav.insert("", "end", iid="%s|%s|%d" % (cat, name, i), values=[
                tier_data.CAT_LABEL[cat], _short_name(name),
                ("%s 元" % price) if price is not None else "—",
                self.data.price_type_short(p) if p else "—",
                ("%s 元" % a["target"]) if a.get("target") else "—",
                state,
            ], tags=(("z0" if i % 2 == 0 else "z1",)
                      + (("hit",) if state == "已达目标价" else ("wait",))))
        logs = self.store.log()[:6]
        self.txt_log.configure(state="normal")
        self.txt_log.delete("1.0", "end")
        self.txt_log.insert("1.0", "\n".join(
            "%s  %s 降到 %s 元（目标 %s）" % (x.get("at"), x.get("name"), x.get("price"), x.get("target"))
            for x in logs) or "暂无提醒触发记录")
        self.txt_log.configure(state="disabled")

    # ---------------- 对比 ----------------
    def _add_compare(self):
        r = self._selected()
        if not r:
            self.app.toast("先在左侧选一个型号", "warn")
            return
        ok, msg = self.store.compare_add(r["cat"], r["name"])
        self.app.toast(msg, "ok" if ok else "warn")
        if ok:
            self.nb.select(1)
        self._refresh_compare_tab()

    def _clear_compare(self):
        self.store.compare_clear()
        self._refresh_compare_tab()

    def _refresh_compare_tab(self):
        cur = self.store.compare()
        if not cur:
            self.tree_cmp.configure(columns=["empty"])
            self.tree_cmp.heading("empty", text="对比栏为空：在左侧选型号后点「加入对比」（最多 4 款，同类别）")
            self.tree_cmp.column("empty", width=260, anchor="w")
            self.tree_cmp.delete(*self.tree_cmp.get_children())
            return
        cat = cur[0]["cat"]
        rows = [self.data.find(x["cat"], x["name"]) for x in cur]
        rows = [r for r in rows if r]
        cols = [("field", "字段", 76, "w")] + \
               [("c%d" % i, _short_name(r["name"]), 110, "w") for i, r in enumerate(rows)]
        self.tree_cmp.configure(columns=[c[0] for c in cols])
        for key, label, width, anchor in cols:
            self.tree_cmp.heading(key, text=label)
            self.tree_cmp.column(key, width=width, anchor=anchor)
        self.tree_cmp.delete(*self.tree_cmp.get_children())
        fields = [f for f in tier_data.FIELDS[cat] if f[0] != "name"]
        p_all = [self.data.price_for_row(r) for r in rows]
        for i, (key, label, _w, _a) in enumerate(fields):
            if key == "score":
                label = tier_data.SCORE_LABEL[cat]
            vals = [label] + [str(r.get(key)) if r.get(key) not in (None, "") else "—" for r in rows]
            self.tree_cmp.insert("", "end", values=vals, tags=("z0" if i % 2 == 0 else "z1",))
        vals = ["价格"] + [self.data.price_cell(p) for p in p_all]
        self.tree_cmp.insert("", "end", values=vals, tags=("z1",))
        vals = ["价格性质"] + [self.data.price_nature(p) for p in p_all]
        self.tree_cmp.insert("", "end", values=vals, tags=("z0",))
        vals = ["价格来源"] + [self.data.price_source(p) for p in p_all]
        self.tree_cmp.insert("", "end", values=vals, tags=("z1",))
        vals = ["快照日期"] + [(p.get("date") or "—") if p else "—" for p in p_all]
        self.tree_cmp.insert("", "end", values=vals, tags=("z0",))
        vals = ["快照性质"] + ["内置离线快照（非实时）"] * len(rows)
        self.tree_cmp.insert("", "end", values=vals, tags=("z1",))

    # ---------------- 价格提醒 ----------------
    def _set_alert(self):
        sel = self.tree_fav.selection() or self.tree.selection()
        if not sel:
            self.app.toast("在「收藏与提醒」或左侧榜单里选一个型号", "warn")
            return
        parts = sel[0].split("|")
        cat, name = parts[0], (parts[1] if len(parts) > 1 else "")
        p_cur = self.data.price_for_row({"name": name}) or {}
        cur = p_cur.get("price")
        default = str(int(cur * 0.9)) if cur else "0"
        val = simpledialog.askstring("设置价格提醒",
                                     "%s\n当前快照：%s\n目标价（元，不高于此价时提示）：" % (
                                         name,
                                         ("%s 元 · %s" % (cur, self.data.price_nature(p_cur)))
                                         if cur else "无价格记录（不估算）"),
                                     initialvalue=default, parent=self.app.root)
        if not val:
            return
        ok, msg = self.store.set_alert(cat, name, val.replace("元", "").strip())
        self.app.toast(msg, "ok" if ok else "err")
        self._refresh_fav_tab()

    def _remove_alert(self):
        sel = self.tree_fav.selection()
        if not sel:
            self.app.toast("先在列表里选一条提醒", "warn")
            return
        parts = sel[0].split("|")
        cat, name = parts[0], (parts[1] if len(parts) > 1 else "")
        self.store.remove_alert(cat, name)
        self.app.toast("已删除提醒：" + name, "ok")
        self._refresh_fav_tab()

    def _check_alerts_manual(self):
        n = self.check_alerts(manual=True)
        self.app.toast("检查完成，触发 %d 条" % n if n else "检查完成，暂无达到目标价的型号", "ok")
        self._refresh_fav_tab()

    def check_alerts(self, manual=False):
        """比对收藏/提醒型号的当前快照价与目标价；跌破即提示并记日志。"""
        hit = 0
        for a in self.store.alerts():
            if not a.get("enabled"):
                continue
            p = self.data.price_for_row({"name": a["name"]}) or {}
            price, target = p.get("price"), a.get("target")
            if price is None or not target:
                continue
            self.store.record_snapshot(a["name"], price, p.get("date"), p.get("source_name"))
            if price <= target:
                last = a.get("last_hit") or ""
                today = p.get("date") or ""
                if last[:10] == today:      # 同一快照不重复提醒
                    continue
                self.store.log_alert(a["cat"], a["name"], price, target)
                self.app.toast("价格提醒：%s 现价 %s 元（%s）≤ 目标 %s 元" % (
                                   a["name"], price, self.data.price_nature(p), target),
                               "warn", 6000)
                hit += 1
        return hit

    def _schedule_alert_check(self):
        try:
            self.check_alerts()
        except Exception:
            LOG.warning("定时价格提醒检查失败（下一轮会重试）", exc_info=True)
        try:
            self._alert_job = self.app.root.after(30 * 60 * 1000, self._schedule_alert_check)
        except Exception:
            self._alert_job = None
            LOG.debug("价格提醒定时器注册失败（窗口可能已关闭）", exc_info=True)

    # ---------------- 外部调用 ----------------
    def on_show(self):
        self.refresh()
        try:
            self.check_alerts()
        except Exception:
            LOG.warning("进入天梯页时检查价格提醒失败", exc_info=True)
        self._refresh_fav_tab()
        self._refresh_compare_tab()