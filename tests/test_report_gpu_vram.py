# -*- coding: utf-8 -*-
"""显存容量文字：驱动上报的可用显存不能直接截断成 GB。

nvidia-smi 对 16GB 卡常见报 16303 / 16376 MiB，换算成 GiB 是 15.92 / 15.99，
旧实现 int() 截断会显示“显存15GB”，与概览卡“16GB · 35°C”自相矛盾。
现在统一走 build_report.vram_text()，按最近整数 GiB 取整，GUI 概览卡与评语同源。
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import build_report as B      # noqa: E402
import support                # noqa: E402


def _cfg(vram_gb):
    return support.make_cfg(
        "12th Gen Intel(R) Core(TM) i5-14600KF", 14, 20,
        "NVIDIA GeForce RTX 5070 Ti", vram_gb, 32, "DDR4", 2400, 4,
        1000, "MSI M450 1TB", "Maxsun", "MS-Terminator B760M D4")


def gpu_note(vram_gb):
    rows = B.evaluate(_cfg(vram_gb), support.base_periphs())
    return {r[0]: r[3] for r in rows}["显卡"]


# ---------------------------------------------------------------- 真机口径
def test_16gb_card_reported_as_16303mib_shows_16gb():
    """本机 RTX 5070 Ti 的真实上报值（16303 MiB）必须显示 16GB。"""
    note = gpu_note(16303 / 1024)
    assert "显存16GB" in note
    assert "显存15GB" not in note


def test_16gb_card_reported_as_16376mib_shows_16gb():
    """另一批驱动对同容量卡报 16376 MiB，同样不能掉到 15GB。"""
    assert "显存16GB" in gpu_note(16376 / 1024)


def test_8gb_card_reported_slightly_under_nominal_stays_8gb():
    note = gpu_note(8188 / 1024)
    assert "显存8GB" in note


def test_missing_vram_does_not_print_zero_gb():
    cfg = _cfg(16)
    cfg["gpu"][0]["vram_bytes"] = None
    rows = B.evaluate(cfg, support.base_periphs())
    note = {r[0]: r[3] for r in rows}["显卡"]
    assert "显存" not in note


def test_zero_vram_does_not_print_zero_gb():
    """虚拟显示器等上报 0 字节时，不显示“显存0GB”。"""
    cfg = _cfg(16)
    cfg["gpu"][0]["vram_bytes"] = 0
    rows = B.evaluate(cfg, support.base_periphs())
    note = {r[0]: r[3] for r in rows}["显卡"]
    assert "显存" not in note


# ---------------------------------------------------------------- 取值边界
def test_vram_text_rounds_to_nearest_gib():
    assert B.vram_text(17094934528) == "16GB"        # 16303 MiB
    assert B.vram_text(17175674880) == "16GB"        # 16380 MiB
    assert B.vram_text(8589934592) == "8GB"
    assert B.vram_text(12884901888) == "12GB"
    assert B.vram_text(25769803776) == "24GB"


@pytest.mark.parametrize("bad", [None, "", "16GB", "  ", 0, -1, 0.5, 1024, [], {}, True])
def test_vram_text_rejects_junk_without_raising(bad):
    """非数值、负数、小到无意义的字节数一律返回空串，交给调用方兜底。"""
    assert B.vram_text(bad) == ""


def test_evaluate_and_gui_share_one_vram_text():
    """GUI 概览卡不再自己算一份格式，避免两处口径再次分叉。"""
    src = os.path.join(ROOT, "scripts", "app.py")
    with open(src, "r", encoding="utf-8-sig") as f:
        text = f.read()
    assert "build_report.vram_text(" in text
    assert "/1024**3:.0f" not in text