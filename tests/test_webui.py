# -*- coding: utf-8 -*-
"""v3 Web 外壳（本地服务 + 玻璃态界面）的测试。

锁四件事：
1. 静态资源在源码模式下找得到，且**完全离线**（不引用任何外网 CDN）；
2. 本地服务的鉴权：没有 token 一律 401，带 token 才出数据；
3. 目录穿越不会把工程目录里的文件读出去；
4. 八个页面用到的只读接口都真实返回数据（价格/外设/数据库/天梯）。
命令行开关（--version 等）仍然走原版入口，这里用子进程实测。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(BASE, "scripts")
sys.path.insert(0, SCRIPTS)

from webui import server as web_server  # noqa: E402
from webui import shell as web_shell  # noqa: E402
from webui import api as web_api  # noqa: E402


def _post(port, path, payload, token=None):
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), data=body, method="POST")
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header(web_server.TOKEN_HEADER, token)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()



def _get(port, path, token=None, header=False):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path))
    if token:
        req.add_header(web_server.TOKEN_HEADER, token)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


class AssetsTest(unittest.TestCase):
    def test_assets_exist(self):
        d = web_server.assets_dir()
        for name in ("index.html", "app.css", "app.js", "favicon.svg"):
            p = os.path.join(d, name)
            self.assertTrue(os.path.isfile(p), "缺少静态资源: " + p)
            self.assertGreater(os.path.getsize(p), 200, "静态资源过小: " + name)

    def test_offline_no_cdn(self):
        """界面必须离线可用：不得出现外网地址。
        http://www.w3.org/2000/svg 是 SVG 命名空间标识（不发起请求），放行。"""
        d = web_server.assets_dir()
        ns = "http://www.w3.org/2000/svg"
        for name in ("index.html", "app.css", "app.js"):
            with open(os.path.join(d, name), "r", encoding="utf-8") as f:
                text = f.read()
            hits = re.findall(r"https?://[^\s\"'<>)]+", text)
            hits = [h for h in hits if "127.0.0.1" not in h and h.rstrip("/") != ns]
            self.assertEqual(hits, [], "%s 引用了外部地址: %s" % (name, hits))

    def test_index_wires_local_assets(self):
        with open(os.path.join(web_server.assets_dir(), "index.html"), "r", encoding="utf-8") as f:
            html = f.read()
        self.assertIn("/assets/app.css", html)
        self.assertIn("/assets/app.js", html)
        self.assertIn("favicon", html)


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # 本机数据目录指到临时目录：干净克隆上也能建种子库，且不在仓库里留下 hardware.db
        cls.tmp = tempfile.mkdtemp(prefix="pcinsight-webui-")
        cls._old_env = os.environ.get("PCINSIGHT_DATA_DIR")
        os.environ["PCINSIGHT_DATA_DIR"] = cls.tmp
        web_api.reset_caches()
        cls.srv = web_server.LocalServer()
        cls.port = cls.srv.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()
        if cls._old_env is None:
            os.environ.pop("PCINSIGHT_DATA_DIR", None)
        else:
            os.environ["PCINSIGHT_DATA_DIR"] = cls._old_env
        web_api.reset_caches()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_index_served(self):
        code, headers, body = _get(self.port, "/")
        self.assertEqual(code, 200)
        self.assertIn("text/html", headers.get("Content-Type", ""))
        self.assertIn(b"app.js", body)

    def test_api_requires_token(self):
        code, _, body = _get(self.port, "/api/env")
        self.assertIn(code, (401, 403), "无 token 的接口请求必须被拒绝")
        self.assertNotIn(b"version", body)  # 拒绝时不能漏数据

    def test_api_with_token(self):
        code, headers, body = _get(self.port, "/api/env", self.srv.token)
        self.assertEqual(code, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertTrue(data.get("version"))
        self.assertEqual(headers.get("Cache-Control"), "no-store")

    def test_static_cache_header(self):
        code, headers, body = _get(self.port, "/assets/app.css")
        self.assertEqual(code, 200)
        self.assertIn("text/css", headers.get("Content-Type", ""))
        self.assertEqual(headers.get("Cache-Control"), "no-store")

    def test_traversal_blocked(self):
        for path in ("/assets/../server.py", "/assets/..%2f..%2frequirements.txt",
                     "/assets/%2e%2e/server.py"):
            code, _, _ = _get(self.port, path)
            self.assertIn(code, (400, 403, 404), "目录穿越未被拦截: " + path)

    def test_prices_payload(self):
        code, _, body = _get(self.port, "/api/prices", self.srv.token)
        self.assertEqual(code, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertTrue(data.get("ok"))
        self.assertTrue(data.get("cats"), "行情分类为空")
        items = data["cats"][0]["items"]
        self.assertTrue(items)
        self.assertIn("name", items[0])

    def test_periphs_payload(self):
        code, _, body = _get(self.port, "/api/periphs", self.srv.token)
        self.assertEqual(code, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertTrue(data.get("ok"))
        self.assertIsInstance(data.get("items"), list)
        self.assertIn("psu_watt", data)

    def test_login_payload(self):
        """v3 换 Web 外壳后，扫码登录入口必须还在：登录态接口要能读、且不漏 Cookie。"""
        code, _, body = _get(self.port, "/api/login", self.srv.token)
        self.assertEqual(code, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertTrue(data.get("ok"))
        sites = {s["site"]: s for s in data.get("sites") or []}
        self.assertEqual(sorted(sites), ["jd", "taobao"])
        for s in sites.values():
            self.assertIn("logged_in", s)
            self.assertIn("label", s)
            self.assertNotIn("cookies", s, "登录态接口不得回 Cookie 内容")

    def test_login_rejects_bad_site(self):
        code, _, body = _post(self.port, "/api/action/login", {"site": "../evil"}, self.srv.token)
        self.assertEqual(code, 400)
        self.assertFalse(json.loads(body.decode("utf-8")).get("ok"))
        code2, _, body2 = _post(self.port, "/api/action/logout", {"site": "pdd"}, self.srv.token)
        self.assertEqual(code2, 400, "退出登录只接受 taobao / jd，别误删别的站点凭据")
        self.assertFalse(json.loads(body2.decode("utf-8")).get("ok"))

    def test_db_payload(self):
        code, _, body = _get(self.port, "/api/db", self.srv.token)
        self.assertEqual(code, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertTrue(data.get("ok"))
        status = data.get("status") or {}
        # 干净克隆没有随包库，首次运行按种子建到临时数据目录，记录数至少 1
        self.assertGreaterEqual(status.get("records") or 0, 1)
        self.assertIsInstance(data.get("rows"), list)
        self.assertTrue(data.get("cats"))

    def test_db_stays_out_of_repo(self):
        """硬件库必须落在数据目录，不许写进仓库（CI 有工作区不污染门禁）。"""
        dbp = web_api.db_path()
        self.assertTrue(os.path.abspath(dbp).startswith(os.path.abspath(self.tmp)),
                        "硬件库落到了仓库里: " + dbp)

    def test_tier_payload(self):
        code, _, body = _get(self.port, "/api/tier?cat=cpu", self.srv.token)
        self.assertEqual(code, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertTrue(data.get("ok"))
        self.assertTrue(data.get("rows"), "天梯 CPU 榜为空")
        self.assertIn("rank", data["rows"][0])


class ShellTest(unittest.TestCase):
    def test_find_browser_returns_path_or_empty(self):
        exe = web_shell.find_browser()
        self.assertIsInstance(exe, str)
        if exe:
            self.assertTrue(os.path.isfile(exe))

    def test_geometry_fits_screen(self):
        """窗口几何必须落在可用区域内，且随 DPI 换算成 DIP。

        不断言固定的宽高：CI 的虚拟屏只有 1024×768，固定下限会让小屏机器必挂。
        改成把 `_work_area` / `_dpi_scale` 换成两个典型屏再算，只看「不出屏、不小于下限」。
        """
        old_area, old_dpi = web_shell._work_area, web_shell._dpi_scale
        try:
            # 125% 缩放的 2560×1390（常见 2K 屏）
            web_shell._dpi_scale = lambda: 1.25
            web_shell._work_area = lambda: (0, 0, 2560, 1390)
            w, h, x, y = web_shell.geometry()
            for v in (w, h, x, y):
                self.assertIsInstance(v, int)
            self.assertGreaterEqual(w, 1024)
            self.assertLessEqual(w, 1460)
            self.assertGreaterEqual(h, 700)
            self.assertLessEqual(h, 940)
            self.assertLessEqual(x + w, int(2560 / 1.25) - 4, "125% 下窗口超出右边界")
            self.assertLessEqual(y + h, int(1390 / 1.25), "125% 下窗口超出下边界")
            self.assertGreaterEqual(x, 0)
            self.assertGreaterEqual(y, 0)

            # 100% 缩放的小屏（CI 的 1024×768）：至少保住能用的宽度，且不伸出屏幕
            web_shell._dpi_scale = lambda: 1.0
            web_shell._work_area = lambda: (0, 0, 1024, 768)
            w2, h2, x2, y2 = web_shell.geometry()
            self.assertGreaterEqual(w2, 900)
            self.assertLessEqual(x2 + w2, 1024)
            self.assertLessEqual(y2 + h2, 768)
        finally:
            web_shell._work_area, web_shell._dpi_scale = old_area, old_dpi


class CliCompatTest(unittest.TestCase):
    """v3 换了界面，但不能弄坏原版命令行：--version 仍要能打印版本。"""

    def test_version_flag(self):
        exe = os.path.join(SCRIPTS, "app_v3.py")
        out = subprocess.run([sys.executable, exe, "--version"], capture_output=True,
                             text=True, timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr[-500:])
        self.assertRegex(out.stdout.strip(), r"^v\d+\.\d+\.\d+$")


if __name__ == "__main__":
    unittest.main()
