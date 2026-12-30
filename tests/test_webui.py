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
import urllib.parse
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
        # 列宽/对齐要跟着字段一起下发，前端才能把表头和数据对齐
        self.assertIn("w", data["fields"][0])
        self.assertIn("a", data["fields"][0])

    def test_db_merges_tier_catalog(self):
        """数据库不能只有 34 条种子：天梯目录（2000+ 型号）要并进来，否则「品类不全」。"""
        code, _, body = _get(self.port, "/api/db?cat=gpu", self.srv.token)
        self.assertEqual(code, 200)
        data = json.loads(body.decode("utf-8"))
        rows = data.get("rows") or []
        self.assertGreater(len(rows), 20, "显卡分类的合并结果太少")
        self.assertTrue(any(r.get("src") == "tier" for r in rows), "没有并进天梯目录")
        self.assertTrue(all(r.get("id") for r in rows), "每条都要有可点开的 id")
        cats = {c["key"] for c in data.get("cats") or []}
        self.assertIn("storage", cats)
        self.assertIn("case", cats)
        self.assertIn("motherboard", cats)

    def test_db_item_tier_detail(self):
        code, _, body = _get(self.port, "/api/db?cat=cpu", self.srv.token)
        rows = json.loads(body.decode("utf-8"))["rows"]
        tier = [r for r in rows if r.get("src") == "tier"]
        self.assertTrue(tier, "没有天梯来源的记录")
        code2, _, body2 = _get(self.port, "/api/db_item?id=" + urllib.parse.quote(tier[0]["id"]),
                               self.srv.token)
        self.assertEqual(code2, 200)
        d = json.loads(body2.decode("utf-8"))
        self.assertTrue(d.get("ok"), d.get("error"))
        self.assertTrue(d.get("lines"), "详情要有内容")
        self.assertIn(tier[0]["model"], d.get("title") or "")

    def test_prices_expanded_categories(self):
        code, _, body = _get(self.port, "/api/prices", self.srv.token)
        self.assertEqual(code, 200)
        data = json.loads(body.decode("utf-8"))
        cats = {c["name"]: c for c in data.get("cats") or []}
        total = sum(len(c.get("items") or []) for c in cats.values())
        self.assertGreaterEqual(total, 100, "行情扩容后条目仍然偏少")
        for name in ("机箱", "显示器", "风冷散热器", "固态硬盘", "电源"):
            self.assertIn(name, cats, "缺少行情板块: " + name)
            self.assertTrue(cats[name].get("items"), "行情板块为空: " + name)

    def test_db_extra_catalog_and_pagination(self):
        code, _, body = _get(self.port, "/api/db?cat=storage", self.srv.token)
        self.assertEqual(code, 200)
        d = json.loads(body.decode("utf-8"))
        rows = d.get("rows") or []
        self.assertGreaterEqual(d.get("total") or 0, 30, "固态硬盘目录仍然太少")
        self.assertTrue(all(r.get("src") == "extra" for r in rows), "固态分类应来自 ZOL 热门目录")
        cats = {c["key"]: c.get("count") for c in d.get("cats") or []}
        self.assertGreater(cats.get("case") or 0, 20, "机箱分类为空")
        self.assertGreater(cats.get("display") or 0, 20, "显示器分类为空")
        self.assertEqual(cats.get(""), d.get("all_total"), "全部分类计数应与总数一致")
        code2, _, body2 = _get(self.port, "/api/db_item?id=" + urllib.parse.quote(rows[0]["id"]),
                               self.srv.token)
        self.assertEqual(code2, 200)
        item = json.loads(body2.decode("utf-8"))
        self.assertTrue(item.get("ok"), item.get("error"))
        self.assertIn("参考价", "\n".join(item.get("lines") or []))

    def test_db_load_more_returns_full_page(self):
        code, _, body = _get(self.port, "/api/db?limit=3000", self.srv.token)
        self.assertEqual(code, 200)
        d = json.loads(body.decode("utf-8"))
        self.assertGreater(d.get("shown") or 0, 1000, "limit 放大后仍被截断")
        self.assertEqual(d.get("shown"), d.get("total"))

    def test_status_export_and_set_state(self):
        code, _, body = _post(self.port, "/api/action/periph_add",
                              {"part": "散热器 待装机", "model": "测试散热器 A1", "spec": "单塔"}, self.srv.token)
        self.assertEqual(code, 200)
        added = json.loads(body.decode("utf-8"))
        self.assertTrue(added.get("ok"), added.get("error"))
        code2, _, body2 = _get(self.port, "/api/status_export", self.srv.token)
        self.assertEqual(code2, 200)
        exp = json.loads(body2.decode("utf-8"))
        self.assertTrue(exp.get("ok"))
        self.assertIn("部件,型号 / 规格,状态,能否修改", exp.get("csv") or "")
        # 找刚添加的那条索引并改状态
        _, _, per = _get(self.port, "/api/periphs", self.srv.token)
        items = json.loads(per.decode("utf-8")).get("items") or []
        mine = [x for x in items if x.get("model") == "测试散热器 A1"]
        self.assertTrue(mine, "添加的外设没有出现在列表里")
        code3, _, body3 = _post(self.port, "/api/action/status_set",
                                {"i": mine[0].get("i"), "state": "已装机"}, self.srv.token)
        self.assertEqual(code3, 200)
        res = json.loads(body3.decode("utf-8"))
        self.assertTrue(res.get("ok"), res.get("error"))
        _, _, per2 = _get(self.port, "/api/periphs", self.srv.token)
        items2 = json.loads(per2.decode("utf-8")).get("items") or []
        after = [x for x in items2 if x.get("model") == "测试散热器 A1"]
        self.assertTrue(after and "已装机" in (after[0].get("part") or ""), "状态没有写回外设")

    def test_bootstrap_window_and_settings(self):
        code, _, body = _get(self.port, "/api/bootstrap", self.srv.token)
        d = json.loads(body.decode("utf-8"))
        self.assertIn("window", d)
        self.assertIn("supported", d["window"])
        self.assertIn("settings", d)

    def test_settings_token_roundtrip(self):
        code, _, body = _get(self.port, "/api/settings", self.srv.token)
        self.assertEqual(code, 200)
        self.assertFalse(json.loads(body.decode("utf-8")).get("has_token"), "干净目录不该有令牌")
        # 明显不像令牌的串必须拒绝，别把密码一类的东西存进来
        code, _, body = _post(self.port, "/api/action/settings",
                              {"github_token": "abc def"}, self.srv.token)
        self.assertFalse(json.loads(body.decode("utf-8")).get("ok"))
        good = "ghp_" + "a" * 36
        code, _, body = _post(self.port, "/api/action/settings",
                              {"github_token": good}, self.srv.token)
        self.assertTrue(json.loads(body.decode("utf-8")).get("ok"))
        code, _, body = _get(self.port, "/api/settings", self.srv.token)
        d = json.loads(body.decode("utf-8"))
        self.assertTrue(d.get("has_token"))
        self.assertNotIn("a" * 36, d.get("token_masked") or "", "掩码不能回完整令牌")
        os.environ.pop("PCINSIGHT_GH_TOKEN", None)
        code, _, body = _post(self.port, "/api/action/settings",
                              {"github_token": "__clear__"}, self.srv.token)
        self.assertTrue(json.loads(body.decode("utf-8")).get("ok"))
        code, _, body = _get(self.port, "/api/settings", self.srv.token)
        self.assertFalse(json.loads(body.decode("utf-8")).get("has_token"))

    def test_periph_add_and_delete(self):
        before = json.loads(_get(self.port, "/api/periphs", self.srv.token)[2].decode("utf-8"))
        n0 = len(before.get("items") or [])
        payload = {"part": "散热器", "model": "测试用 EL125", "spec": "双塔6热管", "score": "8.5"}
        code, _, body = _post(self.port, "/api/action/periph_add", payload, self.srv.token)
        d = json.loads(body.decode("utf-8"))
        self.assertTrue(d.get("ok"), d.get("error"))
        after = json.loads(_get(self.port, "/api/periphs", self.srv.token)[2].decode("utf-8"))
        self.assertEqual(len(after["items"]), n0 + 1)
        mine = [x for x in after["items"] if x["model"] == "测试用 EL125"][0]
        self.assertTrue(mine.get("user"))
        code, _, body = _post(self.port, "/api/action/periph_add", payload, self.srv.token)
        self.assertFalse(json.loads(body.decode("utf-8")).get("ok"), "同一条不该重复加进去")
        code, _, body = _post(self.port, "/api/action/periph_del", {"i": mine["i"]}, self.srv.token)
        self.assertTrue(json.loads(body.decode("utf-8")).get("ok"))
        final = json.loads(_get(self.port, "/api/periphs", self.srv.token)[2].decode("utf-8"))
        self.assertEqual(len(final["items"]), n0)

    def test_perf_has_standards_and_analysis(self):
        code, _, body = _get(self.port, "/api/perf", self.srv.token)
        self.assertEqual(code, 200)
        d = json.loads(body.decode("utf-8"))
        if not d.get("ok"):
            self.skipTest("无检测缓存时 perf 会如实报错：" + str(d.get("error"))[:60])
        self.assertTrue(d.get("standards"), "缺少评测项目与标准")
        self.assertIn("cpu", d.get("analysis") or {})
        self.assertIn("gpu", d.get("analysis") or {})

    def test_price_add_rejects_short_name(self):
        code, _, body = _post(self.port, "/api/action/price_add", {"name": "a", "cat": "gpu"},
                              self.srv.token)
        self.assertEqual(code, 200)
        self.assertFalse(json.loads(body.decode("utf-8")).get("ok"))

    def test_price_del_missing(self):
        code, _, body = _post(self.port, "/api/action/price_del", {"name": "不存在的型号"},
                              self.srv.token)
        self.assertFalse(json.loads(body.decode("utf-8")).get("ok"))

    def test_window_api_shape(self):
        code, _, body = _get(self.port, "/api/window", self.srv.token)
        self.assertEqual(code, 200)
        d = json.loads(body.decode("utf-8"))
        self.assertIn("supported", d)
        code, _, body = _post(self.port, "/api/action/window", {"op": "bogus"}, self.srv.token)
        self.assertFalse(json.loads(body.decode("utf-8")).get("ok"))


