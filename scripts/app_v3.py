# -*- coding: utf-8 -*-
"""电脑智评 PCInsight v3 启动入口。

默认走 Web 外壳（Edge 应用窗口 + 本地服务）；``--classic`` 回到 v2.x 的 Tk 界面。
命令行开关与原版完全一致（--version / --check-update / --update / --selftest /
--collect-prices），因此更新器、计划任务、自检脚本都不受影响。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

CLI_ONLY = ("--version", "--check-update", "--update", "--selftest", "--collect-prices")


def _log():
    try:
        from core.contract import get_logger
        return get_logger()
    except Exception:
        import logging
        return logging.getLogger("pc_config_helper")


def _profile_dir():
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "PCInsight", "webprofile")


def _fallback_classic(log, reason):
    """浏览器不可用时退回经典界面：宁可丑一点，也不能打不开。"""
    log.warning("Web 外壳不可用，回退经典界面：%s", reason)
    try:
        import app
        return app.main()
    except Exception:
        log.exception("回退经典界面同样失败")
        return 1


def run_web(log):
    from webui.server import LocalServer
    from webui import shell

    server = LocalServer()
    try:
        rc = shell.run(server, _profile_dir(), log=log)
    except Exception:
        log.exception("Web 外壳启动失败")
        try:
            server.stop()
        except Exception:
            pass
        return _fallback_classic(log, "外壳启动异常")
    if rc is None:
        return _fallback_classic(log, "没有找到 Edge / Chrome")
    return 0


def main():
    argv = sys.argv
    try:
        import app
    except Exception:
        import traceback
        traceback.print_exc()
        return 1
    try:
        app._install_excepthooks() if hasattr(app, "_install_excepthooks") else None
    except Exception:
        pass

    if any(flag in argv for flag in CLI_ONLY):
        return app.main()
    if "--classic" in argv:
        return app.main()

    log = _log()
    log.info("启动 v%s（Web 外壳）", getattr(app, "VERSION", "?"))
    return run_web(log)


if __name__ == "__main__":
    sys.exit(main())
