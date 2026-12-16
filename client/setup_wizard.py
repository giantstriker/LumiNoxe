from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import winreg
import zipfile
import zlib
from pathlib import Path

APP_NAME = "LumiNoxe"
APP_VERSION = "3.0.0"
APP_EXE = "LumiNoxeClient.exe"
UNINSTALL_REG_SUBKEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\LumiNoxe"
CREATE_NO_WINDOW = 0x08000000

LANG_ORDER = ["zh-CN", "zh-TW", "en", "ja"]
LANG_BADGES = {"zh-CN": "简", "zh-TW": "繁", "en": "EN", "ja": "日"}

STRINGS: dict[str, dict[str, str]] = {
    "zh-CN": {
        "title": f"LumiNoxe 安装程序 v{APP_VERSION}",
        "headline": "安装 LumiNoxe 被控端",
        "subtitle": "零管理员权限 · 内置便携版 Sunshine & moonlight-web · 秒开启动",
        "dir_label": "安装目录:",
        "browse": "浏览...",
        "opt_desktop": "创建桌面快捷方式",
        "opt_startmenu": "创建开始菜单快捷方式",
        "opt_launch": "安装完成后立即启动 LumiNoxe",
        "upgrade_note": "提示：覆盖安装会自动保留现有配置（luminoxe_client.json）、配对信息与 Sunshine 设置。",
        "btn_install": "立即安装",
        "btn_cancel": "取消",
        "btn_finish": "完成",
        "st_ready": "就绪，点击「立即安装」开始。",
        "st_stopping": "正在检测并关闭冲突进程（LumiNoxe / Sunshine / moonlight-web）...",
        "st_extracting": "正在解压程序文件 ({cur}/{tot})...",
        "st_shortcuts": "正在创建快捷方式并写入卸载信息...",
        "st_done": "安装完成！已预解压运行环境，下次启动秒开。",
        "st_failed": "安装失败: {err}",
        "err_payload": "安装包内缺少核心负载 payload.zip，请重新构建安装包。",
        "err_dir": "请选择有效的安装目录。",
        "uninstall_lnk": "卸载 LumiNoxe",
    },
    "zh-TW": {
        "title": f"LumiNoxe 安裝程式 v{APP_VERSION}",
        "headline": "安裝 LumiNoxe 被控端",
        "subtitle": "免管理員權限 · 內建攜帶版 Sunshine & moonlight-web · 秒開啟動",
        "dir_label": "安裝目錄:",
        "browse": "瀏覽...",
        "opt_desktop": "建立桌面捷徑",
        "opt_startmenu": "建立開始功能表捷徑",
        "opt_launch": "安裝完成後立即啟動 LumiNoxe",
        "upgrade_note": "提示：覆蓋安裝會自動保留現有設定（luminoxe_client.json）、配對資訊與 Sunshine 設定。",
        "btn_install": "立即安裝",
        "btn_cancel": "取消",
        "btn_finish": "完成",
        "st_ready": "就緒，點擊「立即安裝」開始。",
        "st_stopping": "正在偵測並關閉衝突行程（LumiNoxe / Sunshine / moonlight-web）...",
        "st_extracting": "正在解壓縮程式檔案 ({cur}/{tot})...",
        "st_shortcuts": "正在建立捷徑並寫入解除安裝資訊...",
        "st_done": "安裝完成！已預先解壓縮執行環境，下次啟動秒開。",
        "st_failed": "安裝失敗: {err}",
        "err_payload": "安裝包內缺少核心檔案 payload.zip，請重新建置安裝包。",
        "err_dir": "請選擇有效的安裝目錄。",
        "uninstall_lnk": "解除安裝 LumiNoxe",
    },
    "en": {
        "title": f"LumiNoxe Setup v{APP_VERSION}",
        "headline": "Install LumiNoxe Host Client",
        "subtitle": "No Admin Required · Pre-extracted Sunshine & moonlight-web · Instant Launch",
        "dir_label": "Install folder:",
        "browse": "Browse...",
        "opt_desktop": "Create Desktop shortcut",
        "opt_startmenu": "Create Start Menu shortcuts",
        "opt_launch": "Launch LumiNoxe after installation",
        "upgrade_note": "Note: Installing over an existing folder preserves luminoxe_client.json, pairing, and Sunshine config.",
        "btn_install": "Install",
        "btn_cancel": "Cancel",
        "btn_finish": "Finish",
        "st_ready": "Ready. Click Install to begin.",
        "st_stopping": "Detecting and closing conflicting processes (LumiNoxe / Sunshine / moonlight-web)...",
        "st_extracting": "Extracting files ({cur}/{tot})...",
        "st_shortcuts": "Creating shortcuts and registering uninstaller...",
        "st_done": "Installation complete! LumiNoxe is ready for instant launch.",
        "st_failed": "Installation failed: {err}",
        "err_payload": "Embedded payload.zip not found. Please rebuild the installer.",
        "err_dir": "Please choose a valid installation directory.",
        "uninstall_lnk": "Uninstall LumiNoxe",
    },
    "ja": {
        "title": f"LumiNoxe セットアップ v{APP_VERSION}",
        "headline": "LumiNoxe ホストをインストール",
        "subtitle": "管理者権限不要 · Sunshine & moonlight-web 展開済み · 高速起動",
        "dir_label": "インストール先:",
        "browse": "参照...",
        "opt_desktop": "デスクトップにショートカットを作成",
        "opt_startmenu": "スタートメニューにショートカットを作成",
        "opt_launch": "インストール完了後に LumiNoxe を起動",
        "upgrade_note": "注：上書きインストール時は設定ファイル（luminoxe_client.json）やペアリング情報を保持します。",
        "btn_install": "インストール",
        "btn_cancel": "キャンセル",
        "btn_finish": "完了",
        "st_ready": "準備完了。「インストール」をクリックしてください。",
        "st_stopping": "競合プロセスを検出して終了しています（LumiNoxe / Sunshine / moonlight-web）...",
        "st_extracting": "ファイルを展開しています ({cur}/{tot})...",
        "st_shortcuts": "ショートカット作成とアンインストーラー登録中...",
        "st_done": "インストール完了！次回から高速起動できます。",
        "st_failed": "インストール失敗: {err}",
        "err_payload": "payload.zip が見つかりません。インストーラーを再ビルドしてください。",
        "err_dir": "有効なインストール先フォルダを選択してください。",
        "uninstall_lnk": "LumiNoxe をアンインストール",
    },
}


