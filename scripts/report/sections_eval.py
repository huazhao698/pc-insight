# -*- coding: utf-8 -*-
"""评分与分析展示。

内容全部来自传入的 ``rows``（评分引擎的输出），本模块只做排版：
- 当前配置评测表（部件 / 型号 / 评分条 / 分数 / 评语）
- 评分雷达图（内联 SVG，不依赖 CDN 与 JS，离线双击可看）
- 雷达图右侧逐项评分条与核心均分

不修改评分算法与评分口径，分数按 1 位小数原样输出。
"""
import math

# 雷达图坐标系（与重构前一致）
RC_X, RC_Y, RC_R = 210.0, 165.0, 120.0


def eval_rows(model):
    esc = model.svc.esc
    html = ""
    for name, val, score, note, color in model.rows:
        if score is None:
            # 规格不足、未给分：不画评分条，不编造分数
            html += f"""
        <tr>
          <td><b>{esc(name)}</b></td>
          <td>{esc(val)}</td>
          <td class="bar"></td>
          <td class="num">—</td>
          <td>{esc(note)}</td>
        </tr>"""
            continue
        pct = int(score * 10)
        html += f"""
        <tr>
          <td><b>{esc(name)}</b></td>
          <td>{esc(val)}</td>
          <td class="bar"><div class="barwrap"><div class="barfill" style="width:{pct}%;background:{color}"></div></div></td>
          <td class="num">{score:.1f}</td>
          <td>{esc(note)}</td>
        </tr>"""
    return html


def _rc_pt(angle, radius):
    return (RC_X + radius * math.cos(angle), RC_Y - radius * math.sin(angle))


def _rc_norm(v):
    return RC_R * max(0.0, min(10.0, float(v))) / 10.0


def radar(model):
    """返回 (svg 字符串, 右侧逐项行, 维度数, 核心均分)。"""
    esc = model.svc.esc
    view = model.radar_view()
    names, vals, items = view["names"], view["vals"], view["items"]
    dim_n = view["dim_n"]

    step = 2 * math.pi / dim_n
    angles = [math.pi / 2 - k * step for k in range(dim_n)]

    grid = ""
    for frac in (0.25, 0.5, 0.75, 1.0):
        ring = " ".join("%.1f,%.1f" % _rc_pt(a, RC_R * frac) for a in angles)
        grid += '<polygon points="%s" fill="none" stroke="#243049" stroke-width="1"/>' % ring
    for a in angles:
        x1, y1 = _rc_pt(a, 0)
        x2, y2 = _rc_pt(a, RC_R)
        grid += ('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#243049" '
                 'stroke-width="1"/>' % (x1, y1, x2, y2))
    grid += '<circle cx="%.1f" cy="%.1f" r="2.4" fill="#3a4a66"/>' % (RC_X, RC_Y)

    shape = " ".join("%.1f,%.1f" % _rc_pt(a, _rc_norm(v))
                     for a, v in zip(angles, vals))
    dots = "".join('<circle cx="%.1f" cy="%.1f" r="3.2" fill="#7ea6ff"/>' % _rc_pt(a, _rc_norm(v))
                   for a, v in zip(angles, vals))
    labels = ""
    for a, nm in zip(angles, names):
        lx, ly = _rc_pt(a, RC_R + 20)
        cos_a = math.cos(a)
        anchor = "middle"
        if cos_a > 0.35:
            anchor = "start"
        elif cos_a < -0.35:
            anchor = "end"
        labels += ('<text x="%.1f" y="%.1f" fill="#aab4c8" font-size="12" text-anchor="%s" '
                   'dominant-baseline="middle">%s</text>' % (lx, ly, anchor, esc(nm)))
    alt = esc("、".join("%s %.1f" % (n, v) for n, v in zip(names, vals)))
    svg = ('<svg viewBox="0 0 440 330" preserveAspectRatio="xMidYMid meet" '
           'style="width:100%%;height:300px;display:block" role="img" '
           'aria-label="评分雷达图：%s">'
           '%s<circle cx="%.1f" cy="%.1f" r="0" fill="none"/>'
           '<polygon points="%s" fill="rgba(126,166,255,0.28)" stroke="#7ea6ff" stroke-width="1.6"/>'
           '%s%s'
           '</svg>' % (alt, grid, RC_X, RC_Y, shape, dots, labels))

    side_rows = ""
    for name, score, color in items:
        side_rows += f"""
        <div class="rs-row">
          <span class="rs-name">{esc(name)}</span>
          <span class="rs-bar"><i style="width:{min(score * 10, 100):.0f}%;background:{color or '#7ea6ff'};"></i></span>
          <span class="rs-val">{score:.1f}</span>
        </div>"""
    return svg, side_rows, dim_n, view["avg"]