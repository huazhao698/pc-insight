# -*- coding: utf-8 -*-
"""最小 CDP 客户端（纯标准库，不引入 websocket 依赖）。

为什么要有这个文件
------------------
淘宝 PC 搜索页是纯前端渲染（服务端只回骨架屏），京东未登录会跳 risk_handler
验证页；两者都拿不到「服务端已排好版的商品 HTML」。唯一稳的路子是：
用系统自带的 Edge 以「独立 user-data-dir + 远程调试端口」启动，用户在窗口里
自己扫码登录，然后由本模块通过 DevTools 协议让真实浏览器去渲染页面、读 DOM。

这样做同时满足三个约束：
1. 零新增依赖（websocket 客户端用 socket + base64 自己实现，只做客户端必需的帧）；
2. 凭据不离开浏览器——不导出 Cookie 给普通请求，登录态天然存在 Edge profile 里；
3. 可测——WS 帧编解码、URL 解析、CDP 消息路由都是纯函数，能离线单测。

协议范围：RFC6455 客户端一侧（文本帧、掩码、126/127 长度、分片续帧、ping/pong）。
不实现扩展、不实现压缩（浏览器要 subprotocol 才协商 permessage-deflate，我们不声明）。
"""
import base64
import json
import os
import socket
import struct
import subprocess
import time
import urllib.request
from urllib.parse import urlparse

# 常用浏览器候选（Edge 优先：Windows 10/11 自带，版本新，企业策略干扰少）
BROWSER_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
]


def find_browser():
    """返回可用的浏览器 exe 路径；找不到返回 None（调用方据此禁用登录按钮）。"""
    for p in BROWSER_CANDIDATES:
        if p and os.path.isfile(p):
            return p
    return None


def free_port():
    """取一个空闲本地端口。绑定 0 让内核分配，随后立即释放（极小概率被抢占，调用方有重试）。"""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()