def detect_system_lang() -> str:
    try:
        lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        primary = lang_id & 0x3FF
        if lang_id in (0x0404, 0x0C04, 0x1004, 0x1404):
            return "zh-TW"
        if primary == 0x04:
            return "zh-CN"
        if primary == 0x11:
            return "ja"
    except Exception:
        pass
    return "en"


def _enable_high_dpi() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _resource_path(relative: str) -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / relative
    return Path(__file__).resolve().parent / relative


LEGACY_UNINSTALL_REG_SUBKEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\LuminaPlay"


def _find_legacy_install_dir() -> Path | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, LEGACY_UNINSTALL_REG_SUBKEY) as k:
            prev, _ = winreg.QueryValueEx(k, "InstallLocation")
            prev_s = str(prev).strip()
            if prev_s and Path(prev_s).exists():
                return Path(prev_s)
    except Exception:
        pass
    return None


def _default_install_dir() -> Path:
    # 1. Reuse existing LumiNoxe installation directory on upgrades
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG_SUBKEY) as k:
            prev, _ = winreg.QueryValueEx(k, "InstallLocation")
            prev_s = str(prev).strip()
            if prev_s:
                p = Path(prev_s)
                if p.exists() or p.parent.exists():
                    return p
    except Exception:
        pass
    # 2. If migrating from legacy LuminaPlay (e.g. D:\LuminaPlay), suggest sibling D:\LumiNoxe
    legacy = _find_legacy_install_dir()
    if legacy is not None:
        if legacy.name.lower() == "luminaplay":
            return legacy.parent / APP_NAME
        return legacy
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        return Path(local_app) / APP_NAME
    return Path.home() / "AppData" / "Local" / APP_NAME


def _get_known_folder(csidl: int) -> Path | None:
    buf = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf) == 0 and buf.value:
        return Path(buf.value)
    return None


# -------------------- Native Win32 Process Stopper (zero PowerShell) --------------------
_TH32CS_SNAPPROCESS = 0x00000002
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_PROCESS_TERMINATE = 0x0001
_INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


_k32 = ctypes.windll.kernel32
_k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
_k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
_k32.Process32FirstW.restype = wintypes.BOOL
_k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
_k32.Process32NextW.restype = wintypes.BOOL
_k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
_k32.OpenProcess.restype = wintypes.HANDLE
_k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_k32.QueryFullProcessImageNameW.restype = wintypes.BOOL
_k32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
_k32.TerminateProcess.restype = wintypes.BOOL
_k32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
_k32.CloseHandle.restype = wintypes.BOOL
_k32.CloseHandle.argtypes = [wintypes.HANDLE]


_GLOBAL_CONFLICT_NAMES = {
    "luminoxeclient.exe",
    "luminaplayclient.exe",
    "remoteplayclient.exe",
    "sunshine-gui.exe",
    "sunshinesvc.exe",
    "sunshine.exe",
}

_MOONLIGHT_WEB_NAMES = {
    "web-server.exe",
    "streamer.exe",
}


def _query_pid_path(pid: int) -> str:
    h = _k32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        sz = wintypes.DWORD(1024)
        if _k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(sz)):
            return buf.value
        return ""
    finally:
        _k32.CloseHandle(h)


