# -*- coding: utf-8 -*-
"""PCInsight-DEV-270-002 GUI 测试夹具：真实 Tk 主窗口 + 全量数据隔离

这个模块只做「装配 + 隔离」，不含任何断言；断言都写在 test_gui_main_paths.py。
生产代码不知道它存在（app.py 里没有任何测试分支），属于与生产代码隔离的辅助层。

隔离手段（全部是替换 app 模块级全局，用完原样还原）
  * APP_DATA_DIR / USER_PERIPH_PATH / LAST_RESULT_PATH / LIVE_CACHE → pytest tmp_path
  * tempfile → 只认 tmp_path 里的临时目录（报告、配置快照都落在沙箱内）
  * webbrowser → 桩，只记录 URL，不真的开浏览器
  * messagebox → 桩，记录每一次提示框，测试直接断言用户看到的文案
  * LOG 的 handler → 换成沙箱文件 + 内存捕获（本轮故意制造失败的用例不该写进用户真实 app.log）
  * run_detect → 固定测试硬件数据（不依赖本机真实检测）
  * App._auto_detect / App._apply_cache_and_autorefresh → 停掉启动即跑的两个动作
    （否则测试一建窗口就自己检测本机、自己联网抓行情）

不隔离的东西（故意的）
  * 真实 tk.Tk 主窗口、真实 8 个页面构造、真实按钮 invoke —— 这是 GUI 测试，不是函数单测。
"""
import json
import logging
import os
import sys
import tempfile
import time

import pytest
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import app as A          # noqa: E402
import support           # noqa: E402


# ------------------------------------------------------------------ 事件泵
def pump(root, cond, timeout=20.0, interval=0.02):
    """推进真实 Tk 事件循环，直到 cond() 为真或超时。返回 True/False。

    真实 GUI 里所有异步链路（后台线程 push_ui → 队列 → after 回调）
    都靠 update() 推进，不跑主循环也必须显式 update。
    """
    end = time.time() + timeout
    while time.time() < end:
        try:
            root.update()
        except Exception:
            return False
        if cond():
            return True
        time.sleep(interval)
    return False


# ------------------------------------------------------------------ 控件查找
def walk(widget):
    yield widget
    try:
        kids = widget.winfo_children()
    except Exception:
        return
    for c in kids:
        for x in walk(c):
            yield x


def _cls_match(w, cls):
    if cls is None:
        return True
    if isinstance(w, cls):
        return True
    # 自绘圆角按钮 RButton 兼容旧测试按 tk.Button 查找/invoke 的口径
    if cls is tk.Button and isinstance(w, A.RButton):
        return True
    return False


def by_text(parent, needle, cls=None):
    """按控件文字找控件（包含匹配），可选限定类型"""
    for w in walk(parent):
        if not _cls_match(w, cls):
            continue
        try:
            t = w.cget("text")
        except Exception:
            continue
        if isinstance(t, str) and needle in t:
            return w
    return None


def of_type(parent, cls):
    return [w for w in walk(parent) if _cls_match(w, cls)]


def toplevel(root, title=None):
    """找 App 弹出的 Toplevel（可只按标题找）"""
    import tkinter as tk
    for w in root.winfo_children():
        if not isinstance(w, tk.Toplevel):
            continue
        if title is None:
            return w
        try:
            if title in w.title():
                return w
        except Exception:
            continue
    return None


# ------------------------------------------------------------------ 桩
class TempShim(object):
    """把 app 里的临时目录整体重定向到测试沙箱"""

    def __init__(self, d):
        self._dir = d

    def gettempdir(self):
        return self._dir

    def mkstemp(self, **kw):
        kw["dir"] = self._dir
        return tempfile.mkstemp(**kw)

    def __getattr__(self, name):
        return getattr(tempfile, name)


class BrowserStub(object):
    def __init__(self):
        self.opened = []

    def open(self, url, *a, **kw):
        self.opened.append(url)
        return True


class MsgBoxStub(object):
    """记录每一次弹框，代替真人点「确定」"""

    def __init__(self):
        self.calls = []

    def showinfo(self, title="", message="", **kw):
        self.calls.append(("info", title, message))
        return "ok"

    def showwarning(self, title="", message="", **kw):
        self.calls.append(("warning", title, message))
        return "ok"

    def showerror(self, title="", message="", **kw):
        self.calls.append(("error", title, message))
        return "ok"

    def askyesno(self, title="", message="", **kw):
        self.calls.append(("askyesno", title, message))
        return True

    def askokcancel(self, title="", message="", **kw):
        self.calls.append(("askokcancel", title, message))
        return True

    def kinds(self):
        return [c[0] for c in self.calls]

    def titles(self):
        return [c[1] for c in self.calls]

    def last(self):
        return self.calls[-1] if self.calls else None


class _ListHandler(logging.Handler):
    def __init__(self):
        logging.Handler.__init__(self)
        self.records = []

    def emit(self, record):
        self.records.append(record)


