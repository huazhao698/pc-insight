# -*- coding: utf-8 -*-
"""CDP 客户端（browser_cdp）回归：帧编解码、握手、消息路由。

这些是「登录态取价」链路的底座——WS 帧错了或 id 匹配错了，表面上只是
「抓不到价」，实际会一直等超时。所以用本地假服务端把协议行为钉死。
"""
import json
import os
import socket
import struct
import sys
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import browser_cdp as B  # noqa: E402


def _unmask(frame):
    """测试用：把客户端帧解回明文，顺带校验掩码位与长度编码。"""
    b0, b1 = frame[0], frame[1]
    assert b0 & 0x80, "客户端帧必须 FIN"
    assert b1 & 0x80, "客户端帧必须置掩码位"
    n = b1 & 0x7F
    off = 2
    if n == 126:
        n = struct.unpack("!H", frame[2:4])[0]
        off = 4
    elif n == 127:
        n = struct.unpack("!Q", frame[2:10])[0]
        off = 10
    mask = frame[off:off + 4]
    body = frame[off + 4:off + 4 + n]
    return bytes(b ^ mask[i % 4] for i, b in enumerate(body))


def test_ws_frame_roundtrip_short():
    f = B.ws_frame("hello")
    assert f[0] == 0x81
    assert _unmask(f) == b"hello"


def test_ws_frame_roundtrip_medium_and_long():
    mid = "x" * 300
    assert _unmask(B.ws_frame(mid)) == mid.encode()
    long = "y" * 70000
    assert len(B.ws_frame(long)) == 70000 + 2 + 8 + 4
    assert _unmask(B.ws_frame(long)) == long.encode()


def test_ws_frame_uses_bytes_payload_and_custom_opcode():
    f = B.ws_frame(b"\x01\x02", opcode=0xA)
    assert f[0] == 0x8A
    assert _unmask(f) == b"\x01\x02"


def test_ws_parse_header_partial_returns_none():
    assert B.ws_parse_header(b"") is None
    assert B.ws_parse_header(b"\x81") is None
    # 126 长度但正文还没到
    assert B.ws_parse_header(b"\x81\x7e\x01") is None


@pytest.mark.parametrize("n,enc", [(5, b"\x05"), (200, b"\x7e" + struct.pack("!H", 200)),
                                   (70000, b"\x7f" + struct.pack("!Q", 70000))])
def test_ws_parse_header_lengths(n, enc):
    buf = bytes([0x81]) + enc
    fin, opcode, length, off = B.ws_parse_header(buf)
    assert fin is True and opcode == 0x1 and length == n


def test_free_port_is_usable():
    p = B.free_port()
    assert isinstance(p, int) and 1024 < p < 65536
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", p))
    finally:
        s.close()


def test_find_browser_returns_existing_path_or_none():
    p = B.find_browser()
    if p is not None:
        assert os.path.isfile(p)


# --------------------------------------------------------------------------- #
# 假 CDP 服务端：完成握手，按 id 回一条 result / error，并在中间插一条事件
# --------------------------------------------------------------------------- #
def _send_text(conn, text):
    """服务端→客户端必须不掩码；这里手工组帧，顺便验证客户端能读未掩码帧。"""
    data = text.encode("utf-8")
    head = bytearray([0x81])
    n = len(data)
    if n < 126:
        head.append(n)
    elif n < 65536:
        head.append(126)
        head += struct.pack("!H", n)
    else:
        head.append(127)
        head += struct.pack("!Q", n)
    conn.sendall(bytes(head) + data)


def _server_parse(buf):
    """服务端视角解一帧（可能带掩码）：返回 (n, mask, data_off) 或 None。"""
    if len(buf) < 2:
        return None
    b1 = buf[1]
    masked = bool(b1 & 0x80)
    n = b1 & 0x7F
    off = 2
    if n == 126:
        if len(buf) < 4:
            return None
        n = struct.unpack("!H", buf[2:4])[0]
        off = 4
    elif n == 127:
        if len(buf) < 10:
            return None
        n = struct.unpack("!Q", buf[2:10])[0]
        off = 10
    mask = b""
    if masked:
        if len(buf) < off + 4:
            return None
        mask = buf[off:off + 4]
        off += 4
    return n, mask, off


