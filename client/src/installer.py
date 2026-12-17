from __future__ import annotations

import json
import os
import secrets
import shutil
import sys
import threading
import time
import urllib3
import zipfile
from pathlib import Path
from typing import Callable

import requests
from requests.auth import HTTPBasicAuth

from .config_store import ClientConfig, app_base_dir, save_config
from .hub_api import register_with_hub, sync_password_to_hub
from .i18n import detect_sunshine_locale
from .service_manager import (
    ManagedMoonlightWeb,
    ManagedSunshine,
    _find_pids_by_path,
    find_free_port,
    find_free_sunshine_port_block,
    get_sunshine_ports,
    install_system_boot_service,
    is_admin,
    is_port_open,
    is_sunshine_port_block_free,
    is_system_boot_service_enabled,
    is_system_daemon_alive,
    register_autostart,
    request_system_daemon_reload,
    run_hidden,
    set_folder_hidden,
    unregister_autostart,
)

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

PKG_SUNSHINE = "Sunshine-Windows-AMD64-portable.zip"
PKG_SUNSHINE_DIRECT = "Sunshine-Foundation-Direct-x64.zip"
PKG_MOONLIGHT = "moonlight-web-v3.0.2-windows.zip"
PKG_MOONLIGHT_CANDIDATES: tuple[str, ...] = (
    "moonlight-web-local-windows.zip",
    "moonlight-web-x86_64-pc-windows-gnu.zip",
    PKG_MOONLIGHT,
)


def find_moonlight_package(packages_dir: Path | None = None) -> tuple[str, Path]:
    base = packages_dir or resource_path("packages")
    for name in PKG_MOONLIGHT_CANDIDATES:
        cand = base / name
        if cand.is_file():
            return name, cand
    return PKG_MOONLIGHT, base / PKG_MOONLIGHT


def extract_sunshine_archive(zpath: Path, sun_dir: Path) -> None:
    """Extract a portable Sunshine zip into sun_dir, stripping a single top-level Sunshine/ folder if present."""
    sun_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zpath, "r") as zf:
        infos = zf.infolist()
        top_names = {info.filename.split("/", 1)[0] for info in infos if info.filename and not info.filename.startswith("__MACOSX")}
        strip_prefix = ""
        if len(top_names) == 1:
            sole = next(iter(top_names))
            if any(info.filename == f"{sole}/sunshine.exe" for info in infos):
                strip_prefix = f"{sole}/"
        if not strip_prefix:
            zf.extractall(sun_dir)
            return
        root_resolved = sun_dir.resolve()
        for info in infos:
            rel = info.filename
            if not rel or rel.startswith("__MACOSX"):
                continue
            if rel.startswith(strip_prefix):
                rel = rel[len(strip_prefix):]
            if not rel:
                continue
            dst = (sun_dir / rel).resolve()
            if dst != root_resolved and root_resolved not in dst.parents:
                raise ValueError(f"Unsafe zip entry path: {info.filename}")
            if info.is_dir():
                dst.mkdir(parents=True, exist_ok=True)
            else:
                dst.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, open(dst, "wb") as out:
                    shutil.copyfileobj(src, out)


def resource_path(relative: str) -> Path:
    ota_dir = os.environ.get("LUMINOXE_OTA_DIR", "").strip()
    if ota_dir:
        cand = Path(ota_dir) / relative
        if cand.exists():
            return cand
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / relative
    return Path(__file__).resolve().parent.parent / relative


def check_bundled_packages(direct: bool = False) -> dict[str, tuple[bool, Path]]:
    base = app_base_dir()
    sun_pkg = PKG_SUNSHINE_DIRECT if direct else PKG_SUNSHINE
    mw_name, mw_zip = find_moonlight_package()
    runtime_checks = {
        sun_pkg: base / ".runtime" / "sunshine" / "sunshine.exe",
        mw_name: base / ".runtime" / "moonlight-web" / "package" / "web-server.exe",
    }
    res: dict[str, tuple[bool, Path]] = {}
    for name in (sun_pkg, mw_name):
        rt_exe = runtime_checks[name]
        if rt_exe.exists():
            res[name] = (True, rt_exe)
        else:
            zp = mw_zip if name == mw_name else resource_path(f"packages/{name}")
            if not zp.exists() and name == PKG_SUNSHINE_DIRECT:
                zp = resource_path(f"packages/{PKG_SUNSHINE}")
            res[name] = (zp.exists(), zp)
    return res


def _no_proxy_session() -> requests.Session:
    s = requests.Session()
    s.trust_env = False
    return s


def _test_sunshine_auth(cfg: ClientConfig, user: str, password: str) -> bool:
    if not user or not password:
        return False
    _, web_ui_port = get_sunshine_ports(cfg)
    s = _no_proxy_session()
    auth = HTTPBasicAuth(user, password)
    # /api/clients/list works on both foundation-sunshine and upstream Sunshine (GET /api/pin returns 444 on foundation-sunshine)
    for ep in ("/api/clients/list", "/api/apps"):
        try:
            r = s.get(
                f"https://127.0.0.1:{web_ui_port}{ep}",
                auth=auth,
                verify=False,
                timeout=5,
            )
            if r.status_code == 200:
                return True
            if r.status_code == 401:
                return False
        except Exception:
            pass
    return False


def _ensure_sunshine_locale(cfg: ClientConfig, log: Callable[[str], None]) -> bool:
    """Ensure portable sunshine.conf sets locale matching the local OS / client language. Returns True if changed."""
    conf = cfg.sunshine_conf()
    conf.parent.mkdir(parents=True, exist_ok=True)
    target = detect_sunshine_locale(cfg.language)
    lines: list[str] = []
    if conf.exists():
        try:
            lines = conf.read_text(encoding="utf-8", errors="ignore").splitlines()
        except Exception:
            lines = []
    found = False
    changed = False
    new_lines: list[str] = []
    for line in lines:
        stripped = line.strip()
        if not stripped.startswith("#") and "=" in stripped:
            k, v = stripped.split("=", 1)
            if k.strip().lower() == "locale":
                found = True
                if v.strip() != target:
                    new_lines.append(f"locale = {target}")
                    changed = True
                else:
                    new_lines.append(line)
                continue
        new_lines.append(line)
    if not found:
        new_lines.append(f"locale = {target}")
        changed = True
    if changed:
        conf.write_text("\n".join(new_lines).rstrip("\n") + "\n", encoding="utf-8")
        log(f"已根据本地系统语言自动设置 Sunshine 语言: locale = {target}")
    return changed


def _ensure_sunshine_qos_defaults(cfg: ClientConfig, log: Callable[[str], None]) -> bool:
    """Seed gentle anti-QoS defaults in sunshine.conf ONLY when keys are not yet configured by the user."""
    conf = cfg.sunshine_conf()
    conf.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    if conf.exists():
        try:
            lines = conf.read_text(encoding="utf-8", errors="ignore").splitlines()
        except Exception:
            lines = []

    existing_keys: set[str] = set()
    for line in lines:
        stripped = line.strip()
        if not stripped.startswith("#") and "=" in stripped:
            k, _ = stripped.split("=", 1)
            existing_keys.add(k.strip().lower())

    # Strategy #3: moderate FEC redundancy + forced WAN stream encryption (never overrides user's own settings)
    defaults = (
        ("fec_percentage", "20"),
        ("wan_encryption_mode", "2"),
    )
    added: list[str] = []
    for k, v in defaults:
        if k not in existing_keys:
            lines.append(f"{k} = {v}")
            added.append(f"{k}={v}")

    if added:
        conf.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")
        log(f"已写入 Sunshine 防抖动/外网加密默认参数（可在 Sunshine 后台随时修改）: {', '.join(added)}")
        return True
    return False


