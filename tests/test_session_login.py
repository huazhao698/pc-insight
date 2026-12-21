# -*- coding: utf-8 -*-
"""扫码登录（session_login）回归：域名过滤、登录标记、DPAPI 落盘、登录流程。

重点锁两件事：
  1. 只有真正的登录标记齐了才算登录（淘宝 unb+cookie2 / 京东 thor+pin），
     不能因为看到 `_tb_token_` 这种登录前就有的 Cookie 就误判；
  2. 登录快照加密存储、退出登录能删干净，且换机器/换用户解不开时按未登录处理。
"""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import session_login as S  # noqa: E402


def test_filter_cookies_matches_subdomains():
    cookies = [{"name": "a", "domain": ".taobao.com"},
               {"name": "b", "domain": "s.taobao.com"},
               {"name": "c", "domain": ".tmall.com"},
               {"name": "d", "domain": ".jd.com"},
               {"name": "e", "domain": ".example.com"},
               {"name": "", "domain": ".taobao.com"}]
    got = S.filter_cookies(cookies, S.SITES["taobao"]["domains"])
    assert [c["name"] for c in got] == ["a", "b", "c"]
    got = S.filter_cookies(cookies, S.SITES["jd"]["domains"])
    assert [c["name"] for c in got] == ["d"]


def test_filter_cookies_does_not_match_lookalike_domain():
    cookies = [{"name": "x", "domain": ".faketaobao.com"},
               {"name": "y", "domain": "taobao.com.evil.cn"}]
    assert S.filter_cookies(cookies, S.SITES["taobao"]["domains"]) == []


def test_login_marks_taobao_requires_unb_and_cookie2():
    pre = [{"name": "_tb_token_", "domain": ".taobao.com"},
           {"name": "cookie2", "domain": ".taobao.com"}]
    assert S.login_marks_hit("taobao", pre) == ["cookie2"]
    assert S.is_logged_in("taobao", pre) is False
    full = pre + [{"name": "unb", "domain": ".taobao.com"}]
    assert S.is_logged_in("taobao", full) is True


def test_login_marks_jd_requires_thor_and_pin():
    assert S.is_logged_in("jd", [{"name": "thor", "domain": ".jd.com"}]) is False
    assert S.is_logged_in("jd", [{"name": "thor", "domain": ".jd.com"},
                                 {"name": "pin", "domain": ".jd.com"}]) is True


def test_is_logged_in_unknown_site_is_false():
    assert S.is_logged_in("nope", [{"name": "unb"}, {"name": "cookie2"}]) is False


def test_status_without_session(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "SESSION_DIR", str(tmp_path / "sessions"))
    st = S.status("taobao")
    assert st["logged_in"] is False and st["label"] == "淘宝" and st["reason"]


@pytest.mark.skipif(os.name != "nt", reason="DPAPI 仅 Windows")
def test_dpapi_roundtrip():
    raw = json.dumps({"a": "中文", "n": 1}).encode("utf-8")
    enc = S.dpapi_protect(raw)
    assert enc != raw and len(enc) > 0
    assert json.loads(S.dpapi_unprotect(enc).decode("utf-8"))["a"] == "中文"


@pytest.mark.skipif(os.name != "nt", reason="DPAPI 仅 Windows")
def test_session_save_load_clear(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "SESSION_DIR", str(tmp_path / "sessions"))
    monkeypatch.setattr(S, "PROFILE_ROOT", str(tmp_path / "browser"))
    assert S.load_session("jd") is None
    S.save_session("jd", {"site": "jd", "logged_in": True, "saved_at": "2026-12-21 10:00",
                          "marks": ["thor", "pin"]})
    with open(S.session_path("jd"), "rb") as f:
        assert b"thor" not in f.read(), "快照必须加密落盘，不能出现明文标记"
    assert S.load_session("jd")["logged_in"] is True
    assert S.status("jd")["logged_in"] is True

    prof = S.profile_dir("jd")
    os.makedirs(prof, exist_ok=True)
    with open(os.path.join(prof, "Cookies"), "wb") as f:
        f.write(b"x")
    S.clear_session("jd")
    assert S.load_session("jd") is None
    assert not os.path.isdir(prof), "退出登录要连专用 profile 一起删"