class _FakeCDPServer(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.port = self.sock.getsockname()[1]
        self.received = []
        self._stop = False

    def run(self):
        try:
            conn, _ = self.sock.accept()
        except OSError:
            return
        try:
            buf = b""
            while b"\r\n\r\n" not in buf:
                chunk = conn.recv(4096)
                if not chunk:
                    return
                buf += chunk
            conn.sendall(b"HTTP/1.1 101 Switching Protocols\r\n"
                         b"Upgrade: websocket\r\nConnection: Upgrade\r\n"
                         b"Sec-WebSocket-Accept: x\r\n\r\n")
            self._serve(conn)
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def _serve(self, conn):
        buf = b""
        while not self._stop:
            while True:
                parsed = _server_parse(buf)
                if parsed is None:
                    break
                n, mask, off = parsed
                if len(buf) < off + n:
                    break
                body = buf[off:off + n]
                if mask:
                    body = bytes(b ^ mask[i % 4] for i, b in enumerate(body))
                buf = buf[off + n:]
                msg = json.loads(body.decode())
                self.received.append(msg)
                # 先推一条事件（无 id），验证客户端会跳过它继续等自己的 id
                _send_text(conn, json.dumps({"method": "Page.frameNavigated",
                                             "params": {}}))
                if msg["method"] == "Boom":
                    _send_text(conn, json.dumps(
                        {"id": msg["id"], "error": {"message": "nope"}}))
                else:
                    _send_text(conn, json.dumps(
                        {"id": msg["id"], "result": {"ok": msg["method"]}}))
            time.sleep(0.05)
            try:
                more = conn.recv(4096)
                if not more:
                    return
                buf += more
            except OSError:
                return


def test_ws_client_handshake_and_call():
    srv = _FakeCDPServer()
    srv.start()
    cli = B.WSClient("ws://127.0.0.1:%d/devtools/browser/x" % srv.port, timeout=5)
    try:
        r = cli.call("Storage.getCookies", {}, timeout=5)
        assert r == {"ok": "Storage.getCookies"}
        assert srv.received[0]["method"] == "Storage.getCookies"
        with pytest.raises(B.WSError):
            cli.call("Boom", {}, timeout=5)
    finally:
        cli.close()
        srv._stop = True
        srv.sock.close()


def test_ws_handshake_rejected():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    def answer():
        conn, _ = srv.accept()
        conn.recv(4096)
        conn.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
        conn.close()

    threading.Thread(target=answer, daemon=True).start()
    with pytest.raises(B.WSError):
        B.WSClient("ws://127.0.0.1:%d/x" % port, timeout=3)
    srv.close()


def test_http_json_reads_devtools_endpoint():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    def answer():
        conn, _ = srv.accept()
        conn.recv(4096)
        body = b'{"Browser":"Edge/159.0"}'
        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                     b"Content-Length: %d\r\n\r\n" % len(body) + body)
        conn.close()

    threading.Thread(target=answer, daemon=True).start()
    assert B.http_json("http://127.0.0.1:%d/json/version" % port, timeout=3)["Browser"].startswith("Edge")


# ------------------------------------------------------------------ Browser 生命周期
class _DeadProc(object):
    """模拟「启动器进程已退出」：Edge 把 profile 交给新进程后自己就退了。"""

    def poll(self):
        return 0

    def terminate(self):
        raise AssertionError("进程早就退了，不该再 terminate")

    def wait(self, timeout=None):
        return 0

    def kill(self):
        raise AssertionError("不该 kill")


def _one_shot_http(payload):
    """起一个只回一次的 HTTP 服务，返回端口。"""
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    body = json.dumps(payload).encode()

    def answer():
        try:
            conn, _ = srv.accept()
            conn.recv(4096)
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                         b"Content-Length: %d\r\n\r\n" % len(body) + body)
            conn.close()
        except OSError:
            pass
        finally:
            srv.close()

    threading.Thread(target=answer, daemon=True).start()
    return port


def _browser_with(port, proc):
    br = B.Browser.__new__(B.Browser)      # 不真的起浏览器
    br.port = port
    br.proc = proc
    br.profile = ""
    return br


def test_browser_alive_when_launcher_process_died_but_port_answers():
    """回归：只认 proc.poll() 会把「Edge 启动器已退出但窗口还在」误判成窗口关闭。"""
    port = _one_shot_http({"Browser": "Edg/159.0"})
    br = _browser_with(port, _DeadProc())
    assert br.alive() is True


def test_browser_dead_when_port_silent():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    port = srv.getsockname()[1]
    srv.close()                            # 端口没人听
    br = _browser_with(port, _DeadProc())
    assert br.alive() is False


def test_close_sends_browser_close_when_process_gone(monkeypatch):
    """进程没了还要靠 CDP 关窗口，否则登录窗口一直留在桌面上。"""
    calls = []

    class Cdp(object):
        def call(self, method, params=None, timeout=15):
            calls.append(method)
            return {}

        def close(self):
            calls.append("ws-close")

    br = _browser_with(1, _DeadProc())
    monkeypatch.setattr(B.Browser, "browser_cdp", lambda self, timeout=15.0: Cdp())
    br.close()
    assert "Browser.close" in calls and calls[-1] == "ws-close"
    assert br.proc is None


def test_close_survives_cdp_failure(monkeypatch):
    br = _browser_with(1, _DeadProc())

    def boom(self, timeout=15.0):
        raise B.WSError("端口没了")

    monkeypatch.setattr(B.Browser, "browser_cdp", boom)
    br.close()
    assert br.proc is None
