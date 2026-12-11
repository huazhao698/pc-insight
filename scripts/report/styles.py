# -*- coding: utf-8 -*-
"""报告样式表。

原样搬运自 ``build_html`` 的内联 ``<style>``：保持深色主题、表格密度与
640px 以下的响应式规则不变，便于逐字节对照重构前的输出。
"""

CSS = """
  * { box-sizing:border-box; }
  body { margin:0; background:#0b1018 radial-gradient(900px 500px at 15% -10%, #16233d 0%, rgba(11,16,24,0) 60%) no-repeat;
          color:#e9effb; font-family:'Microsoft YaHei','Segoe UI',system-ui,sans-serif; -webkit-font-smoothing:antialiased; }
  .wrap { max-width:1120px; margin:0 auto; padding:30px 22px 64px; }
  .hero { background:linear-gradient(135deg,#18253f 0%,#131c2e 55%,#101724 100%);
           border:1px solid #26314a; border-radius:18px; padding:26px 26px 20px; margin-bottom:26px;
           box-shadow:0 18px 40px rgba(0,0,0,.35); }
  .hero-top { display:flex; align-items:center; gap:16px; }
  .logo { width:52px; height:52px; border-radius:12px; background:#6f9cff; color:#0a1020;
           font-size:17px; font-weight:800; display:flex; align-items:center; justify-content:center; flex:0 0 auto; }
  h1 { font-size:26px; color:#ffffff; margin:0 0 4px; letter-spacing:.3px; }
  .sub { color:#8a94a8; font-size:12.5px; }
  .chips { display:flex; flex-wrap:wrap; gap:10px; margin-top:18px; }
  .chip { background:#1b2536; border:1px solid #26314a; color:#b9c3d6; font-size:12px;
           padding:7px 13px; border-radius:999px; }
  .chip b { color:#6f9cff; font-weight:700; }
  .sec { display:flex; align-items:center; gap:10px; margin:32px 0 14px; }
  .sec::before { content:""; width:4px; height:18px; border-radius:2px; background:#6f9cff; }
  .sec span { font-size:16px; font-weight:700; color:#e9effb; }
  .card { background:#151d2c; border:1px solid #26314a; border-radius:14px; padding:22px; margin-bottom:18px; }
  .card-title { font-size:15px; font-weight:700; color:#8fb3ff; margin-bottom:16px; }
  table { width:100%; border-collapse:collapse; font-size:13px; }
  .pt { table-layout:fixed; }
  th, td { padding:10px 9px; text-align:left; border-bottom:1px solid #1d2637; vertical-align:top; }
  th:last-child, td:last-child { padding-right:16px; }
  tbody tr:nth-child(even) td { background:#17202f; }
  th { color:#8a94a8; font-weight:600; background:#1a2334; font-size:12px; letter-spacing:.4px; }
  .num { text-align:right; }
  .low { color:#4dd6b6; }
  .high { color:#ff8080; }
  .up { color:#ff8080; font-weight:700; }
  .down { color:#4dd6b6; font-weight:700; }
  .flat { color:#ffb45c; }
  .dim { color:#5f6b83; font-size:11px; }
  /* 价格性质标签：ok=结构化字段可确认，warn=待核实/旧数据混写，muted=性质未标注 */
  .ptag { display:inline-block; margin-top:6px; padding:1px 7px; border-radius:6px; font-size:10.5px;
          color:#8a94a8; background:#1b2536; border:1px solid #26314a; }
  .ptag.ok { color:#7ee0a3; background:#16241d; border-color:#2a4a3a; }
  .ptag.warn { color:#ffb45c; background:#241f14; border-color:#4a3a1c; }
  .ptag.muted { color:#8a94a8; }
  .ptag-note { display:block; margin-top:10px; color:#8a94a8; font-size:11.5px; }
  a { color:#8fb3ff; text-decoration:none; }
  a:hover { text-decoration:underline; }
  .pt a, .plan-item a { display:inline-block; min-width:48px; min-height:26px; line-height:26px; text-align:center;
                        padding:0 8px; border:1px solid #26314a; border-radius:8px; background:#1b2536; }
  .pt a:hover, .plan-item a:hover { background:#22324f; text-decoration:none; }
  .barwrap { background:#1b2233; border-radius:5px; height:9px; width:100%; }
  .barfill { height:9px; border-radius:5px; }
  .bar td { width:22%; }
  .bottleneck { background:#1a2136; border:1px solid #26314a; border-left:4px solid #ffb45c;
                 border-radius:12px; padding:15px 20px; margin-bottom:22px; font-size:14px; color:#c9d3e5; }
  .bottleneck b { color:#ffb45c; }
  .plan-head { display:flex; justify-content:space-between; align-items:center; margin-bottom:12px; }
  .plan-title { font-weight:700; font-size:15px; color:#ffb45c; }
  .plan-budget { color:#ffb45c; font-weight:700; background:#241f14; border:1px solid #4a3a1c;
                  border-radius:999px; padding:4px 12px; }
  .plan-item { display:flex; align-items:center; gap:10px; padding:9px 0; border-bottom:1px solid #1d2637; font-size:13px; }
  .plan-item span:first-child { color:#8a94a8; width:64px; flex:0 0 64px; }
  .plan-item .price { color:#4dd6b6; margin-left:auto; font-weight:700; }
  .plan-item a { margin-left:12px; }
  .plan-note { color:#a3aec2; font-size:12.5px; margin-top:12px; line-height:1.75; }
  .banner { background:#131b2a; border:1px solid #26314a; border-radius:12px; padding:16px 20px;
             margin-top:24px; font-size:12.5px; color:#a3aec2; line-height:1.9; }
  .banner b { color:#ffb45c; }
  #radar-chart { width:100%; height:300px; }
  .radar-wrap { display:flex; align-items:center; justify-content:center; gap:36px; }
  .radar-wrap #radar-chart { flex:0 0 auto; width:min(100%, 520px); display:flex; align-items:center; justify-content:center; }
  .radar-side { flex:0 0 288px; padding-left:26px; border-left:1px solid #1d2637; }
  .rs-avg { display:flex; align-items:baseline; gap:6px; margin-bottom:16px; }
  .rs-avg span { color:#8a94a8; font-size:12.5px; }
  .rs-avg b { color:#6f9cff; font-size:26px; font-weight:800; line-height:1; }
  .rs-avg i { color:#5f6b83; font-size:12px; font-style:normal; }
  .rs-row { display:flex; align-items:center; gap:10px; margin-bottom:11px; }
  .rs-name { flex:0 0 48px; color:#c3cbdb; font-size:12.5px; }
  .rs-bar { flex:1 1 auto; height:7px; background:#1b2233; border-radius:4px; overflow:hidden; }
  .rs-bar i { display:block; height:7px; border-radius:4px; }
  .rs-val { flex:0 0 30px; text-align:right; color:#e9effb; font-weight:700; font-size:12.5px; }
  .rs-tip { margin-top:14px; color:#5f6b83; font-size:11.5px; line-height:1.7; }
  @media(max-width:640px){ .wrap{padding:18px 12px 40px;} h1{font-size:20px;} .plan-head{flex-direction:column;align-items:flex-start;gap:6px;}
                           th,td{padding:8px 5px;font-size:11px;} #radar-chart{height:260px;}
                           .radar-wrap{flex-direction:column;gap:16px;} .radar-side{flex:1 1 auto;width:100%;padding-left:0;border-left:0;border-top:1px solid #1d2637;padding-top:16px;} }
"""