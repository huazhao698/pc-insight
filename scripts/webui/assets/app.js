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
    status: { filter: "全部", q: "" },
    db: { cat: "", q: "", limit: 200 },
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

  function table(cols, rows, emptyText, extraCls, maxH) {
    if (!rows || !rows.length) return '<div class="empty">' + esc(emptyText || "没有数据") + "</div>";
    var hasW = false;
    for (var w = 0; w < cols.length; w++) { if (cols[w] && cols[w].w) { hasW = true; break; } }
    var cg = !hasW ? "" : "<colgroup>" + cols.map(function (c) {
      return '<col style="width:' + (Number(c && c.w) || 90) + 'px">';
    }).join("") + "</colgroup>";
    var head = cols.map(function (c) {
      var cls = c.a === "e" ? "r" : c.a === "center" ? "c" : (c.r ? "r" : c.c ? "c" : "");
      return '<th class="' + cls + '">' + esc(c.t) + "</th>";
    }).join("");
    var body = rows.map(function (r) {
      var cells = r.cells || r;
      return "<tr " + (r.attr || "") + ">" + cells.map(function (cell, i) {
        var c = cols[i] || {};
        var cls = c.a === "e" ? "r " : c.a === "center" ? "c " : (c.r ? "r " : c.c ? "c " : "");
        cls += c.k || "";
        return '<td class="' + cls + '">' + cell + "</td>";
      }).join("") + "</tr>";
    }).join("");
    return '<div class="scroll" style="max-height:' + (maxH || "none") + '"><table class="' +
      (hasW ? "fixed " : "") + (extraCls || "") + '">' + cg +
      "<thead><tr>" + head + "</tr></thead><tbody>" + body + "</tbody></table></div>";
  }

  /* ---------------- 浮层 ---------------- */
  var MODAL = document.getElementById("modal");
  var SHEET = document.getElementById("sheet");

  function openModal(html) {
    if (!MODAL || !SHEET) return;
    SHEET.innerHTML = html;
    MODAL.className = "modal show";
  }

  function closeModal() {
    if (!MODAL || !SHEET) return;
    MODAL.className = "modal";
    SHEET.innerHTML = "";
  }

  function modalHead(title, sub) {
    return '<div class="mh"><b>' + esc(title) + '</b><div class="x" data-mclose="1">✕</div></div>' +
      (sub ? '<div class="msub">' + sub + "</div>" : "");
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
      '<div class="hints">F5 刷行情 · Ctrl+R 出报告<br>Ctrl+1~8 切页 · Ctrl+U 更新<br>F1 帮助 · 拖窗口边缘可缩放</div></div>';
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

    var srcTag = " mut", srcTxt = "缓存";
    if (b.source === "detect") { srcTag = " ok"; srcTxt = "本次实测"; }
    else if (b.source === "cache") { srcTag = " mut"; srcTxt = "上次检测缓存"; }
    else if (b.source === "cache-stale") { srcTag = " warn"; srcTxt = "缓存已过期，正在重测"; }
    else if (b.source === "failed") { srcTag = " warn"; srcTxt = "检测未成功"; }
    var head = '<h1>概览与评测</h1>' +
      '<span class="tag' + srcTag + '">' +
        esc(srcTxt) + " " + esc((b.detected_at || "").slice(5, 16)) + "</span>" +
      '<span class="tag mut">检测："' + esc(m.os || "—") + '"</span>' +
      '<div class="grow"></div>' +
      '<div class="pill" data-act="detect">↻　重新检测</div>' +
      '<div class="pill" data-act="report">⎙　生成报告</div>';

    var errBanner = "";
    if (b.detect_error || b.source === "failed") {
      errBanner = '<div class="card" style="border-color:rgba(255,120,120,.5);margin-bottom:var(--gap)">' +
        '<b>检测没有成功：</b>' + esc(b.detect_error || "检测没有返回配置") +
        '<div class="eyebrow" style="margin-top:6px;color:var(--text2)">下面显示的不是本次实测数据；请点右上角「重新检测」，仍失败请查看日志。</div></div>';
    } else if (b.stale) {
      errBanner = '<div class="card" style="margin-bottom:var(--gap)"><b>缓存结果已过期</b>' +
        '<div class="eyebrow" style="margin-top:6px;color:var(--text2)">正在后台重新读取本机硬件信息，完成后自动刷新。</div></div>';
    }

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
      var note = esc(r.note);
      if (r.score == null && /规格缺少/.test(String(r.note || ""))) {
        note += ' <a href="javascript:void(0)" data-view="periphs" style="color:var(--accent);white-space:nowrap">去联网补全 →</a>';
      }
      return "<tr><td>" + esc(r.part) + '</td><td class="model">' + esc(r.model) + "</td>" +
        '<td class="num">' + (r.score == null ? "—" : Number(r.score).toFixed(1)) + "</td>" +
        '<td style="color:var(--text2)">' + note + "</td></tr>";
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
        errBanner +
        heroHtml +
        '<div class="grid g2">' + scoreCard + verdict + "</div>" +
        '<div class="grid g2e">' + detail + coverage + "</div>" +
      "</div>");
  }

  /* ---------------- 视图：实时行情 ---------------- */
  var PRICE_CATS = [["gpu", "显卡"], ["cpu", "CPU"], ["mem", "内存"], ["ssd", "固态硬盘"],
                    ["psu", "电源"], ["cooler", "散热器"], ["case", "机箱"], ["lcd", "显示器"],
                    ["", "其他 / 不确定"]];

  function viewPrices() {
    var head = '<h1>实时行情</h1><span class="tag mut" id="pmeta">读取中…</span><div class="grow"></div>' +
      '<div class="pill shop" id="lg-taobao" data-shop="taobao" title="扫码登录淘宝">▦　登录淘宝</div>' +
      '<div class="pill shop" id="lg-jd" data-shop="jd" title="扫码登录京东">▦　登录京东</div>' +
      '<div class="pill" data-act="refresh">⟳　刷新行情</div>' +
      '<div class="pill acc" data-act="priceform">＋　添加配置</div>';
    mount(head, '<div class="card"><div class="skel"></div></div>');
    syncLoginHead();
    api("/api/prices").then(function (d) {
      var cats = d.cats || [];
      if (!S.priceCat && cats.length) S.priceCat = cats[0].name;
      var cur = cats.filter(function (c) { return c.name === S.priceCat; })[0] || cats[0] || { items: [] };
      if (!cats.filter(function (c) { return c.name === S.priceCat; })[0]) S.priceCat = cur.name;
      var meta = d.meta || {};
      var chips = cats.map(function (c) {
        return '<div class="chip' + (c.name === cur.name ? " on" : "") + '" data-cat="' + esc(c.name) + '">' +
          esc(c.name) + " " + (c.items || []).length + "</div>";
      }).join("");
      var isCustom = !!cur.custom;
      var rows = (cur.items || []).map(function (it) {
        var trend = String(it.trend || "");
        var tc = trend.indexOf("降") >= 0 ? "pt ok" : trend.indexOf("涨") >= 0 ? "pt warn" : "pt mut";
        var nat = it.nature && it.nature.label && it.nature.label !== "性质未标注" ? it.nature.label : (it.basis || "性质未标注");
        var tone = it.nature && it.nature.label !== "性质未标注"
          ? (it.nature.tone === "warn" ? "pt warn" : "pt acc") : "pt mut";
        var html = '<tr><td class="model">' + esc(it.name) + "</td>" +
          '<td class="num">' + money(it.cur) + "</td>" +
          '<td class="num" style="color:var(--text2)">' + money(it.low) + "</td>" +
          '<td class="num" style="color:var(--text2)">' + money(it.high) + "</td>" +
          '<td class="c"><span class="' + tc + '">' + esc(trend || "—") + "</span></td>" +
          '<td class="c"><span class="' + tone + '">' + esc(nat) + "</span></td>" +
          '<td style="color:var(--text2)">' + esc(it.source || "—") + "</td>" +
          '<td style="color:var(--text2);white-space:nowrap">' + esc((it.live_at || "").slice(5, 16) || "—") + "</td>" +
          (isCustom ? '<td class="c"><div class="del" data-delprice="' + esc(it.name) +
            '" title="删除这条自定义行情">✕</div></td>' : "") + "</tr>";
        return html;
      }).join("");
      var form =
        '<div class="formgrid">' +
          '<div class="field s3"><span>型号（写全一点更容易搜到）</span>' +
            '<input id="pp-name" type="text" placeholder="例如 RTX 5060 Ti 16G / i5-14600KF"></div>' +
          '<div class="field s2"><span>分类</span><select id="pp-cat">' +
            PRICE_CATS.map(function (c) {
              return '<option value="' + c[0] + '"' + (c[0] === "gpu" ? " selected" : "") + ">" + c[1] + "</option>";
            }).join("") + "</select></div>" +
          '<div class="field"><span>手动价（可空）</span>' +
            '<input id="pp-manual" type="text" inputmode="numeric" placeholder="元"></div>' +
        "</div>" +
        '<div style="display:flex;gap:10px;margin-top:12px;align-items:center;flex-wrap:wrap">' +
          '<div class="pill sm acc" data-act="priceadd">抓取并添加</div>' +
          '<div class="hint" style="font-size:11px;color:var(--text3)">按型号去 ZOL 搜同款再读参考价（约 5~20 秒）。' +
          '搜不到就填「手动价」，会明确标成手动录入，不混进电商实时价。</div>' +
        "</div>";
      var tblCols = '<th>型号</th><th class="r">现价</th><th class="r">最低</th><th class="r">最高</th>' +
        '<th class="c">涨跌</th><th class="c">价格性质</th><th>来源</th><th>更新</th>' +
        (isCustom ? '<th class="c">操作</th>' : "");
      mount(head.replace("读取中…", esc(meta.updated || "—") + " · " + esc((cur.items || []).length) + " 项"),
        '<div style="display:grid;gap:var(--gap)">' +
          card("板块", '<div class="chips">' + chips + "</div>", "", esc((meta.custom_count || 0) + " 条自定义")) +
          card(esc(cur.name) + "行情",
            '<div class="scroll" style="max-height:calc(100vh - 380px)"><table class="tight"><thead><tr>' +
            tblCols + "</tr></thead><tbody>" +
            (rows || '<tr><td colspan="9"><div class="empty">这个板块还没有条目，可以在下面「自定义行情」里加</div></td></tr>') +
            "</tbody></table></div>", "", (cur.items || []).length + " 项") +
          card("自定义行情 · 填型号自动抓价", form, "", "写进本机，不进仓库") +
          card("口径", '<p class="note">' +
            esc(meta.fresh || "") + "<br>" + esc(meta.live_note || meta.disclaimer || "") + "</p>", "", "") +
        "</div>");
    }).catch(function (e) {
      mount(head, card("行情", '<div class="empty">读取失败：' + esc(e.message) + "</div>"));
    });
  }

  function doPriceAdd() {
    var nameEl = document.getElementById("pp-name");
    var catEl = document.getElementById("pp-cat");
    var manEl = document.getElementById("pp-manual");
    var name = nameEl ? nameEl.value.trim() : "";
    if (name.length < 3) { toast("型号至少写 3 个字，例如 RTX 5060 Ti", "err"); return; }
    var payload = { name: name, cat: catEl ? catEl.value : "gpu", manual_price: manEl ? manEl.value.trim() : "" };
    busy(true); progress(true, 0.12);
    toast("正在按型号去 ZOL 搜同款价…");
    api("/api/action/price_add", payload).then(function (r) {
      progress(false); busy(false);
      if (!r.ok) { toast(r.error || "添加失败", "err"); return; }
      var it = r.item || {};
      toast("已添加：" + (it.name || name) + " · " + money(it.cur) + "（" + (it.basis || "抓取") + "）");
      S.priceCat = "我的自定义";
      viewPrices();
    }).catch(function (e) {
      progress(false); busy(false);
      toast("添加失败：" + e.message, "err");
    });
  }

  function doPriceDel(name) {
    if (!window.confirm("删除自定义行情「" + name + "」？内置行情不受影响。")) return;
    api("/api/action/price_del", { name: name }).then(function (r) {
      if (!r.ok) { toast(r.error || "删除失败", "err"); return; }
      toast("已删除 " + name);
      viewPrices();
    }).catch(function (e) { toast("删除失败：" + e.message, "err"); });
  }

  /* ---------------- 视图：外设 ---------------- */
  var PERIPH_PARTS = ["CPU", "显卡", "主板", "内存", "硬盘", "电源", "散热器", "机箱",
                      "显示器", "键盘", "鼠标", "耳机", "音箱", "摄像头", "其他"];

  function periphForm() {
    return '<div class="formgrid">' +
      '<div class="field s2"><span>部件</span><select id="pf-part">' +
        PERIPH_PARTS.map(function (p) { return '<option value="' + esc(p) + '">' + esc(p) + "</option>"; }).join("") +
      "</select></div>" +
      '<div class="field s4"><span>型号（必填）</span>' +
        '<input id="pf-model" type="text" placeholder="例如 瓦尔基里 EL125 / 雷神 JQ27F210"></div>' +
      '<div class="field s3"><span>规格摘要</span><input id="pf-spec" type="text" placeholder="例如 双塔6热管 · 260W · 157mm"></div>' +
      '<div class="field"><span>自评（0~10）</span><input id="pf-score" type="text" inputmode="decimal" placeholder="可空"></div>' +
      '<div class="field s2"><span>备注</span><input id="pf-note" type="text" placeholder="可空"></div>' +
    "</div>" +
    '<div style="display:flex;gap:10px;margin-top:12px;align-items:center;flex-wrap:wrap">' +
      '<div class="pill sm acc" data-act="periphadd">保存到我的外设</div>' +
      '<div class="hint" style="font-size:11px;color:var(--text3)">写在本机用户目录；不内置任何样例外设，没填就是没有。评分按规格推导，自评只作参考。</div>' +
    "</div>";
  }

  function viewPeriphs() {
    var head = '<h1>我的外设</h1><div class="grow"></div>' +
      '<div class="pill acc" data-act="enrichall">⇄　一键联网补全</div>' +
      '<div class="pill" data-act="report">⎙　生成报告</div>';
    mount(head, '<div class="card"><div class="skel"></div></div>');
    api("/api/periphs").then(function (d) {
      var items = d.items || [];
      var cards = items.map(function (p) {
        var sc = p.score == null ? null : Number(p.score);
        var tone = sc == null ? "pt mut" : sc >= 8 ? "pt ok" : sc >= 6 ? "pt acc" : "pt warn";
        var srcTag = p.auto
          ? '<span class="tag" style="font-size:10px;padding:2px 8px">自动检测</span>'
          : '<span class="tag mut" style="font-size:10px;padding:2px 8px">手动录入</span>';
        var selfTxt = "";
        if (!p.auto && p.self_score != null && p.self_score !== "") {
          selfTxt = '<div style="margin-top:6px;font-size:11px;color:var(--text3)">自评 ' +
            esc(String(p.self_score)) + '（仅参考，不参与评分）</div>';
        }
        var noteTxt = "";
        if (p.judge) {
          noteTxt = '<p style="margin-top:9px;font-size:11.5px;color:var(--text2);line-height:1.65">' +
            esc(p.judge) + "</p>";
        }
        if (p.user_note) {
          noteTxt += '<p style="margin-top:6px;font-size:11px;color:var(--text3);line-height:1.6">备注：' +
            esc(p.user_note) + "</p>";
        }
        var srcLine = "";
        if (p.spec_source && p.spec_source.from) {
          srcLine = '<div style="margin-top:6px;font-size:10.5px;color:var(--text3);line-height:1.6">规格来源：' +
            esc(p.spec_source.from) + (p.spec_source.at ? "（" + esc(String(p.spec_source.at).slice(0, 16)) + "）" : "") +
            "</div>";
        }
        var lookupBtn = p.auto ? "" :
          '<div style="display:flex;gap:8px;margin-top:10px;align-items:center;flex-wrap:wrap">' +
            '<div class="pill sm" data-lookup="' + esc(String(p.i)) + '">⇄ 联网补全规格</div>' +
            '<span style="font-size:10.5px;color:var(--text3)">全网检索规格并给出依据，确认后才回填</span>' +
          "</div>";
        return '<div class="card"><div style="display:flex;align-items:center;gap:10px">' +
          '<b style="font-size:12.5px">' + esc(p.part) + "</b>" + srcTag +
          '<span class="grow"></span>' +
          (sc == null
            ? '<span class="tag mut" style="font-size:10px;padding:2px 8px">未评级</span>'
            : '<span class="' + tone + '">' + sc.toFixed(1) + "</span>") +
          (p.auto ? "" : '<div class="del" data-delperiph="' + esc(String(p.i)) + '" title="删除这一条">✕</div>') +
          "</div>" +
          '<div style="margin-top:9px;font-size:13px;font-weight:700">' + esc(p.model) + "</div>" +
          '<div style="margin-top:4px;font-size:12px;color:var(--text2)">' + esc(p.spec) + "</div>" +
          srcLine + selfTxt + noteTxt + lookupBtn +
          "</div>";
      }).join("");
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
          d.auto_count ? '<span class="tag acc">自动检测 ' + d.auto_count + " 项</span>" : "",
          d.psu_watt ? '<span class="tag mut">电源 ' + d.psu_watt + "W</span>" : "",
          coolerTxt ? '<span class="tag mut">' + esc(String(coolerTxt).slice(0, 18)) + "</span>" : ""
        ]),
        '<div style="display:grid;gap:var(--gap)">' +
          card("添加外设", periphForm(), "", "自己维护清单") +
          (cards ? '<div class="grid g3">' + cards + "</div>"
                 : card("清单", '<div class="empty">还没有外设记录：系统检测到的显示器/网卡会自动出现在这里；电源、机箱、散热器等检测不到的用上面的表单录入</div>')) +
        "</div>");
      /* 有「未评级」的手动外设时，自动在后台联网补全一次（同一组待补项每个会话只自动试一次，避免反复请求） */
      var unrated = items.filter(function (p) { return !p.auto && p.score == null; });
      if (unrated.length) {
        var sig = unrated.map(function (p) { return String(p.part) + "|" + String(p.model); }).join(";");
        if (sessionStorage.getItem("pcinsight.autospec") !== sig) {
          sessionStorage.setItem("pcinsight.autospec", sig);
          setTimeout(function () { doEnrichAll(true); }, 350);
        }
      }
    }).catch(function (e) {
      mount(head, card("外设", '<div class="empty">读取失败：' + esc(e.message) + "</div>"));
    });
  }

  function doPeriphAdd() {
    function val(id) { var el = document.getElementById(id); return el ? el.value.trim() : ""; }
    var payload = { part: val("pf-part"), model: val("pf-model"), spec: val("pf-spec"),
                    score: val("pf-score"), note: val("pf-note") };
    if (!payload.model) { toast("型号要填，不然记了也没用", "err"); return; }
    api("/api/action/periph_add", payload).then(function (r) {
      if (!r.ok) { toast(r.error || "保存失败", "err"); return; }
      toast("已加入外设清单，共 " + r.total + " 项");
      api("/api/bootstrap").then(function (b) { S.boot = b; });
      viewPeriphs();
    }).catch(function (e) { toast("保存失败：" + e.message, "err"); });
  }

  function doPeriphDel(idx) {
    if (!window.confirm("从我的外设里删除这一条手动录入项？")) return;
    api("/api/action/periph_del", { i: Number(idx) }).then(function (r) {
      if (!r.ok) { toast(r.error || "删除失败", "err"); return; }
      toast("已删除 " + (r.removed || ""));
      api("/api/bootstrap").then(function (b) { S.boot = b; });
      viewPeriphs();
    }).catch(function (e) { toast("删除失败：" + e.message, "err"); });
  }

  /* 联网补全：查到的规格必须先展示证据，用户点「采用并回填」才写入 */
  function doPeriphLookup(i, force) {
    toast(force ? "正在重新联网核对规格…" : "正在联网核对规格…");
    api("/api/action/periph_lookup", { i: Number(i), force: !!force }).then(function (r) {
      if (!r.ok) { toast(r.error || "联网查询失败", "err"); return; }
      openLookupResult(r);
    }).catch(function (e) { toast("联网查询失败：" + e.message, "err"); });
  }

  function openLookupResult(r) {
    var i = r.i;
    var body = '<p class="note">' + esc(r.message || "") + "</p>";
    if (r.found && r.spec) {
      body += '<div style="margin-top:10px"><div class="eyebrow">联网查到的规格</div>' +
        '<div style="margin-top:4px;font-size:13px;font-weight:700">' + esc(r.spec) + "</div></div>";
      var fields = r.fields || {};
      body += '<div style="margin-top:10px;display:grid;gap:8px">' + Object.keys(fields).map(function (k) {
        var f = fields[k] || {};
        var ev = (f.evidence || [])[0] || {};
        var cf = f.confidence === "high"
          ? '<span class="tag ok" style="font-size:10px;padding:2px 8px">多源一致</span>'
          : '<span class="tag mut" style="font-size:10px;padding:2px 8px">单一来源</span>';
        return '<div class="item"><div class="t">' + cf + " <b>" + esc(f.display || "") + "</b>" +
          (ev.site ? ' <span class="tag mut" style="font-size:10px;padding:2px 8px">' + esc(ev.site) + "</span>" : "") +
          '<div style="margin-top:4px;font-size:11px;color:var(--text2);line-height:1.6">' +
          esc(String(ev.text || "").slice(0, 190)) + "</div></div></div>";
      }).join("") + "</div>";
      var merged = r.merged_spec || r.spec;
      body += '<div class="item" style="margin-top:8px"><div class="t"><b>回填后规格：</b>' + esc(merged) + "</div></div>";
      if (r.sources && r.sources.length) {
        body += '<div class="eyebrow" style="margin-top:10px">检索到的来源（' + r.sources.length + " 条）</div>" +
          '<div style="margin-top:4px;max-height:112px;overflow:auto;font-size:11px;color:var(--text2);line-height:1.7">' +
          r.sources.slice(0, 6).map(function (s) {
            var u = String(s.url || "");
            var t = esc(String(s.title || s.site || u).slice(0, 76));
            if (u && /^https?:\/\//i.test(u)) {
              return '<div><a href="' + esc(u) + '" target="_blank" rel="noopener" style="color:var(--accent)">' +
                t + "</a>" + (s.site ? " · " + esc(s.site) : "") + "</div>";
            }
            return "<div>" + t + (s.site ? " · " + esc(s.site) : "") + "</div>";
          }).join("") + "</div>";
      }
      body += '<div class="mfoot">' +
        '<div class="pill sm" data-mclose="1">取消</div>' +
        (i != null ? '<div class="pill sm" data-lookupretry="' + esc(String(i)) + '">↻ 重新联网</div>' : "") +
        (i != null ? '<div class="pill sm acc" data-lookupapply="' + esc(String(i)) + '" data-spec="' + esc(r.spec) + '">采用并回填</div>' : "") +
        "</div>";
    } else {
      body += '<p class="hint" style="margin-top:10px">没查到时不会改动现有规格，也不会给猜测值。可以补全型号（品牌 + 完整型号编号，如 EL125 / JQ27F210）后再试。</p>' +
        '<div class="mfoot">' +
        (i != null ? '<div class="pill sm" data-lookupretry="' + esc(String(i)) + '">↻ 重新联网</div>' : "") +
        '<div class="pill sm" data-mclose="1">关闭</div></div>';
    }
    openModal(modalHead("联网补全 · " + esc(r.part || ""), esc(r.model || "")) + body);
  }

  function doPeriphApply(i, spec) {
    api("/api/action/periph_apply", { i: Number(i), spec: String(spec || "") }).then(function (r) {
      if (!r.ok) { toast(r.error || "回填失败", "err"); return; }
      closeModal();
      toast("已回填规格：" + String(r.query_spec || r.spec || "").slice(0, 42));
      api("/api/bootstrap").then(function (b) { S.boot = b; }).catch(function () {});
      viewPeriphs();
    }).catch(function (e) { toast("回填失败：" + e.message, "err"); });
  }

  var _enrichBusy = false;
  function doEnrichAll(silent) {
    if (_enrichBusy) return;
    _enrichBusy = true;
    busy(true); progress(true, 0.05);
    toast(silent ? "检测到规格不全的外设，正在自动联网补全…" : "正在联网补全全部外设规格…");
    api("/api/action/periph_enrich", { only_unrated: !!silent }).then(function (r) {
      if (!r.ok) throw new Error(r.error || "启动失败");
      return poll(r.job, function (j) {
        if (j.total) progress(true, Math.max(0.08, j.done / j.total));
        if (j.msg) toast(j.msg);
      });
    }).then(function (j) {
      _enrichBusy = false;
      progress(false); busy(false);
      if (j.state === "error") { toast("联网补全失败：" + (j.error || ""), "err"); return; }
      var res = (j.result && j.result.items) || [];
      var filled = (j.result && j.result.filled) || 0;
      if (silent) {
        toast(filled ? ("已自动联网补全 " + filled + " 项外设规格并重新评级") : (j.msg || "联网补全完成"));
        api("/api/bootstrap").then(function (b) { S.boot = b; }).catch(function () {});
        if (S.view === "periphs") viewPeriphs();
        return;
      }
      var lines = res.map(function (x) {
        var ok = x.spec ? '<span style="color:var(--ok)">已回填</span>' : '<span style="color:var(--text3)">未改动</span>';
        return "<div style=\"margin-top:6px;font-size:12px;line-height:1.6\"><b>" + esc(x.part || "") + " " +
          esc(x.model || "") + "</b>　" + ok + "<br><span style=\"color:var(--text2);font-size:11px\">" +
          esc(x.spec || x.message || "") + "</span></div>";
      }).join("");
      openModal(modalHead("一键联网补全", esc(j.msg || "")) +
        (lines || '<div class="empty">没有可联网补全的手动外设项</div>') +
        '<div class="mfoot"><div class="pill sm" data-act="openperiphs">打开我的外设</div>' +
        '<div class="pill sm acc" data-mclose="1">知道了</div></div>');
      api("/api/bootstrap").then(function (b) { S.boot = b; }).catch(function () {});
      if (S.view === "periphs") viewPeriphs();
    }).catch(function (e) {
      _enrichBusy = false;
      progress(false); busy(false);
      toast("联网补全失败：" + e.message, "err");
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
  var STATUS_ORDER = ["使用中", "在役", "已装机", "待装机", "已退役", "备用"];
  var STATUS_STATES = ["在役", "已装机", "待装机", "已退役", "备用"];

  function statusTone(st) {
    if (st === "使用中" || st === "在役" || st === "已装机") return "pt ok";
    if (st === "待装机") return "pt warn";
    return "pt mut";
  }

  function viewStatus() {
    var head = '<h1>装机进度</h1><div class="grow"></div>' +
      '<div class="pill ghost" data-act="statcopy">⧉　复制摘要</div>' +
      '<div class="pill ghost" data-act="statexport">↓　导出 CSV</div>' +
      '<div class="pill" data-act="detect">↻　重新检测</div>';
    mount(head, '<div class="card"><div class="skel"></div></div>');
    api("/api/status").then(function (d) {
      S.statusData = d;
      var parts = d.parts || [];
      var stats = d.stats || {};
      var counts = d.counts || {};
      var flt = S.status.filter || "全部";
      var kw = String(S.status.q || "").trim().toLowerCase();
      var filtered = parts.filter(function (p) {
        if (flt !== "全部" && p.status !== flt) return false;
        if (kw) {
          var hay = ((p.part || "") + " " + (p.model || "") + " " + (p.status || "")).toLowerCase();
          if (hay.indexOf(kw) < 0) return false;
        }
        return true;
      });
      var chipDefs = [{ k: "全部", n: parts.length }];
      STATUS_ORDER.forEach(function (k) {
        if (counts[k]) chipDefs.push({ k: k, n: counts[k] });
      });
      var chips = chipDefs.map(function (c) {
        return '<div class="chip' + (flt === c.k ? " on" : "") + '" data-statfilter="' + esc(c.k) + '">' +
          esc(c.k) + ' <b class="chipn">' + c.n + "</b></div>";
      }).join("");
      var rows = filtered.map(function (p) {
        var op = p.editable
          ? '<div class="pill sm acc" data-statidx="' + esc(p.idx) + '" data-statpart="' + esc(p.part) +
            '" data-statmodel="' + esc(p.model) + '">改状态</div>'
          : '<span class="pt mut">检测项</span>';
        return '<tr><td class="model">' + esc(p.part) + '</td>' +
          '<td class="wrap">' + esc(p.model || "—") + "</td>" +
          '<td class="c"><span class="' + statusTone(p.status) + '">' + esc(p.status || "—") + "</span></td>" +
          '<td class="c">' + op + "</td></tr>";
      }).join("");
      var resale = (d.resale || []).map(function (r) {
        var model = r[1] ? '<div class="sub2">' + esc(r[1]) + "</div>" : "";
        return '<tr><td class="model">' + esc(r[0] || "—") + model + "</td>" +
          '<td class="num" style="white-space:nowrap">' + esc(r[2] || "—") + "</td>" +
          '<td style="color:var(--text2)">' + esc(r[3] || "") + "</td></tr>";
      }).join("");
      var target = (d.target || []).map(function (t) {
        return '<tr><td class="model">' + esc(t.part || "—") + "</td>" +
          '<td>' + esc(t.current || "—") + "</td>" +
          '<td class="model" style="color:var(--accent)">' + esc(t.goal || "—") + "</td></tr>";
      }).join("");
      var totalTxt = stats.total || 0;
      var inUse = stats.in_use || 0;
      var pending = stats.pending || 0;
      var resaleLow = stats.resale_low, resaleHigh = stats.resale_high;
      var resaleTxt = (resaleLow == null || resaleHigh == null)
        ? "暂无样本" : money(resaleLow) + " - " + money(resaleHigh);
      var hero =
        '<div class="statrow">' +
          '<div class="statbox"><div class="lb">部件总数</div><div class="vl">' + totalTxt +
            '<span>项</span></div><div class="sub2">可改 ' + (stats.editable || 0) + ' · 只读 ' + (stats.readonly || 0) + "</div></div>" +
          '<div class="statbox ok"><div class="lb">在用 / 已装机</div><div class="vl">' + inUse +
            '<span>项</span></div><div class="sub2">来自真实检测与外设</div></div>' +
          '<div class="statbox warn"><div class="lb">待装机</div><div class="vl">' + pending +
            '<span>项</span></div><div class="sub2">待装 / 待换目标 ' + (stats.target_count || 0) + " 项</div></div>" +
          '<div class="statbox acc"><div class="lb">二手残值估算</div><div class="vl money">' + esc(resaleTxt) +
            '</div><div class="sub2">按行情实测价折算 · 仅供参考</div></div>' +
        "</div>";
      var listBody = rows
        ? '<div class="scroll" style="max-height:calc(100vh - 390px)"><table class="tight"><thead><tr>' +
          '<th>部件</th><th>型号</th><th class="c">状态</th><th class="c">操作</th></tr></thead><tbody>' +
          rows + "</tbody></table></div>"
        : '<div class="empty">' + esc(d.error || (parts.length ? "当前筛选没有匹配项" : "无数据，点右上角「重新检测」")) + "</div>";
      var right =
        '<div style="display:grid;gap:var(--gap);align-content:start">' +
        card("待装 / 待换目标",
          target ? '<div class="scroll" style="max-height:260px"><table class="tight"><thead><tr><th>部件</th><th>当前</th><th>目标</th></tr></thead><tbody>' +
            target + "</tbody></table></div>" : '<div class="empty">暂无待装或待换目标</div>', "", (d.target || []).length + " 项") +
        card("二手残值参考",
          resale ? '<div class="scroll" style="max-height:calc(100vh - 640px);min-height:140px"><table class="tight"><thead><tr><th>部件 / 型号</th><th class="r">估价</th><th>说明</th></tr></thead><tbody>' +
            resale + "</tbody></table></div>" : '<div class="empty">按当前行情没有可折算的残值样本</div>',
          "", (d.resale || []).length + " 项") +
        "</div>";
      mount(withTags(head, [
          '<span class="tag mut">检测于 ' + esc(d.detected_at || "—") + "</span>",
          '<span class="tag ok">可改 ' + (stats.editable || 0) + " · 只读 " + (stats.readonly || 0) + "</span>"
        ]),
        '<div style="display:grid;gap:var(--gap)">' +
          hero +
          '<div class="grid g2e">' +
            '<div style="display:grid;gap:var(--gap);align-content:start">' +
              card("在役与备用清单",
                '<div class="statfilters"><div class="chips">' + chips + '</div>' +
                  '<div class="stsearch"><input type="search" id="stq" placeholder="筛选部件或型号…" value="' + esc(S.status.q) + '">' +
                  '<div class="pill sm" data-act="stsearch">筛选</div></div></div>' +
                listBody, "", "显示 " + filtered.length + " / " + parts.length + " 项") +
            "</div>" + right +
          "</div>" +
        "</div>");
      var inp = document.getElementById("stq");
      if (inp) {
        inp.addEventListener("keydown", function (ev) {
          if (ev.key === "Enter") { S.status.q = inp.value.trim(); render(); }
        });
      }
    }).catch(function (e) {
      mount(head, card("装机进度", '<div class="empty">读取失败：' + esc(e.message) + "</div>"));
    });
  }

  function copyText(text, okMsg) {
    var t = String(text || "");
    if (!t) return toast("没有可复制的内容", "err");
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(t).then(function () { toast(okMsg || "已复制到剪贴板"); })
        .catch(function () { fallbackCopy(t, okMsg); });
    } else {
      fallbackCopy(t, okMsg);
    }
  }

  function fallbackCopy(t, okMsg) {
    try {
      var ta = document.createElement("textarea");
      ta.value = t;
      ta.style.position = "fixed";
      ta.style.left = "-9999px";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
      toast(okMsg || "已复制到剪贴板");
    } catch (e) {
      toast("复制失败：" + e.message, "err");
    }
  }

  function doStatusCopy() {
    var d = S.statusData || {};
    copyText(d.summary || "", "装机进度摘要已复制");
  }

  function doStatusExport() {
    api("/api/status_export").then(function (d) {
      if (!d.ok) return toast(d.error || "导出失败", "err");
      var blob = new Blob(["\ufeff" + (d.csv || "")], { type: "text/csv;charset=utf-8" });
      var url = URL.createObjectURL(blob);
      var a = document.createElement("a");
      a.href = url;
      a.download = d.filename || "电脑智评-装机进度.csv";
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      setTimeout(function () { URL.revokeObjectURL(url); }, 1200);
      toast("已导出装机进度 CSV（" + (d.rows || 0) + " 条部件）");
    }).catch(function (e) {
      toast("导出失败：" + e.message, "err");
    });
  }

  function openStatusModal(idx, part, model) {
    var btns = STATUS_STATES.map(function (s) {
      return '<div class="pill sm" data-statstate="' + esc(s) + '" data-statidx="' + esc(idx) + '">' + esc(s) + "</div>";
    }).join("");
    openModal(modalHead("修改装机状态", esc((part || "") + (model ? " · " + model : ""))) +
      '<div class="note" style="margin:4px 0 14px">选择后会写回本机外设文件；CPU / 显卡 / 主板 / 内存 / 硬盘等系统检测项状态只读。</div>' +
      '<div class="statemenu">' + btns + "</div>" +
      '<div class="mfoot"><div class="pill sm" data-mclose="1">取消</div></div>');
  }

  function doStatusSet(idx, state) {
    api("/api/action/status_set", { i: Number(idx), state: state }).then(function (d) {
      if (!d.ok) return toast(d.error || "修改失败", "err");
      closeModal();
      toast(d.msg || ("已改为「" + state + "」"));
      render();
    }).catch(function (e) {
      toast("修改失败：" + e.message, "err");
    });
  }

  /* ---------------- 视图：硬件数据库 ---------------- */
  function dbSrcLabel(src) {
    if (src === "tier") return "天梯目录";
    if (src === "extra") return "热门目录";
    return "规格库";
  }

  function viewDb() {
    var head = '<h1>硬件数据库</h1><div class="grow"></div>' +
      '<input type="search" id="dbq" placeholder="搜索型号 / 厂商…" value="' + esc(S.db.q) + '">' +
      '<div class="pill" data-act="dbsearch">搜索</div>';
    mount(head, '<div class="card"><div class="skel"></div></div>');
    var lim = Math.max(60, Number(S.db.limit) || 200);
    var q = "/api/db?cat=" + encodeURIComponent(S.db.cat) + "&q=" + encodeURIComponent(S.db.q) +
      "&limit=" + lim + "&offset=0";
    api(q).then(function (d) {
      var catLabel = {};
      (d.cats || []).forEach(function (c) { catLabel[c.key] = c.label; });
      var chips = (d.cats || []).map(function (c) {
        return '<div class="chip' + ((S.db.cat || "") === c.key ? " on" : "") + '" data-dbcat="' + esc(c.key) + '">' +
          esc(c.label) + ' <b class="chipn">' + (c.count == null ? "" : c.count) + "</b></div>";
      }).join("");
      var rows = (d.rows || []).map(function (r) {
        var spec = [r.series, r.gen, r.release].filter(Boolean).join(" · ") ||
          (r.spec || "—");
        var src = dbSrcLabel(r.src);
        var stTone = (r.status === "ok" || r.status === "complete" || r.src === "tier" || r.src === "extra") ? "ok" : "warn";
        return '<tr data-dbid="' + esc(r.id) + '">' +
          '<td class="model">' + esc(r.model) + "</td>" +
          '<td>' + esc(r.vendor || "—") + "</td>" +
          '<td style="color:var(--text2)">' + esc(catLabel[r.cat] || r.cat || "—") + "</td>" +
          '<td style="color:var(--text2)" class="wrap">' + esc(spec) + "</td>" +
          '<td class="r num">' + (r.rank == null ? "—" : "第 " + r.rank) + "</td>" +
          '<td class="c"><span class="pt ' + stTone + '">' + esc(src) + "</span></td>" +
          '<td class="c"><span class="pt mut">详情</span></td></tr>';
      }).join("");
      var shown = Number(d.shown || (d.rows || []).length);
      var total = Number(d.total || 0);
      var more = "";
      if (shown < total) {
        var left = total - shown;
        var next = Math.min(200, left);
        more = '<div class="loadmore">' +
          '<div class="pill sm acc" data-dbmore="' + next + '">加载更多 ' + next + ' 条</div>' +
          '<div class="pill sm" data-dball="1">显示全部</div>' +
          '<span class="note">已显示 ' + shown + " / " + total + " 条</span></div>";
      }
      var st = d.status || {};
      mount(withTags(head, [
          '<span class="tag' + (st.ok ? " ok" : " warn") + '">' + esc(st.message || "") + "</span>",
          '<span class="tag mut">共 ' + total + " 条 · 规格库 " + (st.records || 0) + " 条 · 成绩 " + (st.benchmark_results || 0) + " 条</span>"
        ]),
        '<div style="display:grid;gap:var(--gap)">' +
        card("分类", '<div class="chips">' + chips + "</div>", "", "括号内为收录数量") +
        card("硬件记录",
          (rows ? '<div class="scroll" style="max-height:calc(100vh - 340px)"><table class="tight rowclick"><thead><tr>' +
            '<th>型号</th><th>厂商</th><th>分类</th><th>规格 / 世代 / 参考价</th><th class="r">名次</th><th class="c">来源</th><th class="c">操作</th>' +
            "</tr></thead><tbody>" + rows + "</tbody></table></div>" : '<div class="empty">没有匹配记录</div>') +
          more,
          '', "显示 " + shown + " / " + total + " 条 · 点行看详情") +
        "</div>");
      var inp = document.getElementById("dbq");
      if (inp) {
        inp.addEventListener("keydown", function (ev) {
          if (ev.key === "Enter") { S.db.q = inp.value.trim(); S.db.limit = 200; render(); }
        });
      }
    }).catch(function (e) {
      mount(head, card("数据库", '<div class="empty">读取失败：' + esc(e.message) + "</div>"));
    });
  }

  function showItem(id) {
    openModal(modalHead("硬件详情", "读取中…"));
    api("/api/db_item?id=" + encodeURIComponent(id)).then(function (d) {
      if (!d.ok) { openModal(modalHead("硬件详情", "") + '<div class="empty">' + esc(d.error || "读取失败") + "</div>"); return; }
      var raw = d.lines;
      var lines = Array.isArray(raw) ? raw.join("\n") :
        (typeof raw === "string" ? raw : (raw == null ? "" : String(raw)));
      openModal(modalHead(d.title || "硬件详情",
          esc([d.kind, d.vendor, d.cat].filter(Boolean).join(" · "))) +
        "<pre>" + esc(lines) + "</pre>" +
        '<div class="mfoot"><div class="pill sm" data-mclose="1">关闭</div></div>');
    }).catch(function (e) {
      openModal(modalHead("硬件详情", "") + '<div class="empty">读取失败：' + esc(e.message) + "</div>");
    });
  }

  /* ---------------- 视图：硬件天梯 ---------------- */
  function viewTier() {
    var head = '<h1>硬件天梯</h1><div class="grow"></div>' +
      '<input type="search" id="tq" placeholder="搜索型号…" value="' + esc(S.tier.q) + '">' +
      '<div class="pill" data-act="tiersearch">搜索</div>';
    mount(head, '<div class="card"><div class="skel"></div></div>');
    var q = "/api/tier?cat=" + encodeURIComponent(S.tier.cat) +
      "&q=" + encodeURIComponent(S.tier.q) + "&vendor=" + encodeURIComponent(S.tier.vendor) + "&limit=1200";
    api(q).then(function (d) {
      var chips = (d.cats || []).map(function (c) {
        return '<div class="chip' + (S.tier.cat === c.key ? " on" : "") + '" data-tiercat="' + esc(c.key) + '">' +
          esc(c.label) + " " + c.count + "</div>";
      }).join("");
      var fields = (d.fields || []).filter(function (f) { return f.key !== "rank" && f.key !== "name"; });
      var nameField = (d.fields || []).filter(function (f) { return f.key === "name"; })[0] || { w: 240 };
      var cols = [{ t: "名次", c: true, w: 56 }, { t: "型号", w: nameField.w || 240 }]
        .concat(fields.map(function (f) { return { t: f.label, a: f.a, w: f.w || 80 }; }));
      var rows = (d.rows || []).map(function (r) {
        var cells = ['<span class="mono">' + esc(r.rank == null ? "—" : r.rank) + "</span>",
                     esc(r.name)];
        fields.forEach(function (f) {
          var v = r[f.key];
          if (v == null || v === "") v = "—";
          if (typeof v === "number" && v >= 10000) v = v.toLocaleString("en-US");
          cells.push('<span class="mono">' + esc(v) + "</span>");
        });
        return { attr: 'data-dbid="' + esc("tier|" + S.tier.cat + "|" + r.name) + '"', cells: cells };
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
          table(cols, rows, "没有匹配型号", "tight rowclick", "calc(100vh - 340px)"),
          "", rows.length + " / " + (d.total || 0) + " 款 · 点行看详情") +
        card("口径", '<p class="note">' +
          "分值为同项目内相对定位，不等于本机实测跑分；榜单为离线数据快照。点任意一行可看该型号的完整参数、价格快照与基准成绩。</p>", "", "") +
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
      function sideCard(title, s, ana) {
        if (!s) return card(title, '<div class="empty">该部件暂无基准数据</div>');
        // 有型号但本机没有对应公开成绩时，不摆一个空的「—」卡片，直接说清楚原因
        if (s.my == null) {
          var t = s.tier;
          var tierBlock = t && t.score != null ? (
            '<div style="display:flex;align-items:baseline;gap:10px;margin-bottom:12px">' +
              '<div class="big" style="font-size:30px">' + num(t.score) + "</div>" +
              '<span class="eyebrow">' + esc(t.label || "公开榜单分") + "</span></div>" +
            '<div class="chips" style="margin-bottom:12px">' +
              '<span class="tag">公开榜单第 ' + esc(t.rank == null ? "—" : t.rank) + " / " + esc(t.total || "—") + " 名</span>" +
              '<span class="tag mut">同款 ' + esc(t.name || s.model || "") + "</span>" +
              (t.updated ? '<span class="tag mut">榜单更新 ' + esc(t.updated) + "</span>" : "") +
            "</div>" +
            '<div class="nextbox"><div class="nl">这是公开榜单数据，不是本机实测</div><p>' +
            "本机没有这一项的实测成绩，这里显示的是同型号在硬件天梯里的公开聚合成绩（同项目内可横向比较）。" +
            "想得到本机真实跑分，请用对应基准软件实测后再看排名。</p></div>"
          ) : "";
          if (tierBlock) {
            return card(title + (s.model ? '　<span style="color:var(--text2);font-weight:400;font-size:11.5px">' + esc(s.model) + "</span>" : ""),
              tierBlock, "", "公开榜单");
          }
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
          "</div>" + fams +
          (ana ? '<div class="nextbox"><div class="nl">本机定位</div><p>' + esc(ana) + "</p></div>" : ""), "", "");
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
      var ana = d.analysis || {};
      var stds = (d.standards || []).map(function (s) {
        return '<div class="item"><div class="t"><b>' + esc(s.k) + "</b> · " + esc(s.t) +
          "<br>" + esc(s.d) + "</div></div>";
      }).join("");
      mount(withTags(head, [
          '<span class="tag' + (comp.ok === comp.total ? " ok" : "") + '">数据完整度 ' + esc(comp.label || "—") + "</span>",
          '<span class="tag mut">' + esc(d.resolution || "") + " · " + esc(d.usage || "") + "</span>",
          '<span class="tag mut">基准数据 ' + esc((d.dates || {}).at || "—") + "</span>"
        ]),
        '<div style="display:grid;gap:var(--gap)">' +
        '<div class="grid g2">' + sideCard("处理器", d.cpu, ana.cpu) + sideCard("显卡", d.gpu, ana.gpu) + "</div>" +
        '<div class="grid g2">' +
          card("数据支持的限制", bots ? bots : '<div class="empty">没有数据支持的限制</div>', "", (d.bottlenecks || []).length + " 条") +
          card("使用场景适配", scens ? '<div style="display:grid;gap:10px">' + scens + "</div>" : '<div class="empty">无</div>', "", (d.scenarios || []).length + " 项") +
        "</div>" +
        card("评测项目与标准", stds ? '<div style="display:grid;gap:2px">' + stds + "</div>" : '<div class="empty">无</div>',
          "", "口径固定 · 不混算") +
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
    setTimeout(fitZoom, 80);
  }
  window.addEventListener("resize", function () { setTimeout(fitZoom, 60); });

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
      /* 失败也要刷新界面，让错误原因如实显示在页面上 */
      api("/api/bootstrap").then(function (b) { S.boot = b; render(); }).catch(function () {});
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
      var i = r.info || {};
      if (!r.ok) {
        var msg = String(r.error || r.message || "检查更新失败");
        if (/403|rate|限流|请求过于频繁|Forbidden/i.test(msg)) {
          openTokenDialog(msg);
          return;
        }
        toast("检查更新失败：" + msg, "err");
        return;
      }
      if (!i.newer) { toast("已是最新 " + (i.current || i.latest || "")); return; }
      var latest = i.latest || "";
      if (!window.confirm("发现新版本 " + latest + "（当前 " + (i.current || "") + "）。\n" +
        "现在下载并热更新吗？更新完成后关掉本窗口重新打开即可生效。")) return;
      api("/api/action/update", { mode: "apply" }).then(function (res) {
        if (!res.ok) { toast(res.error || "更新失败", "err"); return; }
        busy(true); progress(true, 0.05);
        return poll(res.job, function (j) {
          if (j.total) progress(true, Math.max(0.05, Math.min(0.95, j.done / j.total)));
          if (j.msg) toast(j.msg);
        }).then(function (j) {
          progress(false); busy(false);
          if (j.state === "error") { toast("更新失败：" + (j.error || ""), "err"); return; }
          openModal(modalHead("更新完成", "") +
            "<pre>" + esc((j.result && j.result.message) || j.msg || "已更新") + "</pre>" +
            '<div class="mfoot"><div class="pill sm" data-mclose="1">知道了</div></div>');
        });
      });
    }).catch(function (e) { toast("检查更新失败：" + e.message, "err"); });
  }

  function openHelp() {
    api("/api/settings").then(function (s) {
      var tk = s && s.has_token
        ? '<span class="tag ok">已配置 GitHub 令牌</span>'
        : '<span class="tag warn">未配置令牌 · 匿名访问每小时只有 60 次，容易被限流</span>';
      openModal(modalHead("帮助与设置", "快捷键 · 口径 · 本机设置") +
        '<div class="item"><div class="t"><b>快捷键</b><br>' +
          "F5 刷新行情 · Ctrl+R 生成报告 · Ctrl+U 检查更新 · Ctrl+1~8 切换页面 · Esc 关浮层<br>" +
          "窗口右上角两颗圆钮分别是最小化、最大化（再点一次还原），也可以直接拖窗口边缘缩放。</div></div>" +
        '<div class="item"><div class="t"><b>数据口径</b><br>' +
          "行情按「电商在售挂价 → ZOL 参考报价 → 内置基线」取，缺价不硬刷；表里的数是参考量级，下单前以电商页面为准。" +
          "天梯分数是同项目内相对定位，不是本机实测跑分。</div></div>" +
        '<div class="item"><div class="t"><b>GitHub 令牌</b><br>' + tk +
          '<br><span style="color:var(--text2)">只用于检查更新与读取发行版信息，保存在本机用户目录，不会上传。</span></div></div>' +
        '<div class="mfoot"><div class="pill sm" data-act="showtoken">设置 / 更换令牌</div>' +
        '<div class="pill sm" data-mclose="1">关闭</div></div>');
    }).catch(function () {
      openModal(modalHead("帮助", "") + '<div class="empty">读取设置失败，请稍后再试</div>');
    });
  }

  function openTokenDialog(errText) {
    api("/api/settings").then(function (s) {
      openModal(modalHead("GitHub 访问受限", esc(String(errText || "").slice(0, 160))) +
        '<p class="note">匿名访问 GitHub 接口每小时只有 60 次，很容易被限流。填一个只读令牌就能恢复正常（每小时 5000 次）。</p>' +
        '<div class="formgrid" style="margin-top:12px">' +
          '<div class="field s6"><span>GitHub 令牌（只会存在本机）</span>' +
            '<input id="tk-input" type="password" placeholder="ghp_… 或 github_pat_…" autocomplete="off"></div>' +
        "</div>" +
        '<p class="hint" style="margin-top:10px">获取方式：登录 GitHub → Settings → Developer settings → ' +
        'Personal access tokens → Tokens (classic) → Generate new token，<b>不用勾选任何权限</b>，' +
        '生成后复制粘贴到这里即可。' + (s.has_token ? "<br>本机已有一个令牌：" + esc(s.token_masked || "") + "，可以留空直接测试。" : "") +
        "</p>" +
        '<div class="mfoot">' +
          (s.has_token ? '<div class="pill sm" data-act="tokenclear">清除已存令牌</div>' : "") +
          '<div class="pill sm" data-mclose="1">取消</div>' +
          '<div class="pill sm acc" data-act="tokensave">保存并重试</div>' +
        "</div>");
    }).catch(function () {
      openModal(modalHead("GitHub 访问受限", "") +
        '<p class="note">' + esc(String(errText || "").slice(0, 160)) + "</p>" +
        '<div class="mfoot"><div class="pill sm" data-mclose="1">关闭</div></div>');
    });
  }

  function saveToken(clear) {
    var el = document.getElementById("tk-input");
    var tok = clear ? "__clear__" : (el ? el.value.trim() : "");
    if (!clear && !tok) { toast("先粘贴令牌，或点取消", "err"); return; }
    api("/api/action/settings", { github_token: tok }).then(function (r) {
      if (!r.ok) { toast(r.error || "保存失败", "err"); return; }
      closeModal();
      toast(clear ? "已清除本机令牌" : "令牌已保存到本机，重新检查更新…");
      setTimeout(doUpdate, 400);
    }).catch(function (e) { toast("保存失败：" + e.message, "err"); });
  }

  function doWindow(op) {
    api("/api/action/window", { op: op }).then(function (r) {
      if (!r.ok) toast(r.error || "窗口操作不可用", "err");
    }).catch(function (e) { toast("窗口操作失败：" + e.message, "err"); });
  }

  function doDetect() { runJob("/api/action/detect", "检测本机配置"); }
  function doRefresh() { runJob("/api/action/refresh", "刷新实时行情"); }

  /* 缓存过期或上次检测失败时，进程序列自动在后台重测一次，不阻塞界面 */
  function autoRedetect() {
    toast("正在后台重新检测本机配置…");
    api("/api/action/detect", {}).then(function (r) {
      return poll(r.job, function () {});
    }).catch(function (e) {
      toast("自动重测失败：" + e.message, "err");
    }).then(function () {
      return api("/api/bootstrap");
    }).then(function (b) {
      if (b) { S.boot = b; render(); if (b.source === "detect") toast("已更新为本次实测结果"); maybeAutoEnrich(b); }
    }).catch(function () {});
  }

  /* 启动后有未评级的手动外设时，后台自动联网补全一次（每个会话一次） */
  function maybeAutoEnrich(b) {
    if (!b || !b.unrated_periphs) return;
    var sig = "u" + b.unrated_periphs;
    try {
      if (sessionStorage.getItem("pcinsight.autospec_boot") === sig) return;
      sessionStorage.setItem("pcinsight.autospec_boot", sig);
    } catch (e) { return; }
    setTimeout(function () { doEnrichAll(true); }, 600);
  }

  /* ---------------- 事件 ---------------- */
  document.addEventListener("click", function (ev) {
    var t = ev.target;
    var el = t.closest ? t.closest("[data-view],[data-act],[data-shop],[data-cat],[data-dbcat],[data-dbmore],[data-dball],[data-tiercat],[data-budget],[data-usage],[data-dbid],[data-statfilter],[data-statidx],[data-statstate],[data-delprice],[data-delperiph],[data-lookup],[data-lookupapply],[data-lookupretry],[data-mclose]") : null;
    if (!el) return;
    if (el.hasAttribute("data-mclose")) { ev.preventDefault(); return closeModal(); }
    if (el.dataset.view) return go(el.dataset.view);
    if (el.hasAttribute("data-shop")) return doShop(el.dataset.shop);
    if (el.hasAttribute("data-delprice")) { ev.stopPropagation(); return doPriceDel(el.dataset.delprice); }
    if (el.hasAttribute("data-delperiph")) { ev.stopPropagation(); return doPeriphDel(el.dataset.delperiph); }
    if (el.hasAttribute("data-lookup")) { ev.stopPropagation(); return doPeriphLookup(el.dataset.lookup, false); }
    if (el.hasAttribute("data-lookupretry")) { ev.stopPropagation(); return doPeriphLookup(el.dataset.lookupretry, true); }
    if (el.hasAttribute("data-lookupapply")) { ev.stopPropagation(); return doPeriphApply(el.dataset.lookupapply, el.dataset.spec); }
    if (el.hasAttribute("data-dbid")) return showItem(el.dataset.dbid);
    if (el.hasAttribute("data-statfilter")) { S.status.filter = el.dataset.statfilter; return render(); }
    if (el.hasAttribute("data-statstate")) { ev.stopPropagation(); return doStatusSet(el.dataset.statidx, el.dataset.statstate); }
    if (el.hasAttribute("data-statidx")) {
      ev.stopPropagation();
      return openStatusModal(el.dataset.statidx, el.dataset.statpart || "", el.dataset.statmodel || "");
    }
    if (el.hasAttribute("data-dbmore")) { S.db.limit = (Number(S.db.limit) || 200) + (Number(el.dataset.dbmore) || 200); return render(); }
    if (el.hasAttribute("data-dball")) { S.db.limit = 3000; return render(); }
    if (el.dataset.cat) { S.priceCat = el.dataset.cat; return viewPrices(); }
    if (el.hasAttribute("data-dbcat")) { S.db.cat = el.dataset.dbcat; S.db.limit = 200; return render(); }
    if (el.hasAttribute("data-tiercat")) { S.tier.cat = el.dataset.tiercat; S.tier.vendor = ""; return render(); }
    if (el.hasAttribute("data-budget")) { S.plan.budget = el.dataset.budget; return viewPlan(); }
    if (el.hasAttribute("data-usage")) { S.plan.usage = el.dataset.usage; return viewPlan(); }
    var act = el.dataset.act;
    if (act === "detect") return doDetect();
    if (act === "refresh") return doRefresh();
    if (act === "report") return doReport();
    if (act === "priceadd") return doPriceAdd();
    if (act === "priceform") {
      var n = document.getElementById("pp-name");
      if (n) { n.focus(); n.scrollIntoView({ block: "center" }); }
      return;
    }
    if (act === "periphadd") return doPeriphAdd();
    if (act === "enrichall") return doEnrichAll();
    if (act === "openperiphs") { closeModal(); return go("periphs"); }
    if (act === "tokensave") return saveToken(false);
    if (act === "showtoken") return openTokenDialog("在 GitHub 设置页生成一个只读令牌（repo 只读权限即可）");
    if (act === "tokenclear") return saveToken(true);
    if (act === "dbsearch") { var q1 = document.getElementById("dbq"); S.db.q = q1 ? q1.value.trim() : ""; S.db.limit = 200; return render(); }
    if (act === "stsearch") { var sq = document.getElementById("stq"); S.status.q = sq ? sq.value.trim() : ""; return render(); }
    if (act === "statcopy") return doStatusCopy();
    if (act === "statexport") return doStatusExport();
    if (act === "tiersearch") { var q2 = document.getElementById("tq"); S.tier.q = q2 ? q2.value.trim() : ""; return render(); }
  });

  document.addEventListener("click", function (ev) {
    if (ev.target === MODAL) closeModal();
  });

  document.addEventListener("keydown", function (ev) {
    var ctrl = ev.ctrlKey || ev.metaKey;
    if (ev.key === "Escape") { closeModal(); return; }
    if (ev.key === "F5") { ev.preventDefault(); return doRefresh(); }
    if (ev.key === "F1") { ev.preventDefault(); return openHelp(); }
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
    var mn = document.getElementById("btnMin");
    if (mn) mn.addEventListener("click", function () { doWindow("min"); });
    var mx = document.getElementById("btnMax");
    if (mx) mx.addEventListener("click", function () { doWindow("toggle"); });
    /* 双击顶栏空白处 = 最大化/还原；点在按钮或药丸上时不触发 */
    var hdr = document.querySelector("header.hdr");
    if (hdr) hdr.addEventListener("dblclick", function (ev) {
      var t = ev.target;
      if (t.closest && t.closest(".pill,.wbtn,input,select")) return;
      doWindow("toggle");
    });
    /* 窗口被最大化后，提示图标跟着换一下，免得用户不知道现在能不能还原 */
    if (S.boot && S.boot.window && S.boot.window.supported === false) {
      if (mx) mx.style.display = "none";
      if (mn) mn.style.display = "none";
    }
  }

  /* ---------------- 启动 ---------------- */
  function fitWindowOnce() {
    try {
      if (sessionStorage.getItem("pcinsight.fit")) return;
      var boot = S.boot || {};
      if (!(boot.window && boot.window.desktop_shell)) return;
      sessionStorage.setItem("pcinsight.fit", "1");
      var dpr = window.devicePixelRatio || 1;
      fetch("/api/action/window?t=" + encodeURIComponent(S.token), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ op: "fitcss", dpr: dpr })
      }).catch(function () {});
    } catch (e) {}
  }


  /* 窗口比设计宽度窄时（高 DPI 屏常见），整体缩放一档，保证右侧按钮和表格不被裁掉 */
  function fitZoom() {
    var hero = document.querySelector(".hero");
    if (hero) hero.style.setProperty("grid-template-columns", "repeat(5,minmax(0,1fr))", "important");
    var hs = document.querySelectorAll(".hstat");
    for (var k = 0; k < hs.length; k++) hs[k].style.setProperty("min-width", "0", "important");
    var app = document.getElementById("app");
    if (!app) return;
    app.style.zoom = "";
    var base = app.getBoundingClientRect().left;
    var need = 0;
    var kids = app.querySelectorAll("header, .rail, main, footer");
    for (var i = 0; i < kids.length; i++) {
      var rr = kids[i].getBoundingClientRect();
      var inner = rr.right;
      var sc = kids[i].scrollWidth || 0;
      if (sc > rr.width) inner = rr.left + sc;      /* 内容横向溢出的部分也算进来 */
      if (inner - base > need) need = inner - base;
    }
    var avail = window.innerWidth || 0;
    if (!need || !avail) return;
    /* #app 自带宽高 14px 的内边距，留一点余量再判断 */
    var room = avail - 4;
    if (need > room + 2) {
      var z = Math.max(0.7, Math.min(1, room / need));
      app.style.zoom = z.toFixed(3);
    }
  }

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
      fitWindowOnce();
      var brand = document.getElementById("brand");
      if (brand && b.name) brand.textContent = b.name + "　PCInsight";
      var tg = document.getElementById("tagline");
      if (tg) tg.textContent = (b.version || "") + " · " + (b.tagline || "");
      var lt = document.getElementById("livetext");
      if (lt) lt.textContent = "行情状态：已就绪 · " + ((b.price_meta || {}).items || 0) + " 项";
      setOffline(false);
      render();
      if (b.stale || b.source === "failed") autoRedetect();
      maybeAutoEnrich(b);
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
