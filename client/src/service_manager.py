from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
try:
    import winreg
except ImportError:
    winreg = None  # type: ignore[assignment]
from pathlib import Path
from typing import Callable, Optional
from xml.sax.saxutils import escape as _xml_escape

from .config_store import ClientConfig, app_base_dir

CREATE_NO_WINDOW = 0x08000000
AUTOSTART_REG_NAME = "LumiNoxeClient"
LEGACY_AUTOSTART_REG_NAMES = ("LuminaPlayClient", "RemotePlayClient")
SUNSHINE_SVC_NAME = "SunshineService"
BOOT_TASK_NAME = "LumiNoxeBootService"

# -------------------- Fast Native Win32 Process API (< 5ms, ZERO powershell.exe!) --------------------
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


if sys.platform == "win32":
    _kernel32 = ctypes.windll.kernel32
    _kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    _kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    _kernel32.Process32FirstW.restype = wintypes.BOOL
    _kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    _kernel32.Process32NextW.restype = wintypes.BOOL
    _kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    _kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    _kernel32.TerminateProcess.restype = wintypes.BOOL
    _kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _kernel32.CloseHandle.restype = wintypes.BOOL
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
else:
    _kernel32 = None


def _iter_processes() -> list[tuple[int, str]]:
    """Return list of (pid, exe_name_lower) in ~1-3ms using native Toolhelp32."""
    if _kernel32 is None:
        return []
    snap = _kernel32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
    if not snap or snap == _INVALID_HANDLE_VALUE:
        return []
    out: list[tuple[int, str]] = []
    try:
        pe = _PROCESSENTRY32W()
        pe.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        if _kernel32.Process32FirstW(snap, ctypes.byref(pe)):
            while True:
                out.append((int(pe.th32ProcessID), pe.szExeFile.lower()))
                if not _kernel32.Process32NextW(snap, ctypes.byref(pe)):
                    break
    finally:
        _kernel32.CloseHandle(snap)
    return out


def _get_process_path(pid: int) -> str:
    if _kernel32 is None:
        return ""
    h = _kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if _kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return buf.value
        return ""
    finally:
        _kernel32.CloseHandle(h)


def _terminate_pid(pid: int) -> bool:
    if _kernel32 is None:
        return False
    h = _kernel32.OpenProcess(_PROCESS_TERMINATE, False, pid)
    if not h:
        return False
    try:
        return bool(_kernel32.TerminateProcess(h, 1))
    finally:
        _kernel32.CloseHandle(h)


def _find_pids_by_path(exe_path: Path, image_name: str) -> list[int]:
    target_name = image_name.lower()
    target_norm = os.path.normcase(os.path.abspath(str(exe_path)))
    pids: list[int] = []
    for pid, name in _iter_processes():
        if name != target_name:
            continue
        p = _get_process_path(pid)
        if p and os.path.normcase(os.path.abspath(p)) == target_norm:
            pids.append(pid)
    return pids


def get_sunshine_ports(cfg: ClientConfig | None = None) -> tuple[int, int]:
    """Return (stream_https_port, web_ui_port) by reading portable sunshine.conf (defaults: 47989, 47990)."""
    base_port = 47989
    candidates: list[Path] = []
    if cfg is not None:
        candidates.append(cfg.sunshine_conf())
    candidates.append(Path(r"C:\Program Files\Sunshine\config\sunshine.conf"))
    try:
        for conf_path in candidates:
            if conf_path.exists():
                for line in conf_path.read_text(encoding="utf-8", errors="replace").splitlines():
                    s = line.strip()
                    if not s or s.startswith("#") or "=" not in s:
                        continue
                    k, v = s.split("=", 1)
                    if k.strip().lower() == "port":
                        p = int(v.strip())
                        if 1024 <= p <= 65530:
                            base_port = p
                            return base_port, base_port + 1
                break
    except Exception:
        pass
    return base_port, base_port + 1


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin(extra_args: str = "") -> bool:
    if getattr(sys, "frozen", False):
        exe = sys.executable
        params = extra_args
    else:
        exe = sys.executable
        script = str(Path(__file__).resolve().parent.parent / "run.py")
        params = f'"{script}" {extra_args}'.strip()
    rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 1)
    return rc > 32


def run_hidden(cmd: list[str], cwd: Optional[str] = None, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=CREATE_NO_WINDOW,
    )


def is_port_open(host: str, port: int, timeout: float = 0.15) -> bool:
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def is_sunshine_port_block_free(base_port: int) -> bool:
    """Return True if all TCP/UDP ports used by a Sunshine instance around base_port are bindable."""
    offsets = (-5, 0, 1, 9, 10, 11, 13, 21)
    for off in offsets:
        port = int(base_port) + off
        if not (1024 <= port <= 65535):
            return False
        if not is_port_bindable(port):
            return False
        u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            u.bind(("0.0.0.0", port))
        except OSError:
            return False
        finally:
            u.close()
    return True


def find_free_sunshine_port_block(preferred: int = 48189) -> int:
    """Find an isolated base port for Direct's Sunshine without touching mainline 47989."""
    for base in range(max(48100, int(preferred)), 49500, 30):
        if is_sunshine_port_block_free(base):
            return base
    return int(preferred)


def is_port_bindable(port: int) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("0.0.0.0", int(port)))
        return True
    except OSError:
        return False
    finally:
        s.close()


def find_free_port(preferred: int) -> int:
    if is_port_bindable(preferred):
        return preferred
    for p in range(max(preferred + 1, 8091), 8200):
        if is_port_bindable(p):
            return p
    return preferred


def process_running(image_name: str) -> bool:
    target = image_name.lower()
    return any(name == target for _, name in _iter_processes())


def kill_process_by_path(exe_path: Path, image_name: str) -> int:
    pids = _find_pids_by_path(exe_path, image_name)
    killed = 0
    for pid in pids:
        if _terminate_pid(pid):
            killed += 1
    return killed


def set_folder_hidden(path: Path) -> None:
    try:
        path.mkdir(parents=True, exist_ok=True)
        ctypes.windll.kernel32.SetFileAttributesW(str(path), 0x02)  # FILE_ATTRIBUTE_HIDDEN
    except Exception:
        pass


def service_state_path(cfg: ClientConfig) -> Path:
    return cfg.logs_dir() / "service_state.json"