def ensure_direct_sunshine_config(cfg: ClientConfig, log: Callable[[str], None]) -> int:
    """Ensure Direct's isolated Sunshine uses an unused port block (default 48189+) and never collides with mainline 47989."""
    conf = cfg.sunshine_conf()
    conf.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    if conf.exists():
        try:
            lines = conf.read_text(encoding="utf-8", errors="ignore").splitlines()
        except Exception:
            lines = []

    kv: dict[str, str] = {}
    for line in lines:
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k, v = s.split("=", 1)
            kv[k.strip().lower()] = v.strip()

    direct_running = bool(_find_pids_by_path(cfg.sunshine_exe(), "sunshine.exe"))
    current_port = 0
    if "port" in kv:
        try:
            current_port = int(kv["port"])
        except Exception:
            current_port = 0

    chosen_port = current_port
    if chosen_port < 48100 or chosen_port == 47989 or (not direct_running and not is_sunshine_port_block_free(chosen_port)):
        chosen_port = find_free_sunshine_port_block(48189)

    updates = {"port": str(chosen_port)}
    if "sunshine_name" not in kv:
        updates["sunshine_name"] = "LumiNoxe-Direct"
    if "upnp" not in kv:
        updates["upnp"] = "disabled"

    seen: set[str] = set()
    new_lines: list[str] = []
    changed = False
    for line in lines:
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k, v = s.split("=", 1)
            kl = k.strip().lower()
            if kl in updates:
                seen.add(kl)
                if v.strip() != updates[kl]:
                    new_lines.append(f"{kl} = {updates[kl]}")
                    changed = True
                else:
                    new_lines.append(line)
                continue
        new_lines.append(line)
    for k, v in updates.items():
        if k not in seen:
            new_lines.append(f"{k} = {v}")
            changed = True
    if changed or not conf.exists():
        conf.write_text("\n".join(new_lines).rstrip("\n") + "\n", encoding="utf-8")
        log(f"已隔离配置 Direct 独立版 Sunshine 端口: port={chosen_port} (Web UI :{chosen_port + 1})")
    return chosen_port


def install_sunshine(
    cfg: ClientConfig,
    sun_mgr: ManagedSunshine,
    log: Callable[[str], None],
    extract: bool = True,
    *,
    direct: bool = False,
) -> bool:
    log("=== [2/5] 解压并启动同目录便携版 Sunshine ===")
    rt = cfg.runtime_dir()
    set_folder_hidden(rt)
    sun_dir = cfg.sunshine_dir()
    exe = cfg.sunshine_exe()

    stream_port, web_ui_port = get_sunshine_ports(cfg)
    already_running = is_port_open("127.0.0.1", web_ui_port) or is_port_open("127.0.0.1", stream_port)

    if not exe.exists():
        pkg_name = PKG_SUNSHINE_DIRECT if direct else PKG_SUNSHINE
        zpath = resource_path(f"packages/{pkg_name}")
        if not zpath.exists() and direct:
            zpath = resource_path(f"packages/{PKG_SUNSHINE}")
        preinstalled_sun = app_base_dir() / ".runtime" / "sunshine"
        if (preinstalled_sun / "sunshine.exe").exists() and preinstalled_sun.resolve() != sun_dir.resolve() and not extract:
            sun_mgr.stop(cfg, lambda _m: None)
            log(f"正在同步预装版 Sunshine 到 {sun_dir} ...")
            shutil.copytree(preinstalled_sun, sun_dir, dirs_exist_ok=True)
        elif zpath.exists():
            sun_mgr.stop(cfg, lambda _m: None)
            log(f"正在解压便携版 Sunshine 到同目录运行环境 {sun_dir} ...")
            extract_sunshine_archive(zpath, sun_dir)
            log("便携版 Sunshine 解压完成（无需安装到 C:\\Program Files，无需管理员权限）。")
        elif (preinstalled_sun / "sunshine.exe").exists() and preinstalled_sun.resolve() != sun_dir.resolve():
            sun_mgr.stop(cfg, lambda _m: None)
            log(f"正在同步预装版 Sunshine 到 {sun_dir} ...")
            shutil.copytree(preinstalled_sun, sun_dir, dirs_exist_ok=True)
        else:
            log(f"[错误] 缺少内置便携包或预装运行环境: {exe}")
            return False
    else:
        log(f"检测到同目录便携版 Sunshine ({sun_dir})，跳过重复解压。")

    (sun_dir / "config").mkdir(parents=True, exist_ok=True)
    if direct:
        ensure_direct_sunshine_config(cfg, log)
    locale_changed = _ensure_sunshine_locale(cfg, log)
    qos_changed = _ensure_sunshine_qos_defaults(cfg, log)
    stream_port, web_ui_port = get_sunshine_ports(cfg)
    already_running = is_port_open("127.0.0.1", web_ui_port) or is_port_open("127.0.0.1", stream_port)
    if (locale_changed or qos_changed) and already_running:
        sun_mgr.stop(cfg, lambda _m: None)
        already_running = False

    if cfg.update_sunshine_creds and cfg.sunshine_user.strip() and cfg.sunshine_pass:
        already_ok = already_running and _test_sunshine_auth(
            cfg, cfg.sunshine_user.strip(), cfg.sunshine_pass
        )
        if already_ok:
            log("Sunshine 管理员账号密码已匹配，无需重置。")
        else:
            log(f"正在写入便携版 Sunshine 管理员账号 ({cfg.sunshine_user.strip()})...")
            if already_running:
                sun_mgr.stop(cfg, lambda _m: None)
            r = run_hidden(
                [str(exe), "--creds", cfg.sunshine_user.strip(), cfg.sunshine_pass],
                cwd=str(sun_dir),
                timeout=30,
            )
            if r.returncode != 0:
                log(f"[警告] sunshine --creds 返回 {r.returncode}: {(r.stdout + r.stderr).strip()}")

    return sun_mgr.start(cfg, log)


