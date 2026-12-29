# -*- coding: utf-8 -*-
"""PCInsight v3 外壳：本地服务 + Edge 应用窗口。

为什么不是内嵌 WebView2：
- WebView2 的宿主需要 WebView2Loader.dll，本机运行时目录并不提供，要额外塞一个
  二进制并手写 ICoreWebView2 的 COM 调用，体积与风险都不划算；
- Edge 的 --app 模式同样是 Chromium 内核、同样的 CSS 能力，且零 DLL、零第三方依赖，
  窗口无地址栏、无标签栏，任务栏图标取页面 favicon，观感与原生应用一致。

生命周期（v3.1 起改为「窗口在则服务在」）：
Edge 159 起启动时会做一次 compat-layer relaunch —— 命令里多了
``--edge-skip-compat-layer-relaunch``，**最初那个 msedge 进程会立刻退出**，真正的窗口
由新进程持有。旧实现把「Popen 退出」当成「用户关窗」，于是启动一两秒后服务就被关掉，
窗口还开着却连不上后端，八个页面全变成「读取失败」。现在改为按窗口句柄判定：
只要还能枚举到本应用的窗口，服务就活着；窗口消失 5 秒才收摊。
另外：
- 启动前先复用上一轮还活着的服务（``session.json`` 里的端口 + token），
  双击第二次不会起第二个后端；
- 复用的前提是 /api/ping 通过；旧端口已死则关掉残留窗口再起新服务。
"""
import ctypes
import ctypes.wintypes as wt
import json
import os
import subprocess
import sys
import time
import urllib.request

APP_TITLE = "电脑智评 PCInsight"
APP_TITLE_FALLBACK = "电脑智评"  # 页面标题被异常改写时仍能认出来

_WINDOW_CLASS = "Chrome_WidgetWin_1"   # Edge/Chrome 的顶层窗口类名
_WM_CLOSE = 0x0010

_SESSION_DIR = os.path.join(
    os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or os.path.expanduser("~"),
    "PCInsight")
_SESSION_FILE = os.path.join(_SESSION_DIR, "session.json")

TOKEN_HEADER = "X-PCInsight-Token"


# ------------------------------------------------------------------ 会话复用
def _read_session():
    try:
        with open(_SESSION_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        port = int(d.get("port") or 0)
        token = str(d.get("token") or "")
        if 0 < port < 65536 and token:
            return port, token
    except Exception:
        pass
    return 0, ""


def _write_session(port, token):
    try:
        os.makedirs(_SESSION_DIR, exist_ok=True)
        tmp = _SESSION_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"port": port, "token": token, "pid": os.getpid(),
                       "at": time.strftime("%Y-%m-%d %H:%M:%S")}, f)
        os.replace(tmp, _SESSION_FILE)
    except Exception:
        pass


def _drop_session():
    try:
        os.remove(_SESSION_FILE)
    except Exception:
        pass


def server_alive(port, token, timeout=1.2):
    """探一下这个端口是不是「我们自己的」后端。"""
    try:
        req = urllib.request.Request("http://127.0.0.1:%d/api/ping" % port,
                                     headers={TOKEN_HEADER: token})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


# ------------------------------------------------------------------ 窗口判定
def _win_api():
    if os.name != "nt":
        return None
    try:
        return ctypes.windll.user32
    except Exception:
        return None


def find_windows():
    """枚举本应用的顶层窗口句柄（按标题 + Chromium 窗口类名双重判定）。"""
    u = _win_api()
    if u is None:
        return []
    try:
        import ctypes.wintypes as wt
    except Exception:
        return []
    found = []

    def _cb(hwnd, _lparam):
        try:
            if not u.IsWindowVisible(hwnd):
                return True
            cls = ctypes.create_unicode_buffer(64)
            u.GetClassNameW(hwnd, cls, 64)
            if cls.value != _WINDOW_CLASS:
                return True
            n = u.GetWindowTextLengthW(hwnd)
            if n <= 0:
                return True
            buf = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(hwnd, buf, n + 1)
            title = buf.value or ""
            if APP_TITLE in title or APP_TITLE_FALLBACK in title:
                found.append(int(hwnd))
        except Exception:
            pass
        return True

    try:
        proc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)(_cb)
        u.EnumWindows(proc, 0)
    except Exception:
        return []
    return found



