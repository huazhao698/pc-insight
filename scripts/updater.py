"""在线更新：从 GitHub Releases 取最新版、校验哈希、原地热覆盖 exe。

设计边界（与 README「在线更新」一节一致）：
- 只认 **本仓库**（huazhao698/pc-insight）的正式 Release，不读任何第三方镜像；
- 版本号来自 release tag（`v2.6.10`），与程序内 `VERSION` 同格式比较，只有严格更高才算「有新版」；
- 下载到 `%TEMP%\\pcinsight_update` 先写 `.part`，校验「大小 + SHA256」通过才落盘，
  哈希来源优先用 GitHub 资产的 `digest` 字段，其次用 Release 说明里公布的哈希表；
- 热覆盖不借助批处理：Windows 允许重命名正在运行的可执行文件，所以先把自己改名成
  `PCInsight.exe.old`，再把新文件放到原路径，进程继续用旧文件跑完，下次启动即是新版；
  失败会自动回滚；备份在下次启动时清理；
- 校验失败、下载中断、没有 Release、限流等一律如实报错，不覆盖现有文件。
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime

REPO = "huazhao698/pc-insight"
API_LATEST = "https://api.github.com/repos/%s/releases/latest" % REPO
RELEASES_PAGE = "https://github.com/%s/releases" % REPO
ASSET_EXE = "PCInsight.exe"
ASSET_SETUP = "PCInsight-Setup.exe"

UA = {
    "User-Agent": "PCInsight-updater/1.0 (+https://github.com/%s)" % REPO,
    "Accept": "application/vnd.github+json",
}

TIMEOUT = 12
# 总时限不是「单次连接时限」：慢链路靠断点续传一点点攒，所以给到 5 分钟，
# 每轮读满 READ_TIMEOUT 没数据就换一次连接，已下的字节不丢。
DOWNLOAD_TIMEOUT = 300
READ_TIMEOUT = 25
DOWNLOAD_ATTEMPTS = 6
CHUNK = 256 * 1024
RETRIES = 3
RETRY_DELAY = 2.0
# 可选令牌：未认证请求 60 次/小时，同一出口 IP 很容易撞限流；给了令牌就是 5000 次/小时
TOKEN_ENVS = ("PCINSIGHT_GH_TOKEN", "GH_TOKEN", "GITHUB_TOKEN")
# 系统自带 curl.exe 兜底：个别网络下 Python 的 TLS 握手会被重置/超时，
# 而同一个地址用系统 curl 能过（2026-12-22 本机实测：urlopen 超时，curl/Invoke-WebRequest 正常）
CURL_FALLBACK = True
CURL = shutil.which("curl.exe") or shutil.which("curl") or ""


class UpdateError(Exception):
    """更新流程里的可解释失败：消息直接给用户看。"""


# ---------------------------------------------------------------- 版本号
def parse_version(text):
    """`v2.6.10` / `2.6.10.0` / `V2.6` / `PCInsight 2.6.10` → (2, 6, 10, 0)。

    解析不出数字时返回空元组，调用方据此判为「无法比较」。
    """
    m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?(?:\.(\d+))?", str(text or ""))
    if not m:
        return ()
    return tuple(int(g or 0) for g in m.groups())


def version_text(t):
    t = tuple(t or ())
    if not t:
        return ""
    return "v" + ".".join(str(x) for x in t[:3])


def is_newer(remote, local):
    """remote 是否严格高于 local；任一侧解析不出数字都返回 False（宁可不更新）。"""
    a, b = parse_version(remote), parse_version(local)
    if not a or not b:
        return False
    return a > b


# ---------------------------------------------------------------- 取最新 Release
def _open(url, timeout=TIMEOUT, headers=None):
    """统一的 urlopen 出口：测试里替换 updater._open 即可离线跑。

    走系统代理（Windows「Internet 选项」里的那条）：国内网络直连 github.com 常被重置，
    而系统代理通常已经能通。注意不能用 `urllib.request.getproxies()` —— 一旦环境里存在
    任何 `*_proxy` 变量，它就不再看注册表了（本机就被两个无关变量带偏过）。
    """
    req = urllib.request.Request(url, headers=headers or UA)
    proxy = system_proxy()
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        return opener.open(req, timeout=timeout)
    return urllib.request.urlopen(req, timeout=timeout)


_PROXY_CACHE = {}


def _parse_proxy_server(text):
    """`127.0.0.1:7897` / `http=1.2.3.4:80;https=1.2.3.4:443` → `http://1.2.3.4:443` 形式。"""
    text = str(text or "").strip()
    if not text:
        return ""
    if "=" in text:
        parts = {}
        for seg in text.split(";"):
            if "=" in seg:
                k, v = seg.split("=", 1)
                parts[k.strip().lower()] = v.strip()
        text = parts.get("https") or parts.get("http") or ""
    if not text:
        return ""
    if "://" not in text:
        text = "http://" + text
    return text


def system_proxy(force=False):
    """读 HKCU 的 Internet Settings，返回可用的代理 URL；没有或读不到返回空串。"""
    if "v" in _PROXY_CACHE and not force:
        return _PROXY_CACHE["v"]
    out = ""
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                             r"Software\Microsoft\Windows\CurrentVersion\Internet Settings")
        try:
            enabled, _ = winreg.QueryValueEx(key, "ProxyEnable")
            server, _ = winreg.QueryValueEx(key, "ProxyServer")
            if int(enabled or 0) == 1:
                out = _parse_proxy_server(server)
        finally:
            winreg.CloseKey(key)
    except Exception:
        out = ""
    _PROXY_CACHE["v"] = out
    return out


def _net_retry(fn, attempts=RETRIES, delay=RETRY_DELAY):
    """网络抖动重试：只对连接/超时类错误重试，HTTP 状态码类错误立刻抛（重试也没用）。"""
    last = None
    for i in range(max(1, attempts)):
        try:
            return fn()
        except urllib.error.HTTPError:
            raise
        except UpdateError:
            raise
        except (urllib.error.URLError, OSError) as e:
            last = e
            if i + 1 < attempts:
                time.sleep(delay * (i + 1))
    raise last


def auth_token():
    """可选：环境变量里给了 GitHub 令牌就用它（未认证 60 次/小时，够不着就限流）。

    只看环境变量，不落盘、不进配置、不回显；没给就走匿名请求。
    """
    for name in TOKEN_ENVS:
        val = (os.environ.get(name) or "").strip()
        if val:
            return val
    return ""


def _headers(extra=None):
    """请求头：默认 UA + 可选 Authorization；`extra` 里的同名键优先。"""
    out = dict(UA)
    tok = auth_token()
    if tok:
        out["Authorization"] = "Bearer " + tok
    if extra:
        out.update(extra)
    return out


def _read_json(url, timeout=TIMEOUT):
    try:
        with _net_retry(lambda: _open(url, timeout, headers=_headers())) as r:
            raw = r.read()
            if r.headers.get("Content-Encoding") == "gzip":
                import gzip
                import io
                raw = gzip.GzipFile(fileobj=io.BytesIO(raw)).read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise UpdateError("仓库还没有发布任何 Release（%s）" % RELEASES_PAGE)
        if e.code in (403, 429):
            reset = ""
            try:
                ts = int(e.headers.get("X-RateLimit-Reset") or 0)
                if ts:
                    reset = "，%s 后恢复" % datetime.fromtimestamp(ts).strftime("%H:%M")
            except Exception:
                pass
            raise UpdateError("GitHub 接口限流（HTTP %d）%s，请稍后再试%s"
                              % (e.code, reset, "" if auth_token() else
                                 "；也可设环境变量 GH_TOKEN 换成你自己的令牌（5000 次/小时）"))
        raise UpdateError("GitHub 接口返回 HTTP %d" % e.code)
    except urllib.error.URLError as e:
        raise UpdateError("连不上 GitHub（%s），检查网络或代理后重试" % (e.reason,))
    except OSError as e:
        raise UpdateError("连不上 GitHub（%s），检查网络或代理后重试" % (e,))
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except Exception:
        raise UpdateError("GitHub 返回内容不是合法 JSON")


def fetch_latest(timeout=TIMEOUT):
    """返回归一化的最新 release 描述。"""
    data = _read_json(API_LATEST, timeout)
    if not isinstance(data, dict):
        raise UpdateError("GitHub 返回结构异常")
    tag = str(data.get("tag_name") or data.get("name") or "")
    if parse_version(tag) == ():
        raise UpdateError("最新 Release 没有可识别的版本号（tag=%r）" % tag)
    assets = []
    for a in data.get("assets") or []:
        if not isinstance(a, dict):
            continue
        assets.append({
            "name": str(a.get("name") or ""),
            "size": int(a.get("size") or 0),
            "url": str(a.get("browser_download_url") or a.get("url") or ""),
            "digest": str(a.get("digest") or ""),
            "download_count": int(a.get("download_count") or 0),
        })
    return {
        "tag": tag,
        "version": version_text(parse_version(tag)),
        "name": str(data.get("name") or ""),
        "body": str(data.get("body") or ""),
        "html_url": str(data.get("html_url") or RELEASES_PAGE),
        "published_at": str(data.get("published_at") or ""),
        "prerelease": bool(data.get("prerelease")),
        "assets": assets,
    }


def select_asset(release, name=ASSET_EXE):
    for a in release.get("assets") or []:
        if a.get("name") == name:
            return a
    names = ", ".join(a.get("name", "") for a in release.get("assets") or []) or "无附件"
    raise UpdateError("最新 Release 里没有 %s（附件：%s）" % (name, names))


# ---------------------------------------------------------------- 哈希
def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            buf = f.read(CHUNK)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


def parse_body_hashes(body):
    """从 Release 说明的下载表里取 `文件名 -> sha256`。

    只认「同一行同时出现文件名与 64 位十六进制」，避免把说明里的其他哈希串当附件哈希。
    """
    out = {}
    for line in str(body or "").splitlines():
        if "|" not in line:
            continue
        m = re.search(r"(PCInsight(?:-Setup)?\.exe)", line)
        h = re.search(r"\b([0-9a-fA-F]{64})\b", line)
        if m and h:
            out[m.group(1)] = h.group(1).lower()
    return out


def expected_sha256(release, asset):
    """返回 (哈希, 来源说明)；没有可信哈希时返回 ("", "")。"""
    digest = str(asset.get("digest") or "")
    if digest.lower().startswith("sha256:"):
        val = digest.split(":", 1)[1].strip().lower()
        if re.fullmatch(r"[0-9a-f]{64}", val):
            return val, "asset.digest"
    body = parse_body_hashes(release.get("body"))
    name = asset.get("name") or ""
    if body.get(name):
        return body[name], "release.body"
    return "", ""


# ---------------------------------------------------------------- 下载
def update_dir():
    base = os.environ.get("TEMP") or tempfile.gettempdir()
    return os.path.join(base, "pcinsight_update")


def download(url, dest, expected="", size=0, progress=None, timeout=DOWNLOAD_TIMEOUT,
             attempts=DOWNLOAD_ATTEMPTS):
    """下载到 dest（先写 .part），校验大小与 SHA256，通过后才 rename 到位。

    慢链路是常态（本机实测过 1 KB/s）：所以**断点续传**——每次只补剩下的字节，
    单次连接 READ_TIMEOUT 秒没动静就换一条连接续上，已下部分不丢；总时限 timeout
    是硬上限。urllib 反复失败再交给系统 curl.exe 续传兜底。
    校验不通过一律丢弃 .part，不动现有文件。
    """
    if not url:
        raise UpdateError("下载地址为空")
    os.makedirs(os.path.dirname(os.path.abspath(dest)) or ".", exist_ok=True)
    part = dest + ".part"
    total = int(size or 0)
    cb = progress or (lambda done, all_: None)
    deadline = time.monotonic() + max(30, int(timeout))

    if total and os.path.exists(part) and os.path.getsize(part) > total:
        _silent_remove(part)          # 比目标还大，肯定是脏半成品

    last = None
    streamed = False
    for attempt in range(max(1, int(attempts))):
        have = os.path.getsize(part) if os.path.exists(part) else 0
        if total and have == total:
            streamed = True
            break
        if time.monotonic() >= deadline:
            last = last or OSError("下载超时")
            break
        try:
            _stream_once(url, part, total, cb, deadline)
            last = None
            streamed = True
            if not total:              # 不知道目标大小，读到流结束就算完
                break
        except urllib.error.HTTPError as e:
            if e.code == 416:          # Range 越界：半成品作废，下一轮从头发
                _silent_remove(part)
                last = e
                streamed = False
                continue
            _silent_remove(part)
            raise UpdateError("下载失败：HTTP %d" % e.code)
        except (urllib.error.URLError, OSError, ValueError) as e:
            last = e
            streamed = False
            if attempt + 1 < int(attempts):
                time.sleep(RETRY_DELAY)
            continue

    have = os.path.getsize(part) if os.path.exists(part) else 0
    if not streamed or (total and have < total):
        # 直连没攒够：交给 curl 续传（同一个 .part，接着下）
        if CURL_FALLBACK and CURL:
            try:
                _curl_download(url, part, timeout, total=total)
                last = None
            except UpdateError as e:
                raise UpdateError("%s（直连失败：%s）" % (e, last or "未完成"))
        elif have:
            raise UpdateError("下载不完整：%d / %d 字节（%s；半成品已保留，重试可续传）"
                              % (have, total or 0, last or "连接中断"))
        else:
            raise UpdateError("下载失败：%s" % (last or "连接中断"))

    real_size = os.path.getsize(part)
    if size and real_size != size:
        _silent_remove(part)
        raise UpdateError("下载不完整：%d / %d 字节" % (real_size, size))
    got = sha256_file(part)
    if expected and got != expected.lower():
        _silent_remove(part)
        raise UpdateError("SHA256 不一致，已丢弃（期望 %s，实际 %s）" % (expected[:16], got[:16]))
    os.replace(part, dest)
    return {"path": dest, "bytes": real_size, "sha256": got,
            "verified": bool(expected), "expected": expected.lower()}


def _stream_once(url, part, total, cb, deadline, timeout=READ_TIMEOUT):
    """一条连接上把 .part 补到尽可能满：有半成品就带 Range，服务端不认 Range 就从头来。"""
    have = os.path.getsize(part) if os.path.exists(part) else 0
    headers = _headers({"Accept": "application/octet-stream"})
    if have:
        headers["Range"] = "bytes=%d-" % have
    with _open(url, timeout, headers=headers) as r:
        # 服务端回了整包（200）而不是续传（206）：这次的数据要从头写。
        # 注意不能「先清空再读」——万一这条连接一个字节都没给，清空就等于白白丢掉已下的部分。
        restart = bool(have) and getattr(r, "status", 200) != 206
        cl = int(r.headers.get("Content-Length") or 0)
        done = 0 if restart else have
        want = total or ((cl if restart else done + cl) if cl else 0)
        if cb:
            try:
                cb(done, want)
            except Exception:
                pass
        f = None
        try:
            while True:
                if deadline and time.monotonic() >= deadline:
                    raise OSError("下载超时")
                buf = r.read(CHUNK)
                if not buf:
                    break
                if f is None:
                    f = open(part, "wb" if restart else "ab")
                f.write(buf)
                done += len(buf)
                if cb:
                    try:
                        cb(done, want)
                    except Exception:
                        pass
        finally:
            if f is not None:
                f.close()


def _curl_download(url, part, timeout=DOWNLOAD_TIMEOUT, total=0):
    """用系统 curl.exe 续传到 part：跟随跳转、限速保护、失败重试、失败不留下半截文件。"""
    if not CURL:
        raise UpdateError("下载失败，系统也没有 curl 可兜底")
    have = os.path.getsize(part) if os.path.exists(part) else 0
    if total and have >= total:
        return part
    base = [CURL, "-L", "--fail", "--silent", "--show-error",
            "--retry", "2", "--retry-delay", "2",
            "--connect-timeout", "20", "--max-time", str(int(timeout)),
            # 卡成 1 KB/s 时别干等：30 秒低于 2 KB/s 就断，交给外层续传
            "--speed-limit", "2048", "--speed-time", "30",
            "-A", UA["User-Agent"]]
    proxy = system_proxy()
    if proxy:
        # curl 不读 Windows 的 Internet Settings，得显式把系统代理递过去
        base += ["--proxy", proxy]
    for resume in ([True, False] if have else [False]):
        cmd = list(base)
        if resume:
            cmd += ["-C", "-"]
        cmd += ["-o", part, url]
        try:
            p = subprocess.run(cmd, capture_output=True, timeout=timeout + 60,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception as e:
            raise UpdateError("curl 兜底下载失败：%s" % (e,))
        if p.returncode == 0 and os.path.isfile(part) and os.path.getsize(part) > 0:
            return part
        if resume:
            _silent_remove(part)      # 服务端不认 Range（退出码 33），清掉重下一次
            continue
        err = (p.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        _silent_remove(part)
        raise UpdateError("curl 兜底下载失败（退出码 %s%s）"
                          % (p.returncode, "：" + err[-1] if err else ""))
    raise UpdateError("curl 兜底下载失败")


# ---------------------------------------------------------------- 热覆盖
def _silent_remove(path):
    try:
        if path and os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


def _old_backups(exe_path):
    d = os.path.dirname(os.path.abspath(exe_path))
    name = os.path.basename(exe_path) + ".old"
    out = []
    try:
        for n in os.listdir(d):
            if n == name or n.startswith(name + "."):
                out.append(os.path.join(d, n))
    except OSError:
        pass
    return out


def cleanup_old(exe_path):
    """启动时清理上一轮留下的备份与半成品；正被占用（旧进程还没退）时跳过，不报错。"""
    removed = []
    targets = _old_backups(exe_path)
    stage = os.path.abspath(exe_path) + ".new"
    if os.path.exists(stage):
        targets.append(stage)
    for p in targets:
        try:
            os.remove(p)
            removed.append(p)
        except OSError:
            continue
    return removed


def apply_hot_update(exe_path, new_file):
    """把 new_file 覆盖到 exe_path，正在运行也安全。

    原理：Windows 禁止删除/覆盖运行中的 exe，但允许重命名；
    因此先把自己改名成 `PCInsight.exe.old`，再把新文件放到原路径，失败自动回滚。
    新文件先在程序目录落成 `PCInsight.exe.new` 再 rename，这样下载目录在别的盘也能覆盖。
    """
    exe_path = os.path.abspath(exe_path)
    new_file = os.path.abspath(new_file)
    if not os.path.isfile(new_file):
        raise UpdateError("待替换文件不存在：%s" % new_file)
    if os.path.getsize(new_file) <= 0:
        raise UpdateError("待替换文件为空：%s" % new_file)
    if not os.path.isfile(exe_path):
        # 目标目录还没有程序（`--dir` 指到空目录）：直接放一份过去，没有可回滚的旧文件
        try:
            os.makedirs(os.path.dirname(exe_path) or ".", exist_ok=True)
            shutil.copyfile(new_file, exe_path)
        except OSError as e:
            raise UpdateError("无法写入目标目录（%s）" % (e,))
        return {"ok": True, "exe": exe_path, "backup": "",
                "bytes": os.path.getsize(exe_path), "sha256": sha256_file(exe_path)}

    stage = exe_path + ".new"
    try:
        _silent_remove(stage)
        shutil.copyfile(new_file, stage)
    except OSError as e:
        _silent_remove(stage)
        raise UpdateError("无法写入程序目录（%s）。安装版装在被保护的目录时，"
                          "请用管理员身份运行或改到用户目录" % (e,))

    backup = exe_path + ".old"
    # 上一轮备份若还占着（旧进程未退），换一个带时间戳的名字，绝不为了腾位置删新文件
    if os.path.exists(backup) and not _silent_remove_ok(backup):
        backup = "%s.%s" % (backup, time.strftime("%Y%m%d%H%M%S"))

    try:
        os.replace(exe_path, backup)
    except OSError as e:
        _silent_remove(stage)
        raise UpdateError("无法重命名正在运行的程序（%s）" % (e,))
    try:
        os.replace(stage, exe_path)
    except OSError as e:
        try:
            os.replace(backup, exe_path)      # 回滚：原文件放回去
        except OSError:
            pass
        _silent_remove(stage)
        raise UpdateError("写入新版本失败（%s），已回滚" % (e,))
    return {"ok": True, "exe": exe_path, "backup": backup,
            "bytes": os.path.getsize(exe_path), "sha256": sha256_file(exe_path)}


def _silent_remove_ok(path):
    try:
        os.remove(path)
        return True
    except OSError:
        return False


# ---------------------------------------------------------------- 组合流程
def current_exe():
    """打包运行时返回自身 exe 路径；源码运行返回空串（源码不该被热覆盖）。"""
    if getattr(sys, "frozen", False):
        return os.path.abspath(sys.executable)
    return ""


def file_version(path):
    """读 PE 版本资源里的 FileVersion（如 `2.6.9.0`）；读不到返回 None。

    为什么需要：`--update --dir <别的安装目录>` 是在「用新版去更新另一份副本」，
    要不要更新得看**被替换的那个文件**的版本。若拿当前进程的版本当基准，
    新版程序会认为目标目录也是新版，于是永远跳过（这是 2026-12-22 实测到的缺陷）。
    """
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        return None
    try:
        import ctypes
        from ctypes import wintypes
    except Exception:
        return None
    try:
        ver = ctypes.windll.version
        size = ver.GetFileVersionInfoSizeW(path, None)
        if not size:
            return None
        buf = ctypes.create_string_buffer(size)
        if not ver.GetFileVersionInfoW(path, 0, size, buf):
            return None
        ptr = ctypes.c_void_p()
        length = wintypes.UINT()
        if not ver.VerQueryValueW(buf, "\\VarFileInfo\\Translation",
                                  ctypes.byref(ptr), ctypes.byref(length)):
            return None
        pair = ctypes.cast(ptr, ctypes.POINTER(wintypes.WORD))
        sub = "\\StringFileInfo\\%04x%04x\\FileVersion" % (pair[0], pair[1])
        if not ver.VerQueryValueW(buf, sub, ctypes.byref(ptr), ctypes.byref(length)):
            return None
        text = ctypes.wstring_at(ptr, length.value).strip("\x00 \t\r\n")
        return text or None
    except Exception:
        return None


def version_of_target(exe_path, fallback):
    """被替换文件的版本：能读出 PE 版本就用它，读不出退回调用方给的版本。"""
    if not exe_path:
        return fallback
    try:
        same = (os.path.normcase(os.path.abspath(exe_path))
                == os.path.normcase(current_exe() or "\x00"))
    except Exception:
        same = False
    if same:
        return fallback
    fv = file_version(exe_path)
    if fv and parse_version(fv):
        return "v" + fv.lstrip("vV")
    return fallback


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def check(current_version, timeout=TIMEOUT, with_asset=False):
    """只查不下载：返回结构化结果，异常转成 ok=False。

    `with_asset=True` 时即使「已是最新」也把资产信息带上——`--dir` 指向空目录时
    要直接装一份，用得上。
    """
    res = {"ok": False, "current": current_version, "checked_at": _now(),
           "latest": "", "newer": False, "asset": None, "hash_source": "",
           "url": RELEASES_PAGE, "message": ""}
    try:
        rel = fetch_latest(timeout)
    except UpdateError as e:
        res["message"] = str(e)
        return res
    res.update({"latest": rel["version"], "tag": rel["tag"], "url": rel["html_url"],
                "published_at": rel["published_at"], "name": rel["name"]})
    if not is_newer(rel["version"], current_version):
        res["ok"] = True
        res["message"] = "已是最新 %s" % version_text(parse_version(current_version))
        if not with_asset:
            return res
    try:
        asset = select_asset(rel, ASSET_EXE)
    except UpdateError as e:
        res["message"] = str(e)
        return res
    sha, source = expected_sha256(rel, asset)
    res.update({"ok": True, "newer": True, "asset": asset, "hash": sha,
                "hash_source": source,
                "message": "发现新版本 %s（当前 %s）" % (
                    rel["version"], version_text(parse_version(current_version)))})
    return res


def update(current_version, exe_path, progress=None, timeout=TIMEOUT,
           keep_download=False):
    """查 + 下载 + 校验 + 热覆盖，一条路走完；任何一步失败都抛 UpdateError。

    `current_version` 只在被替换的就是当前进程自己时使用；`--dir` 指向别的目录时，
    基准版本改读那个文件自己的 PE 版本（否则会出现「新版去更新旧副本，却自称已是最新」）。
    """
    target_missing = bool(exe_path) and not os.path.isfile(exe_path)
    base = version_of_target(exe_path, current_version)
    res = check(base, timeout, with_asset=target_missing)
    if not res["ok"]:
        raise UpdateError(res["message"])
    if not res["newer"] and not target_missing:
        return {"ok": True, "updated": False, "current": base,
                "latest": res["latest"], "message": res["message"]}
    if not exe_path:
        raise UpdateError("当前是源码运行，没有可覆盖的 exe；请用安装版或 --dir 指定目标")
    asset = res["asset"]
    dest = os.path.join(update_dir(), "%s-%s" % (res["latest"].replace("/", "_"),
                                                 asset["name"]))
    dl = download(asset["url"], dest, res.get("hash") or "", asset.get("size") or 0,
                  progress=progress)
    applied = apply_hot_update(exe_path, dl["path"])
    if not keep_download:
        _silent_remove(dl["path"])
    return {"ok": True, "updated": True, "from": base if not target_missing else "",
            "to": res["latest"],
            "exe": applied["exe"], "backup": applied["backup"],
            "bytes": applied["bytes"], "sha256": applied["sha256"],
            "verified": dl["verified"], "hash_source": res.get("hash_source") or "",
            "url": res.get("url"),
            "message": ("已安装 %s 到空目录" if target_missing else "已更新到 %s，重启程序生效")
                       % res["latest"]}


def restart(exe_path):
    """换成新文件后拉起新进程；--windowed 打包无控制台，直接 Popen 即可。"""
    try:
        subprocess.Popen([exe_path], cwd=os.path.dirname(os.path.abspath(exe_path)) or None,
                         close_fds=True)
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- 命令行
def _opt(argv, name, default=None):
    """取 `--name value` 的值；没有则返回 default。"""
    if name in argv:
        i = argv.index(name)
        if i + 1 < len(argv):
            return argv[i + 1]
    return default


def _has(argv, name):
    return name in argv


def _write_json(path, data):
    if not path:
        return
    try:
        os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def _say(msg):
    try:
        print(msg)
        sys.stdout.flush()
    except Exception:
        pass


def cli_check(argv, current_version):
    """`--check-update [--json <file>]`：0 = 已是最新，3 = 有新版，1 = 失败。"""
    res = check(current_version)
    _write_json(_opt(argv, "--json"), res)
    if not res["ok"]:
        _say("检查更新失败：%s" % res["message"])
        return 1
    if res["newer"]:
        a = res.get("asset") or {}
        _say("发现新版本 %s（当前 %s）· %s · %.1f MB · 哈希来源 %s" % (
            res["latest"], res["current"], a.get("name"), (a.get("size") or 0) / 1048576.0,
            res.get("hash_source") or "无"))
        _say("更新：PCInsight.exe --update --yes")
        return 3
    _say("%s（当前 %s）" % (res["message"], current_version))
    return 0


def cli_update(argv, current_version):
    """`--update [--dir <安装目录>] [--yes] [--no-restart] [--json <file>]`。"""
    exe = current_exe()
    target_dir = _opt(argv, "--dir")
    if target_dir:
        exe = os.path.join(os.path.abspath(target_dir), ASSET_EXE)
    if not _has(argv, "--yes"):
        _say("未带 --yes，只做检查；确认更新请加 --yes")
        return cli_check(argv, current_version)

    def prog(done, total):
        if total:
            sys.stderr.write("\r下载 %d%% (%d/%d)" % (done * 100 // total, done, total))
            sys.stderr.flush()

    try:
        res = update(current_version, exe, progress=prog)
    except UpdateError as e:
        _write_json(_opt(argv, "--json"), {"ok": False, "message": str(e), "at": _now()})
        _say("更新失败：%s" % e)
        return 1
    _write_json(_opt(argv, "--json"), res)
    if not res["updated"]:
        _say("%s（当前 %s）" % (res["message"], current_version))
        return 0
    _say("已更新到 %s：%s（%d 字节，%s）" % (
        res["to"], res["exe"], res["bytes"], res["sha256"][:16]))
    if not _has(argv, "--no-restart") and res["exe"] != current_exe():
        restart(res["exe"])
    return 0
