# -*- coding: utf-8 -*-
"""
电脑智评 PCInsight 安装程序
- 允许用户自行选择安装位置，默认 D:\\PCInsight（无 D 盘时回退到用户本地程序目录）
- 复制主程序与卸载组件、写快捷方式、写 HKCU 卸载登记项
- 安装完成后可选立即启动
- 支持静默安装：PCInsight-Setup.exe --dir "D:\\PCInsight" --silent

打包：build_installer.ps1 会把 payload\\PCInsight.exe 内嵌进本安装包，形成单文件安装程序。
"""
import os
import sys
import json
import shutil
import subprocess
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

APP_NAME = "电脑智评"
APP_NAME_EN = "PCInsight"
APP_VERSION = "v2.6.16"
DEFAULT_ROOT = "D:\\"
FOLDER_NAME = "PCInsight"
EXE_NAME = "PCInsight.exe"
UNINSTALL_PS1 = "uninstall.ps1"
UNINSTALL_BAT = "卸载电脑智评.bat"
LICENSE_NAME = "LICENSE.txt"
README_NAME = "README-安装说明.txt"

C_BG = "#0b1018"
C_PANEL = "#101724"
C_CARD = "#151d2c"
C_BORDER = "#26314a"
C_TEXT = "#eef2fb"
C_MUTED = "#a7b3c8"
C_ACCENT = "#6f9cff"
FONT = "Microsoft YaHei UI"


def resource_path(rel):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel)


def default_install_dir():
    if os.path.isdir(DEFAULT_ROOT):
        return os.path.join(DEFAULT_ROOT, FOLDER_NAME)
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "Programs", FOLDER_NAME)


def make_shortcut(link_path, target, workdir, icon, arguments=""):
    ps = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%s');"
        "$s.TargetPath='%s';$s.WorkingDirectory='%s';$s.IconLocation='%s';"
        "$s.Arguments='%s';$s.Save()"
        % (link_path.replace("'", "''"), target.replace("'", "''"),
           workdir.replace("'", "''"), icon.replace("'", "''"),
           arguments.replace("'", "''"))
    )
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                   capture_output=True, creationflags=0x08000000)


def uninstall_powershell():
    """卸载用的 powershell 路径：优先系统固定路径，避免 PATH 不全时找不到"""
    p = os.path.join(os.environ.get("SystemRoot") or r"C:\Windows",
                     r"System32\WindowsPowerShell\v1.0\powershell.exe")
    return p if os.path.isfile(p) else "powershell.exe"


def uninstall_wscript():
    """卸载启动器用的 wscript 路径：图形子系统宿主，启动时不建控制台"""
    p = os.path.join(os.environ.get("SystemRoot") or r"C:\Windows",
                     r"System32\wscript.exe")
    return p if os.path.isfile(p) else "wscript.exe"


# v2.6.2：卸载改用 wscript 启动器，彻底不出现控制台窗口（含一闪而过的黑框）
VBS_LAUNCHER = "uninstall_launcher.vbs"
VBS_CONTENT = (
    "Dim fso, d, sh, extra, i\r\n"
    "Set fso = CreateObject(\"Scripting.FileSystemObject\")\r\n"
    "d = fso.GetParentFolderName(WScript.ScriptFullName)\r\n"
    "extra = \"\"\r\n"
    "For i = 0 To WScript.Arguments.Count - 1\r\n"
    "  extra = extra & \" \" & WScript.Arguments(i)\r\n"
    "Next\r\n"
    "Set sh = CreateObject(\"WScript.Shell\")\r\n"
    "sh.Run \"powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \"\"\" & d & \"\\uninstall.ps1\"\" \" & extra, 0, False\r\n"
)


def write_registry(install_dir, exe_path):
    import winreg
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\PCInsight"
    uninstall_cmd = '"%s" "%s"' % (uninstall_wscript(),
                                   os.path.join(install_dir, VBS_LAUNCHER))
    quiet_cmd = uninstall_cmd + " -Silent"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as k:
        winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, f"{APP_NAME} {APP_NAME_EN}")
        winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION.lstrip("v"))
        winreg.SetValueEx(k, "Publisher", 0, winreg.REG_SZ, APP_NAME_EN)
        winreg.SetValueEx(k, "InstallLocation", 0, winreg.REG_SZ, install_dir)
        winreg.SetValueEx(k, "DisplayIcon", 0, winreg.REG_SZ, exe_path)
        winreg.SetValueEx(k, "UninstallString", 0, winreg.REG_SZ, uninstall_cmd)
        winreg.SetValueEx(k, "QuietUninstallString", 0, winreg.REG_SZ, quiet_cmd)
        winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "EstimatedSize", 0, winreg.REG_DWORD, 13000)


