# -*- coding: utf-8 -*-
"""升级方案展示：升级前后对比、推荐升级方案、整机推荐配置单。

方案本身（选型、预算、总价）全部由``build_report.gen_upgrade_plan`` /
``build_recommended_systems`` 产出，本模块只负责渲染，不参与选型与定价。
"""
def upgrade_compare(model):
    esc = model.svc.esc
    plan = model.plan
    if not plan:
        return ""
    changed = {}
    for it in plan[0].get("items", []):
        if it.get("part") in ("显卡", "CPU"):
            changed.setdefault(it["part"], it)
    if not changed:
        return ""
    comp_rows = ""
    if "CPU" in changed:
        old_cp, new_cp = model.cp, model.svc.cpu_profile({"name": changed["CPU"]["model"]})
        delta = (f"档位 {old_cp['label']} → {new_cp['label']}" if new_cp["rank"] is not None
                 else "目标型号档位未收录，性能以实测为准")
        comp_rows += f"""<tr><td><b>CPU</b></td><td>{esc(old_cp['name'])}</td><td>{esc(changed['CPU']['model'])}</td><td class="dim">{esc(delta)}</td></tr>"""
    if "显卡" in changed:
        old_gp = model.gp
        new_gp = model.svc.gpu_profile(changed["显卡"]["model"])
        delta = (f"档位 {old_gp['label']} → {new_gp['label']}" if (new_gp["rank"] is not None and old_gp["rank"] is not None)
                 else "目标型号档位未收录，性能以实测为准")
        comp_rows += f"""<tr><td><b>显卡</b></td><td>{esc(model.svc.gpu_short(model.svc.gpu_name(model.cfg)) or '未检测到')}</td><td>{esc(changed['显卡']['model'])}</td><td class="dim">{esc(delta)}</td></tr>"""
    return f"""
        <div class="card">
          <div class="card-title">升级前后对比（{esc(plan[0]['title'])}）</div>
          <table class="pt">
            <colgroup><col style="width:14%"><col style="width:32%"><col style="width:30%"><col style="width:24%"></colgroup>
            <thead><tr><th>项目</th><th>当前</th><th>升级后</th><th>档位变化（估算）</th></tr></thead>
            <tbody>{comp_rows}</tbody>
          </table>
          <div class="plan-note">档位变化为型号识别的定性判断，不是跑分；实际帧率受 CPU、内存、散热与游戏设置影响。</div>
        </div>"""


def _price_text(fmt_price, it):
    """方案条目价格文本：缺价 —；内置参考 / 回退价加「估算」，与行情现价区分。"""
    txt = fmt_price(it.get("price"))
    if it.get("est") and txt != "—":
        return "%s（估算）" % txt
    return txt


def plan_cards(model):
    esc = model.svc.esc
    fmt_price = model.svc.fmt_price
    plank = ""
    for p in model.plan:
        items = ""
        for it in p.get("items", []):
            items += f"""<div class="plan-item"><span>{esc(it['part'])}</span><b>{esc(it['model'])}</b><span class="price">{esc(_price_text(fmt_price, it))}</span><a href="{esc(it.get('link','#'))}" target="_blank">比价</a></div>"""
        plank += f"""
        <div class="card plan">
          <div class="plan-head"><span class="plan-title">{esc(p['title'])}</span><span class="plan-budget">{esc(p['budget'])}</span></div>
          {items}
          <div class="plan-note">{esc(p['note'])}</div>
          <span class="ptag-note">价格性质：方案条目未带结构化性质字段，标注为性质未标注；总价按报告行情原价相加，不区分价格性质。</span>
        </div>"""
    if not plank:
        reason = model.svc.plan_empty_reason(
            model.cfg, model.prices, model.psu_watt, model.budget, model.usage, model.periphs)
        plank = f'<div class="card">{esc(reason)}</div>'
    return plank


def recommended_systems(model):
    esc = model.svc.esc
    fmt_price = model.svc.fmt_price
    html = ""
    try:
        for p in model.svc.build_recommended_systems(model.prices):
            ritems = ""
            for it in p["items"]:
                ritems += f"""<div class="plan-item"><span>{esc(it['part'])}</span><b>{esc(it['model'])}</b><span class="price">{esc(_price_text(fmt_price, it))}</span><a href="{esc(it.get('link','#'))}" target="_blank">比价</a></div>"""
            html += f"""
        <div class="card plan">
          <div class="plan-head"><span class="plan-title">{esc(p['title'])}</span><span class="plan-budget">{esc(p['budget'])}</span></div>
          {ritems}
          <div class="plan-note">{esc(p['note'])}</div>
          <span class="ptag-note">价格性质：配置单条目未带结构化性质字段，标注为性质未标注；总价按报告行情原价相加，不区分价格性质。</span>
        </div>"""
    except Exception:
        model.svc.logger.exception("整机推荐生成失败")
        html = ""
    if not html:
        html = '<div class="card">行情库为空或推荐配置生成失败，请检查 data/prices.json。</div>'
    return html