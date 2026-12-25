# -*- coding: utf-8 -*-
"""
电脑智评 PCInsight - 单文件 exe 应用
功能:
  1. 一键检测本机硬件配置 (内置检测脚本, EncodedCommand 规避中文路径编码问题)
  2. 启动/手动「实时刷新行情」: 自动抓取 ZOL 中关村在线各平台商家报价, 失败回退内置行情
  3. 生成「评测 + 升级方案 + 实时行情 + 平台/店铺出处 + 比价链接」HTML 报告
  4. 自动打开浏览器查看报告
设计: 代码与行情数据全部内置打包; 实时行情缓存写系统临时目录, 桌面/程序目录零文件。
"""
import os, sys, json, base64, socket, subprocess, tempfile, threading, queue, webbrowser, traceback, time, re, shutil
from datetime import datetime

# 统一日志 + 数据契约（scripts/core）
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from core.contract import get_logger, log_exception
except Exception:  # 打包异常时也不阻断启动
    import logging
    def get_logger():
        return logging.getLogger("pc_config_helper")
    def log_exception(msg):
        pass
LOG = get_logger()

# ================= 未捕获异常的统一出口 =================
# 打包是 --windowed（无控制台），Tk 回调里的异常默认既不上屏也不进日志，
# 用户只看到「点了没反应」。这里把界面回调 / 主线程 / 子线程三个入口
# 统一收口到 app.log，并且任何一步失败都不许再抛（否则会二次崩溃）。
_EXC_RECENT = {}          # (类型, 摘要) -> [上次记录时间, 被抑制次数]
_EXC_LOCK = threading.Lock()
_EXC_DEDUP_SEC = 3.0      # 同一条异常 3 秒内重复出现只记一次，避免日志被刷爆


def _exc_key(exc_type, exc_value):
    name = getattr(exc_type, "__name__", None) or str(exc_type)
    return "%s|%s" % (name, " ".join(str(exc_value).split())[:160])


def log_uncaught(where, exc_type, exc_value, exc_tb):
    """把未捕获异常写进 app.log；返回是否真的写了日志。

    只记异常类型、消息与堆栈——不写配置内容，避免把用户硬件信息顺带落盘。
    同一异常短时间重复只记一次，并注明被抑制的次数。
    """
    try:
        key = _exc_key(exc_type, exc_value)
    except Exception:
        key = ""
    suppressed = 0
    try:
        now = time.time()
        with _EXC_LOCK:
            hit = _EXC_RECENT.get(key)
            if hit and now - hit[0] < _EXC_DEDUP_SEC:
                hit[1] += 1
                return False
            suppressed = hit[1] if hit else 0
            _EXC_RECENT[key] = [now, 0]
    except Exception:
        pass
    try:
        tb_text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
    except Exception:
        tb_text = "%s: %s" % (_exc_key(exc_type, exc_value), exc_value)
    extra = "（同类异常此前重复 %d 次）" % suppressed if suppressed else ""
    try:
        LOG.error("未捕获异常[%s]: %s%s\n%s", where,
                  getattr(exc_type, "__name__", exc_type), extra, tb_text)
        return True
    except Exception:
        return False


def handle_ui_exception(app, exc_type, exc_value, exc_tb):
    """Tk 回调异常处理：记日志 + 一条轻提示。

    不重新抛出：Tk 的钩子若抛异常会再次进入同一路径，形成递归。
    """
    try:
        if isinstance(exc_type, type) and issubclass(exc_type, KeyboardInterrupt):
            return
    except Exception:
        pass
    log_uncaught("界面回调", exc_type, exc_value, exc_tb)
    try:
        if app is None or getattr(app, "_closing", False):
            return
        text = "%s: %s" % (getattr(exc_type, "__name__", exc_type), exc_value)
        text = " ".join(str(text).split())
        app.toast("操作失败：" + (text[:60] + "…" if len(text) > 60 else text), "err", 5000)
    except Exception:
        pass


def _install_excepthooks():
    """主线程未捕获异常 + 子线程未捕获异常都进日志（界面回调走 Tk 自己的钩子，互不重叠）"""
    prev = sys.excepthook
    if getattr(prev, "_pcinsight_hook", False):
        return

    def _sys_hook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            return prev(exc_type, exc_value, exc_tb)
        log_uncaught("主线程", exc_type, exc_value, exc_tb)
        try:
            prev(exc_type, exc_value, exc_tb)
        except Exception:
            pass

    _sys_hook._pcinsight_hook = True
    sys.excepthook = _sys_hook

    prev_thread = getattr(threading, "excepthook", None)

    def _thread_hook(args):
        if args.exc_type is SystemExit:
            return
        log_uncaught("后台线程:%s" % getattr(args.thread, "name", "?"),
                     args.exc_type, args.exc_value, args.exc_traceback)
        if prev_thread is not None:
            try:
                prev_thread(args)       # 保留默认行为：开发时仍能在控制台看到
            except Exception:
                pass

    try:
        threading.excepthook = _thread_hook
    except Exception:
        pass

# 用户数据目录：外设编辑落这里，与内置默认库分离（程序目录仍零文件）
APP_DATA_DIR = os.path.join(os.environ.get("APPDATA") or tempfile.gettempdir(), "pc_config_helper")
USER_PERIPH_PATH = os.path.join(APP_DATA_DIR, "peripherals.json")
# 上一次检测结果的本地缓存：只用于启动时先把上次的数据显示出来，再后台刷新（换机/过期则不用）
LAST_RESULT_PATH = os.path.join(APP_DATA_DIR, "last_result.json")
PERIPH_DOC = None

# 天梯模块（六类榜单 / 联动对比 / 收藏 / 价格快照与提醒）
TIER_IMPORT_ERROR = ""
try:
    from tier.page import TierPage as _TierPage
except Exception as _tier_exc:  # 模块异常不阻断主程序，页面会如实提示
    _TierPage = None
    TIER_IMPORT_ERROR = "%s: %s" % (type(_tier_exc).__name__, _tier_exc)

# 在线更新：查本仓库最新 Release、校验后原地热覆盖 exe
UPDATE_IMPORT_ERROR = ""
try:
    import updater
except Exception as _upd_exc:  # 更新模块缺失只影响「检查更新」，不阻断主程序
    updater = None
    UPDATE_IMPORT_ERROR = "%s: %s" % (type(_upd_exc).__name__, _upd_exc)

# ================= 内置资源读取 =================
def resource_path(rel):
    """PyInstaller 打包后从 _MEIPASS 读取内置资源; 源码模式从项目目录读"""
    if getattr(sys, "frozen", False):
        base = sys._MEIPASS
    else:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel)

def _read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return default

def load_peripheral_doc():
    """内置默认库 + 用户覆盖层；返回外设列表。损坏的用户文件不会覆盖内置库。"""
    global PERIPH_DOC
    doc = _read_json(resource_path(os.path.join("data", "peripherals.json")), {}) or {}
    if not isinstance(doc, dict):
        doc = {}
    doc.setdefault("peripherals", [])
    user = _read_json(USER_PERIPH_PATH, None)
    if isinstance(user, dict) and isinstance(user.get("peripherals"), list):
        doc["peripherals"] = user["peripherals"]
        for k, v in user.items():
            if k != "peripherals":
                doc[k] = v
        doc["_user_override"] = True
    PERIPH_DOC = doc
    return doc["peripherals"]

