# -*- coding: utf-8 -*-
"""手工冒烟：真实 Tk 窗口 + 真实 App 实例，验证异常钩子与主线程队列

与 pytest 里的用例不同，这里建的是完整主窗口（全部页面都真实构造），
只把两个「会自动跑起来」的启动动作停掉，避免冒烟脚本自己联网、自己检测本机：
  - App._auto_detect：启动 600ms 后自动检测硬件
  - App._apply_cache_and_autorefresh：启动即抓实时行情
除这两项外不改任何行为，也不写用户数据（不调 _on_close，不落 settings）。

跑法：python tests/smoke_ui_hook.py
成功判据（脚本自己打印 OK/FAIL）：
  1. 回调里抛异常后，窗口仍然活着，主循环正常退出；
  2. app.log 里出现「未捕获异常[界面回调]」和堆栈；
  3. 天梯页 _post 投递的函数确实在主线程执行。
"""
import os
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import app as A          # noqa: E402


def main():
    A.App._auto_detect = lambda self: None
    A.App._apply_cache_and_autorefresh = lambda self: None
    A._install_excepthooks()

    import tkinter as tk

    prices, periphs = A.load_builtin_data()
    root = tk.Tk()
    ap = A.App(root, prices, periphs)

    state = {"alive": False, "posted": []}

    def boom():
        raise ValueError("冒烟：回调里的故意异常")

    def check_alive():
        state["alive"] = True

    def posted_on_ui_thread(tag):
        state["posted"].append((tag, threading.current_thread() is threading.main_thread()))

    tier = getattr(ap, "tier_page", None)
    if tier is not None:
        tier._post(posted_on_ui_thread, "tier")

    root.after(400, boom)
    root.after(900, check_alive)
    root.after(1600, root.destroy)
    root.mainloop()

    log_path = os.path.join(os.environ.get("TEMP", ""), "pc_config_helper", "logs", "app.log")
    tail = ""
    try:
        with open(log_path, "r", encoding="utf-8", errors="replace") as f:
            tail = f.read()[-4000:]
    except Exception as exc:
        print("读日志失败:", exc)

    ok_log = "未捕获异常[界面回调]" in tail and "ValueError" in tail
    ok_alive = state["alive"]
    ok_post = state["posted"] == [("tier", True)]
    print("窗口存活:", ok_alive)
    print("钩子入日志:", ok_log)
    print("天梯队列主线程执行:", state["posted"])
    print("日志:", log_path)
    print("结果:", "OK" if (ok_log and ok_alive and ok_post) else "FAIL")
    return 0 if (ok_log and ok_alive and ok_post) else 1


if __name__ == "__main__":
    sys.exit(main())