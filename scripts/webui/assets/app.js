/* 电脑智评 PCInsight v3 · 界面逻辑
   纯原生 JS：无框架、无 CDN、无构建步骤，打包后仍可离线运行。
   数据一律来自本地 /api/*（复用既有后端模块），界面只负责取字段与排版。 */
(function () {
  "use strict";

  var MAIN = document.getElementById("main");
  var NAV = document.getElementById("nav");
  var FOOT = document.getElementById("foot");
  var TOAST = document.getElementById("toast");
  var PROG = document.getElementById("prog");

  /* 图标：一律用内联 SVG。
     早期版本用 ◉▤▢ 这类几何字符，YaHei 缺字时会渲染成空白方块，
     而且不同机器字重/基线不一，观感很脏。SVG 不受字体影响。 */
  var ICONS = {
    overview: '<rect x="3.2" y="3.2" width="7.4" height="6.2" rx="1.6"/><rect x="13.4" y="3.2" width="7.4" height="10.2" rx="1.6"/><rect x="3.2" y="12.1" width="7.4" height="8.7" rx="1.6"/><rect x="13.4" y="16.1" width="7.4" height="4.7" rx="1.6"/>',
    prices: '<path d="M3.2 19.2h17.6"/><path d="M5.6 16.2l4.2-5.1 3.1 3.1 4.9-6.6"/><circle cx="18.6" cy="7.2" r="1.7"/>',
    periphs: '<rect x="2.8" y="7.4" width="18.4" height="9.2" rx="2.4"/><path d="M7.4 11.2v2.2M12 11.2v2.2M16.6 11.2v2.2"/>',
    plan: '<path d="M12 3.4l2.1 5.1 5.4 2.1-5.4 2.1L12 17.8l-2.1-5.1L4.5 10.6l5.4-2.1z"/><path d="M18.6 16.4l.9 2.1 2.1.9-2.1.9-.9 2.1-.9-2.1-2.1-.9 2.1-.9z"/>',
    status: '<rect x="3.4" y="4.4" width="4.6" height="4.6" rx="1.3"/><path d="M11.2 6.7h9.4"/><rect x="3.4" y="11.6" width="4.6" height="4.6" rx="1.3"/><path d="M11.2 13.9h9.4"/><path d="M3.4 19.4h4.6"/><path d="M11.2 19.4h6.4"/>',
    db: '<ellipse cx="12" cy="6" rx="7.6" ry="2.8"/><path d="M4.4 6v11.8c0 1.5 3.4 2.8 7.6 2.8s7.6-1.3 7.6-2.8V6"/><path d="M4.4 11.9c0 1.5 3.4 2.8 7.6 2.8s7.6-1.3 7.6-2.8"/>',
    tier: '<rect x="3.2" y="14.4" width="5" height="6.4" rx="1.4"/><rect x="9.4" y="9.6" width="5" height="11.2" rx="1.4"/><rect x="15.6" y="4.4" width="5" height="16.4" rx="1.4"/>',
    perf: '<path d="M3.6 18.2a8.4 8.4 0 1 1 16.8 0"/><path d="M12 18.2l3.9-4.6"/><circle cx="12" cy="18.2" r="1.5"/>',
    cpu: '<rect x="6.4" y="6.4" width="11.2" height="11.2" rx="2.2"/><rect x="10" y="10" width="4" height="4" rx="1"/><path d="M9.4 3.4v2.6M14.6 3.4v2.6M9.4 18v2.6M14.6 18v2.6M3.4 9.4h2.6M3.4 14.6h2.6M18 9.4h2.6M18 14.6h2.6"/>',
    gpu: '<rect x="2.6" y="6.6" width="14.6" height="10.8" rx="2.4"/><circle cx="9.4" cy="12" r="3.1"/><path d="M17.2 9.4h2.4a1.8 1.8 0 0 1 1.8 1.8v5.4a1.8 1.8 0 0 1-1.8 1.8h-1.2"/><path d="M6 19.4v1.8M13 19.4v1.8"/>',
    ram: '<rect x="2.6" y="7.6" width="18.8" height="7.4" rx="1.8"/><path d="M6.8 15v2.2M10.6 15v2.2M14.4 15v2.2M18.2 15v2.2"/><path d="M7 10.8v2M11 10.8v2M15 10.8v2"/>',
    board: '<rect x="3.2" y="4.4" width="17.6" height="15.2" rx="2.2"/><rect x="7" y="8.2" width="6" height="4.2" rx="1"/><path d="M16.4 8.6v7.2M7 15.6h6"/>',
    os: '<rect x="3.4" y="4.4" width="17.2" height="12.4" rx="2.2"/><path d="M8.4 20.4h7.2M12 16.8v3.6"/>'
  };

  function icon(name, cls) {
    var body = ICONS[name] || ICONS.overview;
    return '<svg class="i' + (cls ? " " + cls : "") + '" viewBox="0 0 24 24" aria-hidden="true">' +
      body + "</svg>";
  }

  var NAVI = [
    { k: "overview", t: "概览与评测", i: "overview" },
    { k: "prices",   t: "实时行情",   i: "prices" },
    { k: "periphs",  t: "我的外设",   i: "periphs" },
    { k: "plan",     t: "升级方案",   i: "plan" },
    { k: "status",   t: "装机进度",   i: "status" },
    { k: "db",       t: "硬件数据库", i: "db" },
    { k: "tier",     t: "硬件天梯",   i: "tier" },
    { k: "perf",     t: "性能评测",   i: "perf" }
  ];

  var S = {
    token: "",
    view: "overview",
    boot: null,
    plan: { budget: "不设限", usage: "纯游戏" },
    priceCat: "",
    db: { cat: "", q: "" },
    tier: { cat: "cpu", q: "", vendor: "" },
    busy: 0
  };

  /* ---------------- 基础工具 ---------------- */
  function $(sel, root) { return (root || document).querySelector(sel); }

  function esc(v) {
    return String(v == null ? "" : v).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function num(v) {
    if (v == null || v === "") return "—";
    var n = Number(v);
    if (!isFinite(n)) return esc(v);
    return n.toLocaleString("en-US");
  }

  function money(v) {
    if (v == null || v === "" || !isFinite(Number(v))) return "—";
    return "¥" + Number(v).toLocaleString("en-US");
  }

  function pct(v, max) {
    var n = Number(v) || 0;
    var m = Number(max) || 10;
    return Math.max(0, Math.min(100, (n / m) * 100));
  }

  function toast(msg, kind) {
    var box = TOAST.firstElementChild;
    box.textContent = msg;
    TOAST.className = "show" + (kind === "err" ? " err" : "");
    clearTimeout(toast._t);
    toast._t = setTimeout(function () { TOAST.className = ""; }, kind === "err" ? 5200 : 2600);
  }

  function busy(on) {
    S.busy += on ? 1 : -1;
    if (S.busy < 0) S.busy = 0;
  }

  function progress(show, ratio) {
    if (!show) { PROG.style.width = "0"; return; }
    var w = Math.max(4, Math.min(96, (ratio || 0) * 100));
    PROG.style.width = w + "%";
  }

  /* ---------------- 接口 ---------------- */
  /* 单次请求：非 2xx 或非 JSON 一律抛出可读错误（页面上直接显示这段话） */
  function request(path, payload) {
    var opt = { cache: "no-store", headers: { "X-PCInsight-Token": S.token } };
    if (payload) {
      opt.method = "POST";
      opt.headers["Content-Type"] = "application/json";
      opt.body = JSON.stringify(payload);
    }
    return fetch(path, opt).then(function (r) {
      return r.text().then(function (txt) {
        var obj;
        try { obj = JSON.parse(txt); } catch (e) { throw new Error(txt.slice(0, 160) || ("HTTP " + r.status)); }
        if (!r.ok) throw new Error((obj && obj.error) || ("HTTP " + r.status));
        return obj;
      });
    });
  }

  /* 带重试的接口：本地服务刚起/瞬时忙时不再直接甩「读取失败」 */
  function api(path, payload) {
    var tries = 0;
    function attempt() {
      return request(path, payload).catch(function (e) {
        var msg = String((e && e.message) || e);
        var transient = /Failed to fetch|NetworkError|Load failed|HTTP 5\d\d|empty response|ECONN|timeout/i.test(msg);
        if (tries < 2 && transient) {
          tries++;
          return new Promise(function (res) { setTimeout(res, tries === 1 ? 320 : 900); }).then(attempt);
        }
        throw e;
      });
    }
    return attempt();
  }

  /* ---------------- 连接守护 ---------------- */
  var OFFLINE = { el: document.getElementById("offline"), bad: 0, timer: null };

  function setOffline(on, detail) {
    if (!OFFLINE.el) return;
    if (on) {
      var m = document.getElementById("offlineMsg");
      if (m) m.textContent = detail || "后端已退出，本页数据无法再刷新";
      OFFLINE.el.classList.add("show");
    } else {
      OFFLINE.el.classList.remove("show");
    }
  }

  function startKeepAlive() {
    var fix = document.getElementById("offlineFix");
    if (fix) fix.addEventListener("click", function () { location.reload(); });
    if (OFFLINE.timer) return;
    OFFLINE.timer = setInterval(function () {
      request("/api/ping").then(function () {
        OFFLINE.bad = 0;
        setOffline(false);
      }).catch(function () {
        OFFLINE.bad++;
        if (OFFLINE.bad >= 2) setOffline(true);
      });
    }, 20000);
  }


  function poll(jobId, onTick) {
    return new Promise(function (resolve, reject) {
      var timer = setInterval(function () {
        api("/api/job?id=" + encodeURIComponent(jobId)).then(function (res) {
          var j = res.job;
          if (onTick) onTick(j);
          if (j.state === "done") { clearInterval(timer); resolve(j); }
          else if (j.state === "error") { clearInterval(timer); reject(new Error(j.error || "任务失败")); }
        }).catch(function (e) { clearInterval(timer); reject(e); });
      }, 550);
    });
  }

  /* ---------------- 主题 ---------------- */
  function applyTheme(t) {
    document.documentElement.dataset.theme = t;
    try { localStorage.setItem("pcinsight.theme", t); } catch (e) {}
  }

  function initTheme() {
    var t = "";
    try { t = localStorage.getItem("pcinsight.theme") || ""; } catch (e) {}
    if (t !== "dark" && t !== "light") {
      t = window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
    }
    applyTheme(t);
  }

  /* ---------------- 通用组件 ---------------- */
  function card(title, body, extra, right) {
    return '<section class="card ' + (extra || "") + '">' +
      (title ? '<h3 class="ct">' + title + (right ? '<span class="ctr">' + right + "</span>" : "") + "</h3>" : "") +
      body + "</section>";
  }

  function table(cols, rows, emptyText) {
    if (!rows || !rows.length) return '<div class="empty">' + esc(emptyText || "没有数据") + "</div>";
    var head = cols.map(function (c) {
      return '<th class="' + (c.r ? "r" : c.c ? "c" : "") + '">' + esc(c.t) + "</th>";
    }).join("");
    var body = rows.map(function (r) {
      return "<tr>" + r.map(function (cell, i) {
        var c = cols[i] || {};
        var cls = (c.r ? "r " : c.c ? "c " : "") + (c.k || "");
        return '<td class="' + cls + '">' + cell + "</td>";
      }).join("") + "</tr>";
    }).join("");
    return '<div class="scroll" style="max-height:none"><table><thead><tr>' + head + "</tr></thead><tbody>" + body + "</tbody></table></div>";
  }

  function setHead(title, tags, actions) {
    var html = "<h1>" + esc(title) + "</h1>";
    (tags || []).forEach(function (t) {
      html += '<span class="tag ' + (t.k || "") + '">' + esc(t.t) + "</span>";
    });
    html += '<div class="grow"></div>';
    (actions || []).forEach(function (a) {
      html += '<div class="pill' + (a.k ? " " + a.k : "") + '" data-act="' + esc(a.act) + '">' + a.t + "</div>";
    });
    var head = $(".pagehead");
    if (head) head.innerHTML = html;
  }

  function mount(headHtml, scrollHtml) {
    MAIN.innerHTML = '<div class="pagehead">' + headHtml + '</div><div class="scroll">' + scrollHtml + "</div>";
  }

  /* 标签插到放大块之前：保证「标题 → 状态标签 → … → 右侧按钮」的阅读顺序 */
  function withTags(head, tags) {
    var html = (tags || []).filter(Boolean).join("");
    if (!html) return head;
    return head.replace('<div class="grow"></div>', html + '<div class="grow"></div>');
  }

  /* ---------------- 骨架 ---------------- */
  function renderNav() {
    var counts = {};
    if (S.boot) {
      counts.prices = S.boot.price_meta ? S.boot.price_meta.items : null;
      counts.periphs = S.boot.periph_count;
      counts.tier = null;
    }
    NAV.innerHTML = NAVI.map(function (n) {
      var badge = counts[n.k];
      return '<div class="navitem' + (S.view === n.k ? " on" : "") + '" data-view="' + n.k + '">' +
        '<span class="ic">' + icon(n.i) + "</span><span>" + esc(n.t) + "</span>" +
        (badge ? '<span class="navbadge">' + badge + "</span>" : "") + "</div>";
    }).join("") +
      '<div class="railfoot"><div class="lastbox" id="lastbox">读取中…</div>' +
      '<div class="hints">F5 刷行情 · Ctrl+R 出报告<br>Ctrl+1~8 切页 · Ctrl+U 更新<br>F1 帮助 · 本地单机运行</div></div>';
    paintLast();
  }

  function paintLast() {
    var box = document.getElementById("lastbox");
    if (!box) return;
    if (!S.boot) { box.textContent = "读取中…"; return; }
    var at = S.boot.detected_at || "";
    var short = at ? at.slice(5, 16) : "—";
    box.innerHTML = "<b>上次检测 " + esc(short) + "</b><br>" +
      esc((S.boot.rows || []).length) + " 项评测 · " + esc(S.boot.periph_count || 0) + " 项外设";
    var lt = document.getElementById("livetext");
    if (lt) {
      var p = S.boot.price_meta || {};
      lt.textContent = "行情：" + (p.items || 0) + " 项 · " + (p.updated || "—");
    }
    var ft = document.getElementById("foot");
    if (ft) {
      var pm = S.boot.price_meta || {};
      ft.innerHTML = "<span>上次检测 <b>" + esc(at || "—") + "</b></span><span class='sep'></span>" +
        "<span><b>" + (S.boot.rows || []).length + "</b> 项评测 · <b>" + (S.boot.periph_count || 0) + "</b> 项外设</span>" +
        "<span class='sep'></span><span>行情 <b>" + (pm.items || 0) + "</b> 项 · " + esc((pm.updated || "").slice(5, 10)) + "</span>" +
        "<span class='grow'></span><span class='dim'>" + esc(S.boot.version || "") + " · 数据只读本机</span>";
    }
  }

  /* ---------------- 视图：概览 ---------------- */
  function viewOverview() {
    var b = S.boot;
    if (!b) { mount("<h1>概览与评测</h1>", '<div class="card"><div class="skel"></div></div>'); return; }
    var m = b.machine || {};
    var rows = b.rows || [];
    var byPart = {};
    rows.forEach(function (r) { if (!byPart[r.part]) byPart[r.part] = r; });

    var head = '<h1>概览与评测</h1>' +
      '<span class="tag' + (b.source === "cache" ? " mut" : " ok") + '">' +
        (b.source === "cache" ? "缓存结果" : "本次检测") + " " + esc((b.detected_at || "").slice(5, 16)) + "</span>" +
      '<span class="tag mut">检测："' + esc(m.os || "—") + '"</span>' +
      '<div class="grow"></div>' +
      '<div class="pill" data-act="detect">↻　重新检测</div>' +
      '<div class="pill" data-act="report">⎙　生成报告</div>';

    var coreKeys = ["CPU", "显卡", "内存", "硬盘"];
    var bars = coreKeys.map(function (k) {
      var r = byPart[k];
      return '<div class="rowline"><span>' + k + '</span><div class="bar"><i style="width:' +
        (r ? pct(r.score, 10) : 0) + '%"></i></div><b>' + (r && r.score != null ? r.score.toFixed(1) : "—") + "</b></div>";
    }).join("");

    var scoreCard = card("核心评分",
      '<div style="display:flex;align-items:center;gap:18px;margin-bottom:16px">' +
        '<div class="ring" style="--pct:' + pct(b.core_avg, 10) + '%"></div>' +
        '<div><div class="big">' + esc(b.core_avg == null ? "—" : b.core_avg) + '<span>/10</span></div>' +
        '<div class="eyebrow" style="margin-top:8px">核心四项均值</div>' +
        '<div class="eyebrow" style="color:var(--text2);margin-top:3px">规则评分 · 非跑分实测</div></div>' +
      "</div>" + '<div style="display:grid;gap:10px">' + bars + "</div>",
      "", "分项口径");

    var verdictItems = [];
    if (b.bottleneck) {
      verdictItems.push('<div class="item"><span class="dot warn" style="margin-top:6px"></span><div class="t">当前短板：<b>' +
        esc(b.bottleneck) + "</b>，是这台机器里分项最低的在役部件。</div></div>");
    }
    var gpu = m.gpu || {}, cpu = m.cpu || {}, ram = m.ram || {};
    if (cpu.name) verdictItems.push('<div class="item"><span class="dot" style="margin-top:6px"></span><div class="t">处理器 <b>' +
      esc(cpu.name) + "</b>" + (cpu.cores ? "（" + cpu.cores + " 核 " + cpu.threads + " 线程）" : "") + "，插槽 " + esc(cpu.socket || "—") + "</div></div>");
    if (gpu.name) verdictItems.push('<div class="item"><span class="dot" style="margin-top:6px"></span><div class="t">显卡 <b>' +
      esc(gpu.name) + "</b>" + (gpu.vram_gb ? "（" + gpu.vram_gb + "GB 显存）" : "") + "</div></div>");
    if (ram.total_gb) verdictItems.push('<div class="item"><span class="dot" style="margin-top:6px"></span><div class="t">内存 <b>' +
      ram.total_gb + "GB " + esc(ram.type || "") + "</b>" + (ram.mhz ? " · 实际 " + ram.mhz + "MHz" : "") + "</div></div>");
    /* 下一步：只写能从已采到的硬件事实推出来的方向，不做无依据的性能承诺 */
    var nextLines = [];
    if (cpu.name) nextLines.push("处理器升级要跟插槽走（" + esc(cpu.socket || "—") +
      "），换 U 前先确认主板供电与散热余量。");
    if (gpu.name) nextLines.push("显卡换型先核电源功率与机箱限长，再按分辨率目标选档。");
    if (ram.total_gb) nextLines.push("内存先补容量与双通道（当前 " + ram.total_gb + "GB " +
      esc(ram.type || "") + "），再谈频率与时序。");
    var verdict = card("评测结论", verdictItems.join("") +
      (nextLines.length ? '<div class="nextbox"><div class="nl">下一步</div>' +
        nextLines.map(function (t) { return "<p>" + t + "</p>"; }).join("") + "</div>" : "") +
      '<div class="chips" style="margin-top:14px">' +
        '<span class="tag warn">最大短板：' + esc(b.bottleneck || "无明显短板") + "</span>" +
        '<span class="tag">外设 ' + (b.periph_count || 0) + " 项</span>" +
        '<span class="tag mut">行情 ' + ((b.price_meta || {}).items || 0) + " 项</span>" +
      "</div>");

    var rowsHtml = rows.map(function (r) {
      return "<tr><td>" + esc(r.part) + '</td><td class="model">' + esc(r.model) + "</td>" +
        '<td class="num">' + (r.score == null ? "—" : Number(r.score).toFixed(1)) + "</td>" +
        '<td style="color:var(--text2)">' + esc(r.note) + "</td></tr>";
    }).join("");
    var detail = card("评测明细",
      '<div class="scroll" style="max-height:330px"><table><thead><tr><th>部件</th><th>型号 / 参数</th><th class="r">评分</th><th>说明</th></tr></thead><tbody>' +
      rowsHtml + "</tbody></table></div>", "", rows.length + " 项");

    var cats = (b.price_meta || {}).categories || [];
    var maxN = Math.max.apply(null, cats.map(function (c) { return c.count; }).concat([1]));
    var covHtml = cats.map(function (c) {
      return '<div class="rowline" style="grid-template-columns:64px 1fr 48px"><span>' + esc(c.name) + "</span>" +
        '<div class="bar"><i style="width:' + ((c.count / maxN) * 100) + '%"></i></div>' +
        "<b>" + c.count + "</b></div>";
    }).join("");
    var coverage = card("行情覆盖", '<div style="display:grid;gap:11px">' + covHtml + "</div>" +
      '<p class="eyebrow" style="margin-top:14px;line-height:1.7;color:var(--text2)">' +
      esc((b.price_meta || {}).fresh || "—") + "　缺价保持「—」，不按最低标价推算。</p>");

    /* 顶部机器速览：五格玻璃条，把「这台机器是什么」先摆出来 */
    var ramTxt = ram.total_gb ? (ram.total_gb + "GB" + (ram.type ? " " + ram.type : "")) : "—";
    var heroItems = [
      { lb: "处理器", vl: cpu.name || "—", ic: "cpu", cls: "" },
      { lb: "显卡", vl: gpu.name || "—", ic: "gpu", cls: " g2c" },
      { lb: "内存", vl: ramTxt + (ram.mhz ? " · " + ram.mhz + "MHz" : ""), ic: "ram", cls: " g3c" },
      { lb: "主板", vl: ((m.board || {}).product || "—"), ic: "board", cls: "" },
      { lb: "系统", vl: (m.os || "—"), ic: "os", cls: " g2c" }
    ];
    var heroHtml = '<div class="hero">' + heroItems.map(function (it) {
      return '<div class="hstat"><div class="ic' + it.cls + '">' + icon(it.ic) + "</div>" +
        '<div class="tx"><div class="lb">' + esc(it.lb) + '</div><div class="vl" title="' + esc(it.vl) + '">' +
        esc(it.vl) + "</div></div></div>";
    }).join("") + "</div>";

    mount(head,
      '<div style="display:grid;gap:var(--gap)">' +
        heroHtml +
        '<div class="grid g2">' + scoreCard + verdict + "</div>" +
        '<div class="grid g2e">' + detail + coverage + "</div>" +
      "</div>");
  }

  /* ---------------- 视图：实时行情 ---------------- */
  function viewPrices() {
    var head = '<h1>实时行情</h1><span class="tag mut" id="pmeta">读取中…</span><div class="grow"></div>' +
      '<div class="pill shop" id="lg-taobao" data-shop="taobao" title="扫码登录淘宝">▦　登录淘宝</div>' +
      '<div class="pill shop" id="lg-jd" data-shop="jd" title="扫码登录京东">▦　登录京东</div>' +
      '<div class="pill" data-act="refresh">⟳　刷新行情</div>';
    mount(head, '<div class="card"><div class="skel"></div></div>');
    syncLoginHead();
    api("/api/prices").then(function (d) {
      var cats = d.cats || [];
      if (!S.priceCat && cats.length) S.priceCat = cats[0].name;
      var cur = cats.filter(function (c) { return c.name === S.priceCat; })[0] || cats[0] || { items: [] };
      var meta = d.meta || {};
      var chips = cats.map(function (c) {
        return '<div class="chip' + (c.name === cur.name ? " on" : "") + '" data-cat="' + esc(c.name) + '">' +
          esc(c.name) + " " + (c.items || []).length + "</div>";
      }).join("");
      var rows = (cur.items || []).map(function (it) {
        var trend = String(it.trend || "");
        var tc = trend.indexOf("降") >= 0 ? "pt ok" : trend.indexOf("涨") >= 0 ? "pt warn" : "pt mut";
        var nat = it.nature && it.nature.label && it.nature.label !== "性质未标注" ? it.nature.label : (it.basis || "性质未标注");
        var tone = it.nature && it.nature.label !== "性质未标注"
          ? (it.nature.tone === "warn" ? "pt warn" : "pt acc") : "pt mut";
        return "<tr><td class=\"model\">" + esc(it.name) + "</td>" +
          '<td class="num">' + money(it.cur) + "</td>" +
          '<td class="num" style="color:var(--text2)">' + money(it.low) + "</td>" +
          '<td class="num" style="color:var(--text2)">' + money(it.high) + "</td>" +
          '<td class="c"><span class="' + tc + '">' + esc(trend || "—") + "</span></td>" +
          '<td class="c"><span class="' + tone + '">' + esc(nat) + "</span></td>" +
          '<td style="color:var(--text2)">' + esc(it.source || "—") + "</td>" +
          '<td style="color:var(--text2);white-space:nowrap">' + esc((it.live_at || "").slice(5, 16) || "—") + "</td></tr>";
      }).join("");
      mount(head.replace("读取中…", esc(meta.updated || "—") + " · " + esc((cur.items || []).length) + " 项"),
        '<div style="display:grid;gap:var(--gap)">' +
          card("板块", '<div class="chips">' + chips + "</div>", "", "") +
          card(esc(cur.name) + "行情",
            '<div class="scroll" style="max-height:calc(100vh - 300px)"><table><thead><tr>' +
            '<th>型号</th><th class="r">现价</th><th class="r">最低</th><th class="r">最高</th>' +
            '<th class="c">涨跌</th><th class="c">价格性质</th><th>来源</th><th>更新</th></tr></thead><tbody>' +
            rows + "</tbody></table></div>", "", (cur.items || []).length + " 项") +
          card("口径", '<p class="note">' +
            esc(meta.fresh || "") + "<br>" + esc(meta.live_note || meta.disclaimer || "") + "</p>", "", "") +
        "</div>");
    }).catch(function (e) {
      mount(head, card("行情", '<div class="empty">读取失败：' + esc(e.message) + "</div>"));
    });
  }

  /* ---------------- 视图：外设 ---------------- */
  function viewPeriphs() {
    var head = '<h1>我的外设</h1><div class="grow"></div><div class="pill" data-act="report">⎙　生成报告</div>';
    mount(head, '<div class="card"><div class="skel"></div></div>');
    api("/api/periphs").then(function (d) {
      var items = d.items || [];
      var cards = items.map(function (p) {
        var sc = p.score == null ? 5 : Number(p.score);
        var tone = sc >= 8 ? "pt ok" : sc >= 6 ? "pt acc" : sc >= 4.5 ? "pt warn" : "pt warn";
        return '<div class="card"><div style="display:flex;align-items:center;gap:10px">' +
          '<b style="font-size:12.5px">' + esc(p.part) + "</b>" +
          '<span class="grow"></span><span class="' + tone + '">' + sc.toFixed(1) + "</span></div>" +
          '<div style="margin-top:9px;font-size:13px;font-weight:700">' + esc(p.model) + "</div>" +
          '<div style="margin-top:4px;font-size:12px;color:var(--text2)">' + esc(p.spec) + "</div>" +
          (p.note ? '<p style="margin-top:9px;font-size:11.5px;color:var(--text2);line-height:1.65">' + esc(p.note) + "</p>" : "") +
          "</div>";
      }).join("");
      /* 散热器信息可能是对象：以前直接 String() 会渲染成「[object Object]」 */
      var coolerTxt = "";
      if (typeof d.cooler === "string") coolerTxt = d.cooler;
      else if (d.cooler && typeof d.cooler === "object") {
        coolerTxt = d.cooler.model || d.cooler.name || d.cooler.label || "";
        if (!coolerTxt) {
          var bits = [];
          if (d.cooler.height_mm) bits.push(d.cooler.height_mm + "mm");
          if (d.cooler.tdp) bits.push(d.cooler.tdp + "W");
          coolerTxt = bits.join(" · ") || "已记录";
        }
      }
      mount(withTags(head, [
          '<span class="tag">' + items.length + " 项</span>",
          d.psu_watt ? '<span class="tag mut">电源 ' + d.psu_watt + "W</span>" : "",
          coolerTxt ? '<span class="tag mut">' + esc(String(coolerTxt).slice(0, 18)) + "</span>" : ""
        ]),
        '<div class="grid g3">' + cards + "</div>");
    }).catch(function (e) {
      mount(head, card("外设", '<div class="empty">读取失败：' + esc(e.message) + "</div>"));
    });
  }

  /* ---------------- 视图：升级方案 ---------------- */
  function viewPlan() {
    var budgets = ["3000以内", "5000以内", "8000以内", "不设限"];
    var usages = ["纯游戏", "AI生图", "生产力"];
    var head = '<h1>升级方案</h1>' +
      budgets.map(function (b) {
        return '<div class="chip' + (S.plan.budget === b ? " on" : "") + '" data-budget="' + esc(b) + '">' + esc(b) + "</div>";
      }).join("") +
      '<span class="sep"></span>' +
      usages.map(function (u) {
        return '<div class="chip' + (S.plan.usage === u ? " on" : "") + '" data-usage="' + esc(u) + '">' + esc(u) + "</div>";
      }).join("") +
      '<div class="grow"></div><div class="pill" data-act="report">⎙　生成报告</div>';
    mount(head, '<div class="card"><div class="skel"></div></div>');
    var q = "/api/plan?budget=" + encodeURIComponent(S.plan.budget) + "&usage=" + encodeURIComponent(S.plan.usage);
    api(q).then(function (d) {
      var plans = d.plans || [];
      var recs = d.recs || [];
      function itemsTable(items) {
        return table([{ t: "部件" }, { t: "型号" }, { t: "价格", r: true }, { t: "性质", c: true }],
          (items || []).map(function (it) {
            return ["<td>" + esc(it.part) + '</td><td class="model">' + esc(it.model) + "</td>" +
              '<td class="num">' + money(it.price) + "</td>" +
              '<td class="c"><span class="pt ' + (it.est ? "warn" : "acc") + '">' + (it.est ? "估算" : "有报价") + "</span></td>"];
          }), "没有条目");
      }
      var planHtml = plans.length ? plans.map(function (p, i) {
        return card('<span style="color:var(--accent)">方案 ' + String.fromCharCode(65 + i) + "</span>　" + esc(p.title),
          (p.note ? '<p style="font-size:12px;color:var(--text2);margin-bottom:10px">' + esc(p.note) + "</p>" : "") +
          itemsTable(p.items) +
          '<div style="display:flex;gap:10px;align-items:center;margin-top:12px">' +
            '<span class="tag ok">合计 ' + money(p.total) + "</span>" +
            '<span class="tag mut">' + esc(p.budget || "") + "</span></div>");
      }).join("") : card("方案", '<div class="empty">' + esc(d.empty_reason || "当前条件下没有可给出的方案") + "</div>");

      var recHtml = recs.map(function (r) {
        return card(esc(r.title), itemsTable(r.items) +
          '<div style="display:flex;gap:10px;margin-top:12px"><span class="tag ok">' + money(r.total) + "</span>" +
          '<span class="tag mut">' + esc(r.budget || "") + "</span></div>", "", esc(r.note || ""));
      }).join("");

      mount(head, '<div style="display:grid;gap:var(--gap)">' +
        '<div class="grid g2"><div style="display:grid;gap:var(--gap)">' + planHtml + "</div>" +
        card("推荐整机", recHtml ? '<div style="display:grid;gap:12px">' + recHtml + "</div>" : '<div class="empty">无</div>', "", "按预算档") +
        "</div>" +
        card("取价口径", '<p class="note">' + esc(d.fresh || "") +
          "<br>价格优先级：电商实时价 → ZOL 电商挂价 → ZOL 参考报价；缺价条目标「估算」，不按最低标价推算。</p>", "", "") +
      "</div>");
    }).catch(function (e) {
      mount(head, card("方案", '<div class="empty">读取失败：' + esc(e.message) + "</div>"));
    });
  }

  /* ---------------- 视图：装机进度 ---------------- */
  function viewStatus() {
    var head = '<h1>装机进度</h1><div class="grow"></div><div class="pill" data-act="detect">↻　重新检测</div>';
    mount(head, '<div class="card"><div class="skel"></div></div>');
    api("/api/status").then(function (d) {
      var parts = d.parts || [];
      var rows = parts.map(function (p) {
        var tone = p.status.indexOf("在用") >= 0 || p.status.indexOf("使用中") >= 0 ? "pt ok" : "pt mut";
        return "<tr><td>" + esc(p.part) + '</td><td class="model">' + esc(p.model) + "</td>" +
          '<td class="c"><span class="' + tone + '">' + esc(p.status) + "</span></td></tr>";
      }).join("");
      /* 二手残值只占半屏：部件+型号合并成一列，说明列才有地方展开 */
      var resale = (d.resale || []).map(function (r) {
        return '<tr><td class="model">' + esc(r[0]) +
          '<div class="sub2">' + esc(r[1]) + "</div></td>" +
          '<td class="num" style="white-space:nowrap">' + esc(r[2]) + "</td>" +
          '<td style="color:var(--text2)">' + esc(r[3]) + "</td></tr>";
      }).join("");
      mount(withTags(head, ['<span class="tag mut">' + esc(d.detected_at || "—") + "</span>"]),
        '<div class="grid g2e">' +
        card("在役与备用清单",
          rows ? '<div class="scroll" style="max-height:calc(100vh - 300px)"><table><thead><tr><th>部件</th><th>型号</th><th class="c">状态</th></tr></thead><tbody>' +
            rows + "</tbody></table></div>" : '<div class="empty">' + esc(d.error || "无数据") + "</div>", "", parts.length + " 项") +
        card("二手残值参考",
          resale ? '<div class="scroll" style="max-height:calc(100vh - 300px)"><table><thead><tr><th>部件 / 型号</th><th class="r">估价</th><th>说明</th></tr></thead><tbody>' +
            resale + "</tbody></table></div>" : '<div class="empty">无残值数据</div>', "", "按行情折算") +
        "</div>");
    }).catch(function (e) {
      mount(head, card("装机进度", '<div class="empty">读取失败：' + esc(e.message) + "</div>"));
    });
  }

  /* ---------------- 视图：硬件数据库 ---------------- */
  function viewDb() {
    var head = '<h1>硬件数据库</h1><div class="grow"></div>' +
      '<input type="search" id="dbq" placeholder="搜索型号…" value="' + esc(S.db.q) + '">' +
      '<div class="pill" data-act="dbsearch">搜索</div>';
    mount(head, '<div class="card"><div class="skel"></div></div>');
    var q = "/api/db?cat=" + encodeURIComponent(S.db.cat) + "&q=" + encodeURIComponent(S.db.q);
    api(q).then(function (d) {
      var chips = (d.cats || []).map(function (c) {
        return '<div class="chip' + ((S.db.cat || "") === c.key ? " on" : "") + '" data-dbcat="' + esc(c.key) + '">' + esc(c.label) + "</div>";
      }).join("");
      var rows = (d.rows || []).map(function (r) {
        return '<tr><td class="model">' + esc(r.model) + "</td><td>" + esc(r.vendor) + "</td>" +
          '<td style="color:var(--text2)">' + esc(r.series || "—") + "</td>" +
          '<td style="color:var(--text2)">' + esc(r.gen || "—") + "</td>" +
          '<td class="c">' + esc(r.release || "—") + "</td>" +
          '<td class="num">' + (r.headline == null ? "—" : Number(r.headline).toFixed(1)) + "</td>" +
          '<td class="c"><span class="pt ' + (r.status === "ok" || r.status === "complete" ? "ok" : "warn") + '">' + esc(r.status || "—") + "</span></td></tr>";
      }).join("");
      var st = d.status || {};
      mount(withTags(head, [
          '<span class="tag' + (st.ok ? " ok" : " warn") + '">' + esc(st.message || "") + "</span>",
          '<span class="tag mut">' + (st.records || 0) + " 条 · 成绩 " + (st.benchmark_results || 0) + "</span>"
        ]),
        '<div style="display:grid;gap:var(--gap)">' +
        card("分类", '<div class="chips">' + chips + "</div>", "", "") +
        card("硬件记录",
          rows ? '<div class="scroll" style="max-height:calc(100vh - 320px)"><table><thead><tr>' +
            '<th>型号</th><th>厂商</th><th>系列</th><th>架构/世代</th><th class="c">发布</th><th class="r">定位分</th><th class="c">完整度</th>' +
            "</tr></thead><tbody>" + rows + "</tbody></table></div>" : '<div class="empty">没有匹配记录</div>', "", (d.rows || []).length + " 条") +
        "</div>");
      var inp = document.getElementById("dbq");
      if (inp) {
        inp.addEventListener("keydown", function (ev) {
          if (ev.key === "Enter") { S.db.q = inp.value.trim(); render(); }
        });
      }
    }).catch(function (e) {
      mount(head, card("数据库", '<div class="empty">读取失败：' + esc(e.message) + "</div>"));
    });
  }

  /* ---------------- 视图：硬件天梯 ---------------- */
  function viewTier() {
    var head = '<h1>硬件天梯</h1><div class="grow"></div>' +
      '<input type="search" id="tq" placeholder="搜索型号…" value="' + esc(S.tier.q) + '">' +
      '<div class="pill" data-act="tiersearch">搜索</div>';
    mount(head, '<div class="card"><div class="skel"></div></div>');
    var q = "/api/tier?cat=" + encodeURIComponent(S.tier.cat) +
      "&q=" + encodeURIComponent(S.tier.q) + "&vendor=" + encodeURIComponent(S.tier.vendor);
    api(q).then(function (d) {
      var chips = (d.cats || []).map(function (c) {
        return '<div class="chip' + (S.tier.cat === c.key ? " on" : "") + '" data-tiercat="' + esc(c.key) + '">' +
          esc(c.label) + " " + c.count + "</div>";
      }).join("");
      var fields = (d.fields || []).filter(function (f) { return f.key !== "rank" && f.key !== "name"; });
      var cols = [{ t: "名次", c: true }, { t: "型号" }].concat(fields.map(function (f) { return { t: f.label, c: true }; }));
      var rows = (d.rows || []).map(function (r) {
        var cells = ['<td class="c">' + esc(r.rank == null ? "—" : r.rank) + "</td>",
                     '<td class="model">' + esc(r.name) + "</td>"];
        fields.forEach(function (f) {
          var v = r[f.key];
          if (v == null || v === "") v = "—";
          if (typeof v === "number" && v >= 10000) v = v.toLocaleString("en-US");
          cells.push('<td class="c mono">' + esc(v) + "</td>");
        });
        return cells;
      });
      var vend = ['<option value="">全部品牌</option>'].concat((d.vendors || []).map(function (v) {
        return '<option value="' + esc(v) + '"' + (S.tier.vendor === v ? " selected" : "") + ">" + esc(v) + "</option>";
      })).join("");
      mount(withTags(head, [
          '<span class="tag mut">榜单更新 ' + esc(d.updated || "—") + "</span>",
          '<span class="tag mut">' + esc(d.score_label || "") + "</span>"
        ]),
        '<div style="display:grid;gap:var(--gap)">' +
        card("分类",
          '<div class="chips" style="align-items:center">' + chips +
          '<span class="grow"></span><select id="tvendor">' + vend + "</select></div>", "", "") +
        card("榜单",
          '<div class="scroll" style="max-height:calc(100vh - 320px)">' + table(cols, rows, "没有匹配型号") + "</div>",
          "", (d.total || 0) + " 款") +
        card("口径", '<p class="note">' +
          "分值为同项目内相对定位，不等于本机实测跑分；榜单为离线数据快照。收藏 / 联动对比 / 价格提醒仍在经典界面（启动加 --classic）。</p>", "", "") +
        "</div>");
      var inp = document.getElementById("tq");
      if (inp) inp.addEventListener("keydown", function (ev) {
        if (ev.key === "Enter") { S.tier.q = inp.value.trim(); render(); }
      });
      var sel = document.getElementById("tvendor");
      if (sel) sel.addEventListener("change", function () { S.tier.vendor = sel.value; render(); });
    }).catch(function (e) {
      mount(head, card("天梯", '<div class="empty">读取失败：' + esc(e.message) + "</div>"));
    });
  }

  /* ---------------- 视图：性能评测 ---------------- */
  function viewPerf() {
    var head = '<h1>性能评测</h1><div class="grow"></div><div class="pill" data-act="report">⎙　生成报告</div>';
    mount(head, '<div class="card"><div class="skel"></div></div>');
    api("/api/perf").then(function (d) {
      if (!d.ok) { mount(head, card("性能评测", '<div class="empty">' + esc(d.error || "无数据") + "</div>")); return; }
      var comp = d.completeness || {};
      function sideCard(title, s) {
        if (!s) return card(title, '<div class="empty">该部件暂无基准数据</div>');
        // 有型号但本机没有对应公开成绩时，不摆一个空的「—」卡片，直接说清楚原因
        if (s.my == null) {
          return card(title + (s.model ? '　<span style="color:var(--text2);font-weight:400;font-size:11.5px">' + esc(s.model) + "</span>" : ""),
            '<div class="empty" style="text-align:left">本机这一项暂无公开基准成绩（' + esc(s.bench || "G3D / Cinebench") +
            "），本项不参与跑分排名。<br>整机评分与其余部件不受影响，成绩补录后会自动出现排名。</div>");
        }
        var fams = (s.families || []).map(function (f) {
          return '<div class="item"><div class="t"><b>' + esc(f.label) + "</b> · " + esc(f.bench) + "</div>" +
            '<div class="v">' + (f.my == null ? "—" : num(f.my)) + " " + esc(f.unit || "") +
            (f.rank ? " · 第 " + f.rank + "/" + f.n : "") + "</div></div>";
        }).join("");
        var src = String(s.source || "");
        return card(title + '　<span style="color:var(--text2);font-weight:400;font-size:11.5px">' + esc(s.model) + "</span>",
          '<div style="display:flex;align-items:baseline;gap:10px;margin-bottom:12px">' +
            '<div class="big" style="font-size:30px">' + (s.my == null ? "—" : num(s.my)) + "</div>" +
            '<span class="eyebrow">' + esc(s.bench || "") + " · " + esc(s.unit || "") + "</span></div>" +
          '<div class="chips" style="margin-bottom:12px">' +
            (s.pos ? '<span class="tag">' + esc(s.pos) + "</span>" : "") +
            (src ? '<span class="tag mut" title="' + esc(src) + '">来源 ' + esc(src.length > 14 ? src.slice(0, 14) + "…" : src) + "</span>" : "") +
            (s.median != null ? '<span class="tag mut">中位 ' + num(s.median) + "</span>" : "") +
            (s.best ? '<span class="tag mut">最强 ' + esc(s.best) + " " + num(s.best_score) + "</span>" : "") +
          "</div>" + fams, "", "");
      }
      var bots = (d.bottlenecks || []).map(function (b) {
        var tone = b.status === "data_supported" ? "ok" : b.status === "risk" ? "warn" : "mut";
        return '<div class="item"><span class="pt ' + tone + '" style="flex:0 0 auto">' + esc(b.severity || b.status) + "</span>" +
          '<div class="t"><b>' + esc(b.title) + "</b><br>" + esc(b.conclusion || "") + "</div></div>";
      }).join("");
      var scens = (d.scenarios || []).map(function (s) {
        return '<div class="scen"><div class="h"><b>' + esc(s.name) + '</b><span class="tag' +
          (String(s.fit).indexOf("较适合") >= 0 ? " ok" : "") + '">' + esc(s.fit) + "</span></div>" +
          "<p>" + (s.basis || []).map(esc).join("；") + "</p>" +
          (s.limits && s.limits.length ? '<p style="margin-top:6px;color:var(--text2)">限制：' + s.limits.map(esc).join("；") + "</p>" : "") +
          "</div>";
      }).join("");
      mount(withTags(head, [
          '<span class="tag' + (comp.ok === comp.total ? " ok" : "") + '">数据完整度 ' + esc(comp.label || "—") + "</span>",
          '<span class="tag mut">' + esc(d.resolution || "") + " · " + esc(d.usage || "") + "</span>",
          '<span class="tag mut">基准数据 ' + esc((d.dates || {}).at || "—") + "</span>"
        ]),
        '<div style="display:grid;gap:var(--gap)">' +
        '<div class="grid g2">' + sideCard("处理器", d.cpu) + sideCard("显卡", d.gpu) + "</div>" +
        '<div class="grid g2">' +
          card("数据支持的限制", bots ? bots : '<div class="empty">没有数据支持的限制</div>', "", (d.bottlenecks || []).length + " 条") +
          card("使用场景适配", scens ? '<div style="display:grid;gap:10px">' + scens + "</div>" : '<div class="empty">无</div>', "", (d.scenarios || []).length + " 项") +
        "</div>" +
        card("口径", '<p class="note">' +
          (d.notes || []).map(esc).join("<br>") + "</p>", "", "") +
        "</div>");
    }).catch(function (e) {
      mount(head, card("性能评测", '<div class="empty">读取失败：' + esc(e.message) + "</div>"));
    });
  }

  /* ---------------- 路由 ---------------- */
  var VIEWS = {
    overview: viewOverview, prices: viewPrices, periphs: viewPeriphs, plan: viewPlan,
    status: viewStatus, db: viewDb, tier: viewTier, perf: viewPerf
  };

  function render() {
    renderNav();
    (VIEWS[S.view] || viewOverview)();
  }

  function go(view) {
    if (!VIEWS[view]) view = "overview";
    if (S.view === view) { render(); return; }
    S.view = view;
    try { history.replaceState(null, "", "#/" + view); } catch (e) {}
    render();
  }

  /* ---------------- 淘宝 / 京东 扫码登录 ---------------- */
  var LOGIN = { sites: null, busy: "" };

  function syncLoginHead() {
    if (!document.getElementById("lg-taobao") && !document.getElementById("lg-jd")) return;
    api("/api/login").then(function (d) {
      LOGIN.sites = d.sites || [];
      LOGIN.busy = d.busy || "";
      LOGIN.sites.forEach(function (s) {
        var el = document.getElementById("lg-" + s.site);
        if (!el) return;
        el.dataset.loggedin = s.logged_in ? "1" : "";
        el.className = "pill shop" + (s.logged_in ? " ok" : "") + (s.site === LOGIN.busy ? " wait" : "");
        el.textContent = s.logged_in
          ? ("✓　" + s.label + " 已登录")
          : ("▦　登录" + s.label);
        el.title = s.logged_in
          ? ("已登录" + (s.saved_at ? "（" + s.saved_at + "）" : "") + "，点击退出登录")
          : ("打开独立浏览器窗口，扫码登录" + s.label + "后自动抓电商实时价");
      });
      if (LOGIN.busy) {
        var b = document.getElementById("lg-" + LOGIN.busy);
        if (b) { b.textContent = "◌　等待扫码…"; b.title = "登录窗口已打开，请在窗口里扫码"; }
      }
    }).catch(function () { /* 登录态读不到不影响行情显示 */ });
  }

  function doShop(site) {
    var s = (LOGIN.sites || []).filter(function (x) { return x.site === site; })[0] || {};
    var label = s.label || (site === "jd" ? "京东" : "淘宝");
    if (s.logged_in) {
      if (!window.confirm("将删除本机保存的" + label + "登录态与专用浏览器缓存（不影响你日常用的浏览器）。\n已抓到的实时价会保留在行情里。继续？")) return;
      toast("正在退出" + label + "…");
      api("/api/action/logout", { site: site }).then(function (r) {
        toast(r.msg || (label + " 已退出登录"));
        syncLoginHead();
        if (S.view === "prices") viewPrices();
      }).catch(function (e) { toast("退出失败：" + e.message, "err"); });
      return;
    }
    toast("正在打开" + label + "登录窗口，请在窗口里扫码…");
    api("/api/action/login", { site: site }).then(function (r) {
      if (r.already) { toast(r.msg || "已是登录态"); return syncLoginHead(); }
      busy(true); progress(true, 0.08);
      return poll(r.job, function (j) {
        if (j.msg) toast(j.msg);
        var ratio = j.total ? j.done / j.total : 0.12;
        progress(true, Math.max(0.08, Math.min(0.94, ratio * 0.95)));
      }).then(function (j) {
        progress(false); busy(false);
        toast(j.msg || (label + " 登录完成"));
        syncLoginHead();
        return api("/api/bootstrap").then(function (b) {
          S.boot = b;
          if (S.view === "prices") viewPrices(); else if (S.view === "overview") render();
        });
      });
    }).catch(function (e) {
      progress(false); busy(false);
      toast("登录未完成：" + e.message, "err");
      syncLoginHead();
    });
  }

  /* ---------------- 动作 ---------------- */
  function runJob(path, label) {
    busy(true); progress(true, 0.05);
    toast(label + "…");
    return api(path, {}).then(function (r) {
      return poll(r.job, function (j) {
        var ratio = j.total ? j.done / j.total : 0.2;
        progress(true, Math.max(0.08, ratio));
      });
    }).then(function (j) {
      progress(false); busy(false);
      toast(label + "完成");
      return api("/api/bootstrap").then(function (b) { S.boot = b; render(); });
    }).catch(function (e) {
      progress(false); busy(false);
      toast(label + "失败：" + e.message, "err");
    });
  }

  function doReport() {
    toast("正在生成报告…");
    api("/api/action/report", {}).then(function (r) {
      var u = r.url + "?t=" + encodeURIComponent(S.token);
      window.open(u, "_blank");
      toast("报告已生成（" + Math.round(r.size / 1024) + " KB）");
    }).catch(function (e) { toast("报告生成失败：" + e.message, "err"); });
  }

  function doUpdate() {
    toast("正在检查更新…");
    api("/api/action/update", {}).then(function (r) {
      if (!r.ok) return toast("检查更新不可用：" + (r.error || ""), "err");
      var i = r.info || {};
      toast("最新版本：" + (i.version || i.tag || "已是最新"));
    }).catch(function (e) { toast("检查更新失败：" + e.message, "err"); });
  }

  function doDetect() { runJob("/api/action/detect", "检测本机配置"); }
  function doRefresh() { runJob("/api/action/refresh", "刷新实时行情"); }

  /* ---------------- 事件 ---------------- */
  document.addEventListener("click", function (ev) {
    var t = ev.target;
    var el = t.closest ? t.closest("[data-view],[data-act],[data-shop],[data-cat],[data-dbcat],[data-tiercat],[data-budget],[data-usage]") : null;
    if (!el) return;
    if (el.dataset.view) return go(el.dataset.view);
    if (el.hasAttribute("data-shop")) return doShop(el.dataset.shop);
    if (el.dataset.cat) { S.priceCat = el.dataset.cat; return viewPrices(); }
    if (el.dataset.dbcat !== undefined && el.dataset.dbcat !== undefined && el.hasAttribute("data-dbcat")) {
      S.db.cat = el.dataset.dbcat; return render();
    }
    if (el.hasAttribute("data-tiercat")) { S.tier.cat = el.dataset.tiercat; S.tier.vendor = ""; return render(); }
    if (el.hasAttribute("data-budget")) { S.plan.budget = el.dataset.budget; return viewPlan(); }
    if (el.hasAttribute("data-usage")) { S.plan.usage = el.dataset.usage; return viewPlan(); }
    var act = el.dataset.act;
    if (act === "detect") return doDetect();
    if (act === "refresh") return doRefresh();
    if (act === "report") return doReport();
    if (act === "dbsearch") { var q1 = document.getElementById("dbq"); S.db.q = q1 ? q1.value.trim() : ""; return render(); }
    if (act === "tiersearch") { var q2 = document.getElementById("tq"); S.tier.q = q2 ? q2.value.trim() : ""; return render(); }
  });

  document.addEventListener("keydown", function (ev) {
    var ctrl = ev.ctrlKey || ev.metaKey;
    if (ev.key === "F5") { ev.preventDefault(); return doRefresh(); }
    if (ev.key === "F1") { ev.preventDefault(); return toast("F5 刷行情 · Ctrl+R 出报告 · Ctrl+1~8 切页 · Ctrl+U 更新"); }
    if (ctrl && (ev.key === "r" || ev.key === "R")) { ev.preventDefault(); return doReport(); }
    if (ctrl && (ev.key === "u" || ev.key === "U")) { ev.preventDefault(); return doUpdate(); }
    if (ctrl && ev.key >= "1" && ev.key <= "8") {
      ev.preventDefault();
      var k = NAVI[Number(ev.key) - 1];
      if (k) go(k.k);
    }
  });

  function wireHeader() {
    var theme = document.getElementById("btnTheme");
    if (theme) theme.addEventListener("click", function () {
      applyTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
      render();
    });
    var det = document.getElementById("btnDetect");
    if (det) det.addEventListener("click", doDetect);
    var upd = document.getElementById("btnUpdate");
    if (upd) upd.addEventListener("click", doUpdate);
  }

  /* ---------------- 启动 ---------------- */
  function boot() {
    var p = new URLSearchParams(location.search);
    var t = p.get("t") || "";
    if (t) {
      S.token = t;
      try { sessionStorage.setItem("pcinsight.token", t); } catch (e) {}
      try { history.replaceState(null, "", location.pathname + location.hash); } catch (e) {}
    } else {
      try { S.token = sessionStorage.getItem("pcinsight.token") || ""; } catch (e) {}
    }
    var hash = (location.hash || "#/overview").replace("#/", "");
    if (VIEWS[hash]) S.view = hash;

    initTheme();
    var forced = p.get("theme");
    if (forced === "dark" || forced === "light") applyTheme(forced);
    wireHeader();
    startKeepAlive();
    render();

    api("/api/bootstrap").then(function (b) {
      S.boot = b;
      var brand = document.getElementById("brand");
      if (brand && b.name) brand.textContent = b.name + "　PCInsight";
      var tg = document.getElementById("tagline");
      if (tg) tg.textContent = (b.version || "") + " · " + (b.tagline || "");
      var lt = document.getElementById("livetext");
      if (lt) lt.textContent = "行情状态：已就绪 · " + ((b.price_meta || {}).items || 0) + " 项";
      setOffline(false);
      render();
    }).catch(function (e) {
      var msg = String((e && e.message) || e);
      if (/Failed to fetch|NetworkError|Load failed/i.test(msg)) {
        setOffline(true, "本地服务没有响应（端口可能已随程序退出）");
      }
      toast("连接本地服务失败：" + msg, "err");
    });
  }

  window.addEventListener("hashchange", function () {
    var h = (location.hash || "#/overview").replace("#/", "");
    if (VIEWS[h] && h !== S.view) { S.view = h; render(); }
  });

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