def _terminate_pid(pid: int) -> bool:
    h = _k32.OpenProcess(_PROCESS_TERMINATE, False, pid)
    if not h:
        return False
    try:
        return bool(_k32.TerminateProcess(h, 1))
    finally:
        _k32.CloseHandle(h)


def _find_conflicting_pids(target_dir: Path) -> list[tuple[int, str]]:
    """
    Find ALL conflicting processes across the system AND any process running inside target_dir:
      - LumiNoxeClient.exe / legacy RemotePlayClient.exe (any path)
      - sunshine-gui.exe / sunshinesvc.exe / sunshine.exe (any path — avoids port 47989/47990 conflicts)
      - web-server.exe / streamer.exe belonging to moonlight-web / LumiNoxe / target_dir
      - Any other process whose executable resides inside target_dir (prevents WinError 32 file locks)
    """
    prefix = os.path.normcase(os.path.abspath(str(target_dir))).rstrip("\\") + "\\"
    skip_pids = {os.getpid(), os.getppid()}
    snap = _k32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
    if not snap or snap == _INVALID_HANDLE_VALUE:
        return []
    found: list[tuple[int, str]] = []
    try:
        pe = _PROCESSENTRY32W()
        pe.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        if _k32.Process32FirstW(snap, ctypes.byref(pe)):
            while True:
                pid = int(pe.th32ProcessID)
                name = pe.szExeFile.lower()
                if pid not in skip_pids and pid > 4:
                    if name in _GLOBAL_CONFLICT_NAMES:
                        found.append((pid, name))
                    else:
                        p = _query_pid_path(pid)
                        norm = os.path.normcase(os.path.abspath(p)) if p else ""
                        if name in _MOONLIGHT_WEB_NAMES:
                            if (not norm) or norm.startswith(prefix) or ("moonlight-web" in norm) or ("luminoxe" in norm) or ("luminaplay" in norm) or ("remoteplay" in norm):
                                found.append((pid, name))
                        elif norm and norm.startswith(prefix):
                            found.append((pid, name))
                if not _k32.Process32NextW(snap, ctypes.byref(pe)):
                    break
    finally:
        _k32.CloseHandle(snap)
    return found


_LAST_INSTALL_STATE = {"had_system_service": False, "prev_elevated": False}


