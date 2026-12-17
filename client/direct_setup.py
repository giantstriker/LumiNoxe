"""Install, upgrade, or uninstall LumiNoxe Direct cleanly without touching mainline LumiNoxe."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import tkinter as tk
from tkinter import filedialog, messagebox
import winreg
import zipfile

UNINSTALL_REG_SUBKEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\LumiNoxe-Direct"
PRODUCT_NAME = "LumiNoxe Direct"
CREATE_NO_WINDOW = 0x08000000
DETACHED_PROCESS = 0x00000008

PALETTE = {
    "PAPER": "#F9F8F5",
    "OAT": "#F0EEE6",
    "OAT_HOVER": "#E5E2D7",
    "CARD": "#FFFEFA",
    "LINE": "#E5E3DB",
    "INK": "#292824",
    "MUTED": "#706E65",
    "CLAY": "#D97757",
    "CLAY_HOVER": "#C86747",
    "RUST": "#AD4F32",
    "PEACH": "#FAECE4",
    "GREEN": "#34684F",
    "SAGE": "#E6EFE7",
    "RED": "#9F3D31",
    "RED_BG": "#FCECEA",
    "RED_HOVER": "#F7DCD8",
    "RED_BORDER": "#E8B9B3",
    "WHITE": "#FFFEFA",
}


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


def _enable_high_dpi() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _data_root() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "LumiNoxe-Direct"


def _stop_processes_under(roots: list[Path]) -> int:
    """Terminate only processes whose executable resides inside one of `roots` (never touching mainline LumiNoxe)."""
    if os.name != "nt":
        return 0
    prefixes = []
    for r in roots:
        try:
            norm = os.path.normcase(os.path.abspath(str(r)))
            if norm:
                prefixes.append(norm.rstrip("\\/") + "\\")
        except Exception:
            pass
    if not prefixes:
        return 0

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k32.Process32FirstW.restype = wintypes.BOOL
    k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    k32.Process32NextW.restype = wintypes.BOOL
    k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    k32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    k32.TerminateProcess.restype = wintypes.BOOL
    k32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    k32.CloseHandle.restype = wintypes.BOOL
    k32.CloseHandle.argtypes = [wintypes.HANDLE]

    self_pid = os.getpid()
    killed = 0
    snap = k32.CreateToolhelp32Snapshot(0x00000002, 0)
    if not snap or snap == wintypes.HANDLE(-1).value:
        return 0
    try:
        pe = _PROCESSENTRY32W()
        pe.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        if k32.Process32FirstW(snap, ctypes.byref(pe)):
            while True:
                pid = int(pe.th32ProcessID)
                if pid > 4 and pid != self_pid:
                    qh = k32.OpenProcess(0x1000, False, pid)
                    img_path = ""
                    if qh:
                        try:
                            buf = ctypes.create_unicode_buffer(1024)
                            sz = wintypes.DWORD(1024)
                            if k32.QueryFullProcessImageNameW(qh, 0, buf, ctypes.byref(sz)):
                                img_path = os.path.normcase(os.path.abspath(buf.value))
                        finally:
                            k32.CloseHandle(qh)
                    if img_path and any(img_path.startswith(pfx) for pfx in prefixes):
                        th = k32.OpenProcess(0x0001, False, pid)
                        if th:
                            try:
                                if k32.TerminateProcess(th, 1):
                                    killed += 1
                            finally:
                                k32.CloseHandle(th)
                if not k32.Process32NextW(snap, ctypes.byref(pe)):
                    break
    finally:
        k32.CloseHandle(snap)
    if killed:
        time.sleep(0.5)
    return killed


def is_direct_install_dir(target: Path) -> bool:
    if not target.exists():
        return True
    if not target.is_dir():
        return False
    try:
        entries = list(target.iterdir())
    except OSError:
        return False
    if not entries:
        return True
    return (target / ".direct_install.json").is_file() or (target / "LumiNoxeClient.exe").is_file()


def _known_folder(csidl: int) -> Path | None:
    if os.name != "nt":
        return None
    buf = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf) == 0 and buf.value:
        return Path(buf.value)
    return None


def _create_shortcut(lnk_path: Path, target_exe: Path, work_dir: Path, icon_exe: Path, desc: str) -> None:
    lnk_path.parent.mkdir(parents=True, exist_ok=True)
    ps = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$sc = $ws.CreateShortcut('{str(lnk_path).replace(chr(39), chr(39)*2)}'); "
        f"$sc.TargetPath = '{str(target_exe).replace(chr(39), chr(39)*2)}'; "
        f"$sc.WorkingDirectory = '{str(work_dir).replace(chr(39), chr(39)*2)}'; "
        f"$sc.IconLocation = '{str(icon_exe).replace(chr(39), chr(39)*2)},0'; "
        f"$sc.Description = '{desc.replace(chr(39), chr(39)*2)}'; "
        "$sc.Save()"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=CREATE_NO_WINDOW,
        timeout=15,
    )


def _register_windows_integration(target: Path) -> None:
    if os.name != "nt":
        return
    client_exe = target / "LumiNoxeClient.exe"
    uninst_exe = target / "uninstall.exe"
    desktop = _known_folder(0x0010)
    if desktop and client_exe.is_file():
        try:
            _create_shortcut(desktop / f"{PRODUCT_NAME}.lnk", client_exe, target, client_exe, PRODUCT_NAME)
        except Exception:
            pass
    programs = _known_folder(0x0002)
    if programs and client_exe.is_file():
        sm_dir = programs / PRODUCT_NAME
        try:
            _create_shortcut(sm_dir / f"{PRODUCT_NAME}.lnk", client_exe, target, client_exe, PRODUCT_NAME)
            if uninst_exe.is_file():
                _create_shortcut(sm_dir / f"卸载 {PRODUCT_NAME}.lnk", uninst_exe, target, uninst_exe, f"卸载 {PRODUCT_NAME}")
        except Exception:
            pass
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG_SUBKEY) as k:
            winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, PRODUCT_NAME)
            winreg.SetValueEx(k, "Publisher", 0, winreg.REG_SZ, "LumiNoxe")
            winreg.SetValueEx(k, "InstallLocation", 0, winreg.REG_SZ, str(target))
            winreg.SetValueEx(k, "DisplayIcon", 0, winreg.REG_SZ, str(client_exe))
            uninst_cmd = f'"{uninst_exe}"' if uninst_exe.is_file() else f'"{client_exe}"'
            winreg.SetValueEx(k, "UninstallString", 0, winreg.REG_SZ, uninst_cmd)
            winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)
    except Exception:
        pass


def _remove_windows_integration() -> None:
    if os.name != "nt":
        return
    desktop = _known_folder(0x0010)
    if desktop:
        p = desktop / f"{PRODUCT_NAME}.lnk"
        if p.exists():
            try:
                p.unlink()
            except Exception:
                pass
    programs = _known_folder(0x0002)
    if programs:
        sm_dir = programs / PRODUCT_NAME
        if sm_dir.exists():
            shutil.rmtree(sm_dir, ignore_errors=True)
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG_SUBKEY)
    except Exception:
        pass


def install(
    payload: Path | str,
    target: Path | str,
    *,
    allow_upgrade: bool = True,
    register_system: bool = True,
    force_overwrite: bool = False,
) -> Path:
    target = Path(target).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if target.is_file():
            raise FileExistsError("目标路径已存在同名文件，请更换安装目录。")
        has_entries = any(target.iterdir())
        if has_entries:
            if not allow_upgrade:
                raise FileExistsError("请选择尚不存在的安装目录，以保留已有版本。")
            if not force_overwrite and not is_direct_install_dir(target):
                raise FileExistsError("目标目录非空且不是 LumiNoxe Direct 目录，请确认路径或选择专门的安装目录。")

    stop_roots = [target]
    if register_system:
        stop_roots.append(_data_root())
    _stop_processes_under(stop_roots)

    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        stage = Path(temp) / "app"
        with zipfile.ZipFile(payload) as archive:
            archive.extractall(stage)
        if not (stage / "LumiNoxeClient.exe").is_file():
            raise ValueError("安装包不完整")
        (stage / ".direct_install.json").write_text(
            json.dumps({"product": PRODUCT_NAME, "installed_at": int(time.time())}, indent=2) + "\n",
            encoding="utf-8",
        )
        uninst_staged = stage / "uninstall.exe"
        unist_alias = stage / "unistall.exe"
        if uninst_staged.is_file() and not unist_alias.exists():
            try:
                os.link(uninst_staged, unist_alias)
            except OSError:
                shutil.copy2(uninst_staged, unist_alias)
        if not target.exists():
            stage.rename(target)
        else:
            backup = target.parent / f".{target.name}.upgrade_bak_{os.getpid()}"
            if backup.exists():
                shutil.rmtree(backup, ignore_errors=True)
            swapped = False
            try:
                target.rename(backup)
                try:
                    stage.rename(target)
                    swapped = True
                except OSError:
                    if not target.exists() and backup.exists():
                        backup.rename(target)
                    raise
            except OSError:
                swapped = False
            if swapped:
                shutil.rmtree(backup, ignore_errors=True)
            else:
                for src_root, _dirs, files in os.walk(stage):
                    rel = Path(src_root).relative_to(stage)
                    dst_dir = target / rel
                    dst_dir.mkdir(parents=True, exist_ok=True)
                    for fname in files:
                        src_file = Path(src_root) / fname
                        dst_file = dst_dir / fname
                        for _attempt in range(3):
                            try:
                                shutil.copy2(src_file, dst_file)
                                break
                            except PermissionError:
                                time.sleep(0.35)
                        else:
                            shutil.copy2(src_file, dst_file)
    if register_system:
        _register_windows_integration(target)
    return target / "LumiNoxeClient.exe"


def uninstall_dir(
    target: Path | str,
    *,
    remove_user_data: bool = False,
    register_system: bool = True,
    spawn_self_delete: bool = True,
) -> None:
    target = Path(target).resolve()
    stop_roots = [target]
    data_dir = _data_root()
    if register_system:
        stop_roots.append(data_dir)
    _stop_processes_under(stop_roots)
    if register_system:
        _remove_windows_integration()
        if remove_user_data and data_dir.exists():
            shutil.rmtree(data_dir, ignore_errors=True)

    self_exe = Path(sys.executable).resolve() if getattr(sys, "frozen", False) else None
    running_inside_target = bool(self_exe and target in self_exe.parents)
    if target.exists():
        for entry in list(target.iterdir()):
            if running_inside_target and self_exe and entry.resolve() == self_exe:
                continue
            try:
                if entry.is_dir() and not entry.is_symlink():
                    shutil.rmtree(entry, ignore_errors=True)
                else:
                    entry.unlink(missing_ok=True)
            except Exception:
                pass
        if not running_inside_target:
            shutil.rmtree(target, ignore_errors=True)
        elif spawn_self_delete and os.name == "nt" and len(target.parts) >= 3:
            bat_path = Path(tempfile.gettempdir()) / f"lnx_direct_uninstall_{os.getpid()}.bat"
            bat_content = (
                "@echo off\r\n"
                "chcp 65001 >nul\r\n"
                "ping 127.0.0.1 -n 3 >nul\r\n"
                f'rmdir /s /q "{target}"\r\n'
                f'if exist "{target}" (\r\n'
                "  ping 127.0.0.1 -n 4 >nul\r\n"
                f'  rmdir /s /q "{target}"\r\n'
                ")\r\n"
                'del /f /q "%~f0"\r\n'
            )
            try:
                bat_path.write_text(bat_content, encoding="utf-8")
                subprocess.Popen(
                    ["cmd.exe", "/c", str(bat_path)],
                    cwd=os.environ.get("TEMP", str(target.parent)),
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=CREATE_NO_WINDOW | DETACHED_PROCESS,
                )
            except Exception:
                pass


class _PillButton(tk.Canvas):
    """Claude-style rounded pill button in pure Tkinter for zero-dependency setup/uninstall UI."""

    def __init__(
        self,
        parent: tk.Widget,
        text: str,
        command,
        *,
        bg: str,
        hover_bg: str,
        fg: str,
        border: str | None = None,
        height: int = 40,
        radius: int = 12,
        font=("Segoe UI", 10, "bold"),
        width: int | None = None,
    ) -> None:
        super().__init__(
            parent,
            height=height,
            width=width or 140,
            bg=parent.cget("bg"),
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self._text = text
        self._cmd = command
        self._bg = bg
        self._hover_bg = hover_bg
        self._fg = fg
        self._border = border
        self._radius = radius
        self._font = font
        self._enabled = True
        self._hover = False
        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonRelease-1>", self._on_click)

    def set_text(self, text: str) -> None:
        self._text = text
        self._draw()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        self.configure(cursor="hand2" if enabled else "arrow")
        self._draw()

    def _on_enter(self, _event) -> None:
        if self._enabled:
            self._hover = True
            self._draw()

    def _on_leave(self, _event) -> None:
        if self._hover:
            self._hover = False
            self._draw()

    def _on_click(self, event) -> None:
        if not self._enabled or not self._cmd:
            return
        if 0 <= event.x <= self.winfo_width() and 0 <= event.y <= self.winfo_height():
            self._cmd()

    def _rounded_points(self, x1: float, y1: float, x2: float, y2: float, r: float) -> list[float]:
        r = min(r, (x2 - x1) / 2.0, (y2 - y1) / 2.0)
        return [
            x1 + r, y1,
            x2 - r, y1,
            x2, y1,
            x2, y1 + r,
            x2, y2 - r,
            x2, y2,
            x2 - r, y2,
            x1 + r, y2,
            x1, y2,
            x1, y2 - r,
            x1, y1 + r,
            x1, y1,
        ]

    def _draw(self) -> None:
        self.delete("all")
        w = max(self.winfo_width(), 20)
        h = max(self.winfo_height(), 20)
        fill = PALETTE["OAT"] if not self._enabled else (self._hover_bg if self._hover else self._bg)
        outline = PALETTE["LINE"] if not self._enabled else (self._border or fill)
        fg = PALETTE["MUTED"] if not self._enabled else self._fg
        pts = self._rounded_points(1, 1, w - 2, h - 2, self._radius)
        self.create_polygon(pts, smooth=True, fill=fill, outline=outline, width=1.2)
        self.create_text(w / 2, h / 2, text=self._text, fill=fg, font=self._font)


def _sunshine_mark(parent: tk.Widget, size: int = 30) -> tk.Canvas:
    """Original Sunshine-themed sun disc icon in pure Tkinter (no external icon/PIL needed)."""
    import math
    c = tk.Canvas(parent, width=size, height=size, bg=parent.cget("bg"), highlightthickness=0, bd=0)
    cx = cy = size / 2.0
    for i in range(8):
        ang = math.radians(i * 45)
        dx, dy = math.cos(ang), math.sin(ang)
        px, py = -dy, dx
        r0, r1, w = size * 0.30, size * 0.47, size * 0.07
        c.create_polygon(
            cx + dx * r1, cy + dy * r1,
            cx + dx * r0 - px * w, cy + dy * r0 - py * w,
            cx + dx * r0 + px * w, cy + dy * r0 + py * w,
            fill=PALETTE["CLAY"], outline="",
        )
    c.create_oval(size * 0.24, size * 0.24, size * 0.76, size * 0.76, fill="#F09A3E", outline="")
    c.create_oval(size * 0.34, size * 0.34, size * 0.66, size * 0.66, fill="#FFD88A", outline="")
    return c


def _apply_window_icon(win: tk.Tk) -> None:
    try:
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
        ico = base / "assets" / "app.ico"
        if ico.is_file():
            win.iconbitmap(default=str(ico))
    except Exception:
        pass


def run_install_app() -> None:
    _enable_high_dpi()
    root = tk.Tk()
    root.title(f"安装 / 升级 {PRODUCT_NAME}")
    root.configure(bg=PALETTE["PAPER"])
    root.resizable(False, False)
    _apply_window_icon(root)

    outer = tk.Frame(root, bg=PALETTE["PAPER"], padx=24, pady=22)
    outer.pack(fill="both", expand=True)

    # Header
    hdr = tk.Frame(outer, bg=PALETTE["PAPER"])
    hdr.pack(fill="x", pady=(0, 14))
    _sunshine_mark(hdr, 30).pack(side="left", padx=(0, 10))
    title_col = tk.Frame(hdr, bg=PALETTE["PAPER"])
    title_col.pack(side="left", fill="x", expand=True)
    tk.Label(
        title_col, text=PRODUCT_NAME, fg=PALETTE["INK"], bg=PALETTE["PAPER"], font=("Georgia", 18, "bold")
    ).pack(anchor="w")
    tk.Label(
        title_col,
        text="去中心化 P2P 直连桌面端 · 支持无损覆盖升级",
        fg=PALETTE["MUTED"],
        bg=PALETTE["PAPER"],
        font=("Segoe UI", 9),
    ).pack(anchor="w")

    # Card
    card = tk.Frame(
        outer,
        bg=PALETTE["CARD"],
        highlightbackground=PALETTE["LINE"],
        highlightthickness=1,
        padx=18,
        pady=16,
    )
    card.pack(fill="x")

    default_dir = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "Programs" / "LumiNoxe-Direct"
    directory = tk.StringVar(value=str(default_dir))
    hint_var = tk.StringVar()

    def refresh_hint(*_args) -> None:
        p = Path(directory.get().strip() or str(default_dir))
        if p.exists() and (p / "LumiNoxeClient.exe").is_file():
            hint_var.set("● 检测到已有 LumiNoxe Direct：将自动停止旧版并发覆盖升级，保留已有配对凭据。")
            hint_lbl.configure(fg=PALETTE["GREEN"])
            install_btn.set_text("覆盖升级安装")
        elif p.exists() and any(p.iterdir()):
            hint_var.set("⚠ 目标目录非空（非本程序目录）：建议选择专门目录或清空后再安装。")
            hint_lbl.configure(fg=PALETTE["RUST"])
            install_btn.set_text("安装到所选目录")
        else:
            hint_var.set("● 将在目标目录创建独立运行环境与 uninstall.exe，不影响主线版 LumiNoxe。")
            hint_lbl.configure(fg=PALETTE["MUTED"])
            install_btn.set_text("立即安装")

    tk.Label(
        card, text="安装目录", fg=PALETTE["INK"], bg=PALETTE["CARD"], font=("Segoe UI", 10, "bold")
    ).pack(anchor="w", pady=(0, 6))

    path_row = tk.Frame(card, bg=PALETTE["CARD"])
    path_row.pack(fill="x", pady=(0, 8))
    entry = tk.Entry(
        path_row,
        textvariable=directory,
        width=48,
        bg=PALETTE["PAPER"],
        fg=PALETTE["INK"],
        relief="flat",
        highlightbackground=PALETTE["LINE"],
        highlightcolor=PALETTE["CLAY"],
        highlightthickness=1,
        font=("Consolas", 9),
    )
    entry.pack(side="left", fill="x", expand=True, ipady=7, padx=(0, 8))

    def browse() -> None:
        parent = filedialog.askdirectory(initialdir=str(Path(directory.get()).parent))
        if parent:
            chosen = Path(parent)
            if chosen.name.lower() != "luminoxe-direct":
                chosen = chosen / "LumiNoxe-Direct"
            directory.set(str(chosen))

    _PillButton(
        path_row,
        "更改目录",
        browse,
        bg=PALETTE["OAT"],
        hover_bg=PALETTE["OAT_HOVER"],
        fg=PALETTE["INK"],
        border=PALETTE["LINE"],
        height=34,
        radius=10,
        width=92,
        font=("Segoe UI", 9, "bold"),
    ).pack(side="right")

    hint_lbl = tk.Label(
        card, textvariable=hint_var, fg=PALETTE["MUTED"], bg=PALETTE["CARD"], font=("Segoe UI", 9), wraplength=450, justify="left"
    )
    hint_lbl.pack(anchor="w", pady=(2, 4))

    btn_row = tk.Frame(outer, bg=PALETTE["PAPER"])
    btn_row.pack(fill="x", pady=(14, 0))

    def start() -> None:
        target_path = Path(directory.get().strip())
        force = False
        if target_path.exists() and target_path.is_dir() and any(target_path.iterdir()) and not is_direct_install_dir(target_path):
            if not messagebox.askyesno("目录非空确认", f"目录 {target_path} 内已有其他文件。\n\n是否仍将 LumiNoxe Direct 覆盖安装到此目录？"):
                return
            force = True
        try:
            install_btn.set_enabled(False)
            install_btn.set_text("正在解压并配置快捷方式…")
            root.update_idletasks()
            payload = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "payload.zip"
            exe = install(payload, target_path, allow_upgrade=True, register_system=True, force_overwrite=force)
            if messagebox.askyesno("安装完成", f"{PRODUCT_NAME} 已就绪！\n安装目录：{exe.parent}\n卸载程序：{exe.parent / 'uninstall.exe'}\n\n是否立即启动？"):
                subprocess.Popen([str(exe)], cwd=str(exe.parent))
            root.destroy()
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            messagebox.showerror("安装失败", str(exc))
            install_btn.set_enabled(True)
            refresh_hint()

    install_btn = _PillButton(
        btn_row,
        "立即安装",
        start,
        bg=PALETTE["CLAY"],
        hover_bg=PALETTE["CLAY_HOVER"],
        fg=PALETTE["WHITE"],
        height=42,
        radius=12,
        font=("Segoe UI", 10, "bold"),
    )
    install_btn.pack(fill="x")

    directory.trace_add("write", refresh_hint)
    refresh_hint()
    root.mainloop()


def run_uninstall_app(target_override: Path | None = None, silent: bool = False) -> int:
    _enable_high_dpi()
    if target_override is not None:
        target = Path(target_override).resolve()
    elif getattr(sys, "frozen", False):
        target = Path(sys.executable).resolve().parent
    else:
        target = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "Programs" / "LumiNoxe-Direct"

    if silent:
        uninstall_dir(target, remove_user_data=False, register_system=True, spawn_self_delete=True)
        return 0

    root = tk.Tk()
    root.title(f"卸载 {PRODUCT_NAME}")
    root.configure(bg=PALETTE["PAPER"])
    root.resizable(False, False)
    _apply_window_icon(root)

    outer = tk.Frame(root, bg=PALETTE["PAPER"], padx=24, pady=22)
    outer.pack(fill="both", expand=True)

    hdr = tk.Frame(outer, bg=PALETTE["PAPER"])
    hdr.pack(fill="x", pady=(0, 14))
    _sunshine_mark(hdr, 30).pack(side="left", padx=(0, 10))
    title_col = tk.Frame(hdr, bg=PALETTE["PAPER"])
    title_col.pack(side="left", fill="x", expand=True)
    tk.Label(
        title_col, text=f"卸载 {PRODUCT_NAME}", fg=PALETTE["INK"], bg=PALETTE["PAPER"], font=("Georgia", 17, "bold")
    ).pack(anchor="w")
    tk.Label(
        title_col, text="仅移除 Direct 分支程序，不会影响主线版 LumiNoxe", fg=PALETTE["MUTED"], bg=PALETTE["PAPER"], font=("Segoe UI", 9)
    ).pack(anchor="w")

    card = tk.Frame(
        outer,
        bg=PALETTE["CARD"],
        highlightbackground=PALETTE["LINE"],
        highlightthickness=1,
        padx=18,
        pady=16,
    )
    card.pack(fill="x")

    tk.Label(
        card,
        text=f"安装目录：\n{target}",
        fg=PALETTE["INK"],
        bg=PALETTE["CARD"],
        font=("Consolas", 9),
        justify="left",
        wraplength=420,
    ).pack(anchor="w", pady=(0, 10))

    wipe_data = tk.BooleanVar(value=False)
    tk.Checkbutton(
        card,
        text=f"同时清理本机配对凭据与配置（{_data_root()}）",
        variable=wipe_data,
        bg=PALETTE["CARD"],
        fg=PALETTE["MUTED"],
        activebackground=PALETTE["CARD"],
        selectcolor=PALETTE["PAPER"],
        font=("Segoe UI", 9),
    ).pack(anchor="w")

    btn_row = tk.Frame(outer, bg=PALETTE["PAPER"])
    btn_row.pack(fill="x", pady=(14, 0))

    def do_uninstall() -> None:
        uninst_btn.set_enabled(False)
        uninst_btn.set_text("正在清理程序与快捷方式…")
        root.update_idletasks()
        uninstall_dir(target, remove_user_data=wipe_data.get(), register_system=True, spawn_self_delete=True)
        messagebox.showinfo("卸载完成", f"{PRODUCT_NAME} 已完成卸载。")
        root.destroy()

    _PillButton(
        btn_row,
        "取消",
        root.destroy,
        bg=PALETTE["OAT"],
        hover_bg=PALETTE["OAT_HOVER"],
        fg=PALETTE["INK"],
        border=PALETTE["LINE"],
        height=40,
        radius=12,
        width=130,
    ).pack(side="left", padx=(0, 10))

    uninst_btn = _PillButton(
        btn_row,
        "确认卸载",
        do_uninstall,
        bg=PALETTE["RED_BG"],
        hover_bg=PALETTE["RED_HOVER"],
        fg=PALETTE["RED"],
        border=PALETTE["RED_BORDER"],
        height=40,
        radius=12,
    )
    uninst_btn.pack(side="left", fill="x", expand=True)
    root.mainloop()
    return 0


def main() -> None:
    if "--uninstall" in sys.argv:
        sys.exit(run_uninstall_app(silent=("--silent" in sys.argv)))
    run_install_app()


if __name__ == "__main__":
    main()
