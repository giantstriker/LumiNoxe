"""
Headless SYSTEM-level background daemon for LumiNoxe (`LumiNoxeClient.exe --service`).

Runs in Windows Session 0 under NT AUTHORITY\\SYSTEM via Task Scheduler (`LumiNoxeBootService`),
working alongside Foundation Sunshine's `SunshineService` (`tools/sunshinesvc.exe`) so that:
  - Sunshine runs as SYSTEM inside the active console session (Winlogon lock screen, desktop, UAC)
  - moonlight-web + Embedded WSS Tunnel come online immediately at boot BEFORE Windows sign-in
  - Session 1 GUI (`LumiNoxeClient.exe`) cooperates seamlessly via `service_state.json` & reload flag
"""
from __future__ import annotations

import json
import os
import signal
import time
from pathlib import Path
from typing import Optional

from .config_store import ClientConfig, config_file_path, load_config
from .service_manager import (
    ManagedMoonlightWeb,
    SUNSHINE_SVC_NAME,
    cleanup_client_caches,
    ensure_web_firewall_rule,
    get_sunshine_ports,
    is_port_open,
    is_sunshine_service_installed,
    is_sunshine_service_running,
    run_hidden,
    service_reload_flag,
    service_state_path,
    service_stop_flag,
)
from .tunnel import EmbeddedTunnelClient


def _append_log(log_file: Path, msg: str) -> None:
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n"
    try:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        with open(log_file, "a", encoding="utf-8", errors="replace") as f:
            f.write(line)
    except Exception:
        pass


def _write_state(
    cfg: ClientConfig,
    tunnel_ok: bool,
    tunnel_detail: str,
    web_running: bool,
) -> None:
    sp = service_state_path(cfg)
    payload = {
        "pid": os.getpid(),
        "ts": time.time(),
        "mode": "system",
        "tunnel_ok": bool(tunnel_ok),
        "tunnel_detail": str(tunnel_detail or ""),
        "web_running": bool(web_running),
        "web_port": int(cfg.web_port),
    }
    try:
        sp.parent.mkdir(parents=True, exist_ok=True)
        tmp = sp.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        tmp.replace(sp)
    except Exception:
        pass


def _clear_state(cfg: ClientConfig) -> None:
    try:
        sp = service_state_path(cfg)
        if sp.exists():
            sp.unlink()
    except Exception:
        pass


def _ensure_sunshine_service(log_fn) -> None:
    if is_sunshine_service_installed() and not is_sunshine_service_running():
        log_fn(f"正在拉起 {SUNSHINE_SVC_NAME} (SYSTEM)...")
        run_hidden(["sc.exe", "start", SUNSHINE_SVC_NAME], timeout=15)


def web_restart_backoff(failures: int) -> float:
    """Exponential backoff (2s -> 4s -> 8s -> 16s -> 32s -> 60s) when moonlight-web fails to bind."""
    return float(min(60, 2 ** min(max(1, int(failures)), 6)))


def plan_reload(old_cfg: ClientConfig, new_cfg: ClientConfig) -> set[str]:
    """Classify config edits so UI-only changes restart nothing and server/token edits only reconnect the tunnel."""
    old_mode = str(getattr(old_cfg, "client_mode", "hub") or "hub").lower()
    new_mode = str(getattr(new_cfg, "client_mode", "hub") or "hub").lower()
    if old_mode != new_mode:
        if new_mode == "direct":
            return {"stop_hub_stack"}
        return {"restart_web", "restart_tunnel"}
    if new_mode == "direct":
        return set()
    if str(old_cfg.install_dir) != str(new_cfg.install_dir) or int(old_cfg.web_port) != int(new_cfg.web_port):
        return {"restart_web", "restart_tunnel"}
    tunnel_tuple_old = (
        old_cfg.normalized_server_url(),
        old_cfg.join_token.strip(),
        old_cfg.client_id,
        old_cfg.display_name.strip(),
        old_cfg.sunshine_user.strip(),
        old_cfg.sunshine_pass,
        bool(old_cfg.insecure_tls),
        bool(old_cfg.disable_system_proxy),
    )
    tunnel_tuple_new = (
        new_cfg.normalized_server_url(),
        new_cfg.join_token.strip(),
        new_cfg.client_id,
        new_cfg.display_name.strip(),
        new_cfg.sunshine_user.strip(),
        new_cfg.sunshine_pass,
        bool(new_cfg.insecure_tls),
        bool(new_cfg.disable_system_proxy),
    )
    if tunnel_tuple_old != tunnel_tuple_new:
        return {"restart_tunnel"}
    return set()


