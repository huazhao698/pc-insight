# -*- coding: utf-8 -*-
"""PCInsight-DEV-270-001 稳定性回归：GUI 异常可观测 + 后台线程不碰 Tk

覆盖：
  1. Tk 回调异常进入统一日志（含堆栈），并给用户一条轻提示；
  2. 日志本身写失败时不会再把 GUI 打崩；
  3. 同一异常短时间内不重复刷日志，且注明重复次数；
  4. push_ui 只入队、不碰 Tk；关闭流程中直接丢弃；
  5. 天梯采集线程全程不访问 Tk（用一个「一碰就炸」的假 root 证明）；
  6. 采集异常留下可追溯日志；采集完成 / 中断后界面状态正确；
  7. 真 Tk 环境下：异常钩子确实被 Tk 调用，且队列回调确实在主线程执行。
"""
import os
import queue
import sys
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import app as A                     # noqa: E402
import tier.page as tp_page         # noqa: E402
from tier.page import TierPage      # noqa: E402


# ---------------------------------------------------------------- 工具
class _Sink(object):
    """把日志记录收进列表，避免测试受真实 app.log 轮转影响"""

    def __init__(self):
        self.records = []

    def install(self, logger):
        import logging

        sink = self

        class H(logging.Handler):
            def emit(self, record):
                sink.records.append(record)

        self.h = H()
        logger.addHandler(self.h)
        self.logger = logger
        return self

    def remove(self):
        try:
            self.logger.removeHandler(self.h)
        except Exception:
            pass

    def texts(self):
        return [r.getMessage() + ("\n" + (r.exc_text or "") if r.exc_text else "")
                for r in self.records]


@pytest.fixture(autouse=True)
def _clean_state():
    A._EXC_RECENT.clear()
    try:
        from core import contract
        contract._SEEN_ONCE.clear()
    except Exception:
        pass
    yield
    A._EXC_RECENT.clear()


def _boom():
    try:
        1 / 0
    except Exception:
        return sys.exc_info()


class FakeApp(object):
    """最小可用的主程序替身；root 一被访问就报错，用来证明没有跨线程碰 Tk"""

    def __init__(self, closing=False):
        self._closing = closing
        self._ui_q = queue.Queue()
        self.toasts = []
        self.root_touched = False

    def toast(self, msg, kind="ok", ms=2600):
        self.toasts.append((msg, kind))

    def push_ui(self, fn, *args):
        if self._closing:
            return False
        self._ui_q.put((fn, args))
        return True

    @property
    def root(self):
        self.root_touched = True
        raise AssertionError("后台线程不得访问 Tk root")

    def drain(self):
        """模拟主线程消费队列"""
        out = []
        while True:
            try:
                item = self._ui_q.get_nowait()
            except queue.Empty:
                break
            fn, args = item
            out.append(fn)
            fn(*args)
        return out


class _Widget(object):
    def __init__(self):
        self.calls = []

    def configure(self, **kw):
        self.calls.append(kw)


def _make_page(app, urls=None, collect_one=None):
    """绕过 __init__（它会建真实控件），只组出采集所需的最小状态"""
    tp = object.__new__(TierPage)
    tp.app = app
    tp.cat = "cpu"
    tp._urls = {"型号甲": {"cat": "cpu", "zol": None},
                "型号乙": {"cat": "cpu", "zol": None}} if urls is None else urls
    tp._collecting = False
    tp._collect_msg = ""
    tp._rows_cache = []
    tp.btn_collect = _Widget()
    tp.lbl_status = _Widget()

    class _Data(object):
        updated_at = "2026-12-01"
        price_updated = "2026-12-01"

    tp.data = _Data()
    tp.refresh = lambda: None          # 真实 refresh 会碰控件，这里只关心线程纪律

    class _Live(object):
        calls = []

        @staticmethod
        def collect_one(name, cat, url=None):
            _Live.calls.append(name)
            if collect_one is not None:
                return collect_one(name, cat, url)
            return {"price": 100, "name": name, "cat": cat}, ""

    class _Hist(object):
        appended = []

        @staticmethod
        def append(recs):
            _Hist.appended.extend(recs)
            return len(recs)

        @staticmethod
        def save_errors(fails):
            _Hist.appended.append(("error", tuple(x.get("name") for x in fails)))

        @staticmethod
        def pick_least_recent(names, limit):
            return list(names)[:limit]

    tp_page.price_live = _Live
    tp_page.price_hist = _Hist
    return tp, _Live, _Hist


