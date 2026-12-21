# -*- coding: utf-8 -*-
"""价格与行情展示。

只负责把 ``data/prices.json`` 的条目渲染成行情卡片：现价/历史最低/历史最高/
涨跌/价格位置/性价比/平台与店铺/比价链接。

口径保持重构前一致：条目自带 ``live_fetched_at`` 或来源含 "ZOL" 记为实时抓取，
否则标注为内置基线；价格数值原样展示，不做任何再匹配或估算。
缺价（字段缺失 / None / 空串 / 非数值 / 0）显示 —，不再回退成 ¥0（DEV-270-004A）。

DEV-270-004B：来源格追加「价格性质」标签。标签只来自条目自带的 ``price_type`` /
``verification_status`` / ``price_scope`` 结构化字段；没有就显示「性质未标注」，
不按平台名或来源文字推断。人工审核桥接表只作并列证据，不参与原价。
"""
def _money(v):
    """价格单元格：有效数值按原格式加千分位，缺价显示 —。"""
    return "—" if v is None else f"¥{v:,}"


def render(model):
    esc = model.svc.esc
    cards = ""
    for cat in model.price_view():
        items_html = ""
        for it in cat["items"]:
            tag = it.get("basis_txt") or ("ZOL 实时" if it["is_live"] else "内置基线")
            if it["is_live"]:
                src_cell = (f'<b style="color:#c3cbdb;font-weight:600;">{esc(it["plat"])}</b><br>'
                            f'<span class="dim">{esc(tag)}</span>') if it["plat"] \
                    else f'<span class="dim">{esc(it.get("basis_txt") or "ZOL 参考报价")}</span>'
            else:
                src_cell = (f'<b style="color:#c3cbdb;font-weight:600;">{esc(it["src_raw"])}</b><br>'
                            f'<span class="dim">{esc(tag)}</span>')
            if it.get("shop_txt"):
                cells = esc(it["shop_txt"])
                if it.get("shop_link"):
                    cells = f'<a href="{esc(it["shop_link"])}" target="_blank">{cells}</a>'
                src_cell += f'<div class="dim">电商实时 {cells}</div>'
            if it.get("dealer_txt"):
                src_cell += f'<div class="dim">经销商 {esc(it["dealer_txt"])}</div>'
            if it.get("cross_txt"):
                src_cell += f'<div class="dim">另站对照 ¥{esc(it["cross_txt"])}</div>'
            # 价格性质只按条目自带的结构化字段显示（DEV-270-004B）：缺字段就是「性质未标注」，
            # 不从平台名/来源文字/数值推断；缺价行不挂性质标签，仍显示 —。
            if it["cur"] is not None:
                src_cell += (f'<div><span class="ptag {it["nature_tone"]}">'
                             f'{esc(it["nature_label"])}</span></div>')
                if it["bridge_text"]:
                    src_cell += f'<div class="dim">{esc(it["bridge_text"])}</div>'
            if it["pos"] is None:
                pos_cell = '<td><span class="dim">—</span></td>'
            else:
                pos_cell = (f'<td><div style="background:#1b2233;border-radius:3px;height:6px;width:100%;position:relative;">'
                            f'<div style="background:{it["bar_color"]};border-radius:3px;height:6px;width:{it["pos"]}%;"></div>'
                            f'</div><span class="dim">现价位置 {it["pos"]}%</span></td>')
            if it["stars"] is None:
                star_cell = '<td><span class="dim">—</span></td>'
            else:
                star_cell = (f'<td style="color:{it["star_color"]};font-weight:700;">{it["stars"]}<br>'
                             f'<span class="dim" style="color:{it["star_color"]};">{it["buy_tip"]}</span></td>')
            items_html += f"""
            <tr>
              <td><b>{esc(it['name'])}</b><br><span class="dim">{esc(it['status'])}</span></td>
              <td class="num">{_money(it['cur'])}</td>
              <td class="num low">{_money(it['low'])}</td>
              <td class="num high">{_money(it['high'])}</td>
              <td class="num {('up' if it['trend'] in ('涨','暴涨') else ('down' if it['trend'] == '跌' else 'flat'))}">{esc(it['trend'])}</td>
              {pos_cell}
              {star_cell}
              <td>{src_cell}</td>
              <td><a href="{esc(it['link'])}" target="_blank">比价</a></td>
            </tr>"""
        cards += f"""
        <div class="card">
          <div class="card-title">{esc(cat['name'])}</div>
          <table class="pt">
            <colgroup><col style="width:21%"><col style="width:8%"><col style="width:8%"><col style="width:8%"><col style="width:7%"><col style="width:14%"><col style="width:12%"><col style="width:15%"><col style="width:7%"></colgroup>
            <thead><tr><th>型号</th><th>现价</th><th>历史最低</th><th>历史最高</th><th>涨跌</th><th>价格位置</th><th>性价比</th><th>平台/店铺</th><th>比价</th></tr></thead>
            <tbody>{items_html}</tbody>
          </table>
        </div>"""
    if not cards:
        cards = '<div class="card">行情库为空，暂时无法展示行情。</div>'
    try:
        note = model.price_shop_note()
    except Exception:
        note = ""
    if note:
        cards = ('<div class="card"><div class="dim" style="line-height:1.7;">%s</div></div>' % esc(note)) + cards
    return cards