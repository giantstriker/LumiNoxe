from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
try:
    import winreg
except ImportError:
    winreg = None  # type: ignore[assignment]
from pathlib import Path

from .config_store import ClientConfig, app_base_dir, config_file_path, load_config
from .i18n import active_lang
from .installer import check_bundled_packages
from .service_manager import (
    CREATE_NO_WINDOW,
    ManagedMoonlightWeb,
    ManagedSunshine,
    get_service_statuses,
    install_system_boot_service,
    is_admin,
    is_system_boot_service_enabled,
    kill_other_client_instances,
    run_elevated_action,
    stop_system_boot_service_runtime,
    uninstall_system_boot_service,
    unregister_autostart,
)

UNINSTALL_REG_SUBKEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\LumiNoxe"

_UNINSTALL_TEXT = {
    "zh-CN": (
        "卸载 LumiNoxe",
        "确定要卸载 LumiNoxe 吗？\n\n将停止本机服务、移除快捷方式与开机自启，并清理安装目录：\n{dir}",
        "LumiNoxe 已卸载完成。",
    ),
    "zh-TW": (
        "解除安裝 LumiNoxe",
        "確定要解除安裝 LumiNoxe 嗎？\n\n將停止本機服務、移除捷徑與開機自啟，並清理安裝目錄：\n{dir}",
        "LumiNoxe 已解除安裝完成。",
    ),
    "en": (
        "Uninstall LumiNoxe",
        "Are you sure you want to uninstall LumiNoxe?\n\nThis will stop local services, remove shortcuts and autostart, and remove:\n{dir}",
        "LumiNoxe has been uninstalled.",
    ),
    "ja": (
        "LumiNoxe のアンインストール",
        "LumiNoxe をアンインストールしますか？\n\nローカルサービスを停止し、ショートカット・自動起動およびインストール先を削除します：\n{dir}",
        "LumiNoxe のアンインストールが完了しました。",
    ),
}


def _enable_high_dpi() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _get_known_folder(csidl: int) -> Path | None:
    buf = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf) == 0 and buf.value:
        return Path(buf.value)
    return None


def _remove_shortcuts() -> None:
    desktop = _get_known_folder(0x0010)  # CSIDL_DESKTOPDIRECTORY
    if desktop:
        for name in ("LumiNoxe.lnk",):
            p = desktop / name
            if p.exists():
                try:
                    p.unlink()
                except Exception:
                    pass

    programs = _get_known_folder(0x0002)  # CSIDL_PROGRAMS
    if programs:
        sm_dir = programs / "LumiNoxe"
        if sm_dir.exists():
            shutil.rmtree(sm_dir, ignore_errors=True)
        sm_lnk = programs / "LumiNoxe.lnk"
        if sm_lnk.exists():
            try:
                sm_lnk.unlink()
            except Exception:
                pass


def _remove_uninstall_registry() -> None:
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG_SUBKEY)
    except FileNotFoundError:
        pass
    except Exception:
        pass


def run_uninstall(silent: bool = False) -> int:
    _enable_high_dpi()
    cfg = load_config()
    lang = active_lang(cfg.language)
    title, confirm_tpl, done_msg = _UNINSTALL_TEXT.get(lang, _UNINSTALL_TEXT["en"])
    base = app_base_dir().resolve()

    if not silent:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        ok = messagebox.askyesno(title, confirm_tpl.format(dir=str(base)), parent=root)
        root.destroy()
        if not ok:
            return 0

    # Stop all managed services (including SYSTEM boot service if installed) & sibling client processes
    noop = lambda _m: None
    try:
        if is_system_boot_service_enabled():
            if is_admin():
                uninstall_system_boot_service(cfg, noop)
            else:
                run_elevated_action("--uninstall-system-service", timeout=45)
    except Exception:
        pass
    try:
        kill_other_client_instances(noop, cfg=cfg)
    except Exception:
        pass
    try:
        ManagedMoonlightWeb().stop(cfg, noop)
    except Exception:
        pass
    try:
        ManagedSunshine().stop(cfg, noop)
    except Exception:
        pass

    unregister_autostart(noop)
    _remove_shortcuts()
    _remove_uninstall_registry()

    if not silent:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showinfo(title, done_msg, parent=root)
        root.destroy()

    # Schedule self-removal AFTER any modal dialog closes so the exe handle releases cleanly
    if getattr(sys, "frozen", False) and (base / "_internal").is_dir() and len(base.parts) >= 3:
        import tempfile

        bat_path = Path(tempfile.gettempdir()) / f"lp_uninstall_{os.getpid()}.bat"
        bat_content = (
            "@echo off\r\n"
            "chcp 65001 >nul\r\n"
            "ping 127.0.0.1 -n 3 >nul\r\n"
            f'rmdir /s /q "{base}"\r\n'
            f'if exist "{base}" (\r\n'
            "  ping 127.0.0.1 -n 4 >nul\r\n"
            f'  rmdir /s /q "{base}"\r\n'
            ")\r\n"
            'del /f /q "%~f0"\r\n'
        )
        DETACHED_PROCESS = 0x00000008
        try:
            bat_path.write_text(bat_content, encoding="utf-8")
            subprocess.Popen(
                ["cmd.exe", "/c", str(bat_path)],
                cwd=os.environ.get("TEMP", str(base.parent)),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW | DETACHED_PROCESS,
            )
        except Exception:
            pass
    return 0