def _wait_done(app, timeout=5.0):
    """等到 done 回调进队列（说明工作线程已跑完本轮）"""
    end = time.time() + timeout
    while time.time() < end:
        q = list(app._ui_q.queue)
        for fn, _args in q:
            if getattr(fn, "__name__", "") == "_collect_done":
                return True
        time.sleep(0.02)
    return False


# ---------------------------------------------------------------- 1-3 异常钩子
def test_ui_exception_is_logged_with_traceback_and_toast():
    sink = _Sink().install(A.LOG)
    try:
        fake = FakeApp()
        et, ev, tb = _boom()
        A.handle_ui_exception(fake, et, ev, tb)
    finally:
        sink.remove()
    text = "\n".join(sink.texts())
    assert "界面回调" in text
    assert "ZeroDivisionError" in text
    assert "Traceback (most recent call last)" in text, "必须带完整堆栈"
    assert fake.toasts and fake.toasts[0][1] == "err", "必须给用户一条错误提示"


def test_ui_exception_handler_does_not_recurse_when_logging_fails():
    class BadLog(object):
        def error(self, *a, **kw):
            raise RuntimeError("磁盘满了")

        def exception(self, *a, **kw):
            raise RuntimeError("磁盘满了")

    real = A.LOG
    A.LOG = BadLog()
    try:
        fake = FakeApp()

        class BadToast(FakeApp):
            def toast(self, *a, **kw):
                raise RuntimeError("提示窗也没建起来")

        et, ev, tb = _boom()
        # 不允许抛出去（抛出去就是二次崩溃）
        A.handle_ui_exception(BadToast(), et, ev, tb)
        A.log_uncaught("测试", et, ev, tb)
    finally:
        A.LOG = real


def test_same_exception_is_deduped_and_counted():
    sink = _Sink().install(A.LOG)
    try:
        fake = FakeApp()
        et, ev, tb = _boom()
        A.log_uncaught("界面回调", et, ev, tb)
        A.log_uncaught("界面回调", et, ev, tb)      # 3 秒内重复，应被抑制
        A._EXC_RECENT[[k for k in A._EXC_RECENT][0]][0] -= 10   # 假装过了 10 秒
        A.log_uncaught("界面回调", et, ev, tb)
    finally:
        sink.remove()
    text = "\n".join(sink.texts())
    assert text.count("ZeroDivisionError") >= 1
    assert "重复 1 次" in text, "抑制过的次数必须写出来"


# ---------------------------------------------------------------- 4 队列入口
def test_push_ui_only_enqueues_and_drops_after_closing():
    obj = object.__new__(A.App)
    obj._ui_q = queue.Queue()
    obj._closing = False
    hit = []
    assert obj.push_ui(hit.append, 1) is True
    assert obj._ui_q.qsize() == 1
    item = obj._ui_q.get_nowait()
    assert item[1:] == (1,), "队列必须与 _pump_ui 的扁平解包一致"
    item[0](*item[1:])
    assert hit == [1]

    obj._closing = True
    assert obj.push_ui(hit.append, 2) is False
    assert obj._ui_q.qsize() == 0, "关闭流程中不得再入队"


def test_pump_ui_runs_callbacks_and_reschedules():
    obj = object.__new__(A.App)
    obj._ui_q = queue.Queue()
    obj._closing = False
    obj._on_refresh_progress = lambda *a: None
    jobs = []

    class _Root(object):
        def after(self, ms, fn):
            jobs.append((ms, fn))
            return "job"

    obj.root = _Root()
    seen = []
    obj.push_ui(seen.append, "x")
    obj._pump_ui()
    assert seen == ["x"]
    assert jobs and jobs[0][0] == 80, "80ms 轮询机制必须保留"


def test_pump_ui_progress_channel_passes_two_args():
    """v2.6.9 的实时刷新进度一直是坏的：入队塞成 (None, (d, t))，
    _pump_ui 解包成 _on_refresh_progress((d, t)) 直接 TypeError，
    被 except 吞掉，于是进度条从不更新、日志每 4 秒刷一条错误。"""
    obj = object.__new__(A.App)
    obj._ui_q = queue.Queue()
    obj._closing = False
    got = []
    obj._on_refresh_progress = lambda d, t: got.append((d, t))

    class _Root(object):
        def after(self, ms, fn):
            return "job"

    obj.root = _Root()
    assert obj.push_ui(None, 3, 14) is True
    obj._pump_ui()
    assert got == [(3, 14)], "进度回调必须按 (d, t) 两个参数执行"


