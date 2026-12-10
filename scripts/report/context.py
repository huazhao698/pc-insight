# -*- coding: utf-8 -*-
"""报告引擎的运行期依赖集合。

``report`` 包不 import ``build_report``：那会造成循环导入，也会让渲染层反向依赖
领域实现。这里用一个不可变的 dataclass 把渲染真正需要的 callable 显式列出来，
由 ``build_report`` 在调用时构造注入。

约束：这里的每个 callable 都必须是既有实现本身（同名字段直接指向原函数），
不允许在注入时做包装或改写，避免出现第二套评分/价格口径。
"""
from dataclasses import dataclass
from typing import Any, Callable, Optional


@dataclass(frozen=True)
class ReportServices:
    """渲染层可用到的全部外部能力（只读调用）。"""

    # ---- 文本与格式化 ----
    esc: Callable[[Any], str]
    fmt_price: Callable[[Any], str]

    # ---- 硬件画像（只读，不重算评分）----
    normalize_config: Callable[[dict], dict]
    cpu_profile: Callable[[dict], dict]
    gpu_profile: Callable[[Any], dict]
    ram_profile: Callable[[dict], dict]
    gpu_name: Callable[[dict], str]
    gpu_short: Callable[[str], str]
    pick_gpu: Callable[[dict], Optional[dict]]
    cpu_power_estimate: Callable[[dict], Any]
    cpu_cool_load: Callable[[dict], Any]
    get_cooler_info: Callable[[list], Optional[dict]]
    ram_freq_note: Callable[[str, Any], str]

    # ---- 方案、状态与文本（沿用既有实现，报告只展示）----
    recommend_cooler: Callable[..., Any]
    estimate_resale: Callable[..., Any]
    build_parts_status: Callable[..., Any]
    build_target_overview: Callable[..., Any]
    build_recommended_systems: Callable[..., Any]
    host_notes: Callable[[dict], Any]
    plan_empty_reason: Callable[..., str]
    safe_json: Callable[..., Any]

    # ---- 运行期环境 ----
    logger: Any
    snap_dir: str