def service_reload_flag(cfg: ClientConfig) -> Path:
    return cfg.logs_dir() / "service_reload.flag"


def service_stop_flag(cfg: ClientConfig) -> Path:
    return cfg.logs_dir() / "service_stop.flag"


def _pid_exists(pid: int) -> bool:
    if pid <= 0:
        return False
    return any(p == pid for p, _ in _iter_processes())


def read_system_daemon_state(cfg: ClientConfig) -> Optional[dict]:
    """Return live SYSTEM daemon heartbeat dict if running, else None."""
    sp = service_state_path(cfg)
    if not sp.exists():
        return None
    try:
        data = json.loads(sp.read_text(encoding="utf-8"))
        pid = int(data.get("pid") or 0)
        ts = float(data.get("ts") or 0.0)
        if pid <= 0 or (time.time() - ts) > 30.0:
            return None
        if not _pid_exists(pid):
            return None
        return data
    except Exception:
        return None


def is_system_daemon_alive(cfg: ClientConfig) -> bool:
    return read_system_daemon_state(cfg) is not None


def request_system_daemon_reload(cfg: ClientConfig) -> None:
    try:
        flg = service_reload_flag(cfg)
        flg.parent.mkdir(parents=True, exist_ok=True)
        flg.write_text(str(time.time()), encoding="utf-8")
    except Exception:
        pass


def is_hkcu_autostart_enabled() -> bool:
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_READ,
        ) as key:
            val, _ = winreg.QueryValueEx(key, AUTOSTART_REG_NAME)
            return bool(str(val or "").strip())
    except Exception:
        return False


def is_sunshine_service_installed() -> bool:
    try:
        r = run_hidden(["sc.exe", "qc", SUNSHINE_SVC_NAME], timeout=6)
        return r.returncode == 0
    except Exception:
        return False


def is_sunshine_service_running() -> bool:
    try:
        r = run_hidden(["sc.exe", "query", SUNSHINE_SVC_NAME], timeout=6)
        return r.returncode == 0 and ("RUNNING" in (r.stdout or "").upper())
    except Exception:
        return False


def is_boot_task_installed() -> bool:
    try:
        r = run_hidden(["schtasks.exe", "/Query", "/TN", BOOT_TASK_NAME], timeout=6)
        return r.returncode == 0
    except Exception:
        return False


def is_system_boot_service_enabled() -> bool:
    return is_sunshine_service_installed() and is_boot_task_installed()


def _grant_system_and_user_acl(cfg: ClientConfig) -> None:
    """Ensure both NT AUTHORITY\\SYSTEM and local Users can read/write install_dir, sunshine/config, and logs."""
    try:
        targets = [
            Path(cfg.install_dir),
            cfg.sunshine_dir() / "config",
            cfg.moonlight_dir() / "server",
            cfg.logs_dir(),
        ]
        user = os.environ.get("USERNAME", "").strip()
        for t in targets:
            t.mkdir(parents=True, exist_ok=True)
            run_hidden(["icacls", str(t), "/grant", "*S-1-5-18:(OI)(CI)F"], timeout=10)  # SYSTEM
            run_hidden(["icacls", str(t), "/grant", "*S-1-5-32-545:(OI)(CI)M"], timeout=10)  # BUILTIN\Users
            if user:
                run_hidden(["icacls", str(t), "/grant", f"{user}:(OI)(CI)F"], timeout=10)
    except Exception:
        pass


def _build_boot_task_xml() -> str:
    if getattr(sys, "frozen", False):
        cmd = str(Path(sys.executable).resolve())
        args = "--service"
        workdir = str(Path(sys.executable).resolve().parent)
    else:
        cmd = str(Path(sys.executable).resolve())
        script = str(Path(__file__).resolve().parent.parent / "run.py")
        args = f'"{script}" --service'
        workdir = str(Path(__file__).resolve().parent.parent)

    return (
        '<?xml version="1.0" encoding="UTF-16"?>\r\n'
        '<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">\r\n'
        '  <RegistrationInfo>\r\n'
        '    <Description>LumiNoxe SYSTEM boot service (supports lock-screen / pre-login remote streaming &amp; UAC)</Description>\r\n'
        '  </RegistrationInfo>\r\n'
        '  <Triggers>\r\n'
        '    <BootTrigger>\r\n'
        '      <Enabled>true</Enabled>\r\n'
        '      <Delay>PT3S</Delay>\r\n'
        '    </BootTrigger>\r\n'
        '  </Triggers>\r\n'
        '  <Principals>\r\n'
        '    <Principal id="Author">\r\n'
        '      <UserId>S-1-5-18</UserId>\r\n'
        '      <RunLevel>HighestAvailable</RunLevel>\r\n'
        '    </Principal>\r\n'
        '  </Principals>\r\n'
        '  <Settings>\r\n'
        '    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>\r\n'
        '    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>\r\n'
        '    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>\r\n'
        '    <AllowHardTerminate>true</AllowHardTerminate>\r\n'
        '    <StartWhenAvailable>true</StartWhenAvailable>\r\n'
        '    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>\r\n'
        '    <IdleSettings>\r\n'
        '      <StopOnIdleEnd>false</StopOnIdleEnd>\r\n'
        '      <RestartOnIdle>false</RestartOnIdle>\r\n'
        '    </IdleSettings>\r\n'
        '    <AllowStartOnDemand>true</AllowStartOnDemand>\r\n'
        '    <Enabled>true</Enabled>\r\n'
        '    <Hidden>true</Hidden>\r\n'
        '    <RunOnlyIfIdle>false</RunOnlyIfIdle>\r\n'
        '    <WakeToRun>false</WakeToRun>\r\n'
        '    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>\r\n'
        '    <Priority>5</Priority>\r\n'
        '    <RestartOnFailure>\r\n'
        '      <Interval>PT1M</Interval>\r\n'
        '      <Count>999</Count>\r\n'
        '    </RestartOnFailure>\r\n'
        '  </Settings>\r\n'
        '  <Actions Context="Author">\r\n'
        '    <Exec>\r\n'
        f'      <Command>{_xml_escape(cmd)}</Command>\r\n'
        f'      <Arguments>{_xml_escape(args)}</Arguments>\r\n'
        f'      <WorkingDirectory>{_xml_escape(workdir)}</WorkingDirectory>\r\n'
        '    </Exec>\r\n'
        '  </Actions>\r\n'
        '</Task>\r\n'
    )


