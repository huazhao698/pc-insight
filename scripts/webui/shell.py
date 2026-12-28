# -*- coding: utf-8 -*-
"""PCInsight v3 外壳：本地服务 + Edge 应用窗口。

为什么不是内嵌 WebView2：
- WebView2 的宿主需要 WebView2Loader.dll，本机运行时目录并不提供，要额外塞一个
  二进制并手写 ICoreWebView2 的 COM 调用，体积与风险都不划算；
- Edge 的 --app 模式同样是 Chromium 内核、同样的 CSS 能力，且零 DLL、零第三方依赖，
  窗口无地址栏、无标签栏，任务栏图标取页面 favicon，观感与原生应用一致。

生命周期：开服务 -> 开窗口 -> 窗口进程退出即关服务退出，不留后台进程。
"""
import ctypes
import os
import subprocess
import sys
import time

APP_TITLE = "电脑智评 PCInsight"


def _work_area():
    """主屏可用区域（扣除任务栏），拿不到就退回 1280x800。"""
    try:
        import ctypes.wintypes as wt
        r = wt.RECT()
        ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0)
        w = r.right - r.left
        h = r.bottom - r.top
        if w > 400 and h > 300:
            return r.left, r.top, w, h
    except Exception:
        pass
    return 0, 0, 1280, 800


def find_browser():
    """按「注册表 App Paths -> 常见安装路径 -> Chrome」顺序找一个 Chromium 浏览器。"""
    try:
        import winreg
        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            for exe in ("msedge.exe", "chrome.exe"):
                try:
                    key = winreg.OpenKey(
                        hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\%s" % exe)
                    path = winreg.QueryValue(key, None)
                    winreg.CloseKey(key)
                    if path and os.path.isfile(path):
                        return path
                except Exception:
                    continue
    except Exception:
        pass
    roots = [os.environ.get("ProgramFiles(x86)") or r"C:\Program Files (x86)",
             os.environ.get("ProgramFiles") or r"C:\Program Files",
             os.environ.get("LOCALAPPDATA") or ""]
    rels = [r"Microsoft\Edge\Application\msedge.exe",
            r"Google\Chrome\Application\chrome.exe"]
    for root in roots:
        if not root:
            continue
        for rel in rels:
            p = os.path.join(root, rel)
            if os.path.isfile(p):
                return p
    return ""


def geometry():
    l, t, w, h = _work_area()
    width = min(1520, max(1080, int(w * 0.92)))
    height = min(980, max(720, int(h * 0.92)))
    x = l + (w - width) // 2
    y = t + (h - height) // 2
    return width, height, x, y


def launch(url, profile_dir, log=None):
    """起一个应用窗口，返回 Popen；浏览器缺失时返回 None。"""
    exe = find_browser()
    if not exe:
        return None
    w, h, x, y = geometry()
    try:
        os.makedirs(profile_dir, exist_ok=True)
    except Exception:
        pass
    args = [
        exe,
        "--app=" + url,
        "--user-data-dir=" + profile_dir,
        "--window-size=%d,%d" % (w, h),
        "--window-position=%d,%d" % (x, y),
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-features=msEdgeSidebarV2,msEdgeSplitScreen,msEdgeCollections",
        "--disable-background-mode",
        "--disable-component-update",
        "--disable-sync",
        "--disable-extensions",
        "--metrics-recording-only",
    ]
    flags = 0
    if os.name == "nt":
        flags = 0x08000000  # CREATE_NO_WINDOW：不额外弹控制台
    if log:
        log.info("启动外壳：%s", " ".join(args[:3]))
    return subprocess.Popen(args, creationflags=flags)


def run(server, profile_dir, log=None):
    """把服务与窗口绑在一起跑，直到窗口关闭。"""
    port = server.start()
    url = "http://127.0.0.1:%d/?t=%s" % (port, server.token)
    proc = launch(url, profile_dir, log=log)
    if proc is None:
        server.stop()
        return None
    try:
        while True:
            if proc.poll() is not None:
                break
            time.sleep(0.4)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            if proc.poll() is None:
                proc.terminate()
        except Exception:
            pass
        server.stop()
    return proc.returncode