# ---------------------------------------------------------------- 5-6 采集线程
def test_collect_thread_never_touches_tk():
    fake = FakeApp()
    tp, live, hist = _make_page(fake)
    tp._collect_batch(list(tp._urls.keys()), quiet=False)
    assert _wait_done(fake), "工作线程没有把完成回调投进队列"
    fns = fake.drain()
    names = [getattr(f, "__name__", "") for f in fns]
    assert names.count("_collect_tick") >= 2, "每个型号应有进度更新"
    assert names[-1] == "_collect_done"
    assert fake.root_touched is False, "采集线程直接访问了 Tk root"
    assert tp._collecting is False
    assert "成功 2" in tp._collect_msg
    assert tp.btn_collect.calls[-1].get("state") == "normal", "完成后按钮必须恢复"


def test_collect_failure_is_logged_and_still_finishes():
    def bad(name, cat, url=None):
        raise RuntimeError("解析崩了:%s" % name)

    sink = _Sink().install(A.LOG)
    fake = FakeApp()
    tp, live, hist = _make_page(fake, collect_one=bad)
    try:
        tp._collect_batch(list(tp._urls.keys()), quiet=False)
        assert _wait_done(fake)
        fake.drain()
    finally:
        sink.remove()
    text = "\n".join(sink.texts())
    assert "采集异常" in text and "型号甲" in text
    assert any(r.exc_info for r in sink.records), "异常必须带堆栈信息，不能只留一句话"
    assert tp._collecting is False
    assert "失败 2" in tp._collect_msg
    assert ("error", ("型号甲",)) in hist.appended, "失败原因必须落 price_errors"
    assert ("error", ("型号乙",)) in hist.appended


def test_collect_aborts_cleanly_when_app_closing():
    fake = FakeApp(closing=True)
    tp, live, hist = _make_page(fake)
    tp._collect_batch(list(tp._urls.keys()), quiet=True)
    end = time.time() + 3
    while tp._collecting and time.time() < end:
        time.sleep(0.02)
    assert live.calls == [], "已进入关闭流程就不该再发请求"
    assert "已中断" in tp._collect_msg
    assert fake.root_touched is False
    assert fake._ui_q.qsize() == 0, "关闭流程中不得再投递界面更新"


# ---------------------------------------------------------------- 7 真 Tk
def _new_tk():
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except Exception as exc:            # 无图形环境（CI/无桌面会话）
        pytest.skip("本机没有可用的图形环境：%s" % exc)
    root.withdraw()
    return root


def test_real_tk_callback_exception_hits_log_and_window_survives():
    sink = _Sink().install(A.LOG)
    root = _new_tk()
    fake = FakeApp()
    alive = []
    try:
        root.report_callback_exception = lambda et, ev, tb: A.handle_ui_exception(fake, et, ev, tb)

        def boom_cb():
            raise ValueError("回调里炸了")

        root.after(30, boom_cb)
        root.after(200, lambda: alive.append(True))    # 钩子没把主循环带走
        root.after(400, root.destroy)
        root.mainloop()
    finally:
        sink.remove()
        try:
            root.destroy()
        except Exception:
            pass
    text = "\n".join(sink.texts())
    assert "界面回调" in text and "ValueError" in text, "Tk 没把回调异常交给钩子"
    assert alive == [True], "异常之后主循环必须还活着"
    assert fake.toasts, "用户应当看到一条错误提示"


def test_real_tk_push_ui_runs_on_main_thread():
    root = _new_tk()
    obj = object.__new__(A.App)
    obj._ui_q = queue.Queue()
    obj._closing = False
    obj._on_refresh_progress = lambda *a: None
    obj.root = root
    obj._pump_job = None
    seen = []

    def record(tag):
        seen.append((tag, threading.current_thread() is threading.main_thread()))

    def worker():
        time.sleep(0.05)
        obj.push_ui(record, "from-thread")

    try:
        root.after(10, obj._pump_ui)
        threading.Thread(target=worker, daemon=True).start()
        root.after(500, root.destroy)
        root.mainloop()
    finally:
        obj._closing = True
        try:
            root.destroy()
        except Exception:
            pass
    assert seen == [("from-thread", True)], "队列回调必须在主线程执行：%r" % (seen,)