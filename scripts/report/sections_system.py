# -*- coding: utf-8 -*-
"""整机状态类卡片：核心结论、开发者实测备注、配置快照对比、装机进度看板、
目标配置总览、散热器兼容核对、二手残值估算。

这些卡片描述的是"这台机器的现状与下一步"，数据分别来自
``plan_empty_reason`` / ``host_notes`` / 快照文件 / ``build_parts_status`` /
``build_target_overview`` / ``recommend_cooler`` / ``estimate_resale``，
本模块只做排版，不新增任何判断口径。
"""
def conclusion(model):
    esc = model.svc.esc
    if model.plan:
        rp = model.rp
        return f"""
  <div style="background:linear-gradient(135deg,#11241a,#161c2c);border:1px solid #2b8a3e;border-radius:12px;padding:18px 22px;margin-bottom:22px;">
    <div style="font-size:13px;color:#7ee0a3;font-weight:700;margin-bottom:8px;">📌 核心结论</div>
    <div style="font-size:15px;line-height:1.8;">
      当前最大短板是 <b style="color:#ff8a8a;">{esc(model.bottleneck)}</b>。<br>
      最推荐方案：<b style="color:#ffb45c;">{esc(model.plan[0]['title'])}</b>（<b style="color:#7ee0a3;">{esc(model.plan[0]['budget'])}</b>）。<br>
      内存现状：{rp['total_gb']}GB {esc(rp['type'])} {rp['speed_mhz']}MHz —— {esc(model.svc.ram_freq_note(rp['type'], rp['speed_mhz']))}。
    </div>
  </div>"""
    reason = model.svc.plan_empty_reason(
        model.cfg, model.prices, model.psu_watt, model.budget, model.usage, model.periphs)
    return f"""
  <div style="background:linear-gradient(135deg,#161c2c,#131c2e);border:1px solid #26314a;border-radius:12px;padding:18px 22px;margin-bottom:22px;">
    <div style="font-size:13px;color:#8fb3ff;font-weight:700;margin-bottom:8px;">📌 核心结论</div>
    <div style="font-size:15px;line-height:1.8;">{esc(reason)}</div>
  </div>"""


def host_notes_section(model):
    esc = model.svc.esc
    notes = model.svc.host_notes(model.cfg)
    if not notes:
        return ""
    blocks = ""
    for n in notes:
        bullets = "".join(f"<li>{esc(b)}</li>" for b in (n.get("bullets") or []))
        blocks += f"""<div style="margin-bottom:10px;"><b>{esc(n.get('title','开发者实测备注'))}</b><ul style="margin:6px 0 0 18px;padding:0;line-height:1.85;">{bullets}</ul></div>"""
    return f"""
        <div class="card">
          <div class="card-title">开发者本机实测备注（仅当配置匹配时显示）</div>
          <div class="plan-note" style="font-size:13px;">{blocks}</div>
        </div>"""


def snapshot_section(model):
    esc = model.svc.esc
    view = model.snapshot_view()
    if not view:
        return ""
    return f"""
        <div class="card">
          <div class="card-title">配置快照对比（上次：{view['date']}）</div>
          <table class="pt">
            <colgroup><col style="width:20%"><col style="width:40%"><col style="width:40%"></colgroup>
            <thead><tr><th>部件</th><th>上次配置</th><th>当前配置</th></tr></thead>
            <tbody>
              <tr><td><b>CPU</b></td><td>{esc(view['last_cpu'])}</td><td>{esc(view['cur_cpu'])}{view['cpu_changed']}</td></tr>
              <tr><td><b>显卡</b></td><td>{esc(view['last_gpu'])}</td><td>{esc(view['cur_gpu'])}{view['gpu_changed']}</td></tr>
            </tbody>
          </table>
        </div>"""


def parts_status_section(model):
    esc = model.svc.esc
    statuses = model.svc.build_parts_status(model.cfg, model.periphs)
    if not statuses:
        return ""
    sr = ""
    for part, model_name, status, color in statuses:
        sr += f"""
            <tr><td><b>{esc(part)}</b></td><td>{esc(model_name)}</td>
                <td><span style="color:{color};font-weight:700;">{esc(status)}</span></td></tr>"""
    return f"""
        <div class="card">
          <div class="card-title">装机进度看板</div>
          <table class="pt">
            <colgroup><col style="width:22%"><col style="width:56%"><col style="width:22%"></colgroup>
            <thead><tr><th>部件</th><th>型号</th><th>状态</th></tr></thead>
            <tbody>{sr}</tbody>
          </table>
          <div class="plan-note">图例：使用中/在役（蓝）· 已装机（绿）· 待装机（橙）· 已退役/备用（灰）。</div>
        </div>"""