def run_system_service() -> int:
    cfg = load_config()
    log_file = cfg.logs_dir() / "service-daemon.log"

    def log(msg: str) -> None:
        _append_log(log_file, msg)

    log("=== LumiNoxe SYSTEM Boot Service starting ===")
    log(f"PID={os.getpid()}, config={config_file_path()}, install_dir={cfg.install_dir}")

    # Remove stale stop/reload flags from previous runs
    for flg in (service_stop_flag(cfg), service_reload_flag(cfg)):
        try:
            if flg.exists():
                flg.unlink()
        except Exception:
            pass

    stop_requested = {"flag": False}

    def _on_sig(_signum, _frame):
        stop_requested["flag"] = True

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _on_sig)
        except Exception:
            pass

    web_mgr = ManagedMoonlightWeb()
    tunnel: Optional[EmbeddedTunnelClient] = None
    tunnel_state = {"ok": False, "detail": "启动中 (SYSTEM)..."}
    cfg_path = config_file_path()
    last_cfg_mtime = cfg_path.stat().st_mtime if cfg_path.exists() else 0.0
    last_cleanup = time.time()
    last_sun_check = time.time()
    web_failures = 0
    next_web_retry_at = 0.0
    web_healthy_since = 0.0

    def _restart_tunnel_only(cur_cfg: ClientConfig) -> None:
        nonlocal tunnel
        if tunnel is not None:
            try:
                tunnel.stop()
            except Exception:
                pass
            tunnel = None

        if cur_cfg.normalized_server_url() and cur_cfg.join_token.strip():
            _, sun_web_port = get_sunshine_ports(cur_cfg)
            tunnel_state["ok"] = False
            tunnel_state["detail"] = "连接中 (SYSTEM)..."

            def _on_status(ok: bool, detail: str) -> None:
                tunnel_state["ok"] = ok
                tunnel_state["detail"] = f"{detail} [SYSTEM]" if detail else ("在线 [SYSTEM]" if ok else "离线 [SYSTEM]")
                _write_state(cur_cfg, ok, tunnel_state["detail"], is_port_open("127.0.0.1", cur_cfg.web_port))

            tunnel = EmbeddedTunnelClient(
                server_url=cur_cfg.normalized_server_url(),
                join_token=cur_cfg.join_token.strip(),
                client_id=cur_cfg.client_id,
                display_name=cur_cfg.display_name.strip(),
                local_port=int(cur_cfg.web_port),
                local_sunshine_port=int(sun_web_port),
                sunshine_user=cur_cfg.sunshine_user.strip(),
                sunshine_pass=cur_cfg.sunshine_pass,
                insecure_tls=cur_cfg.insecure_tls,
                disable_system_proxy=cur_cfg.disable_system_proxy,
                node_id=cur_cfg.assigned.node_id,
                log=log,
                on_status=_on_status,
            )
            tunnel.start()
        else:
            tunnel_state["ok"] = False
            tunnel_state["detail"] = "等待配置服务端与密钥 [SYSTEM]"
            log("[提示] 尚未配置服务端地址或密钥，等待配置更新...")

    def _stop_hub_stack(cur_cfg: ClientConfig) -> None:
        nonlocal tunnel
        if tunnel is not None:
            try:
                tunnel.stop()
            except Exception:
                pass
            tunnel = None
        try:
            web_mgr.stop(cur_cfg, log)
        except Exception:
            pass
        tunnel_state["ok"] = False
        tunnel_state["detail"] = "Direct 直连模式已接管 (Hub 已挂起) [SYSTEM]"

    def _start_stack(cur_cfg: ClientConfig) -> None:
        _ensure_sunshine_service(log)
        if str(getattr(cur_cfg, "client_mode", "hub") or "hub").lower() == "direct":
            _stop_hub_stack(cur_cfg)
            log("当前处于 Direct 直连模式，跳过 Hub 隧道与 Web 启动 [SYSTEM]")
            return
        ensure_web_firewall_rule(cur_cfg, log, prompt_uac=False)
        if cur_cfg.moonlight_dir().joinpath("web-server.exe").exists():
            web_mgr.start(cur_cfg, log)
        else:
            log(f"[警告] 未找到 web-server.exe: {cur_cfg.moonlight_dir()}")
        _restart_tunnel_only(cur_cfg)

    try:
        cleanup_client_caches(cfg, log)
        _start_stack(cfg)
        _write_state(cfg, tunnel_state["ok"], tunnel_state["detail"], is_port_open("127.0.0.1", cfg.web_port))

        while not stop_requested["flag"]:
            time.sleep(2.0)

            # Check explicit stop flag
            st_flg = service_stop_flag(cfg)
            if st_flg.exists():
                log("收到停止信号 (service_stop.flag)，准备优雅退出...")
                try:
                    st_flg.unlink()
                except Exception:
                    pass
                break

            # Check explicit reload flag OR classify config change (UI-only -> no-op; tunnel-only -> keep web-server alive!)
            reload_actions: set[str] = set()
            rl_flg = service_reload_flag(cfg)
            if rl_flg.exists():
                reload_actions.update({"restart_web", "restart_tunnel"})
                try:
                    rl_flg.unlink()
                except Exception:
                    pass
            cur_mtime = cfg_path.stat().st_mtime if cfg_path.exists() else 0.0
            if cur_mtime > last_cfg_mtime + 0.01:
                last_cfg_mtime = cur_mtime
                new_cfg = load_config()
                reload_actions.update(plan_reload(cfg, new_cfg))
                cfg = new_cfg

            is_direct = str(getattr(cfg, "client_mode", "hub") or "hub").lower() == "direct"
            if "stop_hub_stack" in reload_actions or is_direct:
                if "stop_hub_stack" in reload_actions:
                    log("检测到切换为 Direct 直连模式，停止 Hub 隧道与 moonlight-web [SYSTEM]...")
                    _stop_hub_stack(cfg)
            elif "restart_web" in reload_actions:
                log("检测到本地 Web 端口/目录或显式重载请求，正在重载 moonlight-web 与内置隧道...")
                cfg = load_config()
                web_failures = 0
                next_web_retry_at = 0.0
                _start_stack(cfg)
            elif "restart_tunnel" in reload_actions:
                log("检测到隧道连接参数更新，仅平滑重连内置隧道 (保持 moonlight-web 不断开)...")
                _restart_tunnel_only(cfg)

            # Supervise moonlight-web with exponential backoff if it unexpectedly stopped
            now = time.time()
            web_alive = is_port_open("127.0.0.1", cfg.web_port)
            if is_direct:
                web_alive = False
            elif web_alive:
                if web_healthy_since <= 0.0:
                    web_healthy_since = now
                elif web_failures > 0 and (now - web_healthy_since) >= 30.0:
                    web_failures = 0
            else:
                web_healthy_since = 0.0
                if now >= next_web_retry_at and cfg.moonlight_dir().joinpath("web-server.exe").exists():
                    log("[守护] 检测到 moonlight-web 未监听，正在自动拉起...")
                    web_mgr.start(cfg, log)
                    web_alive = is_port_open("127.0.0.1", cfg.web_port)
                    now = time.time()
                    if web_alive:
                        web_healthy_since = now
                        next_web_retry_at = now + 2.0
                    else:
                        web_failures += 1
                        delay = web_restart_backoff(web_failures)
                        next_web_retry_at = now + delay
                        log(f"[守护] moonlight-web 暂未就绪 (连续失败 {web_failures} 次，{int(delay)}s 后退避重试)")
            if now - last_sun_check > 30.0:
                last_sun_check = now
                _ensure_sunshine_service(log)

            # Periodic cache cleanup every 6 hours
            if now - last_cleanup > 6 * 3600:
                last_cleanup = now
                cleanup_client_caches(cfg, log)

            _write_state(cfg, tunnel_state["ok"], tunnel_state["detail"], web_alive)
    finally:
        log("正在停止 SYSTEM 后台服务托管的隧道与 moonlight-web...")
        if tunnel is not None:
            try:
                tunnel.stop()
            except Exception:
                pass
        try:
            web_mgr.stop(cfg, log)
        except Exception:
            pass
        _clear_state(cfg)
        log("=== LumiNoxe SYSTEM Boot Service stopped ===")
    return 0
