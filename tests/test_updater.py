# -*- coding: utf-8 -*-
"""在线更新（updater）的测试。

全部离线：GitHub 接口与资产下载都被替换成固定响应，文件操作在临时目录里做。
真实的「覆盖正在运行的 exe」由发版后的端到端实测覆盖（见 CHANGELOG 第十六/十七次构建），
单元测试锁的是版本比较、资产/哈希选择、校验失败不改文件、以及原地热覆盖的顺序与回滚。
"""
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))

import updater  # noqa: E402

OLD_BYTES = b"MZ-old-build-2.6.9"
NEW_BYTES = b"MZ-new-build-2.6.10" + b"\x00" * 32
NEW_SHA = hashlib.sha256(NEW_BYTES).hexdigest()


class _Resp:
    """最小可用的 http 响应替身：read(n) 分块吐字节，headers 是普通 dict。"""

    def __init__(self, data, headers=None):
        self._buf = io.BytesIO(data)
        self.headers = headers or {}

    def read(self, n=-1):
        return self._buf.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _release(tag="v2.6.10", size=None, digest="digest", body="", url="https://example.invalid/x"):
    return {
        "tag": tag, "version": updater.version_text(updater.parse_version(tag)),
        "name": "test release", "body": body, "html_url": "https://example.invalid/rel",
        "published_at": "2026-12-22T00:00:00Z", "prerelease": False,
        "assets": [{"name": updater.ASSET_EXE, "size": size if size is not None else len(NEW_BYTES),
                    "url": url, "digest": ("sha256:" + NEW_SHA) if digest == "digest" else (digest or ""),
                    "download_count": 3}],
    }


class VersionTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(updater.parse_version("v2.6.10"), (2, 6, 10, 0))
        self.assertEqual(updater.parse_version("2.6.9.0"), (2, 6, 9, 0))
        self.assertEqual(updater.parse_version("V2.6"), (2, 6, 0, 0))
        self.assertEqual(updater.parse_version("电脑智评 2.6.10 安装程序"), (2, 6, 10, 0))
        self.assertEqual(updater.parse_version("nightly"), ())

    def test_version_text(self):
        self.assertEqual(updater.version_text((2, 6, 10, 0)), "v2.6.10")
        self.assertEqual(updater.version_text(()), "")

    def test_is_newer(self):
        self.assertTrue(updater.is_newer("v2.6.10", "v2.6.9"))
        self.assertTrue(updater.is_newer("v2.7.0", "v2.6.99"))
        self.assertFalse(updater.is_newer("v2.6.9", "v2.6.9"))
        self.assertFalse(updater.is_newer("v2.6.9", "v2.6.10"))
        self.assertFalse(updater.is_newer("", "v2.6.9"))

    def test_parse_body_hashes(self):
        body = (
            "| 文件 | 大小 | SHA256 | 用途 |\n| --- | --- | --- | --- |\n"
            "| `PCInsight-Setup.exe` | 22,991,033 B | `%s` | 安装版 |\n"
            "| `PCInsight.exe` | 12,858,413 B | `%s` | 免安装 |\n" % ("a" * 64, NEW_SHA)
        )
        got = updater.parse_body_hashes(body)
        self.assertEqual(got["PCInsight.exe"], NEW_SHA)
        self.assertEqual(got["PCInsight-Setup.exe"], "a" * 64)

    def test_expected_sha256_prefers_digest(self):
        rel = _release(digest="sha256:" + NEW_SHA, body="| `PCInsight.exe` | x | `%s` |" % ("b" * 64))
        sha, src = updater.expected_sha256(rel, rel["assets"][0])
        self.assertEqual((sha, src), (NEW_SHA, "asset.digest"))

    def test_expected_sha256_falls_back_to_body(self):
        rel = _release(digest="")
        rel["body"] = "| `PCInsight.exe` | 12,858,413 B | `%s` | 免安装 |" % ("c" * 64)
        sha, src = updater.expected_sha256(rel, rel["assets"][0])
        self.assertEqual((sha, src), ("c" * 64, "release.body"))

    def test_expected_sha256_missing(self):
        rel = _release(digest="")
        self.assertEqual(updater.expected_sha256(rel, rel["assets"][0]), ("", ""))

    def test_select_asset(self):
        rel = _release()
        self.assertEqual(updater.select_asset(rel)["name"], "PCInsight.exe")
        rel["assets"] = []
        with self.assertRaises(updater.UpdateError):
            updater.select_asset(rel)