def install_core(target, make_desktop=True, make_menu=True, progress=None):
    """执行安装，返回安装好的主程序路径；失败抛出 RuntimeError。"""
    target = os.path.normpath(target)
    if not os.path.isabs(target) or target.rstrip("\\/") in ("D:", "C:", "E:"):
        raise RuntimeError("安装位置无效：不能直接安装到盘符根目录")
    if len(target) > 120:
        raise RuntimeError("安装路径过长，请换一个更短的位置")

    def step(pct, text):
        if progress:
            progress(pct, text)

    os.makedirs(target, exist_ok=True)
    step(10, "释放主程序…")
    src_exe = resource_path(os.path.join("payload", EXE_NAME))
    if not os.path.isfile(src_exe):
        raise RuntimeError("安装包内缺少主程序，安装包可能已损坏")
    dst_exe = os.path.join(target, EXE_NAME)
    if os.path.exists(dst_exe):
        try:
            os.remove(dst_exe)
        except OSError:
            raise RuntimeError("目标目录内的程序正在运行，请先退出后再安装")

    step(35, "写入文件…")
    shutil.copy2(src_exe, dst_exe)
    for res, name in (("payload/uninstall.ps1", UNINSTALL_PS1),
                      ("payload/LICENSE.txt", LICENSE_NAME),
                      ("payload/README-安装说明.txt", README_NAME)):
        src = resource_path(res)
        if os.path.isfile(src):
            shutil.copy2(src, os.path.join(target, name))

    bat = os.path.join(target, UNINSTALL_BAT)
    with open(bat, "w", encoding="utf-8-sig", newline="\r\n") as f:
        f.write('@echo off\r\npowershell -NoProfile -ExecutionPolicy Bypass -File "%%~dp0%s"\r\n' % UNINSTALL_PS1)

    vbs = os.path.join(target, VBS_LAUNCHER)
    with open(vbs, "w", encoding="ascii", newline="") as f:
        f.write(VBS_CONTENT)

    step(55, "创建快捷方式…")
    if make_desktop:
        desk = os.path.join(os.path.expanduser("~"), "Desktop")
        if os.path.isdir(desk):
            make_shortcut(os.path.join(desk, f"{APP_NAME}.lnk"), dst_exe, target, dst_exe)
    if make_menu:
        start = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs")
        if os.path.isdir(start):
            folder = os.path.join(start, f"{APP_NAME} {APP_NAME_EN}")
            os.makedirs(folder, exist_ok=True)
            make_shortcut(os.path.join(folder, f"{APP_NAME}.lnk"), dst_exe, target, dst_exe)
            make_shortcut(os.path.join(folder, "卸载.lnk"), uninstall_wscript(), target, dst_exe,
                          arguments='"%s"' % vbs)

    step(75, "登记卸载信息…")
    write_registry(target, dst_exe)
    step(100, "安装完成")
    return dst_exe