def enable_resize(handles=None):
    """给应用窗口补上「可拖边缩放 / 可最大化」的窗口样式。

    Chromium 的 --app 窗口在个别显示缩放组合下会丢掉 WS_THICKFRAME（边框变细且拖不动），
    这里显式把 WS_THICKFRAME / WS_MAXIMIZEBOX 置位并刷新非客户区，保证任何分辨率下都能拖边缩放。
    """
    u = _win_api()
    if u is None:
        return 0
    GWL_STYLE = -16
    WS_THICKFRAME = 0x00040000
    WS_MAXIMIZEBOX = 0x00020000
    SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_FRAMECHANGED = 0x0001, 0x0002, 0x0004, 0x0020
    n = 0
    for h in (handles if handles is not None else find_windows()) or []:
        try:
            style = u.GetWindowLongW(h, GWL_STYLE)
            want = style | WS_THICKFRAME | WS_MAXIMIZEBOX
            if want != style:
                u.SetWindowLongW(h, GWL_STYLE, want)
                u.SetWindowPos(h, 0, 0, 0, 0, 0,
                               SWP_NOSIZE | SWP_NOMOVE | SWP_NOZORDER | SWP_FRAMECHANGED)
            n += 1
        except Exception:
            pass
    return n


def fit_window(handles=None, css_w=1460, css_h=None):
    """把窗口物理尺寸对齐到设计宽度。

    Chromium 的 --window-size 在部分 DPI 组合下按物理像素解释，导致 CSS 视口只有
    1168px，而布局最小宽度更大，右侧（检查更新、主题按钮）被裁掉、表格挤成两行。
    这里按系统缩放把「设计宽度」换算成物理像素并居中摆放，保证 CSS 视口拿到完整宽度。
    """
    u = _win_api()
    if u is None:
        return 0
    try:
        import ctypes.wintypes as wt
    except Exception:
        return 0
    scale = _dpi_scale() or 1.0
    comp = 1.0 if dpi_aware() else scale      # 进程不感知 DPI 时，系统会再按 scale 缩一次
    l, t, w, h = _work_area()
    if comp != 1.0:                          # 逻辑坐标换算成物理像素后再做布局与居中
        l, t, w, h = int(l * comp), int(t * comp), int(w * comp), int(h * comp)
    want_w = int(css_w * scale)
    want_h = int((css_h or 920) * scale)
    want_w = max(900, min(want_w, w - 16))
    want_h = max(620, min(want_h, h - 16))
    x = l + max(0, (w - want_w) // 2)
    y = t + max(0, (h - want_h) // 2) - 6
    n = 0
    for hwnd in (handles if handles is not None else find_windows()) or []:
        try:
            u.SetWindowPos(hwnd, 0, int(x * comp), int(y * comp),
                           int(want_w * comp), int(want_h * comp),
                           0x0004 | 0x0010)   # SWP_NOZORDER | SWP_NOACTIVATE
            n += 1
        except Exception:
            pass
    return n


def maximize(handles=None):
    """首次把窗口铺满工作区：高 DPI 屏上窗口宽度不足时，右侧按钮会被裁掉。"""
    u = _win_api()
    if u is None:
        return 0
    n = 0
    for hwnd in (handles if handles is not None else find_windows()) or []:
        try:
            u.ShowWindow(hwnd, 3)
            n += 1
        except Exception:
            pass
    return n

def close_windows(handles):
    u = _win_api()
    if u is None:
        return
    for h in handles or []:
        try:
            u.PostMessageW(h, _WM_CLOSE, 0, 0)
        except Exception:
            pass



def dpi_aware():
    """让本进程按物理像素读写窗口矩形（打包版默认 DPI 不感知，尺寸会被系统缩水）。"""
    if os.name != "nt":
        return False
    try:
        import ctypes
        u = ctypes.windll.user32
        try:
            if hasattr(u, "SetProcessDpiAwarenessContext") and u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
                return True
        except Exception:
            pass
        return bool(u.SetProcessDPIAware())
    except Exception:
        return False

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


def _dpi_scale():
    """Chromium 的 --window-size / --window-position 用的是 DIP，不是物理像素。
    高 DPI（本机 125%）下若直接拿物理分辨率算，窗口会比屏幕大、右侧内容被裁掉。"""
    try:
        u = ctypes.windll.user32
        try:                                  # Win10 1703+：按监视器感知，GetDpiForSystem 才返回真实值
            u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except Exception:
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
            except Exception:
                u.SetProcessDPIAware()
        try:
            dpi = int(u.GetDpiForSystem())
        except Exception:
            dpi = 96
        if dpi <= 96:
            try:                              # 兜底：取屏幕 DC 的 LOGPIXELSX
                gdi = ctypes.windll.gdi32
                dc = u.GetDC(0)
                dpi = int(gdi.GetDeviceCaps(dc, 88))
                u.ReleaseDC(0, dc)
            except Exception:
                pass
        if dpi <= 0:
            dpi = 96
        return dpi / 96.0
    except Exception:
        return 1.0


def geometry():
    """返回窗口的 DIP 尺寸与位置。

    Chromium 的 --window-size/--window-position 按 DIP 解释，而 _work_area() 给的是
    物理像素（本机 125% 缩放下两者差 1.25 倍）。这里统一换算成 DIP，保证 CSS 视口
    能拿到 1460 左右的设计宽度，右侧按钮与统计卡不会被裁掉。
    """
    scale = _dpi_scale() or 1.0
    if scale <= 0:
        scale = 1.0
    l, t, w, h = _work_area()
    dw, dh = w / scale, h / scale
    width = int(max(900, min(1460, dw - 40)))
    height = int(max(700, min(940, dh - 40)))
    x = int(l / scale + max(0, (dw - width) // 2))
    y = int(t / scale + max(0, (dh - height) // 2) - 8)
    return width, height, x, y


def _own_window_pids(handles):
    """从本应用窗口句柄反查所属进程 PID（只认标题+类名命中的窗口）。

    用途：收尾时只关我们自己的窗口与它所属的浏览器进程，绝不按进程名去遍历
    整台机器上的 Edge / Chrome，更不会向用户日常浏览器的窗口发关闭指令。
    """
    u = _win_api()
    if u is None:
        return []
    pids = []
    for h in handles or []:
        try:
            pid = wt.DWORD(0)
            u.GetWindowThreadProcessId(int(h), ctypes.byref(pid))
            if pid.value:
                pids.append(int(pid.value))
        except Exception:
            pass
    return list(dict.fromkeys(pids))


def _terminate_pids(pids, wait=1.0):
    """只终止传入的、确属本应用自己的 PID，逐个失败静默跳过。"""
    u = _win_api()
    if u is None:
        return
    for pid in pids:
        try:
            h = u.OpenProcess(0x0001, False, pid)   # PROCESS_TERMINATE
            if h:
                try:
                    u.TerminateProcess(h, 0)
                finally:
                    u.CloseHandle(h)
        except Exception:
            pass


def launch(url, profile_dir, log=None):
    """起一个应用窗口，返回 Popen；浏览器缺失时返回 None。

    隔离口径（v3.2.1 加固）：
    - 专用 `--user-data-dir` 必须是绝对路径，且 `--profile-directory=Default`，
      与用户日常 Edge/Chrome 的默认配置完全分开，进程、Cookie、会话互不共享；
    - `--app=` 模式无地址栏 / 标签栏，窗口本身就是独立应用窗口；
    - 不传任何会把页面转发到已存在主浏览器的位置参数；
    - 启动失败（找不到浏览器）返回 None，由上层回退经典界面，绝不调用
      系统默认浏览器打开页面。
    """
    exe = find_browser()
    if not exe:
        return None
    w, h, x, y = geometry()
    try:
        os.makedirs(profile_dir, exist_ok=True)
    except Exception:
        pass
    prof_abs = os.path.abspath(profile_dir)
    args = [
        exe,
        "--app=" + url,
        "--user-data-dir=" + prof_abs,
        "--profile-directory=Default",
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
        "--disable-session-crashed-bubble",
    ]
    flags = 0
    if os.name == "nt":
        flags = 0x08000000  # CREATE_NO_WINDOW：不额外弹控制台
    if log:
        log.info("启动独立外壳：%s profile=%s", os.path.basename(exe), prof_abs)
    return subprocess.Popen(args, creationflags=flags)


def run(server, profile_dir, log=None):
    """把服务与窗口绑在一起跑，直到窗口关闭。

    判定口径：**窗口句柄**，不是浏览器进程。返回 None 表示找不到浏览器（调用方回退经典界面）。
    """
    def _log(msg, *a):
        if log:
            try:
                log.info(msg, *a)
            except Exception:
                pass

    dpi_aware()
    # 1) 上一轮服务还活着：直接把窗口指过去，不再起第二个后端
    old_port, old_token = _read_session()
    if old_port and server_alive(old_port, old_token):
        _log("复用已运行的服务：127.0.0.1:%d", old_port)
        launch("http://127.0.0.1:%d/?t=%s" % (old_port, old_token), profile_dir, log=log)
        deadline = time.time() + 12.0
        while time.time() < deadline:
            wins = find_windows()
            if wins:
                try:
                    enable_resize(wins)
                except Exception:
                    pass
                break
            time.sleep(0.4)
        return 0

    # 2) 上一轮窗口还留着但后端已死：先关掉，免得用户看到「读取失败」
    #    只关标题+类名命中本应用的窗口；不会碰用户日常浏览器的任何窗口。
    stale = find_windows()
    if stale:
        _log("关闭上一轮残留窗口 %d 个", len(stale))
        close_windows(stale)
        deadline = time.time() + 4.0
        while time.time() < deadline and find_windows():
            time.sleep(0.25)
        _terminate_pids(_own_window_pids(stale))

    port = server.start()
    _write_session(port, server.token)
    url = "http://127.0.0.1:%d/?t=%s" % (port, server.token)
    proc = launch(url, profile_dir, log=log)
    if proc is None:
        server.stop()
        _drop_session()
        return None

    seen = False
    gone = 0
    t0 = time.time()
    try:
        while True:
            wins = find_windows()
            if wins:
                if not seen:
                    _log("窗口已就绪，服务常驻（端口 %d）", port)
                    try:
                        enable_resize(wins)
                    except Exception:
                        pass
                seen = True
                gone = 0
            else:
                gone += 1
                if seen and gone >= 8:      # 连续约 5s 没有窗口 = 用户真的关了
                    _log("窗口已关闭，停止服务")
                    break
                if not seen and (time.time() - t0) > 20 and proc.poll() is not None:
                    _log("未出现窗口且浏览器进程已退出，回退经典界面")
                    break
                if not seen and (time.time() - t0) > 45:
                    _log("等待窗口超时，放弃外壳")
                    break
            time.sleep(0.6)
    except KeyboardInterrupt:
        pass
    finally:
        # 收尾只针对自己的窗口：先 WM_CLOSE，再只终止本应用窗口所属 PID。
        # 不去按 msedge.exe / chrome.exe 进程名遍历，避免误伤用户日常浏览器。
        try:
            own_wins = find_windows()
            close_windows(own_wins)
            time.sleep(0.6)
            _terminate_pids(_own_window_pids(own_wins))
        except Exception:
            pass
        try:
            if proc is not None and proc.poll() is None:
                proc.terminate()
        except Exception:
            pass
        server.stop()
        _drop_session()
    return proc.returncode