def _is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _has_system_services(install_dir: Path) -> bool:
    """Return True if LumiNoxe SYSTEM boot service or SunshineService is installed/configured."""
    try:
        cfg_p = install_dir / "luminoxe_client.json"
        if cfg_p.is_file():
            import json as _json
            j = _json.loads(cfg_p.read_text(encoding="utf-8-sig"))
            if bool(j.get("system_boot_service", False)) or bool(j.get("boot_service_enabled", False)):
                return True
    except Exception:
        pass
    try:
        cp = subprocess.run(
            ["schtasks", "/Query", "/TN", "LumiNoxeBootService"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=4,
            creationflags=CREATE_NO_WINDOW,
        )
        if cp.returncode == 0:
            return True
    except Exception:
        pass
    try:
        cp2 = subprocess.run(
            ["sc", "query", "SunshineService"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=4,
            creationflags=CREATE_NO_WINDOW,
        )
        if cp2.returncode == 0:
            return True
    except Exception:
        pass
    return False


def _restart_system_services() -> None:
    """Restore SunshineService & LumiNoxeBootService after an in-place upgrade."""
    cmd_args = "/c sc start SunshineService & schtasks /Run /TN LumiNoxeBootService"
    try:
        if _is_admin():
            subprocess.run(
                ["cmd.exe", "/c", "sc start SunshineService & schtasks /Run /TN LumiNoxeBootService"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
                creationflags=CREATE_NO_WINDOW,
            )
        else:
            ctypes.windll.shell32.ShellExecuteW(None, "runas", "cmd.exe", cmd_args, None, 0)
    except Exception:
        pass


def _elevated_kill_pids(pids: list[int]) -> None:
    """Invoke a single elevated cmd.exe via UAC ONLY when Admin/SYSTEM-owned processes refuse non-admin termination."""
    if not pids:
        return
    try:
        kill_parts = " & ".join(f"taskkill /F /T /PID {int(p)}" for p in pids)
        cmd_args = f'/c sc stop SunshineService & schtasks /End /TN LumiNoxeBootService & {kill_parts}'
        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", "cmd.exe", cmd_args, None, 0)
        if rc > 32:
            # Give the elevated helper a brief window to stop the services & processes
            time.sleep(1.5)
    except Exception:
        pass


def _stop_conflicting_processes(target_dir: Path) -> int:
    # 0. Ask any running LumiNoxe SYSTEM boot daemon to stop cleanly and actually wait for it
    try:
        stop_flg = target_dir / ".runtime" / "logs" / "service_stop.flag"
        if stop_flg.parent.exists():
            stop_flg.write_text("stop", encoding="utf-8")
        subprocess.run(
            ["schtasks", "/End", "/TN", "LumiNoxeBootService"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=4,
            creationflags=CREATE_NO_WINDOW,
        )
        if stop_flg.exists():
            for _ in range(12):
                if not _find_conflicting_pids(target_dir):
                    try:
                        stop_flg.unlink()
                    except Exception:
                        pass
                    return 1
                time.sleep(0.25)
    except Exception:
        pass

    procs = _find_conflicting_pids(target_dir)
    if not procs:
        return 0
    closed = len(procs)

    # 1. Close client & sunshine-gui.exe FIRST so no watchdog respawns anything and no tray error dialog pops up
    for pid, name in procs:
        if name in ("luminoxeclient.exe", "luminaplayclient.exe", "remoteplayclient.exe", "sunshine-gui.exe"):
            _terminate_pid(pid)

    # 2. Try graceful stop on sunshine.exe (and legacy SunshineService if running) so NVENC releases cleanly
    sun_pids = [pid for pid, name in procs if name in ("sunshine.exe", "sunshinesvc.exe")]
    if sun_pids:
        try:
            subprocess.run(
                ["sc", "stop", "SunshineService"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=4,
                creationflags=CREATE_NO_WINDOW,
            )
        except Exception:
            pass
        for pid in sun_pids:
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(pid)],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=5,
                    creationflags=CREATE_NO_WINDOW,
                )
            except Exception:
                pass
        for _ in range(15):
            if not any(n in ("sunshine.exe", "sunshinesvc.exe") for _, n in _find_conflicting_pids(target_dir)):
                break
            time.sleep(0.2)

    # 3. Terminate any remaining conflicting processes (web-server.exe / streamer.exe / stubborn sunshine.exe / folder locks)
    for pid, _ in _find_conflicting_pids(target_dir):
        if not _terminate_pid(pid):
            try:
                subprocess.run(
                    ["taskkill", "/F", "/PID", str(pid)],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=4,
                    creationflags=CREATE_NO_WINDOW,
                )
            except Exception:
                pass

    # 4. Double-check any late-spawned sunshine-gui.exe and wait for OS file locks to release
    time.sleep(0.4)
    remaining = _find_conflicting_pids(target_dir)
    for pid, name in remaining:
        if name == "sunshine-gui.exe":
            _terminate_pid(pid)

    # 5. If elevated/SYSTEM processes (e.g. web-server.exe spawned by LumiNoxeBootService) still remain,
    #    invoke one UAC-elevated cleanup so upgrading never hits [Errno 13] Permission denied.
    remaining = _find_conflicting_pids(target_dir)
    if remaining:
        _LAST_INSTALL_STATE["prev_elevated"] = True
        _elevated_kill_pids([pid for pid, _ in remaining])
        for _ in range(12):
            if not _find_conflicting_pids(target_dir):
                break
            time.sleep(0.25)

    time.sleep(0.2)
    try:
        stop_flg = target_dir / ".runtime" / "logs" / "service_stop.flag"
        if stop_flg.exists():
            stop_flg.unlink()
    except Exception:
        pass
    return closed


def _is_same_file_crc(dest: Path, info: zipfile.ZipInfo) -> bool:
    """Fast check: if an existing file matches zip entry size & CRC32, skip rewriting it."""
    try:
        if not dest.exists() or dest.stat().st_size != info.file_size:
            return False
        crc = 0
        with open(dest, "rb") as f:
            while True:
                chunk = f.read(1024 * 256)
                if not chunk:
                    break
                crc = zlib.crc32(chunk, crc)
        return (crc & 0xFFFFFFFF) == info.CRC
    except Exception:
        return False


def _extract_entry_resilient(zf: zipfile.ZipFile, info: zipfile.ZipInfo, dest: Path) -> None:
    """Write zip entry safely; skips identical files and renames locked executables aside if needed."""
    if _is_same_file_crc(dest, info):
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Clean up any stale .lp_old* files from a previous in-place upgrade
    for old_stale in dest.parent.glob(f"{dest.name}.lp_old*"):
        try:
            old_stale.unlink()
        except Exception:
            pass
    try:
        with zf.open(info, "r") as src, open(dest, "wb") as dst:
            shutil.copyfileobj(src, dst, length=1024 * 256)
    except PermissionError:
        # Windows allows renaming a running .exe/.dll out of the way even when overwrite returns EACCES
        aside = dest.with_name(f"{dest.name}.lp_old.{int(time.time())}")
        try:
            dest.rename(aside)
            with zf.open(info, "r") as src, open(dest, "wb") as dst:
                shutil.copyfileobj(src, dst, length=1024 * 256)
        except Exception:
            # Re-raise original PermissionError if rename-aside also fails
            raise


def _should_preserve_on_upgrade(rel_posix: str, dest_path: Path) -> bool:
    if not dest_path.exists():
        return False
    low = rel_posix.lower().lstrip("/")
    if low in ("luminoxe_client.json", "luminaplay_client.json"):
        return True
    if low.startswith(".runtime/sunshine/config/"):
        return True
    if low in (
        ".runtime/moonlight-web/package/server/data.json",
        ".runtime/moonlight-web/package/server/config.json",
    ):
        return True
    return False


def _migrate_legacy_luminaplay(install_dir: Path) -> None:
    """Seamlessly carry over config, Sunshine settings, and pairing when upgrading from legacy LuminaPlay."""
    import json
    target_cfg = install_dir / "luminoxe_client.json"
    if target_cfg.exists():
        return
    src_dir = install_dir if (install_dir / "luminaplay_client.json").exists() else _find_legacy_install_dir()
    if not src_dir or not (src_dir / "luminaplay_client.json").exists():
        return
    try:
        raw = json.loads((src_dir / "luminaplay_client.json").read_text(encoding="utf-8-sig"))
        raw["install_dir"] = str(install_dir)
        target_cfg.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        return
    if src_dir.resolve() != install_dir.resolve():
        src_sun = src_dir / ".runtime" / "sunshine" / "config"
        dst_sun = install_dir / ".runtime" / "sunshine" / "config"
        if src_sun.is_dir() and not (dst_sun / "sunshine_state.json").exists():
            try:
                shutil.copytree(src_sun, dst_sun, dirs_exist_ok=True)
            except Exception:
                pass
        for rel in (
            ".runtime/moonlight-web/package/server/data.json",
            ".runtime/moonlight-web/package/server/config.json",
        ):
            s = src_dir / rel
            d = install_dir / rel
            if s.exists() and not d.exists():
                try:
                    d.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(s, d)
                except Exception:
                    pass
    # Clean up obsolete LuminaPlay shortcuts & uninstall entry after successful migration
    try:
        desk = _get_known_folder(0x0010)
        if desk and (desk / "LuminaPlay.lnk").exists():
            (desk / "LuminaPlay.lnk").unlink()
        progs = _get_known_folder(0x0002)
        if progs and (progs / "LuminaPlay").exists():
            shutil.rmtree(progs / "LuminaPlay", ignore_errors=True)
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, LEGACY_UNINSTALL_REG_SUBKEY)
    except Exception:
        pass


def _set_folder_hidden(path: Path) -> None:
    try:
        path.mkdir(parents=True, exist_ok=True)
        ctypes.windll.kernel32.SetFileAttributesW(str(path), 0x02)
    except Exception:
        pass


def _create_shortcuts(
    install_dir: Path,
    desktop: bool,
    start_menu: bool,
    uninstall_label: str,
) -> None:
    exe_path = str(install_dir / APP_EXE)
    work_dir = str(install_dir)
    icon_loc = f"{exe_path},0"

    entries: list[tuple[str, str, str, str, str]] = []
    if desktop:
        desk = _get_known_folder(0x0010)
        if desk:
            entries.append((str(desk / f"{APP_NAME}.lnk"), exe_path, "", work_dir, icon_loc))
    if start_menu:
        progs = _get_known_folder(0x0002)
        if progs:
            sm_dir = progs / APP_NAME
            sm_dir.mkdir(parents=True, exist_ok=True)
            entries.append((str(sm_dir / f"{APP_NAME}.lnk"), exe_path, "", work_dir, icon_loc))
            entries.append((str(sm_dir / f"{uninstall_label}.lnk"), exe_path, "--uninstall", work_dir, icon_loc))

    if not entries:
        return

    def _vbs_esc(s: str) -> str:
        return s.replace('"', '""')

    lines = ['Set ws = CreateObject("WScript.Shell")']
    for lnk, target, args, cwd, icon in entries:
        lines.append(f'Set sc = ws.CreateShortcut("{_vbs_esc(lnk)}")')
        lines.append(f'sc.TargetPath = "{_vbs_esc(target)}"')
        if args:
            lines.append(f'sc.Arguments = "{_vbs_esc(args)}"')
        lines.append(f'sc.WorkingDirectory = "{_vbs_esc(cwd)}"')
        lines.append(f'sc.IconLocation = "{_vbs_esc(icon)}"')
        lines.append("sc.Save")

    vbs_path = Path(tempfile.gettempdir()) / f"lp_lnk_{os.getpid()}.vbs"
    try:
        # UTF-16LE with BOM so cscript handles Unicode user paths reliably
        vbs_path.write_bytes("\r\n".join(lines).encode("utf-16"))
        subprocess.run(
            ["cscript.exe", "//nologo", "//B", str(vbs_path)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=15,
            creationflags=CREATE_NO_WINDOW,
        )
    finally:
        try:
            vbs_path.unlink()
        except Exception:
            pass


def _register_uninstaller(install_dir: Path, total_bytes: int) -> None:
    exe_path = str(install_dir / APP_EXE)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG_SUBKEY) as k:
        winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
        winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
        winreg.SetValueEx(k, "Publisher", 0, winreg.REG_SZ, APP_NAME)
        winreg.SetValueEx(k, "InstallLocation", 0, winreg.REG_SZ, str(install_dir))
        winreg.SetValueEx(k, "DisplayIcon", 0, winreg.REG_SZ, f"{exe_path},0")
        winreg.SetValueEx(k, "UninstallString", 0, winreg.REG_SZ, f'"{exe_path}" --uninstall')
        winreg.SetValueEx(k, "QuietUninstallString", 0, winreg.REG_SZ, f'"{exe_path}" --uninstall --silent')
        winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "EstimatedSize", 0, winreg.REG_DWORD, max(1, int(total_bytes // 1024)))


def perform_install(
    install_dir: Path,
    desktop_shortcut: bool,
    start_menu_shortcut: bool,
    lang: str,
    on_progress=None,
) -> None:
    payload = _resource_path("payload.zip")
    if not payload.exists():
        # Dev fallback: check build/payload.zip
        alt = Path(__file__).resolve().parent / "build" / "payload.zip"
        if alt.exists():
            payload = alt
        else:
            raise FileNotFoundError(STRINGS[lang]["err_payload"])

    install_dir = install_dir.resolve()
    _LAST_INSTALL_STATE["had_system_service"] = _has_system_services(install_dir)
    _LAST_INSTALL_STATE["prev_elevated"] = _is_admin()
    if on_progress:
        on_progress(2, STRINGS[lang]["st_stopping"])
    _stop_conflicting_processes(install_dir)
    install_dir.mkdir(parents=True, exist_ok=True)
    # Grant current user inheritable Full Control (OI)(CI)F BEFORE extracting so D:\ / E:\ installs
    # also allow foundation-sunshine to atomically publish local-auth.token without Admin/SYSTEM.
    cur_user = os.environ.get("USERNAME", "").strip()
    if cur_user:
        try:
            subprocess.run(
                ["icacls", str(install_dir), "/grant", f"{cur_user}:(OI)(CI)F"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
                creationflags=CREATE_NO_WINDOW,
            )
        except Exception:
            pass

    total_bytes = 0
    with zipfile.ZipFile(payload, "r") as zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        total = max(1, len(infos))
        for idx, info in enumerate(infos, start=1):
            rel = info.filename.replace("\\", "/").lstrip("/")
            if not rel or ".." in Path(rel).parts:
                continue
            dest = install_dir / rel
            total_bytes += info.file_size
            if _should_preserve_on_upgrade(rel, dest):
                continue
            _extract_entry_resilient(zf, info, dest)
            if on_progress and (idx % 12 == 0 or idx == total):
                pct = 5 + int((idx / total) * 87)
                on_progress(pct, STRINGS[lang]["st_extracting"].format(cur=idx, tot=total))

    rt = install_dir / ".runtime"
    _migrate_legacy_luminaplay(install_dir)
    if rt.exists():
        _set_folder_hidden(rt)
        # Seed Sunshine locale & grant current user Full Control on config/ for local-auth.token
        sun_cfg_dir = rt / "sunshine" / "config"
        sun_cfg_dir.mkdir(parents=True, exist_ok=True)
        cur_user = os.environ.get("USERNAME", "").strip()
        if cur_user:
            try:
                subprocess.run(
                    ["icacls", str(sun_cfg_dir), "/grant", f"{cur_user}:F"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=10,
                    creationflags=CREATE_NO_WINDOW,
                )
            except Exception:
                pass
        sun_conf = sun_cfg_dir / "sunshine.conf"
        if not sun_conf.exists():
            sun_loc = {"zh-CN": "zh", "zh-TW": "zh_TW", "ja": "ja"}.get(lang, "en")
            sun_conf.write_text(f"locale = {sun_loc}\n", encoding="utf-8")

    if on_progress:
        on_progress(95, STRINGS[lang]["st_shortcuts"])
    _create_shortcuts(
        install_dir,
        desktop=desktop_shortcut,
        start_menu=start_menu_shortcut,
        uninstall_label=STRINGS[lang]["uninstall_lnk"],
    )
    _register_uninstaller(install_dir, total_bytes)

    # Clear any stale OTA patches & service_stop.flag after a full installation
    try:
        ota_dir = install_dir / ".ota"
        if ota_dir.exists():
            shutil.rmtree(ota_dir, ignore_errors=True)
    except Exception:
        pass
    try:
        stop_flg = install_dir / ".runtime" / "logs" / "service_stop.flag"
        if stop_flg.exists():
            stop_flg.unlink()
    except Exception:
        pass

    # Preserve SYSTEM boot services (SunshineService + LumiNoxeBootService) across reinstalls
    if _LAST_INSTALL_STATE.get("had_system_service"):
        _restart_system_services()

    if on_progress:
        on_progress(100, STRINGS[lang]["st_done"])


def launch_installed_app(install_dir: Path) -> None:
    exe = install_dir / APP_EXE
    if not exe.exists():
        return
    need_admin = bool(_LAST_INSTALL_STATE.get("prev_elevated") or _LAST_INSTALL_STATE.get("had_system_service"))
    if need_admin and not _is_admin():
        try:
            rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", str(exe), "", str(install_dir), 1)
            if int(rc) > 32:
                return
        except Exception:
            pass
    DETACHED_PROCESS = 0x00000008
    subprocess.Popen(
        [str(exe)],
        cwd=str(install_dir),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=DETACHED_PROCESS,
    )


def run_gui() -> int:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    _enable_high_dpi()
    root = tk.Tk()
    lang_state = {"lang": detect_system_lang()}
    installing = {"active": False, "done": False}

    def T(key: str) -> str:
        return STRINGS[lang_state["lang"]].get(key, STRINGS["en"].get(key, key))

    root.title(T("title"))
    root.geometry("560x390")
    root.minsize(520, 360)
    root.resizable(False, False)

    ico = _resource_path("assets/app.ico")
    if ico.exists():
        try:
            root.iconbitmap(str(ico))
        except Exception:
            pass

    # Center on screen
    root.update_idletasks()
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    root.geometry(f"560x390+{(sw - 560) // 2}+{(sh - 390) // 2}")

    # Header bar with top-right boxed language switcher [简][繁][EN][日]
    header = tk.Frame(root, bg="#0f172a", padx=18, pady=14)
    header.pack(fill="x")

    head_left = tk.Frame(header, bg="#0f172a")
    head_left.pack(side="left", fill="x", expand=True)
    lbl_headline = tk.Label(head_left, text=T("headline"), fg="#f8fafc", bg="#0f172a", font=("Segoe UI", 14, "bold"), anchor="w")
    lbl_headline.pack(fill="x")
    lbl_sub = tk.Label(head_left, text=T("subtitle"), fg="#94a3b8", bg="#0f172a", font=("Segoe UI", 9), anchor="w")
    lbl_sub.pack(fill="x", pady=(3, 0))

    lang_bar = tk.Frame(header, bg="#0f172a")
    lang_bar.pack(side="right", anchor="n")
    lang_btns: dict[str, tk.Label] = {}

    body = ttk.Frame(root, padding=(20, 16, 20, 14))
    body.pack(fill="both", expand=True)

    # Install directory row
    lbl_dir = ttk.Label(body, text=T("dir_label"))
    lbl_dir.pack(anchor="w")
    dir_row = ttk.Frame(body)
    dir_row.pack(fill="x", pady=(4, 12))
    var_dir = tk.StringVar(value=str(_default_install_dir()))
    ent_dir = ttk.Entry(dir_row, textvariable=var_dir)
    ent_dir.pack(side="left", fill="x", expand=True)

    def _browse() -> None:
        chosen = filedialog.askdirectory(initialdir=var_dir.get() or str(_default_install_dir()), parent=root)
        if chosen:
            p = Path(chosen)
            if p.name.lower() != APP_NAME.lower() and not (p / APP_EXE).exists():
                p = p / APP_NAME
            var_dir.set(str(p))

    btn_browse = ttk.Button(dir_row, text=T("browse"), command=_browse, width=10)
    btn_browse.pack(side="left", padx=(8, 0))

    # Options
    var_desktop = tk.BooleanVar(value=True)
    var_startmenu = tk.BooleanVar(value=True)
    var_launch = tk.BooleanVar(value=True)

    chk_desktop = ttk.Checkbutton(body, text=T("opt_desktop"), variable=var_desktop)
    chk_desktop.pack(anchor="w", pady=2)
    chk_startmenu = ttk.Checkbutton(body, text=T("opt_startmenu"), variable=var_startmenu)
    chk_startmenu.pack(anchor="w", pady=2)
    chk_launch = ttk.Checkbutton(body, text=T("opt_launch"), variable=var_launch)
    chk_launch.pack(anchor="w", pady=2)

    lbl_note = tk.Label(body, text=T("upgrade_note"), fg="#64748b", font=("Segoe UI", 8), wraplength=510, justify="left", anchor="w")
    lbl_note.pack(fill="x", pady=(10, 12))

    # Progress bar + status
    var_status = tk.StringVar(value=T("st_ready"))
    lbl_status = ttk.Label(body, textvariable=var_status)
    lbl_status.pack(anchor="w")
    pbar = ttk.Progressbar(body, mode="determinate", maximum=100)
    pbar.pack(fill="x", pady=(4, 14))

    # Bottom action buttons
    foot = ttk.Frame(body)
    foot.pack(fill="x", side="bottom")

    def _on_cancel() -> None:
        if installing["active"]:
            return
        root.destroy()

    def _on_install() -> None:
        if installing["done"]:
            if var_launch.get():
                launch_installed_app(Path(var_dir.get().strip()))
            root.destroy()
            return
        target = var_dir.get().strip()
        if not target:
            messagebox.showwarning(T("title"), T("err_dir"), parent=root)
            return
        installing["active"] = True
        ent_dir.configure(state="disabled")
        btn_browse.configure(state="disabled")
        chk_desktop.configure(state="disabled")
        chk_startmenu.configure(state="disabled")
        btn_install.configure(state="disabled")
        btn_cancel.configure(state="disabled")

        def _prog(pct: int, msg: str) -> None:
            def _u() -> None:
                pbar["value"] = pct
                var_status.set(msg)
            root.after(0, _u)

        def _worker() -> None:
            try:
                perform_install(
                    Path(target),
                    desktop_shortcut=var_desktop.get(),
                    start_menu_shortcut=var_startmenu.get(),
                    lang=lang_state["lang"],
                    on_progress=_prog,
                )

                def _ok() -> None:
                    installing["active"] = False
                    installing["done"] = True
                    btn_install.configure(text=T("btn_finish"), state="normal")
                    btn_cancel.configure(state="normal")
                root.after(0, _ok)
            except Exception as exc:
                err_msg = T("st_failed").format(err=exc)

                def _fail() -> None:
                    installing["active"] = False
                    var_status.set(err_msg)
                    ent_dir.configure(state="normal")
                    btn_browse.configure(state="normal")
                    chk_desktop.configure(state="normal")
                    chk_startmenu.configure(state="normal")
                    btn_install.configure(state="normal")
                    btn_cancel.configure(state="normal")
                    messagebox.showerror(T("title"), err_msg, parent=root)
                root.after(0, _fail)

        threading.Thread(target=_worker, daemon=True).start()

    btn_cancel = ttk.Button(foot, text=T("btn_cancel"), command=_on_cancel, width=12)
    btn_cancel.pack(side="right", padx=(8, 0))
    btn_install = ttk.Button(foot, text=T("btn_install"), command=_on_install, width=14)
    btn_install.pack(side="right")

    def _refresh_lang_ui() -> None:
        root.title(T("title"))
        lbl_headline.configure(text=T("headline"))
        lbl_sub.configure(text=T("subtitle"))
        lbl_dir.configure(text=T("dir_label"))
        btn_browse.configure(text=T("browse"))
        chk_desktop.configure(text=T("opt_desktop"))
        chk_startmenu.configure(text=T("opt_startmenu"))
        chk_launch.configure(text=T("opt_launch"))
        lbl_note.configure(text=T("upgrade_note"))
        btn_cancel.configure(text=T("btn_cancel"))
        btn_install.configure(text=T("btn_finish") if installing["done"] else T("btn_install"))
        if not installing["active"] and not installing["done"]:
            var_status.set(T("st_ready"))
        elif installing["done"]:
            var_status.set(T("st_done"))
        for code, b in lang_btns.items():
            if code == lang_state["lang"]:
                b.configure(bg="#2563eb", fg="#ffffff", highlightbackground="#60a5fa")
            else:
                b.configure(bg="#1e293b", fg="#cbd5e1", highlightbackground="#334155")

    def _switch_lang(code: str) -> None:
        if installing["active"]:
            return
        lang_state["lang"] = code
        _refresh_lang_ui()

    for code in LANG_ORDER:
        lbl = tk.Label(
            lang_bar,
            text=LANG_BADGES[code],
            width=3,
            font=("Segoe UI", 8, "bold"),
            cursor="hand2",
            bd=0,
            highlightthickness=1,
            padx=2,
            pady=2,
        )
        lbl.pack(side="left", padx=2)
        lbl.bind("<Button-1>", lambda _e, c=code: _switch_lang(c))
        lang_btns[code] = lbl

    _refresh_lang_ui()
    root.mainloop()
    return 0


def main() -> int:
    args = sys.argv[1:]
    if "--silent" in args:
        target = _default_install_dir()
        if "--dir" in args:
            i = args.index("--dir")
            if i + 1 < len(args):
                target = Path(args[i + 1])
        no_sc = "--no-shortcuts" in args
        lang = detect_system_lang()
        def _silent_log(pct: int, msg: str) -> None:
            if sys.stdout is not None:
                try:
                    print(f"[{pct:3d}%] {msg}")
                except Exception:
                    pass

        perform_install(
            target,
            desktop_shortcut=not no_sc,
            start_menu_shortcut=not no_sc,
            lang=lang,
            on_progress=_silent_log,
        )
        if "--launch" in args:
            launch_installed_app(target)
        return 0
    return run_gui()


if __name__ == "__main__":
    sys.exit(main())