def install_system_boot_service(cfg: ClientConfig, log: Callable[[str], None]) -> bool:
    """
    Install & start SYSTEM-level SunshineService + LumiNoxeBootService (requires Admin).
    Allows remote lock-screen / pre-login password input and UAC control after Windows reboot!
    """
    if not is_admin():
        log("[错误] 安装 SYSTEM 级开机服务需要管理员权限。")
        return False

    svc_bin = cfg.sunshine_dir() / "tools" / "sunshinesvc.exe"
    if not svc_bin.exists():
        log(f"[错误] 未找到 Sunshine 服务程序 ({svc_bin})，请先完成一次「一键启动服务」解压组件。")
        return False

    log("=== 正在安装并启动 SYSTEM 级开机服务（支持重启未登录/锁屏输入密码与 UAC 远控）===")
    _grant_system_and_user_acl(cfg)

    # 1. Stop any existing user-mode Sunshine / moonlight-web / old SYSTEM daemon cleanly
    stop_system_boot_service_runtime(cfg, lambda _m: None)
    gui_exe = cfg.sunshine_dir() / "assets" / "gui" / "sunshine-gui.exe"
    if gui_exe.exists():
        kill_process_by_path(gui_exe, "sunshine-gui.exe")
    run_hidden(["taskkill", "/F", "/IM", "sunshinesvc.exe"], timeout=8)
    for pid in _find_pids_by_path(cfg.sunshine_exe(), "sunshine.exe"):
        run_hidden(["taskkill", "/PID", str(pid)], timeout=5)
    time.sleep(0.8)
    kill_process_by_path(cfg.sunshine_exe(), "sunshine.exe")
    kill_process_by_path(cfg.moonlight_dir() / "web-server.exe", "web-server.exe")

    # 2. Register or update SunshineService (NT AUTHORITY\SYSTEM, start=auto)
    run_hidden(["sc.exe", "stop", "sunshinesvc"], timeout=6)
    run_hidden(["sc.exe", "delete", "sunshinesvc"], timeout=6)
    sc_action = "config" if is_sunshine_service_installed() else "create"
    bin_arg = f'"{svc_bin}"'
    r_sc = run_hidden(
        [
            "sc.exe",
            sc_action,
            SUNSHINE_SVC_NAME,
            "binPath=",
            bin_arg,
            "start=",
            "auto",
            "DisplayName=",
            "LumiNoxe Sunshine Service",
        ],
        timeout=15,
    )
    if r_sc.returncode != 0:
        log(f"[错误] 注册 {SUNSHINE_SVC_NAME} 失败: {(r_sc.stdout or r_sc.stderr).strip()}")
        return False
    run_hidden(
        ["sc.exe", "description", SUNSHINE_SVC_NAME, "LumiNoxe Sunshine SYSTEM service (lock-screen & UAC remote support)."],
        timeout=8,
    )
    # Configure automatic service failure recovery
    run_hidden(["sc.exe", "failure", SUNSHINE_SVC_NAME, "reset=", "86400", "actions=", "restart/5000/restart/5000/restart/10000"], timeout=8)

    r_start = run_hidden(["sc.exe", "start", SUNSHINE_SVC_NAME], timeout=15)
    if r_start.returncode != 0 and not is_sunshine_service_running():
        log(f"[警告] 启动 {SUNSHINE_SVC_NAME} 返回 {r_start.returncode}: {(r_start.stdout or r_start.stderr).strip()}")
    else:
        log(f"已注册并启动 {SUNSHINE_SVC_NAME} (SYSTEM, 开机自动运行)。")

    # 3. Register LumiNoxeBootService scheduled task (ONSTART, NT AUTHORITY\SYSTEM, unlimited runtime)
    xml_path = Path(tempfile.gettempdir()) / f"luminoxe_boot_task_{os.getpid()}.xml"
    try:
        xml_path.write_text(_build_boot_task_xml(), encoding="utf-16")
        r_task = run_hidden(["schtasks.exe", "/Create", "/TN", BOOT_TASK_NAME, "/XML", str(xml_path), "/F"], timeout=15)
        if r_task.returncode != 0:
            log(f"[错误] 注册计划任务 {BOOT_TASK_NAME} 失败: {(r_task.stdout or r_task.stderr).strip()}")
            return False
    finally:
        try:
            xml_path.unlink()
        except Exception:
            pass

    r_run = run_hidden(["schtasks.exe", "/Run", "/TN", BOOT_TASK_NAME], timeout=15)
    if r_run.returncode != 0:
        log(f"[警告] 立即触发 {BOOT_TASK_NAME} 返回 {r_run.returncode}: {(r_run.stdout or r_run.stderr).strip()}")
    else:
        log(f"已注册并启动开机后台任务 {BOOT_TASK_NAME} (SYSTEM)。")

    # 4. Wait briefly for SYSTEM daemon heartbeat
    for _ in range(20):
        if is_system_daemon_alive(cfg):
            log("✅ SYSTEM 级开机服务已就绪！重启电脑后无需先登录 Windows，也可在锁屏界面正常输入密码解锁。")
            return True
        time.sleep(0.5)

    log("SYSTEM 级开机服务已注册（后台组件正在初始化，数秒后自动上线）。")
    return True


def stop_system_boot_service_runtime(cfg: ClientConfig, log: Callable[[str], None]) -> None:
    """Stop currently running SYSTEM boot daemon & SunshineService without deleting their registration."""
    try:
        flg = service_stop_flag(cfg)
        flg.parent.mkdir(parents=True, exist_ok=True)
        flg.write_text("stop", encoding="utf-8")
    except Exception:
        pass

    # Give daemon up to 2.5s to stop cleanly
    for _ in range(10):
        if not is_system_daemon_alive(cfg):
            break
        time.sleep(0.25)

    st = read_system_daemon_state(cfg)
    if is_boot_task_installed():
        run_hidden(["schtasks.exe", "/End", "/TN", BOOT_TASK_NAME], timeout=10)
    if st and st.get("pid"):
        _terminate_pid(int(st["pid"]))

    try:
        sp = service_state_path(cfg)
        if sp.exists():
            sp.unlink()
    except Exception:
        pass

    if is_sunshine_service_installed():
        run_hidden(["taskkill", "/F", "/IM", "sunshinesvc.exe"], timeout=8)
        run_hidden(["sc.exe", "stop", SUNSHINE_SVC_NAME], timeout=10)
    log("已停止 SYSTEM 后台服务进程。")