def http_json(url, timeout=3.0):
    """读取 DevTools 的 HTTP 发现端点（/json/version、/json/list）。"""
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def wait_devtools(port, timeout=25.0, proc=None):
    """等远程调试端口就绪。返回 /json/version 的 dict，超时返回 None。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc is not None and proc.poll() is not None:
            return None            # 浏览器自己退了，再等也没用
        try:
            return http_json("http://127.0.0.1:%d/json/version" % port, timeout=1.5)
        except Exception:
            time.sleep(0.4)
    return None


# --------------------------------------------------------------------------- #
# WebSocket 客户端（只做够用的一侧）
# --------------------------------------------------------------------------- #
class WSError(Exception):
    pass


def ws_frame(payload, opcode=0x1):
    """客户端→服务端帧：必须掩码。返回完整字节流（单帧、FIN=1）。"""
    if isinstance(payload, str):
        payload = payload.encode("utf-8")
    head = bytearray([0x80 | opcode])
    n = len(payload)
    if n < 126:
        head.append(0x80 | n)
    elif n < 65536:
        head.append(0x80 | 126)
        head += struct.pack("!H", n)
    else:
        head.append(0x80 | 127)
        head += struct.pack("!Q", n)
    mask = os.urandom(4)
    head += mask
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    return bytes(head) + masked


def ws_parse_header(buf):
    """解析服务端帧头（未掩码）。

    返回 (fin, opcode, payload_len, header_len) 或 None（数据不够）。
    调用方按 header_len + payload_len 继续读正文。
    """
    if len(buf) < 2:
        return None
    b0, b1 = buf[0], buf[1]
    fin = bool(b0 & 0x80)
    opcode = b0 & 0x0F
    masked = bool(b1 & 0x80)
    n = b1 & 0x7F
    off = 2
    if n == 126:
        if len(buf) < 4:
            return None
        n = struct.unpack("!H", bytes(buf[2:4]))[0]
        off = 4
    elif n == 127:
        if len(buf) < 10:
            return None
        n = struct.unpack("!Q", bytes(buf[2:10]))[0]
        off = 10
    if masked:
        off += 4               # 服务端不会掩码；出现也按协议跳过掩码键
    return fin, opcode, n, off


class WSClient(object):
    """CDP 用的最小 WebSocket 客户端。线程不安全（调用方单线程串行使用）。"""

    def __init__(self, ws_url, timeout=15.0):
        u = urlparse(ws_url)
        if u.scheme not in ("ws", "http"):
            raise WSError("不支持的调试地址: %s" % ws_url)
        host = u.hostname or "127.0.0.1"
        port = u.port or 80
        path = u.path or "/"
        if u.query:
            path += "?" + u.query
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(timeout)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            "GET %s HTTP/1.1\r\n"
            "Host: %s:%d\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            "Sec-WebSocket-Key: %s\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "\r\n" % (path, host, port, key)
        )
        self.sock.sendall(req.encode("ascii"))
        self._buf = b""
        head = self._read_until(b"\r\n\r\n")
        if b" 101 " not in head.split(b"\r\n")[0]:
            raise WSError("WebSocket 握手失败: %r" % head[:120])
        self._id = 0
        self._pending = []         # 未匹配到调用方的事件（导航事件等）

    # ---- 底层收发 ----
    def _read_until(self, marker):
        while marker not in self._buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise WSError("调试连接被关闭")
            self._buf += chunk
        i = self._buf.index(marker) + len(marker)
        out, self._buf = self._buf[:i], self._buf[i:]
        return out

    def _read_exact(self, n):
        while len(self._buf) < n:
            chunk = self.sock.recv(max(4096, n - len(self._buf)))
            if not chunk:
                raise WSError("调试连接被关闭")
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def recv_message(self):
        """读一条完整文本消息（自动处理分片与 ping）。返回 str。"""
        parts = []
        while True:
            hdr = ws_parse_header(self._buf)
            if hdr is None:
                self._buf += self.sock.recv(4096)
                continue
            fin, opcode, n, off = hdr
            body = self._read_exact(off + n)[off:]
            if opcode == 0x9:                      # ping → pong
                self.sock.sendall(ws_frame(body, opcode=0xA))
                continue
            if opcode == 0xA:                      # pong
                continue
            if opcode == 0x8:                      # close
                raise WSError("对端关闭调试连接")
            parts.append(body)
            if fin:
                return b"".join(parts).decode("utf-8", "replace")

    # ---- CDP ----
    def call(self, method, params=None, timeout=25.0):
        """发一条 CDP 命令并等它的 id 回复；期间收到的事件先缓存。"""
        self._id += 1
        mid = self._id
        self.sock.sendall(ws_frame(json.dumps(
            {"id": mid, "method": method, "params": params or {}})))
        deadline = time.time() + timeout
        while True:
            left = deadline - time.time()
            if left <= 0:
                raise WSError("CDP 超时: %s" % method)
            self.sock.settimeout(max(0.5, min(left, 5.0)))
            try:
                msg = json.loads(self.recv_message())
            except socket.timeout:
                continue
            if msg.get("id") == mid:
                if "error" in msg:
                    raise WSError("%s 失败: %s" % (method, msg["error"]))
                return msg.get("result") or {}
            self._pending.append(msg)

    def close(self):
        try:
            self.sock.sendall(ws_frame(b"", opcode=0x8))
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass


# --------------------------------------------------------------------------- #
# 浏览器进程 + 页面操作
# --------------------------------------------------------------------------- #
class Browser(object):
    """一条「持久 profile + 调试端口」的浏览器会话。

    profile 独立于用户日常浏览器：同一站点第二次启动仍是已登录态，
    用户不必每次扫码；退出登录时由调用方决定是否连同 profile 一起删。
    """

    def __init__(self, profile_dir, start_url="about:blank", port=None, exe=None):
        self.exe = exe or find_browser()
        if not self.exe:
            raise WSError("未找到可用的 Edge/Chrome")
        self.profile_dir = profile_dir
        os.makedirs(profile_dir, exist_ok=True)
        self.port = port or free_port()
        self.proc = None
        self._start(start_url)

    def _start(self, start_url):
        args = [
            self.exe,
            "--remote-debugging-port=%d" % self.port,
            "--remote-allow-origins=*",
            "--user-data-dir=%s" % self.profile_dir,
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-features=Translate,MediaRouter",
            start_url,
        ]
        self.proc = subprocess.Popen(args, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
        if wait_devtools(self.port, timeout=25.0, proc=self.proc) is None:
            self.close()
            raise WSError("浏览器调试端口未就绪（端口 %d）" % self.port)

    def alive(self):
        """浏览器还活着吗。

        不能只看 Popen：Edge 常常把首个进程当「启动器」——它把新 profile 交给
        真正的浏览器进程后自己就退了（实测 20:31 登录窗口还在，提交进程早已
        exit）。只认 proc.poll() 会误判成「窗口已被关闭」，登录轮询直接放弃，
        用户明明扫完码却什么都没发生。所以进程没了还要看调试端口是否还在响应。
        """
        if self.proc is not None and self.proc.poll() is None:
            return True
        try:
            http_json("http://127.0.0.1:%d/json/version" % self.port, timeout=1.5)
            return True
        except Exception:
            return False

    def page_target(self):
        """取一个 type=page 的目标（没有就等一会儿）。"""
        for _ in range(25):
            try:
                tabs = http_json("http://127.0.0.1:%d/json/list" % self.port)
            except Exception:
                tabs = []
            for t in tabs:
                if t.get("type") == "page" and t.get("webSocketDebuggerUrl"):
                    return t
            time.sleep(0.4)
        return None

    def page(self, timeout=30.0):
        """连到当前页面，返回 Page 封装（调用方负责 close）。"""
        t = self.page_target()
        if not t:
            raise WSError("没有可用的页面目标")
        return Page(t["webSocketDebuggerUrl"], timeout=timeout)

    def browser_cdp(self, timeout=15.0):
        """连到浏览器级目标（读全部 Cookie 用），返回 WSClient。"""
        v = http_json("http://127.0.0.1:%d/json/version" % self.port, timeout=3.0)
        return WSClient(v["webSocketDebuggerUrl"], timeout=timeout)

    def close(self):
        # 先按 CDP 正常关浏览器：Edge 的启动器进程可能早就退了，只 terminate
        # 那个 PID 什么也关不掉，登录窗口会一直留在桌面上
        if self.proc is None or self.proc.poll() is not None:
            try:
                cdp = self.browser_cdp(timeout=3.0)
                try:
                    cdp.call("Browser.close", {}, timeout=3)
                finally:
                    cdp.close()
            except Exception:
                pass
        if self.proc is not None and self.proc.poll() is None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=6)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
        self.proc = None


class Page(object):
    """页面级 CDP 封装：导航、求值、等条件。"""

    def __init__(self, ws_url, timeout=30.0):
        self.ws = WSClient(ws_url, timeout=timeout)
        try:
            self.ws.call("Page.enable", timeout=10)
        except WSError:
            pass
        try:
            self.ws.call("Runtime.enable", timeout=10)
        except WSError:
            pass

    def navigate(self, url, timeout=30.0):
        self.ws.call("Page.navigate", {"url": url}, timeout=timeout)

    def eval(self, expr, timeout=20.0):
        """执行 JS 表达式并取回值（returnByValue）。"""
        r = self.ws.call("Runtime.evaluate",
                         {"expression": expr, "returnByValue": True,
                          "awaitPromise": True}, timeout=timeout)
        if r.get("exceptionDetails"):
            raise WSError("页面脚本异常: %s" % (r["exceptionDetails"].get("text") or "")[:180])
        return (r.get("result") or {}).get("value")

    def text(self):
        """页面可见文本（用于识别验证页/登录墙）。"""
        try:
            v = self.eval("document.body ? document.body.innerText.slice(0, 4000) : ''")
            return v if isinstance(v, str) else ""
        except WSError:
            return ""

    def wait_for(self, expr, timeout=15.0, interval=0.5):
        """轮询 JS 表达式直到为真；返回 True/False。"""
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                if self.eval(expr):
                    return True
            except WSError:
                pass
            time.sleep(interval)
        return False

    def close(self):
        self.ws.close()