def run_self_test(out_file: str | None = None) -> int:
    lines: list[str] = []

    def emit(s: str) -> None:
        lines.append(s)
        try:
            print(s)
        except UnicodeEncodeError:
            enc = getattr(sys.stdout, "encoding", None) or "ascii"
            print(s.encode(enc, errors="replace").decode(enc, errors="replace"))

    from . import __version__ as _cli_ver
    from . import net_traversal as _nt  # noqa: F401
    from . import ota_updater as _ota
    from . import tunnel as _tun  # noqa: F401

    try:
        import json as _json
        from .direct import auth as _d_auth, gateway as _d_gw, overlay as _d_ov, session as _d_ses, transport as _d_tr  # noqa: F401
        from .config_store import dpapi_protect as _dpapi
        from .installer import resource_path as _res_path
        probe = _d_auth.identity()
        if _dpapi(_dpapi(probe.encode()), True) != probe.encode():
            raise RuntimeError("DPAPI self-test failed")
        bundled = _d_ov.Offer(_res_path("assets/web_overlay"), probe)
        _d_auth.verify(_d_auth.public(probe), *_json.loads(bundled.signed))
        # Verify Max-2-Phones binding + partial/full unbinding logic
        host_sim = {"key": probe, "name": "SelfTestHost"}
        _d_auth.issue(host_sim, "phone", ttl=600)
        p1, p2, p3 = _d_auth.public(_d_auth.identity()), _d_auth.public(_d_auth.identity()), _d_auth.public(_d_auth.identity())
        host_sim["phone"]["phones"] = [
            {"pub": p1, "label": "Phone1", "bound_at": 1, "last_seen": 1},
            {"pub": p2, "label": "Phone2", "bound_at": 2, "last_seen": 2},
        ]
        host_sim["phone"]["pub"] = p1
        try:
            _d_auth.issue(host_sim, "phone", ttl=600, reset=False)
            raise RuntimeError("3rd phone slot should be blocked when 2/2 bound")
        except ValueError:
            pass
        rem_ok, rem_cnt = _d_auth.unbind_phone(host_sim, p1)
        if not rem_ok or rem_cnt != 1 or [p["pub"] for p in _d_auth.get_phones(host_sim)] != [p2]:
            raise RuntimeError("Single phone unbind check failed")
        if float(host_sim["phone"].get("expires") or 0) != 0:
            raise RuntimeError("Partial unbind should expire open enrollment window")
        # Re-issue while 1/2 bound must preserve Phone2's binding
        _d_auth.issue(host_sim, "phone", ttl=600, reset=False)
        if [p["pub"] for p in _d_auth.get_phones(host_sim)] != [p2]:
            raise RuntimeError("Re-issuing ticket with 1/2 bound should preserve remaining phone")
        if _d_auth.unbind_phone(host_sim, None) != (True, 0) or _d_auth.get_phones(host_sim):
            raise RuntimeError("Full phone revoke check failed")
        import tempfile as _tf
        from .installer import _prune_foreign_localhost_hosts
        with _tf.TemporaryDirectory() as _td:
            _df = Path(_td) / "data.json"
            _df.write_text(
                _json.dumps({
                    "hosts": {
                        "h_direct": {"address": "127.0.0.1", "http_port": 48189, "paired": True},
                        "h_hub": {"address": "127.0.0.1", "http_port": 47989, "paired": True},
                        "h_lan": {"address": "192.168.1.50", "http_port": 47989, "paired": True},
                    }
                }),
                encoding="utf-8",
            )
            if not _prune_foreign_localhost_hosts(_df, 48189, lambda _m: None):
                raise RuntimeError("Expected foreign localhost pruning to succeed")
            _pruned = set((_json.loads(_df.read_text(encoding="utf-8")).get("hosts") or {}).keys())
            if _pruned != {"h_direct", "h_lan"}:
                raise RuntimeError(f"Unexpected hosts after prune: {_pruned}")
        emit(f"Direct: DPAPI, Ed25519, max-{_d_auth.MAX_BOUND_PHONES}-phones unbind, mode host isolation, signed overlay r{bundled.revision} OK")
    except Exception as exc:
        emit(f"Direct self-test failed: {exc}")
        if out_file:
            with open(out_file, "w", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
        return 1

    pkgs = check_bundled_packages()
    emit(f"=== LumiNoxeClient v{_cli_ver} (ota_r{_ota.OTA_PATCH_REV}) Self-Test ===")
    emit(f"frozen: {getattr(sys, 'frozen', False)}  admin: {is_admin()}  ota_dir: {os.environ.get('LUMINOXE_OTA_DIR', '') or 'builtin'}")
    emit(f"config_path: {config_file_path()}")
    emit(f"default_install_dir: {ClientConfig().install_dir}")
    all_ok = True
    is_ota_probe = "--ota-probe-dir" in sys.argv
    for name, (ok, path) in pkgs.items():
        mb = (path.stat().st_size / (1024 * 1024)) if ok else 0
        emit(f"  package {name}: {'OK' if ok else 'MISSING'} ({mb:.1f} MB) -> {path.name}")
        if not ok and not is_ota_probe:
            all_ok = False

    import aiohttp  # noqa: F401
    import pystray  # noqa: F401
    from PIL import Image  # noqa: F401
    emit("embedded_deps: aiohttp + pystray + PIL OK (ZERO frpc!)")

    c_weak = ClientConfig(
        server_url="https://play.example.com",
        join_token="demo-token",
        display_name="DemoPC",
        sunshine_user="u",
        sunshine_pass="weakpass",
    )
    weak_rejected = c_weak.validate() is not None
    c = ClientConfig(
        server_url="https://play.example.com",
        join_token="demo-token",
        display_name="DemoPC",
        sunshine_user="u",
        sunshine_pass="DemoPass1",
    )
    err = c.validate()
    emit(f"validation: {'OK' if (err is None and weak_rejected) else (err or 'weak_not_rejected')}")
    emit(f"statuses: {get_service_statuses(c, False, '未启动')}")
    if out_file:
        with open(out_file, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    return 0 if (all_ok and err is None and weak_rejected) else 1


def _run_privileged_service_cli(action: str) -> int:
    import json
    from .config_store import save_config

    res_file: Path | None = None
    if "--result-file" in sys.argv:
        idx = sys.argv.index("--result-file")
        if idx + 1 < len(sys.argv):
            res_file = Path(sys.argv[idx + 1])

    logs: list[str] = []

    def emit(m: str) -> None:
        logs.append(m)

    cfg = load_config()
    ok = False
    try:
        if action == "install":
            ok = install_system_boot_service(cfg, emit)
            if ok:
                cfg.system_boot_service = True
                save_config(cfg)
        elif action == "uninstall":
            ok = uninstall_system_boot_service(cfg, emit)
            if ok:
                cfg.system_boot_service = False
                save_config(cfg)
        elif action == "stop":
            stop_system_boot_service_runtime(cfg, emit)
            ok = True
    except Exception as exc:
        emit(f"[错误] {exc}")
        ok = False

    if res_file is not None:
        try:
            res_file.write_text(json.dumps({"ok": ok, "log": "\n".join(logs)}, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
    return 0 if ok else 1


def main() -> None:
    if "--ota-restarted" in sys.argv:
        import time as _time
        _time.sleep(0.8)

    if "--service" in sys.argv:
        from .service_runner import run_system_service

        sys.exit(run_system_service())

    if "--install-system-service" in sys.argv:
        sys.exit(_run_privileged_service_cli("install"))

    if "--uninstall-system-service" in sys.argv:
        sys.exit(_run_privileged_service_cli("uninstall"))

    if "--stop-system-service" in sys.argv:
        sys.exit(_run_privileged_service_cli("stop"))

    if "--uninstall" in sys.argv:
        sys.exit(run_uninstall(silent=("--silent" in sys.argv)))

    if "--self-test" in sys.argv:
        out = None
        if "--self-test-out" in sys.argv:
            idx = sys.argv.index("--self-test-out")
            if idx + 1 < len(sys.argv):
                out = sys.argv[idx + 1]
        sys.exit(run_self_test(out))

    _enable_high_dpi()
    bg_flag = "--background" in sys.argv
    if "--mode" in sys.argv:
        idx = sys.argv.index("--mode")
        mode = sys.argv[idx + 1].strip().lower() if idx + 1 < len(sys.argv) else "hub"
    elif "--direct" in sys.argv or "--ota-reconnect-host" in sys.argv or "--ota-reconnect-remote" in sys.argv:
        mode = "direct"
    elif "--hub" in sys.argv:
        mode = "hub"
    else:
        mode = "direct" if str(getattr(load_config(), "client_mode", "hub")).lower() == "direct" else "hub"

    while True:
        from .ui import launch_gui
        next_mode = launch_gui(start_in_background=bg_flag, initial_mode=mode)
        bg_flag = False
        if next_mode not in ("hub", "direct"):
            break
        mode = next_mode