def install_moonlight(
    cfg: ClientConfig,
    web_mgr: ManagedMoonlightWeb,
    log: Callable[[str], None],
    extract: bool = True,
    *, direct: bool = False,
) -> bool:
    log("=== [3/5] 部署并配置 moonlight-web ===")
    web_mgr.stop(cfg, log)

    # Auto-pick a free port if preferred port is occupied by another app (prevents os error 10048!)
    free_port = find_free_port(int(cfg.web_port))
    if free_port != int(cfg.web_port):
        log(f"[自动避让] 本机端口 {cfg.web_port} 已被其他进程占用，自动切换到空闲端口 {free_port}。")
        cfg.web_port = free_port
        if not direct:
            save_config(cfg)

    rt = cfg.runtime_dir()
    set_folder_hidden(rt)
    web_root = rt / "moonlight-web"
    web_root.mkdir(parents=True, exist_ok=True)
    web_dir = cfg.moonlight_dir()

    _mw_name, zpath = find_moonlight_package()
    preinstalled_mw = app_base_dir() / ".runtime" / "moonlight-web"
    def _extract_moonlight_zip(zip_path: Path) -> None:
        with zipfile.ZipFile(zip_path, "r") as zf:
            names = [n.replace("\\", "/") for n in zf.namelist()]
            has_pkg_prefix = any(n == "package/web-server.exe" or n.startswith("package/") for n in names)
            target_dir = web_root if has_pkg_prefix else web_dir
            target_dir.mkdir(parents=True, exist_ok=True)
            zf.extractall(target_dir)

    if not (web_dir / "web-server.exe").exists():
        if zpath.exists():
            log(f"正在解压 {_mw_name} 到隐藏运行目录 {web_root} ...")
            _extract_moonlight_zip(zpath)
        elif (preinstalled_mw / "package" / "web-server.exe").exists() and preinstalled_mw.resolve() != web_root.resolve():
            log(f"正在同步预装版 moonlight-web 到 {web_root} ...")
            shutil.copytree(preinstalled_mw, web_root, dirs_exist_ok=True)
        else:
            log(f"[错误] 缺少内置包或预装运行环境: {web_dir / 'web-server.exe'}")
            return False
    elif extract and zpath.exists():
        log(f"正在刷新 {_mw_name} 到隐藏运行目录 {web_root} ...")
        _extract_moonlight_zip(zpath)
    else:
        log(f"检测到同目录预装 moonlight-web ({web_dir})，跳过重复解压。")

    exe = web_dir / "web-server.exe"
    cfg_file = web_dir / "server" / "config.json"
    data_file = web_dir / "server" / "data.json"

    if cfg.reset_mw_data and data_file.exists():
        bak = web_dir / "server" / f"data.json.bak.{int(time.time())}"
        shutil.copy2(data_file, bak)
        data_file.unlink()
        log(f"已备份并重置旧账号数据 ({bak.name})。")

    if not cfg_file.exists():
        r = run_hidden([str(exe), "config", "generate"], cwd=str(web_dir), timeout=30)
        if r.returncode != 0 or not cfg_file.exists():
            log(f"[错误] 生成 config.json 失败: {(r.stdout + r.stderr).strip()}")
            return False

    b = cfg.assigned
    j = json.loads(cfg_file.read_text(encoding="utf-8-sig"))
    ws = j.setdefault("web_server", {})
    ws["bind_address"] = f"127.0.0.1:{int(cfg.web_port)}" if direct else f"0.0.0.0:{int(cfg.web_port)}"
    ws["url_path_prefix"] = b.url_prefix
    ws["first_login_create_admin"] = True
    ws["first_login_assign_global_hosts"] = True

    webrtc_cfg = j.setdefault("webrtc", {})
    webrtc_cfg["include_loopback_candidates"] = direct
    if direct:
        webrtc_cfg["ice_servers"] = []
    webrtc_cfg["port_range"] = {"min": 48550, "max": 48565}
    if b.turn_host:
        ice = [
            {
                "urls": [
                    f"stun:{b.turn_host}:{int(b.turn_port)}",
                    "stun:stun.chat.bilibili.com:3478",
                ],
                "username": "",
                "credential": "",
            }
        ]
        if b.turn_user and b.turn_pass:
            ice.append(
                {
                    "urls": [
                        f"turn:{b.turn_host}:{int(b.turn_port)}?transport=udp",
                    ],
                    "username": b.turn_user,
                    "credential": b.turn_pass,
                }
            )
        webrtc_cfg["ice_servers"] = ice

    stream_port, _ = get_sunshine_ports(cfg)
    ml_cfg = j.setdefault("moonlight", {})
    ml_cfg["default_http_port"] = int(stream_port)
    ml_cfg["pair_device_name"] = "LumiNoxe-Direct" if direct else "LumiNoxe-Hub"

    cfg_file.write_text(json.dumps(j, ensure_ascii=False, indent=2), encoding="utf-8")

    # Prune stale/cross-mode localhost entries (e.g. 47989 inside Direct, or 48189+ inside Hub)
    # and enable native no-login mode (default_user_id).
    if data_file.exists():
        _prune_foreign_localhost_hosts(data_file, stream_port, log)
        _patch_default_user_id(data_file, log)

    # Ensure LumiNoxe built-in WebRTC Stats HUD + Mobile Touch Controls are embedded into moonlight-web static files
    _embed_web_overlays(web_dir, log)

    log(f"moonlight-web 配置完成: 127.0.0.1:{cfg.web_port}, 路径={b.url_prefix}, TURN={b.turn_host}:{b.turn_port}（已启用免二次登录直通）")
    return True


def _embed_web_overlays(web_dir: Path, log: Callable[[str], None]) -> None:
    """Install modular LumiNoxe web_overlay wrapper + plugins into moonlight-web/static/lp-overlay without mutating upstream JS."""
    from . import __version__
    from .overlay_bundle import seed_overlay_from_assets

    static_dir = web_dir / "static"
    stream_html = static_dir / "stream.html"
    src_dir = resource_path("assets/web_overlay")
    if not stream_html.exists() or not src_dir.is_dir():
        return
    try:
        rev = seed_overlay_from_assets(static_dir, src_dir, client_version=__version__, log=log)
        log(f"已通过外部封装层注入 LumiNoxe v{__version__} 前端模块包（r{rev}），上游 JS 保持原样未修改。")
    except Exception as exc:
        log(f"[警告] 内嵌前端悬浮控件失败: {exc}")