def uninstall_system_boot_service(cfg: ClientConfig, log: Callable[[str], None]) -> bool:
    """Stop and remove LumiNoxeBootService & SunshineService (requires Admin)."""
    if not is_admin():
        log("[错误] 关闭并卸载 SYSTEM 级开机服务需要管理员权限。")
        return False

    log("=== 正在停止并移除 SYSTEM 级开机服务 ===")
    stop_system_boot_service_runtime(cfg, log)

    if is_boot_task_installed():
        run_hidden(["schtasks.exe", "/Delete", "/TN", BOOT_TASK_NAME, "/F"], timeout=10)
        log(f"已移除计划任务 {BOOT_TASK_NAME}。")

    if is_sunshine_service_installed():
        run_hidden(["sc.exe", "delete", SUNSHINE_SVC_NAME], timeout=10)
        log(f"已移除 Windows 服务 {SUNSHINE_SVC_NAME}。")

    # Also stop any remaining SYSTEM-spawned sunshine.exe so user-mode can bind cleanly
    gui_exe = cfg.sunshine_dir() / "assets" / "gui" / "sunshine-gui.exe"
    if gui_exe.exists():
        kill_process_by_path(gui_exe, "sunshine-gui.exe")
    for pid in _find_pids_by_path(cfg.sunshine_exe(), "sunshine.exe"):
        run_hidden(["taskkill", "/PID", str(pid)], timeout=5)
    time.sleep(0.6)
    kill_process_by_path(cfg.sunshine_exe(), "sunshine.exe")
    kill_process_by_path(cfg.moonlight_dir() / "web-server.exe", "web-server.exe")
    log("已关闭 SYSTEM 级开机服务，切回普通用户模式。")
    return True


def run_elevated_action(action_flag: str, timeout: int = 60) -> tuple[bool, str]:
    """
    Run a privileged CLI action (e.g. --install-system-service / --uninstall-system-service)
    via a single UAC prompt without closing the main GUI window.
    Returns (success, log_text).
    """
    res_file = Path(tempfile.gettempdir()) / f"luminoxe_uac_{os.getpid()}_{int(time.time() * 1000)}.json"
    try:
        if getattr(sys, "frozen", False):
            exe = sys.executable
            params = f'{action_flag} --result-file "{res_file}"'
        else:
            exe = sys.executable
            script = str(Path(__file__).resolve().parent.parent / "run.py")
            params = f'"{script}" {action_flag} --result-file "{res_file}"'

        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 0)
        if rc <= 32:
            return False, "UAC_CANCELED"

        deadline = time.time() + timeout
        while time.time() < deadline:
            if res_file.exists():
                time.sleep(0.1)
                try:
                    data = json.loads(res_file.read_text(encoding="utf-8"))
                    return bool(data.get("ok")), str(data.get("log") or "")
                except Exception:
                    pass
            time.sleep(0.25)
        return False, "TIMEOUT"
    finally:
        try:
            if res_file.exists():
                res_file.unlink()
        except Exception:
            pass


def get_service_statuses(cfg: ClientConfig, tunnel_connected: bool, tunnel_detail: str) -> dict:
    stream_port, web_ui_port = get_sunshine_ports(cfg)
    sun_installed = cfg.sunshine_exe().exists()
    procs = {name for _, name in _iter_processes()}
    sunshine_proc = ("sunshine.exe" in procs) or ("sunshinesvc.exe" in procs)
    sunshine_port = is_port_open("127.0.0.1", stream_port) or is_port_open("127.0.0.1", web_ui_port)
    web_port = is_port_open("127.0.0.1", cfg.web_port)
    daemon_st = read_system_daemon_state(cfg)
    sun_svc_installed = is_sunshine_service_installed()
    sys_boot_enabled = sun_svc_installed and is_boot_task_installed()

    eff_tun_ok = tunnel_connected
    eff_tun_det = tunnel_detail
    if daemon_st and not tunnel_connected:
        eff_tun_ok = bool(daemon_st.get("tunnel_ok"))
        eff_tun_det = str(daemon_st.get("tunnel_detail") or ("在线 [SYSTEM]" if eff_tun_ok else "连接中 [SYSTEM]"))

    sun_tag = " [SYSTEM]" if sun_svc_installed else ""
    web_tag = " [SYSTEM]" if daemon_st else ""
    return {
        "sunshine_installed": sun_installed,
        "sunshine_running": sunshine_proc and sunshine_port,
        "sunshine_stream_port": stream_port,
        "sunshine_web_port": web_ui_port,
        "sunshine_service_mode": sun_svc_installed,
        "system_boot_enabled": sys_boot_enabled,
        "system_daemon_alive": bool(daemon_st),
        "sunshine_detail": (
            f"运行中{sun_tag} (Web :{web_ui_port} / 串流 :{stream_port})"
            if (sunshine_proc and sunshine_port)
            else (
                f"启动中...{sun_tag} (Web :{web_ui_port})"
                if sunshine_proc
                else (
                    f"已就绪，未运行 (Web :{web_ui_port})"
                    if sun_installed
                    else f"未解压 (默认 Web :{web_ui_port})"
                )
            )
        ),
        "web_running": web_port,
        "web_detail": f"运行中{web_tag} (:{cfg.web_port})" if web_port else f"未运行 (:{cfg.web_port})",
        "tunnel_running": eff_tun_ok,
        "tunnel_detail": eff_tun_det,
    }


