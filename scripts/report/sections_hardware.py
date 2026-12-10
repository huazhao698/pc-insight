# -*- coding: utf-8 -*-
"""硬件详情：功耗测算与电源余量、游戏帧率预估。

两张卡都基于"按型号档位估算"的既有口径（``cpu_power_estimate`` / 显卡档位
``gp["rank"]``），不是实测值，卡片标题与脚注保留"估算"字样，避免被读成实测。
"""
FPS_MAP = {
    3: {"三角洲行动": "180-220", "地平线5": "180-210", "赛博朋克2077": "90-120"},
    2: {"三角洲行动": "120-150", "地平线5": "140-160", "赛博朋克2077": "65-85"},
    1: {"三角洲行动": "80-100", "地平线5": "100-120", "赛博朋克2077": "40-55"},
    0: {"三角洲行动": "40-55", "地平线5": "50-60", "赛博朋克2077": "20-30"},
    -1: {"三角洲行动": "25-35", "地平线5": "30-40", "赛博朋克2077": "10-18"},
}


def power_section(model):
    esc = model.svc.esc
    view = model.power_view()
    if not view:
        return ""
    cp = model.cp
    psu_watt = model.psu_watt
    cpu_tdp = view["cpu_tdp"]
    gpu_tdp_txt = view["gpu_tdp_txt"]
    base_w = view["base_w"]
    total_tdp = view["total_tdp"]
    margin_color = view["margin_color"]
    margin_txt = view["margin_txt"]
    margin_status = view["margin_status"]
    return f"""
        <div class="card">
          <div class="card-title">功耗测算与电源余量（估算）</div>
          <table class="pt">
            <colgroup><col style="width:30%"><col style="width:35%"><col style="width:35%"></colgroup>
            <thead><tr><th>部件</th><th>满载功耗估算</th><th>备注</th></tr></thead>
            <tbody>
              <tr><td><b>CPU</b></td><td class="num">≈{cpu_tdp}W</td><td>{esc(cp['name'])}（按型号/核心估算）</td></tr>
              <tr><td><b>显卡</b></td><td class="num">{gpu_tdp_txt}</td><td>{esc(model.svc.gpu_short(model.svc.gpu_name(model.cfg))) if model.svc.gpu_name(model.cfg) else '核显或无独显'}</td></tr>
              <tr><td><b>主板/内存/硬盘/风扇</b></td><td class="num">≈{base_w}W</td><td>基础功耗</td></tr>
              <tr style="background:#1b2233;"><td><b>整机满载</b></td><td class="num"><b>≈{total_tdp}W</b></td><td>瞬时峰值可能更高</td></tr>
              <tr><td><b>电源额定</b></td><td class="num">{f'{psu_watt}W' if psu_watt else '未填写'}</td><td>来自外设配置</td></tr>
              <tr style="background:#1b2233;"><td><b>电源余量</b></td><td class="num" style="color:{margin_color};font-weight:700;">{margin_txt}</td><td style="color:{margin_color};">{margin_status}</td></tr>
            </tbody>
          </table>
        </div>"""


def game_section(model):
    esc = model.svc.esc
    if not model.cfg:
        return ""
    monitor_hz = model.monitor_hz()
    cur_fps = FPS_MAP.get(model.gp["rank"])
    game_rows = ""
    if cur_fps:
        for gkey, val in cur_fps.items():
            if monitor_hz:
                top = int(val.split("-")[1])
                verdict = (f"可吃满 {monitor_hz}Hz" if top >= monitor_hz else
                           (f"接近 {monitor_hz}Hz" if top >= monitor_hz * 0.8 else "需降画质"))
                hook = f"{verdict}"
            else:
                hook = "未检测到显示器刷新率"
            game_rows += f"""
              <tr><td><b>{esc(gkey)}</b></td><td class="num">{val} fps</td>
                  <td class="dim">{esc(hook)}</td><td class="dim">2K 高画质，估算值</td></tr>"""
        game_note = ("注：帧率为按显卡档位给出的估算区间（非实测），不同游戏/驱动/画质差异较大；"
                     "未识别或核显平台不提供估算。")
    else:
        game_rows = f"""
              <tr><td><b>—</b></td><td class="num">无法估算</td>
                  <td class="dim">显卡型号未收录</td><td class="dim">请提供具体型号或实测帧率</td></tr>"""
        game_note = "注：当前显卡型号不在知识库内，无法给出帧率估算，不做猜测。"
    return f"""
        <div class="card">
          <div class="card-title">游戏帧率预估（2K 高画质 · 估算）</div>
          <table class="pt">
            <colgroup><col style="width:24%"><col style="width:22%"><col style="width:26%"><col style="width:28%"></colgroup>
            <thead><tr><th>游戏</th><th>当前帧率</th><th>显示器匹配</th><th>画质设定</th></tr></thead>
            <tbody>{game_rows}</tbody>
          </table>
          <div class="plan-note">{game_note}</div>
        </div>"""