class FetchTests(unittest.TestCase):
    def test_fetch_latest_normalizes(self):
        payload = json.dumps({
            "tag_name": "v2.6.10", "name": "v2.6.10", "body": "notes",
            "html_url": "https://example.invalid/rel", "published_at": "2026-12-22T01:00:00Z",
            "prerelease": False,
            "assets": [{"name": "PCInsight.exe", "size": 12, "browser_download_url": "u",
                        "digest": "sha256:" + NEW_SHA, "download_count": 1}],
        }).encode("utf-8")
        with mock.patch.object(updater, "_open", lambda url, timeout=0, headers=None: _Resp(payload)):
            rel = updater.fetch_latest()
        self.assertEqual(rel["version"], "v2.6.10")
        self.assertEqual(rel["assets"][0]["digest"], "sha256:" + NEW_SHA)
        self.assertEqual(rel["assets"][0]["url"], "u")

    def test_fetch_latest_without_tag(self):
        payload = json.dumps({"name": "no tag", "assets": []}).encode("utf-8")
        with mock.patch.object(updater, "_open", lambda url, timeout=0, headers=None: _Resp(payload)):
            with self.assertRaises(updater.UpdateError):
                updater.fetch_latest()

    def test_fetch_latest_404(self):
        import urllib.error

        def boom(url, timeout=0, headers=None):
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)

        with mock.patch.object(updater, "_open", boom):
            with self.assertRaises(updater.UpdateError) as ctx:
                updater.fetch_latest()
        self.assertIn("没有发布任何 Release", str(ctx.exception))


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="upd_dl_")
        self.dest = os.path.join(self.dir, "PCInsight.exe")

    def _run(self, data, expected=None, size=None, headers=None):
        resp = _Resp(data, headers or {"Content-Length": str(len(data))})
        with mock.patch.object(updater, "_open", lambda url, timeout=0, headers=None: resp):
            return updater.download("https://example.invalid/a", self.dest,
                                    expected=expected or "", size=size or 0)

    def test_download_ok(self):
        seen = []
        resp = _Resp(NEW_BYTES, {"Content-Length": str(len(NEW_BYTES))})
        with mock.patch.object(updater, "_open", lambda url, timeout=0, headers=None: resp):
            out = updater.download("https://example.invalid/a", self.dest,
                                   expected=NEW_SHA, size=len(NEW_BYTES),
                                   progress=lambda d, t: seen.append((d, t)))
        self.assertEqual(out["sha256"], NEW_SHA)
        self.assertTrue(out["verified"])
        self.assertEqual(open(self.dest, "rb").read(), NEW_BYTES)
        self.assertFalse(os.path.exists(self.dest + ".part"))
        self.assertTrue(seen and seen[-1][0] == len(NEW_BYTES))

    def test_download_hash_mismatch_keeps_nothing(self):
        with self.assertRaises(updater.UpdateError) as ctx:
            self._run(NEW_BYTES, expected="d" * 64)
        self.assertIn("SHA256 不一致", str(ctx.exception))
        self.assertFalse(os.path.exists(self.dest))
        self.assertFalse(os.path.exists(self.dest + ".part"))

    def test_download_size_mismatch(self):
        with self.assertRaises(updater.UpdateError) as ctx:
            self._run(NEW_BYTES, size=len(NEW_BYTES) + 1)
        self.assertIn("下载不完整", str(ctx.exception))
        self.assertFalse(os.path.exists(self.dest))


class HotUpdateTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="upd_hot_")
        self.exe = os.path.join(self.dir, "PCInsight.exe")
        with open(self.exe, "wb") as f:
            f.write(OLD_BYTES)
        self.newdir = tempfile.mkdtemp(prefix="upd_new_")
        self.new = os.path.join(self.newdir, "PCInsight.exe")   # 故意放另一个目录（模拟跨盘下载）
        with open(self.new, "wb") as f:
            f.write(NEW_BYTES)

    def test_apply_replaces_and_keeps_backup(self):
        res = updater.apply_hot_update(self.exe, self.new)
        self.assertTrue(res["ok"])
        self.assertEqual(open(self.exe, "rb").read(), NEW_BYTES)
        self.assertEqual(open(res["backup"], "rb").read(), OLD_BYTES)
        self.assertEqual(res["sha256"], NEW_SHA)
        self.assertFalse(os.path.exists(self.exe + ".new"))

    def test_cleanup_old(self):
        updater.apply_hot_update(self.exe, self.new)
        with open(self.exe + ".old.20260101000000", "wb") as f:
            f.write(b"stale")
        with open(self.exe + ".new", "wb") as f:
            f.write(b"stale")
        removed = updater.cleanup_old(self.exe)
        self.assertTrue(os.path.exists(self.exe))
        self.assertEqual(open(self.exe, "rb").read(), NEW_BYTES)
        self.assertEqual(sorted(os.path.basename(p) for p in removed),
                         ["PCInsight.exe.new", "PCInsight.exe.old", "PCInsight.exe.old.20260101000000"])
        self.assertEqual(os.listdir(self.dir), ["PCInsight.exe"])

    def test_missing_target(self):
        with self.assertRaises(updater.UpdateError):
            updater.apply_hot_update(os.path.join(self.dir, "nope.exe"), self.new)

    def test_empty_new_file(self):
        empty = os.path.join(self.newdir, "empty.exe")
        open(empty, "wb").close()
        with self.assertRaises(updater.UpdateError) as ctx:
            updater.apply_hot_update(self.exe, empty)
        self.assertIn("为空", str(ctx.exception))
        self.assertEqual(open(self.exe, "rb").read(), OLD_BYTES)


class CheckAndUpdateTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="upd_flow_")
        self.exe = os.path.join(self.dir, "PCInsight.exe")
        with open(self.exe, "wb") as f:
            f.write(OLD_BYTES)

    def test_check_newer_with_digest(self):
        with mock.patch.object(updater, "fetch_latest", lambda timeout=0: _release()):
            res = updater.check("v2.6.9")
        self.assertTrue(res["ok"] and res["newer"])
        self.assertEqual(res["latest"], "v2.6.10")
        self.assertEqual(res["hash"], NEW_SHA)
        self.assertEqual(res["hash_source"], "asset.digest")
        self.assertIn("发现新版本", res["message"])

    def test_check_up_to_date(self):
        with mock.patch.object(updater, "fetch_latest", lambda timeout=0: _release("v2.6.10")):
            res = updater.check("v2.6.10")
        self.assertTrue(res["ok"])
        self.assertFalse(res["newer"])
        self.assertEqual(res["message"], "已是最新 v2.6.10")

    def test_check_network_error_is_reported(self):
        def boom(timeout=0):
            raise updater.UpdateError("连不上 GitHub（timed out）")

        with mock.patch.object(updater, "fetch_latest", boom):
            res = updater.check("v2.6.9")
        self.assertFalse(res["ok"])
        self.assertIn("连不上 GitHub", res["message"])

    def test_update_end_to_end_offline(self):
        body = "| `PCInsight.exe` | %d B | `%s` | 免安装 |" % (len(NEW_BYTES), NEW_SHA)
        rel = _release(digest="", body=body)
        resp = _Resp(NEW_BYTES, {"Content-Length": str(len(NEW_BYTES))})
        with mock.patch.object(updater, "fetch_latest", lambda timeout=0: rel), \
                mock.patch.object(updater, "_open", lambda url, timeout=0, headers=None: resp), \
                mock.patch.object(updater, "update_dir", lambda: tempfile.mkdtemp(prefix="upd_tmp_")):
            res = updater.update("v2.6.9", self.exe)
        self.assertTrue(res["updated"])
        self.assertEqual(res["to"], "v2.6.10")
        self.assertEqual(res["hash_source"], "release.body")
        self.assertEqual(open(self.exe, "rb").read(), NEW_BYTES)
        self.assertTrue(os.path.exists(res["backup"]))

    def test_update_noop_when_current(self):
        with mock.patch.object(updater, "fetch_latest", lambda timeout=0: _release("v2.6.10")):
            res = updater.update("v2.6.10", self.exe)
        self.assertFalse(res["updated"])
        self.assertEqual(open(self.exe, "rb").read(), OLD_BYTES)

    def test_update_requires_exe_path(self):
        with mock.patch.object(updater, "fetch_latest", lambda timeout=0: _release()):
            with self.assertRaises(updater.UpdateError) as ctx:
                updater.update("v2.6.9", "")
        self.assertIn("源码运行", str(ctx.exception))


class CliTests(unittest.TestCase):
    def test_cli_check_writes_json_and_codes(self):
        out = os.path.join(tempfile.mkdtemp(prefix="upd_cli_"), "r.json")
        with mock.patch.object(updater, "fetch_latest", lambda timeout=0: _release()), \
                mock.patch("builtins.print"):
            code = updater.cli_check(["--check-update", "--json", out], "v2.6.9")
        self.assertEqual(code, 3)
        data = json.load(open(out, encoding="utf-8"))
        self.assertTrue(data["newer"])
        self.assertEqual(data["latest"], "v2.6.10")

    def test_cli_check_up_to_date(self):
        with mock.patch.object(updater, "fetch_latest", lambda timeout=0: _release("v2.6.10")), \
                mock.patch("builtins.print"):
            code = updater.cli_check(["--check-update"], "v2.6.10")
        self.assertEqual(code, 0)

    def test_cli_update_without_yes_only_checks(self):
        with mock.patch.object(updater, "fetch_latest", lambda timeout=0: _release()), \
                mock.patch("builtins.print"):
            code = updater.cli_update(["--update"], "v2.6.9")
        self.assertEqual(code, 3)


if __name__ == "__main__":
    unittest.main()
