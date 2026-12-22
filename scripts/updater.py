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
DOWNLOAD_TIMEOUT = 120
CHUNK = 256 * 1024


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
    """统一的 urlopen 出口：测试里替换 updater._open 即可离线跑。"""
    req = urllib.request.Request(url, headers=headers or UA)
    return urllib.request.urlopen(req, timeout=timeout)


def _read_json(url, timeout=TIMEOUT):
    try:
        with _open(url, timeout) as r:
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
            raise UpdateError("GitHub 接口限流（HTTP %d）%s，请稍后再试" % (e.code, reset))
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


def download(url, dest, expected="", size=0, progress=None, timeout=DOWNLOAD_TIMEOUT):
    """下载到 dest（先写 .part），校验大小与 SHA256，通过后才 rename 到位。"""
    if not url:
        raise UpdateError("下载地址为空")
    os.makedirs(os.path.dirname(os.path.abspath(dest)) or ".", exist_ok=True)
    part = dest + ".part"
    done = 0
    try:
        with _open(url, timeout, headers={"User-Agent": UA["User-Agent"],
                                          "Accept": "application/octet-stream"}) as r:
            total = int(r.headers.get("Content-Length") or size or 0)
            with open(part, "wb") as f:
                while True:
                    buf = r.read(CHUNK)
                    if not buf:
                        break
                    f.write(buf)
                    done += len(buf)
                    if progress:
                        try:
                            progress(done, total)
                        except Exception:
                            pass
    except UpdateError:
        _silent_remove(part)
        raise
    except urllib.error.HTTPError as e:
        _silent_remove(part)
        raise UpdateError("下载失败：HTTP %d" % e.code)
    except (urllib.error.URLError, OSError) as e:
        _silent_remove(part)
        raise UpdateError("下载失败：%s" % (e,))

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
    if not os.path.isfile(exe_path):
        raise UpdateError("目标程序不存在：%s" % exe_path)
    if os.path.getsize(new_file) <= 0:
        raise UpdateError("待替换文件为空：%s" % new_file)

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


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def check(current_version, timeout=TIMEOUT):
    """只查不下载：返回结构化结果，异常转成 ok=False。"""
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
    """查 + 下载 + 校验 + 热覆盖，一条路走完；任何一步失败都抛 UpdateError。"""
    res = check(current_version, timeout)
    if not res["ok"]:
        raise UpdateError(res["message"])
    if not res["newer"]:
        return {"ok": True, "updated": False, "current": current_version,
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
    return {"ok": True, "updated": True, "from": current_version, "to": res["latest"],
            "exe": applied["exe"], "backup": applied["backup"],
            "bytes": applied["bytes"], "sha256": applied["sha256"],
            "verified": dl["verified"], "hash_source": res.get("hash_source") or "",
            "url": res.get("url"), "message": "已更新到 %s，重启程序生效" % res["latest"]}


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
