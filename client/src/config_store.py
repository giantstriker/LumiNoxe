from __future__ import annotations

import base64
import ctypes
import json
import os
import socket
import sys
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

from .i18n import active_lang, tr


class _DPAPIBlob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("ptr", ctypes.c_void_p)]


def dpapi_protect(data: bytes, decrypt: bool = False, *, local_machine: bool = False) -> bytes:
    """Protect or unprotect bytes via Windows DPAPI (zero overhead outside config load/save)."""
    if os.name != "nt":
        return data
    api = ctypes.windll.crypt32
    fn = api.CryptUnprotectData if decrypt else api.CryptProtectData
    buf = ctypes.create_string_buffer(data)
    src = _DPAPIBlob(len(data), ctypes.addressof(buf))
    out = _DPAPIBlob()
    flags = 0x1 | (0x4 if (local_machine and not decrypt) else 0x0)
    if not fn(ctypes.byref(src), None, None, None, None, flags, ctypes.byref(out)):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(out.ptr, out.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(out.ptr))


def app_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def default_hostname() -> str:
    try:
        return socket.gethostname() or "my-pc"
    except Exception:
        return "my-pc"


def evaluate_password_strength(password: str) -> tuple[bool, int, str, bool, bool, bool]:
    """
    Validate & score password strength.
    Policy: >= 8 chars with at least one uppercase (A-Z) and one lowercase (a-z) letter.
    Returns (policy_ok, score_0_to_4, level_i18n_key, has_len, has_upper, has_lower).
    """
    pw = password or ""
    has_len = len(pw) >= 8
    has_upper = any("A" <= ch <= "Z" for ch in pw)
    has_lower = any("a" <= ch <= "z" for ch in pw)
    has_digit = any("0" <= ch <= "9" for ch in pw)
    has_sym = any(not ch.isalnum() for ch in pw)
    ok = has_len and has_upper and has_lower
    if not pw:
        return False, 0, "pw_str_empty", False, False, False
    if not ok:
        return False, 1, "pw_str_weak", has_len, has_upper, has_lower
    if len(pw) >= 12 and has_digit and has_sym:
        return True, 4, "pw_str_very_strong", has_len, has_upper, has_lower
    if len(pw) >= 12 or (has_digit and has_sym) or (len(pw) >= 10 and (has_digit or has_sym)):
        return True, 3, "pw_str_strong", has_len, has_upper, has_lower
    return True, 2, "pw_str_medium", has_len, has_upper, has_lower


@dataclass
class AssignedBundle:
    """Parameters dynamically assigned by LumiNoxe-Server Hub on token verification."""
    node_id: str = ""
    url_prefix: str = ""
    turn_host: str = ""
    turn_port: int = 3478
    turn_user: str = ""
    turn_pass: str = ""


@dataclass
class ClientConfig:
    client_id: str = field(default_factory=lambda: uuid.uuid4().hex[:16])

    # Working mode: "hub" (cloud Hub + relay fallback) | "direct" (serverless P2P)
    client_mode: str = "hub"

    # Essential inputs (token-only verification; account registration lives on web)
    server_url: str = ""
    join_token: str = ""
    display_name: str = field(default_factory=default_hostname)
    mw_user: str = ""
    mw_pass: str = ""
    sunshine_user: str = ""
    sunshine_pass: str = ""

    # Advanced options (hidden by default)
    install_dir: str = field(default_factory=lambda: str(app_base_dir()))
    web_port: int = 8090
    register_autostart: bool = True
    system_boot_service: bool = False
    disable_system_proxy: bool = True
    auto_pair: bool = True
    update_sunshine_creds: bool = True
    reset_mw_data: bool = False
    insecure_tls: bool = False
    language: str = ""

    assigned: AssignedBundle = field(default_factory=AssignedBundle)

    def normalized_server_url(self) -> str:
        u = (self.server_url or "").strip().rstrip("/")
        if u and not u.startswith(("http://", "https://")):
            u = "https://" + u
        return u

    def runtime_dir(self) -> Path:
        return Path(self.install_dir) / ".runtime"

    def sunshine_dir(self) -> Path:
        return self.runtime_dir() / "sunshine"

    def sunshine_exe(self) -> Path:
        return self.sunshine_dir() / "sunshine.exe"

    def sunshine_conf(self) -> Path:
        return self.sunshine_dir() / "config" / "sunshine.conf"

    def moonlight_dir(self) -> Path:
        return self.runtime_dir() / "moonlight-web" / "package"

    def logs_dir(self) -> Path:
        return self.runtime_dir() / "logs"

    def local_web_url(self) -> str:
        pref = self.assigned.url_prefix.rstrip("/") if self.assigned.url_prefix else ""
        return f"http://localhost:{int(self.web_port)}{pref}/"

    def remote_web_url(self) -> str:
        base = self.normalized_server_url()
        pref = self.assigned.url_prefix.rstrip("/") if self.assigned.url_prefix else ""
        return f"{base}{pref}/" if base else ""

    def validate(self) -> Optional[str]:
        lang = active_lang(self.language)
        if not self.normalized_server_url():
            return tr(lang, "val_server")
        if not self.join_token.strip():
            return tr(lang, "val_token")
        if not self.display_name.strip():
            return tr(lang, "val_disp")
        if not (1 <= int(self.web_port) <= 65535):
            return tr(lang, "val_port_range")
        if int(self.web_port) == 8080:
            return tr(lang, "val_port_8080")
        if self.auto_pair or self.update_sunshine_creds:
            if not self.sunshine_user.strip() or not self.sunshine_pass:
                return tr(lang, "val_sun")
            ok, *_ = evaluate_password_strength(self.sunshine_pass)
            if not ok:
                return tr(lang, "val_sun_pw_policy")
        elif self.sunshine_pass:
            ok, *_ = evaluate_password_strength(self.sunshine_pass)
            if not ok:
                return tr(lang, "val_sun_pw_policy")
        return None