MOONLIGHT_JS_PATCH_GROUPS: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    (
        "setCanvasSize",
        (
            (
                "setCanvasSize(e,t){this.canvas&&!this.isTransferred&&(this.canvas.width=e,this.canvas.height=t)}",
                "setCanvasSize(e,t){this.canvas&&!this.isTransferred&&(this.canvas.width!==e&&(this.canvas.width=e),this.canvas.height!==t&&(this.canvas.height=t))}",
            ),
            (
                "setCanvasSize(t,A){this.canvas&&!this.isTransferred&&(this.canvas.width=t,this.canvas.height=A)}",
                "setCanvasSize(t,A){this.canvas&&!this.isTransferred&&(this.canvas.width!==t&&(this.canvas.width=t),this.canvas.height!==A&&(this.canvas.height=A))}",
            ),
        ),
    ),
    (
        "drawImage_no_clearRect",
        (
            (
                "this.base.setCanvasSize(r,o),t.clearRect(0,0,r,o),t.drawImage(e,0,0,r,o)",
                "this.base.setCanvasSize(r,o),t.drawImage(e,0,0,r,o)",
            ),
            (
                "this.base.setCanvasSize(r,n),A.clearRect(0,0,r,n),A.drawImage(t,0,0,r,n)",
                "this.base.setCanvasSize(r,n),A.drawImage(t,0,0,r,n)",
            ),
        ),
    ),
    (
        "putImageData_no_clearRect",
        (
            (
                "this.base.setCanvasSize(r,o),t.clearRect(0,0,r,o),t.putImageData(e,0,0)",
                "this.base.setCanvasSize(r,o),t.putImageData(e,0,0)",
            ),
            (
                "this.base.setCanvasSize(r,n),A.clearRect(0,0,r,n),A.putImageData(t,0,0)",
                "this.base.setCanvasSize(r,n),A.putImageData(t,0,0)",
            ),
        ),
    ),
    (
        "idr_queue_threshold",
        (
            ("t>200&&this.decoder.decodeQueueSize>2", "t>500&&this.decoder.decodeQueueSize>10"),
            ("A>200&&this.decoder.decodeQueueSize>2", "A>500&&this.decoder.decodeQueueSize>10"),
        ),
    ),
    (
        "webcodecs_video_error_recover",
        (
            (
                'onError(e){var t;this.errored=!0,null===(t=this.logger)||void 0===t||t.debug(`VideoDecoder has an error ${"toString"in e?e.toString():`${e}`}`,{type:"fatal"}),console.error(e)}',
                'onError(e){var t;const n=Date.now();(!this._lastErrAt||n-this._lastErrAt>4e3)&&(this._errCount=0);if(this._lastErrAt=n,this._errCount=(this._errCount||0)+1,this.config&&this._errCount<=5)try{return this.errored=!1,this.needsKeyFrame=!0,this.requestedIdr=!1,this._forceIdrOnce=!0,"closed"===this.decoder.state&&(this.decoder=new VideoDecoder({error:this.onError.bind(this),output:this.onOutput.bind(this)})),void(this.translator?(this.translator.setBaseConfig(this.config),console.warn("[LumiNoxe] VideoDecoder recovered (translator):",e)):(this.decoder.configure(this.config),console.warn("[LumiNoxe] VideoDecoder recovered:",e)))}catch(_re){}this.errored=!0,null===(t=this.logger)||void 0===t||t.debug(`VideoDecoder has an error ${"toString"in e?e.toString():`${e}`}`,{type:"fatal"}),console.error(e)}',
            ),
            (
                'onError(t){var A;this.errored=!0,null===(A=this.logger)||void 0===A||A.debug(`VideoDecoder has an error ${"toString"in t?t.toString():`${t}`}`,{type:"fatal"}),console.error(t)}',
                'onError(t){var A;const n=Date.now();(!this._lastErrAt||n-this._lastErrAt>4e3)&&(this._errCount=0);if(this._lastErrAt=n,this._errCount=(this._errCount||0)+1,this.config&&this._errCount<=5)try{return this.errored=!1,this.needsKeyFrame=!0,this.requestedIdr=!1,this._forceIdrOnce=!0,"closed"===this.decoder.state&&(this.decoder=new VideoDecoder({error:this.onError.bind(this),output:this.onOutput.bind(this)})),void(this.translator?(this.translator.setBaseConfig(this.config),console.warn("[LumiNoxe] VideoDecoder recovered (translator):",t)):(this.decoder.configure(this.config),console.warn("[LumiNoxe] VideoDecoder recovered:",t)))}catch(_re){}this.errored=!0,null===(A=this.logger)||void 0===A||A.debug(`VideoDecoder has an error ${"toString"in t?t.toString():`${t}`}`,{type:"fatal"}),console.error(t)}',
            ),
        ),
    ),
    (
        "webcodecs_video_reset_and_idr_guard",
        (
            (
                'reset(){var e;this.translator?this.config&&this.translator.setBaseConfig(this.config):(this.decoder.reset(),this.needsKeyFrame=!0,this.config?this.decoder.configure(this.config):null===(e=this.logger)||void 0===e||e.debug("Failed to configure VideoDecoder because of missing config",{type:"fatal"}))}',
                'reset(){var e;"closed"===this.decoder.state&&(this.decoder=new VideoDecoder({error:this.onError.bind(this),output:this.onOutput.bind(this)})),this.translator?this.config&&this.translator.setBaseConfig(this.config):(this.decoder.reset(),this.needsKeyFrame=!0,this.config?this.decoder.configure(this.config):null===(e=this.logger)||void 0===e||e.debug("Failed to configure VideoDecoder because of missing config",{type:"fatal"}))}',
            ),
            (
                'reset(){var t;this.translator?this.config&&this.translator.setBaseConfig(this.config):(this.decoder.reset(),this.needsKeyFrame=!0,this.config?this.decoder.configure(this.config):null===(t=this.logger)||void 0===t||t.debug("Failed to configure VideoDecoder because of missing config",{type:"fatal"}))}',
                'reset(){var t;"closed"===this.decoder.state&&(this.decoder=new VideoDecoder({error:this.onError.bind(this),output:this.onOutput.bind(this)})),this.translator?this.config&&this.translator.setBaseConfig(this.config):(this.decoder.reset(),this.needsKeyFrame=!0,this.config?this.decoder.configure(this.config):null===(t=this.logger)||void 0===t||t.debug("Failed to configure VideoDecoder because of missing config",{type:"fatal"}))}',
            ),
        ),
    ),
    (
        "webcodecs_video_force_idr_after_recover",
        (
            (
                '"pollRequestIdr"in this.base&&"function"==typeof this.base.pollRequestIdr&&this.base.pollRequestIdr(...arguments)&&(e=!0),e&&(this.requestedIdr=!0),e}',
                '"pollRequestIdr"in this.base&&"function"==typeof this.base.pollRequestIdr&&this.base.pollRequestIdr(...arguments)&&(e=!0),this._forceIdrOnce&&(this._forceIdrOnce=!1,e=!0),e&&(this.requestedIdr=!0),e}',
            ),
            (
                '"pollRequestIdr"in this.base&&"function"==typeof this.base.pollRequestIdr&&this.base.pollRequestIdr(...arguments)&&(t=!0),t&&(this.requestedIdr=!0),t}',
                '"pollRequestIdr"in this.base&&"function"==typeof this.base.pollRequestIdr&&this.base.pollRequestIdr(...arguments)&&(t=!0),this._forceIdrOnce&&(this._forceIdrOnce=!1,t=!0),t&&(this.requestedIdr=!0),t}',
            ),
        ),
    ),
    (
        "webcodecs_video_cleanup_guard",
        (
            (
                'cleanup(){if(this.decoder.close(),"cleanup"in this.base&&"function"==typeof this.base.cleanup)return this.base.cleanup(arguments)}',
                'cleanup(){if("closed"!==this.decoder.state&&this.decoder.close(),"cleanup"in this.base&&"function"==typeof this.base.cleanup)return this.base.cleanup(arguments)}',
            ),
        ),
    ),
    (
        "webcodecs_audio_error_recover",
        (
            (
                'onError(e){var t;this.errored=!0,null===(t=this.logger)||void 0===t||t.debug(`AudioDecoder has an error ${"toString"in e?e.toString():`${e}`}`,{type:"fatal"}),console.error(e)}onOutput(e){this.base.submitSample(e)}setup(e){"setup"in this.base&&"function"==typeof this.base.setup&&this.base.setup(e),this.decoder.configure({codec:"opus",numberOfChannels:e.channels,sampleRate:e.sampleRate})}',
                'onError(e){var t;const n=Date.now();(!this._audErrAt||n-this._audErrAt>4e3)&&(this._audErrCount=0);if(this._audErrAt=n,this._audErrCount=(this._audErrCount||0)+1,this._audioCfg&&this._audErrCount<=5)try{return this.errored=!1,this.isFirstPacket=!0,"closed"===this.decoder.state&&(this.decoder=new AudioDecoder({error:this.onError.bind(this),output:this.onOutput.bind(this)})),this.decoder.configure(this._audioCfg),void console.warn("[LumiNoxe] AudioDecoder recovered:",e)}catch(_ae){}this.errored=!0,null===(t=this.logger)||void 0===t||t.debug(`AudioDecoder has an error ${"toString"in e?e.toString():`${e}`}`,{type:"fatal"}),console.error(e)}onOutput(e){this.base.submitSample(e)}setup(e){"setup"in this.base&&"function"==typeof this.base.setup&&this.base.setup(e),this._audioCfg={codec:"opus",numberOfChannels:e.channels,sampleRate:e.sampleRate},this.decoder.configure(this._audioCfg)}',
            ),
            (
                'onError(t){var A;this.errored=!0,null===(A=this.logger)||void 0===A||A.debug(`AudioDecoder has an error ${"toString"in t?t.toString():`${t}`}`,{type:"fatal"}),console.error(t)}onOutput(t){this.base.submitSample(t)}setup(t){"setup"in this.base&&"function"==typeof this.base.setup&&this.base.setup(t),this.decoder.configure({codec:"opus",numberOfChannels:t.channels,sampleRate:t.sampleRate})}',
                'onError(t){var A;const n=Date.now();(!this._audErrAt||n-this._audErrAt>4e3)&&(this._audErrCount=0);if(this._audErrAt=n,this._audErrCount=(this._audErrCount||0)+1,this._audioCfg&&this._audErrCount<=5)try{return this.errored=!1,this.isFirstPacket=!0,"closed"===this.decoder.state&&(this.decoder=new AudioDecoder({error:this.onError.bind(this),output:this.onOutput.bind(this)})),this.decoder.configure(this._audioCfg),void console.warn("[LumiNoxe] AudioDecoder recovered:",t)}catch(_ae){}this.errored=!0,null===(A=this.logger)||void 0===A||A.debug(`AudioDecoder has an error ${"toString"in t?t.toString():`${t}`}`,{type:"fatal"}),console.error(t)}onOutput(t){this.base.submitSample(t)}setup(t){"setup"in this.base&&"function"==typeof this.base.setup&&this.base.setup(t),this._audioCfg={codec:"opus",numberOfChannels:t.channels,sampleRate:t.sampleRate},this.decoder.configure(this._audioCfg)}',
            ),
        ),
    ),
    (
        "webcodecs_audio_cleanup_guard",
        (
            (
                'cleanup(){"cleanup"in this.base&&"function"==typeof this.base.cleanup&&this.base.cleanup(),this.decoder.close()}',
                'cleanup(){"cleanup"in this.base&&"function"==typeof this.base.cleanup&&this.base.cleanup(),"closed"!==this.decoder.state&&this.decoder.close()}',
            ),
        ),
    ),
    (
        "audiocontext_resume_on_interaction",
        (
            (
                'onUserInteraction(){if(this.hadUserInteraction=!0,"onUserInteraction"in this.base&&"function"==typeof this.base.onUserInteraction)return this.base.onUserInteraction(...arguments)}',
                'onUserInteraction(){this.hadUserInteraction=!0;try{const e=this.base&&"function"==typeof this.base.getAudioContext&&this.base.getAudioContext();e&&"suspended"===e.state&&"function"==typeof e.resume&&e.resume().catch(function(){})}catch(_e){}if("onUserInteraction"in this.base&&"function"==typeof this.base.onUserInteraction)return this.base.onUserInteraction(...arguments)}',
            ),
        ),
    ),
)

