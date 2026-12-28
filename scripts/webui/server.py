# -*- coding: utf-8 -*-
"""PCInsight v3 本地服务。

只做三件事：把内置 assets 发出去、把后端数据以 JSON 发出去、把用户动作排队执行。

硬约束：
- 只绑定 127.0.0.1，端口由系统分配（0），不对外网暴露；
- /api/* 必须有启动时生成的一次性 token，防止本机其它程序随手读写；
- 静态资源与数据接口都 no-store，避免缓存陈旧数据；
- 纯标准库，不依赖任何第三方包。
"""
import http.server
import json
import os
import secrets
import socketserver
import sys
import threading
import traceback
import urllib.parse

TOKEN_HEADER = "X-PCInsight-Token"

_MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
}


def assets_dir():
    """静态资源目录。

    源码模式：scripts/webui/assets；
    打包后：优先 _MEIPASS/webui/assets（构建脚本显式 add-data 的位置），
    兼容 _MEIPASS/scripts/webui/assets（scripts 整目录被打进包时）。
    """
    if getattr(sys, "frozen", False):
        base = getattr(sys, "_MEIPASS", "")
        for rel in (("webui", "assets"), ("scripts", "webui", "assets")):
            cand = os.path.join(base, *rel)
            if os.path.isdir(cand):
                return cand
        return os.path.join(base, "webui", "assets")
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")


class _Handler(http.server.BaseHTTPRequestHandler):
    server_version = "PCInsight/3.0"
    protocol_version = "HTTP/1.1"

    # ---------- 基础设施 ----------
    def log_message(self, fmt, *args):
        # 不把访问日志刷到 UI；需要排查时写 app.log
        try:
            from core.contract import get_logger
            get_logger().debug("web %s - %s", self.address_string(), fmt % args)
        except Exception:
            pass

    def _head(self, code, ctype, length, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()

    def _bytes(self, code, body, ctype, extra=None):
        self._head(code, ctype, len(body), extra)
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, code, obj):
        raw = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
        self._bytes(code, raw, "application/json; charset=utf-8")

    def _token_ok(self):
        want = self.server.token
        got = self.headers.get(TOKEN_HEADER) or ""
        if not got:
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            got = (q.get("t") or [""])[0]
        return bool(got) and secrets.compare_digest(got, want)

    # ---------- 路由 ----------
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path.startswith("/api/"):
            if not self._token_ok():
                return self._json(403, {"ok": False, "error": "token 无效"})
            try:
                from webui import api
                code, obj = api.handle_get(path, urllib.parse.parse_qs(parsed.query))
                return self._json(code, obj)
            except Exception as e:
                return self._json(500, {"ok": False, "error": "%s: %s" % (type(e).__name__, e),
                                        "trace": traceback.format_exc()[-1200:]})
        if path.startswith("/report/"):
            if not self._token_ok():
                return self._bytes(403, b"token invalid", "text/plain; charset=utf-8")
            try:
                from webui import api
                html = api.report_html()
                if html is None:
                    return self._bytes(404, "报告尚未生成".encode("utf-8"), "text/plain; charset=utf-8")
                return self._bytes(200, html.encode("utf-8"), "text/html; charset=utf-8")
            except Exception as e:
                return self._bytes(500, ("报告生成失败：%s" % e).encode("utf-8"),
                                   "text/plain; charset=utf-8")
        if path == "/favicon.ico":
            return self._static("favicon.svg")
        if path in ("/", "/index.html"):
            return self._static("index.html")
        if path.startswith("/assets/"):
            return self._static(os.path.basename(path))
        return self._bytes(404, b"not found", "text/plain; charset=utf-8")

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if not parsed.path.startswith("/api/"):
            return self._json(404, {"ok": False, "error": "not found"})
        if not self._token_ok():
            return self._json(403, {"ok": False, "error": "token 无效"})
        try:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            payload = json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            payload = {}
        try:
            from webui import api
            code, obj = api.handle_post(parsed.path, payload)
            return self._json(code, obj)
        except Exception as e:
            return self._json(500, {"ok": False, "error": "%s: %s" % (type(e).__name__, e),
                                    "trace": traceback.format_exc()[-1200:]})

    def _static(self, name):
        root = assets_dir()
        safe = os.path.basename(name)
        full = os.path.join(root, safe)
        if not safe or not os.path.isfile(full):
            return self._bytes(404, b"not found", "text/plain; charset=utf-8")
        ctype = _MIME.get(os.path.splitext(safe)[1].lower(), "application/octet-stream")
        try:
            with open(full, "rb") as f:
                body = f.read()
        except OSError:
            return self._bytes(404, b"not found", "text/plain; charset=utf-8")
        return self._bytes(200, body, ctype)


class _Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class LocalServer(object):
    """一次性服务实例：start() 拿到端口与 token，stop() 立即释放。"""

    def __init__(self):
        self.token = secrets.token_urlsafe(24)
        self.httpd = None
        self.port = 0
        self._thread = None

    def start(self):
        self.httpd = _Server(("127.0.0.1", 0), _Handler)
        self.httpd.token = self.token
        self.port = self.httpd.server_address[1]
        self._thread = threading.Thread(target=self.httpd.serve_forever,
                                        kwargs={"poll_interval": 0.2},
                                        name="pcinsight-http", daemon=True)
        self._thread.start()
        return self.port

    def stop(self):
        if self.httpd is not None:
            try:
                self.httpd.shutdown()
                self.httpd.server_close()
            except Exception:
                pass
            self.httpd = None

    def url(self, path="/"):
        return "http://127.0.0.1:%d%s" % (self.port, path)