def target_section(model):
    esc = model.svc.esc
    overview = model.svc.build_target_overview(model.cfg, model.periphs)
    if overview:
        tr = ""
        for part, cur, goal in overview:
            tr += f"""
            <tr><td><b>{esc(part)}</b></td><td>{esc(cur)}</td>
                <td class="low">{esc(goal)}</td></tr>"""
        return f"""
        <div class="card">
          <div class="card-title">目标配置总览（当前 → 升级完成）</div>
          <table class="pt">
            <colgroup><col style="width:14%"><col style="width:43%"><col style="width:43%"></colgroup>
            <thead><tr><th>部件</th><th>当前实际</th><th>升级完成</th></tr></thead>
            <tbody>{tr}</tbody>
          </table>
          <div class="plan-note">仅列出外设库中标记为「待装机」且与当前检测不一致的部件。</div>
        </div>"""
    return f"""
        <div class="card">
          <div class="card-title">目标配置总览（未检测到待装机部件）</div>
          <div class="plan-note" style="font-size:13.5px;line-height:1.9;">
            未在外设库中发现「待装机」项，因此没有"当前 → 目标"的差异可对比。<br>
            当前可关注项：<b>{esc(model.bottleneck)}</b>；如需规划整机目标，可在「我的外设」中把待装部件标记为「待装机」。
          </div>
        </div>"""


def cooler_section(model):
    esc = model.svc.esc
    svc = model.svc
    cpu_tdp_est = model.cool_need or 180
    for p in model.periphs or []:
        if "待装机" in p.get("part", "") and p.get("model"):
            cpu_tdp_est = max(cpu_tdp_est, svc.cpu_cool_load({"name": p.get("model", "")}))
    cooler_rec, cooler_err = svc.recommend_cooler(model.periphs or [], cpu_tdp=cpu_tdp_est)
    if cooler_rec:
        best = cooler_rec["recommended"]
        case_h = cooler_rec["case_height"]
        usable_h = cooler_rec.get("usable_height", case_h - 8)
        rows_html = ""
        for c in cooler_rec["compatible_list"]:
            is_best = "★" if c["name"] == best["name"] else ""
            rows_html += f"""
            <tr>
              <td>{is_best} <b>{esc(c['name'])}</b></td>
              <td class="dim">{esc(c['type'])}</td>
              <td class="num">{c['height']}mm</td>
              <td class="num">{c['tdp']}W</td>
              <td class="num low">¥{c['price']}（估算）</td>
              <td class="dim">余量{case_h - c['height']}mm</td>
              <td>{'✅ 兼容' if c.get('am5') else '—'}</td>
            </tr>"""
        if model.cooler_adequate and model.cooler:
            status_note = (f"当前在用 <b>{esc(model.cooler['model'])}</b>，标称解热 {model.cooler.get('tdp')}W，"
                           f"CPU 满载需求估算 ≈{model.cool_need}W —— 已覆盖，无需更换。"
                           f"下表仅为未来换平台时的备选参考。")
        else:
            status_note = (f"未检测到可用的在用散热器信息，或解热不足 ≈{model.cool_need}W；"
                           f"按机箱限高 {case_h}mm（保守可用 {usable_h}mm）推荐下表型号，实际以扣具与机箱为准。")
        return f"""
        <div class="card">
          <div class="card-title">散热器状态与兼容核对（机箱限高 {case_h}mm · 保守可用 ≈{usable_h}mm）</div>
          <table class="pt">
            <colgroup><col style="width:26%"><col style="width:16%"><col style="width:10%"><col style="width:10%"><col style="width:10%"><col style="width:12%"><col style="width:16%"></colgroup>
            <thead><tr><th>型号</th><th>类型</th><th>高度</th><th>压制</th><th>价格(估算)</th><th>侧板余量</th><th>AM5</th></tr></thead>
            <tbody>{rows_html}</tbody>
          </table>
          <div class="plan-note">{status_note}</div>
        </div>"""
    if cooler_err:
        return f"""
        <div class="card">
          <div class="card-title">散热器兼容性检测</div>
          <div class="plan-note">{esc(cooler_err)}</div>
        </div>"""
    return ""


def resale_section(model):
    esc = model.svc.esc
    data = model.svc.estimate_resale(model.cfg, model.periphs, model.prices)
    if not data:
        return ""
    rr = ""
    for part, part_model, price, note in data:
        rr += f"""
            <tr><td><b>{esc(part)}</b></td><td>{esc(part_model)}</td>
                <td class="num low">{esc(price)}</td><td class="dim">{esc(note)}</td></tr>"""
    return f"""
        <div class="card">
          <div class="card-title">二手残值估算（升级可回收）</div>
          <table class="pt">
            <colgroup><col style="width:14%"><col style="width:40%"><col style="width:22%"><col style="width:24%"></colgroup>
            <thead><tr><th>部件</th><th>型号</th><th>二手估价</th><th>备注</th></tr></thead>
            <tbody>{rr}</tbody>
          </table>
          <div class="plan-note">注：以上为按行情现价折价的估算区间，实际成色/箱说/保修影响浮动 ±20%。</div>
        </div>"""