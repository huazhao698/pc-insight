# -*- coding: utf-8 -*-
"""淘宝 / 京东 扫码登录：拉起独立 Edge profile，用户自己扫码，凭据留在这台机器。

设计原则（与项目整体口径一致）
----------------------------
1. **凭据不外流**：登录发生在用户自己的浏览器窗口里，Cookie 只存在本机
   `%APPDATA%\\pc_config_helper\\browser\\<site>` 这个专用 profile 中；
   本模块只额外落一份「登录状态快照」（站点、登录时间、命中的凭据名），
   用 Windows DPAPI（当前用户作用域）加密后存 `sessions\\<site>.bin`，
   换机器/换用户都解不开。
2. **不碰交易**：只读搜索页；不下单、不加购、不评价、不聊天。抓取实现见
   `fetch_shop.py`，本模块只管登录态。
3. **可测**：站点判定、Cookie 过滤、登录标记判定都是纯函数；DPAPI 往返在
   Windows 上可直接单测。

注意：这里**不导出 Cookie 去做 urllib 请求**。淘宝搜索页是前端渲染、京东会拦
未登录请求，导出也没用；真正的取价走 `browser_cdp` 让浏览器自己渲染。
"""
import ctypes
import ctypes.wintypes as wintypes
import json
import os
import shutil
import time
from datetime import datetime

try:
    from core.contract import get_logger
except Exception:
    import logging

    def get_logger():
        return logging.getLogger("pc_config_helper")

LOG = get_logger()

APP_DATA = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"),
                        "pc_config_helper")
PROFILE_ROOT = os.path.join(APP_DATA, "browser")
SESSION_DIR = os.path.join(APP_DATA, "sessions")

SITES = {
    "taobao": {
        "label": "淘宝",
        "login_url": "https://login.taobao.com/member/login.jhtml"
                     "?from=taobaoindex&f=top&style=&sub=",
        "home": "https://www.taobao.com",
        "domains": ("taobao.com", "tmall.com"),
        # unb = 登录用户数字 ID，只有登录后才下发；cookie2 也是登录态标志
        "marks": ("unb", "cookie2"),
    },
    "jd": {
        "label": "京东",
        "login_url": "https://passport.jd.com/new/login.aspx",
        "home": "https://www.jd.com",
        "domains": ("jd.com",),
        # thor = 登录令牌，pin = 用户名；两者齐备才算登录
        "marks": ("thor", "pin"),
    },
}


def site_label(site):
    return (SITES.get(site) or {}).get("label", site)


def profile_dir(site):
    return os.path.join(PROFILE_ROOT, site)


def session_path(site):
    return os.path.join(SESSION_DIR, "%s.bin" % site)


# --------------------------------------------------------------------------- #
# Windows DPAPI：用当前用户凭据加密，落盘后别的账户/机器解不开
# --------------------------------------------------------------------------- #
class _BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data):
    buf = ctypes.create_string_buffer(data, len(data))
    return _BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def _crypt(protect, data):
    if os.name != "nt":
        raise OSError("DPAPI 仅在 Windows 可用")
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    blob_in, keep = _blob(data)
    blob_out = _BLOB()
    desc = ctypes.c_wchar_p("pc-insight session")
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    if protect:
        ok = fn(ctypes.byref(blob_in), desc, None, None, None, 0x1,
                ctypes.byref(blob_out))
    else:
        ok = fn(ctypes.byref(blob_in), None, None, None, None, 0x1,
                ctypes.byref(blob_out))
    del keep
    if not ok:
        raise OSError("DPAPI 调用失败（错误码 %s）" % ctypes.get_last_error())
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def dpapi_protect(data):
    return _crypt(True, data)


def dpapi_unprotect(data):
    return _crypt(False, data)


# --------------------------------------------------------------------------- #
# Cookie 判定（纯函数，可离线测）
# --------------------------------------------------------------------------- #
def _norm_domain(d):
    d = (d or "").strip().lower()
    return d[1:] if d.startswith(".") else d


def filter_cookies(cookies, domains):
    """按域过滤 Cookie：域名等于或以「.域名」结尾都算本站。"""
    want = tuple(_norm_domain(x) for x in domains)
    out = []
    for c in cookies or []:
        d = _norm_domain(c.get("domain"))
        if any(d == w or d.endswith("." + w) for w in want):
            if c.get("name"):
                out.append(c)
    return out


def cookie_names(cookies):
    return {str(c.get("name")) for c in cookies or []}


def login_marks_hit(site, cookies):
    """返回命中的标记名列表；全部命中才算登录。"""
    marks = (SITES.get(site) or {}).get("marks") or ()
    got = cookie_names(cookies)
    return [m for m in marks if m in got]


def is_logged_in(site, cookies):
    marks = (SITES.get(site) or {}).get("marks") or ()
    return bool(marks) and set(marks).issubset(cookie_names(cookies))