def config_file_path() -> Path:
    return app_base_dir() / "luminoxe_client.json"


def secrets_file_path() -> Path:
    return config_file_path().with_name("luminoxe_secrets.dpapi")


def _load_encrypted_secrets(sp: Path) -> dict[str, str]:
    if not sp.is_file():
        return {}
    try:
        raw = dpapi_protect(sp.read_bytes(), decrypt=True)
        obj = json.loads(raw.decode("utf-8"))
        return {str(k): str(v) for k, v in obj.items()} if isinstance(obj, dict) else {}
    except Exception:
        return {}


def _save_encrypted_secrets(sp: Path, secrets_map: dict[str, str]) -> None:
    payload = json.dumps(secrets_map, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    try:
        blob = dpapi_protect(payload, decrypt=False, local_machine=True)
    except Exception:
        blob = dpapi_protect(payload, decrypt=False, local_machine=False)
    tmp = sp.with_suffix(".dpapi.tmp")
    tmp.write_bytes(blob)
    os.replace(tmp, sp)


def _legacy_config_file_paths() -> list[Path]:
    base = app_base_dir()
    return [base / "luminaplay_client.json", base / "remoteplay_client.json"]


def _parse_config_file(path: Path) -> ClientConfig | None:
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(raw, dict):
            return None
        assigned_raw = raw.pop("assigned", {}) or {}
        valid = {k: v for k, v in raw.items() if k in ClientConfig.__dataclass_fields__}
        a_valid = {k: v for k, v in assigned_raw.items() if k in AssignedBundle.__dataclass_fields__}
        cfg = ClientConfig(**valid)
        cfg.assigned = AssignedBundle(**a_valid)
        return cfg
    except Exception:
        return None


def load_config() -> ClientConfig:
    p = config_file_path()
    bak = p.with_suffix(".json.bak")
    candidates: list[tuple[Path, bool]] = [(p, False), (bak, False)]
    for cand in _legacy_config_file_paths():
        candidates.append((cand, True))

    for src, is_legacy in candidates:
        if not src.exists():
            continue
        cfg = _parse_config_file(src)
        if cfg is not None:
            sec = _load_encrypted_secrets(secrets_file_path())
            migrated_plain = False
            if sec:
                if sec.get("join_token") and not cfg.join_token:
                    cfg.join_token = sec["join_token"]
                if sec.get("mw_pass") and not cfg.mw_pass:
                    cfg.mw_pass = sec["mw_pass"]
                if sec.get("sunshine_pass") and not cfg.sunshine_pass:
                    cfg.sunshine_pass = sec["sunshine_pass"]
                if sec.get("turn_pass") and not cfg.assigned.turn_pass:
                    cfg.assigned.turn_pass = sec["turn_pass"]
            elif any((cfg.join_token, cfg.mw_pass, cfg.sunshine_pass, cfg.assigned.turn_pass)):
                migrated_plain = True
            if is_legacy or migrated_plain:
                if is_legacy:
                    cfg.install_dir = str(app_base_dir())
                try:
                    save_config(cfg)
                except Exception:
                    pass
            return cfg
    return ClientConfig()


def save_config(cfg: ClientConfig) -> Path:
    p = config_file_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    secrets_map = {
        "join_token": cfg.join_token or "",
        "mw_pass": cfg.mw_pass or "",
        "sunshine_pass": cfg.sunshine_pass or "",
        "turn_pass": cfg.assigned.turn_pass or "",
    }
    dpapi_saved = False
    try:
        _save_encrypted_secrets(secrets_file_path(), secrets_map)
        dpapi_saved = True
    except Exception:
        dpapi_saved = False

    data = asdict(cfg)
    data["reset_mw_data"] = False
    if dpapi_saved and os.name == "nt":
        # Strip plaintext credentials from JSON once safely persisted in DPAPI
        data["join_token"] = ""
        data["mw_pass"] = ""
        data["sunshine_pass"] = ""
        if isinstance(data.get("assigned"), dict):
            data["assigned"]["turn_pass"] = ""
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    # Keep a .bak copy of the previous valid config and atomically swap via .tmp
    if p.exists() and _parse_config_file(p) is not None:
        try:
            bak = p.with_suffix(".json.bak")
            bak.write_bytes(p.read_bytes())
        except Exception:
            pass
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(payload, encoding="utf-8")
    os.replace(tmp, p)
    return p