MOONLIGHT_STREAM_ICE_PATCH_GROUPS: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    (
        "trickle_ice_flush_on_answer",
        (
            (
                'yield this.peer.setRemoteDescription({type:"answer",sdp:e.answerSdp})}',
                'yield this.peer.setRemoteDescription({type:"answer",sdp:e.answerSdp}),window.__LP_ICE_DIAG__&&window.__LP_ICE_DIAG__.onAnswer&&window.__LP_ICE_DIAG__.onAnswer(e),this.sendIceCandidates()}',
            ),
            (
                'yield this.peer.setRemoteDescription({type:"answer",sdp:e.answerSdp}),this.sendIceCandidates()}',
                'yield this.peer.setRemoteDescription({type:"answer",sdp:e.answerSdp}),window.__LP_ICE_DIAG__&&window.__LP_ICE_DIAG__.onAnswer&&window.__LP_ICE_DIAG__.onAnswer(e),this.sendIceCandidates()}',
            ),
        ),
    ),
    (
        "trickle_ice_fast_splice",
        (
            (
                'onIceCandidate(e){var t;if(!e.candidate)return void(null===(t=this.logger)||void 0===t||t.debug("ice gathering finished"));const n=e.candidate.toJSON().candidate;n&&this.pendingIceCandidates.push(n)}sendIceCandidates(){return Ql(this,void 0,void 0,function*(){var e;this.iceCandidateSendTimer=null,null!=this.iceCandidateSendTimer&&ys().clearTimeout(this.iceCandidateSendTimer);for(const t of this.pendingIceCandidates)null===(e=this.logger)||void 0===e||e.debug(`sending ice candidate: ${t}`);if(this.location&&this.pendingIceCandidates.length>0){const e=this.pendingIceCandidates.map(e=>`a=${e}`).join("\\r\\n");yield cs(this.api,this.location,"PATCH",{noUrlModify:!0,trickleIceSdpFrag:e,response:"ignore"}),this.pendingIceCandidates=[]}"complete"!=this.peer.iceGatheringState&&(this.iceCandidateSendTimer=ys().setTimeout(this.boundSendIceCandidates,2e3))})}',
                'onIceCandidate(e){var t;const n=e&&e.candidate&&e.candidate.toJSON?e.candidate.toJSON().candidate:"";if(!e.candidate||!n)return null===(t=this.logger)||void 0===t||t.debug("ice gathering finished"),void(this.location&&this.pendingIceCandidates.length>0&&this.sendIceCandidates());window.__LP_ICE_DIAG__&&window.__LP_ICE_DIAG__.onCandidate&&window.__LP_ICE_DIAG__.onCandidate(n),this.pendingIceCandidates.push(n),this.location&&null==this.iceCandidateSendTimer&&(this.iceCandidateSendTimer=ys().setTimeout(this.boundSendIceCandidates,30))}sendIceCandidates(){return Ql(this,void 0,void 0,function*(){var e;if(null!=this.iceCandidateSendTimer&&(ys().clearTimeout(this.iceCandidateSendTimer),this.iceCandidateSendTimer=null),this._iceSending||"closed"==this.peer.connectionState)return;if(this.location&&this.pendingIceCandidates.length>0){this._iceSending=!0;const n=this.pendingIceCandidates.splice(0);for(const t of n)null===(e=this.logger)||void 0===e||e.debug(`sending ice candidate: ${t}`);try{const t=n.map(e=>`a=${e}`).join("\\r\\n");yield cs(this.api,this.location,"PATCH",{noUrlModify:!0,trickleIceSdpFrag:t,response:"ignore"}),this._iceRetry=0,window.__LP_ICE_DIAG__&&window.__LP_ICE_DIAG__.onPatchSent&&window.__LP_ICE_DIAG__.onPatchSent(n.length)}catch(t){this.pendingIceCandidates.unshift(...n),this._iceRetry=(this._iceRetry||0)+1,this._iceRetry<=5&&"closed"!=this.peer.connectionState&&(this.iceCandidateSendTimer=ys().setTimeout(this.boundSendIceCandidates,300*this._iceRetry))}finally{this._iceSending=!1}this.location&&this.pendingIceCandidates.length>0&&"closed"!=this.peer.connectionState&&null==this.iceCandidateSendTimer&&(this.iceCandidateSendTimer=ys().setTimeout(this.boundSendIceCandidates,30))}else!this.location&&"complete"!=this.peer.iceGatheringState&&"closed"!=this.peer.connectionState&&null==this.iceCandidateSendTimer&&(this.iceCandidateSendTimer=ys().setTimeout(this.boundSendIceCandidates,150))})}',
            ),
            (
                'onIceCandidate(e){var t;if(!e.candidate)return null===(t=this.logger)||void 0===t||t.debug("ice gathering finished"),void(this.location&&this.pendingIceCandidates.length>0&&this.sendIceCandidates());const n=e.candidate.toJSON().candidate;n&&(this.pendingIceCandidates.push(n),this.location&&null==this.iceCandidateSendTimer&&(this.iceCandidateSendTimer=ys().setTimeout(this.boundSendIceCandidates,30)))}sendIceCandidates(){return Ql(this,void 0,void 0,function*(){var e;if(null!=this.iceCandidateSendTimer&&(ys().clearTimeout(this.iceCandidateSendTimer),this.iceCandidateSendTimer=null),this._iceSending)return;if(this.location&&this.pendingIceCandidates.length>0){this._iceSending=!0;const n=this.pendingIceCandidates.splice(0);for(const t of n)null===(e=this.logger)||void 0===e||e.debug(`sending ice candidate: ${t}`);try{const t=n.map(e=>`a=${e}`).join("\\r\\n");yield cs(this.api,this.location,"PATCH",{noUrlModify:!0,trickleIceSdpFrag:t,response:"ignore"}),this._iceRetry=0}catch(t){this.pendingIceCandidates.unshift(...n),this._iceRetry=(this._iceRetry||0)+1,this._iceRetry<=5&&(this.iceCandidateSendTimer=ys().setTimeout(this.boundSendIceCandidates,300*this._iceRetry))}finally{this._iceSending=!1}this.location&&this.pendingIceCandidates.length>0&&null==this.iceCandidateSendTimer&&(this.iceCandidateSendTimer=ys().setTimeout(this.boundSendIceCandidates,30))}else!this.location&&"complete"!=this.peer.iceGatheringState&&null==this.iceCandidateSendTimer&&(this.iceCandidateSendTimer=ys().setTimeout(this.boundSendIceCandidates,150))})}',
                'onIceCandidate(e){var t;const n=e&&e.candidate&&e.candidate.toJSON?e.candidate.toJSON().candidate:"";if(!e.candidate||!n)return null===(t=this.logger)||void 0===t||t.debug("ice gathering finished"),void(this.location&&this.pendingIceCandidates.length>0&&this.sendIceCandidates());window.__LP_ICE_DIAG__&&window.__LP_ICE_DIAG__.onCandidate&&window.__LP_ICE_DIAG__.onCandidate(n),this.pendingIceCandidates.push(n),this.location&&null==this.iceCandidateSendTimer&&(this.iceCandidateSendTimer=ys().setTimeout(this.boundSendIceCandidates,30))}sendIceCandidates(){return Ql(this,void 0,void 0,function*(){var e;if(null!=this.iceCandidateSendTimer&&(ys().clearTimeout(this.iceCandidateSendTimer),this.iceCandidateSendTimer=null),this._iceSending||"closed"==this.peer.connectionState)return;if(this.location&&this.pendingIceCandidates.length>0){this._iceSending=!0;const n=this.pendingIceCandidates.splice(0);for(const t of n)null===(e=this.logger)||void 0===e||e.debug(`sending ice candidate: ${t}`);try{const t=n.map(e=>`a=${e}`).join("\\r\\n");yield cs(this.api,this.location,"PATCH",{noUrlModify:!0,trickleIceSdpFrag:t,response:"ignore"}),this._iceRetry=0,window.__LP_ICE_DIAG__&&window.__LP_ICE_DIAG__.onPatchSent&&window.__LP_ICE_DIAG__.onPatchSent(n.length)}catch(t){this.pendingIceCandidates.unshift(...n),this._iceRetry=(this._iceRetry||0)+1,this._iceRetry<=5&&"closed"!=this.peer.connectionState&&(this.iceCandidateSendTimer=ys().setTimeout(this.boundSendIceCandidates,300*this._iceRetry))}finally{this._iceSending=!1}this.location&&this.pendingIceCandidates.length>0&&"closed"!=this.peer.connectionState&&null==this.iceCandidateSendTimer&&(this.iceCandidateSendTimer=ys().setTimeout(this.boundSendIceCandidates,30))}else!this.location&&"complete"!=this.peer.iceGatheringState&&"closed"!=this.peer.connectionState&&null==this.iceCandidateSendTimer&&(this.iceCandidateSendTimer=ys().setTimeout(this.boundSendIceCandidates,150))})}',
            ),
        ),
    ),
    (
        "stream_input_bridge",
        (
            (
                "setControlStream(e){this.raiseAllKeys(),this.controlStream=e}",
                "setControlStream(e){this.raiseAllKeys(),this.controlStream=e,window.__LP_STREAM_BRIDGE__={input:this,Ko,Mo,Co,Lo,Oo}}",
            ),
        ),
    ),
    (
        "gamepad_auto_type",
        (
            (
                'sendControllerAdd(e,t,n){this.controlStream?this.controlStream.send(new Mo.ControllerConnect({controllerNumber:e,ty:Co.Unknown,capabilities:n,supportedButtons:t})):d("Wait for the stream to start before adding a controller","error")}',
                'sendControllerAdd(e,t,n){if(!this.controlStream)return void d("Wait for the stream to start before adding a controller","error");let r=Co.Unknown,o=n;try{const i=this.gamepads&&this.gamepads[e],s=i&&navigator.getGamepads?navigator.getGamepads()[i.gamepadIndex]:null,a=(s&&s.id?s.id:"").toLowerCase(),g=Boolean(window.__LP_GYRO_FORCE_DS4__||localStorage.getItem("lp_gyro_active_mode_v1")==="gamepad");a.includes("057e")||a.includes("pro controller")||a.includes("joy-con")||a.includes("nintendo")?(r=Co.Nintendo,o=Object.assign({},n,{gyro:!0,accel:!0})):a.includes("054c")||a.includes("dualsense")||a.includes("dualshock")||a.includes("wireless controller")||a.includes("playstation")||g?(r=Co.PlayStation,o=Object.assign({},n,{analogTriggers:!0,touchpad:!0,gyro:!0,accel:!0})):(a.includes("045e")||a.includes("xbox")||a.includes("xinput"))&&(r=Co.Xbox,o=Object.assign({},n,{analogTriggers:!0}))}catch(e){}this.controlStream.send(new Mo.ControllerConnect({controllerNumber:e,ty:r,capabilities:o,supportedButtons:t}))}',
            ),
            (
                'sendControllerAdd(e,t,n){if(!this.controlStream)return void d("Wait for the stream to start before adding a controller","error");let r=Co.Unknown,o=n;try{const i=this.gamepads&&this.gamepads[e],s=i&&navigator.getGamepads?navigator.getGamepads()[i.gamepadIndex]:null,a=(s&&s.id?s.id:"").toLowerCase();a.includes("054c")||a.includes("dualsense")||a.includes("dualshock")||a.includes("wireless controller")||a.includes("playstation")?(r=Co.PlayStation,o=Object.assign({},n,{analogTriggers:!0,touchpad:!0,gyro:!0,accel:!0})):a.includes("057e")||a.includes("pro controller")||a.includes("joy-con")||a.includes("nintendo")?(r=Co.Nintendo,o=Object.assign({},n,{gyro:!0,accel:!0})):(a.includes("045e")||a.includes("xbox")||a.includes("xinput"))&&(r=Co.Xbox,o=Object.assign({},n,{analogTriggers:!0}))}catch(e){}this.controlStream.send(new Mo.ControllerConnect({controllerNumber:e,ty:r,capabilities:o,supportedButtons:t}))}',
                'sendControllerAdd(e,t,n){if(!this.controlStream)return void d("Wait for the stream to start before adding a controller","error");let r=Co.Unknown,o=n;try{const i=this.gamepads&&this.gamepads[e],s=i&&navigator.getGamepads?navigator.getGamepads()[i.gamepadIndex]:null,a=(s&&s.id?s.id:"").toLowerCase(),g=Boolean(window.__LP_GYRO_FORCE_DS4__||localStorage.getItem("lp_gyro_active_mode_v1")==="gamepad");a.includes("057e")||a.includes("pro controller")||a.includes("joy-con")||a.includes("nintendo")?(r=Co.Nintendo,o=Object.assign({},n,{gyro:!0,accel:!0})):a.includes("054c")||a.includes("dualsense")||a.includes("dualshock")||a.includes("wireless controller")||a.includes("playstation")||g?(r=Co.PlayStation,o=Object.assign({},n,{analogTriggers:!0,touchpad:!0,gyro:!0,accel:!0})):(a.includes("045e")||a.includes("xbox")||a.includes("xinput"))&&(r=Co.Xbox,o=Object.assign({},n,{analogTriggers:!0}))}catch(e){}this.controlStream.send(new Mo.ControllerConnect({controllerNumber:e,ty:r,capabilities:o,supportedButtons:t}))}',
            ),
        ),
    ),
    (
        "webcodecs_disable_444_rext",
        (
            (
                "return yield Promise.all(t),e.h264High8444=!1,e}",
                "return yield Promise.all(t),e.h264High8444=!1,e.h265Rext8444=!1,e.h265Rext10444=!1,e.av1High8444=!1,e.av1High10444=!1,e}",
            ),
        ),
    ),
)


