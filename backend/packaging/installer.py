"""Somnia Station 安装程序（Windows，单文件 exe）

安装内容：
  %LOCALAPPDATA%\\Programs\\SomniaStation\\
    SomniaStation.exe   服务端（含全部接口与两个 H5 页面，免装 Python）
    static\\            顾客点餐页 / 商家工作台 / 图标
    data\\              数据库、上传图片、日志（首次启动自动创建）
    uninstall.exe       卸载程序（本程序的副本）

安装动作：复制文件 → 桌面/开始菜单快捷方式 → 开机自启（可选）→ 防火墙放行（可选，需管理员）
→ 注册「应用和功能」卸载项 → 可选立即启动。
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import time
import tkinter as tk
import winreg
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

APP_NAME = "Somnia Station 堂食扫码点餐"
APP_ID = "SomniaStation"
VERSION = "0.1.0"
EXE_NAME = "SomniaStation.exe"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\%s" % APP_ID
FIREWALL_RULE = "Somnia Station 8000"
DEFAULT_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Programs" / APP_ID


def payload_dir() -> Path:
    """安装内容来源：打包后取内嵌 payload；开发时取最近一次构建产物。"""
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "payload" / APP_ID  # noqa: SLF001
    built = Path(__file__).resolve().parent.parent / "build" / "dist" / APP_ID
    if (built / EXE_NAME).exists():
        return built
    return Path(__file__).resolve().parent.parent  # backend/（仅用于 UI 调试）


def no_window_flags():
    return 0x08000000 if os.name == "nt" else 0


def run_quiet(args) -> int:
    try:
        return subprocess.run(args, capture_output=True, creationflags=no_window_flags()).returncode
    except OSError:
        return 1


def create_shortcut(link_path: Path, target: str, workdir: str, icon: str, description: str = "") -> None:
    link_path.parent.mkdir(parents=True, exist_ok=True)
    script = (
        "$w=New-Object -ComObject WScript.Shell;"
        "$s=$w.CreateShortcut('%s');"
        "$s.TargetPath='%s';"
        "$s.WorkingDirectory='%s';"
        "$s.IconLocation='%s';"
        "$s.Description='%s';"
        "$s.Save()"
    ) % (str(link_path), target, workdir, icon, description)
    run_quiet(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", script])


def desktop_dir() -> Path:
    return Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"


def start_menu_dir() -> Path:
    base = os.environ.get("APPDATA", str(Path.home()))
    return Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Somnia Station"


class Installer(tk.Tk):
    def __init__(self, silent: bool = False) -> None:
        super().__init__()
        self.silent = silent
        self.exit_code = 0
        self.title("Somnia Station 点餐系统 · 安装程序")
        self.configure(bg="#f6f7f9")
        if silent:
            self.withdraw()
        try:
            self.iconbitmap(str(Path(payload_dir()) / "packaging" / "app.ico"))
        except Exception:
            pass

        # 允许用环境变量模拟高 DPI（自测布局是否被挤出窗口用）
        scaling = os.environ.get("SOMNIA_INSTALLER_SCALING")
        if scaling:
            try:
                self.tk.call("tk", "scaling", float(scaling))
            except Exception:
                pass

        existing = self.existing_install_dir()
        self.dir_var = tk.StringVar(value=str(existing or DEFAULT_DIR))
        self.desktop_var = tk.BooleanVar(value=True)
        self.autostart_var = tk.BooleanVar(value=True)
        self.firewall_var = tk.BooleanVar(value=True)
        self.keep_data_var = tk.BooleanVar(value=True)
        self.launch_var = tk.BooleanVar(value=True)

        self._build_ui(existing is not None)
        self.fit_to_content()

    # ---------------- UI ----------------
    def fit_to_content(self) -> None:
        """按内容 + 屏幕自适应窗口尺寸，保证底部按钮永远在可视区域内。

        屏幕不够高时（如 1366×768 的收银小本），先压缩日志区行数再定尺寸：
        按钮在固定行、日志区是唯一可伸缩的行，这样绝不会有按钮被挤出去。
        """
        self.update_idletasks()
        screen_w, screen_h = self.winfo_screenwidth(), self.winfo_screenheight()
        max_height = int(screen_h * 0.9)

        need_h = self.winfo_reqheight()
        if need_h + 28 > max_height:
            lines = int(self.log_box.cget("height") or 8)
            deficit = need_h + 28 - max_height
            shrink = max(0, min(lines - 3, deficit // 18 + 1))
            if shrink:
                self.log_box.configure(height=lines - shrink)
                self.update_idletasks()

        need_w = max(720, self.winfo_reqwidth())
        width = min(need_w + 16, int(screen_w * 0.92))
        height = min(max(self.winfo_reqheight() + 28, 540), max_height)
        self.geometry("%dx%d+%d+%d" % (
            width, height, max(0, (screen_w - width) // 2), max(0, (screen_h - height) // 3)))
        self.minsize(min(560, width), min(360, height))

    def _build_ui(self, updating: bool) -> None:
        self.configure(bg="#f6f7f9")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        head = tk.Frame(self, bg="#ff6b35")
        head.grid(row=0, column=0, sticky="ew")
        tk.Label(head, text="Somnia Station · 堂食扫码点餐", bg="#ff6b35", fg="white",
                 font=("Microsoft YaHei UI", 15, "bold")).pack(anchor="w", padx=18, pady=(14, 0))
        tk.Label(head, text="顾客扫码点餐 · 商家实时接单 · 一站式管理门店", bg="#ff6b35", fg="#ffe9df",
                 font=("Microsoft YaHei UI", 9)).pack(anchor="w", padx=18, pady=(2, 12))

        body = tk.Frame(self, bg="#f6f7f9")
        body.grid(row=1, column=0, sticky="nsew", padx=18, pady=(12, 10))
        body.columnconfigure(0, weight=1)

        row_index = 0

        tk.Label(body, text="安装位置", bg="#f6f7f9", font=("Microsoft YaHei UI", 9, "bold")).grid(
            row=row_index, column=0, sticky="w")
        row_index += 1
        row = tk.Frame(body, bg="#f6f7f9")
        row.grid(row=row_index, column=0, sticky="ew", pady=(4, 10))
        row.columnconfigure(0, weight=1)
        tk.Entry(row, textvariable=self.dir_var, font=("Consolas", 9)).grid(row=0, column=0, sticky="ew")
        tk.Button(row, text="浏览…", command=self.choose_dir).grid(row=0, column=1, padx=(6, 0))
        row_index += 1

        tk.Label(body, text="安装选项", bg="#f6f7f9", font=("Microsoft YaHei UI", 9, "bold")).grid(
            row=row_index, column=0, sticky="w")
        row_index += 1
        for text, variable in (
            ("创建桌面快捷方式", self.desktop_var),
            ("开机自动启动（门店主机建议勾选：断电重启后自动营业）", self.autostart_var),
            ("放行 Windows 防火墙 8000 端口（手机才能访问，需要管理员权限）", self.firewall_var),
            ("安装完成后立即启动", self.launch_var),
        ):
            tk.Checkbutton(body, text=text, variable=variable, bg="#f6f7f9", anchor="w").grid(
                row=row_index, column=0, sticky="w")
            row_index += 1

        tk.Label(body, text="操作日志", bg="#f6f7f9", font=("Microsoft YaHei UI", 9, "bold")).grid(
            row=row_index, column=0, sticky="w", pady=(10, 4))
        row_index += 1

        log_frame = tk.Frame(body, bg="#ffffff", relief="solid", bd=1)
        log_frame.grid(row=row_index, column=0, sticky="nsew")
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        body.rowconfigure(row_index, weight=1)     # 只有日志区随窗口伸缩
        self.log_box = tk.Text(log_frame, height=8, bg="#ffffff", bd=0, font=("Consolas", 9), wrap="word")
        self.log_box.grid(row=0, column=0, sticky="nsew", padx=(2, 0), pady=2)
        scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_box.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.log_box.configure(yscrollcommand=scroll.set, state="disabled")
        row_index += 1

        # 按钮区固定在底部，不参与伸缩（之前被日志区挤出去了）
        actions = tk.Frame(body, bg="#f6f7f9")
        actions.grid(row=row_index, column=0, sticky="ew", pady=(14, 8))
        self.install_btn = ttk.Button(actions, text=("更新/修复安装" if updating else "开始安装"), command=self.install)
        self.install_btn.pack(side="left", ipadx=10, ipady=3)
        tk.Button(actions, text="打开数据目录", command=self.open_data_dir).pack(side="left", padx=8)
        if updating:
            tk.Button(actions, text="卸载", command=self.uninstall, fg="#b3271e").pack(side="left")
        tk.Button(actions, text="退出", command=self.destroy).pack(side="right")

        self.log("就绪。安装到：%s" % self.dir_var.get())
        if updating:
            self.log("检测到已安装版本，将保留 data 目录中的订单与图片。")

    def choose_dir(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self.dir_var.get(), title="选择安装位置")
        if chosen:
            self.dir_var.set(str(Path(chosen) / APP_ID))

    def log(self, text: str) -> None:
        try:
            self.log_box.configure(state="normal")
            self.log_box.insert("end", "• %s\n" % text)
            self.log_box.see("end")
            self.log_box.configure(state="disabled")
        except Exception:
            print("•", text)
        if self.silent:
            try:
                sys.stdout.write("• %s\n" % text)
            except Exception:
                pass
        self.update_idletasks()

    # 静默模式下不弹窗，只写字
    def notify(self, title: str, message: str) -> None:
        if self.silent:
            self.log("[%s] %s" % (title, message.replace("\n", " ")))
            return
        messagebox.showinfo(title, message)

    def fail(self, title: str, message: str) -> None:
        self.exit_code = 1
        if self.silent:
            self.log("[错误] %s: %s" % (title, message.replace("\n", " ")))
            return
        messagebox.showerror(title, message)

    def confirm(self, title: str, message: str) -> bool:
        if self.silent:
            return True
        return messagebox.askyesno(title, message)

    def open_data_dir(self) -> None:
        target = Path(self.dir_var.get()) / "data"
        target.mkdir(parents=True, exist_ok=True)
        os.startfile(str(target))  # noqa: S606

    # ---------------- 安装 ----------------
    def install(self) -> None:
        target = Path(self.dir_var.get()).expanduser()
        try:
            target.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            self.fail("无法创建目录", "安装位置不可写：\n%s" % error)
            return

        source = payload_dir()
        exe_src = source / EXE_NAME
        if not exe_src.exists():
            self.fail("安装包不完整", "找不到 %s，请重新下载安装包。" % EXE_NAME)
            return

        self.install_btn.configure(state="disabled")
        try:
            self.log("复制程序文件…")
            copied = 0
            for path in source.rglob("*"):
                relative = path.relative_to(source)
                if relative.parts and relative.parts[0] in ("data", "__pycache__"):
                    continue
                destination = target / relative
                if path.is_dir():
                    destination.mkdir(parents=True, exist_ok=True)
                else:
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(path.read_bytes())
                    copied += 1
            self.log("已复制 %d 个文件" % copied)

            uninstaller = target / "uninstall.exe"
            self.log("写入卸载程序…")
            uninstaller.write_bytes(Path(sys.executable).read_bytes())

            (target / "data").mkdir(exist_ok=True)
            (target / "启动点餐系统.bat").write_text(
                '@echo off\r\nstart "" "%%~dp0%s"\r\n' % EXE_NAME, encoding="utf-8"
            )

            exe_path = str(target / EXE_NAME)
            icon = exe_path + ",0"
            if self.desktop_var.get():
                create_shortcut(desktop_dir() / "Somnia Station.lnk", exe_path, str(target), icon, "Somnia Station 点餐系统")
                create_shortcut(desktop_dir() / "点餐工作台.lnk", "%s/m/" % self.local_url(target), str(target), icon,
                                "商家工作台（浏览器）")
                self.log("已创建桌面快捷方式")

            menu = start_menu_dir()
            create_shortcut(menu / "Somnia Station.lnk", exe_path, str(target), icon, "启动点餐系统")
            create_shortcut(menu / "商家工作台.url", "%s/m/" % self.local_url(target), str(target), icon,
                            "商家工作台")
            create_shortcut(menu / "卸载 Somnia Station.lnk", str(uninstaller), str(target), icon, "卸载")
            self.log("已创建开始菜单项")

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                if self.autostart_var.get():
                    winreg.SetValueEx(key, APP_ID, 0, winreg.REG_SZ, '"%s" --no-browser' % exe_path)
                    self.log("已设置开机自动启动")
                else:
                    try:
                        winreg.DeleteValue(key, APP_ID)
                    except FileNotFoundError:
                        pass

            size_kb = int(sum(p.stat().st_size for p in target.rglob("*") if p.is_file()) / 1024)
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as key:
                for name, value in (
                    ("DisplayName", APP_NAME),
                    ("DisplayVersion", VERSION),
                    ("Publisher", "Somnia Station"),
                    ("InstallLocation", str(target)),
                    ("DisplayIcon", icon),
                    ("UninstallString", '"%s"' % uninstaller),
                    ("QuietUninstallString", '"%s" /quiet' % uninstaller),
                    ("EstimatedSize", size_kb),
                ):
                    winreg.SetValueEx(key, name, 0, winreg.REG_DWORD if name == "EstimatedSize" else winreg.REG_SZ, value)
                winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
                winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)
            self.log("已注册到「应用和功能」")

            if self.firewall_var.get():
                code = run_quiet([
                    "netsh", "advfirewall", "firewall", "add", "rule",
                    "name=" + FIREWALL_RULE, "dir=in", "action=allow", "protocol=TCP", "localport=8000", "profile=private,domain",
                ])
                if code == 0:
                    self.log("已放行防火墙 8000 端口")
                else:
                    self.log("防火墙放行失败（需要管理员权限）——请用管理员 PowerShell 执行：")
                    self.log('New-NetFirewallRule -DisplayName "%s" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow' % FIREWALL_RULE)

            if self.launch_var.get():
                self.log("启动服务并打开浏览器…")
                subprocess.Popen([exe_path], cwd=str(target), creationflags=no_window_flags())
                time.sleep(2.0)

            self.log("安装完成 ✅")
            ips = self.lan_ips()
            self.notify(
                "安装完成",
                "Somnia Station 已安装到：\n%s\n\n电脑本机打开：\n%s/\n\n手机同一 Wi-Fi 打开（扫桌台二维码）：\n%s\n\n商家工作台：\n%s/m/\n账号 manager / manager123（店长）"
                % (target, self.local_url(target), ("\n".join("%s/" % ip for ip in ips) or "（未检测到局域网地址）"),
                   self.local_url(target)),
            )
        except Exception as error:  # noqa: BLE001
            self.log("安装失败：%s" % error)
            self.fail("安装失败", "发生错误：\n%s" % error)
        finally:
            self.install_btn.configure(state="normal")

    # ---------------- 卸载 ----------------
    def uninstall(self) -> None:
        target = Path(self.dir_var.get()).expanduser()
        if not self.confirm("确认卸载", "确定要卸载 Somnia Station 吗？\n\n安装位置：%s" % target):
            return

        # 先问是否保留数据（切换临时目录后是静默进程，不能再问）
        if self.silent:
            keep_data = self.keep_data_var.get()
        else:
            keep_data = messagebox.askyesno(
                "保留数据", "是否保留订单数据？（data 目录：数据库、菜品图片）\n\n是 = 保留，下次安装继续用\n否 = 一起删除")
        self.keep_data_var.set(bool(keep_data))

        # 正在运行的 exe 无法删除自己：先把卸载程序复制到临时目录再执行
        running = Path(sys.executable)
        try:
            inside = running.parent.resolve() == target.resolve()
        except OSError:
            inside = False
        if inside and not getattr(self, "_relaunched", False):
            self.log("切换到临时目录执行卸载…")
            self.relaunch_from_temp(target)
            self.destroy()
            return

        self.log("停止运行中的服务…")
        run_quiet(["taskkill", "/IM", EXE_NAME, "/F"])
        self.log("清理启动项与注册表…")
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, APP_ID)
        except FileNotFoundError:
            pass
        run_quiet(["reg", "delete", r"HKCU\%s" % UNINSTALL_KEY, "/f"])
        run_quiet(["netsh", "advfirewall", "firewall", "delete", "rule", "name=" + FIREWALL_RULE])
        for shortcut in (desktop_dir() / "Somnia Station.lnk", desktop_dir() / "点餐工作台.lnk",
                         start_menu_dir() / "Somnia Station.lnk", start_menu_dir() / "商家工作台.url",
                         start_menu_dir() / "卸载 Somnia Station.lnk"):
            try:
                shortcut.unlink()
            except OSError:
                pass
        self.log("删除程序文件…")
        for path in sorted(target.rglob("*"), key=lambda p: len(p.parts), reverse=True):
            if keep_data and path.name == "data" and path.parent == target:
                continue
            try:
                path.unlink() if path.is_file() else path.rmdir()
            except OSError:
                pass
        try:
            target.rmdir()
        except OSError:
            pass

        # 收尾：正在运行的 exe 无法自删，尝试延迟删除 + 重启时删除兜底
        self.schedule_self_cleanup(keep_data, target)
        self.log("卸载完成")
        self.notify("已卸载", "Somnia Station 已卸载。" + ("\n订单数据保留在：%s\\data" % target if keep_data else ""))
        self.destroy()

    def relaunch_from_temp(self, target: Path) -> None:
        """把自身复制到 %TEMP% 后重新执行卸载，这样安装目录里的文件都能被删除。"""
        temp = Path(os.environ.get("TEMP", str(Path.home() / "AppData" / "Local" / "Temp")))
        staged = temp / ("somnia-uninstaller-%d.exe" % os.getpid())
        try:
            staged.write_bytes(Path(sys.executable).read_bytes())
            args = [str(staged), "--silent", "--uninstall", "--dir=%s" % target,
                    "--keep-data=%s" % ("true" if self.keep_data_var.get() else "false")]
            subprocess.Popen(args, creationflags=no_window_flags(), close_fds=True)
        except OSError as error:
            self.log("切换失败，直接卸载：%s" % error)
            self._relaunched = True
            self.uninstall()

    def schedule_self_cleanup(self, keep_data: bool, target: Path) -> None:
        exe = Path(sys.executable)
        try:
            if exe.parent.resolve() != target.resolve():
                return
        except OSError:
            return
        script = 'timeout /t 2 /nobreak >nul & del /f /q "%s"' % exe
        if not keep_data:
            script += ' & rmdir /s /q "%s"' % target
        try:
            subprocess.Popen(["cmd", "/c", script], creationflags=no_window_flags(), close_fds=True)
        except OSError:
            pass
        # 兜底：重启时删除（路径为 NULL 分隔的双结束串）
        try:
            ctypes.windll.kernel32.MoveFileExW(str(exe), None, 0x4)
        except Exception:
            pass

    # ---------------- 辅助 ----------------
    @staticmethod
    def existing_install_dir():
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as key:
                location, _ = winreg.QueryValueEx(key, "InstallLocation")
                if location and Path(location).exists():
                    return Path(location)
        except OSError:
            return None
        return None

    @staticmethod
    def local_url(target: Path) -> str:
        port_file = target / "data" / "server.port"
        port = "8000"
        try:
            if port_file.exists():
                port = port_file.read_text(encoding="utf-8").strip() or "8000"
        except OSError:
            pass
        return "http://127.0.0.1:%s" % port

    @staticmethod
    def lan_ips():
        import socket

        ips = set()
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
                ips.add(info[4][0])
        except OSError:
            pass
        try:
            probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            probe.settimeout(0.3)
            probe.connect(("8.8.8.8", 53))
            ips.add(probe.getsockname()[0])
            probe.close()
        except OSError:
            pass
        return sorted("http://%s:8000" % ip for ip in ips if not ip.startswith("127."))


def parse_args(argv):
    """同时接受 /flag 与 --flag 两种写法（cmd/PowerShell 用 /，Git-Bash 用 --）。"""
    flags, options = set(), {}
    for raw in argv:
        key, _, value = raw.partition("=")
        key = key.lstrip("-/").strip().lower()
        if not key:
            continue
        flags.add(key)
        if value:
            options[key] = value
    return flags, options


def crash_log_path() -> Path:
    temp = Path(os.environ.get("TEMP", str(Path.home() / "AppData" / "Local" / "Temp")))
    return temp / "somnia-installer.log"


def write_crash_log(text: str) -> None:
    try:
        with open(crash_log_path(), "a", encoding="utf-8", errors="replace") as handle:
            handle.write(text.rstrip() + "\n")
    except OSError:
        pass


def _single_instance() -> bool:
    """同一时间只允许一个安装程序实例（避免重复安装/文件占用）。"""
    if os.name != "nt":
        return True
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, "Global\\SomniaStationInstaller")
        if not handle:
            return True
        already = (kernel32.GetLastError() == 183)  # ERROR_ALREADY_EXISTS
        if already:
            try:
                ctypes.windll.user32.MessageBoxW(None, "安装程序已经在运行了，请先完成或关闭它。",
                                                 "Somnia Station", 0x40)
            except Exception:
                pass
            return False
        global _MUTEX_HANDLE
        _MUTEX_HANDLE = handle
        return True
    except Exception:
        return True


_MUTEX_HANDLE = None


def main() -> int:
    write_crash_log("=== Somnia Station installer start %s ===" % time.strftime("%Y-%m-%d %H:%M:%S"))
    try:
        return _main()
    except SystemExit:
        raise
    except Exception:  # noqa: BLE001
        import traceback

        detail = traceback.format_exc()
        write_crash_log(detail)
        try:
            ctypes.windll.user32.MessageBoxW(None, "安装程序异常：\n\n%s\n\n日志：%s" % (detail[-800:], crash_log_path()),
                                             "Somnia Station 安装程序", 0x10)
        except Exception:
            pass
        return 1


def _main() -> int:
    if os.name != "nt":
        print("此安装程序面向 Windows。其它系统请直接运行 backend/run.py。")
        return 1
    if not _single_instance():
        return 0
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    flags, options = parse_args(sys.argv[1:])
    write_crash_log("args=%r frozen=%s payload=%s" % (sys.argv[1:], getattr(sys, "frozen", False), payload_dir()))
    # 静默安装：SomniaStation-Setup.exe /silent [/dir=D:\path] [/no-autostart] [/no-firewall]
    #                                    [/no-launch] [/no-desktop] [/keep-data=false]
    # 静默卸载：SomniaStation-Setup.exe /silent /uninstall [/keep-data=false]
    if "silent" in flags:
        app = Installer(silent=True)
        if options.get("dir"):
            app.dir_var.set(options["dir"])
        if options.get("keep-data", "true").lower() in ("false", "0", "no"):
            app.keep_data_var.set(False)
        if "no-autostart" in flags:
            app.autostart_var.set(False)
        if "no-firewall" in flags:
            app.firewall_var.set(False)
        if "no-launch" in flags:
            app.launch_var.set(False)
        if "no-desktop" in flags:
            app.desktop_var.set(False)
        try:
            if "uninstall" in flags:
                app.uninstall()
            else:
                app.install()
        finally:
            code = app.exit_code
            try:
                app.destroy()
            except Exception:
                pass
        return code

    if "quiet" in flags:
        # 「应用和功能」的 QuietUninstallString：静默卸载
        run_quiet(["taskkill", "/IM", EXE_NAME, "/F"])

    # 安装目录里的 uninstall.exe 是本程序的副本：双击直接进入卸载流程
    is_uninstaller = Path(sys.executable).name.lower().startswith("uninstall")
    app = Installer()
    if is_uninstaller:
        app.after(150, app.uninstall)
    if os.environ.get("SOMNIA_INSTALLER_SELFTEST"):
        # 自检：确认底部按钮在窗口可视区域内（高 DPI 下防裁切）
        def _selftest():
            try:
                app.update_idletasks()
                window_h = app.winfo_height()
                window_w = app.winfo_width()
                info = ["window=%dx%d" % (window_w, window_h)]
                ok = True
                for name, widget in (("安装按钮", app.install_btn),):
                    widget.update_idletasks()
                    y = widget.winfo_rooty() - app.winfo_rooty()
                    bottom = y + widget.winfo_height()
                    visible = widget.winfo_ismapped() and 0 <= y and bottom <= window_h
                    ok = ok and visible
                    info.append("%s: y=%d h=%d bottom=%d mapped=%s visible=%s" % (
                        name, y, widget.winfo_height(), bottom, widget.winfo_ismapped(), visible))
                info.append("SELFTEST=%s" % ("PASS" if ok else "FAIL"))
                write_crash_log(" | ".join(info))
            finally:
                app.destroy()

        app.after(900, _selftest)
    app.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
