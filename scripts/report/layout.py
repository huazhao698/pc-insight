# -*- coding: utf-8 -*-
"""报告基础布局：HTML 文档结构、页头信息条、章节顺序、页脚说明。

章节顺序是报告的可读性契约，重构前后必须一致（测试逐项锁定）：
结论 → 开发者备注 → 快照对比 → 装机进度 → 目标总览 → 散热器 → 残值 →
当前配置评测 → 评分雷达图 → 最大短板 → 升级前后对比 → 功耗 → 帧率 →
推荐升级方案 → 整机推荐配置单 → 硬件行情速览 → 页脚说明。
"""
from .styles import CSS


def render_document(model, sec):
    """把各章节片段按固定顺序装进文档外壳。

    ``sec`` 的键即章节名，值是该章节已渲染好的 HTML 字符串（无内容时为空串）。
    """
    esc = model.svc.esc
    driver_chip = ('<span class="chip">显卡驱动 <b>%s</b></span>' % esc(model.gpu_drv)) if model.gpu_drv else ""
    meta = model.meta

    return f"""<!DOCTYPE html>
<html lang="zh-CN" style="margin:0;padding:0;">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>电脑配置评测与升级报告</title>
<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' rx='14' fill='%230F766E'/%3E%3Ctext x='32' y='45' font-size='38' text-anchor='middle' fill='white'%3EP%3C/text%3E%3C/svg%3E">
<style>{CSS}</style>
</head>
<body>
<div class="wrap">
  <div class="hero">
    <div class="hero-top">
      <div class="logo">PC</div>
      <div>
        <h1>电脑配置评测与升级报告</h1>
        <div class="sub">生成时间 {model.now} ｜ {model.cfg_status}</div>
      </div>
    </div>
    <div class="chips">
      <span class="chip">行情基线 <b>{esc(meta.get('updated','未提供'))}</b></span>
      <span class="chip">实时抓取 <b>{esc(model.live_txt)}</b></span>
      <span class="chip">可用电源 <b>{esc(model.psu_txt)}</b></span>
      {driver_chip}
      <span class="chip">最大短板 <b>{esc(model.bottleneck)}</b></span>
    </div>
  </div>

  {sec['conclusion']}
  {sec['host_notes']}
  {sec['snapshot']}
  {sec['parts_status']}
  {sec['target']}
  {sec['cooler']}
  {sec['resale']}

  <div class="card">
    <div class="card-title">当前配置评测</div>
    <table class="pt">
      <colgroup><col style="width:14%"><col style="width:34%"><col style="width:22%"><col style="width:8%"><col style="width:22%"></colgroup>
      <thead><tr><th>部件</th><th>型号</th><th>评分</th><th>分数</th><th>评语</th></tr></thead>
      <tbody>{sec['eval_rows']}</tbody>
    </table>
  </div>

  <div class="card">
    <div class="card-title">评分雷达图 · 核心{sec['radar_dim_n']}维</div>
    <div class="radar-wrap">
      <div id="radar-chart">{sec['radar_svg']}</div>
      <div class="radar-side">
        <div class="rs-avg"><span>核心平均</span><b>{sec['radar_avg']}</b><i>/ 10</i></div>
        {sec['radar_side_rows']}
        <div class="rs-tip">条形长度 = 该项评分占比，满分 10 分；短板项越短，升级收益越直接。</div>
      </div>
    </div>
  </div>

  <div class="bottleneck">
    检测到当前<b>最大短板：{esc(model.bottleneck)}</b> —— 升级第一刀优先考虑它，性价比最高。
  </div>

  {sec['upgrade_compare']}
  {sec['power']}
  {sec['game']}

  <div class="sec"><span>推荐升级方案</span></div>
  {sec['plank']}

  <div class="sec"><span>整机推荐配置单</span></div>
  {sec['recommended']}

  <div class="sec"><span>硬件行情速览 · {esc(meta.get('updated','未提供'))} · ZOL 报价 + 内置基线</span></div>
  {sec['price_cards']}

  <div class="banner">
    <b>电源约束：</b>读取到的可用电源最大 <b>{esc(model.psu_txt)}</b> —— 决定显卡升级上限；未填写时不判断"电源不足"。<br>
    <b>行情来源：</b>现价列可能来自 ZOL 实时抓取，也可能来自内置基线（每行标注"实时/基线"）；抓取渠道不等于价格性质，条目没有自带结构化性质字段时一律标「性质未标注」。基线日期 {esc(meta.get('updated','未提供'))}。<br>
    <b>价格性质：</b>媒体参考价 / 店铺挂牌价 / 成交记录价只按条目自带的结构化字段显示，不按平台名或来源文字推断；标「待核实」的不视为已确认报价，标「同族/系列最低」的不是单一型号报价；「已审核同款对照」是人工审核的并列证据，不参与原价、排序与总价。<br>
    <b>行情警示：</b>{esc(model.disclaimer)}<br>
    购买前请点「比价」链接确认电商实时价。
  </div>
</div>
</body>
</html>"""