def register_autostart(log: Callable[[str], None]) -> bool:
    """Register LumiNoxeClient.exe --background in HKCU Run (works cleanly without Admin!)."""
    if getattr(sys, "frozen", False):
        cmd = f'"{sys.executable}" --background'
    else:
        script = str(Path(__file__).resolve().parent.parent / "run.py")
        cmd = f'"{sys.executable}" "{script}" --background'
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            winreg.SetValueEx(key, AUTOSTART_REG_NAME, 0, winreg.REG_SZ, cmd)
            for legacy_name in LEGACY_AUTOSTART_REG_NAMES:
                try:
                    winreg.DeleteValue(key, legacy_name)
                except FileNotFoundError:
                    pass
        log("已注册开机自启（登录后自动最小化到系统托盘并连接内置隧道）。")
        return True
    except Exception as exc:
        log(f"[警告] 注册开机自启失败: {exc}")
        return False


def unregister_autostart(log: Callable[[str], None]) -> None:
    removed = False
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            for name in (AUTOSTART_REG_NAME, *LEGACY_AUTOSTART_REG_NAMES):
                try:
                    winreg.DeleteValue(key, name)
                    removed = True
                except FileNotFoundError:
                    pass
        log("已移除开机自启项。" if removed else "未发现已注册的开机自启项。")
    except Exception as exc:
        log(f"[警告] 移除开机自启失败: {exc}")


def _ensure_sunshine_config_acl(cfg_dir: Path) -> None:
    """
    Grant current user Full Control (includes FILE_DELETE_CHILD) on sunshine/config
    so foundation-sunshine can atomically publish local-auth.token & web-ui-sessions.json
    without running as SYSTEM or requiring Administrator privileges.
    If an existing config/ dir was created by an elevated admin session and cannot be ACL-updated
    as a normal user, automatically recreate a user-owned config/ preserving all real settings.
    """
    try:
        sun_dir = cfg_dir.parent
        cfg_dir.mkdir(parents=True, exist_ok=True)
        user = os.environ.get("USERNAME", "").strip()
        if user:
            inst_root = cfg_dir.parent.parent.parent
            if inst_root.exists():
                run_hidden(["icacls", str(inst_root), "/grant", f"{user}:(OI)(CI)F"], timeout=10)
            run_hidden(["icacls", str(sun_dir), "/grant", f"{user}:(OI)(CI)F"], timeout=10)
            r_cfg = run_hidden(["icacls", str(cfg_dir), "/grant", f"{user}:(OI)(CI)F"], timeout=10)
            if r_cfg.returncode != 0 and cfg_dir.exists():
                # Self-heal admin-owned config/ folder without requiring UAC elevation
                bak = sun_dir / f"config._old_{int(time.time())}"
                try:
                    cfg_dir.rename(bak)
                    cfg_dir.mkdir(parents=True, exist_ok=True)
                    run_hidden(["icacls", str(cfg_dir), "/grant", f"{user}:(OI)(CI)F"], timeout=10)
                    for item in bak.iterdir():
                        if ".tmp-" in item.name:
                            continue
                        dst = cfg_dir / item.name
                        try:
                            if item.is_dir():
                                shutil.copytree(item, dst, dirs_exist_ok=True)
                            else:
                                shutil.copy2(item, dst)
                        except Exception:
                            pass
                    shutil.rmtree(bak, ignore_errors=True)
                except Exception:
                    if not cfg_dir.exists() and bak.exists():
                        try:
                            bak.rename(cfg_dir)
                        except Exception:
                            pass
        # Clean up any previously orphaned .tmp-* files from before ACL was fixed
        for pattern in ("local-auth.token.tmp-*", "web-ui-sessions.json.tmp-*"):
            for stale in cfg_dir.glob(pattern):
                try:
                    stale.unlink()
                except Exception:
                    pass
    except Exception:
        pass


