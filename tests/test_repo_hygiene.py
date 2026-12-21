# -*- coding: utf-8 -*-
"""仓库卫生门禁：登录态、缓存、本机配置一律不许进版本库。

这几条不是风格问题：仓库是公开的，一旦 commit 了 Cookie 快照或本机路径，
再删文件也留在历史里。所以用测试把底线钉住。
"""
import os
import re
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

REQUIRED_IGNORES = (
    "sessions/",
    "browser/",
    "*.bin",
    "shop_cache.json",
    "live_cache.json",
    "price_history.jsonl",
    "data/config.json",
    "data/peripherals.json",
    "data/host_notes.json",
    "data/hardware.db",
)

FORBIDDEN_TRACKED = re.compile(
    r"(^|/)(sessions|browser)/|\.bin$|shop_cache\.json$|live_cache\.json$|"
    r"price_history\.jsonl$|data/(config|config\.local|peripherals|host_notes)\.json$|"
    r"data/hardware\.db$", re.IGNORECASE)


def _git(*args):
    try:
        out = subprocess.run(["git"] + list(args), cwd=ROOT, capture_output=True, text=True,
                             timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    return out.stdout


def test_gitignore_covers_login_state_and_cache():
    path = os.path.join(ROOT, ".gitignore")
    text = open(path, encoding="utf-8").read()
    missing = [p for p in REQUIRED_IGNORES if p not in text]
    assert not missing, "、".join(missing)


def test_no_login_state_or_cache_is_tracked():
    listing = _git("ls-files")
    if listing is None:
        pytest.skip("不在 git 工作区里（例如解压后的发行包）")
    bad = [f for f in listing.splitlines() if f.strip() and FORBIDDEN_TRACKED.search(f)]
    assert bad == [], "以下文件不该入库：%s" % "、".join(bad)


def test_no_credential_values_in_sources():
    """允许出现 Cookie 名字（文档要解释判定规则），但绝不能出现值。"""
    listing = _git("ls-files")
    if listing is None:
        pytest.skip("不在 git 工作区里")
    pattern = re.compile(r"(?:unb|cookie2|thor|pin)=\s*[0-9A-Za-z%_\-]{6,}")
    hits = []
    for rel in listing.splitlines():
        if not rel.strip() or not rel.lower().endswith((".py", ".md", ".json", ".ps1", ".txt")):
            continue
        full = os.path.join(ROOT, rel)
        if not os.path.isfile(full):
            continue
        try:
            text = open(full, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        if pattern.search(text):
            hits.append(rel)
    assert hits == [], "疑似写了凭据值：%s" % "、".join(hits)


def test_runtime_state_dir_is_outside_repo():
    """登录态与缓存必须落在 %APPDATA%，不能落在仓库目录里。"""
    import sys
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import session_login

    base = os.path.abspath(session_login.SESSION_DIR)
    profile = os.path.abspath(session_login.profile_dir("taobao"))
    repo = os.path.abspath(ROOT)
    assert not base.startswith(repo + os.sep), "登录快照落在仓库目录：%s" % base
    assert not profile.startswith(repo + os.sep), "浏览器 profile 落在仓库目录：%s" % profile