# ------------------------------------------------------------------ 夹具
class Gui(object):
    """一个隔离好的真实 App 实例。

    用法：
        with Gui(tmp_path, cfg=support.CONFIGS["A"]["cfg"], periphs=[...]) as g:
            g.app.btn_detect.invoke()
            assert g.pump(lambda: g.app.last_report)
    """

    def __init__(self, tmp_path, cfg=None, periphs=None, show=False):
        self.tmp = str(tmp_path)
        self.data_dir = os.path.join(self.tmp, "appdata")
        self.temp_dir = os.path.join(self.tmp, "tmp")
        os.makedirs(self.data_dir, exist_ok=True)
        os.makedirs(self.temp_dir, exist_ok=True)

        self.cfg_data = cfg
        self.detect_calls = []
        self._undo = []
        self._root = None
        self.app = None
        self._old_handlers = None

        # --- 数据目录隔离
        self._patch(A, "APP_DATA_DIR", self.data_dir)
        self._patch(A, "USER_PERIPH_PATH", os.path.join(self.data_dir, "peripherals.json"))
        self._patch(A, "LAST_RESULT_PATH", os.path.join(self.data_dir, "last_result.json"))
        self._patch(A, "LIVE_CACHE", os.path.join(self.temp_dir, "live_cache.json"))
        self._patch(A, "PERIPH_DOC", None)
        self._patch(A, "tempfile", TempShim(self.temp_dir))

        self.browser = BrowserStub()
        self._patch(A, "webbrowser", self.browser)
        self.box = MsgBoxStub()
        self._patch(A, "messagebox", self.box)

        # --- 日志：沙箱文件 + 内存捕获
        self.log_path = os.path.join(self.tmp, "app.log")
        fh = logging.FileHandler(self.log_path, encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        self.mem = _ListHandler()
        self._old_handlers = list(A.LOG.handlers)
        A.LOG.handlers = [fh, self.mem]
        self._fh = fh

        # --- 启动动作与硬件检测
        self._patch(A.App, "_auto_detect", lambda self_: None)
        self._patch(A.App, "_apply_cache_and_autorefresh", lambda self_: None)
        self._patch(A, "run_detect", self._fake_detect)

        import tkinter as tk
        last_exc = None
        for _try in range(3):                 # 连续建 Tk 偶发失败，重试两次再判定无图形环境
            try:
                self._root = tk.Tk()
                break
            except Exception as exc:
                last_exc = exc
                time.sleep(0.25)
        if self._root is None:
            self.close()
            pytest.skip("本机没有可用的图形环境：%s" % last_exc)
        if not show:
            self._root.withdraw()
        self._root.title("PCInsight GUI 测试")

        self.app = A.App(self._root, support.load_prices(),
                         list(periphs) if periphs else [])
        self._root.update()

    # --- 供测试使用
    @property
    def root(self):
        return self._root

    @property
    def periph_path(self):
        return os.path.join(self.data_dir, "peripherals.json")

    def pump(self, cond, timeout=20.0):
        return pump(self._root, cond, timeout=timeout)

    def status(self):
        try:
            return str(self.app.status.cget("text"))
        except Exception:
            return ""

    def log_text(self):
        try:
            with open(self.log_path, "r", encoding="utf-8", errors="replace") as f:
                return f.read()
        except Exception:
            return ""

    def mem_text(self):
        out = []
        for r in self.mem.records:
            out.append(r.getMessage())
            if r.exc_text:
                out.append(r.exc_text)
        return "\n".join(out)

    def real_user_data_untouched(self):
        """本次测试是否真的没碰真实用户数据目录（用于证据链，不是唯一保障）"""
        real = os.path.join(os.environ.get("APPDATA", ""), "pc_config_helper")
        return os.path.abspath(A.APP_DATA_DIR) != os.path.abspath(real)

    # --- 内部
    def _fake_detect(self):
        self.detect_calls.append(1)
        if self.cfg_data is None:
            return None
        return json.loads(json.dumps(self.cfg_data))

    def _patch(self, obj, name, value):
        old = getattr(obj, name, _MISSING)
        self._undo.append((obj, name, old))
        setattr(obj, name, value)

    def close(self):
        try:
            if self._root is not None:
                # 先掐掉还在排队的 after 任务（toast 自动隐藏、80ms 队列轮询），
                # 否则 destroy 之后 Tcl 会抱怨 invalid command name "..._toast_hide"
                for job_attr in ("_toast_job", "_pump_job"):
                    job = getattr(self.app, job_attr, None) if self.app else None
                    if job:
                        try:
                            self._root.after_cancel(job)
                        except Exception:
                            pass
                try:
                    if self.app is not None and getattr(self.app, "_toast_win", None):
                        self.app._toast_win.destroy()
                except Exception:
                    pass
                try:
                    self._root.update_idletasks()
                except Exception:
                    pass
                self._root.destroy()
        except Exception:
            pass
        self._root = None
        try:
            if self._old_handlers is not None:
                for h in A.LOG.handlers:
                    if h not in self._old_handlers:
                        try:
                            h.close()
                        except Exception:
                            pass
                A.LOG.handlers = self._old_handlers
                self._old_handlers = None
        except Exception:
            pass
        for obj, name, old in reversed(self._undo):
            try:
                if old is _MISSING:
                    delattr(obj, name)
                else:
                    setattr(obj, name, old)
            except Exception:
                pass
        self._undo = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


class _Missing(object):
    pass


_MISSING = _Missing()