"""
Single-container supervisor for LumiNoxe Server.
Runs both `coturn` (`turnserver`) and `luminoxe-hub` (`app.py`) in one container,
forwarding signals cleanly and tagging every log line with [coturn] or [hub].
"""
from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path


def _emit(prefix: str, line: str) -> None:
    sys.stdout.write(f"[{prefix}] {line.rstrip()}\n")
    sys.stdout.flush()


def _pump(prefix: str, stream) -> None:
    try:
        for raw in iter(stream.readline, ""):
            if not raw:
                break
            _emit(prefix, raw)
    except Exception:
        pass
    finally:
        try:
            stream.close()
        except Exception:
            pass


def _detect_primary_ipv4(fallback_target: str = "1.1.1.1") -> str:
    """Return the primary non-loopback host IPv4 used for outbound routing (avoids Docker bridges)."""
    env_ip = (os.environ.get("TURN_RELAY_IP") or "").strip()
    if env_ip:
        return env_ip
    for target in (fallback_target, "1.1.1.1", "8.8.8.8"):
        if not target:
            continue
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect((target, 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
        except Exception:
            pass
        finally:
            try:
                s.close()
            except Exception:
                pass
    return ""


def _resolve_coturn_conf() -> Path:
    custom = Path("/etc/luminoxe/turnserver.conf")
    if custom.is_file():
        _emit("coturn", f"Using host-mounted custom config: {custom}")
        return custom

    public_host = (os.environ.get("PUBLIC_HOST") or "").strip()
    if not public_host:
        _emit("coturn", "ERROR: PUBLIC_HOST must be set in .env (your server public IP).")
        sys.exit(1)

    turn_port = os.environ.get("TURN_PORT", "43478").strip()
    turn_realm = os.environ.get("TURN_REALM", "luminoxe").strip()
    turn_user = os.environ.get("TURN_USER", "luminoxe").strip()
    turn_pass = os.environ.get("TURN_PASS", "").strip()
    turn_min = os.environ.get("TURN_MIN_PORT", "49160").strip()
    turn_max = os.environ.get("TURN_MAX_PORT", "49359").strip()
    turn_auth_secret = os.environ.get("TURN_AUTH_SECRET", "").strip()
    turns_tls_port = os.environ.get("TURNS_TLS_PORT", "").strip()
    turns_cert = os.environ.get("TURNS_CERT", "").strip()
    turns_pkey = os.environ.get("TURNS_PKEY", "").strip()
    relay_ip = _detect_primary_ipv4(public_host)

    lines = [
        f"listening-port={turn_port}",
    ]
    if relay_ip:
        lines.append(f"relay-ip={relay_ip}")
        lines.append(f"external-ip={public_host}/{relay_ip}")
        _emit("coturn", f"Bound explicit relay-ip={relay_ip} (external-ip={public_host}/{relay_ip})")
    else:
        lines.append(f"external-ip={public_host}")
    lines.extend(
        [
            f"realm={turn_realm}",
            "fingerprint",
        ]
    )
    if turn_auth_secret:
        lines.extend(["use-auth-secret", f"static-auth-secret={turn_auth_secret}"])
        _emit("coturn", "Enabled time-limited TURN REST credentials (use-auth-secret)")
    else:
        lines.extend(["lt-cred-mech", f"user={turn_user}:{turn_pass}"])
    if turns_tls_port and turns_cert and turns_pkey and Path(turns_cert).is_file() and Path(turns_pkey).is_file():
        lines.extend(
            [
                f"tls-listening-port={turns_tls_port}",
                f"cert={turns_cert}",
                f"pkey={turns_pkey}",
            ]
        )
        _emit("coturn", f"Enabled TURNS TLS listener on port {turns_tls_port}")
    lines.extend(
        [
            f"min-port={turn_min}",
            f"max-port={turn_max}",
            "no-multicast-peers",
            "no-cli",
            "total-quota=100",
        ]
    )
    conf = "\n".join(lines) + "\n"
    conf_path = Path("/tmp/turnserver.conf")
    conf_path.write_text(conf, encoding="utf-8")
    return conf_path


def main() -> int:
    enable_coturn = (os.environ.get("ENABLE_COTURN", "true").strip().lower() not in ("0", "false", "no"))
    procs: list[tuple[str, subprocess.Popen]] = []
    shutting_down = {"flag": False}

    def _shutdown(signum=None, _frame=None) -> None:
        if shutting_down["flag"]:
            return
        shutting_down["flag"] = True
        _emit("init", f"Received signal {signum}, stopping services...")
        for name, p in reversed(procs):
            if p.poll() is None:
                try:
                    p.terminate()
                except Exception:
                    pass
        deadline = time.time() + 5.0
        for name, p in reversed(procs):
            rem = max(0.1, deadline - time.time())
            try:
                p.wait(timeout=rem)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)

    if enable_coturn:
        conf_path = _resolve_coturn_conf()
        _emit("init", f"Starting coturn (port={os.environ.get('TURN_PORT', '43478')}, relay={os.environ.get('TURN_MIN_PORT', '49160')}-{os.environ.get('TURN_MAX_PORT', '49359')}/udp)...")
        p_turn = subprocess.Popen(
            ["turnserver", "-c", str(conf_path), "--log-file=stdout"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        procs.append(("coturn", p_turn))
        threading.Thread(target=_pump, args=("coturn", p_turn.stdout), daemon=True).start()

    _emit("init", f"Starting luminoxe-hub ({os.environ.get('HUB_LISTEN_HOST', '127.0.0.1')}:{os.environ.get('HUB_LISTEN_PORT', '18000')})...")
    p_hub = subprocess.Popen(
        [sys.executable, "/app/app.py"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    procs.append(("hub", p_hub))
    threading.Thread(target=_pump, args=("hub", p_hub.stdout), daemon=True).start()

    exit_code = 0
    while not shutting_down["flag"]:
        for name, p in procs:
            rc = p.poll()
            if rc is not None:
                _emit("init", f"Process [{name}] exited unexpectedly with code {rc}; shutting down container.")
                exit_code = rc if rc != 0 else 1
                _shutdown("child-exit")
                break
        if not shutting_down["flag"]:
            time.sleep(0.5)

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