def save_peripheral_doc(periphs):
    """把外设写入用户数据目录（原子替换）。失败抛异常，调用方必须如实提示。"""
    global PERIPH_DOC
    doc = dict(PERIPH_DOC or {})
    doc["peripherals"] = periphs
    meta = dict(doc.get("meta") or {})
    meta["updated"] = datetime.now().strftime("%Y-%m-%d")
    meta["user_edited"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    doc["meta"] = meta
    os.makedirs(APP_DATA_DIR, exist_ok=True)
    tmp = USER_PERIPH_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    os.replace(tmp, USER_PERIPH_PATH)
    PERIPH_DOC = doc
    return USER_PERIPH_PATH

def load_builtin_data():
    """读取内置行情库 + 外设库（外设已合并用户覆盖层）

    发行包里 prices.json 万一损坏或被截断，绝不能让程序起不来：
    退回空库 + 记下原因，界面显示「行情数据缺失」，其余功能照常。
    """
    path = resource_path(os.path.join("data", "prices.json"))
    prices = {"categories": [], "meta": {}}
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            doc = json.load(f)
        if not isinstance(doc, dict):
            raise ValueError("prices.json 顶层不是对象（实际是 %s）" % type(doc).__name__)
        if not isinstance(doc.get("categories"), list):
            raise ValueError("prices.json 缺少 categories 列表")
        prices = doc
    except Exception as exc:
        prices["meta"] = {"load_error": str(exc)}
        try:
            LOG.exception("行情库读取失败，按空库启动")
        except Exception:
            pass
    return prices, load_peripheral_doc()

# ================= 实时行情 (ZOL 抓取 + 缓存) =================
def _persist_cache(name, legacy_name):
    """行情缓存放用户数据目录，别放临时目录。

    原来两个缓存都在 %TEMP%：磁盘清理、重启后临时目录被清，用户就会看到
    「刚抓的行情又变回基线价」。迁到 %APPDATA%\\pc_config_helper\\ 后每人一份、
    卸载时才删；旧临时文件存在且新文件还没有时，顺手搬一次。
    """
    path = os.path.join(APP_DATA_DIR, name)
    legacy = os.path.join(tempfile.gettempdir(), legacy_name)
    try:
        if not os.path.exists(path) and os.path.exists(legacy):
            os.makedirs(APP_DATA_DIR, exist_ok=True)
            shutil.copyfile(legacy, path)
    except Exception:
        LOG.debug("旧行情缓存迁移失败（忽略）", exc_info=True)
    return path

LIVE_CACHE = _persist_cache("live_cache.json", "pc_config_helper_live.json")

def _load_live_cache():
    """读取上次实时抓取缓存: {fetched_at, items:{name:{cur,source,...}}}"""
    try:
        with open(LIVE_CACHE, "r", encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("items"), dict):
            return d
    except Exception:
        pass
    return None

def _save_live_cache(data):
    try:
        with open(LIVE_CACHE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    except Exception:
        LOG.debug("实时行情缓存写入失败", exc_info=True)


def apply_live_prices(prices, live):
    """把实时抓取结果合并进行情库(内存): 覆盖 cur/source, 记录抓取时间"""
    if not isinstance(prices, dict):
        return 0
    if not isinstance(live, dict) or not isinstance(live.get("items"), dict):
        return 0
    items = live["items"]
    n = 0
    cats = prices.get("categories")
    if not isinstance(cats, list):
        return 0
    for cat in cats:
        if not isinstance(cat, dict):
            continue
        for it in cat.get("items") or []:
            if not isinstance(it, dict) or not it.get("name"):
                continue
            hit = items.get(it["name"])
            if hit and hit.get("cur"):
                it["cur"] = int(hit["cur"])
                it["source"] = f"{hit.get('source','')}·ZOL实时"
                it["live_fetched_at"] = hit.get("fetched_at", "")
                it["live_url"] = hit.get("url", "")
                # 口径随价一起合并：报告要能说明这个价是电商挂价还是参考报价
                for k in ("price_basis", "zol_ref", "dealer"):
                    if hit.get(k) not in (None, "", []):
                        it[k] = hit[k]
                n += 1
    prices.setdefault("meta", {})["live_fetched_at"] = live.get("ended_at") or live.get("fetched_at", "")
    prices["meta"]["live_ok"] = live.get("ok", 0)
    prices["meta"]["live_total"] = live.get("total", 0)
    return n

def apply_cross(prices, cross, fetched_at=""):
    """把另一站（太平洋电脑网）的同类 SKU 报价合并进条目：只写 cross，绝不改 cur。

    两站的型号命名粒度不同（对方是具体品牌 SKU），所以这条只作对照，
    不参与定价、不参与现价位置与星级，避免拿别家的 SKU 价冒充本条目市价。
    """
    n = 0
    if not isinstance(cross, dict):
        return 0
    for cat in prices.get("categories") or []:
        if not isinstance(cat, dict):
            continue
        for it in cat.get("items") or []:
            if not isinstance(it, dict):
                continue
            hit = cross.get(it.get("name"))
            if not hit or hit.get("price") in (None, ""):
                continue
            try:
                price = int(hit["price"])
            except (TypeError, ValueError):
                continue
            it["cross"] = {"price": price, "sku": hit.get("sku", ""),
                           "url": hit.get("url", ""), "source": "太平洋电脑网",
                           "fetched_at": fetched_at}
            n += 1
    return n

# ---- 电商实时价（淘宝/京东登录态，现价最高优先级） ----
SHOP_CACHE = _persist_cache("shop_cache.json", "pc_config_helper_shop.json")

def _load_shop_cache():
    """上次的淘宝/京东实时价快照；没有就返回 None（不伪造）"""
    try:
        with open(SHOP_CACHE, "r", encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("items"), dict):
            return d
    except Exception:
        pass
    return None

def _save_shop_cache(shop):
    try:
        with open(SHOP_CACHE, "w", encoding="utf-8") as f:
            json.dump(shop, f, ensure_ascii=False)
    except Exception:
        LOG.debug("电商实时价缓存写入失败", exc_info=True)

def merge_shop(old, new, keep_sites=None):
    """把本轮电商价并进旧快照（按站划分：本轮抓过的站以本轮为准）。

    不这么做的话，登录淘宝后只抓淘宝，会把京东那条价从条目里挤掉，
    明明京东更低却只能拿淘宝价当现价。
    """
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import fetch_shop
    return fetch_shop.merge_shop(old, new, keep_sites=keep_sites)

def apply_shop(prices, shop):
    """合并淘宝/京东实时价：覆盖 cur，并记下两站明细。

    优先级：电商实时价 > ZOL 电商挂价 > ZOL 参考报价 > 内置基线。
    必须在 apply_live_prices/apply_cross 之后调用，否则会被 ZOL 价盖回去。
    """
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import fetch_shop
    return fetch_shop.apply_shop(prices, shop)

def refresh_live_prices(prices, progress=None, stop=None):
    """后台线程入口: 抓取实时行情 -> 合并内存 -> 写缓存。
    返回 (实际合并项数, 目标总数, 抓取时间) —— 不再把"抓取成功"当成"已合并"。

    顺序即口径：ZOL 实时 → 太平洋对照 → 淘宝/京东实时价（最高优先级，最后盖）。
    没登录淘宝/京东时第三段直接跳过，不额外发请求。
    """
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import fetch_live
    res = fetch_live.fetch_live_prices(progress=progress, stop=stop)
    total = res.get("total", len(res.get("items") or {}))
    n = 0
    if res.get("items"):
        n = apply_live_prices(prices, res)
        _save_live_cache({"fetched_at": res.get("ended_at", ""), "items": res["items"],
                          "ok": res.get("ok", 0), "total": total})
        prices.setdefault("meta", {})["live_merged"] = n
    try:
        import fetch_cross
        cross, cross_at = fetch_cross.fetch_cross()
        if cross:
            apply_cross(prices, cross, cross_at)
            prices["meta"]["cross_fetched_at"] = cross_at
            prices["meta"]["cross_ok"] = len(cross)
    except Exception:
        pass
    try:
        import session_login
        sites = session_login.logged_in_sites()
        if sites and not (stop is not None and stop.is_set()):
            import fetch_shop
            shop = fetch_shop.fetch_shop_prices(sites=sites, progress=progress, stop=stop)
            if shop.get("items"):
                # 与旧快照按站合并：本轮抓的是全部已登录站，keep 为空
                merged = merge_shop(_load_shop_cache(), shop, keep_sites=[])
                n2 = apply_shop(prices, merged)
                _save_shop_cache(merged)
                prices["meta"]["shop_merged"] = n2
            else:
                prices["meta"]["shop_reason"] = shop.get("reason", "")
    except Exception:
        # 电商段失败不能影响已经拿到的 ZOL 行情
        LOG.exception("电商实时价抓取失败（保留 ZOL 行情）")
    return n, total, res.get("ended_at", "")

# ================= 检测脚本（单一权威资源：detect_config.ps1） =================
def detect_script_path():
    """源码模式读项目根，打包模式读 _MEIPASS；与打包脚本的 add-data 保持一致。"""
    return resource_path("detect_config.ps1")


def ps_exe():
    """定位 Windows PowerShell：PATH 里没有时回退到系统固定路径，再退到 pwsh。
    某些终端（pwsh 7、精简 PATH）下 PATH 不含 powershell.exe，直接写死命令名会抛 FileNotFoundError。"""
    for name in ("powershell", "pwsh"):
        p = shutil.which(name)
        if p:
            return p
    root = os.environ.get("SystemRoot") or r"C:\Windows"
    for rel in (r"System32\WindowsPowerShell\v1.0\powershell.exe",
                r"System32\WindowsPowerShell\v1.0\pwsh.exe"):
        p = os.path.join(root, rel)
        if os.path.isfile(p):
            return p
    return "powershell"


def _hidden_popen_kwargs():
    """后台子进程参数：完全不出现控制台窗口。

    GUI 程序（--windowed 打包后没有控制台）再启动 powershell.exe 这类控制台程序时，
    Windows 会自动分配一个新的控制台窗口并抢到前台——就是用户看到的“弹窗”。
    CREATE_NO_WINDOW(0x08000000) 让它跑在隐藏控制台里，
    STARTF_USESHOWWINDOW + SW_HIDE 双保险（子进程 nvidia-smi 等也继承这个隐藏控制台）。
    """
    kw = {}
    if os.name == "nt":
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0          # SW_HIDE
        kw["startupinfo"] = si
        kw["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
    return kw


def run_hidden(cmd, timeout=None, cwd=None):
    """统一入口：隐藏窗口执行外部命令并捕获输出"""
    return subprocess.run(cmd, capture_output=True, timeout=timeout, cwd=cwd,
                          **_hidden_popen_kwargs())


def run_detect():
    """执行权威脚本 detect_config.ps1 -Base64，返回配置 dict。

    只保留一份检测实现，避免内嵌副本与 ps1 字段漂移；-Base64 模式不写 data/config.json。
    """
    script = detect_script_path()
    if not os.path.isfile(script):
        LOG.error("检测脚本缺失: %s", script)
        return None
    # 用 -EncodedCommand 调用，规避中文路径/引号在 -File 下的转义问题
    wrapper = "& '%s' -Base64" % script.replace("'", "''")
    enc = base64.b64encode(wrapper.encode("utf-16-le")).decode("ascii")
    cmd = [ps_exe(), "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc]
    try:
        r = run_hidden(cmd, timeout=180)
    except Exception:
        LOG.exception("检测脚本执行失败")
        return None
    if r.returncode != 0:
        LOG.error("检测脚本退出码 %s: %s", r.returncode,
                  r.stderr.decode("utf-8", errors="replace")[:500])
        return None
    out_text = r.stdout.decode("utf-8", errors="replace").strip()
    b64 = out_text.splitlines()[-1].strip() if out_text else ""
    payload = base64.b64decode(b64) if b64 else b""
    if not payload:
        LOG.error("检测脚本无输出: %s", r.stderr.decode("utf-8", errors="replace")[:500])
        return None
    return json.loads(payload.decode("utf-8"))

# ================= 显卡 / 驱动展示口径 =================
SKIP_GPU_KEYS = ("Virtual", "GameViewer", "Remote Display", "Basic Microsoft", "Continuous")


def real_gpus(cfg):
    """过滤虚拟显卡/串流显卡，只留真实显示适配器"""
    out = []
    for g in (cfg or {}).get("gpu", []) or []:
        name = str(g.get("name") or "")
        if any(k in name for k in SKIP_GPU_KEYS):
            continue
        out.append(g)
    return out


def driver_text(gpu):
    """驱动版本展示：优先 nvidia-smi 公开版本，退回 WMI 内部版本；没有就是「未知」"""
    dv = str((gpu or {}).get("driver") or "").strip()
    if not dv:
        return "未知"
    dd = str((gpu or {}).get("driver_date") or "").strip()
    return "%s（%s）" % (dv, dd) if dd else dv


def driver_age_days(gpu, today=None):
    """驱动安装日期距今天数；无法解析返回 None（不猜、不按型号推断）"""
    raw = str((gpu or {}).get("driver_date") or "").strip()
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", raw)
    if not m:
        return None
    try:
        d = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3))).date()
    except Exception:
        return None
    return ((today or datetime.now().date()) - d).days


def config_summary(cfg, periphs=None):
    """把配置对象转成界面展示文本 (A2: 含评分和短板)"""
    if not cfg:
        return "未检测到配置"
    lines = []
    os_ = cfg.get("os", {})
    lines.append(f"操作系统  {os_.get('name','')} ({os_.get('build','')})")
    cpu = cfg.get("cpu", {})
    lines.append(f"CPU       {cpu.get('name','')} · {cpu.get('cores',0)}核{cpu.get('threads',0)}线程")
    mb = cfg.get("motherboard", {})
    lines.append(f"主板      {mb.get('manufacturer','')} {mb.get('product','')}")
    ram = cfg.get("ram", {})
    lines.append(f"内存      {ram.get('total_gb',0)}GB")
    SKIP_GPU = ("Virtual", "GameViewer", "Remote Display", "Basic Microsoft", "Continuous")
    gpus = [g.get("name","") for g in cfg.get("gpu", []) if not any(k in g.get("name","") for k in SKIP_GPU)]
    lines.append(f"显卡      {' / '.join(gpus) if gpus else '未检测到独立显卡'}")
    for g in real_gpus(cfg):
        lines.append(f"显卡驱动  {g.get('name','')} · {driver_text(g)}")
    disks = [d.get("model","") for d in cfg.get("disks", [])]
    lines.append(f"硬盘      {' / '.join(disks) if disks else '未知'}")

    # A2: 评分速览
    if periphs:
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import build_report
            rows = build_report.evaluate(cfg, periphs)
            if rows:
                lines.append("")
                lines.append("【评分速览】")
                # 只显示核心部件评分
                for name, val, score, note, color in rows:
                    if name in ("CPU", "显卡", "内存", "硬盘"):
                        lines.append(f"  {name:6s} {score:.1f}/10  {note}")
                bottleneck = build_report.detect_bottleneck(rows)
                lines.append(f"\n最大短板: {bottleneck} —— 升级第一刀优先考虑它")
        except Exception:
            pass
    return "\n".join(lines)

def generate_and_open(cfg, prices, periphs, budget="不设限", usage="纯游戏"):
    """内存生成 HTML -> 临时文件 -> 打开浏览器; 返回临时文件路径"""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import build_report
    html_str = build_report.generate_html(cfg, prices, periphs, budget=budget, usage=usage)
    fd, tmp = tempfile.mkstemp(suffix=".html", prefix="电脑配置评测与升级报告_", dir=tempfile.gettempdir())
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(html_str)
    webbrowser.open("file:///" + tmp.replace("\\", "/"))
    return tmp

# ================= 图形界面 =================
try:
    import tkinter as tk
    import tkinter.font as tkfont
    from tkinter import ttk, messagebox
    HAS_TK = True
except Exception:
    HAS_TK = False

# ================= 视觉主题 =================
VERSION = "v2.6.19"
APP_NAME    = "电脑智评"
APP_NAME_EN = "PCInsight"
APP_TAGLINE = "配置评测 · 硬件天梯 · 升级方案"
FONT = "Microsoft YaHei UI"

# 字号倍率：v2.6.1 统一放大整体字号（用户反馈“界面字偏小、看久了累”）。
# 所有 font=fnt(n) 都改走 fnt(n)，改这一个常数即可整体缩放；
# 行高、表头内边距等随字号同步放宽，避免字大了反而挤在一起。
UI_FONT_SCALE = 1.18
ROW_HEIGHT = int(round(34 * UI_FONT_SCALE))   # 表格行高（34px @ 100%）


def fs(size):
    """逻辑字号 → 实际字号（整数，最小 8）"""
    try:
        return max(8, int(round(float(size) * UI_FONT_SCALE)))
    except Exception:
        return 10


def fnt(size, style=None):
    """字体描述：接受逻辑字号，按 UI_FONT_SCALE 统一换算"""
    return (FONT, fs(size), style) if style else (FONT, fs(size))

# 两套调色板：键名一致，仅取值不同。运行时通过 _apply_palette() 把当前主题的
# 取值写回 C_* 全局名，所以新建控件永远拿当前主题的颜色；已存在的控件由
# _recolor_widgets() 按“旧色→新色”映射就地重着色。
PALETTES = {
    # 软糯质感：暖调中性灰、低对比细边、柔色 pastel 强调色，留白放宽。
    "dark": {
        "BG": "#191a1d", "PANEL": "#1f2024", "CARD": "#25262b", "CARD2": "#2c2d33",
        "BORDER": "#3a3b42", "TEXT": "#ece9ee", "MUTED": "#aeaeb6", "SUBTLE": "#86868f",
        "ACCENT": "#93a6f2", "ACCENT2": "#f0bf86", "GREEN": "#7fd6b8", "RED": "#ec8b8b",
        "HEADER": "#1f2024", "BAR": "#1b1c1f", "ROW_ALT": "#282930",
        "HEADER_TITLE": "#f4f2f6", "ON_ACCENT": "#1b1d28",
        "ACCENT_HOV": "#a7b6f6", "GHOST_BG": "#2c2d33", "GHOST_HOV": "#35363d",
        "SOFT_BG": "#2d324a", "SOFT_HOV": "#363c57",
        "DANGER_BG": "#3a2729", "DANGER_HOV": "#483034",
        "SEL_BG": "#3b4263", "SEL_FG": "#ffffff",
        "TH_BG": "#2c2d33", "TH_FG": "#c2c0ca", "TH_HOV": "#35363d",
        "TAB_BG": "#2c2d33", "TAB_SEL": "#25262b", "TAB_HOV": "#35363d",
        "CAT_ROW": "#2e2f36", "FLAT": "#c8c6cf", "MID": "#a8b8f4",
        "FAINT": "#6c6c75", "FAINT2": "#63636c", "HINT": "#72727b",
        "TIP_BG": "#2e2f35", "TOAST_BG": "#2c2d33", "NAVBOX_BORDER": "#35363d",
        "TEXT_SOFT": "#d1cfd8", "NOTE": "#a09fa9", "DETAIL_KEY": "#9a99a3",
        "LIST_SEL": "#363d5c", "DISABLED_FG": "#84848d",
        "NAV_HOV": "#26272d", "NAV_ACT": "#313449", "NAV_ACT_BAR": "#93a6f2",
        "CARD_HOV": "#2c2d33", "ROW_HOV": "#2e2f36", "LINE": "#303138",
        "HEAD_LINE": "#3a3b42", "SHADOW": "#0c0d10",
    },
    "light": {
        "BG": "#f5f3f0", "PANEL": "#f0eeea", "CARD": "#fffdfb", "CARD2": "#f1eee9",
        "BORDER": "#e4ddd3", "TEXT": "#2c2823", "MUTED": "#5d564d", "SUBTLE": "#736a5f",
        "ACCENT": "#596fb7", "ACCENT2": "#936128", "GREEN": "#287659", "RED": "#c0473d",
        "HEADER": "#f0eeea", "BAR": "#f4f1ec", "ROW_ALT": "#f7f4ef",
        "HEADER_TITLE": "#2c2823", "ON_ACCENT": "#ffffff",
        "ACCENT_HOV": "#4f63ab", "GHOST_BG": "#f1eee9", "GHOST_HOV": "#e9e3da",
        "SOFT_BG": "#e8eefb", "SOFT_HOV": "#dae3f7",
        "DANGER_BG": "#fbeae7", "DANGER_HOV": "#f6d8d3",
        "SEL_BG": "#d9e2f6", "SEL_FG": "#2c2823",
        "TH_BG": "#f1eee9", "TH_FG": "#5d564d", "TH_HOV": "#e9e3da",
        "TAB_BG": "#f1eee9", "TAB_SEL": "#fffdfb", "TAB_HOV": "#e9e3da",
        "CAT_ROW": "#efebe3", "FLAT": "#564f45", "MID": "#4a6bc2",
        "FAINT": "#736b61", "FAINT2": "#6b6359", "HINT": "#6e665b",
        "TIP_BG": "#fffdfb", "TOAST_BG": "#fffdfb", "NAVBOX_BORDER": "#e9e3da",
        "TEXT_SOFT": "#3e3831", "NOTE": "#675f55", "DETAIL_KEY": "#6c6357",
        "LIST_SEL": "#d3def5", "DISABLED_FG": "#7a7266",
        "NAV_HOV": "#f1eee9", "NAV_ACT": "#e8edfa", "NAV_ACT_BAR": "#596fb7",
        "CARD_HOV": "#f7f4ef", "ROW_HOV": "#f0f3fa", "LINE": "#e6e0d5",
        "HEAD_LINE": "#e4ddd3", "SHADOW": "#e2dccf",
    },
}

THEME = "dark"


def _apply_palette(name):
    """切换当前主题：把该主题的取值写回 C_* 全局名，返回实际生效的主题名"""
    global THEME
    key = name if name in PALETTES else "dark"
    g = globals()
    for k, v in PALETTES[key].items():
        g["C_" + k] = v
    THEME = key
    return key


def _theme_maps():
    """生成两套映射：切换目标为 light 时用 dark→light，目标为 dark 时用 light→dark。
    浅色主题里 #ffffff 同时是页面底色与强调按钮上的白字，因此背景色与前景色分开映射。"""
    dark, light = PALETTES["dark"], PALETTES["light"]
    to_light = {dark[k].lower(): light[k] for k in dark}
    to_dark_bg = {light[k].lower(): dark[k] for k in light}
    to_dark_fg = dict(to_dark_bg)
    to_dark_bg["#ffffff"] = dark["BG"]
    to_dark_fg["#ffffff"] = dark["ON_ACCENT"]
    return {"light": to_light, "dark": to_dark_bg}, {"light": to_light, "dark": to_dark_fg}


BG_MAPS, FG_MAPS = _theme_maps()

_COLOR_OPTS = ("background", "foreground", "activebackground", "activeforeground",
               "disabledforeground", "selectbackground", "selectforeground",
               "troughcolor", "insertbackground", "highlightbackground", "highlightcolor")


def _hex_color(v):
    """只处理 #rgb / #rrggbb 这类字面量；系统色名（如 SystemButtonFace）返回 None"""
    try:
        s = str(v).strip().lower()
    except Exception:
        return None
    if not s.startswith("#"):
        return None
    if len(s) == 4:
        s = "#" + "".join(ch * 2 for ch in s[1:])
    return s if len(s) == 7 else None


def _map_color(v, mapping):
    h = _hex_color(v)
    return mapping.get(h) if h else None


def _retag_tree(tree, bg_map, fg_map):
    """Treeview 的 tag 颜色是独立于控件选项存的，切换主题要逐条换算。

    注意：`tree.tag_configure()` 不接受空参（Tk 会抛 missing tagname），
    不能靠它枚举标签；标签集合来自两行：已插入行的 tags，以及代码里静态配置的语义标签。
    """
    tags = set()
    try:
        for row in tree.get_children():
            tags.update(tree.item(row, "tags") or ())
    except Exception:
        return
    tags |= {"z0", "z1", "catrow", "good", "mid", "warn", "bad", "muted",
             "up", "down", "flat", "live", "wait", "gone", "spare", "fav"}
    for tag in tags:
        if not tag:
            continue
        try:
            cfg = tree.tag_configure(tag) or {}
        except Exception:
            continue
        if not isinstance(cfg, dict):
            continue
        kw = {}
        for opt, m in (("background", bg_map), ("foreground", fg_map)):
            new = _map_color(cfg.get(opt), m) if cfg.get(opt) else None
            if new:
                kw[opt] = new
        if kw:
            try:
                tree.tag_configure(tag, **kw)
            except Exception:
                pass


def _recolor_widgets(widget, bg_map, fg_map):
    """遍历控件树，把仍是“旧主题颜色”的选项改成新主题颜色；已改过的不受影响"""
    stack = [widget]
    while stack:
        w = stack.pop()
        for opt in _COLOR_OPTS:
            try:
                old = w.cget(opt)
            except Exception:
                continue
            new = _map_color(old, fg_map if "foreground" in opt else bg_map)
            if not new:
                continue
            try:
                w.configure(**{opt: new})
            except Exception:
                pass
        try:
            if w.winfo_class() == "Treeview":
                _retag_tree(w, bg_map, fg_map)
            if isinstance(w, SlimScroll):
                w.refresh()
            elif isinstance(w, (RButton, RoundedCard, NavButton, RChip)):
                w.refresh()
            stack.extend(w.winfo_children())
        except Exception:
            pass


_apply_palette("dark")

# 间距基线（4px 网格）：页面留白 30 / 卡片间距 16 / 卡片内边距 18 / 表格内缩 12
PAD_PAGE  = 30
GAP_CARD  = 16
PAD_CARD  = 18
PAD_TABLE = 12


def _sync_slim_style():
    """（保留空实现）历史遗留：曾用 ttk 样式画细滚动条，但 ttk 对 layout 的解析有
    缓存，个别实例会退回 clam 默认的灰白条。现已改为自绘 SlimScroll，此函数仅为
    兼容旧调用点保留。"""
    return


class SlimScroll(tk.Canvas):
    """自绘细滚动条（竖向/横向）。

    为什么不用 ttk.Scrollbar：ttk 的样式解析会缓存，在 Notebook 等容器里个别实例
    会画成 clam 默认的灰白宽条，深色主题下非常刺眼。自绘 Canvas 直接取主题令牌，
    颜色随主题切换立即重绘，宽度也完全可控。
    """

    THICK = 10        # 轨道厚度（逻辑像素）
    MIN_THUMB = 26    # 滑块最小长度

    def __init__(self, parent, orient="vertical", command=None):
        self.orient = orient
        self.command = command
        self.first, self.last = 0.0, 1.0
        self._drag_from = None
        self._drag_first = 0.0
        trough = self._parent_bg(parent)
        if orient == "horizontal":
            super().__init__(parent, bg=trough, highlightthickness=0, bd=0,
                             height=self.THICK, width=40)
        else:
            super().__init__(parent, bg=trough, highlightthickness=0, bd=0,
                             width=self.THICK, height=40)
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<Button-1>", self._press)
        self.bind("<B1-Motion>", self._motion)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Enter>", lambda e: self.redraw(hover=True))
        self.bind("<Leave>", lambda e: (setattr(self, "_hover", False), self.redraw()))

    # ---- 对外接口与 ttk/tk 滚动条一致 ----
    @staticmethod
    def _parent_bg(parent):
        """槽底色取父容器底色，滚动条才能“贴”在面板上不显突兀"""
        try:
            return parent.cget("bg")
        except Exception:
            return C_CARD

    def set(self, first, last):
        try:
            self.first, self.last = float(first), float(last)
        except Exception:
            self.first, self.last = 0.0, 1.0
        self.redraw()

    def refresh(self):
        """主题切换后由 _recolor_widgets 调用"""
        try:
            self.configure(bg=self._parent_bg(self.master))
        except Exception:
            pass
        self.redraw()

    # ---- 绘制 ----
    def _geom(self):
        total = self.winfo_height() if self.orient == "vertical" else self.winfo_width()
        t = self.THICK
        pad = 2
        start = (total - 2 * pad) * self.first
        end = (total - 2 * pad) * self.last
        if end - start < self.MIN_THUMB:
            end = start + self.MIN_THUMB
            if end > total - pad:
                end = total - pad
                start = max(pad, end - self.MIN_THUMB)
        return total, pad, start + pad, end + pad

    def redraw(self, hover=None):
        try:
            if hover is not None:
                self._hover = hover
            self.delete("all")
            total, pad, a, b = self._geom()
            if total <= 4:
                return
            t = self.THICK
            thumb = C_CARD2 if not getattr(self, "_hover", False) else C_BORDER
            if self.orient == "vertical":
                self.create_rectangle(2, a, t - 2, b, fill=thumb, outline="",
                                      width=0)
            else:
                self.create_rectangle(a, 2, b, t - 2, fill=thumb, outline="",
                                      width=0)
        except Exception:
            pass

    # ---- 交互 ----
    def _pos(self, e):
        return e.y if self.orient == "vertical" else e.x

    def _press(self, e):
        total, pad, a, b = self._geom()
        p = self._pos(e)
        if a <= p <= b:
            self._drag_from = p
            self._drag_first = self.first
        elif self.command:
            self.command("scroll", -1 if p < a else 1, "pages")

    def _motion(self, e):
        if self._drag_from is None or not self.command:
            return
        total, pad, a, b = self._geom()
        span = max(1.0, total - 2 * pad)
        delta = (self._pos(e) - self._drag_from) / span
        self.command("moveto", max(0.0, min(1.0, self._drag_first + delta)))

    def _release(self, e):
        self._drag_from = None


def slim_scroll(parent, orient="vertical", command=None):
    """细滚动条工厂：全项目统一走自绘 SlimScroll"""
    try:
        return SlimScroll(parent, orient=orient, command=command)
    except Exception:
        return tk.Scrollbar(parent, orient=orient, command=command)


_FONT_CACHE = {}


def f_measure(text, size=10):
    """测量文本像素宽度（缓存字体对象），用于列宽自适应与截断提示判断"""
    f = _FONT_CACHE.get(size)
    if f is None:
        f = tkfont.Font(font=fnt(size))
        _FONT_CACHE[size] = f
    return f.measure(text)


_RBUTTON_ROLES = {
    "primary": ("ACCENT", "ON_ACCENT", "ACCENT_HOV", None, True),
    "ghost":   ("GHOST_BG", "TEXT", "GHOST_HOV", "BORDER", False),
    "soft":    ("SOFT_BG", "ACCENT", "SOFT_HOV", None, False),
    "danger":  ("DANGER_BG", "RED", "DANGER_HOV", None, False),
}


def _c(role):
    """按角色取当前主题的颜色；切换主题后的事件回调也能拿到新值"""
    return globals().get("C_" + role, "#000000")


def _round_poly(canvas, x, y, w, h, r, **kw):
    """在 Canvas 上画一个圆角矩形（平滑多边形近似），返回图形 id"""
    r = max(0, min(r, w / 2, h / 2))
    pts = [x + r, y, x + w - r, y, x + w, y, x + w, y + r,
           x + w, y + h - r, x + w, y + h, x + w - r, y + h, x + r, y + h,
           x, y + h, x, y + h - r, x, y + r, x, y]
    return canvas.create_polygon(pts, smooth=True, **kw)


class RoundedCard(tk.Frame):
    """圆角卡片：Canvas 在底层画圆角卡面 + 两层浅投影，内容挂在 self.inner 上。

    外层 Frame 可直接 pack；子控件请父级挂到 .inner。inner 用普通 pack 留边距，
    自身方形角落落在圆角内部，卡片四周露出圆角卡面。
    """

    def __init__(self, parent, radius=16, inset=12, shadow=True):
        super().__init__(parent, bg=C_BG)
        self.radius = radius
        self.inset = inset
        self.shadow = shadow
        self.canvas = tk.Canvas(self, bg=C_BG, highlightthickness=0, bd=0)
        self.canvas.place(x=0, y=0, relwidth=1, relheight=1)
        self.inner = tk.Frame(self, bg=C_CARD)
        self.inner.pack(fill="both", expand=True, padx=inset, pady=inset)
        self.bind("<Configure>", self._draw)

    def refresh(self):
        self.configure(bg=C_BG)
        self.canvas.configure(bg=C_BG)
        self.inner.configure(bg=C_CARD)
        self._draw()

    def _draw(self, _e=None):
        try:
            W, H = self.winfo_width(), self.winfo_height()
            if W <= 4 or H <= 4:
                return
            self.canvas.configure(width=W, height=H)
            self.canvas.delete("shape")
            if self.shadow:
                _round_poly(self.canvas, 2, 4, W - 4, H - 7, self.radius,
                            fill=C_SHADOW, outline=C_SHADOW, tags="shape")
                _round_poly(self.canvas, 1, 2, W - 2, H - 4, self.radius,
                            fill=C_BORDER, outline=C_BORDER, tags="shape")
            _round_poly(self.canvas, 0, 0, W, H, self.radius,
                        fill=C_CARD, outline=C_BORDER, width=1, tags="shape")
        except Exception:
            pass


class RButton(tk.Canvas):
    """自绘圆角药丸按钮：Canvas 画圆角矩形 + 居中文字，悬停提亮、禁用置灰。

    对外兼容原 tk.Button 的常用用法：pack / configure(text=,state=,command=) / config。
    """

    def __init__(self, parent, text, command, kind="ghost", padx=18, pady=10,
                 font_size=10, width=None):
        self._text = str(text)
        self._command = command
        self._kind = kind
        self._padx = padx
        self._pady = pady
        self._font_size = font_size
        self._state = "normal"
        self._hover = False
        self._pressed = False
        super().__init__(parent, bg=self._parent_bg(parent),
                         highlightthickness=0, bd=0)
        self.bind("<Button-1>", self._on_click)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Configure>", lambda e: self.redraw())
        self.redraw()

    @staticmethod
    def _parent_bg(parent):
        try:
            return parent.cget("bg")
        except Exception:
            return C_CARD

    # ---- 对外契约（兼容 tk.Button）----
    def configure(self, **kw):
        if "text" in kw:
            self._text = str(kw.pop("text"))
        if "command" in kw:
            self._command = kw.pop("command")
        if "state" in kw:
            self._state = str(kw.pop("state")).lower()
        if "kind" in kw:
            self._kind = kw.pop("kind")
        if "padx" in kw:
            self._padx = kw.pop("padx")
        if "pady" in kw:
            self._pady = kw.pop("pady")
        if kw:
            try:
                super().configure(**kw)
            except Exception:
                pass
        self.redraw()

    config = configure

    def cget(self, opt):
        if opt == "text":
            return self._text
        if opt == "state":
            return self._state
        return None

    def __getitem__(self, key):
        return self.cget(key)

    def __setitem__(self, key, val):
        self.configure(**{key: val})

    def invoke(self):
        if self._state != "disabled" and self._command:
            try:
                self._command()
            except Exception:
                LOG.exception("按钮回调失败")

    def refresh(self):
        self.configure(bg=self._parent_bg(self.master))
        self.redraw()

    # ---- 交互 ----
    def _on_click(self, _e):
        if self._state == "disabled":
            return
        self._pressed = True
        self.redraw()
        if self._command:
            try:
                self._command()
            except Exception:
                LOG.exception("按钮回调失败")

    def _on_release(self, _e=None):
        if self._pressed:
            self._pressed = False
            self.redraw()

    def _on_enter(self, _e):
        if self._state == "disabled":
            return
        self._hover = True
        self.redraw()

    def _on_leave(self, _e):
        self._hover = False
        self._pressed = False
        self.redraw()

    # ---- 绘制 ----
    def redraw(self):
        try:
            bg_role, fg_role, hov_role, line_role, bold = _RBUTTON_ROLES.get(
                self._kind, _RBUTTON_ROLES["ghost"])
            if self._state == "disabled":
                fill, fg = C_CARD2, C_DISABLED_FG
                line = None
                cursor = "arrow"
            else:
                fill = _c(hov_role) if (self._hover or self._pressed) else _c(bg_role)
                fg = _c(fg_role)
                line = _c(line_role) if line_role else None
                cursor = "hand2"
            try:
                super().configure(cursor=cursor)
            except Exception:
                pass
            font = tkfont.Font(font=fnt(self._font_size, "bold" if bold else "normal"))
            tw = font.measure(self._text or "")
            th = font.metrics("linespace")
            w = int(tw + self._padx * 2)
            h = max(int(th + self._pady * 2), 34)
            cur_w, cur_h = self.winfo_width(), self.winfo_height()
            if cur_w != w or cur_h != h:
                try:
                    super().configure(width=w, height=h)
                except Exception:
                    pass
            self.delete("all")
            _round_poly(self, 0, 0, w, h, h / 2, fill=fill, outline=line or fill, width=1)
            self.create_text(w / 2, h / 2, text=self._text, fill=fg,
                             font=font, anchor="center")
        except Exception:
            pass


def mk_button(parent, text, command, kind="ghost", padx=18, pady=10, font_size=10, width=None):
    """统一风格圆角药丸按钮：颜色按角色取，悬停/离开在事件触发时解析，跟随主题"""
    return RButton(parent, text, command, kind=kind, padx=padx, pady=pady,
                   font_size=font_size, width=width)


class RChip(tk.Canvas):
    """圆角药丸标签/可点筛选 chip：背景与前景由外部刷新直接指定，自绘圆角 + 居中文字。

    兼容旧 Label 的 configure(text=/bg=/fg=) 与 cget("text"/"state") 用法。
    """

    def __init__(self, parent, text, on_click=None, padx=16, pady=9, font_size=9):
        self._text = str(text)
        self._on_click = on_click
        self._padx = padx
        self._pady = pady
        self._font_size = font_size
        self._bg = C_CARD2
        self._fg = C_MUTED
        self._hover = False
        super().__init__(parent, bg=self._parent_bg(parent),
                         highlightthickness=0, bd=0, relief="flat")
        self.bind("<Button-1>", self._click)
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Configure>", lambda e: self.redraw())
        self.redraw()

    @staticmethod
    def _parent_bg(parent):
        try:
            return parent.cget("bg")
        except Exception:
            return C_BG

    def configure(self, **kw):
        if "text" in kw:
            self._text = str(kw.pop("text"))
        if "bg" in kw or "background" in kw:
            self._bg = kw.pop("bg", kw.pop("background", self._bg))
        if "fg" in kw or "foreground" in kw:
            self._fg = kw.pop("fg", kw.pop("foreground", self._fg))
        if "state" in kw:
            kw.pop("state")
        if kw:
            try:
                super().configure(**kw)
            except Exception:
                pass
        self.redraw()

    config = configure

    def cget(self, opt):
        if opt in ("text",):
            return self._text
        if opt in ("state",):
            return "normal"
        if opt in ("background", "bg"):
            return self._bg
        if opt in ("foreground", "fg"):
            return self._fg
        return None

    def refresh(self):
        try:
            super().configure(bg=self._parent_bg(self.master))
        except Exception:
            pass
        self.redraw()

    def _click(self, _e):
        if self._on_click:
            try:
                self._on_click()
            except Exception:
                LOG.exception("chip 回调失败")

    def _enter(self, _e):
        self._hover = True
        self.redraw()

    def _leave(self, _e):
        self._hover = False
        self.redraw()

    def redraw(self):
        try:
            font = tkfont.Font(font=fnt(self._font_size))
            tw = font.measure(self._text or "")
            th = font.metrics("linespace")
            w = int(tw + self._padx * 2)
            h = max(int(th + self._pady * 2), 30)
            cur_w, cur_h = self.winfo_width(), self.winfo_height()
            if cur_w != w or cur_h != h:
                try:
                    super().configure(width=w, height=h)
                except Exception:
                    pass
            self.delete("all")
            _round_poly(self, 0, 0, w, h, h / 2, fill=self._bg, outline=self._bg, width=1)
            self.create_text(w / 2, h / 2, text=self._text, fill=self._fg,
                             font=font, anchor="center")
        except Exception:
            pass


class NavButton(tk.Canvas):
    """左侧导航项：自绘圆角 chip，选中态浅底高亮 + 左侧强调条，悬停提亮。"""
    def __init__(self, parent, text, command, icon=""):
        self.command = command
        self.active = False
        self.icon = icon
        self.text = text
        self._hover = False
        super().__init__(parent, bg=C_PANEL, highlightthickness=0, bd=0,
                         cursor="hand2", height=44)
        self.bind("<Button-1>", lambda e: self.command())
        self.bind("<Enter>", lambda e: (setattr(self, "_hover", True), self.redraw()))
        self.bind("<Leave>", lambda e: (setattr(self, "_hover", False), self.redraw()))
        self.bind("<Configure>", lambda e: self.redraw())
        self.redraw()

    def set_active(self, on):
        self.active = on
        self.redraw()

    def refresh(self):
        self.configure(bg=C_PANEL)
        self.redraw()

    def redraw(self):
        try:
            self.delete("all")
            W = self.winfo_width() or 194
            H = 44
            x, w = 10, W - 20
            if self.active:
                fill, iconfg, labfg, bold = C_NAV_ACT, C_NAV_ACT_BAR, C_TEXT, True
                _round_poly(self, x, 3, w, H - 6, 14, fill=fill, outline=fill)
                self.create_rectangle(x + 7, 14, x + 10, H - 14,
                                      fill=C_NAV_ACT_BAR, outline="")
            elif self._hover:
                fill, iconfg, labfg, bold = C_NAV_HOV, C_TEXT, C_TEXT, False
                _round_poly(self, x, 3, w, H - 6, 14, fill=fill, outline=fill)
            else:
                fill, iconfg, labfg, bold = None, C_SUBTLE, C_MUTED, False
            self.create_text(28, H / 2, text=self.icon, fill=iconfg,
                             font=fnt(11), anchor="center")
            self.create_text(46, H / 2, text=self.text, fill=labfg,
                             font=fnt(11, "bold" if bold else "normal"), anchor="w")
        except Exception:
            pass


class ScrollFrame(tk.Frame):
    """带细滚动条的滚动容器"""
    def __init__(self, parent, bg=None):
        bg = bg or C_BG
        super().__init__(parent, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0)
        self.vs = slim_scroll(self, "vertical", self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vs.set)
        self.vs.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body = tk.Frame(self.canvas, bg=bg)
        self._win = self.canvas.create_window((0, 0), window=self.body, anchor="nw")
        self.body.bind("<Configure>",
                       lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>",
                         lambda e: self.canvas.itemconfigure(self._win, width=e.width))
        self.canvas.bind("<Enter>", lambda e: self.canvas.bind_all("<MouseWheel>", self._wheel))
        self.canvas.bind("<Leave>", lambda e: self.canvas.unbind_all("<MouseWheel>"))

    def _wheel(self, e):
        try:
            self.canvas.yview_scroll(int(-e.delta / 120), "units")
        except Exception:
            pass


class App:
    def __init__(self, root, prices, periphs):
        self.root = root
        self.theme = _apply_palette(self._load_theme())
        self.font_ratio = UI_FONT_SCALE      # 供子模块（天梯页）同步列宽
        # 行情库容错：结构不对时按空库启动，宁可少一页数据，也不能起不来
        self.data_errors = []
        self._closing = False
        if not isinstance(prices, dict):
            self.data_errors.append("行情库结构异常（%s），本次按空库运行" % type(prices).__name__)
            prices = {"categories": [], "meta": {}}
        if not isinstance(prices.get("categories"), list):
            self.data_errors.append("行情库缺少分类列表，行情页暂空")
            prices["categories"] = []
        err = (prices.get("meta") or {}).get("load_error")
        if err and not self.data_errors:
            self.data_errors.append("行情库读取失败：%s" % err)
        if not isinstance(periphs, list):
            self.data_errors.append("外设数据格式异常，本次按空表运行")
            periphs = []
        self.prices = prices
        self.periphs = periphs
        self.cfg = None
        self.last_report = None
        self._refresh_stop = None
        self._refreshing = False
        self.pages = {}
        self.nav = {}
        self.current = None

        root.title(f"{APP_NAME} {APP_NAME_EN} {VERSION}")
        # 最小宽度按内容实测定：8 页里最宽的一页（行情/数据库）在 125% 缩放下
        # 需要约 1330px，窗口再窄右侧按钮和表格列会被裁掉、点不到
        root.minsize(1330, 740)
        # 界面回调异常统一收口：--windowed 打包后没有控制台，不装钩子就等于静默失败
        self._closing = False
        root.report_callback_exception = self._on_ui_error
        root.configure(bg=C_BG)
        try:
            ico = resource_path(os.path.join("assets", "app.ico"))
            if os.path.exists(ico):
                root.iconbitmap(default=ico)
        except Exception:
            pass
        try:
            root.tk.call("tk", "scaling", 1.15)
        except Exception:
            pass
        self._restore_geometry()

        self._toast_win = None
        self._toast_job = None
        # 后台线程不能直接碰 Tk：结果统一投到队列，由主线程 80ms 轮询取走
        self._ui_q = queue.Queue()
        self._pump_job = None

        self._init_style()
        self._build_header()
        body = tk.Frame(root, bg=C_BG)
        body.pack(fill="both", expand=True)
        self._build_nav(body)
        self._build_pages(body)
        self._build_statusbar()
        self.show_page("overview")
        if self.data_errors:
            self.set_status(self.data_errors[0])
            try:
                self.toast(self.data_errors[0], "warn", 6000)
            except Exception:
                pass
        self._update_periphs_tab()
        self._update_status_tab()
        self._update_prices_tab()

        self._pump_job = self.root.after(80, self._pump_ui)
        self._apply_cache_and_autorefresh()
        self._want_report = False
        self._bind_shortcuts()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._prefill_last_result()
        self._auto_job = self.root.after(600, self._auto_detect)
        # 启动清理上次热更新的 .old/.new（正被占用则跳过），随后静默查一次新版
        self._cleanup_update_leftovers()
        self._update_job = self.root.after(2500, lambda: self.check_update(interactive=False))
        self._theme_ready = True

    # ---------------- 窗口记忆 / 快捷键 / 轻提示 ----------------
    def _settings_file(self):
        return os.path.join(APP_DATA_DIR, "settings.json")

    def _load_theme(self):
        try:
            with open(self._settings_file(), "r", encoding="utf-8") as f:
                name = (json.load(f) or {}).get("theme")
            return name if name in PALETTES else "dark"
        except Exception:
            return "dark"

    def _save_theme(self, name):
        try:
            os.makedirs(APP_DATA_DIR, exist_ok=True)
            path = self._settings_file()
            data = {}
            if os.path.exists(path):
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        data = json.load(f) or {}
                except Exception:
                    data = {}
            data["theme"] = name
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _sync_theme_button(self):
        btn = getattr(self, "btn_theme", None)
        if btn is None:
            return
        try:
            btn.configure(text="◐ 切换到浅色" if THEME == "dark" else "◑ 切换到深色")
        except Exception:
            pass

    def toggle_theme(self):
        self.set_theme("light" if THEME == "dark" else "dark")

    def set_theme(self, name, persist=True):
        """切换深浅色：换调色板 → 重建 ttk 样式 → 就地重着色现有控件"""
        target = name if name in PALETTES else "dark"
        if target == THEME and getattr(self, "_theme_ready", False):
            return
        _apply_palette(target)
        self.theme = target
        self._theme_ready = True
        try:
            self._init_style()
        except Exception:
            LOG.exception("主题样式重建失败")
        bg_map, fg_map = BG_MAPS[target], FG_MAPS[target]
        try:
            # 顺序很重要：先把旧色映射成新色，最后再兜一次根底色。
            # 反过来做的话，刚设上的白色会被当成旧主题的白色再映射一遍。
            _recolor_widgets(self.root, bg_map, fg_map)
            self.root.configure(bg=C_BG)
        except Exception:
            LOG.exception("主题重着色失败")
        try:
            for k, b in self.nav.items():
                b.set_active(k == self.current)
        except Exception:
            pass
        tp = getattr(self, "tier_page", None)
        if tp is not None and hasattr(tp, "apply_palette"):
            try:
                tp.apply_palette()
            except Exception:
                LOG.exception("天梯页主题同步失败")
        self._sync_theme_button()
        if persist:
            self._save_theme(target)

    def _geom_file(self):
        return os.path.join(tempfile.gettempdir(), "pc_config_helper", "window.json")

    def _ui_scale(self):
        """当前 DPI 相对 96 的缩放（1.25 = 125%）。用于旧窗口尺寸的等价迁移。"""
        try:
            return round(self.root.winfo_fpixels("1i") / 96.0, 3)
        except Exception:
            return 1.0

    def _restore_geometry(self):
        """恢复上次窗口尺寸与位置；无记录时居中"""
        w, h = 1330, 830
        cur = self._ui_scale()
        try:
            with open(self._geom_file(), "r", encoding="utf-8") as f:
                d = json.load(f)
            m = re.match(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", d.get("geometry", ""))
            if m:
                gw, gh, gx, gy = (int(v) for v in m.groups())
                if d.get("scale") != cur:          # 旧记录是缩放前的像素，按比例等价迁移
                    gw, gh = int(gw * cur), int(gh * cur)
                    gx, gy = int(gx * cur), int(gy * cur)
                sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
                if 900 <= gw <= sw and 620 <= gh <= sh and -40 <= gx < sw - 300 and -20 <= gy < sh - 200:
                    self.root.geometry(f"{gw}x{gh}+{gx}+{gy}")
                    return
        except Exception:
            pass
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.root.geometry(f"{w}x{h}+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 2 - 40)}")

    def _save_geometry(self):
        try:
            os.makedirs(os.path.dirname(self._geom_file()), exist_ok=True)
            with open(self._geom_file(), "w", encoding="utf-8") as f:
                json.dump({"geometry": self.root.geometry(), "scale": self._ui_scale()}, f)
        except Exception:
            pass

    def _on_close(self):
        # 先立「正在关闭」旗标：后台刷新/定时检测的回调看到它就直接返回，
        # 否则窗口销毁后回调还会去 configure，Tcl 会刷一串 invalid command name
        self._closing = True
        try:
            if getattr(self, "_refresh_stop", None) is not None:
                self._refresh_stop.set()
        except Exception:
            pass
        for attr in ("_auto_job", "_toast_job", "_pump_job", "_update_job"):
            try:
                job = getattr(self, attr, None)
                if job:
                    self.root.after_cancel(job)
                    setattr(self, attr, None)
            except Exception:
                pass
        self._save_geometry()
        try:
            self.root.destroy()
        except Exception:
            pass

    def _bind_shortcuts(self):
        pages = ["overview", "prices", "periphs", "plan", "status", "db", "tier", "perf"]
        self.root.bind_all("<F5>", lambda e: self.do_refresh())
        self.root.bind_all("<Control-r>", lambda e: self.do_all(True))
        self.root.bind_all("<F1>", lambda e: self.show_help())
        self.root.bind_all("<Control-t>", lambda e: self.toggle_theme())
        self.root.bind_all("<Control-u>", lambda e: self.check_update())
        for i, k in enumerate(pages, 1):
            self.root.bind_all(f"<Control-Key-{i}>", lambda e, key=k: self.show_page(key))

    # ---------------- 在线更新（GitHub Releases → 原地热覆盖 exe） ----------------
    def _update_state(self):
        if not hasattr(self, "_upd"):
            self._upd = {"checking": False, "busy": False, "result": None, "last": ""}
        return self._upd

    def _set_update_label(self, text):
        try:
            self.lbl_update.configure(text=text or "")
        except Exception:
            pass

    def _set_update_button(self, text=None, state=None):
        try:
            if text is not None:
                self.btn_update.configure(text=text)
            if state is not None:
                self.btn_update.configure(state=state)
        except Exception:
            pass

    def _cleanup_update_leftovers(self):
        """上次热更新留下的 PCInsight.exe.old / .new：启动时尽力清掉，占用中则下次再清。"""
        if updater is None:
            return
        exe = updater.current_exe()
        if not exe:
            return
        try:
            removed = updater.cleanup_old(exe)
        except Exception:
            removed = []
        if removed:
            LOG.info("已清理上次更新残留 %d 个", len(removed))

    def check_update(self, interactive=True):
        """第一次点：查有没有新版；已查到新版时再点：下载并替换当前 exe。"""
        st = self._update_state()
        if st["busy"]:
            self.toast("正在下载安装更新，请稍候…", "info")
            return
        if st["checking"]:
            self.toast("正在检查更新…", "info")
            return
        if updater is None:
            self._set_update_label("更新模块不可用")
            if interactive:
                self.toast("更新模块不可用：%s" % (UPDATE_IMPORT_ERROR or "未随包打入"), "warn", 5000)
            return
        res = st.get("result")
        if res and res.get("newer"):
            self._start_update()
            return
        st["checking"] = True
        self._set_update_button("检查中…", "disabled")
        if interactive:
            self.set_status("正在向 GitHub 查询最新版本…")
        threading.Thread(target=self._update_check_worker, args=(interactive,), daemon=True).start()

    def _update_check_worker(self, interactive):
        try:
            res = updater.check(VERSION)
        except Exception as e:      # check 内部已兜底，这里只防意外
            res = {"ok": False, "current": VERSION, "newer": False,
                   "message": "%s: %s" % (type(e).__name__, e),
                   "checked_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
        self.push_ui(self._on_update_checked, res, interactive)

    def _on_update_checked(self, res, interactive):
        st = self._update_state()
        st["checking"] = False
        st["result"] = res
        st["last"] = res.get("checked_at") or ""
        checked = (st["last"] or "")[11:16]
        if not res.get("ok"):
            self._set_update_button("⇩ 检查更新", "normal")
            self._set_update_label("更新检查失败")
            self.set_status("检查更新失败：%s" % res.get("message"))
            if interactive:
                self.toast("检查更新失败：%s" % res.get("message"), "warn", 6000)
            return
        if res.get("newer"):
            v = res.get("latest")
            size = ((res.get("asset") or {}).get("size") or 0) / 1048576.0
            self._set_update_button("⇩ 更新到 %s" % v, "normal")
            self._set_update_label("发现 %s（当前 %s）" % (v, VERSION))
            self.set_status("发现新版本 %s（%.1f MB，%s）· 点右上角按钮下载并替换当前 exe" % (
                v, size, checked or "刚刚"))
            self.toast("发现新版本 %s，再点一次右上角按钮即可更新" % v, "info", 6000)
            return
        self._set_update_button("⇩ 检查更新", "normal")
        self._set_update_label("已是最新 %s" % VERSION)
        self.set_status("已是最新版本 %s（检查于 %s）" % (VERSION, checked or "刚刚"))
        if interactive:
            self.toast("已是最新版本 %s" % VERSION, "ok")

    def _start_update(self):
        st = self._update_state()
        res = st.get("result") or {}
        if not res.get("newer"):
            return
        exe = updater.current_exe()
        if not exe:
            messagebox.showinfo(
                "无法热更新",
                "当前是源码运行，没有可覆盖的 exe。\n\n"
                "请用安装版 / 免安装单文件运行后再更新，或命令行：\n"
                "PCInsight.exe --update --dir <安装目录>")
            return
        asset = res.get("asset") or {}
        src = {"asset.digest": "GitHub 资产摘要（sha256）",
               "release.body": "Release 说明公布的 sha256"}.get(res.get("hash_source") or "", "无可信哈希（只校验大小）")
        ask = ("当前版本：%s\n最新版本：%s\n文件：%s（%.1f MB）\n校验：%s\n\n"
               "更新会直接覆盖：\n%s\n\n"
               "本机数据、设置、价格缓存都在 %%APPDATA%%\\pc_config_helper，不受影响。"
               "现在下载并更新吗？" % (
                   VERSION, res.get("latest"), asset.get("name") or "PCInsight.exe",
                   (asset.get("size") or 0) / 1048576.0, src, exe))
        if not messagebox.askyesno("更新电脑智评", ask):
            return
        st["busy"] = True
        self._set_update_button("下载中 0%", "disabled")
        try:
            self._progress_show(indeterminate=False, text="正在下载 %s…" % res.get("latest"))
        except Exception:
            pass
        threading.Thread(target=self._update_worker, daemon=True).start()

    def _update_worker(self):
        try:
            res = updater.update(
                VERSION, updater.current_exe(),
                progress=lambda d, t: self.push_ui(self._on_update_progress, d, t))
        except Exception as e:
            self.push_ui(self._on_update_failed, str(e))
            return
        self.push_ui(self._on_update_done, res)

    def _on_update_progress(self, done, total):
        try:
            if total:
                pct = max(0, min(100, int(done * 100 / total)))
                self.progress.configure(mode="determinate", maximum=100, value=pct)
                self._set_update_button("下载中 %d%%" % pct, "disabled")
                self.set_status("正在下载新版本：%d%%（%.1f / %.1f MB）" % (
                    pct, done / 1048576.0, total / 1048576.0))
        except Exception:
            pass

    def _on_update_failed(self, msg):
        st = self._update_state()
        st["busy"] = False
        self._progress_hide()
        self._set_update_button("⇩ 检查更新", "normal")
        self._set_update_label("更新失败，原程序未改动")
        self.set_status("更新失败：%s" % msg)
        self.toast("更新失败：%s（当前程序未被改动）" % msg, "err", 7000)

    def _on_update_done(self, res):
        st = self._update_state()
        st["busy"] = False
        st["checking"] = False
        st["result"] = None
        self._progress_hide()
        if not res.get("updated"):
            self._set_update_button("⇩ 检查更新", "normal")
            self._set_update_label(res.get("message") or "")
            self.toast(res.get("message") or "已是最新", "ok")
            return
        self._set_update_button("⇩ 检查更新", "normal")
        self._set_update_label("已更新到 %s（重启生效）" % res.get("to"))
        self.set_status("已更新到 %s：%s（%d 字节，%s）· 重启生效" % (
            res.get("to"), res.get("exe"), res.get("bytes") or 0,
            (res.get("sha256") or "")[:16]))
        self.toast("已更新到 %s，重启后生效" % res.get("to"), "ok", 5000)
        if messagebox.askyesno(
                "更新完成",
                "已把 %s 覆盖到：\n%s\n\n本机数据与设置已保留。现在重启程序生效吗？" % (
                    res.get("to"), res.get("exe"))):
            if updater.restart(res.get("exe") or ""):
                self._on_close()
            else:
                messagebox.showinfo("请手动重启", "自动重启失败，请关闭本程序后重新打开。")

    def toast(self, msg, kind="ok", ms=2600):
        if getattr(self, "_closing", False):
            return
        """底部浮层轻提示，不打断操作"""
        try:
            if self._toast_win is not None:
                self._toast_win.destroy()
            if self._toast_job:
                self.root.after_cancel(self._toast_job)
            color = {"ok": C_GREEN, "info": C_ACCENT, "warn": C_ACCENT2, "err": C_RED}.get(kind, C_GREEN)
            f = tk.Frame(self.root, bg=C_TOAST_BG, highlightbackground=color, highlightthickness=1)
            tk.Label(f, text=msg, bg=C_TOAST_BG, fg=color, font=fnt(10),
                     padx=18, pady=10).pack()
            f.place(relx=0.5, rely=0.0, y=98, anchor="n")
            f.lift()
            self._toast_win = f
            self._toast_job = self.root.after(ms, self._toast_hide)
        except Exception:
            pass

    def _toast_hide(self):
        if getattr(self, "_closing", False):
            return
        try:
            if self._toast_win is not None:
                self._toast_win.destroy()
        except Exception:
            pass
        self._toast_win = None
        self._toast_job = None

    def _progress_show(self, indeterminate=False, text=None):
        try:
            if not self.progress.winfo_manager():
                self.progress.pack(side="right", padx=12, pady=8, before=self.status)
            if indeterminate:
                self.progress.configure(mode="indeterminate", maximum=100, value=0)
                self.progress.start(14)
            else:
                self.progress.stop()
                self.progress.configure(mode="determinate")
        except Exception:
            pass
        if text:
            self.set_status(text)

    def _progress_hide(self):
        try:
            self.progress.stop()
            self.progress.configure(mode="determinate", value=0)
            if self.progress.winfo_manager():
                self.progress.pack_forget()
        except Exception:
            pass

    def _wire_tree(self, tree, extractor, label):
        """表格交互：滚轮滚动 + 双击/右键复制该行"""
        def do_copy(e):
            row = tree.identify_row(e.y) if hasattr(e, "y") else ""
            if not row:
                sel = tree.selection()
                row = sel[0] if sel else ""
            if not row:
                return
            txt = extractor(tree.item(row, "values"))
            if not txt:
                return
            self.root.clipboard_clear()
            self.root.clipboard_append(txt)
            self.toast(f"已复制{label}：{txt[:46]}")

        def on_menu(e):
            row = tree.identify_row(e.y)
            if not row:
                return
            tree.selection_set(row)
            m = tk.Menu(self.root, tearoff=0, bg=C_CARD2, fg=C_TEXT,
                        activebackground=C_ACCENT, activeforeground=C_ON_ACCENT,
                        bd=0, font=fnt(9))
            m.add_command(label=f"复制{label}", command=lambda: do_copy(e))
            m.tk_popup(e.x_root, e.y_root)

        tree.bind("<Double-1>", do_copy)
        tree.bind("<Button-3>", on_menu)
        tree.bind("<MouseWheel>", lambda e: tree.yview_scroll(int(-e.delta / 120), "units"))

    def _fit_columns(self, tree, spec):
        """列宽自适应：窗口变宽时按权重分配剩余宽度，避免右侧列被裁掉。
        基准宽度按 UI_FONT_SCALE 同步放大，字大了列不会变挤。"""
        spec = [(c, t, int(round(w * UI_FONT_SCALE)), wt, a) for c, t, w, wt, a in spec]
        for c, t, w, _wt, anchor in spec:
            tree.heading(c, text=t, anchor="w" if anchor == "w" else "center")
            tree.column(c, width=w, minwidth=int(44 * UI_FONT_SCALE), anchor=anchor, stretch=False)

        def apply(e=None):
            try:
                avail = tree.winfo_width()
                if avail < 80:
                    return
                base = sum(s[2] for s in spec)
                total = avail - 2
                if total >= base:
                    # 宽了：剩余宽度按权重分给可伸缩列
                    extra = total - base
                    wsum = sum(s[3] for s in spec) or 1
                    for c, _t, w, wt, _a in spec:
                        tree.column(c, width=int(w + extra * wt / wsum))
                    return
                # 窄了：固定列保原宽，可伸缩列按比例压缩（不低于 minwidth）
                fixed = sum(s[2] for s in spec if s[3] == 0)
                flex = [s for s in spec if s[3] != 0]
                budget = total - fixed
                flex_base = sum(f[2] for f in flex) or 1
                mins = int(44 * UI_FONT_SCALE) * len(flex)
                if budget <= mins or not flex:
                    for c, _t, _w, _wt, _a in flex:
                        tree.column(c, width=int(44 * UI_FONT_SCALE))
                    return
                scale = budget / flex_base
                for c, _t, w, _wt, _a in flex:
                    tree.column(c, width=max(int(44 * UI_FONT_SCALE), int(w * scale)))
            except Exception:
                pass

        tree.bind("<Configure>", apply, add="+")
        self._cell_tip(tree)

    def _cell_tip(self, tree):
        """单元格被列宽截断时，悬停显示完整内容；不截断则不弹，避免干扰"""
        state = {"win": None, "txt": ""}

        def destroy(e=None):
            if state["win"] is not None:
                try:
                    state["win"].destroy()
                except Exception:
                    pass
                state["win"] = None

        def motion(e):
            row = tree.identify_row(e.y)
            col = tree.identify_column(e.x)
            if not row or not col:
                destroy()
                return
            idx = int(col.lstrip("#")) - 1
            try:
                vals = tree.item(row, "values")
                cid = tree["columns"][idx]
            except Exception:
                destroy()
                return
            if idx < 0 or idx >= len(vals):
                destroy()
                return
            text = str(vals[idx])
            if f_measure(text, 10) <= int(tree.column(cid, "width")) - 10:
                destroy()
                return
            if text == state["txt"] and state["win"] is not None:
                return
            destroy()
            try:
                w = tk.Toplevel(tree)
                w.wm_overrideredirect(True)
                try:
                    w.attributes("-topmost", True)
                except Exception:
                    pass
                tk.Label(w, text=text, bg=C_TIP_BG, fg=C_TEXT, font=fnt(9),
                         bd=1, relief="solid", padx=8, pady=4, justify="left").pack()
                x = tree.winfo_rootx() + e.x + 14
                x = max(0, min(x, tree.winfo_screenwidth() - 240))
                w.wm_geometry("+%d+%d" % (x, tree.winfo_rooty() + e.y + 18))
            except Exception:
                destroy()
                return
            state["win"] = w
            state["txt"] = text

        tree.bind("<Motion>", motion, add="+")
        tree.bind("<Leave>", destroy, add="+")

    def _placeholder(self, ent, var, text):
        """输入框占位提示：空内容时显示灰字提示，聚焦即清空"""
        var.set(text)
        ent.configure(fg=C_MUTED)

        def on_in(e=None):
            ent.configure(fg=C_TEXT)
            if var.get() == text:
                var.set("")

        def on_out(e=None):
            if not var.get().strip():
                var.set(text)
                ent.configure(fg=C_MUTED)

        ent.bind("<FocusIn>", on_in, add="+")
        ent.bind("<FocusOut>", on_out, add="+")
        ent.bind("<Button-1>", on_in, add="+")

    # ---------------- 样式 ----------------
    def _init_style(self):
        st = ttk.Style()
        try:
            st.theme_use("clam")
        except Exception:
            pass
        st.configure("Treeview", background=C_CARD, fieldbackground=C_CARD,
                     foreground=C_TEXT, borderwidth=0, relief="flat",
                     lightcolor=C_CARD, darkcolor=C_CARD, bordercolor=C_CARD,
                     rowheight=ROW_HEIGHT, font=fnt(10))
        st.map("Treeview", background=[("selected", C_SEL_BG)],
               foreground=[("selected", C_SEL_FG)])
        st.configure("Treeview.Heading", background=C_TH_BG, foreground=C_TH_FG,
                     relief="flat", borderwidth=0, font=fnt(10, "bold"), padding=(8, 11))
        st.map("Treeview.Heading", background=[("active", C_TH_HOV)],
               foreground=[("active", C_TEXT)])
        st.configure("TNotebook", background=C_CARD, borderwidth=0, tabmargins=(2, 6, 2, 0))
        st.configure("TNotebook.Tab", background=C_TAB_BG, foreground=C_MUTED,
                     font=fnt(10), padding=(16, 9), borderwidth=0)
        st.map("TNotebook.Tab",
               background=[("selected", C_TAB_SEL), ("active", C_TAB_HOV)],
               foreground=[("selected", C_TEXT), ("active", C_TEXT)])
        st.configure("Accent.Horizontal.TProgressbar", troughcolor=C_CARD2, background=C_ACCENT,
                     bordercolor=C_CARD2, lightcolor=C_ACCENT, darkcolor=C_ACCENT, thickness=6)
        st.configure("TCombobox", fieldbackground=C_CARD2, background=C_CARD2,
                     foreground=C_TEXT, arrowcolor=C_MUTED, bordercolor=C_BORDER,
                     lightcolor=C_BORDER, darkcolor=C_BORDER, padding=(7, 5))
        st.map("TCombobox", fieldbackground=[("readonly", C_CARD2)],
               foreground=[("readonly", C_TEXT)],
               selectbackground=[("readonly", C_CARD2)],
               selectforeground=[("readonly", C_TEXT)])
        try:
            self.root.option_add("*TCombobox*Listbox*Background", C_CARD2)
            self.root.option_add("*TCombobox*Listbox*Foreground", C_TEXT)
            self.root.option_add("*TCombobox*Listbox*selectBackground", C_ACCENT)
            self.root.option_add("*TCombobox*Listbox*selectForeground", C_ON_ACCENT)
        except Exception:
            pass

    # ---------------- 顶部 ----------------
    def _build_header(self):
        hdr = tk.Frame(self.root, bg=C_HEADER)
        hdr.pack(fill="x")
        inner = tk.Frame(hdr, bg=C_HEADER)
        inner.pack(fill="x", padx=PAD_PAGE, pady=18)

        logo = tk.Frame(inner, bg=C_SOFT_BG, width=48, height=48)
        logo.pack(side="left")
        logo.pack_propagate(False)
        tk.Label(logo, text="PC", bg=C_SOFT_BG, fg=C_ACCENT,
                 font=fnt(14, "bold")).pack(expand=True)

        left = tk.Frame(inner, bg=C_HEADER)
        left.pack(side="left", padx=16)
        tk.Label(left, text=f"{APP_NAME}  {APP_NAME_EN}", bg=C_HEADER, fg=C_HEADER_TITLE,
                 font=fnt(19, "bold")).pack(anchor="w")
        tk.Label(left, text=f"{VERSION} · {APP_TAGLINE}",
                 bg=C_HEADER, fg=C_MUTED, font=fnt(10)).pack(anchor="w", pady=(4, 0))

        tools = tk.Frame(inner, bg=C_HEADER)
        tools.pack(side="right")
        self.btn_theme = mk_button(tools, "◐ 主题", self.toggle_theme, kind="ghost",
                                   padx=14, pady=8, font_size=9)
        self.btn_theme.pack(side="left", padx=(0, 8))
        self._sync_theme_button()
        self.btn_update = mk_button(tools, "⇩ 检查更新", self.check_update, kind="ghost",
                                    padx=14, pady=8, font_size=9)
        self.btn_update.pack(side="left")

        right = tk.Frame(inner, bg=C_HEADER)
        right.pack(side="right", padx=(0, 18))
        self.lbl_live = RChip(right, "行情状态：读取中", font_size=10)
        self.lbl_live.pack(anchor="e")
        tk.Label(right, text="ZOL 各平台商家实时报价", bg=C_HEADER, fg=C_SUBTLE,
                 font=fnt(9)).pack(anchor="e", pady=(6, 0))
        self.lbl_update = tk.Label(right, text="", bg=C_HEADER, fg=C_SUBTLE,
                                   font=fnt(9), anchor="e")
        self.lbl_update.pack(anchor="e", pady=(2, 0))

        tk.Frame(hdr, bg=C_HEAD_LINE, height=1).pack(fill="x")

    # ---------------- 左侧导航 ----------------
    def _build_nav(self, body):
        nav = tk.Frame(body, bg=C_PANEL, width=214)
        nav.pack(side="left", fill="y")
        nav.pack_propagate(False)
        tk.Frame(nav, bg=C_PANEL, height=16).pack()

        items = [("overview", "概览与评测", "◉"), ("prices", "实时行情", "▤"),
                 ("periphs", "我的外设", "▢"), ("plan", "升级方案", "✦"),
                 ("status", "装机进度", "◍"), ("db", "硬件数据库", "▦"),
                 ("tier", "硬件天梯", "▲"), ("perf", "性能评测", "◫")]
        for key, label, icon in items:
            b = NavButton(nav, label, lambda k=key: self.show_page(k), icon=icon)
            b.pack(fill="x", padx=10, pady=2)
            self.nav[key] = b

        spacer = tk.Frame(nav, bg=C_PANEL)
        spacer.pack(fill="both", expand=True)

        box = tk.Frame(nav, bg=C_CARD2, highlightbackground=C_NAVBOX_BORDER, highlightthickness=1)
        box.pack(fill="x", padx=12, pady=(0, 12))
        self.lbl_last = tk.Label(box, text="尚未检测本机配置", bg=C_CARD2, fg=C_MUTED,
                                 font=fnt(9), wraplength=158, justify="left", anchor="w")
        self.lbl_last.pack(anchor="w", padx=12, pady=(10, 11))

        tk.Label(nav, text="F5 刷行情 · Ctrl+R 出报告", bg=C_PANEL, fg=C_HINT,
                 font=fnt(9)).pack(anchor="w", padx=16, pady=(0, 3))
        tk.Label(nav, text="Ctrl+1~8 切页 · Ctrl+U 更新", bg=C_PANEL, fg=C_HINT,
                 font=fnt(9)).pack(anchor="w", padx=16, pady=(0, 3))
        tk.Label(nav, text="F1 帮助 · 单文件运行", bg=C_PANEL, fg=C_HINT,
                 font=fnt(9)).pack(anchor="w", padx=16, pady=(0, 7))
        tk.Label(nav, text="不写入程序目录 · 更新只换 exe", bg=C_PANEL, fg=C_FAINT2,
                 font=fnt(9)).pack(anchor="w", padx=16, pady=(0, 16))

    # ---------------- 页面容器 ----------------
    def _build_pages(self, body):
        self.cont = tk.Frame(body, bg=C_BG)
        self.cont.pack(side="left", fill="both", expand=True)

        self.pages["overview"] = self._page_overview()
        self.pages["prices"] = self._page_prices()
        self.pages["periphs"] = self._page_periphs()
        self.pages["plan"] = self._page_plan()
        self.pages["status"] = self._page_status()
        self.pages["db"] = self._page_db()
        self.pages["tier"] = self._page_tier()
        self.pages["perf"] = self._page_perf()

    def show_page(self, key):
        if key not in self.pages:
            return
        for k, p in self.pages.items():
            if k != key:
                p.pack_forget()
        self.pages[key].pack(fill="both", expand=True)
        for k, b in self.nav.items():
            b.set_active(k == key)
        self.current = key
        if key == "plan":
            self._update_plan_tab()
        elif key == "db" and getattr(self, "cfg", None):
            self._update_db_match_summary()
        elif key == "tier" and getattr(self, "tier_page", None):
            self.tier_page.on_show()
        elif key == "perf":
            self._update_perf_tab()

    def _page_shell(self, key, title, sub, parent=None):
        page = tk.Frame(parent or self.cont, bg=C_BG)
        head = tk.Frame(page, bg=C_BG)
        head.pack(fill="x", padx=PAD_PAGE, pady=(24, 8))
        tbox = tk.Frame(head, bg=C_BG)
        tbox.pack(side="left", fill="x", expand=True)
        tk.Label(tbox, text=title, bg=C_BG, fg=C_TEXT,
                 font=fnt(17, "bold")).pack(anchor="w")
        tk.Label(tbox, text=sub, bg=C_BG, fg=C_MUTED,
                 font=fnt(10)).pack(anchor="w", pady=(4, 0))
        # 动作按钮单独一行并右对齐：窗口被拖窄时（本机保存过 1078 宽）
        # 原来和标题挤在同一行会被裁掉，右边的按钮点不到
        acts = tk.Frame(page, bg=C_BG)
        acts.pack(anchor="e", padx=PAD_PAGE, pady=(0, 12))
        return page, acts

    def _card(self, parent):
        return RoundedCard(parent)

    def _stat(self, parent, label, bar=None):
        bar = bar or C_SUBTLE
        rc = RoundedCard(parent)
        inner = rc.inner
        v = tk.Label(inner, text="—", bg=C_CARD, fg=C_TEXT, font=fnt(19, "bold"), anchor="w")
        v.pack(anchor="w", padx=18, pady=(18, 0))
        lab = tk.Frame(inner, bg=C_CARD)
        lab.pack(anchor="w", padx=18, pady=(6, 16))
        tk.Frame(lab, bg=bar, width=8, height=8).pack(side="left", padx=(0, 8), pady=2)
        tk.Label(lab, text=label, bg=C_CARD, fg=C_MUTED, font=fnt(9), anchor="w").pack(side="left")
        return rc, v

    # ---------------- 页面1：概览 ----------------
    def _page_overview(self):
        page, acts = self._page_shell(
            "overview", "概览与评测", "一键检测本机配置，自动匹配升级方案并生成 HTML 报告")

        self.budget_var = tk.StringVar(value="不设限")
        self.usage_var = tk.StringVar(value="纯游戏")
        cb1 = ttk.Combobox(acts, textvariable=self.budget_var, width=9, state="readonly",
                           values=["3000以内", "5000以内", "8000以内", "不设限"])
        cb1.pack(side="left", padx=(0, 6))
        cb1.configure(font=fnt(9))
        cb2 = ttk.Combobox(acts, textvariable=self.usage_var, width=8, state="readonly",
                           values=["纯游戏", "AI生图", "生产力"])
        cb2.pack(side="left", padx=(0, 10))
        cb1.bind("<<ComboboxSelected>>", lambda e: self._on_filter_change())
        cb2.bind("<<ComboboxSelected>>", lambda e: self._on_filter_change())

        self.btn_detect = mk_button(acts, "一键检测并生成报告", self.do_all, kind="primary", padx=18)
        self.btn_detect.pack(side="left")

        stats = tk.Frame(page, bg=C_BG)
        stats.pack(fill="x", padx=PAD_PAGE, pady=(0, GAP_CARD))
        for i in range(4):
            stats.columnconfigure(i, weight=1, uniform="s")
        self.stat_bottleneck = self._stat(stats, "最大短板", bar=C_ACCENT2)
        self.stat_bottleneck[0].grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        self.stat_score = self._stat(stats, "核心平均评分", bar=C_MID)
        self.stat_score[0].grid(row=0, column=1, sticky="nsew", padx=(0, 12))
        self.stat_gpu = self._stat(stats, "显卡显存", bar=C_SUBTLE)
        self.stat_gpu[0].grid(row=0, column=2, sticky="nsew", padx=(0, 12))
        self.stat_psu = self._stat(stats, "电源上限", bar=C_SUBTLE)
        self.stat_psu[0].grid(row=0, column=3, sticky="nsew")

        syscard = self._card(page)
        syscard.pack(fill="x", padx=PAD_PAGE, pady=(0, GAP_CARD))
        sysrow = tk.Frame(syscard.inner, bg=C_CARD)
        sysrow.pack(fill="x", padx=PAD_CARD, pady=(11, 11))
        self.lbl_sysinfo = tk.Label(sysrow, text="系统与驱动信息读取中…", bg=C_CARD,
                                    fg=C_MUTED, font=fnt(9), anchor="w", justify="left")
        self.lbl_sysinfo.pack(side="left")
        self.lbl_driver_warn = tk.Label(sysrow, text="", bg=C_CARD, fg=C_ACCENT2,
                                        font=fnt(9, "bold"), anchor="w")
        self.lbl_driver_warn.pack(side="left", padx=(14, 0))
        syscard.bind("<Configure>", lambda e: self.lbl_sysinfo.configure(
            wraplength=max(360, e.width - 90)), add="+")

        card = self._card(page)
        card.pack(fill="both", expand=True, padx=PAD_PAGE, pady=(0, GAP_CARD))
        bar = tk.Frame(card.inner, bg=C_CARD)
        bar.pack(fill="x", padx=4, pady=(10, 0))
        tk.Label(bar, text="硬件分项评测", bg=C_CARD, fg=C_TEXT,
                 font=fnt(11, "bold")).pack(side="left", padx=12, pady=4)
        self.lbl_summary = tk.Label(bar, text="正在读取本机配置…", bg=C_CARD,
                                    fg=C_MUTED, font=fnt(9))
        self.lbl_summary.pack(side="left", padx=10)
        self.lbl_db_hint_ov = tk.Label(bar, text="", bg=C_CARD, fg=C_MUTED,
                                       font=fnt(9), anchor="e")
        self.lbl_db_hint_ov.pack(side="right", padx=10)

        self.hw_area = tk.Frame(card.inner, bg=C_CARD)
        self.hw_area.pack(fill="both", expand=True, padx=PAD_TABLE, pady=(6, 14))
        cols = ("part", "model", "score", "note")
        self.tree_hw = ttk.Treeview(self.hw_area, columns=cols, show="headings",
                                    style="Treeview", selectmode="browse")
        self._fit_columns(self.tree_hw, [
            ("part", "部件", 124, 0, "w"),
            ("model", "型号 / 规格", 240, 2.2, "w"),
            ("score", "评分", 58, 0, "center"),
            ("note", "评语", 230, 1.7, "w"),
        ])
        self.tree_hw.pack(fill="both", expand=True)
        for c in ("good", "mid", "warn", "bad", "muted"):
            self.tree_hw.tag_configure(c, foreground={"good": C_GREEN, "mid": C_MID,
                                                      "warn": C_ACCENT2, "bad": C_RED,
                                                      "muted": C_MUTED}[c])
        self.tree_hw.tag_configure("z0", background=C_CARD)
        self.tree_hw.tag_configure("z1", background=C_ROW_ALT)
        self._wire_tree(self.tree_hw,
                        lambda v: f"{v[0]}：{v[1]}" + (f"（{v[2]} 分）{v[3]}" if len(v) > 2 else ""),
                        "评测行")
        self.hw_empty = tk.Label(self.hw_area, text="正在自动读取本机硬件信息，请稍候…",
                                 bg=C_CARD, fg=C_MUTED, font=fnt(10))
        self.hw_empty.place(relx=0.5, rely=0.45, anchor="center")

        foot = tk.Frame(page, bg=C_BG)
        foot.pack(fill="x", padx=PAD_PAGE, pady=(0, 20))
        self.btn_save = mk_button(foot, "保存报告副本", self.save_report, kind="ghost")
        self.btn_save.configure(state="disabled")
        self.btn_save.pack(side="left", padx=(0, 8))
        self.btn_open = mk_button(foot, "打开报告", self.open_report, kind="ghost")
        self.btn_open.configure(state="disabled")
        self.btn_open.pack(side="left", padx=(0, 8))
        mk_button(foot, "复制配置", self.copy_config, kind="ghost").pack(side="left", padx=(0, 8))
        mk_button(foot, "购物清单", self.copy_shopping_list, kind="ghost").pack(side="left", padx=(0, 8))
        mk_button(foot, "数据目录", self.open_data_dir, kind="ghost").pack(side="left", padx=(0, 8))
        mk_button(foot, "使用说明", self.show_help, kind="soft").pack(side="right")
        return page

    def _on_filter_change(self):
        """切换预算/用途后立即重算方案页（不再需要重新检测）"""
        if getattr(self, "cfg", None):
            self._update_plan_tab()

    # ---------------- 页面2：行情 ----------------
    def _page_prices(self):
        page, acts = self._page_shell(
            "prices", "实时行情",
            "ZOL 商家报价 + 淘宝/京东登录后的实时零售价，抓取失败自动回退内置基线")
        self.btn_stop = mk_button(acts, "停止抓取", self.stop_live, kind="ghost", padx=12)
        self.btn_stop.pack(side="left", padx=(0, 8))
        self.btn_stop.configure(state="disabled")
        self.btn_login_tb = mk_button(acts, "登录淘宝", lambda: self.do_login("taobao"),
                                      kind="ghost", padx=12)
        self.btn_login_tb.pack(side="left", padx=(0, 8))
        self.btn_login_jd = mk_button(acts, "登录京东", lambda: self.do_login("jd"),
                                      kind="ghost", padx=12)
        self.btn_login_jd.pack(side="left", padx=(0, 8))
        self.btn_refresh = mk_button(acts, "刷新实时行情", self.do_refresh, kind="soft")
        self.btn_refresh.pack(side="left")

        card = self._card(page)
        card.pack(fill="both", expand=True, padx=PAD_PAGE, pady=(0, 20))
        self.lbl_price_meta = tk.Label(card.inner, text="行情加载中…", bg=C_CARD, fg=C_MUTED,
                                       font=fnt(9), anchor="w")
        self.lbl_price_meta.pack(fill="x", padx=PAD_CARD, pady=(12, 2))

        # 筛选条：分类 / 只看实时价 / 关键字 + 导出与历史价。
        # 以前只能整表翻，五百多项很难定位；导出放在这里也避免顶栏按钮挤成一排被裁
        filterbar = tk.Frame(card.inner, bg=C_CARD)
        filterbar.pack(fill="x", padx=PAD_CARD, pady=(0, 4))
        tk.Label(filterbar, text="分类", bg=C_CARD, fg=C_MUTED, font=fnt(9)).pack(side="left")
        self.price_cat_var = tk.StringVar(value="全部")
        self.cb_price_cat = ttk.Combobox(filterbar, textvariable=self.price_cat_var,
                                         width=9, state="readonly", values=["全部"])
        self.cb_price_cat.pack(side="left", padx=(6, 12))
        self.cb_price_cat.bind("<<ComboboxSelected>>", lambda e: self._update_prices_tab())
        self.price_live_only_var = tk.BooleanVar(value=False)
        tk.Checkbutton(filterbar, text="只看有实时价", variable=self.price_live_only_var,
                       command=self._update_prices_tab, bg=C_CARD, fg=C_MUTED,
                       selectcolor=C_CARD2, activebackground=C_CARD,
                       activeforeground=C_TEXT, font=fnt(9),
                       highlightthickness=0, bd=0).pack(side="left", padx=(0, 12))
        self.price_kw_var = tk.StringVar()
        kw = tk.Entry(filterbar, textvariable=self.price_kw_var, bg=C_CARD2, fg=C_TEXT,
                      insertbackground=C_TEXT, relief="flat", font=fnt(9), width=16)
        kw.pack(side="left", ipady=4, padx=(0, 6))
        self._placeholder(kw, self.price_kw_var, self.PRICE_KW_PH)
        kw.bind("<KeyRelease>", lambda e: self._update_prices_tab())
        tk.Label(filterbar, text="排序", bg=C_CARD, fg=C_MUTED, font=fnt(9)).pack(side="left", padx=(0, 4))
        import page_actions
        self.price_sort_var = tk.StringVar(value="默认")
        cb_sort = ttk.Combobox(filterbar, textvariable=self.price_sort_var, width=9,
                               state="readonly", values=list(page_actions.PRICE_SORTS))
        cb_sort.pack(side="left", padx=(0, 8))
        cb_sort.bind("<<ComboboxSelected>>", lambda e: self._update_prices_tab())
        mk_button(filterbar, "导出 CSV", self.export_prices_csv,
                  kind="ghost", font_size=9).pack(side="left", padx=(6, 6))
        mk_button(filterbar, "历史价", self.show_price_history,
                  kind="ghost", font_size=9).pack(side="left")
        self.lbl_price_filter = tk.Label(filterbar, text="", bg=C_CARD, fg=C_FAINT,
                                         font=fnt(8), anchor="e")
        self.lbl_price_filter.pack(side="right")

        cols = ("cat", "name", "cur", "trend", "source")
        self.tree_prices = ttk.Treeview(card.inner, columns=cols, show="headings",
                                        style="Treeview", selectmode="browse")
        self._fit_columns(self.tree_prices, [
            ("cat", "分类", 64, 0, "w"),
            ("name", "型号", 170, 1.5, "w"),
            ("cur", "现价", 70, 0.3, "e"),
            ("trend", "涨跌", 54, 0.2, "center"),
            ("source", "来源", 190, 2.4, "w"),
        ])
        self.tree_prices.pack(fill="both", expand=True, padx=PAD_TABLE, pady=(6, 14))
        self.tree_prices.tag_configure("catrow", background=C_CAT_ROW, foreground=C_ACCENT)
        self.tree_prices.tag_configure("up", foreground=C_RED)
        self.tree_prices.tag_configure("down", foreground=C_GREEN)
        self.tree_prices.tag_configure("flat", foreground=C_FLAT)
        self.tree_prices.tag_configure("z0", background=C_CARD)
        self.tree_prices.tag_configure("z1", background=C_ROW_ALT)
        self._wire_tree(self.tree_prices,
                        lambda v: (f"{v[1]} 现价 {v[2]} {v[3]}（{v[4]}）"
                                   if len(v) > 4 and v[1] and v[2] else ""),
                        "行情行")
        self.tree_prices.bind("<Double-1>", lambda e: self._price_open_selected())
        self._price_rows = {}
        return page

    # ---------------- 页面3：外设 ----------------
    def _page_periphs(self):
        page, acts = self._page_shell(
            "periphs", "我的外设", "电源 / 散热 / 机箱 / 显示器等系统检测不到的部件，手动维护")
        mk_button(acts, "批量粘贴导入", self.import_peripherals_by_paste,
                  kind="primary").pack(side="left", padx=(0, 8))
        mk_button(acts, "编辑外设", self.edit_peripherals, kind="soft").pack(side="left", padx=(0, 8))
        mk_button(acts, "导出 CSV", self.export_periphs_csv, kind="ghost").pack(side="left")

        card = self._card(page)
        card.pack(fill="both", expand=True, padx=PAD_PAGE, pady=(0, 20))
        cols = ("part", "model", "spec", "score", "note")
        self.tree_pe = ttk.Treeview(card.inner, columns=cols, show="headings",
                                    style="Treeview", selectmode="browse")
        self._fit_columns(self.tree_pe, [
            ("part", "部件", 104, 0, "w"),
            ("model", "型号", 160, 1.2, "w"),
            ("spec", "规格", 170, 1.3, "w"),
            ("score", "评分", 54, 0, "center"),
            ("note", "备注", 200, 1.6, "w"),
        ])
        self.tree_pe.pack(fill="both", expand=True, padx=PAD_TABLE, pady=(6, 14))
        self.tree_pe.tag_configure("z0", background=C_CARD)
        self.tree_pe.tag_configure("z1", background=C_ROW_ALT)
        self._wire_tree(self.tree_pe,
                        lambda v: f"{v[0]}：{v[1]} {v[2]}",
                        "外设行")
        return page

    def _page_plan(self):
        page, acts = self._page_shell(
            "plan", "升级方案", "按当前短板与电源约束给出可选方案，并附整机推荐配置单")
        mk_button(acts, "联网刷新报价", self.refresh_plan_prices, kind="soft").pack(side="left", padx=(0, 8))
        mk_button(acts, "复制购物清单", self.copy_shopping_list, kind="ghost").pack(side="left", padx=(0, 8))
        mk_button(acts, "导出方案", self.export_plan_markdown, kind="ghost").pack(side="left", padx=(0, 8))
        mk_button(acts, "重新生成报告", self.do_all, kind="primary").pack(side="left")

        self.lbl_plan_meta = tk.Label(page, text="", bg=C_BG, fg=C_FAINT, font=fnt(8),
                                      anchor="w", justify="left", wraplength=1000)
        self.lbl_plan_meta.pack(fill="x", padx=PAD_PAGE, pady=(0, 6))

        self.scroll_plan = ScrollFrame(page, bg=C_BG)
        self.scroll_plan.pack(fill="both", expand=True, padx=PAD_PAGE, pady=(0, 20))
        self.plan_host = self.scroll_plan.body
        self._plan_placeholder()
        return page

    def _plan_placeholder(self):
        for w in self.plan_host.winfo_children():
            w.destroy()
        tk.Label(self.plan_host, text="尚未检测配置\n\n请在「概览与评测」点「一键检测并生成报告」",
                 bg=C_BG, fg=C_MUTED, font=fnt(10), justify="center").pack(pady=60)

    def _page_status(self):
        page, acts = self._page_shell(
            "status", "装机进度", "每个部件的使用状态与色标，一眼看出还差什么")
        mk_button(acts, "设置状态", self.set_status_selected, kind="soft").pack(side="left", padx=(0, 8))
        mk_button(acts, "导出 CSV", self.export_status_csv, kind="ghost").pack(side="left")
        self.status_chips = tk.Frame(page, bg=C_BG)
        self.status_chips.pack(fill="x", padx=PAD_PAGE, pady=(0, GAP_CARD))
        self.chip_labels = {}
        self.status_filter = None
        for i, k in enumerate(("使用中", "在役", "已装机", "待装机", "已退役", "备用")):
            lb = RChip(self.status_chips, f"{k} 0",
                       on_click=lambda key=k: self._status_chip_click(key))
            lb.pack(side="left", padx=(0, 10))
            self.chip_labels[k] = lb
        self.lbl_status_hint = tk.Label(self.status_chips, text="点色标可筛选 · 双击行可改外设状态",
                                        bg=C_BG, fg=C_FAINT, font=fnt(8), anchor="e")
        self.lbl_status_hint.pack(side="right")

        card = self._card(page)
        card.pack(fill="both", expand=True, padx=PAD_PAGE, pady=(0, 20))
        cols = ("part", "model", "status")
        self.tree_status = ttk.Treeview(card.inner, columns=cols, show="headings",
                                        style="Treeview", selectmode="browse")
        self._fit_columns(self.tree_status, [
            ("part", "部件", 120, 0, "w"),
            ("model", "型号 / 规格", 380, 2.6, "w"),
            ("status", "状态", 120, 0, "center"),
        ])
        self.tree_status.pack(fill="both", expand=True, padx=PAD_TABLE, pady=(6, 14))
        self.tree_status.tag_configure("live", foreground=C_GREEN)
        self.tree_status.tag_configure("wait", foreground=C_ACCENT2)
        self.tree_status.tag_configure("gone", foreground=C_FAINT)
        self.tree_status.tag_configure("spare", foreground=C_ACCENT)
        self.tree_status.tag_configure("z0", background=C_CARD)
        self.tree_status.tag_configure("z1", background=C_ROW_ALT)
        self._wire_tree(self.tree_status,
                        lambda v: f"{v[0]}：{v[1]}（{v[2]}）" if len(v) > 2 else f"{v[0]}：{v[1]}",
                        "部件行")
        self.tree_status.bind("<Double-1>", lambda e: self.set_status_selected())
        return page

    # ---------------- 页面6：硬件数据库 ----------------
    def _hwdb(self):
        import hardware_db
        return hardware_db

    def _hwdb_path(self):
        """优先使用用户目录副本；首次运行从随包库复制，旧版自动迁移。

        这样程序升级替换随包 data/hardware.db 时，不会覆盖用户已增补的数据；
        程序目录仍保持"运行期零文件"。
        """
        db = self._hwdb()
        user = os.path.join(APP_DATA_DIR, "hardware.db")
        try:
            if os.path.exists(user):
                db.migrate(user)
                self._ensure_benchmark_data(user)
                return user
            bundled = resource_path(os.path.join("data", "hardware.db"))
            os.makedirs(APP_DATA_DIR, exist_ok=True)
            if os.path.exists(bundled):
                tmp = user + ".tmp"
                shutil.copy2(bundled, tmp)
                os.replace(tmp, user)
                db.migrate(user)
                self._ensure_benchmark_data(user)
                return user
            seed = resource_path(os.path.join("scripts", "hardware_db", "seed_data.json"))
            if os.path.exists(seed):
                db.build_database(user, seed)
                self._ensure_benchmark_data(user)
                return user
        except Exception:
            LOG.exception("硬件数据库初始化失败，回退随包只读库")
        return resource_path(os.path.join("data", "hardware.db"))

    def _ensure_benchmark_data(self, user_db):
        """把随包正式基准数据增量补进用户库；只增不改，已存在同键成绩跳过。"""
        payload = resource_path(os.path.join("data", "benchmarks_pcdev004.json"))
        if not os.path.exists(payload):
            return
        try:
            db = self._hwdb()
            result = db.benchmark_import.import_file(user_db, payload)
            if result.get("inserted"):
                LOG.info("基准数据增量导入 %d 条", result["inserted"])
        except Exception:
            LOG.exception("基准数据增量导入失败，保留用户库现状")

    def _page_db(self):
        page, acts = self._page_shell(
            "db", "硬件数据库",
            "CPU/GPU 规格与基准成绩分表存储；来源可追溯，暂无数据不代表性能较差")
        mk_button(acts, "匹配本机配置", self._db_match_local, kind="soft").pack(side="left", padx=(0, 8))
        mk_button(acts, "比较选中成绩", self._db_compare_selected, kind="ghost").pack(side="left", padx=(0, 8))
        mk_button(acts, "复制型号", self.copy_db_models, kind="ghost").pack(side="left", padx=(0, 8))
        mk_button(acts, "导出 CSV", self.export_db_csv, kind="ghost").pack(side="left")

        top = tk.Frame(page, bg=C_BG)
        top.pack(fill="x", padx=PAD_PAGE, pady=(0, 12))
        self.db_search_var = tk.StringVar()
        ent = tk.Entry(top, textvariable=self.db_search_var, bg=C_CARD2, fg=C_TEXT,
                       insertbackground=C_TEXT, relief="flat", font=fnt(11))
        ent.pack(side="left", fill="x", expand=True, ipady=7, padx=(0, 8))
        ent.bind("<Return>", lambda e: self._db_search())
        self.DB_PH = "搜索型号：如 12400F、RTX 4060、B760M"
        self._placeholder(ent, self.db_search_var, self.DB_PH)
        self.db_cat_var = tk.StringVar(value="全部")
        cb = ttk.Combobox(top, textvariable=self.db_cat_var, width=7, state="readonly",
                         values=["全部", "CPU", "GPU"])
        cb.pack(side="left", padx=(0, 8))
        mk_button(top, "搜索", self._db_search, kind="primary").pack(side="left")
        self.lbl_db_status = tk.Label(page, text="", bg=C_BG, fg=C_MUTED, font=fnt(9),
                                      anchor="w")
        self.lbl_db_status.pack(fill="x", padx=PAD_PAGE, pady=(0, 6))

        card = self._card(page)
        card.pack(fill="both", expand=True, padx=PAD_PAGE, pady=(0, 20))
        self.lbl_db_match = tk.Label(card.inner, text="", bg=C_CARD, fg=C_MUTED, font=fnt(9),
                                     anchor="w", justify="left", wraplength=900)
        self.lbl_db_match.pack(fill="x", padx=PAD_CARD, pady=(12, 6))

        cols = ("model", "vendor", "cat", "status", "hid")
        self.tree_db = ttk.Treeview(card.inner, columns=cols, show="headings", height=5,
                                    style="Treeview", selectmode="extended")
        self._fit_columns(self.tree_db, [
            ("model", "型号", 210, 1.4, "w"), ("vendor", "厂商", 80, 0.2, "w"),
            ("cat", "类别", 55, 0, "center"), ("status", "数据状态", 100, 0, "center"),
            ("hid", "数据库 ID", 260, 1.2, "w"),
        ])
        self.tree_db.pack(fill="x", padx=PAD_TABLE, pady=(2, 8))
        self.db_empty = tk.Label(card.inner, text="还没有载入数据：输入型号搜索，或点右上角「匹配本机配置」",
                                 bg=C_CARD, fg=C_MUTED, font=fnt(10))
        self.db_empty.place(in_=self.tree_db, relx=0.5, rely=0.5, anchor="center")
        self.tree_db.bind("<<TreeviewSelect>>", lambda e: self._db_show_selected())
        self.tree_db.tag_configure("z0", background=C_CARD)
        self.tree_db.tag_configure("z1", background=C_ROW_ALT)

        self.txt_db = tk.Text(card, height=7, bg=C_CARD2, fg=C_TEXT, relief="flat",
                              font=fnt(10), wrap="char", padx=14, pady=10, spacing1=3)
        self.txt_db.pack(fill="both", expand=True, padx=PAD_TABLE, pady=(0, 8))
        self.txt_db.configure(state="disabled")
        self._db_set_text("选中上方型号后，这里显示规格、来源与缺失字段；"
                          "右侧可切换基准软件查看已收录成绩。")
        self.txt_db.configure(fg=C_MUTED)

        benchbar = tk.Frame(card, bg=C_CARD)
        benchbar.pack(fill="x", padx=PAD_TABLE, pady=(0, 4))
        tk.Label(benchbar, text="基准成绩（同一硬件可多条；不同软件不合并）", bg=C_CARD,
                 fg=C_TEXT, font=fnt(10, "bold")).pack(side="left")
        self.db_bench_var = tk.StringVar()
        self._db_bench_map = {}
        self.cb_db_bench = ttk.Combobox(benchbar, textvariable=self.db_bench_var, width=22,
                                        state="readonly", values=[])
        self.cb_db_bench.pack(side="right")

        cols2 = ("bench", "item", "score", "type", "platform", "source")
        self.tree_bench = ttk.Treeview(card, columns=cols2, show="headings", height=4,
                                       style="Treeview", selectmode="browse")
        self._fit_columns(self.tree_bench, [
            ("bench", "基准", 150, 1.0, "w"), ("item", "项目", 80, 0.3, "w"),
            ("score", "分数", 70, 0, "e"), ("type", "类型", 80, 0, "center"),
            ("platform", "平台/条件", 260, 1.4, "w"), ("source", "来源", 220, 1.2, "w"),
        ])
        self.tree_bench.pack(fill="x", padx=PAD_TABLE, pady=(2, 14))
        self.tree_bench.tag_configure("z0", background=C_CARD)
        self.tree_bench.tag_configure("z1", background=C_ROW_ALT)
        self._db_load_benchmarks()
        return page

    # ---------------- 页面：硬件天梯（六类榜单 + 对比 + 收藏 + 价格快照提醒） ----------------
    def _page_tier(self):
        if _TierPage is None:
            page, acts = self._page_shell("tier", "硬件天梯", "天梯模块未能加载")
            tk.Label(page, text="天梯模块加载失败：" + (TIER_IMPORT_ERROR or "未知原因"),
                     bg=C_BG, fg=C_RED, font=fnt(9), wraplength=760,
                     justify="left").pack(anchor="w", padx=26, pady=18)
            return page
        try:
            self.tier_page = _TierPage(self.cont, self)
            return self.tier_page.frame
        except Exception as exc:
            LOG.exception("天梯页构建失败")
            page, acts = self._page_shell("tier", "硬件天梯", "天梯页构建失败")
            tk.Label(page, text="天梯页构建失败：%s: %s" % (type(exc).__name__, exc),
                     bg=C_BG, fg=C_RED, font=fnt(9), wraplength=760,
                     justify="left").pack(anchor="w", padx=26, pady=18)
            return page

    # ---------------- 页面7：性能评测 ----------------
    def _page_perf(self):
        outer = tk.Frame(self.cont, bg=C_BG)
        canvas = tk.Canvas(outer, bg=C_BG, highlightthickness=0, bd=0)
        vbar = slim_scroll(outer, "vertical", canvas.yview)
        canvas.configure(yscrollcommand=vbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        vbar.pack(side="right", fill="y")
        inner = tk.Frame(canvas, bg=C_BG)
        win = canvas.create_window((0, 0), window=inner, anchor="nw")
        self.perf_canvas = canvas

        def _sync(_e=None):
            canvas.configure(scrollregion=canvas.bbox("all"))

        def _width(e):
            canvas.itemconfigure(win, width=e.width)
            _sync()

        def _wheel(e):
            canvas.yview_scroll(int(-1 * (e.delta / 120)), "units")

        inner.bind("<Configure>", _sync)
        canvas.bind("<Configure>", _width)
        canvas.bind("<Enter>", lambda e: canvas.bind_all("<MouseWheel>", _wheel))
        canvas.bind("<Leave>", lambda e: canvas.unbind_all("<MouseWheel>"))

        page, acts = self._page_shell(
            "perf", "性能评测",
            "CPU/GPU 分项目评估 + 规则型瓶颈分析；无正式成绩保持未知，不用规格推算代替实测",
            parent=inner)
        page.pack(fill="x")

        self.perf_resolution_var = tk.StringVar(value="2560×1440")
        cb1 = ttk.Combobox(acts, textvariable=self.perf_resolution_var, width=11,
                           state="readonly", values=["1920×1080", "2560×1440", "3840×2160"])
        cb1.pack(side="left", padx=(0, 6))
        cb1.bind("<<ComboboxSelected>>", lambda e: self._update_perf_tab())
        self.perf_usage_var = tk.StringVar(value="游戏")
        cb2 = ttk.Combobox(acts, textvariable=self.perf_usage_var, width=10,
                           state="readonly",
                           values=["日常办公", "多任务办公", "游戏", "视频剪辑",
                                   "三维设计", "AI 创作与推理"])
        cb2.pack(side="left", padx=(0, 8))
        cb2.bind("<<ComboboxSelected>>", lambda e: self._update_perf_tab())
        mk_button(acts, "联网刷新基准", self.refresh_bench_online, kind="soft").pack(side="left", padx=(0, 8))
        mk_button(acts, "刷新评估", self._update_perf_tab, kind="soft").pack(side="left", padx=(0, 8))
        mk_button(acts, "复制结论", self.copy_perf_summary, kind="ghost").pack(side="left", padx=(0, 8))
        mk_button(acts, "去硬件数据库", lambda: self.show_page("db"), kind="ghost").pack(side="left")

        card = self._card(page)
        card.pack(fill="x", padx=PAD_PAGE, pady=(0, GAP_CARD))
        self.lbl_perf_summary = tk.Label(
            card.inner, text="尚未检测本机配置。请先在「概览与评测」页点击检测。",
            bg=C_CARD, fg=C_MUTED, font=fnt(10), anchor="w", justify="left",
            wraplength=880)
        self.lbl_perf_summary.pack(fill="x", padx=PAD_CARD, pady=(12, 4))
        self.lbl_perf_complete = tk.Label(
            card.inner, text="", bg=C_CARD, fg=C_MUTED, font=fnt(9), anchor="w", justify="left")
        self.lbl_perf_complete.pack(fill="x", padx=PAD_CARD, pady=(0, 4))
        self.lbl_perf_data = tk.Label(
            card.inner, text="基准数据：尚未读取", bg=C_CARD, fg=C_FAINT, font=fnt(8),
            anchor="w", justify="left", wraplength=880)
        self.lbl_perf_data.pack(fill="x", padx=PAD_CARD, pady=(0, 10))
        tk.Frame(card.inner, bg=C_BORDER, height=1).pack(fill="x", padx=PAD_TABLE, pady=(0, 6))
        tk.Label(card.inner, text="分项目成绩与相对位置（同 benchmark + 同版本内比较）",
                 bg=C_CARD, fg=C_TEXT, font=fnt(10, "bold")).pack(anchor="w", padx=PAD_CARD, pady=(4, 4))
        cols = ("cat", "item", "score", "pos")
        self.tree_perf = ttk.Treeview(card.inner, columns=cols, show="headings", height=4,
                                      style="Treeview", selectmode="browse")
        self._fit_columns(self.tree_perf, [
            ("cat", "类别", 45, 0, "center"), ("item", "项目", 110, 0.6, "w"),
            ("score", "成绩 / 单位", 120, 0.2, "e"),
            ("pos", "相对位置（样本 · 超过比例 · 与最佳差距 · 可信度）", 360, 1.4, "w"),
        ])
        self.tree_perf.pack(fill="x", padx=PAD_TABLE, pady=(2, 12))
        self.tree_perf.tag_configure("z0", background=C_CARD)
        self.tree_perf.tag_configure("z1", background=C_ROW_ALT)
        self.tree_perf.tag_configure("unknown", foreground=C_ACCENT2)

        tk.Label(card.inner, text="基准来源与测试口径（只列本次实际使用的项目）",
                 bg=C_CARD, fg=C_TEXT, font=fnt(10, "bold")).pack(anchor="w", padx=PAD_CARD, pady=(4, 4))
        self.txt_perf_source = tk.Text(card.inner, height=2, width=1, bg=C_CARD2, fg=C_MUTED, relief="flat",
                                       font=fnt(9), wrap="char", padx=10, pady=6)
        sb2 = slim_scroll(card.inner, "vertical", self.txt_perf_source.yview)
        self.txt_perf_source.configure(yscrollcommand=sb2.set)
        sb2.pack(side="right", fill="y", padx=(0, PAD_TABLE), pady=(0, 10))
        self.txt_perf_source.pack(fill="x", padx=PAD_TABLE, pady=(2, 10))
        self.txt_perf_source.configure(state="disabled")

        split = tk.Frame(page, bg=C_BG)
        split.pack(fill="x", padx=PAD_PAGE, pady=(0, 20))
        split.grid_rowconfigure(0, weight=1)
        split.grid_columnconfigure(0, weight=3)
        split.grid_columnconfigure(1, weight=2)

        left = self._card(split)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        tk.Label(left.inner, text="瓶颈分析（结论 / 依据 / 来源 / 可信度 / 误判条件）",
                 bg=C_CARD, fg=C_TEXT, font=fnt(10, "bold")).pack(anchor="w", padx=PAD_CARD, pady=(12, 4))
        self.txt_perf_bottle = tk.Text(left.inner, height=8, width=1, bg=C_CARD2, fg=C_TEXT, relief="flat",
                                       font=fnt(9), wrap="char", padx=10, pady=8)
        sb1 = slim_scroll(left.inner, "vertical", self.txt_perf_bottle.yview)
        self.txt_perf_bottle.configure(yscrollcommand=sb1.set)
        sb1.pack(side="right", fill="y", padx=(0, PAD_TABLE), pady=(0, 12))
        self.txt_perf_bottle.pack(fill="both", expand=True, padx=PAD_TABLE, pady=(2, 12))
        self.txt_perf_bottle.configure(state="disabled")

        right = tk.Frame(split, bg=C_BG)
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_rowconfigure(0, weight=1)
        right.grid_columnconfigure(0, weight=1)

        scard = self._card(right)
        scard.grid(row=0, column=0, sticky="nsew")
        tk.Label(scard.inner, text="适用场景（初步参考，不能证明具体软件体验）", bg=C_CARD,
                 fg=C_TEXT, font=fnt(9, "bold")).pack(anchor="w", padx=PAD_CARD, pady=(12, 4))
        cols2 = ("name", "fit")
        self.tree_perf_scene = ttk.Treeview(scard.inner, columns=cols2, show="headings", height=4,
                                            style="Treeview", selectmode="browse")
        self._fit_columns(self.tree_perf_scene, [
            ("name", "场景", 100, 0, "w"), ("fit", "判断", 220, 1.0, "w"),
        ])
        self.tree_perf_scene.pack(fill="both", expand=True, padx=PAD_TABLE, pady=(2, 6))
        self.tree_perf_scene.tag_configure("z0", background=C_CARD)
        self.tree_perf_scene.tag_configure("z1", background=C_ROW_ALT)
        self.tree_perf_scene.bind("<<TreeviewSelect>>", lambda e: self._perf_scene_detail())
        self.lbl_perf_scene_detail = tk.Label(scard.inner, text="", bg=C_CARD, fg=C_MUTED,
                                              font=fnt(9), anchor="w", justify="left",
                                              wraplength=340)
        self.lbl_perf_scene_detail.pack(fill="x", padx=PAD_TABLE, pady=(0, 10))

        return outer

    def _perf_set_text(self, widget, text):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        widget.configure(state="disabled")

    def _perf_family_rows(self, result):
        rows = []
        for fam in result.get("families", []):
            p = fam.get("primary")
            if not p:
                rows.append((result.get("category", "").upper(), fam.get("label", ""),
                             "未知", "—"))
                continue
            st = p.get("stats")
            conf = p.get("confidence", "unknown")
            score = "%.0f %s" % (p["my_score"], p.get("unit", "")) if p.get("my_score") is not None else "未知"
            if st:
                pos = "第 %d/%d ｜ 超 %.1f%% ｜ 差 %+.1f%%" % (
                    st["rank"], st["sample_size"], st["beat_pct"], st["gap_to_best_pct"])
            else:
                pos = "样本不足（%d 款）" % p.get("sample_size", 0)
            flag = "unknown" if conf == "unknown" else ""
            conf_txt = {"high": "高", "medium": "中", "low": "低"}.get(conf, "未知")
            rows.append((result.get("category", "").upper(), fam.get("label", ""), score,
                         pos + " ｜ " + conf_txt, flag))
        return rows

    def _bench_live_cache(self):
        """在线基准缓存：只在首次读盘，之后用内存里的最新结果。"""
        if not hasattr(self, "_bench_live"):
            try:
                import bench_live
                self._bench_live = bench_live.load()
            except Exception:
                LOG.debug("在线基准缓存读取失败", exc_info=True)
                self._bench_live = None
        return self._bench_live

    def _perf_data_text(self, hdb, path, live):
        """评测页的「数据时效」一行：本机库采集日期 + 在线刷新时间与失败清单。"""
        try:
            dates = hdb.perf_eval.data_dates(path)
        except Exception:
            dates = {}
        base = "基准库 %s（%d 条 passmark 成绩）" % (dates.get("max") or "日期未知",
                                                     dates.get("count") or 0)
        if isinstance(live, dict) and live.get("at"):
            try:
                import bench_live
                online = bench_live.summary_text(live)
            except Exception:
                online = "在线基准 %s" % live.get("at")
            errs = live.get("errors") or []
            detail = ""
            if errs:
                detail = "｜未更新原因：" + "；".join(
                    "%s（%s）" % (e.get("model", ""), e.get("reason", "")) for e in errs[:3])
            return ("基准数据：%s｜%s%s　（PassMark 公开聚合值，联网刷新只替代同项目成绩，"
                    "不替代本机实测）" % (base, online, detail))
        return ("基准数据：%s｜尚未联网刷新，点右上「联网刷新基准」可取最新公开值"
                "（需要网络，约 20 秒）" % base)

    def refresh_bench_online(self):
        """联网刷新基准：抓 PassMark 公开汇总值，覆盖同项目同型号分数的内存副本。"""
        if getattr(self, "_bench_busy", False):
            return
        if not getattr(self, "cfg", None):
            self.set_status("尚未检测本机配置，先检测再刷新基准")
            return
        self._bench_busy = True
        self._progress_show(indeterminate=False, text="正在联网刷新基准（PassMark 公开汇总值）…")
        try:
            self.progress["maximum"] = 1
            self.progress["value"] = 0
        except Exception:
            pass
        threading.Thread(target=self._bench_worker, daemon=True).start()

    def _bench_status(self, i, n, model):
        self.set_status("正在联网刷新基准 %d/%d：%s" % (i, n, model))
        try:
            self.progress["maximum"] = max(n, 1)
            self.progress["value"] = i
        except Exception:
            pass

    def _bench_worker(self):
        try:
            import bench_live
            path = self._hwdb_path()
            res = bench_live.refresh(
                path, progress=lambda i, n, m: self.push_ui(self._bench_status, i, n, m))
            bench_live.save(res)
            self.push_ui(self._bench_done, res)
        except Exception as e:
            LOG.exception("联网刷新基准失败")
            self.push_ui(self._bench_failed, str(e))

    def _bench_done(self, res):
        self._bench_busy = False
        self._bench_live = res
        self._progress_hide()
        ok, total = res.get("ok", 0), res.get("total", 0)
        if ok:
            self.set_status("基准已联网刷新：%s（%d/%d 型号，失败项保留本机库数据）"
                            % (res.get("at", ""), ok, total))
        else:
            self.set_status("基准联网刷新未取到可用值（网络或被限流），继续使用本机库数据")
        try:
            self._update_perf_tab()
        except Exception:
            LOG.exception("刷新基准后评测页更新失败")

    def _bench_failed(self, msg):
        self._bench_busy = False
        self._progress_hide()
        self.set_status("基准联网刷新失败：%s（本机库数据不变）" % msg)

    def _update_perf_tab(self):
        if not getattr(self, "cfg", None):
            self.lbl_perf_summary.configure(
                text="尚未检测本机配置。请先在「概览与评测」页点击检测。", fg=C_MUTED)
            self.lbl_perf_complete.configure(text="", fg=C_MUTED)
            self.tree_perf.delete(*self.tree_perf.get_children())
            self.tree_perf_scene.delete(*self.tree_perf_scene.get_children())
            self._perf_set_text(self.txt_perf_bottle, "暂无本机配置，无法评估。")
            self._perf_set_text(self.txt_perf_source, "尚无可用基准项目。")
            return
        try:
            hdb = self._hwdb()
            path = self._hwdb_path()
            live = self._bench_live_cache()
            data = hdb.perf_eval.evaluate_config(
                path, self.cfg, self.perf_usage_var.get(), self.perf_resolution_var.get(),
                live=live)
            self._perf_data = data
            cpu, gpu = data["cpu"], data["gpu"]
            cpu_txt = cpu.get("model") or "未匹配"
            gpu_txt = gpu.get("model") or "未匹配"
            parts = []
            for tag, ev in (("CPU", cpu), ("GPU", gpu)):
                if ev.get("status") == "unknown":
                    parts.append("%s：%s（%s）" % (tag, cpu_txt if tag == "CPU" else gpu_txt,
                                                  ev.get("reason") or "数据不足"))
                else:
                    fams = []
                    for f in ev.get("families", []):
                        p = f.get("primary")
                        if p and p.get("stats"):
                            fams.append("%s 第%d/%d" % (f["label"], p["stats"]["rank"],
                                                         p["stats"]["sample_size"]))
                        elif p:
                            fams.append("%s 样本不足" % f["label"])
                        else:
                            fams.append("%s 未知" % f["label"])
                    parts.append("%s：%s（%s）" % (tag, cpu_txt if tag == "CPU" else gpu_txt,
                                                  " · ".join(fams)))
            self.lbl_perf_summary.configure(text="　｜　".join(parts), fg=C_TEXT)
            comp = data["completeness"]
            missing = [x["label"] for x in comp["items"] if not x["ok"]]
            self.lbl_perf_complete.configure(
                text="数据完整度 %s%s" % (
                    comp["label"],
                    "　缺失：" + "、".join(missing) if missing else "　六类数据齐全"),
                fg=C_GREEN if not missing else C_ACCENT2)
            self.lbl_perf_data.configure(
                text=self._perf_data_text(hdb, path, live),
                fg=C_GREEN if (live or {}).get("at") else C_FAINT)

            self.tree_perf.delete(*self.tree_perf.get_children())
            rows = self._perf_family_rows(cpu) + self._perf_family_rows(gpu)
            for i, row in enumerate(rows):
                tags = ("z1" if i % 2 else "z0",)
                if row[-1] == "unknown":
                    tags = tags + ("unknown",)
                self.tree_perf.insert("", "end", values=row[:-1], tags=tags)

            self._perf_set_text(self.txt_perf_bottle, self._perf_bottle_text(data))
            self._perf_fill_scenarios(data)
            self._perf_set_text(self.txt_perf_source, self._perf_source_text(hdb, path, data))
        except Exception as e:
            LOG.exception("性能评测刷新失败")
            self.lbl_perf_summary.configure(text="性能评测失败：%s" % e, fg=C_RED)
            self._perf_set_text(self.txt_perf_bottle, "读取失败：%s" % e)

    def _perf_bottle_text(self, data):
        lines = []
        for b in data.get("bottlenecks", []):
            status = {"data_supported": "数据支持", "inferred": "规格推断",
                      "unknown": "数据不足"}.get(b["status"], b["status"])
            sev = {"high": "高", "medium": "中", "low": "低", "info": "提示"}.get(
                b["severity"], b["severity"])
            lines.append("【%s】%s（关注度：%s）" % (status, b["title"], sev))
            lines.append("  结论：%s" % b["conclusion"])
            lines.append("  依据：%s" % ("；".join(b["evidence"]) if b["evidence"] else "无"))
            if b["sources"]:
                src = "；".join("%s%s" % (s.get("name") or s.get("source_id") or "",
                                         " " + s["url"] if s.get("url") else "")
                                for s in b["sources"])
            else:
                src = "无（规格/检测数据，无公开基准成绩）"
            lines.append("  来源：%s" % src)
            lines.append("  可信度：%s" % {"high": "高", "medium": "中", "low": "低"}.get(
                b["confidence"], "未知"))
            lines.append("  可能误判：%s" % "；".join(b["false_positive"]))
            lines.append("")
        lines.append("说明：温度正常、功耗正常不等于没有瓶颈；不按型号或价格自动判定升级。")
        return "\n".join(lines)

    def _perf_fill_scenarios(self, data):
        self.tree_perf_scene.delete(*self.tree_perf_scene.get_children())
        for i, s in enumerate(data.get("scenarios", [])):
            self.tree_perf_scene.insert(
                "", "end", values=(s["name"], s["fit"]),
                tags=("z1" if i % 2 else "z0",))
        if self.tree_perf_scene.get_children():
            first = self.tree_perf_scene.get_children()[0]
            self.tree_perf_scene.selection_set(first)
            self._perf_show_scene_by_name(self.tree_perf_scene.item(first, "values")[0])

    def _perf_show_scene_by_name(self, name):
        for s in (getattr(self, "_perf_data", {}) or {}).get("scenarios", []):
            if s["name"] == name:
                text = "%s ｜ 依据：%s ｜ 限制：%s ｜ %s" % (
                    s["name"], "；".join(s["basis"]), "；".join(s["limits"]), s["caveat"])
                self.lbl_perf_scene_detail.configure(text=text)
                return

    def _perf_scene_detail(self):
        sel = self.tree_perf_scene.selection()
        if not sel or not getattr(self, "_perf_data", None):
            return
        names = [self.tree_perf_scene.item(i, "values")[0] for i in sel]
        self._perf_show_scene_by_name(names[0])
        for s in self._perf_data.get("scenarios", []):
            if s["name"] == names[0]:
                self.set_status("%s：%s（%s）" % (s["name"], s["fit"], s["caveat"]))
                break

    def _perf_source_text(self, hdb, path, data):
        try:
            srcs = {s["source_id"]: s for s in hdb.sources_list(path)}
        except Exception:
            srcs = {}
        lines = []
        seen = set()
        for key in ("cpu", "gpu"):
            for fam in data.get(key, {}).get("families", []):
                p = fam.get("primary")
                if not p or not p.get("my_record"):
                    continue
                bid = p["benchmark_id"]
                if bid in seen:
                    continue
                seen.add(bid)
                rec = p["my_record"]
                src = srcs.get(rec.get("source_id"), {})
                lines.append("%s / %s ｜ 版本 %s ｜ 单位 %s ｜ 方向 %s" % (
                    p["name"], p["test_item"], p["test_version"], p["unit"],
                    "越高越好" if p.get("score_direction") == "higher" else "越低越好"))
                if p.get("test_conditions"):
                    lines.append("  口径：%s" % p["test_conditions"])
                lines.append("  来源：%s %s" % (src.get("name") or rec.get("source_id"),
                                              src.get("url") or ""))
                if src.get("license_note"):
                    lines.append("  使用限制：%s" % src["license_note"])
                lv = p.get("live")
                if lv and lv.get("score") is not None:
                    extra = "  在线刷新：%s（%s），同项目样本 %d 款中 %d 款取到最新公开值" % (
                        ("%.0f" % lv["score"]), lv.get("at") or "时间未知",
                        p.get("sample_size", 0), p.get("live_sample_size", 0))
                    if lv.get("delta_pct") is not None:
                        extra += "，本机型号较库值 %+.2f%%" % lv["delta_pct"]
                    lines.append(extra)
                lines.append("")
        if not lines:
            lines.append("本次没有可展示的正式基准项目；未知项保持未知，未编造数据。")
        return "\n".join(lines)

    def _db_load_benchmarks(self):
        try:
            db = self._hwdb()
            defs = db.benchmark_definitions(self._hwdb_path())
            self._db_bench_map = {}
            labels = []
            for d in defs:
                label = "%s / %s" % (d["name"], d["test_item"])
                self._db_bench_map[label] = d["benchmark_id"]
                labels.append(label)
            self.cb_db_bench.configure(values=labels)
            if labels:
                self.cb_db_bench.current(0)
        except Exception as e:
            LOG.exception("基准定义加载失败")
            self.lbl_db_status.configure(text="数据库不可用：%s" % e, fg=C_RED)

    def _db_set_text(self, text):
        self.txt_db.configure(state="normal")
        self.txt_db.delete("1.0", "end")
        self.txt_db.insert("1.0", text)
        self.txt_db.configure(state="disabled", fg=C_TEXT)

    def _db_kw(self):
        v = self.db_search_var.get().strip()
        return "" if v == getattr(self, "DB_PH", "") else v

    def _db_mark_empty(self, rows, empty_text=""):
        """表格空态提示：有数据隐藏，无数据居中显示一行说明"""
        try:
            if rows:
                self.db_empty.place_forget()
            else:
                if empty_text:
                    self.db_empty.configure(text=empty_text)
                self.db_empty.place(in_=self.tree_db, relx=0.5, rely=0.5, anchor="center")
        except Exception:
            pass

    def _db_search(self):
        try:
            db = self._hwdb()
            cat = {"CPU": "cpu", "GPU": "gpu"}.get(self.db_cat_var.get())
            rows = db.search(self._hwdb_path(), category=cat,
                             model=self._db_kw() or None, limit=60)
            self.tree_db.delete(*self.tree_db.get_children())
            for i, r in enumerate(rows):
                self.tree_db.insert("", "end", iid=r["hardware_id"],
                                    values=(r["model"], r["vendor_name"],
                                            r["category"].upper(), r["status"],
                                            r["hardware_id"]),
                                    tags=("z1" if i % 2 else "z0",))
            self._db_mark_empty(rows, "没有匹配型号：可换更短的关键词，例如「14600」「5070」")
            self.lbl_db_status.configure(text="找到 %d 个型号" % len(rows),
                                         fg=C_GREEN if rows else C_ACCENT2)
            if not rows:
                self._db_set_text("没有匹配型号。可尝试缩短关键词，例如「14600」或「5070」。")
                self.tree_bench.delete(*self.tree_bench.get_children())
            elif len(rows) == 1:
                self.tree_db.selection_set(rows[0]["hardware_id"])
        except Exception as e:
            LOG.exception("数据库搜索失败")
            self.lbl_db_status.configure(text="查询失败：%s" % e, fg=C_RED)

    def _db_show_selected(self):
        sel = self.tree_db.selection()
        if len(sel) != 1:
            return
        try:
            db = self._hwdb()
            hw = db.get_hardware(self._hwdb_path(), sel[0])
            if not hw:
                self._db_set_text("数据库中不存在该记录。")
                return
            lines = ["%s ｜ %s ｜ %s" % (hw["model"], hw["vendor_name"], hw["status"]),
                     "来源：%s（%s）%s" % (hw["source_name"], hw["source_type"],
                                         hw.get("source_url") or "无链接"),
                     "更新时间：%s ｜ 可信度：%s" % (hw["updated_at"], hw["confidence"]),
                     ""]
            for k, v in hw["specs"].items():
                lines.append("%-22s %s" % (k, "—" if v is None else v))
            if hw["missing_fields"]:
                lines.append("")
                lines.append("缺失字段：" + "、".join(hw["missing_fields"]))
                lines.append("缺失字段保持为空，未用猜测补齐。")
            self._db_set_text("\n".join(lines))

            self.tree_bench.delete(*self.tree_bench.get_children())
            bench = db.benchmarks_for(self._hwdb_path(), sel[0])
            if not bench["has_data"]:
                self.tree_bench.insert("", "end", values=("暂无基准数据", "", "", "", "",
                                                          "不代表性能较差"), tags=("z0",))
            else:
                n = 0
                for g in bench["groups"]:
                    for r in g["records"]:
                        self.tree_bench.insert("", "end", values=(
                            r["benchmark_name"], r["test_item"], r["score"],
                            r["result_type_label"], r["test_platform"] or "", r["source_name"]),
                            tags=("z1" if n % 2 else "z0",))
                        n += 1
        except Exception as e:
            LOG.exception("数据库详情失败")
            self._db_set_text("读取详情失败：%s" % e)

    def _db_compare_selected(self):
        sel = list(self.tree_db.selection())
        if len(sel) < 2:
            self.lbl_db_status.configure(text="请先在结果表选中至少两个硬件", fg=C_ACCENT2)
            return
        label = self.db_bench_var.get()
        if label not in self._db_bench_map:
            self.lbl_db_status.configure(text="请选择基准项目", fg=C_ACCENT2)
            return
        try:
            db = self._hwdb()
            data = db.compare_benchmark(self._hwdb_path(), self._db_bench_map[label], sel)
            self.tree_bench.delete(*self.tree_bench.get_children())
            for i, it in enumerate(data["items"]):
                if not it["has_data"]:
                    self.tree_bench.insert("", "end", values=(
                        label, "", "暂无数据", "", "", "不合并其他软件分数"),
                        tags=("z1" if i % 2 else "z0",))
                for r in it["records"]:
                    self.tree_bench.insert("", "end", values=(
                        label, it["model"], r["score"], r["result_type"], "", ""),
                        tags=("z1" if i % 2 else "z0",))
            self.lbl_db_status.configure(text=data["note"], fg=C_MUTED)
        except Exception as e:
            LOG.exception("基准比较失败")
            self.lbl_db_status.configure(text="比较失败：%s" % e, fg=C_RED)

    def _update_overview_db_hint(self):
        """概览页只显示一行数据库命中情况，不改变原有评测结果。"""
        try:
            db = self._hwdb()
            path = self._hwdb_path()
            cpu_name = self.cfg.get("cpu", {}).get("name", "")
            gpus = [g for g in self.cfg.get("gpu", [])
                    if "Virtual" not in g.get("name", "") and "GameViewer" not in g.get("name", "")]
            gpu_name = gpus[0].get("name", "") if gpus else ""
            parts = []
            for cat, name in (("cpu", cpu_name), ("gpu", gpu_name)):
                if not name:
                    continue
                res = db.find_detected(path, name, cat)
                parts.append("%s %s" % (cat.upper(), "已收录" if res["matched"] else "暂未收录"))
            if parts:
                txt = "数据库：" + " · ".join(parts)
                self.lbl_db_hint_ov.configure(
                    text=txt, fg=C_MUTED if "暂未收录" not in txt else C_ACCENT2)
        except Exception:
            self.lbl_db_hint_ov.configure(text="数据库不可用", fg=C_RED)

    def _db_match_local(self):
        if not self.cfg:
            self.lbl_db_match.configure(text="尚未检测本机配置，请先在概览页检测。", fg=C_MUTED)
            return
        self._update_db_match_summary(verbose=True)

    def _update_db_match_summary(self, verbose=False):
        """检测型号 → 数据库规范化精确匹配；失败保留原名并明确提示未收录。"""
        try:
            db = self._hwdb()
            path = self._hwdb_path()
            cpu_name = self.cfg.get("cpu", {}).get("name", "")
            gpus = [g for g in self.cfg.get("gpu", [])
                    if "Virtual" not in g.get("name", "") and "GameViewer" not in g.get("name", "")]
            gpu_name = gpus[0].get("name", "") if gpus else ""
            parts = []
            for cat, name in (("cpu", cpu_name), ("gpu", gpu_name)):
                if not name:
                    continue
                res = db.find_detected(path, name, cat)
                if res["matched"]:
                    st = db.get_hardware(path, res["hardware_id"])["status"]
                    parts.append("%s：%s → 已收录 %s（%s）" % (
                        cat.upper(), name, res["model"], st))
                else:
                    parts.append("%s：%s → 数据库暂未收录（保留检测名称）" % (cat.upper(), name))
            text = " ｜ ".join(parts) if parts else "未检测到 CPU/GPU 型号"
            self.lbl_db_match.configure(text=text,
                                        fg=C_MUTED if all("已收录" in p for p in parts) else C_ACCENT2)
            if verbose:
                self.lbl_db_status.configure(text="本机匹配完成", fg=C_MUTED)
            return text
        except Exception as e:
            LOG.exception("数据库匹配失败")
            self.lbl_db_match.configure(text="数据库匹配失败：%s" % e, fg=C_RED)
            return ""


    def _build_statusbar(self):
        tk.Frame(self.root, bg=C_BORDER, height=1).pack(fill="x")
        bar = tk.Frame(self.root, bg=C_BAR)
        bar.pack(fill="x", side="bottom")
        self.dot = tk.Label(bar, text="●", bg=C_BAR, fg=C_GREEN, font=fnt(9))
        self.dot.pack(side="left", padx=(22, 6), pady=8)
        self.status = tk.Label(bar, text="就绪", bg=C_BAR, fg=C_MUTED,
                               font=fnt(10), anchor="w")
        self.status.pack(side="left", pady=8)
        tk.Label(bar, text="F5 刷新行情 ｜ Ctrl+R 生成报告", bg=C_BAR, fg=C_HINT,
                 font=fnt(9)).pack(side="right", padx=(0, 14))
        tk.Label(bar, text=VERSION, bg=C_BAR, fg=C_SUBTLE,
                 font=fnt(9)).pack(side="right", padx=(0, 14))
        self.progress = ttk.Progressbar(bar, length=180, mode="determinate",
                                        style="Accent.Horizontal.TProgressbar")

    # ---------------- 数据渲染 ----------------
    def _sysinfo_text(self, cfg):
        """概览页「系统与驱动」单行摘要：只写检测到的真实字段，缺项写未知"""
        os_ = (cfg or {}).get("os", {}) or {}
        mb = (cfg or {}).get("motherboard", {}) or {}
        gpus = real_gpus(cfg or {})
        sys_name = " ".join(x for x in (os_.get("name") or "", os_.get("build") or "") if x)
        parts = ["系统 " + (sys_name or "未知")]
        parts.append("主板 " + ((mb.get("product") or "").strip() or "未知"))
        bios = (mb.get("bios") or "").strip()
        if bios:
            parts.append("BIOS " + bios)
        if gpus:
            drv = "；".join(driver_text(g) for g in gpus) if len(gpus) > 1 else driver_text(gpus[0])
            parts.append("显卡驱动 " + drv)
            t = gpus[0].get("temp_c")
            if t:
                parts.append("显卡 %s°C" % t)
        else:
            parts.append("显卡驱动 未检测到独立显卡")
        return "　·　".join(parts)

    def _driver_warn_text(self, cfg):
        """驱动明显陈旧时给一句可执行提示；拿不到日期就不下结论"""
        gpus = real_gpus(cfg or {})
        ages = [a for a in (driver_age_days(g) for g in gpus) if a is not None]
        if not ages:
            return ""
        oldest = max(ages)
        if oldest < 365:
            return ""
        return "驱动已约 %d 个月未更新，建议到显卡官网核对新版本" % (oldest // 30)

    def _render_overview(self):
        if not self.cfg:
            for tv in (self.stat_bottleneck[1], self.stat_score[1],
                       self.stat_gpu[1], self.stat_psu[1]):
                tv.configure(text="—", fg=C_MUTED)
            self.lbl_sysinfo.configure(text="尚未检测本机配置：检测后这里显示系统版本、BIOS 与显卡驱动")
            self.lbl_driver_warn.configure(text="")
            return
        try:
            import build_report
            rows = build_report.evaluate(self.cfg, self.periphs)
            self.tree_hw.delete(*self.tree_hw.get_children())
            core_scores = []
            for i, (name, val, score, note, color) in enumerate(rows):
                tag = "good" if score >= 8 else ("mid" if score >= 5.5 else
                                                 ("warn" if score >= 4 else "bad"))
                self.tree_hw.insert("", "end", values=(name, val, f"{score:.1f}", note),
                                    tags=(tag, "z1" if i % 2 else "z0"))
                if name in ("CPU", "显卡", "内存", "硬盘"):
                    core_scores.append(score)
            bottleneck = build_report.detect_bottleneck(rows)
            self._rows_n = len(rows)
            self.stat_bottleneck[1].configure(text=bottleneck, fg=C_ACCENT2)
            if rows:
                self.hw_empty.place_forget()
            if core_scores:
                self.stat_score[1].configure(text=f"{sum(core_scores)/len(core_scores):.1f}/10",
                                             fg=C_TEXT)
            gpus = real_gpus(self.cfg)
            if gpus:
                gv = build_report.vram_text(gpus[0].get("vram_bytes")) or "—"
                t = gpus[0].get("temp_c")
                self.stat_gpu[1].configure(text=gv + (f" · {t}°C" if t else ""), fg=C_TEXT)
            psu = build_report.get_max_psu_watt(self.periphs)
            self.stat_psu[1].configure(text=f"{psu}W" if psu else "未填写", fg=C_TEXT)
            cpu = self.cfg.get("cpu", {}).get("name", "")
            tail = "" if self.periphs else " · 外设未录入，评分偏保守"
            self.lbl_summary.configure(text=f"{cpu} · 共 {len(rows)} 项评测{tail}")
            self.lbl_sysinfo.configure(text=self._sysinfo_text(self.cfg))
            self.lbl_driver_warn.configure(text=self._driver_warn_text(self.cfg))
            self._update_overview_db_hint()
            self._update_status_tab()
        except Exception as e:
            LOG.exception("概览渲染失败")
            self.lbl_summary.configure(text=f"评测渲染异常：{e}（详见日志）", fg=C_RED)
            self.set_status(f"概览渲染异常：{e}（日志：{os.path.join(tempfile.gettempdir(), 'pc_config_helper', 'logs')}）")

    @staticmethod
    def _price_cell(v):
        """行情表「现价」单元格：与报告页共用同一套缺价判定（DEV-270-004A 的 price_num）。

        缺失/None/空串/非数字/0/负数/NaN/Inf/布尔都视为无可靠价格，显示 —；
        有效正数保持原值与 ¥ 前缀格式，不重算、不再匹配。
        """
        from report.model import price_num
        n = price_num(v)
        return f"¥{n:,}" if n is not None else "—"

    @staticmethod
    def _plan_price_text(v, grouped=True):
        """升级方案 / 整机推荐的配件价：缺价显示 —，有价沿用该处原有格式（DEV-270-004A-2）。

        price 来自 build_report：行情库 cur（正整数）或内置参考价常量（正整数）；
        方案引用型号不在行情库时取到 None（不是 0，也不代表免费）。判定复用
        report.model.price_num()，与行情页、报告页同一套口径，不复制第三套规则。
        grouped=True 用于方案卡（带千分位，如 ¥3,099）；grouped=False 用于复制的
        购物清单（沿用原文 ¥3099 的写法，不改既有复制格式）。
        """
        from report.model import price_num
        if price_num(v) is None:
            return "—"
        if not grouped:
            return f"¥{v}"
        try:
            return f"¥{int(str(v).replace(',', '').replace('¥', '')):,}"
        except Exception:
            return f"¥{v}"

    @staticmethod
    def _price_source_text(it):
        """来源列：来源 + 口径 + 经销商区间。

        三种报价口径的数不一样（电商挂价 / ZOL 参考报价 / 经销商挂单），
        只显示一个来源名会让人以为那个价就是市价。
        """
        txt = str(it.get("source", "") or "")
        basis = str(it.get("price_basis") or "")
        if basis and basis not in txt:
            # 口径本身已带来源名（ZOL参考报价）时不再拼出「ZOL·ZOL参考报价」
            if txt and basis.lower().startswith(txt.lower()):
                txt = basis
            else:
                txt = (txt + "·" + basis) if txt else basis
        sh = it.get("shop")
        if isinstance(sh, dict) and sh:
            bits = []
            for k, label in (("taobao", "淘宝"), ("jd", "京东")):
                h = sh.get(k)
                if isinstance(h, dict) and h.get("price") not in (None, ""):
                    try:
                        bits.append(f"{label}¥{int(h['price']):,}")
                    except (TypeError, ValueError):
                        pass
            if bits:
                txt += " ｜ " + " / ".join(bits)
        ref = it.get("zol_ref")
        xc = it.get("cross")
        if isinstance(xc, dict) and xc.get("price") not in (None, ""):
            try:
                txt += f" ｜ 另站 ¥{int(xc['price']):,}"
            except (TypeError, ValueError):
                pass
        d = it.get("dealer")
        if isinstance(d, (list, tuple)) and len(d) >= 2:
            try:
                lo, hi = int(d[0]), int(d[1])
                n = int(d[2]) if len(d) > 2 else 0
                txt += f" ｜ 经销商 {lo:,}–{hi:,}" + (f"（{n}家）" if n else "")
            except (TypeError, ValueError):
                pass
        return txt

    def _update_prices_tab(self):
        try:
            self.tree_prices.delete(*self.tree_prices.get_children())
            self._price_rows = {}
            if not isinstance(self.prices, dict):
                self.lbl_price_meta.configure(text="行情数据缺失或格式异常，本页暂空")
                self.lbl_live.configure(text="行情：— 类 · — 项", fg=C_MUTED)
                return
            meta = self.prices.get("meta", {})
            live_at = meta.get("live_fetched_at", "")
            if live_at:
                txt = (f"行情基线 {meta.get('updated','')} ｜ 实时抓取 {live_at}"
                       f" ｜ 成功 {meta.get('live_ok','-')}/{meta.get('live_total','-')} 项")
            else:
                txt = f"行情基线 {meta.get('updated','')} ｜ 尚未获取实时价，显示内置基线"
            shop_at = meta.get("shop_fetched_at", "")
            if shop_at:
                sites = "、".join({"taobao": "淘宝", "jd": "京东"}.get(s, s)
                                  for s in (meta.get("shop_sites") or []))
                txt += f" ｜ {sites or '电商'} 实时 {meta.get('shop_ok','-')} 项 @ {shop_at}"
            elif meta.get("shop_reason"):
                txt += f" ｜ 电商实时价未取到：{meta['shop_reason']}"
            login_txt = self._login_state_text()
            if login_txt:
                txt += " ｜ " + login_txt
            self.lbl_price_meta.configure(text=txt)
            import page_actions
            # 筛选下拉的选项随数据更新（行情库加载完才知道有哪些分类）
            try:
                cats = ["全部"] + page_actions.price_categories(self.prices)
                if list(self.cb_price_cat.cget("values")) != cats:
                    keep = self.price_cat_var.get()
                    self.cb_price_cat.configure(values=cats)
                    if keep not in cats:
                        self.price_cat_var.set("全部")
            except Exception:
                LOG.debug("行情分类下拉更新失败", exc_info=True)
            cat_sel = self.price_cat_var.get() if hasattr(self, "price_cat_var") else "全部"
            only_live = bool(self.price_live_only_var.get()) if hasattr(
                self, "price_live_only_var") else False
            kw = self._price_kw_value()
            sort_sel = self.price_sort_var.get() if hasattr(self, "price_sort_var") else "默认"
            pairs = page_actions.price_items(self.prices, cat_sel, only_live, kw, sort_sel)
            shown_cat = ""
            for i, (cname, it) in enumerate(pairs):
                if cname != shown_cat:
                    shown_cat = cname
                    self.tree_prices.insert("", "end", values=(cname, "", "", "", ""),
                                            tags=("catrow",))
                trend = it.get("trend", "")
                tag = "up" if "涨" in trend else ("down" if "跌" in trend else "flat")
                iid = self.tree_prices.insert(
                    "", "end",
                    values=("", it.get("name", ""), self._price_cell(it.get("cur")), trend,
                            self._price_source_text(it)),
                    tags=(tag, "z1" if i % 2 else "z0"))
                self._price_rows[iid] = (cname, it)
            n_all = sum(len(c.get("items", [])) for c in self.prices.get("categories", []))
            total_cats = len(self.prices.get("categories", []))
            self.lbl_live.configure(text=f"行情：{total_cats} 类 · {n_all} 项 ｜ 基线 {meta.get('updated','')}",
                                    fg=C_MUTED)
            if hasattr(self, "lbl_price_filter"):
                if len(pairs) != n_all:
                    live_n = sum(1 for _c, _it in pairs if page_actions.is_live_item(_it))
                    self.lbl_price_filter.configure(
                        text="筛选后 %d / %d 项（其中实时价 %d 项）" % (len(pairs), n_all, live_n),
                        fg=C_ACCENT)
                else:
                    live_n = sum(1 for _c, _it in pairs if page_actions.is_live_item(_it))
                    self.lbl_price_filter.configure(
                        text="全库 %d 项，其中 %d 项带实时价" % (n_all, live_n), fg=C_FAINT)
            self._sync_login_buttons()
        except Exception:
            LOG.exception("行情表渲染失败")
            self.set_status("行情表渲染异常，详见日志")

    def _update_periphs_tab(self):
        try:
            self.tree_pe.delete(*self.tree_pe.get_children())
            if not self.periphs:
                # 安装版默认不带本机外设（发行包不含私有数据），空表要说明怎么补
                self.tree_pe.insert("", "end", values=(
                    "—", "尚未录入外设：点右上方「添加」录入电源 / 机箱 / 散热器 / 显示器", "", "—", ""),
                    tags=("z0",))
            for i, p in enumerate(self.periphs):
                self.tree_pe.insert("", "end",
                                    values=(p.get("part", ""), p.get("model", ""),
                                            p.get("spec", ""), p.get("score", 5),
                                            p.get("note", "")),
                                    tags=("z1" if i % 2 else "z0",))
        except Exception:
            LOG.exception("外设表渲染失败")
            self.set_status("外设表渲染异常，详见日志")

    def _update_plan_tab(self):
        if not self.cfg:
            self._plan_placeholder()
            return
        try:
            import build_report
            psu_watt = build_report.get_max_psu_watt(self.periphs)
            plan = build_report.gen_upgrade_plan(self.cfg, self.prices, psu_watt,
                                                 budget=self.budget_var.get(),
                                                 usage=self.usage_var.get(),
                                                 periphs=self.periphs)
            recs = build_report.build_recommended_systems(self.prices)
            empty_reason = build_report.plan_empty_reason(
                self.cfg, self.prices, psu_watt, budget=self.budget_var.get(),
                usage=self.usage_var.get(), periphs=self.periphs)
        except Exception as e:
            LOG.exception("方案页渲染失败")
            self.set_status(f"方案渲染异常：{e}（详见日志）")
            return

        for w in self.plan_host.winfo_children():
            w.destroy()

        # 方案页自己的价格时效行：基线日期 + 最近实时/电商抓取 + 本次方案级刷新
        try:
            meta_txt = build_report.price_freshness(self.prices)
        except Exception:
            meta_txt = ""
        if getattr(self, "_plan_refresh_at", ""):
            meta_txt += " ｜ 方案级刷新 %s（%d/%d 型号取到新价）" % (
                self._plan_refresh_at, getattr(self, "_plan_refresh_ok", 0),
                getattr(self, "_plan_refresh_total", 0))
        # 可联网比价的型号：方案里直接引用行情库条目（非估算）且名称在行情库中唯一
        index, rows = {}, {}
        for cat in (self.prices or {}).get("categories", []):
            for it in cat.get("items", []):
                if it.get("name"):
                    index[it["name"]] = cat.get("name", "")
                    rows[it["name"]] = it
        cache_items = {}
        try:
            cache_items = (_load_live_cache() or {}).get("items", {}) or {}
        except Exception:
            LOG.debug("读取实时价缓存失败", exc_info=True)
        self._plan_targets, self._plan_specs = {}, []
        try:
            import plan_prices
            pairs = []
            for p in list(plan) + list(recs):
                for it in p.get("items", []):
                    if it.get("est"):
                        continue
                    name = it.get("model") or ""
                    if name in index:
                        pairs.append((name, index[name]))
            self._plan_targets, self._plan_specs = plan_prices.build_targets(
                pairs, rows, cache_items)
        except Exception:
            LOG.exception("方案联网比价目标挑选失败")
        if meta_txt:
            try:
                note = ""
                if self._plan_targets:
                    note += "　（方案涉及 %d 个可比价型号" % len(self._plan_targets)
                    if self._plan_specs:
                        note += "，另有 %d 项品类价不可比价" % len(self._plan_specs)
                    note += "）"
                elif self._plan_specs:
                    note += "　（方案内型号均为品类价，无可比价详情页）"
                self.lbl_plan_meta.configure(text=meta_txt + note)
            except Exception:
                pass

        def section(title, sub):
            box = tk.Frame(self.plan_host, bg=C_BG)
            box.pack(fill="x", pady=(6, 10))
            row = tk.Frame(box, bg=C_BG)
            row.pack(anchor="w")
            tk.Frame(row, bg=C_ACCENT, width=4, height=17).pack(side="left", padx=(0, 9))
            tk.Label(row, text=title, bg=C_BG, fg=C_TEXT,
                     font=fnt(12, "bold")).pack(side="left")
            tk.Label(box, text=sub, bg=C_BG, fg=C_MUTED, font=fnt(8)).pack(anchor="w", padx=13, pady=(2, 0))

        section("推荐升级方案", "针对你这台机器的短板，按电源与预算约束给出可落地方案")
        if not plan:
            tk.Label(self.plan_host, text=empty_reason or "当前没有需要升级的部件，整机配置均衡。",
                     bg=C_BG, fg=C_GREEN, font=fnt(10), wraplength=980,
                     justify="left").pack(anchor="w", pady=(0, 14))
        for p in plan:
            self._plan_card(self.plan_host, p, accent=C_ACCENT2)

        tk.Frame(self.plan_host, bg=C_BG, height=10).pack()
        section("整机推荐配置单", "全新装机四档方案，价格为当前行情实时价，主板/电源/机箱为参考估算")
        for p in recs:
            self._plan_card(self.plan_host, p, accent=C_ACCENT)

        tk.Label(self.plan_host, text="价格为 ZOL 商家报价或参考估算；「联网刷新报价」只重抓方案涉及型号的"
                                      "详情页挂价并标注时间，下单前仍请点「比价」核对 SKU。",
                 bg=C_BG, fg=C_FAINT, font=fnt(8)).pack(anchor="w", pady=(10, 20))

    def refresh_plan_prices(self):
        """联网刷新方案报价：只抓当前方案涉及的 ZOL 详情页，不做全量行情刷新。"""
        if getattr(self, "_plan_fetching", False):
            return
        targets = dict(getattr(self, "_plan_targets", {}) or {})
        if not targets:
            self.set_status("当前方案里没有可联网比价的型号（或尚未生成方案）")
            return
        self._plan_fetching = True
        self._progress_show(indeterminate=False, text="正在联网刷新方案报价…")
        try:
            self.progress["maximum"] = len(targets)
            self.progress["value"] = 0
        except Exception:
            pass
        threading.Thread(target=self._plan_price_worker, args=(targets,), daemon=True).start()

    def _plan_status(self, i, n, name):
        self.set_status("正在刷新方案报价 %d/%d：%s" % (i, n, name))
        try:
            self.progress["maximum"] = max(n, 1)
            self.progress["value"] = i
        except Exception:
            pass

    def _plan_price_worker(self, targets):
        try:
            import price_live
            updates, fails = {}, []
            n = len(targets)
            cat_map = {"显卡": "gpu", "CPU": "cpu", "内存": "mem", "主板": "mbo",
                       "固态硬盘": "ssd", "电源": "psu", "散热器": "cooler"}
            for i, (name, info) in enumerate(targets.items(), 1):
                cat, known = info if isinstance(info, tuple) else (info, "")
                self.push_ui(self._plan_status, i, n, name)
                url = known or price_live.resolve_url(name, cat_map.get(cat, ""))
                if not url:
                    fails.append(name + "（无可比价详情页）")
                    continue
                hit = price_live.fetch_price(url, gap=1.5)
                if hit and hit.get("price"):
                    updates[name] = hit
                else:
                    fails.append(name + "（页面无挂价）")
            self.push_ui(self._plan_price_done, updates, fails)
        except Exception as e:
            LOG.exception("方案报价联网刷新失败")
            self.push_ui(self._plan_price_failed, str(e))

    def _plan_price_done(self, updates, fails):
        self._plan_fetching = False
        self._progress_hide()
        at = datetime.now().strftime("%Y-%m-%d %H:%M")
        if updates:
            # 只改内存行情 + live_cache（重启后仍生效），不动 data/prices.json 基线
            cache = _load_live_cache() or {"items": {}}
            items = cache.setdefault("items", {})
            for cat in (self.prices or {}).get("categories", []):
                for it in cat.get("items", []):
                    hit = updates.get(it.get("name"))
                    if not hit:
                        continue
                    it["cur"] = int(hit["price"])
                    it["source"] = "ZOL·方案实时"
                    it["live_fetched_at"] = hit.get("at", "")
                    it["live_url"] = hit.get("url", "")
                    items[it["name"]] = {"cur": int(hit["price"]),
                                         "source": "ZOL·方案实时",
                                         "fetched_at": hit.get("at", ""),
                                         "url": hit.get("url", "")}
            cache["fetched_at"] = at
            _save_live_cache(cache)
            self._plan_refresh_at = at
            self._plan_refresh_ok = len(updates)
            self._plan_refresh_total = len(updates) + len(fails)
            msg = "方案报价已刷新：%d/%d 型号取到新价 @ %s" % (
                len(updates), len(updates) + len(fails), at)
            if fails:
                msg += "；未取到：" + "、".join(fails[:4]) + ("等" if len(fails) > 4 else "")
            self.set_status(msg)
            self._update_plan_tab()
            try:
                self._update_prices_tab()
            except Exception:
                LOG.debug("刷新后行情页更新失败", exc_info=True)
        else:
            self._plan_refresh_at = at
            self._plan_refresh_ok = 0
            self._plan_refresh_total = len(fails)
            self.set_status("方案报价未取到（可能被限流或无挂价），沿用原价：%s"
                            % "、".join(fails[:4]))
            self._update_plan_tab()

    def _plan_price_failed(self, msg):
        self._plan_fetching = False
        self._progress_hide()
        self.set_status("方案报价刷新失败：%s（原价不变）" % msg)

    def _plan_card(self, parent, p, accent=C_ACCENT2):
        rc = RoundedCard(parent)
        rc.pack(fill="x", pady=(0, 12))
        inner = rc.inner
        body = tk.Frame(inner, bg=C_CARD)
        body.pack(fill="x", padx=18, pady=(12, 14))

        head = tk.Frame(body, bg=C_CARD)
        head.pack(fill="x")
        tk.Label(head, text=p.get("title", ""), bg=C_CARD, fg=accent,
                 font=fnt(12, "bold")).pack(side="left")
        tk.Label(head, text=p.get("budget", ""), bg=C_CARD2, fg=accent,
                 font=fnt(10, "bold"), padx=12, pady=4).pack(side="right")

        grid = tk.Frame(body, bg=C_CARD)
        grid.pack(fill="x", pady=(10, 0))
        grid.columnconfigure(0, minsize=84)
        grid.columnconfigure(1, weight=1)
        for r, it in enumerate(p.get("items", [])):
            prtxt = self._plan_price_text(it.get("price"))
            if it.get("est") and prtxt != "—":
                prtxt += "（估算）"
            tk.Label(grid, text=it.get("part", ""), bg=C_CARD, fg=C_MUTED,
                     font=fnt(9), anchor="w").grid(row=r, column=0, sticky="w", pady=3)
            tk.Label(grid, text=it.get("model", ""), bg=C_CARD, fg=C_TEXT,
                     font=fnt(9), anchor="w").grid(row=r, column=1, sticky="w", pady=3)
            tk.Label(grid, text=prtxt, bg=C_CARD, fg=C_GREEN,
                     font=fnt(9, "bold")).grid(row=r, column=2, sticky="e", padx=(12, 10), pady=3)
            link = tk.Label(grid, text="比价", bg=C_CARD, fg=C_ACCENT,
                            font=fnt(9, "underline"), cursor="hand2")
            link.grid(row=r, column=3, sticky="e", pady=3)
            if it.get("link"):
                link.bind("<Button-1>", lambda e, u=it["link"]: webbrowser.open(u))

        if p.get("note"):
            note = tk.Label(body, text=p["note"], bg=C_CARD, fg=C_NOTE, font=fnt(9),
                            anchor="w", justify="left", wraplength=760)
            note.pack(fill="x", pady=(8, 0))
            body.bind("<Configure>",
                       lambda e, l=note: l.configure(wraplength=max(320, e.width - 36)), add="+")

    def _update_status_tab(self):
        try:
            import build_report
            import page_actions
            statuses = build_report.build_parts_status(self.cfg, self.periphs)
            # 外设条目 → 行映射：系统件（CPU/显卡/主板/内存/硬盘）没有来源索引，状态只读
            # 同名同型号出现两条时无法判断是哪一条，标成 None，避免改错人
            pmap, dup = {}, set()
            for idx, p in enumerate(self.periphs or []):
                if not isinstance(p, dict):
                    continue
                base = str(p.get("part", "")).split("(")[0].strip()
                label = ("%s %s" % (p.get("model", ""), p.get("spec", ""))).strip()
                key = (base, label)
                if key in pmap:
                    dup.add(key)
                else:
                    pmap[key] = idx
            for key in dup:
                pmap[key] = None
            counts = page_actions.status_counts(statuses)
            self.tree_status.delete(*self.tree_status.get_children())
            self._status_rows = {}
            flt = getattr(self, "status_filter", None)
            shown = 0
            for i, (part, model, st, _color) in enumerate(statuses):
                if flt and st != flt:
                    continue
                if st in ("使用中", "已装机", "在役"):
                    tag = "live"
                elif st == "待装机":
                    tag = "wait"
                elif st == "已退役":
                    tag = "gone"
                else:
                    tag = "spare"
                idx = pmap.get((str(part).split("(")[0].strip(), model))
                iid = self.tree_status.insert("", "end", values=(part, model, st),
                                              tags=(tag, "z1" if i % 2 else "z0"))
                self._status_rows[iid] = (part, model, st, idx)
                shown += 1
            for k, lb in self.chip_labels.items():
                c = counts.get(k, 0)
                active = (flt == k)
                lb.configure(text=f"{k} {c}",
                             bg=C_ACCENT if active else C_CARD2,
                             fg=C_BG if active else (
                                 C_GREEN if k in ("使用中", "在役", "已装机") and c else C_MUTED))
            if hasattr(self, "lbl_status_hint"):
                total = len(statuses)
                txt = "显示 %d / %d 项" % (shown, total) if flt else \
                    "共 %d 项 · 点色标可筛选 · 双击行可改外设状态" % total
                self.lbl_status_hint.configure(text=txt)
        except Exception:
            LOG.exception("装机进度渲染失败")

    def _status_chip_click(self, key):
        """点色标筛选；再点同一个色标取消筛选。"""
        self.status_filter = None if getattr(self, "status_filter", None) == key else key
        self._update_status_tab()

    # ---------------- 业务逻辑 ----------------
    def _apply_cache_and_autorefresh(self):
        cache = _load_live_cache()
        shop = _load_shop_cache()
        if cache and cache.get("items"):
            n = apply_live_prices(self.prices, cache)
            self.set_status(f"已载入上次实时行情（{cache.get('fetched_at','')}，{n} 项）")
        if shop and shop.get("items"):
            # 电商实时价优先级最高：启动时也要盖在 ZOL 价之上，否则上次登录后的
            # 实时价会被缓存里的 ZOL 价顶掉，看起来像"登录没用"
            try:
                apply_shop(self.prices, shop)
            except Exception:
                LOG.exception("启动合并电商实时价失败")
        if (cache and cache.get("items")) or (shop and shop.get("items")):
            self._update_prices_tab()
        if cache and cache.get("items"):
            try:
                if cache.get("fetched_at", "")[:10] == datetime.now().strftime("%Y-%m-%d"):
                    return  # 当天已抓过，不重复抓取
            except Exception:
                pass
        self.do_refresh(silent=True)

    def set_text(self, s):
        """兼容旧调用：有配置时重绘概览"""
        if self.cfg:
            self._render_overview()
        else:
            self.set_status(str(s).splitlines()[0][:120] if s else "就绪")

    def _on_ui_error(self, exc_type, exc_value, exc_tb):
        """Tk 回调异常钩子（注册在 root.report_callback_exception 上）"""
        handle_ui_exception(self, exc_type, exc_value, exc_tb)

    def push_ui(self, fn, *args):
        """后台线程 → 主线程的唯一入口：只入队，绝不直接碰任何 Tk 对象。

        fn=None 表示沿用旧的进度回调通道（由 _on_refresh_progress 处理）。
        返回 False 说明已进入关闭流程或入队失败，调用方据此放弃这次界面更新。
        """
        if getattr(self, "_closing", False):
            return False
        try:
            # 队列元素是「函数 + 位置参数」的扁平元组，与 _pump_ui 的解包方式一致
            self._ui_q.put((fn,) + tuple(args))
            return True
        except Exception:
            LOG.exception("界面更新入队失败")
            return False

    def _pump_ui(self):
        """主线程统一消费后台线程的进度/结果，避免跨线程调用 Tk"""
        if getattr(self, "_closing", False):
            return
        for _ in range(60):
            try:
                item = self._ui_q.get_nowait()
            except queue.Empty:
                break
            try:
                fn, args = item[0], item[1:]
                if fn is None:
                    self._on_refresh_progress(*args)
                else:
                    fn(*args)
            except Exception:
                LOG.exception("后台回调执行失败")
        if not getattr(self, "_closing", False):
            self._pump_job = self.root.after(80, self._pump_ui)

    def set_status(self, s):
        if getattr(self, "_closing", False):
            return
        s = " ".join(str(s or "").split())
        self.status.configure(text=s if len(s) <= 100 else s[:99] + "…")

    def do_all(self, gen_report=True):
        if getattr(self, "_detecting", False):
            return
        self._detecting = True
        self._want_report = gen_report
        self.btn_detect.config(state="disabled", text="检测中…")
        self._progress_show(indeterminate=True,
                            text="正在检测硬件配置…（约 3-6 秒）" if gen_report
                            else "正在自动读取本机配置…")
        self.dot.configure(fg=C_ACCENT2)
        threading.Thread(target=self._worker, daemon=True).start()

    def _prefill_last_result(self):
        """启动瞬间先用上次检测结果显示首屏，不必等 PowerShell 跑完。
        只在同一台机器、且缓存不超过 7 天时使用；随后 _auto_detect 会用真实结果覆盖。"""
        try:
            with open(LAST_RESULT_PATH, "r", encoding="utf-8") as f:
                cache = json.load(f)
            if not isinstance(cache, dict) or not isinstance(cache.get("cfg"), dict):
                return
            if cache.get("host") != socket.gethostname():
                return
            at = datetime.strptime(str(cache.get("at", "")), "%Y-%m-%d %H:%M:%S")
            if (datetime.now() - at).days > 7:
                return
            self.cfg = cache["cfg"]
            self._render_overview()
            try:
                self._update_perf_tab()
            except Exception:
                LOG.exception("缓存结果刷新性能页失败")
            self.lbl_last.configure(
                text=f"上次检测 {at.strftime('%m-%d %H:%M')}（正在后台刷新）\n"
                     f"{getattr(self, '_rows_n', 0)} 项评测 · {len(self.periphs)} 项外设")
            self.set_status("已显示上次检测结果，正在后台刷新…")
        except FileNotFoundError:
            pass
        except Exception:
            LOG.exception("读取上次检测结果失败（不影响本次检测）")

    def _save_last_result(self, cfg):
        """检测成功后落一份缓存，供下次启动秒开；写失败只记日志"""
        try:
            payload = {"host": socket.gethostname(),
                       "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                       "cfg": cfg}
            os.makedirs(APP_DATA_DIR, exist_ok=True)
            tmp = LAST_RESULT_PATH + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False)
            os.replace(tmp, LAST_RESULT_PATH)
        except Exception:
            LOG.exception("检测结果缓存写入失败")

    def _auto_detect(self):
        if getattr(self, "_closing", False):
            return
        if self.cfg:
            return
        self.do_all(gen_report=False)

    def do_refresh(self, silent=False):
        if getattr(self, "_refreshing", False):
            return
        self._refreshing = True
        self._live_stop = threading.Event()
        self.btn_refresh.config(state="disabled")
        if hasattr(self, "btn_stop"):
            self.btn_stop.config(state="normal")
        if not silent:
            self.set_status("正在获取实时行情（ZOL，约 30-90 秒，可继续操作）…")
        threading.Thread(target=self._refresh_worker, args=(silent,), daemon=True).start()

    def stop_live(self):
        """停止抓取：置位所有在跑的停止标志，线程会在下一条型号前收尾。"""
        hit = False
        for attr in ("_live_stop", "_login_stop"):
            ev = getattr(self, attr, None)
            if ev is not None and not ev.is_set():
                ev.set()
                hit = True
        self.set_status("正在停止抓取，已抓到的条目保留…" if hit else "当前没有在跑的抓取任务")

    # ---------------- 淘宝 / 京东 扫码登录 ----------------
    def _login_state_text(self):
        """右上角/元信息用的登录态文案；取不到就返回空串，不报错。"""
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import session_login
            parts = []
            for s in ("taobao", "jd"):
                st = session_login.status(s)
                parts.append("%s%s" % (st["label"], "✓" if st["logged_in"] else "未登录"))
            return "登录：" + " · ".join(parts)
        except Exception:
            return ""

    def _sync_login_buttons(self):
        """按钮文案跟着登录态走：已登录显示「淘宝 ✓ 退出」，否则「登录淘宝」。"""
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import session_login
        except Exception:
            return
        for site, btn in (("taobao", getattr(self, "btn_login_tb", None)),
                          ("jd", getattr(self, "btn_login_jd", None))):
            if btn is None:
                continue
            try:
                st = session_login.status(site)
                btn.configure(text=("%s ✓ 退出" % st["label"]) if st["logged_in"]
                              else ("登录%s" % st["label"]))
            except Exception:
                pass

    def do_login(self, site):
        if getattr(self, "_logging_in", False):
            self.set_status("登录窗口已打开，请先在窗口里完成扫码")
            self.toast("登录窗口已打开，请先在窗口里完成扫码", "warn")
            return
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import browser_cdp
            import session_login
            if not browser_cdp.find_browser():
                self.toast("未找到 Edge/Chrome，无法打开登录窗口", "warn")
                return
            st = session_login.status(site)
        except Exception as e:
            self.toast("登录组件不可用：%s" % e, "warn")
            return
        label = st.get("label") or site
        if st.get("logged_in"):
            if not messagebox.askyesno(
                    "退出%s登录" % label,
                    "将删除本机保存的%s登录态与专用浏览器缓存（不影响你日常用的浏览器）。\n"
                    "已抓到的实时价会保留在行情里。继续？" % label, parent=self.root):
                return
            session_login.clear_session(site, remove_profile=True)
            self._save_shop_cache_drop_site(site)
            self._update_prices_tab()
            self._sync_login_buttons()
            self.set_status("%s 已退出登录，本机凭据与专用浏览器缓存已删除" % label)
            self.toast("%s 已退出登录，本机凭据已删除" % label, "ok")
            return
        self._logging_in = True
        self._login_stop = threading.Event()
        for b in (getattr(self, "btn_login_tb", None), getattr(self, "btn_login_jd", None)):
            if b is not None:
                b.configure(state="disabled")
        self.set_status("已打开%s登录窗口：请在窗口里扫码，登录成功会自动抓价（约 3-5 分钟）" % label)
        threading.Thread(target=self._login_worker, args=(site,), daemon=True).start()

    def _save_shop_cache_drop_site(self, site):
        """退出登录后，把该站的实时价从快照里摘掉，避免它继续冒充最新零售价。"""
        try:
            shop = _load_shop_cache()
            if not shop:
                return
            for name, hits in list((shop.get("items") or {}).items()):
                if isinstance(hits, dict) and site in hits:
                    hits.pop(site, None)
                if not hits:
                    shop["items"].pop(name, None)
            shop["sites"] = [s for s in (shop.get("sites") or []) if s != site]
            shop["ok"] = len(shop.get("items") or {})
            _save_shop_cache(shop)
        except Exception:
            LOG.debug("清理电商价快照失败", exc_info=True)

    def _login_worker(self, site):
        import session_login
        import fetch_shop
        label = session_login.site_label(site)
        br = None
        try:
            res = session_login.open_login(site, timeout=600, stop=self._login_stop)
            br = res.get("browser")
            if not res.get("ok"):
                self.push_ui(self._on_login_done, site, False, res.get("reason", ""), 0)
                return
            self.push_ui(self.set_status, "%s 登录成功，正在抓取实时价…" % label)
            # 复用同一个浏览器抓价：同一 profile 二次启动会撞单实例锁
            def prog(d, t, name):
                self.push_ui(None, d, t)

            shop = fetch_shop.fetch_shop_prices(sites=[site], browser=br,
                                                progress=prog, stop=self._login_stop)
            merged = shop
            n = 0
            if shop.get("items"):
                # 只抓了这一个站：另一个站仍在登录态时保留它的旧命中，
                # 否则 merge 完只剩单站价，两站取低就失效了
                keep = [s for s in session_login.logged_in_sites() if s != site]
                merged = merge_shop(_load_shop_cache(), shop, keep_sites=keep)
                n = apply_shop(self.prices, merged)
                _save_shop_cache(merged)
            self.push_ui(self._on_login_done, site, True, shop.get("reason", ""), n)
        except Exception as e:
            LOG.exception("登录/抓价线程异常")
            self.push_ui(self._on_login_done, site, False, str(e), 0)
        finally:
            if br is not None:
                try:
                    br.close()
                except Exception:
                    pass

    def _on_login_done(self, site, ok, reason, n):
        self._logging_in = False
        for b in (getattr(self, "btn_login_tb", None), getattr(self, "btn_login_jd", None)):
            if b is not None:
                b.configure(state="normal")
        label = {"taobao": "淘宝", "jd": "京东"}.get(site, site)
        if ok:
            self.set_status("%s 登录成功，已合并 %d 项实时价%s" % (
                label, n, ("（%s）" % reason) if reason else ""))
            self.toast("%s 登录成功，实时价已更新" % label, "ok")
        else:
            self.set_status("%s 登录未完成：%s" % (label, reason or "已取消"))
            self.toast("%s 登录未完成：%s" % (label, reason or "已取消"), "warn")
        self._update_prices_tab()
        self._sync_login_buttons()
        if getattr(self, "cfg", None):
            self._update_plan_tab()

    def _refresh_worker(self, silent):
        try:
            def prog(d, t, name):
                # 队列元素必须是扁平的「函数 + 位置参数」；原来塞成 (None, (d, t))，
                # _pump_ui 解包成 _on_refresh_progress((d, t)) 会 TypeError，
                # 于是实时刷新进度条从来没动过，只在日志里刷「后台回调执行失败」
                if not self.push_ui(None, d, t):
                    return

            ok, total, ts = refresh_live_prices(self.prices, progress=prog,
                                                stop=getattr(self, "_live_stop", None))
            self.push_ui(self._on_refresh_done, ok, total, ts, silent)
        except Exception as e:
            LOG.warning("实时行情刷新失败，回退内置行情", exc_info=True)
            self.push_ui(self._on_refresh_error, str(e), silent)

    def _on_refresh_progress(self, d, t):
        self.set_status(f"正在获取实时行情… {d}/{t}")
        if not self.progress.winfo_manager():
            self.progress.pack(side="right", padx=12, pady=8, before=self.status)
        self.progress["maximum"] = max(t, 1)
        self.progress["value"] = d

    def _on_refresh_done(self, ok, total, ts, silent):
        self._refreshing = False
        self.btn_refresh.config(state="normal")
        if hasattr(self, "btn_stop"):
            self.btn_stop.config(state="disabled")
        self.progress["value"] = 0
        if self.progress.winfo_manager():
            self.progress.pack_forget()
        meta = self.prices.get("meta", {})
        shop_ok = int(meta.get("shop_ok") or 0)
        tail = f"，淘宝/京东实时 {shop_ok} 项" if shop_ok else ""
        if ok > 0:
            self.set_status(f"实时行情已更新：{ts}（已合并 {ok}/{total} 项{tail}，未覆盖项用内置基线）")
            self.lbl_live.configure(text=f"实时合并 {ok}/{total} 项{tail} ｜ {ts}", fg=C_GREEN)
            self.dot.configure(fg=C_GREEN)
        else:
            self.set_status(f"实时获取失败（网络或限流），当前使用内置行情（{meta.get('updated','')}）")
            self.lbl_live.configure(text=f"内置基线 ｜ {meta.get('updated','')}", fg=C_ACCENT2)
            self.dot.configure(fg=C_ACCENT2)
        self._update_prices_tab()
        if self.cfg:
            self._update_plan_tab()
        if not silent:
            self.toast("实时行情已更新" if ok > 0 else "实时抓取失败，已回退内置行情",
                       "ok" if ok > 0 else "warn")

    def _on_refresh_error(self, msg, silent):
        self._refreshing = False
        self.btn_refresh.config(state="normal")
        if hasattr(self, "btn_stop"):
            self.btn_stop.config(state="disabled")
        self.progress["value"] = 0
        if self.progress.winfo_manager():
            self.progress.pack_forget()
        self.set_status(f"实时获取异常，使用内置行情：{msg[:60]}")
        if not silent:
            self.toast("实时抓取异常，已用内置行情", "warn")

    def _worker(self):
        try:
            cfg = run_detect()
            self.push_ui(self._on_detect_done, cfg)
        except Exception as e:
            LOG.exception("硬件检测失败")
            self.push_ui(self._on_error, "检测失败", str(e))

    def _on_detect_done(self, cfg):
        self._detecting = False
        self.btn_detect.config(text="一键检测并生成报告")
        if cfg:
            self.cfg = cfg
            self._save_last_result(cfg)
            try:
                snap_dir = os.path.join(tempfile.gettempdir(), "pc_config_helper", "snapshots")
                os.makedirs(snap_dir, exist_ok=True)
                snap_file = os.path.join(snap_dir, f"snap_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
                with open(snap_file, "w", encoding="utf-8") as f:
                    json.dump(cfg, f, ensure_ascii=False, indent=2)
                # 只保留最近 10 份快照，避免临时目录无限增长
                snaps = sorted(x for x in os.listdir(snap_dir)
                               if x.startswith("snap_") and x.endswith(".json"))
                for old in snaps[:-10]:
                    try:
                        os.remove(os.path.join(snap_dir, old))
                    except Exception:
                        LOG.exception(f"清理旧快照失败：{old}")
            except Exception:
                LOG.exception("配置快照写入失败")
            self._render_overview()
            try:
                self._update_perf_tab()
            except Exception:
                LOG.exception("检测完成后刷新性能评测页失败")
            self.lbl_last.configure(
                text=f"上次检测 {datetime.now().strftime('%m-%d %H:%M')}\n"
                     f"{getattr(self, '_rows_n', 0)} 项评测 · {len(self.periphs)} 项外设")
            if getattr(self, "_want_report", False):
                self._progress_show(indeterminate=True, text="配置检测完成，正在生成报告…")
                self.dot.configure(fg=C_GREEN)
                self.root.update_idletasks()
                self.root.after(50, self._gen_report)
            else:
                self._progress_hide()
                self.set_status("已自动读取本机配置，点「一键检测并生成报告」查看完整评测")
                self.dot.configure(fg=C_GREEN)
                self.btn_detect.config(state="normal")
                self.toast("本机配置已读取完成", "ok")
        else:
            self._progress_hide()
            self.set_status("检测未返回有效数据，请稍后重试")
            self.hw_empty.configure(text="检测未返回数据，请点「一键检测并生成报告」重试", fg=C_ACCENT2)
            self.btn_detect.config(state="normal")
            self.toast("检测未返回数据，请重试", "warn")

    def _gen_report(self):
        try:
            tmp = generate_and_open(self.cfg, self.prices, self.periphs,
                                    budget=self.budget_var.get(), usage=self.usage_var.get())
            self.last_report = tmp
            self.btn_save.configure(state="normal")
            self.btn_open.configure(state="normal")
            self._progress_hide()
            self.set_status("报告已生成并打开浏览器")
            self._update_plan_tab()
            self.btn_detect.config(state="normal")
            self.toast("报告已生成，已在浏览器打开", "ok")
        except Exception as e:
            LOG.exception("报告生成失败")
            self._progress_hide()
            self._on_error("报告生成失败",
                           f"{e}\n\n日志：{os.path.join(tempfile.gettempdir(), 'pc_config_helper', 'logs', 'app.log')}")

    def open_report(self):
        if not self.last_report or not os.path.exists(self.last_report):
            self.toast("还没有可打开的报告，请先生成", "warn")
            return
        try:
            webbrowser.open("file:///" + self.last_report.replace("\\", "/"))
            self.toast("已在浏览器打开上次报告", "info")
        except Exception as e:
            self._on_error("打开失败", str(e))

    def save_report(self):
        from tkinter import filedialog
        if not self.last_report:
            self.toast("请先生成报告再保存副本", "warn")
            return
        try:
            path = filedialog.asksaveasfilename(
                title="保存报告副本", defaultextension=".html",
                initialfile="电脑配置评测与升级报告.html",
                filetypes=[("HTML 文件", "*.html")])
            if path:
                with open(self.last_report, "r", encoding="utf-8") as src, open(path, "w", encoding="utf-8") as dst:
                    dst.write(src.read())
                self.set_status(f"已保存：{path}")
                self.toast("报告副本已保存", "ok")
        except Exception as e:
            self._on_error("保存失败", str(e))

    def _on_error(self, title, msg):
        self._detecting = False
        self.set_status(f"{title}：{msg}")
        self._progress_hide()
        self.btn_detect.config(state="normal", text="一键检测并生成报告")
        messagebox.showerror(title, msg, parent=self.root)

    def copy_config(self):
        if not getattr(self, "cfg", None):
            self.toast("请先检测配置", "warn")
            return
        cfg = self.cfg
        cpu = cfg.get("cpu", {})
        mb = cfg.get("motherboard", {})
        ram = cfg.get("ram", {})
        SKIP_GPU = ("Virtual", "GameViewer", "Remote Display", "Basic Microsoft", "Continuous")
        gpus = [g.get("name", "") for g in cfg.get("gpu", []) if not any(k in g.get("name", "") for k in SKIP_GPU)]
        disks = [d.get("model", "") for d in cfg.get("disks", [])]
        periph_txt = ""
        for p in self.periphs:
            periph_txt += f"  {p.get('part','')}: {p.get('model','')} {p.get('spec','')}\n"
        try:
            import build_report
            rtype = build_report.ram_type_name(ram)
            rspeed = build_report.ram_speed(ram)
            ram_line = f"{ram.get('total_gb',0)}GB {rtype} {rspeed}MHz"
        except Exception:
            ram_line = f"{ram.get('total_gb',0)}GB 未知"
        txt = f"""【我的配置】
CPU: {cpu.get('name','')} ({cpu.get('cores',0)}核{cpu.get('threads',0)}线程)
主板: {mb.get('manufacturer','')} {mb.get('product','')}
内存: {ram_line}
显卡: {' / '.join(gpus) if gpus else '核显'}
硬盘: {' / '.join(disks) if disks else '未知'}
外设:
{periph_txt}
"""
        self.root.clipboard_clear()
        self.root.clipboard_append(txt)
        self.set_status("配置已复制到剪贴板")
        self.toast("配置已复制，可直接粘贴发帖或询价", "ok")

    def copy_shopping_list(self):
        if not getattr(self, "cfg", None):
            self.toast("请先生成升级方案（先检测配置）", "warn")
            return
        try:
            import build_report
            psu_watt = build_report.get_max_psu_watt(self.periphs)
            plan = build_report.gen_upgrade_plan(self.cfg, self.prices, psu_watt,
                                                 budget=self.budget_var.get(),
                                                 usage=self.usage_var.get(),
                                                 periphs=self.periphs)
            if not plan:
                self.toast("暂无升级方案（整机已成型）", "info")
                return
            best = plan[0]
            txt = f"【升级购物清单 · {best['title']}】\n预算：{best['budget']}\n\n"
            for it in best["items"]:
                ptxt = self._plan_price_text(it.get("price"), grouped=False)
                if it.get("est") and ptxt != "—":
                    ptxt += "（估算）"
                txt += f"  {it['part']}: {it['model']}  {ptxt}\n"
            txt += "\n注：价格为参考价，实际以电商页面为准。"
            self.root.clipboard_clear()
            self.root.clipboard_append(txt)
            self.set_status("购物清单已复制到剪贴板")
            self.toast("升级方案购物清单已复制", "ok")
        except Exception as e:
            self._on_error("复制失败", str(e))

    def open_data_dir(self):
        """打开本机数据目录（缓存、历史、会话），排障和备份都在这里。"""
        try:
            os.makedirs(APP_DATA_DIR, exist_ok=True)
            if hasattr(os, "startfile"):
                os.startfile(APP_DATA_DIR)
            else:
                webbrowser.open("file:///" + APP_DATA_DIR.replace("\\", "/"))
            self.set_status("已打开数据目录：%s" % APP_DATA_DIR)
        except Exception as e:
            self._on_error("打开数据目录失败", str(e))

    def _price_filtered_pairs(self):
        import page_actions
        cat = self.price_cat_var.get() if hasattr(self, "price_cat_var") else "全部"
        only_live = bool(self.price_live_only_var.get()) if hasattr(
            self, "price_live_only_var") else False
        sort_sel = self.price_sort_var.get() if hasattr(self, "price_sort_var") else "默认"
        return page_actions.price_items(self.prices, cat, only_live,
                                        self._price_kw_value(), sort_sel)

    PRICE_KW_PH = "型号 / 定位关键字"

    def _price_kw_value(self):
        """关键字输入框的真实内容：占位提示不算关键字，否则整表会被过滤成 0 行。"""
        if not hasattr(self, "price_kw_var"):
            return ""
        val = self.price_kw_var.get().strip()
        return "" if val == self.PRICE_KW_PH else val

    def export_prices_csv(self):
        import page_actions
        from tkinter import filedialog
        try:
            pairs = self._price_filtered_pairs()
            if not pairs:
                self.toast("当前筛选没有可导出的行情行", "warn")
                return
            path = filedialog.asksaveasfilename(
                title="导出行情 CSV", defaultextension=".csv",
                initialfile="电脑智评-实时行情.csv",
                filetypes=[("CSV 文件", "*.csv")])
            if not path:
                return
            page_actions.write_csv(path, page_actions.PRICE_HEADERS,
                                   page_actions.price_rows(pairs))
            self.set_status("行情已导出 %d 项：%s" % (len(pairs), path))
            self.toast("行情 CSV 已导出（%d 项，当前筛选范围）" % len(pairs), "ok")
        except Exception as e:
            self._on_error("导出失败", str(e))

    def _price_selected_entry(self):
        sel = self.tree_prices.selection()
        if not sel:
            return None
        return getattr(self, "_price_rows", {}).get(sel[0])

    def _price_open_selected(self):
        """双击行情行：有链接就去比价页，没有就弹这一条的口径说明。"""
        entry = self._price_selected_entry()
        if not entry:
            return
        import page_actions
        cname, it = entry
        link = page_actions.price_link(it)
        if link:
            webbrowser.open(link)
            self.set_status("已打开比价页：%s" % it.get("name", ""))
            return
        self._show_text_window("%s · 行情详情" % it.get("name", ""),
                              page_actions.price_detail_text(cname, it))

    def show_price_for(self, name):
        """从别的页面（硬件天梯）跳过来比价：切页 + 用型号当关键字筛行情。"""
        name = str(name or "").strip()
        try:
            self.show_page("prices")
        except Exception:
            LOG.debug("切到行情页失败", exc_info=True)
            return
        if not name:
            return
        try:
            if hasattr(self, "price_cat_var"):
                self.price_cat_var.set("全部")
            if hasattr(self, "price_live_only_var"):
                self.price_live_only_var.set(False)
            if hasattr(self, "price_sort_var"):
                self.price_sort_var.set("默认")
            if hasattr(self, "price_kw_var"):
                self.price_kw_var.set(name)
            self._update_prices_tab()
            hit = len(self._price_rows)
            if hit:
                self.set_status("已按「%s」在行情页筛出 %d 项" % (name, hit))
                self.toast("行情页：%s 命中 %d 项" % (name, hit), "ok")
                return
            # 天梯用的是全名（GeForce / NVIDIA 前缀），行情库多为短名：去掉厂商前缀再试一次
            short = name
            for prefix in ("GeForce ", "NVIDIA ", "AMD ", "Intel ", "Core ", "Radeon "):
                if short.startswith(prefix):
                    short = short[len(prefix):].strip()
            if short and short != name and hasattr(self, "price_kw_var"):
                self.price_kw_var.set(short)
                self._update_prices_tab()
                hit = len(self._price_rows)
                if hit:
                    self.set_status("已按「%s」筛出 %d 项（原型号前缀是厂商名，按短名匹配）"
                                    % (short, hit))
                    self.toast("行情页：%s 命中 %d 项" % (short, hit), "ok")
                    return
            # 两边都没有：清空关键字回到全库，别把用户留在空表前面
            n_all = sum(len(c.get("items") or [])
                        for c in (self.prices or {}).get("categories") or [])
            if hasattr(self, "price_kw_var"):
                self.price_kw_var.set("")
            self._update_prices_tab()
            self.set_status("行情库里没有「%s」，已回到全库 %d 项（天梯型号与 DIY 行情清单不完全重合）"
                            % (name, n_all))
            self.toast("行情库里没有「%s」，已显示全库 %d 项" % (name, n_all), "warn")
        except Exception as e:
            self._on_error("跳转行情失败", str(e))

    def show_price_history(self):
        """选中型号的本机历史价（price_history.jsonl，天梯采集累积的样本）。"""
        import page_actions
        entry = self._price_selected_entry()
        if not entry:
            self.toast("先在表里选中一个型号", "warn")
            return
        cname, it = entry
        name = it.get("name", "")
        try:
            import price_hist
            recs = price_hist.load(name)
            agg = price_hist.agg(name)
        except Exception as e:
            self._on_error("读取历史价失败", str(e))
            return
        rows = [(r.get("at", ""), r.get("price"), r.get("platform") or r.get("source", ""))
                for r in recs]
        text = page_actions.price_history_text(name, rows)
        if agg:
            text += "\n\n" + price_hist.describe(agg)
        else:
            text += "\n\n该型号只有行情库基线价，本机还没有实时采集样本。"
        text += "\n\n注：历史价只来自本机成功采集的记录；失败不写、不覆盖。"
        self._show_text_window("%s · 本机历史价" % name, text)

    def _show_text_window(self, title, text):
        """通用只读文本窗（详情/历史/结论），带「复制全文」。"""
        win = tk.Toplevel(self.root)
        win.title(title)
        win.configure(bg=C_BG)
        win.geometry("640x460")
        win.transient(self.root)
        head = tk.Frame(win, bg=C_BG)
        head.pack(fill="x", padx=16, pady=(12, 6))
        tk.Label(head, text=title, bg=C_BG, fg=C_TEXT, font=fnt(11, "bold")).pack(side="left")
        body = tk.Text(win, bg=C_CARD2, fg=C_TEXT, relief="flat", font=fnt(10),
                       wrap="char", padx=12, pady=10)
        body.pack(fill="both", expand=True, padx=16, pady=(0, 8))
        body.insert("1.0", text)
        body.configure(state="disabled")

        def _copy():
            win.clipboard_clear()
            win.clipboard_append(text)
            self.toast("已复制到剪贴板", "ok")

        btns = tk.Frame(win, bg=C_BG)
        btns.pack(fill="x", padx=16, pady=(0, 12))
        mk_button(btns, "复制全文", _copy, kind="soft", font_size=9).pack(side="left")
        mk_button(btns, "关闭", win.destroy, kind="ghost", font_size=9).pack(side="right")

    def export_periphs_csv(self):
        import page_actions
        from tkinter import filedialog
        try:
            if not self.periphs:
                self.toast("还没有录入外设", "warn")
                return
            path = filedialog.asksaveasfilename(
                title="导出外设 CSV", defaultextension=".csv",
                initialfile="电脑智评-我的外设.csv",
                filetypes=[("CSV 文件", "*.csv")])
            if not path:
                return
            rows = [(p.get("part", ""), p.get("model", ""), p.get("spec", ""),
                     p.get("score", ""), p.get("note", "")) for p in self.periphs]
            page_actions.write_csv(path, page_actions.PERIPH_HEADERS, rows)
            self.set_status("外设已导出 %d 项：%s" % (len(rows), path))
            self.toast("外设 CSV 已导出", "ok")
        except Exception as e:
            self._on_error("导出失败", str(e))

    def export_status_csv(self):
        import page_actions
        from tkinter import filedialog
        try:
            import build_report
            statuses = build_report.build_parts_status(self.cfg, self.periphs)
            if not statuses:
                self.toast("还没有可导出的部件状态，先检测配置", "warn")
                return
            path = filedialog.asksaveasfilename(
                title="导出装机进度 CSV", defaultextension=".csv",
                initialfile="电脑智评-装机进度.csv",
                filetypes=[("CSV 文件", "*.csv")])
            if not path:
                return
            page_actions.write_csv(path, page_actions.STATUS_HEADERS,
                                   page_actions.status_rows(statuses))
            self.set_status("装机进度已导出：%s" % path)
            self.toast("装机进度 CSV 已导出", "ok")
        except Exception as e:
            self._on_error("导出失败", str(e))

    def set_status_selected(self):
        """给选中的外设条目改状态（在役/已装机/待装机/已退役/备用）。

        系统检测到的部件（CPU/显卡/主板/内存/硬盘）状态由检测结果决定，不给改；
        外设条目改的是它的 part 文本，报告与方案页会跟着一起变。
        """
        import page_actions
        entry = getattr(self, "_status_rows", {}).get(
            self.tree_status.selection()[0]) if self.tree_status.selection() else None
        if not entry:
            self.toast("先在表里选中一行", "warn")
            return
        part, model, _st, idx = entry
        if idx is None:
            self.toast("%s 的状态来自检测结果，不能手改（可在外设里登记实际型号）" % part, "warn")
            return
        cur = self.periphs[idx]
        menu = tk.Menu(self.root, tearoff=0, bg=C_CARD2, fg=C_TEXT,
                       activebackground=C_ACCENT, activeforeground=C_ON_ACCENT,
                       bd=0, font=fnt(9))
        for state in page_actions.PART_STATES:
            menu.add_command(
                label=state,
                command=lambda s=state, i=idx: self._apply_part_state(i, s))
        try:
            menu.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())
        finally:
            menu.grab_release()

    def _apply_part_state(self, index, state):
        import page_actions
        try:
            p = self.periphs[index]
            old = p.get("part", "")
            p["part"] = page_actions.set_part_state(old, state)
            path = save_peripheral_doc(self.periphs)
            self._update_status_tab()
            self._update_periphs_tab()
            if self.cfg:
                self._update_plan_tab()
            self.set_status("「%s」→「%s」，已写入 %s" % (old, p["part"], path))
            self.toast("状态已改为「%s」并保存" % state, "ok")
        except Exception as e:
            self._on_error("保存状态失败", str(e))

    def export_plan_markdown(self):
        import page_actions
        from tkinter import filedialog
        if not getattr(self, "cfg", None):
            self.toast("请先检测配置再导出方案", "warn")
            return
        try:
            import build_report
            psu_watt = build_report.get_max_psu_watt(self.periphs)
            plan = build_report.gen_upgrade_plan(self.cfg, self.prices, psu_watt,
                                                 budget=self.budget_var.get(),
                                                 usage=self.usage_var.get(),
                                                 periphs=self.periphs)
            if not plan:
                self.toast("当前没有可执行的升级方案（整机已成型）", "info")
                return
            path = filedialog.asksaveasfilename(
                title="导出升级方案", defaultextension=".md",
                initialfile="电脑智评-升级方案.md",
                filetypes=[("Markdown 文件", "*.md"), ("文本文件", "*.txt")])
            if not path:
                return
            try:
                meta = build_report.price_freshness(self.prices)
            except Exception:
                meta = ""
            meta = "预算：%s ｜ 用途：%s ｜ %s" % (
                self.budget_var.get(), self.usage_var.get(), meta)
            note = "价格为参考价，下单前以电商页面实时价为准；缺价显示「—」，不估算。"
            with open(path, "w", encoding="utf-8") as f:
                f.write(page_actions.plan_markdown(plan, meta=meta, note=note))
            self.set_status("升级方案已导出：%s" % path)
            self.toast("升级方案 Markdown 已导出", "ok")
        except Exception as e:
            self._on_error("导出失败", str(e))

    def copy_db_models(self):
        sel = list(self.tree_db.selection())
        if not sel:
            self.toast("先在结果表选中型号", "warn")
            return
        names = []
        for iid in sel:
            vals = self.tree_db.item(iid, "values")
            if vals:
                names.append(str(vals[0]))
        text = "、".join(names)
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.set_status("已复制 %d 个型号" % len(names))
        self.toast("型号已复制，可直接粘贴搜索或发帖", "ok")

    def export_db_csv(self):
        import page_actions
        from tkinter import filedialog
        try:
            rows = [self.tree_db.item(iid, "values") for iid in self.tree_db.get_children()]
            if not rows:
                self.toast("结果表还是空的，先搜索或匹配本机配置", "warn")
                return
            path = filedialog.asksaveasfilename(
                title="导出数据库结果 CSV", defaultextension=".csv",
                initialfile="电脑智评-硬件数据库结果.csv",
                filetypes=[("CSV 文件", "*.csv")])
            if not path:
                return
            page_actions.write_csv(path, page_actions.DB_HEADERS,
                                   page_actions.db_rows_from_tree(rows))
            self.set_status("数据库结果已导出 %d 条：%s" % (len(rows), path))
            self.toast("数据库结果 CSV 已导出", "ok")
        except Exception as e:
            self._on_error("导出失败", str(e))

    def copy_perf_summary(self):
        """把性能评测页现有结论拼成文本复制（不改写、不补造数据）。"""
        import page_actions
        if not getattr(self, "cfg", None):
            self.toast("请先检测配置", "warn")
            return
        try:
            items = []
            for iid in self.tree_perf.get_children():
                v = self.tree_perf.item(iid, "values")
                if v and len(v) >= 4:
                    items.append("%s %s：%s（%s）" % (v[0], v[1], v[2], v[3]))
            scenes = []
            for iid in self.tree_perf_scene.get_children():
                v = self.tree_perf_scene.item(iid, "values")
                if v and len(v) >= 2:
                    scenes.append("%s：%s" % (v[0], v[1]))
            bottle = self.txt_perf_bottle.get("1.0", "end").strip()
            text = page_actions.perf_summary_text(
                self.lbl_perf_summary.cget("text"),
                self.lbl_perf_complete.cget("text"),
                self.lbl_perf_data.cget("text"),
                items, [bottle] if bottle else [], scenes)
            text = text.replace("瓶颈分析：\n  ", "瓶颈分析：\n")
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.set_status("性能评测结论已复制")
            self.toast("评测结论已复制（含瓶颈与适用场景）", "ok")
        except Exception as e:
            self._on_error("复制失败", str(e))

    def show_help(self):
        if getattr(self, "_help_win", None) is not None:
            try:
                self._help_win.lift()
                return
            except Exception:
                self._help_win = None
        win = tk.Toplevel(self.root)
        self._help_win = win
        win.title("使用说明")
        win.configure(bg=C_BG)
        w, h = 680, 700
        x = self.root.winfo_rootx() + (self.root.winfo_width() - w) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - h) // 2
        win.geometry(f"{w}x{h}+{max(0, x)}+{max(0, y)}")
        win.transient(self.root)
        win.grab_set()

        head = tk.Frame(win, bg=C_BG)
        head.pack(fill="x", padx=22, pady=(18, 10))
        tk.Frame(head, bg=C_ACCENT, width=4, height=22).pack(side="left", padx=(0, 10))
        tk.Label(head, text="使用说明与快捷键", bg=C_BG, fg=C_TEXT,
                 font=fnt(13, "bold")).pack(side="left")

        box = tk.Frame(win, bg=C_CARD, highlightbackground=C_BORDER, highlightthickness=1)
        box.pack(fill="both", expand=True, padx=22, pady=(0, 10))
        txt = tk.Text(box, bg=C_CARD, fg=C_TEXT_SOFT, relief="flat", bd=0,
                      font=fnt(10), wrap="char", padx=16, pady=12, height=24,
                      insertbackground=C_TEXT, highlightthickness=0, spacing1=2, spacing3=3)
        txt.pack(fill="both", expand=True)
        txt.insert("1.0", """【八个页面做什么】
1. 概览与评测
   启动后自动检测 CPU/主板/内存/显卡/硬盘/系统，给出评分与短板，并生成 HTML 报告。
2. 实时行情
   从 ZOL 抓取各平台商家报价（约 30-90 秒，可边等边用），失败自动回退内置基线；当天已抓过不重复抓取。
   右上「登录淘宝 / 登录京东」会打开一个独立浏览器窗口，你自己扫码登录后，
   程序用你的账号把搜索页渲染出来读最新零售价（单线程、每条间隔 6-10 秒、
   遇验证码即停，只读搜索页，不下单不加购不评价）。这类「电商实时价」是
   现价最高优先级：实时价 > ZOL 电商挂价 > ZOL 参考报价 > 内置基线。
   登录可随时点同按钮退出，凭据与浏览器缓存会一起删除，只留在本机。
3. 我的外设
   电源/散热/机箱/显示器系统检测不到，点「编辑外设」手动维护，报告与方案会自动采用。
4. 升级方案
   按短板 + 电源上限 + 预算/用途给出方案，并附四档整机推荐配置单（按实时价计算）。
5. 装机进度
   每个部件使用中/已装机/待装机/已退役/备用的状态清单。
6. 硬件数据库
   CPU/GPU 规格与基准成绩分开查询；来源、更新时间、可信度逐条标注，检测型号匹配失败显示「数据库暂未收录」。
7. 硬件天梯
   处理器/显卡/主板/内存/电源/散热器六类榜单，可按名次或定位分或价格排序、按型号搜索、按品牌筛选；
   勾选型号可「加入对比」并排看参数差异（同类别最多 4 款）；「收藏」会记到本机用户目录；
   详情面板给参数、价格快照（采集日、是否较旧、走势）与本机记录的历史快照；收藏或任意型号可设目标价，
   程序每 30 分钟比对一次快照价，跌破目标价弹提示并留记录。定位分是档位估算，不是实测跑分。
8. 性能评测
   CPU 单核/多核、GPU 图形/计算分项目比较；无正式成绩显示未知。瓶颈分析逐条给出结论、依据、来源、可信度与可能误判，不按型号自动判定升级。

【快捷键】
   F5          刷新实时行情
   Ctrl+R      重新检测并生成报告
   Ctrl+1~8    切换到第 1~8 个页面
   Ctrl+T      深色 / 浅色主题切换
   F1          打开本说明
   Esc         关闭本窗口

【外观】
   顶栏右侧「切换到浅色 / 切换到深色」按钮，或按 Ctrl+T，可在深色（黑底白字）
   与浅色（白底黑字）之间切换。选择会记到 %APPDATA%\\pc_config_helper\\settings.json，
   下次打开沿用上次的主题。

【表格操作】
   双击任意一行：复制该行内容到剪贴板
   右键任意一行：菜单中复制
   滚轮：直接滚动表格

【小提示】
   窗口大小与位置会自动记住，下次打开保持原样。
   生成报告后，「打开报告」按钮可随时再次打开上一次的报告。""")
        txt.configure(state="disabled")

        foot = tk.Frame(win, bg=C_BG)
        foot.pack(fill="x", padx=22, pady=(8, 16))
        tk.Label(foot, text=f"{VERSION} · 单文件运行，不写入程序目录", bg=C_BG,
                 fg=C_MUTED, font=fnt(8)).pack(side="left")
        mk_button(foot, "知道了", self._close_help, kind="primary").pack(side="right")

        win.bind("<Escape>", lambda e: self._close_help())
        win.protocol("WM_DELETE_WINDOW", self._close_help)
        win.update_idletasks()
        need = win.winfo_reqheight()
        if need > h:
            win.geometry(f"{w}x{min(need + 4, self.root.winfo_screenheight() - 60)}")

    def _close_help(self):
        try:
            if getattr(self, "_help_win", None) is not None:
                self._help_win.grab_release()
                self._help_win.destroy()
        except Exception:
            pass
        self._help_win = None

    def import_peripherals_by_paste(self):
        """批量粘贴导入：一段文字 -> 识别 -> 预览里逐条改型号/规格/备注/分数 -> 一次性入库。"""
        import periph_parse as PP

        win = tk.Toplevel(self.root)
        win.title("批量粘贴导入外设")
        win.geometry("940x700")
        win.configure(bg=C_BG)
        win.transient(self.root)

        input_box = tk.Frame(win, bg=C_BG)
        input_box.pack(fill="both", expand=True)
        tk.Label(input_box, text="把外设清单整段粘进来，一行一个部件；识别后可在预览里逐条改型号 / 规格 / 备注再添加",
                 font=fnt(10), fg=C_TEXT, bg=C_BG).pack(anchor="w", padx=18, pady=(14, 2))
        tk.Label(input_box,
                 text="示例：电源 鑫谷 GM850W 850W 金牌全模组 ATX3.1 已装机\n"
                      "　　　显示器 雷神 JQ27F210 27寸 2K 210Hz | 办公副屏\n"
                      "　　　散热 瓦尔基里 EL125 双塔6热管 260W解热 高157mm 备注:压 14600KF 有余量",
                 font=fnt(9), fg=C_MUTED, bg=C_BG, justify="left").pack(anchor="w", padx=18)

        txt = tk.Text(input_box, height=14, font=fnt(10), bg=C_CARD, fg=C_TEXT,
                      insertbackground=C_TEXT, relief="flat", wrap="word", padx=10, pady=8,
                      highlightthickness=1, highlightbackground=C_BORDER, highlightcolor=C_ACCENT)
        txt.pack(fill="both", expand=True, padx=18, pady=(8, 0))

        foot_in = tk.Frame(win, bg=C_BG)
        foot_in.pack(fill="x", padx=18, pady=12)
        foot_pre = tk.Frame(win, bg=C_BG)

        preview_box = tk.Frame(win, bg=C_BG)
        preview_rows = []
        preview_items = []

        def close_win():
            win.destroy()

        def commit():
            # 先留内存快照：写盘失败必须回滚，否则界面显示已导入、磁盘里却没有
            snapshot = list(self.periphs)
            added = 0
            for row in preview_rows:
                if not row["use"].get():
                    continue
                it = dict(row["item"])
                it["model"] = row["model"].get().strip()
                it["spec"] = row["spec"].get().strip()
                it["note"] = row["note"].get().strip()
                try:
                    it["score"] = max(0.0, min(10.0, float(row["score"].get())))
                except (TypeError, ValueError):
                    pass
                self.periphs.append(it)
                added += 1
            if not added:
                messagebox.showinfo("未添加", "没有勾选任何条目。", parent=win)
                return
            try:
                path = save_peripheral_doc(self.periphs)
            except Exception as e:
                self.periphs[:] = snapshot
                LOG.exception("外设保存失败，已回滚本次导入")
                try:
                    self._update_periphs_tab()
                except Exception:
                    LOG.debug("回滚后刷新外设列表失败", exc_info=True)
                messagebox.showerror("保存失败",
                                     "%s\n\n本次没有写入文件，已撤销刚才的导入，请检查目录权限后重试。" % e,
                                     parent=win)
                return
            self._update_periphs_tab()
            if self.cfg:
                self._render_overview()
                self._update_plan_tab()
            win.destroy()
            self.toast("已导入 %d 项外设" % added)
            messagebox.showinfo("已导入",
                                "新增 %d 项，外设共 %d 项。\n已写入：%s\n重启后仍然有效。" %
                                (added, len(self.periphs), path))

        def render_preview(items, warns):
            input_box.pack_forget()
            foot_in.pack_forget()
            for w in preview_box.winfo_children():
                w.destroy()
            preview_rows.clear()
            foot_pre.pack(side="bottom", fill="x", padx=18, pady=10)
            preview_box.pack(fill="both", expand=True, padx=18, pady=(12, 4))

            head = tk.Frame(preview_box, bg=C_BG)
            head.pack(fill="x")
            tk.Label(head, text="识别到 %d 项，确认无误后点「添加选中项」" % len(items),
                     font=fnt(10, "bold"), fg=C_TEXT, bg=C_BG).pack(side="left")
            if warns:
                tk.Label(head, text="有 %d 行没认出来" % len(warns), font=fnt(9),
                         fg=C_ACCENT2, bg=C_BG).pack(side="left", padx=10)

            sf = ScrollFrame(preview_box, bg=C_BG)
            sf.pack(fill="both", expand=True, pady=(6, 0))
            grid = sf.body
            grid.configure(bg=C_BG)
            for c, w in ((0, 34), (1, 96), (2, 150), (3, 226), (4, 44), (5, 180)):
                grid.grid_columnconfigure(c, minsize=w, weight=1 if c in (2, 3, 5) else 0)

            for c, t in enumerate(("加入", "类型", "型号", "规格", "评分", "备注")):
                tk.Label(grid, text=t, font=fnt(9, "bold"), fg=C_MUTED, bg=C_BG,
                         anchor="w").grid(row=0, column=c, sticky="we", padx=4, pady=(2, 4))

            existing = {PP.dedupe_key(p) for p in self.periphs}
            seen = set()
            for i, it in enumerate(items, start=1):
                key = PP.dedupe_key(it)
                dup = key in existing or key in seen
                seen.add(key)
                use = tk.BooleanVar(value=not dup)
                part = it.get("part", "")
                label = part + ("（已存在）" if dup else "")
                tk.Checkbutton(grid, variable=use, bg=C_BG, activebackground=C_BG,
                               highlightthickness=0, bd=0).grid(row=i, column=0, padx=4, pady=3)
                tk.Label(grid, text=label, font=fnt(9), fg=C_MUTED if dup else C_TEXT,
                         bg=C_BG, anchor="w").grid(row=i, column=1, sticky="we", padx=4)
                model = tk.StringVar(value=it.get("model", ""))
                spec = tk.StringVar(value=it.get("spec", ""))
                score = tk.StringVar(value=str(it.get("score", 7.0)))
                note = tk.StringVar(value=it.get("note", ""))
                for c, var in ((2, model), (3, spec), (4, score), (5, note)):
                    tk.Entry(grid, textvariable=var, font=fnt(9), bg=C_CARD, fg=C_TEXT,
                             insertbackground=C_TEXT, relief="flat", highlightthickness=1,
                             highlightbackground=C_BORDER).grid(row=i, column=c, sticky="we",
                                                                 padx=4, pady=3)
                preview_rows.append({"use": use, "item": it, "model": model,
                                     "spec": spec, "score": score, "note": note, "dup": dup})

            if warns:
                tk.Label(preview_box, text="未识别：" + "；".join(w[:40] for w in warns[:3]),
                         font=fnt(8), fg=C_MUTED, bg=C_BG, wraplength=780,
                         justify="left").pack(anchor="w", pady=(4, 0))

            for w in foot_pre.winfo_children():
                w.destroy()
            mk_button(foot_pre, "返回修改", lambda: back_to_input(), kind="ghost",
                      font_size=9, padx=14, pady=6).pack(side="left")
            n_new = sum(1 for r in preview_rows if not r["dup"])
            mk_button(foot_pre, "添加选中项（%d）" % n_new, commit, kind="primary",
                      font_size=9, padx=16, pady=6).pack(side="left", padx=8)
            mk_button(foot_pre, "取消", close_win, kind="ghost", font_size=9,
                      padx=14, pady=6).pack(side="right")

        def back_to_input():
            foot_pre.pack_forget()
            preview_box.pack_forget()
            input_box.pack(fill="both", expand=True)
            foot_in.pack(fill="x", padx=18, pady=12)

        def do_parse():
            items, warns = PP.parse_text(txt.get("1.0", "end"))
            if not items:
                messagebox.showwarning(
                    "没识别出外设",
                    "没有识别到部件。请确认每行都带类型词（电源 / 散热 / 机箱 / 显示器 / 风扇）。",
                    parent=win)
                return
            render_preview(items, warns)

        mk_button(foot_in, "识别预览", do_parse, kind="primary", font_size=9,
                  padx=16, pady=6).pack(side="left")
        mk_button(foot_in, "取消", close_win, kind="ghost", font_size=9,
                  padx=14, pady=6).pack(side="right")

    def edit_peripherals(self):
        from tkinter import simpledialog, Listbox
        win = tk.Toplevel(self.root)
        win.title("编辑外设配置")
        win.geometry("560x460")
        win.configure(bg=C_BG)
        win.transient(self.root)

        tk.Label(win, text="电源 / 散热 / 机箱 / 显示器等系统检测不到的部件",
                 font=fnt(9), fg=C_MUTED, bg=C_BG).pack(pady=(14, 6))

        lb = Listbox(win, font=fnt(10), bg=C_CARD, fg=C_TEXT, relief="flat",
                     selectbackground=C_LIST_SEL, width=60, highlightthickness=0, bd=0,
                     activestyle="none")
        lb.pack(padx=18, pady=6, fill="both", expand=True)

        def refresh_list():
            lb.delete(0, "end")
            for i, p in enumerate(self.periphs):
                note = (p.get("note") or "").strip()
                tail = f"｜备注：{note}" if note else ""
                lb.insert("end", f"{i+1}.  [{p.get('part','')}] {p.get('model','')} {p.get('spec','')}  "
                                 f"(评分{p.get('score',5)}){tail}")

        refresh_list()

        def add_item():
            part = simpledialog.askstring("添加外设", "部件名（如：电源/散热/机箱/显示器）", parent=win)
            if not part:
                return
            model = simpledialog.askstring("添加外设", "型号（如：850W 金牌全模组）", parent=win) or ""
            spec = simpledialog.askstring("添加外设", "规格（如：850W金牌）", parent=win) or ""
            score = simpledialog.askfloat("添加外设", "评分(0-10)", parent=win, minvalue=0, maxvalue=10)
            if score is None:
                score = 5.0
            note = simpledialog.askstring("添加外设", "备注", parent=win) or ""
            self.periphs.append({"part": part, "model": model, "spec": spec, "score": score, "note": note})
            refresh_list()

        def del_item():
            sel = lb.curselection()
            if not sel:
                return
            idx = sel[0]
            if messagebox.askyesno("删除", f"删除第 {idx+1} 项？", parent=win):
                self.periphs.pop(idx)
                refresh_list()

        def save_close():
            try:
                path = save_peripheral_doc(self.periphs)
                self._update_periphs_tab()
                if self.cfg:
                    self._render_overview()
                    self._update_plan_tab()
                messagebox.showinfo("已保存", f"外设已更新（{len(self.periphs)} 项）\n"
                                              f"已写入：{path}\n重启后仍然有效。", parent=win)
                win.destroy()
            except Exception as e:
                LOG.exception("外设保存失败")
                messagebox.showerror("保存失败",
                                     f"{e}\n\n未写入任何文件，当前修改仍保留在本窗口；"
                                     "请检查目录权限后重试。", parent=win)

        btns = tk.Frame(win, bg=C_BG)
        btns.pack(pady=10)
        def edit_note():
            sel = lb.curselection()
            if not sel:
                messagebox.showinfo("编辑备注", "先在列表里选中一项。", parent=win)
                return
            idx = sel[0]
            cur = self.periphs[idx].get("note", "")
            note = simpledialog.askstring("编辑备注", "备注（可留空）", parent=win, initialvalue=cur)
            if note is None:
                return
            self.periphs[idx]["note"] = note
            refresh_list()
            lb.selection_set(idx)

        mk_button(btns, "添加", add_item, kind="primary", font_size=9, padx=14, pady=6).grid(row=0, column=0, padx=4)
        mk_button(btns, "编辑备注", edit_note, kind="soft", font_size=9, padx=14, pady=6).grid(row=0, column=1, padx=4)
        mk_button(btns, "删除", del_item, kind="danger", font_size=9, padx=14, pady=6).grid(row=0, column=2, padx=4)
        mk_button(btns, "保存并关闭", save_close, kind="ghost", font_size=9, padx=14, pady=6).grid(row=0, column=3, padx=4)


def run_selftest(argv):
    """无界面自检（供发布验收）：app.exe --selftest <输出html路径>
    执行真实检测 -> 生成报告 -> 写 HTML 与 .json 摘要；不打开窗口、不联网。"""
    out = argv[2] if len(argv) > 2 else os.path.join(tempfile.gettempdir(), "pc_selftest.html")
    summary = {"ok": False, "version": VERSION, "report": out}
    try:
        import build_report
        cfg = run_detect()
        if not cfg:
            summary["error"] = "run_detect 返回空（检测脚本缺失或执行失败）"
        else:
            prices, periphs = load_builtin_data()
            html = build_report.generate_html(cfg, prices, periphs)
            with open(out, "w", encoding="utf-8") as f:
                f.write(html)
            summary.update({
                "ok": True,
                "cpu": (cfg.get("cpu") or {}).get("name"),
                "ram_gb": (cfg.get("ram") or {}).get("total_gb"),
                "gpus": [g.get("name") for g in cfg.get("gpu") or []],
                "report_size": len(html),
                "keys": sorted(cfg.keys()),
            })
            try:
                import hardware_db
                summary["hardware_db"] = hardware_db.db_status(resource_path(
                    os.path.join("data", "hardware.db")))
            except Exception as e:
                summary["hardware_db"] = {"ok": False, "message": str(e)}
    except Exception as e:
        summary["error"] = f"{type(e).__name__}: {e}"
        LOG.exception("自检失败")
    with open(out + ".json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    return 0 if summary.get("ok") else 2


def _enable_dpi_awareness():
    """让 Windows 不再对窗口做 1.25 倍位图缩放，避免高分屏下界面被裁切。"""
    if os.name != "nt":
        return
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def _run_collect_cli(argv):
    """--collect-prices 模式：把剩余参数原样交给 collect_prices，全程不出窗口、不写 GUI"""
    rest = [a for a in argv[1:] if a != "--collect-prices"]
    try:
        sp = resource_path("scripts")
        if sp and sp not in sys.path:
            sys.path.insert(0, sp)
        import collect_prices
        return collect_prices.main(rest) or 0
    except Exception as e:
        try:
            log_dir = os.path.join(os.environ.get("TEMP") or "", "pc_config_helper", "logs")
            os.makedirs(log_dir, exist_ok=True)
            with open(os.path.join(log_dir, "collect.log"), "a", encoding="utf-8") as f:
                f.write("%s collect-prices failed: %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), e))
        except Exception:
            pass
        return 1


def main():
    # 先装异常出口：连"启动阶段就崩"也要能在 app.log 里看到
    _install_excepthooks()
    if "--version" in sys.argv:
        print(VERSION)
        return 0
    if "--check-update" in sys.argv or "--update" in sys.argv:
        # 更新只走命令行：不建窗口、不读行情库，--windowed 打包后也不会闪界面
        if updater is None:
            print("更新模块不可用：%s" % (UPDATE_IMPORT_ERROR or "未随包打入"))
            return 1
        if "--check-update" in sys.argv:
            return updater.cli_check(sys.argv, VERSION)
        return updater.cli_update(sys.argv, VERSION)
    if "--selftest" in sys.argv:
        return run_selftest(sys.argv)
    if "--collect-prices" in sys.argv:
        # 静默采集模式：打包后的 PCInsight.exe 是 --windowed 程序，没有控制台，
        # 计划任务直接调它只会在后台跑，不会弹出任何黑框
        return _run_collect_cli(sys.argv)
    try:
        prices, periphs = load_builtin_data()
    except Exception as e:
        if HAS_TK:
            r = tk.Tk(); r.withdraw()
            messagebox.showerror("初始化失败", f"内置数据读取失败:\n{e}\n{traceback.format_exc()}")
            r.destroy()
        else:
            print("初始化失败", e)
        return 1
    if not HAS_TK:
        # 无图形环境: 退化为命令行模式
        try:
            ok, total, ts = refresh_live_prices(prices)
            print(f"实时行情: {ok}/{total} 项更新 @ {ts}")
            cfg = run_detect()
            print(config_summary(cfg))
            tmp = generate_and_open(cfg, prices, periphs)
            print("报告已生成:", tmp)
            return 0
        except Exception as e:
            print("失败:", e)
            return 1
    _enable_dpi_awareness()
    root = tk.Tk()
    App(root, prices, periphs)
    root.mainloop()
    return 0

if __name__ == "__main__":
    sys.exit(main())