def patch_moonlight_js_checked(js_txt: str, js_name: str = "", strict: bool = False) -> tuple[str, list[str]]:
    """Apply WSS black-screen + Trickle ICE patch groups and verify every applicable group matched."""
    missing: list[str] = []
    groups = list(MOONLIGHT_JS_PATCH_GROUPS)
    if js_name.endswith("stream.js") or "sendIceCandidates()" in js_txt:
        groups.extend(MOONLIGHT_STREAM_ICE_PATCH_GROUPS)
    for group_name, variants in groups:
        matched = False
        for old, new in variants:
            if js_txt.count(old) > 0:
                js_txt = js_txt.replace(old, new)
                matched = True
            elif new in js_txt:
                matched = True
        if not matched:
            missing.append(group_name)
    if strict and missing:
        raise RuntimeError(f"Moonlight Web JS patch check failed on {js_name}: missing {', '.join(missing)}")
    return js_txt, missing


def _prune_foreign_localhost_hosts(data_file: Path, stream_port: int, log: Callable[[str], None]) -> bool:
    """Remove localhost hosts pointing to another mode's Sunshine port (keeps modes strictly isolated)."""
    try:
        d = json.loads(data_file.read_text(encoding="utf-8-sig"))
        hosts = d.get("hosts")
        if not isinstance(hosts, dict) or not hosts:
            return False
        target_port = int(stream_port)
        loopbacks = {"127.0.0.1", "localhost", "::1", "[::1]"}
        removed_ids: list[str] = []
        matched_ids: list[tuple[str, bool]] = []
        for hid, h in list(hosts.items()):
            if not isinstance(h, dict):
                continue
            addr = str(h.get("address") or "").strip().lower()
            if addr not in loopbacks:
                continue
            try:
                hport = int(h.get("http_port") or 0)
            except Exception:
                hport = 0
            if hport != target_port:
                removed_ids.append(hid)
            else:
                matched_ids.append((hid, bool(h.get("paired") or h.get("pair_info"))))
        # Also deduplicate multiple localhost entries on the same port (keep paired/first)
        if len(matched_ids) > 1:
            matched_ids.sort(key=lambda item: (0 if item[1] else 1))
            for dup_id, _ in matched_ids[1:]:
                removed_ids.append(dup_id)
        if not removed_ids:
            return False
        for hid in removed_ids:
            hosts.pop(hid, None)
        users = d.get("users")
        if isinstance(users, dict):
            removed_set = set(removed_ids)
            for u in users.values():
                if isinstance(u, dict) and isinstance(u.get("hosts"), list):
                    u["hosts"] = [x for x in u["hosts"] if str(x) not in removed_set]
        data_file.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
        log(f"已清理 {len(removed_ids)} 条非本模式（非 :{target_port}）的重复本机主机记录。")
        return True
    except Exception as exc:
        log(f"[警告] 清理重复本机主机记录失败: {exc}")
        return False