class ManagedSunshine:
    """Runs portable sunshine.exe directly inside <install_dir>\\.runtime\\sunshine (zero Admin / zero PowerShell!)."""

    def __init__(self, direct: bool = False) -> None:
        self.direct = bool(direct)
        self._proc: Optional[subprocess.Popen] = None

    def stop(self, cfg: ClientConfig, log: Callable[[str], None]) -> None:
        if not self.direct and is_sunshine_service_installed():
            if is_admin():
                run_hidden(["taskkill", "/F", "/IM", "sunshinesvc.exe"], timeout=8)
                run_hidden(["sc.exe", "stop", SUNSHINE_SVC_NAME], timeout=10)
                time.sleep(0.4)
                log(f"已停止 {SUNSHINE_SVC_NAME} (SYSTEM)。")
            else:
                log(f"[提示] 当前 Sunshine 由 {SUNSHINE_SVC_NAME} (SYSTEM) 托管运行，停止它需要管理员权限或先取消勾选 SYSTEM 开机服务。")
            return

        stopped_any = False
        # Stop companion sunshine-gui.exe FIRST so it never pops up a shutdown credential dialog
        gui_exe = cfg.sunshine_dir() / "assets" / "gui" / "sunshine-gui.exe"
        if gui_exe.exists() and kill_process_by_path(gui_exe, "sunshine-gui.exe") > 0:
            stopped_any = True

        # Graceful stop first so Sunshine cleanly releases NVENC/DXGI without wedging the GPU driver
        if self._proc is not None and self._proc.poll() is None:
            stopped_any = True
            try:
                run_hidden(["taskkill", "/PID", str(self._proc.pid)], timeout=6)
                self._proc.wait(timeout=4)
            except Exception:
                try:
                    self._proc.terminate()
                    self._proc.wait(timeout=2)
                except Exception:
                    try:
                        self._proc.kill()
                    except Exception:
                        pass
            self._proc = None

        pids = _find_pids_by_path(cfg.sunshine_exe(), "sunshine.exe")
        if pids:
            stopped_any = True
            for pid in pids:
                run_hidden(["taskkill", "/PID", str(pid)], timeout=5)
            # Wait up to 3s for graceful exit before force-terminating
            for _ in range(15):
                if not _find_pids_by_path(cfg.sunshine_exe(), "sunshine.exe"):
                    break
                time.sleep(0.2)
            kill_process_by_path(cfg.sunshine_exe(), "sunshine.exe")

        if gui_exe.exists():
            kill_process_by_path(gui_exe, "sunshine-gui.exe")

        if stopped_any:
            time.sleep(0.3)
            log("便携版 Sunshine 已停止。")

    def start(self, cfg: ClientConfig, log: Callable[[str], None]) -> bool:
        exe = cfg.sunshine_exe()
        sun_dir = cfg.sunshine_dir()
        if not exe.exists():
            log(f"[错误] 未找到便携版 Sunshine ({exe})，请先点击“一键启动服务”自动解压。")
            return False

        stream_port, web_ui_port = get_sunshine_ports(cfg)
        if is_port_open("127.0.0.1", web_ui_port) or is_port_open("127.0.0.1", stream_port):
            log(f"检测到 Sunshine 已在运行 (Web :{web_ui_port} / 串流 :{stream_port})。")
            return True

        # If SYSTEM SunshineService is installed, start it via SCM instead of spawning a user-mode duplicate
        if not self.direct and is_sunshine_service_installed():
            if is_admin():
                log(f"正在通过 Windows 服务启动 {SUNSHINE_SVC_NAME} (SYSTEM)...")
                run_hidden(["sc.exe", "start", SUNSHINE_SVC_NAME], timeout=15)
            else:
                log(f"[提示] 正在等待 {SUNSHINE_SVC_NAME} (SYSTEM) 就绪...")
            for _ in range(40):
                if is_port_open("127.0.0.1", web_ui_port) and is_port_open("127.0.0.1", stream_port):
                    log(f"{SUNSHINE_SVC_NAME} (SYSTEM) 已就绪 (Web :{web_ui_port} / 串流 :{stream_port})。")
                    return True
                time.sleep(0.5)
            if is_port_open("127.0.0.1", web_ui_port) or is_port_open("127.0.0.1", stream_port):
                return True
            log(f"[警告] 等待 {SUNSHINE_SVC_NAME} 端口超时，请确认服务状态或以管理员重启。")
            return False

        # Guard against an existing wedged sunshine.exe (in direct mode, check ONLY Direct's own exe path)
        existing_direct = _find_pids_by_path(exe, "sunshine.exe") if self.direct else []
        if (existing_direct if self.direct else process_running("sunshine.exe")):
            log("检测到残留的未就绪 sunshine.exe 进程，尝试清理...")
            self.stop(cfg, lambda _m: None)
            still_running = bool(_find_pids_by_path(exe, "sunshine.exe")) if self.direct else process_running("sunshine.exe")
            if still_running and not is_port_open("127.0.0.1", web_ui_port):
                log(
                    "[警告] 系统中存在无法结束的僵尸 sunshine.exe（通常由显卡驱动 NVENC 线程挂起引起）。"
                    "请按快捷键 Win + Ctrl + Shift + B 重置显卡驱动（或重启电脑）后再点启动 Sunshine。"
                )
                return False

        (sun_dir / "config").mkdir(parents=True, exist_ok=True)
        _ensure_sunshine_config_acl(sun_dir / "config")
        log(f"正在启动同目录便携版 Sunshine ({exe})...")

        self._proc = subprocess.Popen(
            [str(exe)],
            cwd=str(sun_dir),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW,
        )

        # First-time NVENC/AMF/QSV encoder probing can take 15-35s on Windows
        for _ in range(80):
            if self._proc.poll() is not None:
                log(f"[错误] Sunshine 启动后意外退出 (code={self._proc.returncode})，请查看“Sunshine 日志”。")
                return False
            if is_port_open("127.0.0.1", web_ui_port) and is_port_open("127.0.0.1", stream_port):
                log(f"便携版 Sunshine 已就绪 (Web 管理 :{web_ui_port} / 串流 :{stream_port})。")
                return True
            time.sleep(0.5)

        if is_port_open("127.0.0.1", web_ui_port) or is_port_open("127.0.0.1", stream_port):
            log(f"便携版 Sunshine 已就绪 (Web 管理 :{web_ui_port} / 串流 :{stream_port})。")
            return True
        log(
            f"[警告] 等待 Sunshine 端口 :{web_ui_port}/:{stream_port} 超时（可能是显卡编码器初始化阻塞）。"
            "如持续无法就绪，请按 Win + Ctrl + Shift + B 重置显卡驱动或重启电脑。"
        )
        return False

    def restart(self, cfg: ClientConfig, log: Callable[[str], None]) -> bool:
        self.stop(cfg, log)
        time.sleep(0.5)
        return self.start(cfg, log)