# --------------------------------------------------------------------------- #
# 会话快照
# --------------------------------------------------------------------------- #
def save_session(site, payload):
    """加密保存登录快照（不存 Cookie 值，只存状态与时间）。"""
    os.makedirs(SESSION_DIR, exist_ok=True)
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    data = dpapi_protect(raw)
    tmp = session_path(site) + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, session_path(site))


def load_session(site):
    """读回登录快照；文件缺失/解不开（换了用户或机器）都返回 None。"""
    p = session_path(site)
    if not os.path.isfile(p):
        return None
    try:
        with open(p, "rb") as f:
            return json.loads(dpapi_unprotect(f.read()).decode("utf-8"))
    except Exception:
        LOG.warning("登录快照读取失败（可能换了 Windows 用户），按未登录处理", exc_info=True)
        return None


def clear_session(site, remove_profile=True):
    """退出登录：删快照；默认连专用 profile 一起删（浏览器历史/缓存/凭据全清）。"""
    for p in (session_path(site), session_path(site) + ".tmp"):
        try:
            if os.path.isfile(p):
                os.remove(p)
        except Exception:
            LOG.warning("删除登录快照失败: %s", p, exc_info=True)
    if remove_profile:
        d = profile_dir(site)
        if os.path.isdir(d):
            try:
                shutil.rmtree(d, ignore_errors=True)
            except Exception:
                LOG.warning("删除浏览器 profile 失败: %s", d, exc_info=True)


def status(site):
    """界面用的登录态：{'site','label','logged_in','saved_at','reason'}"""
    s = load_session(site)
    logged = bool(s and s.get("logged_in"))
    return {
        "site": site,
        "label": site_label(site),
        "logged_in": logged,
        "saved_at": (s or {}).get("saved_at", ""),
        "marks": (s or {}).get("marks", []),
        "reason": "" if logged else "未登录",
    }


# --------------------------------------------------------------------------- #
# 登录流程
# --------------------------------------------------------------------------- #
def _all_cookies(cdp):
    """浏览器级取全部 Cookie。Storage.getCookies 在 Chrome/Edge 110+ 可用；
    老版本回退 Network.getAllCookies。"""
    for method in ("Storage.getCookies", "Network.getAllCookies"):
        try:
            r = cdp.call(method, {}, timeout=15)
            cookies = r.get("cookies")
            if isinstance(cookies, list):
                return cookies
        except Exception:
            continue
    return []


def open_login(site, timeout=300.0, stop=None, on_progress=None, browser_factory=None):
    """打开登录窗口并等待用户扫码。

    - 返回 {'ok': bool, 'site': str, 'reason': str, 'cookies': n}
    - 超时/被停止时窗口保留（用户可能还想继续扫），不强制关闭
    - 浏览器进程由调用方持有（返回在 'browser' 里，便于界面在退出时收掉）
    """
    if site not in SITES:
        return {"ok": False, "site": site, "reason": "未知站点"}
    from browser_cdp import Browser

    cfg = SITES[site]
    factory = browser_factory or Browser
    try:
        br = factory(profile_dir(site), start_url=cfg["login_url"])
    except Exception as e:
        return {"ok": False, "site": site, "reason": "浏览器启动失败：%s" % e}

    deadline = time.time() + timeout
    last_hit = []
    try:
        while time.time() < deadline:
            if stop is not None and stop.is_set():
                return {"ok": False, "site": site, "reason": "已取消", "browser": br}
            if not br.alive():
                return {"ok": False, "site": site, "reason": "登录窗口已被关闭", "browser": br}
            try:
                cdp = br.browser_cdp(timeout=10)
                try:
                    cookies = filter_cookies(_all_cookies(cdp), cfg["domains"])
                finally:
                    cdp.close()
            except Exception:
                cookies = []
            last_hit = login_marks_hit(site, cookies)
            if on_progress:
                try:
                    on_progress(site, len(cookies), last_hit)
                except Exception:
                    pass
            if is_logged_in(site, cookies):
                save_session(site, {
                    "site": site,
                    "logged_in": True,
                    "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
                    "marks": last_hit,
                    "cookie_count": len(cookies),
                })
                return {"ok": True, "site": site, "reason": "",
                        "cookies": len(cookies), "browser": br}
            time.sleep(2.0)
        return {"ok": False, "site": site,
                "reason": "等待扫码超时（%d 秒），登录窗口已关闭，请重新点登录并在窗口里扫码" % int(timeout),
                "browser": br}
    except Exception as e:
        LOG.exception("登录流程异常")
        return {"ok": False, "site": site, "reason": str(e), "browser": br}


def logged_in_sites():
    """当前已保存登录态的站点列表（供抓取器决定抓哪几站）。"""
    return [s for s in SITES if status(s).get("logged_in")]