class Installer(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"{APP_NAME} {APP_NAME_EN} 安装程序")
        self.configure(bg=C_BG)
        self.geometry("700x660")
        self.minsize(680, 640)
        self.resizable(False, False)
        self.dir_var = tk.StringVar(value=default_install_dir())
        self.desktop_var = tk.BooleanVar(value=True)
        self.menu_var = tk.BooleanVar(value=True)
        self.launch_var = tk.BooleanVar(value=True)
        self.busy = False
        self._build()

    # ---------- UI ----------
    def _build(self):
        head = tk.Frame(self, bg=C_PANEL)
        head.pack(fill="x")
        inner = tk.Frame(head, bg=C_PANEL)
        inner.pack(fill="x", padx=24, pady=16)
        logo = tk.Frame(inner, bg=C_ACCENT, width=44, height=44)
        logo.pack(side="left")
        logo.pack_propagate(False)
        tk.Label(logo, text="PC", bg=C_ACCENT, fg="#0a1020", font=(FONT, 13, "bold")).pack(expand=True)
        txt = tk.Frame(inner, bg=C_PANEL)
        txt.pack(side="left", padx=14)
        tk.Label(txt, text=f"{APP_NAME}  {APP_NAME_EN}", bg=C_PANEL, fg=C_TEXT,
                 font=(FONT, 17, "bold")).pack(anchor="w")
        tk.Label(txt, text=f"{APP_VERSION} · 配置评测 · 硬件天梯 · 升级方案", bg=C_PANEL, fg=C_MUTED,
                 font=(FONT, 9)).pack(anchor="w", pady=(4, 0))
        tk.Frame(self, bg=C_BORDER, height=1).pack(fill="x")

        body = tk.Frame(self, bg=C_BG)
        body.pack(fill="both", expand=True, padx=24, pady=18)

        tk.Label(body, text="许可证：GNU GPL-3.0（开源，允许修改与再分发，衍生作品须同样开源）",
                 bg=C_BG, fg=C_MUTED, font=(FONT, 9), anchor="w", justify="left").pack(fill="x")
        holder = tk.Frame(body, bg=C_CARD, highlightthickness=1,
                          highlightbackground=C_BORDER, highlightcolor=C_BORDER)
        holder.pack(fill="x", pady=(8, 0))
        lic = tk.Text(holder, height=6, wrap="char", bg=C_CARD, fg=C_TEXT, relief="flat",
                      font=(FONT, 9), padx=12, pady=10, highlightthickness=0, bd=0)
        lic.pack(side="left", fill="both", expand=True)
        lic_sb = ttk.Scrollbar(holder, orient="vertical", command=lic.yview)
        lic_sb.pack(side="right", fill="y")
        lic.configure(yscrollcommand=lic_sb.set)
        lic.insert("1.0", self._license_text())
        lic.configure(state="disabled")

        tk.Label(body, text="安装位置", bg=C_BG, fg=C_TEXT, font=(FONT, 10, "bold"),
                 anchor="w").pack(fill="x", pady=(16, 6))
        row = tk.Frame(body, bg=C_BG)
        row.pack(fill="x")
        self.entry = tk.Entry(row, textvariable=self.dir_var, bg=C_CARD, fg=C_TEXT,
                              insertbackground=C_TEXT, relief="flat", font=(FONT, 10),
                              highlightthickness=1, highlightbackground=C_BORDER,
                              highlightcolor=C_ACCENT)
        self.entry.pack(side="left", fill="x", expand=True, ipady=6)
        tk.Button(row, text="浏览…", command=self._browse, bg=C_CARD, fg=C_TEXT,
                  relief="flat", font=(FONT, 9), padx=14, pady=4,
                  activebackground=C_BORDER, activeforeground=C_TEXT).pack(side="left", padx=(8, 0))

        tk.Label(body, text="默认安装在 D 盘根目录下由英文名命名的文件夹；也可选择任意目录。",
                 bg=C_BG, fg=C_MUTED, font=(FONT, 8), anchor="w").pack(fill="x", pady=(6, 0))

        tk.Label(body, text="附加选项", bg=C_BG, fg=C_TEXT, font=(FONT, 10, "bold"),
                 anchor="w").pack(fill="x", pady=(14, 4))
        for text, var in (("创建桌面快捷方式", self.desktop_var),
                          ("创建开始菜单快捷方式", self.menu_var),
                          ("安装完成后立即启动", self.launch_var)):
            tk.Checkbutton(body, text=text, variable=var, bg=C_BG, fg=C_TEXT,
                           selectcolor=C_CARD, activebackground=C_BG, activeforeground=C_TEXT,
                           font=(FONT, 9), anchor="w").pack(fill="x")

        foot = tk.Frame(self, bg=C_PANEL)
        foot.pack(fill="x", side="bottom")
        bar = tk.Frame(foot, bg=C_PANEL)
        bar.pack(fill="x", padx=24, pady=14)
        self.btn_install = tk.Button(bar, text="开始安装", command=self._start,
                                     bg=C_ACCENT, fg="#0a1020", relief="flat",
                                     font=(FONT, 10, "bold"), padx=22, pady=6,
                                     activebackground="#8bb0ff", activeforeground="#0a1020")
        self.btn_install.pack(side="right")
        self.btn_cancel = tk.Button(bar, text="取消", command=self.destroy, bg=C_CARD, fg=C_TEXT,
                                    relief="flat", font=(FONT, 9), padx=18, pady=6,
                                    activebackground=C_BORDER, activeforeground=C_TEXT)
        self.btn_cancel.pack(side="right", padx=(0, 10))
        self.status = tk.Label(bar, text="准备就绪", bg=C_PANEL, fg=C_MUTED, font=(FONT, 9))
        self.status.pack(side="left")
        self.prog = ttk.Progressbar(bar, mode="determinate", length=170, maximum=100)
        self.prog.pack(side="left", padx=12)

    def _license_text(self):
        return (
            "电脑智评 PCInsight 以 GNU General Public License v3.0 发布。\n\n"
            "你可以自由使用、研究、修改和再分发本软件；若分发修改后的版本，"
            "必须同样以 GPL-3.0 开源并提供对应源代码。本软件不提供任何担保。\n\n"
            "隐私说明：程序只在本机读取硬件信息，检测结果与你填写的外设数据保存在 "
            "%APPDATA%\\pc_config_helper，不会上传到任何服务器。联网仅用于公开行情与价格查询。"
        )

    def _browse(self):
        path = filedialog.askdirectory(initialdir=self.dir_var.get() or default_install_dir(),
                                       title="选择安装位置")
        if path:
            self.dir_var.set(os.path.normpath(path))

    # ---------- 安装 ----------
    def _start(self):
        if self.busy:
            return
        self.busy = True
        self.btn_install.configure(state="disabled", text="安装中…")
        self.btn_cancel.configure(state="disabled")
        target = self.dir_var.get().strip()
        threading.Thread(target=self._run, args=(target,), daemon=True).start()

    def _step(self, pct, text):
        def upd():
            self.prog["value"] = pct
            self.status.configure(text=text, fg=C_TEXT)
        self.after(0, upd)

    def _run(self, target):
        try:
            exe = install_core(target, self.desktop_var.get(), self.menu_var.get(), self._step)
            self.after(0, lambda: self._done(os.path.dirname(exe), exe))
        except Exception as e:
            err = str(e)
            self.after(0, lambda: self._failed(err))

    def _failed(self, err):
        self.busy = False
        self.btn_install.configure(state="normal", text="开始安装")
        self.btn_cancel.configure(state="normal")
        self.status.configure(text="安装失败", fg="#ff6b6b")
        self.prog["value"] = 0
        messagebox.showerror("安装失败", err, parent=self)

    def _done(self, target, exe):
        self.busy = False
        msg = f"已安装到：\n{target}\n\n可随时用同目录的「{UNINSTALL_BAT}」卸载。"
        messagebox.showinfo("安装完成", msg, parent=self)
        if self.launch_var.get():
            try:
                subprocess.Popen([exe], cwd=target)
            except Exception:
                pass
        self.destroy()


def parse_args(argv):
    opts = {"dir": None, "silent": False, "desktop": True, "menu": True, "launch": True}
    i = 0
    while i < len(argv):
        a = argv[i]
        low = a.lower()
        if low == "--silent":
            opts["silent"] = True
        elif low.startswith("--dir="):
            opts["dir"] = a.split("=", 1)[1].strip('"')
        elif low == "--dir" and i + 1 < len(argv):
            opts["dir"] = argv[i + 1]
            i += 1
        elif low == "--no-desktop":
            opts["desktop"] = False
        elif low == "--no-menu":
            opts["menu"] = False
        elif low == "--no-launch":
            opts["launch"] = False
        i += 1
    return opts


def main():
    opts = parse_args(sys.argv[1:])
    if opts["silent"]:
        try:
            exe = install_core(opts["dir"] or default_install_dir(),
                               opts["desktop"], opts["menu"])
            print(json.dumps({"ok": True, "install_dir": os.path.dirname(exe), "exe": exe},
                             ensure_ascii=False))
            return 0
        except Exception as e:
            print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
            return 1
    app = Installer()
    if opts["dir"]:
        app.dir_var.set(opts["dir"])
    app.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