class ShellTest(unittest.TestCase):
    def test_find_browser_returns_path_or_empty(self):
        exe = web_shell.find_browser()
        self.assertIsInstance(exe, str)
        if exe:
            self.assertTrue(os.path.isfile(exe))

    def test_launch_isolated_dedicated_profile(self):
        """外壳必须用专用 user-data-dir 起独立应用窗口，页面不落到主浏览器。"""
        captured = {}

        class FakeProc:
            def poll(self):
                return None
            def terminate(self):
                pass

        def fake_popen(args, creationflags=0, **kw):
            captured["args"] = list(args)
            return FakeProc()

        old_popen = web_shell.subprocess.Popen
        old_find = web_shell.find_browser
        try:
            web_shell.subprocess.Popen = fake_popen
            web_shell.find_browser = lambda: r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
            prof = os.path.join(os.environ.get("LOCALAPPDATA", "."), "PCInsight", "webprofile-test")
            web_shell.launch("http://127.0.0.1:9999/?t=abc", prof)
        finally:
            web_shell.subprocess.Popen = old_popen
            web_shell.find_browser = old_find

        args = captured["args"]
        joined = " ".join(args)
        # 专用 profile 绝对路径
        prof_arg = next((a for a in args if a.startswith("--user-data-dir=")), "")
        self.assertTrue(prof_arg, "缺少 --user-data-dir")
        self.assertTrue(os.path.isabs(prof_arg.split("=", 1)[1]))
        self.assertIn("--app=http://127.0.0.1:9999/?t=abc", args)
        # URL 不能作为裸位置参数转发到主浏览器
        self.assertNotIn("http://127.0.0.1:9999/?t=abc", [a for a in args if not a.startswith("--")])
        self.assertIn("--profile-directory=Default", args)
        self.assertNotIn("--remote-debugging-port", joined)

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