class ManagedMoonlightWeb:
    """Keeps web-server.exe owned directly by LumiNoxeClient.exe (zero PowerShell overhead!)."""

    def __init__(self) -> None:
        self._proc: Optional[subprocess.Popen] = None

    def stop(self, cfg: ClientConfig, log: Callable[[str], None]) -> None:
        stopped_any = False
        if self._proc is not None:
            if self._proc.poll() is None:
                stopped_any = True
                try:
                    self._proc.terminate()
                    self._proc.wait(timeout=3)
                except Exception:
                    try:
                        self._proc.kill()
                    except Exception:
                        pass
            self._proc = None
        if kill_process_by_path(cfg.moonlight_dir() / "web-server.exe", "web-server.exe") > 0:
            stopped_any = True
        if stopped_any:
            time.sleep(0.25)
            log("moonlight-web 已停止。")

    def start(self, cfg: ClientConfig, log: Callable[[str], None]) -> bool:
        exe = cfg.moonlight_dir() / "web-server.exe"
        if not exe.exists():
            log(f"[错误] 未找到 {exe}，请先点击“一键启动服务”。")
            return False

        if is_admin() and not getattr(self, "direct", False):
            ensure_web_firewall_rule(cfg, log, prompt_uac=False)
        # Auto-upgrade legacy 127.0.0.1 bind_address to 0.0.0.0 so LAN direct streaming works
        cfg_file = cfg.moonlight_dir() / "server" / "config.json"
        if cfg_file.exists() and not getattr(self, "direct", False):
            try:
                j = json.loads(cfg_file.read_text(encoding="utf-8-sig"))
                ws = j.get("web_server")
                if isinstance(ws, dict) and str(ws.get("bind_address", "")).startswith("127.0.0.1:"):
                    ws["bind_address"] = f"0.0.0.0:{int(cfg.web_port)}"
                    cfg_file.write_text(json.dumps(j, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception:
                pass
        self.stop(cfg, lambda _m: None)
        env = os.environ.copy()
        if cfg.disable_system_proxy:
            env["NO_PROXY"] = "*"
            env["no_proxy"] = "*"
            for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
                env.pop(k, None)

        cfg.logs_dir().mkdir(parents=True, exist_ok=True)
        with open(cfg.logs_dir() / "web-server.log", "a", encoding="utf-8", errors="replace") as log_f:
            self._proc = subprocess.Popen(
                [str(exe)],
                cwd=str(exe.parent),
                env=env,
                stdout=log_f,
                stderr=subprocess.STDOUT,
                creationflags=CREATE_NO_WINDOW,
            )

        for _ in range(30):
            if self._proc.poll() is not None:
                log(f"[错误] moonlight-web 启动后立即退出 (code={self._proc.returncode})，请查看 moonlight-web 日志。")
                return False
            if is_port_open("127.0.0.1", cfg.web_port):
                log(f"moonlight-web 已由本客户端托管启动 (:{cfg.web_port})。")
                return True
            time.sleep(0.2)
        log(f"[警告] moonlight-web 端口 {cfg.web_port} 等待超时。")
        return False


FW_RULE_WEB_NAME = "LumiNoxe Moonlight Web"


def is_web_firewall_rule_ok(cfg: ClientConfig) -> bool:
    """Return True if Windows Firewall already has an enabled inbound Allow rule for the current web-server.exe."""
    exe = cfg.moonlight_dir() / "web-server.exe"
    if not exe.exists():
        return True
    try:
        target = os.path.normcase(str(exe.resolve()))
    except Exception:
        target = os.path.normcase(str(exe))
    cp = run_hidden(
        ["netsh", "advfirewall", "firewall", "show", "rule", f"name={FW_RULE_WEB_NAME}", "verbose"],
        timeout=6,
    )
    out = (cp.stdout or "") + "\n" + (cp.stderr or "")
    if cp.returncode != 0 or not out.strip():
        return False
    low = out.lower()
    if target not in low:
        return False
    if "block" in low or "阻止" in low:
        return False
    has_allow = ("allow" in low) or ("允许" in low)
    has_enabled = ("yes" in low) or ("是" in low)
    if not (has_allow and has_enabled):
        return False

    # Also allow LAN Local Sunshine Bridge port (web_port + 1) on Private/Domain/Public
    lan_port = str(int(cfg.web_port) + 1)
    cp2 = run_hidden(
        ["netsh", "advfirewall", "firewall", "show", "rule", "name=LumiNoxe Local API", "verbose"],
        timeout=6,
    )
    out2 = (cp2.stdout or "") + "\n" + (cp2.stderr or "")
    if cp2.returncode != 0 or not out2.strip():
        return False
    low2 = out2.lower()
    if lan_port not in low2 or "block" in low2 or "阻止" in low2:
        return False
    if not ((("allow" in low2) or ("允许" in low2)) and (("yes" in low2) or ("是" in low2))):
        return False

    # Also verify inbound UDP allow rule for LumiNoxeClient.exe / Python (IPv6 UDP Bridge)
    try:
        self_exe = os.path.normcase(str(Path(sys.executable).resolve()))
    except Exception:
        self_exe = os.path.normcase(str(sys.executable))
    cp3 = run_hidden(
        ["netsh", "advfirewall", "firewall", "show", "rule", "name=LumiNoxe IPv6 UDP Bridge", "verbose"],
        timeout=6,
    )
    out3 = (cp3.stdout or "") + "\n" + (cp3.stderr or "")
    if cp3.returncode != 0 or not out3.strip():
        return False
    low3 = out3.lower()
    if self_exe not in low3 or "block" in low3 or "阻止" in low3:
        return False
    return (("allow" in low3) or ("允许" in low3)) and (("yes" in low3) or ("是" in low3))


def ensure_web_firewall_rule(
    cfg: ClientConfig,
    log: Callable[[str], None],
    prompt_uac: bool = False,
) -> bool:
    """Ensure Windows Firewall allows inbound UDP/TCP for current web-server.exe so LAN & WAN P2P work."""
    exe = cfg.moonlight_dir() / "web-server.exe"
    if not exe.exists():
        return False
    if is_web_firewall_rule_ok(cfg):
        return True
    try:
        exe_str = str(exe.resolve())
    except Exception:
        exe_str = str(exe)

    if is_admin():
        run_hidden(
            ["netsh", "advfirewall", "firewall", "delete", "rule", f"name={FW_RULE_WEB_NAME}"],
            timeout=6,
        )
        cp = run_hidden(
            [
                "netsh", "advfirewall", "firewall", "add", "rule",
                f"name={FW_RULE_WEB_NAME}",
                "dir=in",
                "action=allow",
                f"program={exe_str}",
                "enable=yes",
                "profile=any",
            ],
            timeout=8,
        )
        # Also allow LAN Local Sunshine Bridge port (web_port + 1) on Private/Domain/Public
        lan_api_port = int(cfg.web_port) + 1
        run_hidden(["netsh", "advfirewall", "firewall", "delete", "rule", "name=LumiNoxe Local API"], timeout=6)
        run_hidden(
            [
                "netsh", "advfirewall", "firewall", "add", "rule",
                "name=LumiNoxe Local API",
                "dir=in",
                "action=allow",
                "protocol=TCP",
                f"localport={lan_api_port}",
                "enable=yes",
                "profile=any",
            ],
            timeout=8,
        )
        # Allow inbound UDP for LumiNoxeClient.exe / Python (IPv6 <-> IPv4 UDP P2P Bridge)
        try:
            self_exe_str = str(Path(sys.executable).resolve())
        except Exception:
            self_exe_str = str(sys.executable)
        run_hidden(["netsh", "advfirewall", "firewall", "delete", "rule", "name=LumiNoxe IPv6 UDP Bridge"], timeout=6)
        run_hidden(
            [
                "netsh", "advfirewall", "firewall", "add", "rule",
                "name=LumiNoxe IPv6 UDP Bridge",
                "dir=in",
                "action=allow",
                "protocol=UDP",
                f"program={self_exe_str}",
                "enable=yes",
                "profile=any",
            ],
            timeout=8,
        )
        if cp.returncode == 0 or is_web_firewall_rule_ok(cfg):
            log("已自动添加 Windows 防火墙入站放行规则 (web-server.exe + 局域网联动桥 + IPv6 UDP 直连桥)，支持局域网与 P2P 直连。")
            return True
        err_out = ((cp.stdout or "") + " " + (cp.stderr or "")).strip()
        log(f"[警告] 添加 Windows 防火墙规则失败 (rc={cp.returncode}): {err_out[:120]}")
        return False

    if not prompt_uac:
        return False

    log("检测到 Windows 防火墙尚未放行 web-server.exe，正在请求管理员权限添加放行规则（用于局域网/P2P 直连）...")
    lan_api_port = int(cfg.web_port) + 1
    try:
        self_exe_str = str(Path(sys.executable).resolve())
    except Exception:
        self_exe_str = str(sys.executable)
    cmd_args = (
        f'/c netsh advfirewall firewall delete rule name="{FW_RULE_WEB_NAME}" >nul 2>&1 & '
        f'netsh advfirewall firewall add rule name="{FW_RULE_WEB_NAME}" '
        f'dir=in action=allow program="{exe_str}" enable=yes profile=any & '
        f'netsh advfirewall firewall delete rule name="LumiNoxe Local API" >nul 2>&1 & '
        f'netsh advfirewall firewall add rule name="LumiNoxe Local API" '
        f'dir=in action=allow protocol=TCP localport={lan_api_port} enable=yes profile=any & '
        f'netsh advfirewall firewall delete rule name="LumiNoxe IPv6 UDP Bridge" >nul 2>&1 & '
        f'netsh advfirewall firewall add rule name="LumiNoxe IPv6 UDP Bridge" '
        f'dir=in action=allow protocol=UDP program="{self_exe_str}" enable=yes profile=any'
    )
    try:
        ret = ctypes.windll.shell32.ShellExecuteW(None, "runas", "cmd.exe", cmd_args, None, 0)
        if int(ret) > 32:
            for _ in range(12):
                time.sleep(0.25)
                if is_web_firewall_rule_ok(cfg):
                    log("已添加 Windows 防火墙入站放行规则 (web-server.exe)，局域网与 P2P 直连已就绪。")
                    return True
    except Exception as exc:
        log(f"[警告] 请求防火墙放行权限失败: {exc}")
    log("[提示] 未添加 Windows 防火墙放行规则（若取消了授权，局域网与 P2P 串流可能退回 TURN 中转）。")
    return False


def kill_other_client_instances(log: Callable[[str], None], cfg: ClientConfig | None = None) -> int:
    """Terminate duplicate GUI LumiNoxeClient.exe / legacy client instances in this install dir (never kills SYSTEM --service daemon!)."""
    keep = {os.getpid()}
    try:
        ppid = os.getppid()
        if ppid and ppid > 0:
            keep.add(ppid)
    except Exception:
        pass
    if cfg is not None:
        st = read_system_daemon_state(cfg)
        if st and st.get("pid"):
            try:
                keep.add(int(st["pid"]))
            except Exception:
                pass
    my_base = os.path.normcase(str(app_base_dir().resolve()))
    killed = 0
    for pid, name in _iter_processes():
        if name in ("luminoxeclient.exe", "luminaplayclient.exe", "remoteplayclient.exe") and pid not in keep:
            p = _query_process_path(pid)
            if p:
                norm_p = os.path.normcase(os.path.abspath(p))
                # Only kill instances from the same install directory or legacy client names
                if name == "luminoxeclient.exe" and not norm_p.startswith(my_base):
                    continue
            if _terminate_pid(pid):
                killed += 1
    if killed > 0:
        log(f"[启动清理] 已结束 {killed} 个重复的旧客户端进程。")
    return killed


def cleanup_client_caches(
    cfg: ClientConfig,
    log: Callable[[str], None],
    max_log_bytes: int = 5 * 1024 * 1024,
    keep_tail_bytes: int = 200 * 1024,
    keep_backups: int = 3,
) -> dict[str, int]:
    """Self-clean oversized logs, old data.json backups, .tmp leftovers, and stale PyInstaller _MEI temp folders."""
    trimmed_logs = 0
    removed_baks = 0
    removed_tmp = 0
    removed_mei = 0

    for lp in (
        cfg.logs_dir() / "web-server.log",
        cfg.logs_dir() / "sunshine-stdout.log",
        cfg.sunshine_dir() / "config" / "sunshine.log",
    ):
        try:
            if lp.exists() and lp.stat().st_size > max_log_bytes:
                raw = lp.read_bytes()[-keep_tail_bytes:]
                lp.write_bytes(raw)
                trimmed_logs += 1
        except Exception:
            pass

    srv_dir = cfg.moonlight_dir() / "server"
    if srv_dir.exists():
        try:
            baks = sorted(srv_dir.glob("data.json.bak.*"), key=lambda p: p.stat().st_mtime, reverse=True)
            for old in baks[keep_backups:]:
                try:
                    old.unlink()
                    removed_baks += 1
                except Exception:
                    pass
        except Exception:
            pass

    rt = cfg.runtime_dir()
    if rt.exists():
        for tmp_f in rt.rglob("*.tmp"):
            try:
                tmp_f.unlink()
                removed_tmp += 1
            except Exception:
                pass

    cur_mei = Path(getattr(sys, "_MEIPASS", "")).resolve() if getattr(sys, "_MEIPASS", "") else None
    tmp_root = Path(tempfile.gettempdir())
    now = time.time()
    try:
        for d in tmp_root.glob("_MEI*"):
            if not d.is_dir():
                continue
            if cur_mei and d.resolve() == cur_mei:
                continue
            try:
                if now - d.stat().st_mtime > 3600:
                    shutil.rmtree(d, ignore_errors=False)
                    removed_mei += 1
            except Exception:
                pass
    except Exception:
        pass

    if trimmed_logs or removed_baks or removed_tmp or removed_mei:
        log(
            f"[缓存自清理] 裁剪大日志={trimmed_logs}, 清理旧备份={removed_baks}, "
            f"临时文件={removed_tmp}, 旧_MEI缓存={removed_mei}"
        )
    return {
        "trimmed_logs": trimmed_logs,
        "removed_baks": removed_baks,
        "removed_tmp": removed_tmp,
        "removed_mei": removed_mei,
    }


def read_log_tail(path: Path, max_lines: int = 120) -> str:
    if not path.exists():
        return f"（暂无日志文件: {path}）"
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[-max_lines:])
    except Exception as exc:
        return f"读取日志失败: {exc}"