def test_load_session_corrupt_file_returns_none(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "SESSION_DIR", str(tmp_path / "sessions"))
    os.makedirs(S.SESSION_DIR, exist_ok=True)
    with open(S.session_path("taobao"), "wb") as f:
        f.write(b"not encrypted")
    assert S.load_session("taobao") is None
    assert S.status("taobao")["logged_in"] is False


# --------------------------------------------------------------------------- #
# 登录流程：用假 Browser 顶掉真浏览器
# --------------------------------------------------------------------------- #
class _FakeBrowser:
    def __init__(self, cookies_seq, alive=True):
        self.cookies_seq = list(cookies_seq)
        self._alive = alive
        self.closed = False
        self.opens = 0

    def browser_cdp(self, timeout=10):
        class _C:
            def __init__(self, outer):
                self.outer = outer

            def call(self, method, params=None, timeout=15):
                return {"cookies": self.outer.cookies_seq.pop(0)
                        if self.outer.cookies_seq else []}

            def close(self):
                pass
        return _C(self)

    def alive(self):
        return self._alive

    def close(self):
        self.closed = True


def test_open_login_waits_until_marks_then_saves(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "SESSION_DIR", str(tmp_path / "sessions"))
    monkeypatch.setattr(S, "PROFILE_ROOT", str(tmp_path / "browser"))
    seq = [[{"name": "cookie2", "domain": ".taobao.com"}],
           [{"name": "cookie2", "domain": ".taobao.com"},
            {"name": "unb", "domain": ".taobao.com"}]]
    fake = _FakeBrowser(seq)

    def factory(profile, start_url="about:blank"):
        fake.opens += 1
        assert profile.endswith("taobao")
        return fake

    monkeypatch.setattr(S.time, "sleep", lambda s: None)
    res = S.open_login("taobao", timeout=30, browser_factory=factory)
    assert res["ok"] is True and res["cookies"] == 2
    assert S.status("taobao")["logged_in"] is True
    assert fake.opens == 1


def test_open_login_timeout_keeps_window(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "SESSION_DIR", str(tmp_path / "sessions"))
    fake = _FakeBrowser([[]])
    monkeypatch.setattr(S.time, "sleep", lambda s: None)
    # 超时给得很短，靠真实时钟自然过期；不要把 time.time 也钉成常量，
    # 否则 deadline 永远不推进，测试会卡死
    res = S.open_login("jd", timeout=0.01, browser_factory=lambda *a, **k: fake)
    assert res["ok"] is False and "超时" in res["reason"]
    assert res.get("browser") is fake
    assert S.status("jd")["logged_in"] is False


def test_open_login_stops_on_event(tmp_path, monkeypatch):
    import threading
    monkeypatch.setattr(S, "SESSION_DIR", str(tmp_path / "sessions"))
    fake = _FakeBrowser([[]])
    ev = threading.Event()
    ev.set()
    monkeypatch.setattr(S.time, "sleep", lambda s: None)
    res = S.open_login("jd", timeout=30, stop=ev, browser_factory=lambda *a, **k: fake)
    assert res["ok"] is False and res["reason"] == "已取消"


def test_open_login_browser_failure_is_reported(tmp_path):
    def boom(*a, **k):
        raise RuntimeError("没有 Edge")
    res = S.open_login("jd", timeout=5, browser_factory=boom)
    assert res["ok"] is False and "浏览器启动失败" in res["reason"]


def test_open_login_unknown_site():
    assert S.open_login("weibo")["ok"] is False


def test_logged_in_sites(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "SESSION_DIR", str(tmp_path / "sessions"))
    assert S.logged_in_sites() == []
    if os.name == "nt":
        S.save_session("jd", {"site": "jd", "logged_in": True, "saved_at": "x", "marks": []})
        assert S.logged_in_sites() == ["jd"]
