# -*- coding: utf-8 -*-
"""GUI 层回归：行情页的登录按钮、登录态文案、停止抓取、电商价在表格里的呈现。

只测「界面把状态摆对了没有」，不真的开浏览器（扫码需要人）。真实登录流程在
test_session_login / test_fetch_shop 里用假浏览器覆盖，真机链路在冒烟里人工过。
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import app as A              # noqa: E402
import session_login as S    # noqa: E402
import support               # noqa: E402
from gui_harness import Gui, by_text  # noqa: E402


@pytest.fixture()
def gui(tmp_path, monkeypatch):
    # 登录快照与专用 profile 都落到本次临时目录，绝不碰真实 %APPDATA%
    monkeypatch.setattr(S, "SESSION_DIR", str(tmp_path / "sessions"))
    monkeypatch.setattr(S, "PROFILE_ROOT", str(tmp_path / "browser"))
    with Gui(tmp_path, cfg=support.CONFIGS["A"]["cfg"]) as g:
        yield g


def _goto_prices(g):
    g.app.nav("prices") if hasattr(g.app, "nav") else None
    g.root.update()


def test_prices_page_has_login_buttons(gui):
    page = gui.app.pages["prices"]
    assert by_text(page, "登录淘宝") is not None
    assert by_text(page, "登录京东") is not None
    assert by_text(page, "停止抓取") is not None
    assert str(gui.app.btn_stop.cget("state")) == "disabled"


def test_login_state_text_defaults_to_not_logged_in(gui):
    txt = gui.app._login_state_text()
    assert "淘宝未登录" in txt and "京东未登录" in txt


def test_sync_login_buttons_reflects_saved_session(gui, tmp_path):
    S.save_session("taobao", {"site": "taobao", "logged_in": True,
                              "saved_at": "2026-12-21 16:00", "marks": ["unb", "cookie2"]})
    gui.app._sync_login_buttons()
    assert "退出" in str(gui.app.btn_login_tb.cget("text"))
    assert "登录京东" == str(gui.app.btn_login_jd.cget("text"))


def test_meta_line_shows_login_state(gui):
    gui.app._update_prices_tab()
    meta = str(gui.app.lbl_price_meta.cget("text"))
    assert "登录：" in meta and "未登录" in meta


def test_stop_live_sets_status(gui):
    import threading
    gui.app._live_stop = threading.Event()
    gui.app.btn_stop.configure(state="normal")
    gui.app.stop_live()
    assert gui.app._live_stop.is_set() is True
    assert "停止" in gui.status()


def test_shop_price_renders_in_table(gui):
    shop = {"items": {"RTX 5070 Ti 16G": {
                "taobao": {"price": 8299, "title": "索泰 5070Ti", "url": "u", "shop": "索泰旗舰店"},
                "jd": {"price": 8399, "title": "索泰 5070Ti", "url": "v", "shop": "索泰自营"}}},
            "ok": 1, "total": 14, "sites": ["taobao", "jd"], "ended_at": "2026-12-21 16:20"}
    n = A.apply_shop(gui.app.prices, shop)
    assert n >= 1
    gui.app._update_prices_tab()
    rows = []
    for iid in gui.app.tree_prices.get_children():
        rows.append(gui.app.tree_prices.item(iid, "values"))
    hit = [r for r in rows if r[1] == "RTX 5070 Ti 16G"]
    assert hit, "行情表里应能找到该型号行"
    name, cur, source = hit[0][1], hit[0][2], hit[0][4]
    assert "8,299" in str(cur)
    assert "淘宝·实时" in source and "淘宝¥8,299" in source and "京东¥8,399" in source
    assert "电商实时价" in source


def test_logout_removes_site_from_shop_cache(gui, tmp_path, monkeypatch):
    cache_path = os.path.join(str(tmp_path), "shop_cache.json")
    monkeypatch.setattr(A, "SHOP_CACHE", cache_path)
    A._save_shop_cache({"items": {"RTX 5070 Ti 16G": {"taobao": {"price": 8299},
                                                      "jd": {"price": 8399}}},
                        "ok": 1, "sites": ["taobao", "jd"], "ended_at": "x"})
    S.save_session("taobao", {"site": "taobao", "logged_in": True,
                              "saved_at": "2026-12-21 16:00", "marks": []})
    gui.app.do_login("taobao")          # 已登录 → 走退出分支，messagebox 已被桩成 True
    left = A._load_shop_cache()
    assert "taobao" not in (left["items"]["RTX 5070 Ti 16G"] or {})
    assert left["sites"] == ["jd"]
    assert S.status("taobao")["logged_in"] is False
    assert "退出登录" in gui.status()


def test_login_guard_when_window_open(gui):
    gui.app._logging_in = True
    gui.app.do_login("jd")
    assert "请先在窗口里完成扫码" in gui.status()