def _patch_default_user_id(data_file: Path, log: Callable[[str], None]) -> bool:
    """Set data.json's native default_user_id (no-login mode) and seed default WSS camouflage role settings if unset."""
    try:
        d = json.loads(data_file.read_text(encoding="utf-8-sig"))
        users = d.get("users") or {}
        if not isinstance(users, dict) or not users:
            return False
        changed = False
        first_uid = int(next(iter(users.keys())))
        if d.get("default_user_id") != first_uid:
            d["default_user_id"] = first_uid
            changed = True
            log(f"已开启 moonlight-web 免二次登录模式 (default_user_id={first_uid})。")

        # Seed default_settings on role if still null so new browsers default to 443 WSS camouflage + direct touch
        roles = d.get("roles") or {}
        if isinstance(roles, dict):
            for role in roles.values():
                if isinstance(role, dict):
                    ds = role.get("default_settings")
                    if ds is None:
                        role["default_settings"] = {
                            "dataTransport": "websocket",
                            "bitrate": 8000,
                            "canvasVsync": True,
                            "touchMode": "touch",
                        }
                        changed = True
                        log("已将 moonlight-web 角色默认传输设为 WSS 443 伪装（8 Mbps）及直接触控，高需求可在网页设置随时更改。")
                    elif isinstance(ds, dict) and "touchMode" not in ds:
                        ds["touchMode"] = "touch"
                        changed = True

        if changed:
            data_file.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
        return True
    except Exception as exc:
        log(f"[警告] 设置 moonlight-web 免二次登录失败: {exc}")
        return False


def auto_pair(
    cfg: ClientConfig,
    log: Callable[[str], None],
    web_mgr: ManagedMoonlightWeb | None = None,
) -> bool:
    log("=== [5/5] 初始化免密直通并自动配对 Sunshine ===")
    pref = cfg.assigned.url_prefix.rstrip("/") if cfg.assigned.url_prefix else ""
    base = f"http://127.0.0.1:{int(cfg.web_port)}{pref}/api"
    data_file = cfg.moonlight_dir() / "server" / "data.json"
    s = _no_proxy_session()

    # Check if native no-login mode (default_user_id) is already active
    try:
        r_auth = s.get(f"{base}/authenticate", timeout=10)
    except Exception as exc:
        log(f"[错误] 无法连接 moonlight-web ({base}/authenticate): {exc}")
        return False

    if r_auth.status_code != 200:
        # First-time bootstrap: create local admin via /api/login, then patch default_user_id & restart!
        if not data_file.exists():
            init_user = (cfg.mw_user or "luminoxe").strip() or "luminoxe"
            init_pass = cfg.mw_pass or secrets.token_hex(12)
            r_init = s.post(f"{base}/login", json={"name": init_user, "password": init_pass}, timeout=10)
            if r_init.status_code != 200:
                log(f"[错误] 初始化 moonlight-web 本地默认账户失败 (HTTP {r_init.status_code})。")
                return False
        if web_mgr is not None and data_file.exists():
            web_mgr.stop(cfg, lambda _m: None)
            _patch_default_user_id(data_file, log)
            if not web_mgr.start(cfg, log):
                return False
            s = _no_proxy_session()
            r_auth = s.get(f"{base}/authenticate", timeout=10)

    if r_auth.status_code != 200:
        log(f"[错误] moonlight-web 免密直通未就绪 (HTTP {r_auth.status_code})，请勾选重置旧账号数据后重试。")
        return False
    log("moonlight-web 免二次登录直通已就绪（门户登录后可直接进入串流）。")

    stream_port, _ = get_sunshine_ports(cfg)
    host_id = None
    paired_status = None
    try:
        rh = s.get(f"{base}/hosts", timeout=10)
        if rh.status_code == 200:
            first_line = next((ln for ln in rh.text.splitlines() if ln.strip()), "{}")
            for h in json.loads(first_line).get("hosts", []):
                hid = h.get("host_id")
                det = s.get(f"{base}/host", params={"host_id": hid}, timeout=10)
                if det.status_code == 200:
                    hd = det.json().get("host", {})
                    addr = str(hd.get("address") or "").strip().lower()
                    if addr in ("127.0.0.1", "localhost", "::1", "[::1]"):
                        try:
                            hport = int(hd.get("http_port") or 0)
                        except Exception:
                            hport = 0
                        if hport == int(stream_port) and host_id is None:
                            host_id = hid
                            paired_status = hd.get("paired")
                        else:
                            # Isolate modes cleanly: delete cross-mode localhost entries or duplicates
                            try:
                                s.delete(f"{base}/host", params={"host_id": hid}, timeout=10)
                                log(f"已自动隔离移除非当前端口 ({hport}) 的本机主机记录。")
                            except Exception:
                                pass
    except Exception:
        pass

    if host_id is None:
        r_add = s.post(f"{base}/host", json={"address": "127.0.0.1", "http_port": stream_port}, timeout=15)
        if r_add.status_code != 200:
            log(f"[错误] 添加本机 Sunshine 主机失败 (HTTP {r_add.status_code})，请确认 Sunshine 已启动 (:{stream_port})。")
            return False
        hinfo = r_add.json().get("host", {})
        host_id = hinfo.get("host_id")
        paired_status = hinfo.get("paired")

    if paired_status == "Paired":
        log("Sunshine 与 moonlight-web 已配对。")
        return True

    sun_auth = HTTPBasicAuth(cfg.sunshine_user.strip(), cfg.sunshine_pass)
    if not _test_sunshine_auth(cfg, cfg.sunshine_user.strip(), cfg.sunshine_pass):
        log("[错误] Sunshine 管理员密码校验失败，请检查 Sunshine 用户名与密码。")
        return False

    log("正在发起配对并自动提交 PIN...")
    _clear_stale_pending_pairings(cfg, sun_auth, log)
    try:
        with s.post(f"{base}/pair", json={"host_id": host_id}, stream=True, timeout=60) as resp:
            if resp.status_code != 200:
                log(f"[错误] 发起配对失败 (HTTP {resp.status_code})。")
                return False
            pin = None
            paired_done = False
            for raw_line in resp.iter_lines(decode_unicode=True):
                if not raw_line or not raw_line.strip():
                    continue
                try:
                    msg = json.loads(raw_line)
                except Exception:
                    continue
                if isinstance(msg, str):
                    log(f"[错误] 配对失败: {msg}")
                    return False
                if isinstance(msg, dict) and "Pin" in msg and pin is None:
                    pin = str(msg["Pin"])
                    log(f"获取到 PIN: {pin}，正在自动提交给 Sunshine...")
                    if not _submit_pin(cfg, sun_auth, pin, f"lp-{cfg.assigned.node_id or 'local'}", log):
                        return False
                elif isinstance(msg, dict) and ("Paired" in msg or msg.get("paired") == "Paired"):
                    paired_done = True
                    break

            if paired_done:
                log("🎉 自动配对成功！")
                return True
            chk = s.get(f"{base}/host", params={"host_id": host_id}, timeout=10)
            if chk.status_code == 200 and chk.json().get("host", {}).get("paired") == "Paired":
                log("🎉 自动配对成功！")
                return True
            log("[警告] 配对未确认完成，请稍后检查 Sunshine 后台。")
            return False
    except Exception as exc:
        log(f"[错误] 配对异常: {exc}")
        return False


def _clear_stale_pending_pairings(cfg: ClientConfig, auth: HTTPBasicAuth, log: Callable[[str], None]) -> None:
    """Cancel any leftover uncompleted pending pairing requests in foundation-sunshine so new pairing isn't rejected as duplicate."""
    _, web_ui_port = get_sunshine_ports(cfg)
    s = _no_proxy_session()
    try:
        r = s.get(f"https://127.0.0.1:{web_ui_port}/api/pairing/pending", auth=auth, verify=False, timeout=5)
        if r.status_code == 200:
            reqs = r.json().get("requests") or []
            for req in reqs:
                rid = str(req.get("id") or "").strip()
                if rid:
                    s.delete(f"https://127.0.0.1:{web_ui_port}/api/pairing/pending/{rid}", auth=auth, verify=False, timeout=5)
            if reqs:
                log(f"已清理 {len(reqs)} 条残留的未完成配对请求，准备重新自动配对。")
                time.sleep(0.2)
    except Exception:
        pass


def _submit_pin(
    cfg: ClientConfig,
    auth: HTTPBasicAuth,
    pin: str,
    client_name: str,
    log: Callable[[str], None],
    exclude_ids: set[str] | None = None,
) -> bool:
    _, web_ui_port = get_sunshine_ports(cfg)
    s = _no_proxy_session()
    excl = exclude_ids or set()
    pairing_id = None
    fallback_id = None
    for _ in range(20):
        try:
            # foundation-sunshine: GET /api/pairing/pending -> {"requests": [{"id": "...", "started_at": ...}]}
            r = s.get(f"https://127.0.0.1:{web_ui_port}/api/pairing/pending", auth=auth, verify=False, timeout=5)
            if r.status_code == 200:
                reqs = r.json().get("requests") or []
                if reqs:
                    reqs_sorted = sorted(reqs, key=lambda x: int(x.get("started_at") or 0))
                    fallback_id = reqs_sorted[-1].get("id")
                    fresh = [x for x in reqs_sorted if str(x.get("id") or "") not in excl]
                    if fresh:
                        pairing_id = fresh[-1].get("id")
                        break
            elif r.status_code in (404, 444):
                # Upstream Sunshine fallback: GET /api/pin -> {"pairings": [{"id": "..."}]}
                r_old = s.get(f"https://127.0.0.1:{web_ui_port}/api/pin", auth=auth, verify=False, timeout=5)
                if r_old.status_code == 200:
                    pairings = r_old.json().get("pairings") or []
                    if pairings:
                        pairing_id = pairings[-1].get("id")
                        break
        except Exception:
            pass
        time.sleep(0.3)

    if not pairing_id:
        pairing_id = fallback_id

    payload: dict[str, str] = {"pin": pin, "name": client_name}
    if pairing_id:
        payload["id"] = str(pairing_id)
    r2 = s.post(f"https://127.0.0.1:{web_ui_port}/api/pin", json=payload, auth=auth, verify=False, timeout=10)
    ok = False
    if r2.status_code == 200:
        try:
            st = r2.json().get("status")
            ok = st is True or str(st).strip().lower() == "true"
        except Exception:
            ok = False
    if not ok:
        log(f"[错误] Sunshine 拒绝 PIN (HTTP {r2.status_code}): {r2.text[:160]}")
    return ok


def full_connect_and_deploy(
    cfg: ClientConfig,
    sun_mgr: ManagedSunshine,
    web_mgr: ManagedMoonlightWeb,
    start_tunnel_fn: Callable[[ClientConfig], None],
    log: Callable[[str], None],
    extract: bool = True,
    on_alert: Callable[[str, str], None] | None = None,
) -> bool:
    err = cfg.validate()
    if err:
        log(f"[校验失败] {err}")
        if on_alert:
            on_alert("参数校验失败", err)
        return False

    log("=== [1/5] 校验个人接入密钥并获取节点路径与 TURN 配置 ===")
    try:
        cfg.assigned = register_with_hub(cfg, log, sync_password=bool(cfg.update_sunshine_creds))
    except Exception as exc:
        log(f"[错误] {exc}")
        if on_alert:
            on_alert("密钥校验或连接失败", str(exc))
        return False
    save_config(cfg)

    # Launch Sunshine in parallel so moonlight-web & WSS tunnel come online in < 1 second!
    sun_result = {"ok": False}

    def _run_sun():
        sun_result["ok"] = install_sunshine(cfg, sun_mgr, log, extract=extract)

    sun_thread = threading.Thread(target=_run_sun, name="lp-sun-init", daemon=True)
    sun_thread.start()

    if not install_moonlight(cfg, web_mgr, log, extract=extract):
        return False

    log("=== [4/5] 极速启动 moonlight-web 与内置 WSS 隧道 ===")
    if cfg.register_autostart:
        register_autostart(log)
    else:
        unregister_autostart(log)

    if cfg.system_boot_service and not is_system_boot_service_enabled() and is_admin():
        install_system_boot_service(cfg, log)

    if is_system_daemon_alive(cfg):
        log("检测到后台 SYSTEM 开机服务正在运行，正在通知其热重载最新配置与隧道...")
        request_system_daemon_reload(cfg)
        web_ok = False
        for _ in range(30):
            if is_port_open("127.0.0.1", cfg.web_port):
                web_ok = True
                break
            time.sleep(0.25)
        if web_ok:
            log(f"后台 SYSTEM 服务已接管 moonlight-web (:{cfg.web_port}) 与内置 WSS 隧道。")
    else:
        web_ok = web_mgr.start(cfg, log)
        if web_ok:
            start_tunnel_fn(cfg)

    # Wait for parallel Sunshine init before running auto_pair
    sun_thread.join()
    if not sun_result["ok"]:
        log("[提示] 本机 Sunshine 暂未就绪（moonlight-web 与内置 WSS 隧道已先行上线，稍后可在“服务与隧道控制”页单独启动 Sunshine）。")
    elif not cfg.update_sunshine_creds and cfg.sunshine_pass:
        # When preserving an existing local Sunshine password, verify it locally first before syncing back to server
        if _test_sunshine_auth(cfg, cfg.sunshine_user.strip(), cfg.sunshine_pass):
            sync_password_to_hub(cfg, log)
        else:
            log("[警告] 本机 Sunshine 密码校验未通过，跳过向服务端回传同步密码。")

    if web_ok and cfg.auto_pair:
        auto_pair(cfg, log, web_mgr=web_mgr)

    log("")
    log(f"✅ 接入完成！内置 WSS 隧道已接管（无需 frpc，无需额外端口）:")
    log(f"   云端门户: {cfg.normalized_server_url()}/")
    log(f"   直达地址: {cfg.remote_web_url()}")
    return bool(web_ok)
