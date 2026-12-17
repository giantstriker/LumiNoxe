from __future__ import annotations

import asyncio
import base64
import ctypes
from ctypes import wintypes
import hashlib
import hmac
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import socket
import ssl
import struct
import threading
import time
from typing import Any, Callable, Optional

import aiohttp
from aiohttp import WSMsgType, web

from . import __version__
from .config_store import app_base_dir
from .gyro_bridge import LocalGyroBridge
from .net_traversal import (
    AggressiveP2PManager,
    DEFAULT_WEBRTC_PORT_MAX,
    DEFAULT_WEBRTC_PORT_MIN,
    IPv6UdpBridgeManager,
    P2PProbeResponder,
    PortMapper,
    compute_network_fingerprint,
    parse_browser_cands_header,
    probe_network_profile,
)
from .ota_updater import (
    OTA_SCHEMA,
    confirm_ota_healthy,
    export_client_ota_bundle,
    get_effective_ota_rev,
    restart_client_preserving_elevation,
    stage_and_activate_ota_bundle,
)
from .overlay_bundle import (
    PLUGIN_SCHEMA,
    apply_overlay_bundle,
    export_overlay_bundle,
    get_installed_overlay_rev,
    resolve_moonlight_static_dir,
)

KIND_HTTP_CHUNK = 0x01
KIND_WS_BIN = 0x02
KIND_WS_TEXT = 0x03


def pack_frame(kind: int, sid: str, payload: bytes) -> bytes:
    sb = sid.encode("ascii")
    return bytes([kind]) + len(sb).to_bytes(2, "big") + sb + payload


def unpack_frame(data: bytes) -> tuple[int, str, bytes]:
    if len(data) < 3:
        raise ValueError("frame too short")
    kind = data[0]
    slen = int.from_bytes(data[1:3], "big")
    sid = data[3 : 3 + slen].decode("ascii")
    return kind, sid, data[3 + slen :]


def detect_lan_ipv4() -> str:
    """Return the host's primary physical RFC1918 LAN IPv4 (skips Clash/Sing-box 198.18.x.x & 100.64.x.x TUNs)."""
    tun_bench = ipaddress.ip_network("198.18.0.0/15")
    cgnat_net = ipaddress.ip_network("100.64.0.0/10")
    rfc_192 = ipaddress.ip_network("192.168.0.0/16")
    rfc_10 = ipaddress.ip_network("10.0.0.0/8")
    rfc_172 = ipaddress.ip_network("172.16.0.0/12")

    def _is_valid_lan(ip_str: str) -> bool:
        try:
            addr = ipaddress.IPv4Address(ip_str)
            if addr in tun_bench or addr in cgnat_net or addr.is_loopback or addr.is_link_local or addr.is_unspecified:
                return False
            return (addr in rfc_192) or (addr in rfc_10) or (addr in rfc_172)
        except Exception:
            return False

    for probe in (("223.5.5.5", 53), ("8.8.8.8", 53)):
        s = None
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(0.2)
            s.connect(probe)
            cand = s.getsockname()[0]
            if _is_valid_lan(cand):
                return cand
        except Exception:
            pass
        finally:
            if s is not None:
                try:
                    s.close()
                except Exception:
                    pass

    candidates: list[str] = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            cand = str(info[4][0])
            if _is_valid_lan(cand) and cand not in candidates:
                candidates.append(cand)
    except Exception:
        pass
    for prefix in ("192.168.", "10.", "172."):
        for c in candidates:
            if c.startswith(prefix):
                return c
    return candidates[0] if candidates else ""


def _stun_mapped_addr(sock: socket.socket, host: str, port: int) -> tuple[str, int] | None:
    """Send a single RFC 5389 STUN Binding Request and parse XOR-MAPPED-ADDRESS / MAPPED-ADDRESS."""
    try:
        addrs = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_DGRAM)
        if not addrs:
            return None
        dst = addrs[0][4]
        magic = 0x2112A442
        txid = os.urandom(12)
        req = struct.pack("!HHI12s", 0x0001, 0, magic, txid)
        sock.sendto(req, dst)
        data, _ = sock.recvfrom(1024)
        if len(data) < 20:
            return None
        mtype, mlen, rmagic, rtx = struct.unpack("!HHI12s", data[:20])
        if mtype != 0x0101 or rmagic != magic or rtx != txid:
            return None
        off = 20
        end = min(len(data), 20 + mlen)
        while off + 4 <= end:
            atype, alen = struct.unpack("!HH", data[off : off + 4])
            off += 4
            if off + alen > end:
                break
            aval = data[off : off + alen]
            off += (alen + 3) & ~3
            if atype == 0x0020 and alen >= 8 and aval[1] == 0x01:  # XOR-MAPPED-ADDRESS (IPv4)
                xport = struct.unpack("!H", aval[2:4])[0] ^ (magic >> 16)
                xip = struct.unpack("!I", aval[4:8])[0] ^ magic
                return socket.inet_ntoa(struct.pack("!I", xip)), xport
            if atype == 0x0001 and alen >= 8 and aval[1] == 0x01:  # MAPPED-ADDRESS (IPv4)
                mport = struct.unpack("!H", aval[2:4])[0]
                return socket.inet_ntoa(aval[4:8]), mport
    except Exception:
        return None
    return None


def detect_has_global_ipv6() -> bool:
    """Return True if this host has at least one globally routable IPv6 address (2000::/3)."""
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET6):
            addr = info[4][0].split("%", 1)[0]
            if ipaddress.IPv6Address(addr).is_global:
                return True
    except Exception:
        pass
    return False


def detect_nat_type() -> str:
    """Lightweight RFC 5389 dual-STUN NAT probe: 'open' | 'cone' | 'symmetric' | 'blocked' | 'unknown'."""
    servers = (
        ("stun.miwifi.com", 3478),
        ("stun.cloudflare.com", 3478),
        ("stun.l.google.com", 19302),
        ("stun1.l.google.com", 19302),
    )
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.settimeout(1.2)
        s.bind(("0.0.0.0", 0))
        local_port = s.getsockname()[1]
        local_ip = detect_lan_ipv4()
        results: list[tuple[str, int]] = []
        for h, p in servers:
            res = _stun_mapped_addr(s, h, p)
            if res:
                results.append(res)
                if len(results) >= 2:
                    break
        if not results:
            return "blocked"
        ip1, port1 = results[0]
        if local_ip and ip1 == local_ip and port1 == local_port:
            return "open"
        if len(results) >= 2:
            ip2, port2 = results[1]
            if ip1 == ip2 and port1 == port2:
                return "cone"
            return "symmetric"
        return "unknown"
    except Exception:
        return "unknown"
    finally:
        try:
            s.close()
        except Exception:
            pass


def to_ws_url(server_url: str, path: str = "/lp-tunnel") -> str:
    u = server_url.strip().rstrip("/")
    if u.startswith("https://"):
        return "wss://" + u[len("https://") :] + path
    if u.startswith("http://"):
        return "ws://" + u[len("http://") :] + path
    return "wss://" + u + path


def _parse_bool(val: Any, default: bool = True) -> bool:
    if isinstance(val, bool):
        return val
    if val is None:
        return default
    s = str(val).strip().lower()
    if s in ("true", "1", "enabled", "yes", "on"):
        return True
    if s in ("false", "0", "disabled", "no", "off"):
        return False
    return default


def _parse_int(val: Any, default: int = 0) -> int:
    try:
        return int(float(val))
    except Exception:
        return default


def _is_lan_peer(ip_str: str) -> bool:
    if not ip_str:
        return False
    raw = ip_str.split("%", 1)[0].strip()
    if raw.startswith("::ffff:"):
        raw = raw[7:]
    try:
        addr = ipaddress.ip_address(raw)
        return bool(addr.is_private or addr.is_loopback or addr.is_link_local)
    except Exception:
        return False


SELF_BEACON_PORT = 47999
_ICE_CAND_RE = re.compile(
    r"candidate:\S+\s+\d+\s+\S+\s+\d+\s+([0-9a-fA-F:.]+)\s+\d+\s+typ\s+(\S+)",
    re.IGNORECASE,
)


def _normalize_ip(ip_str: str) -> str:
    raw = (ip_str or "").strip().strip("[]").split("%", 1)[0]
    if raw.lower().startswith("::ffff:"):
        raw = raw[7:]
    try:
        return str(ipaddress.ip_address(raw))
    except Exception:
        return ""


def collect_own_ips() -> set[str]:
    """Collect loopback + all local interface IPv4/IPv6 addresses of this host."""
    ips: set[str] = {"127.0.0.1", "::1"}
    lan = _normalize_ip(detect_lan_ipv4())
    if lan:
        ips.add(lan)
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None):
            norm = _normalize_ip(str(info[4][0]))
            if norm and norm not in ("0.0.0.0", "::"):
                ips.add(norm)
    except Exception:
        pass
    return ips


def is_own_host_ip(ip_str: str, own_ips: set[str] | None = None) -> bool:
    norm = _normalize_ip(ip_str)
    if not norm:
        return False
    try:
        if ipaddress.ip_address(norm).is_loopback:
            return True
    except Exception:
        pass
    pool = own_ips if own_ips is not None else collect_own_ips()
    return norm in pool


def sdp_contains_own_host_candidate(body: bytes | str, own_ips: set[str] | None = None) -> bool:
    """Return True if a WebRTC SDP offer or Trickle ICE fragment advertises this host's own IP as a host candidate."""
    if not body:
        return False
    txt = body.decode("utf-8", errors="ignore") if isinstance(body, (bytes, bytearray)) else str(body)
    pool = own_ips if own_ips is not None else collect_own_ips()
    for m in _ICE_CAND_RE.finditer(txt):
        cand_ip, cand_typ = m.group(1), m.group(2).lower()
        if cand_typ != "host":
            continue
        if is_own_host_ip(cand_ip, pool):
            return True
    return False


def _is_stream_path(path: str) -> bool:
    base = (path or "").split("?", 1)[0].rstrip("/").lower()
    return (
        base.endswith("/stream.html")
        or base == "/stream.html"
        or base.endswith("/api/host/stream/webrtc")
        or "/api/host/stream/webrtc/" in base
        or base.endswith("/api/host/stream/web_socket")
        or "/api/host/stream/web_socket/" in base
    )


class _WinImeLocker:
    """Force Windows foreground window IME into pure Alphanumeric/Direct Keyboard mode while Game Mode is active."""

    _WM_IME_CONTROL = 0x0283
    _WM_INPUTLANGCHANGEREQUEST = 0x0050
    _IMC_GETCONVERSIONMODE = 0x0001
    _IMC_SETCONVERSIONMODE = 0x0002
    _IMC_GETOPENSTATUS = 0x0005
    _IMC_SETOPENSTATUS = 0x0006
    _SMTO_ABORTIFHUNG = 0x0002
    _SPI_GETMOUSE = 0x0003
    _SPI_SETMOUSE = 0x0004
    _SPI_GETMOUSESPEED = 0x0070
    _SPI_SETMOUSESPEED = 0x0071

    def __init__(self) -> None:
        self._active = False
        self._deadline = 0.0
        self._neutralize_mouse = False
        self._saved: dict[int, tuple[int, int]] = {}
        self._saved_hkl: dict[int, int] = {}
        self._saved_mouse_speed: Optional[int] = None
        self._saved_mouse_params: Optional[tuple[int, int, int]] = None
        self._mouse_neutralized = False
        self._en_hkl: int = 0
        self._win_ready = False
        self._user32: Any = None
        self._imm32: Any = None
        if os.name == "nt":
            try:
                u32 = ctypes.windll.user32
                i32 = ctypes.windll.imm32
                u32.GetForegroundWindow.restype = wintypes.HWND
                u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
                u32.GetWindowThreadProcessId.restype = wintypes.DWORD
                u32.GetKeyboardLayout.argtypes = [wintypes.DWORD]
                u32.GetKeyboardLayout.restype = wintypes.HKL
                u32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
                u32.PostMessageW.restype = wintypes.BOOL
                i32.ImmGetDefaultIMEWnd.argtypes = [wintypes.HWND]
                i32.ImmGetDefaultIMEWnd.restype = wintypes.HWND
                u32.SendMessageTimeoutW.argtypes = [
                    wintypes.HWND,
                    wintypes.UINT,
                    wintypes.WPARAM,
                    wintypes.LPARAM,
                    wintypes.UINT,
                    wintypes.UINT,
                    ctypes.POINTER(ctypes.c_size_t),
                ]
                u32.SendMessageTimeoutW.restype = ctypes.c_size_t

                class _GUITHREADINFO(ctypes.Structure):
                    _fields_ = [
                        ("cbSize", wintypes.DWORD),
                        ("flags", wintypes.DWORD),
                        ("hwndActive", wintypes.HWND),
                        ("hwndFocus", wintypes.HWND),
                        ("hwndCapture", wintypes.HWND),
                        ("hwndMenuOwner", wintypes.HWND),
                        ("hwndMoveSize", wintypes.HWND),
                        ("hwndCaret", wintypes.HWND),
                        ("rcCaret", wintypes.RECT),
                    ]

                self._GUITHREADINFO = _GUITHREADINFO
                u32.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(_GUITHREADINFO)]
                u32.GetGUIThreadInfo.restype = wintypes.BOOL
                u32.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]
                u32.SystemParametersInfoW.restype = wintypes.BOOL
                # Detect if an English (0x0409) layout is already installed on this host (never adds unwanted layouts)
                try:
                    n = int(u32.GetKeyboardLayoutList(0, None) or 0)
                    if n > 0:
                        buf = (wintypes.HKL * n)()
                        u32.GetKeyboardLayoutList(n, buf)
                        for hkl in buf:
                            hv = int(hkl or 0)
                            if (hv & 0xFFFF) == 0x0409:
                                self._en_hkl = hv
                                break
                except Exception:
                    pass
                self._user32 = u32
                self._imm32 = i32
                self._win_ready = True
            except Exception:
                self._win_ready = False

    def _ime_ctrl(self, ime_hwnd: int, cmd: int, lparam: int = 0) -> tuple[bool, int]:
        if not self._win_ready or not ime_hwnd:
            return False, 0
        try:
            res = ctypes.c_size_t(0)
            ok = self._user32.SendMessageTimeoutW(
                ime_hwnd,
                self._WM_IME_CONTROL,
                cmd,
                lparam,
                self._SMTO_ABORTIFHUNG,
                100,
                ctypes.byref(res),
            )
            return bool(ok), int(res.value)
        except Exception:
            return False, 0

    def _target_ime_hwnds(self) -> list[int]:
        if not self._win_ready:
            return []
        hwnds: list[int] = []
        try:
            fg = int(self._user32.GetForegroundWindow() or 0)
            if fg:
                hwnds.append(fg)
                pid = wintypes.DWORD(0)
                tid = int(self._user32.GetWindowThreadProcessId(fg, ctypes.byref(pid)) or 0)
                if tid:
                    gti = self._GUITHREADINFO()
                    gti.cbSize = ctypes.sizeof(self._GUITHREADINFO)
                    if self._user32.GetGUIThreadInfo(tid, ctypes.byref(gti)):
                        foc = int(gti.hwndFocus or 0)
                        if foc and foc not in hwnds:
                            hwnds.append(foc)
        except Exception:
            pass
        ime_list: list[int] = []
        for h in hwnds:
            try:
                ih = int(self._imm32.ImmGetDefaultIMEWnd(h) or 0)
                if ih and ih not in ime_list:
                    ime_list.append(ih)
            except Exception:
                pass
        return ime_list

    def enforce_once(self) -> None:
        if not self._win_ready:
            return
        # If an English (US) keyboard layout is installed, switch foreground window directly to it (zero IME!)
        if self._en_hkl:
            try:
                fg = int(self._user32.GetForegroundWindow() or 0)
                if fg:
                    pid = wintypes.DWORD(0)
                    tid = int(self._user32.GetWindowThreadProcessId(fg, ctypes.byref(pid)) or 0)
                    if tid:
                        cur_hkl = int(self._user32.GetKeyboardLayout(tid) or 0)
                        if cur_hkl and cur_hkl != self._en_hkl:
                            if fg not in self._saved_hkl:
                                if len(self._saved_hkl) > 32:
                                    self._saved_hkl.clear()
                                self._saved_hkl[fg] = cur_hkl
                            self._user32.PostMessageW(fg, self._WM_INPUTLANGCHANGEREQUEST, 0, self._en_hkl)
            except Exception:
                pass
        for ih in self._target_ime_hwnds():
            ok_o, cur_open = self._ime_ctrl(ih, self._IMC_GETOPENSTATUS, 0)
            ok_c, cur_conv = self._ime_ctrl(ih, self._IMC_GETCONVERSIONMODE, 0)
            if ih not in self._saved and (ok_o or ok_c):
                if len(self._saved) > 32:
                    self._saved.clear()
                self._saved[ih] = (cur_open if ok_o else 0, cur_conv if ok_c else 0)
            if (not ok_o) or cur_open != 0:
                self._ime_ctrl(ih, self._IMC_SETOPENSTATUS, 0)
            if (not ok_c) or cur_conv != 0:
                self._ime_ctrl(ih, self._IMC_SETCONVERSIONMODE, 0)

    def _apply_mouse_neutral(self) -> None:
        if not self._win_ready or self._mouse_neutralized:
            return
        try:
            cur_speed = ctypes.c_int(0)
            if self._user32.SystemParametersInfoW(self._SPI_GETMOUSESPEED, 0, ctypes.byref(cur_speed), 0):
                self._saved_mouse_speed = int(cur_speed.value)
            cur_params = (ctypes.c_int * 3)(0, 0, 0)
            if self._user32.SystemParametersInfoW(self._SPI_GETMOUSE, 0, ctypes.byref(cur_params), 0):
                self._saved_mouse_params = (int(cur_params[0]), int(cur_params[1]), int(cur_params[2]))
            # Set Windows mouse speed to exact 10/20 (6/11 = 1.0x linear) & disable EPP acceleration (in-memory only, fWinIni=0)
            if self._saved_mouse_speed != 10:
                self._user32.SystemParametersInfoW(self._SPI_SETMOUSESPEED, 0, ctypes.c_void_p(10), 0)
            if self._saved_mouse_params != (0, 0, 0):
                zero_params = (ctypes.c_int * 3)(0, 0, 0)
                self._user32.SystemParametersInfoW(self._SPI_SETMOUSE, 0, ctypes.byref(zero_params), 0)
            self._mouse_neutralized = True
        except Exception:
            pass

    def _restore_mouse(self) -> None:
        if not self._win_ready or not self._mouse_neutralized:
            self._mouse_neutralized = False
            self._saved_mouse_speed = None
            self._saved_mouse_params = None
            return
        try:
            if self._saved_mouse_speed is not None and 1 <= self._saved_mouse_speed <= 20:
                self._user32.SystemParametersInfoW(
                    self._SPI_SETMOUSESPEED, 0, ctypes.c_void_p(int(self._saved_mouse_speed)), 0
                )
            if self._saved_mouse_params is not None:
                p = (ctypes.c_int * 3)(
                    int(self._saved_mouse_params[0]),
                    int(self._saved_mouse_params[1]),
                    int(self._saved_mouse_params[2]),
                )
                self._user32.SystemParametersInfoW(self._SPI_SETMOUSE, 0, ctypes.byref(p), 0)
        except Exception:
            pass
        self._mouse_neutralized = False
        self._saved_mouse_speed = None
        self._saved_mouse_params = None

    def restore_all(self) -> None:
        self._restore_mouse()
        if not self._win_ready:
            self._saved.clear()
            self._saved_hkl.clear()
            return
        for fg, orig_hkl in list(self._saved_hkl.items()):
            try:
                self._user32.PostMessageW(fg, self._WM_INPUTLANGCHANGEREQUEST, 0, orig_hkl)
            except Exception:
                pass
        self._saved_hkl.clear()
        for ih, (orig_open, orig_conv) in list(self._saved.items()):
            try:
                self._ime_ctrl(ih, self._IMC_SETCONVERSIONMODE, orig_conv)
                self._ime_ctrl(ih, self._IMC_SETOPENSTATUS, orig_open)
            except Exception:
                pass
        self._saved.clear()

    def set_enabled(self, enabled: bool, ttl_sec: float = 30.0, neutralize_mouse: bool = False) -> bool:
        if enabled:
            self._active = True
            self._deadline = time.monotonic() + max(5.0, min(60.0, float(ttl_sec or 30.0)))
            self._neutralize_mouse = bool(neutralize_mouse)
            if self._neutralize_mouse:
                self._apply_mouse_neutral()
            elif self._mouse_neutralized:
                self._restore_mouse()
            self.enforce_once()
        else:
            was_active = self._active or self._mouse_neutralized
            self._active = False
            self._neutralize_mouse = False
            self._deadline = 0.0
            if was_active:
                self.restore_all()
        return self._active

    def tick(self) -> None:
        if not self._active:
            return
        if time.monotonic() > self._deadline:
            self._active = False
            self._deadline = 0.0
            self.restore_all()
            return
        self.enforce_once()

    @property
    def active(self) -> bool:
        return self._active and time.monotonic() <= self._deadline


_LAN_PREP_MODES = {"no_operation", "ensure_active", "ensure_primary", "ensure_only_display", "ensure_secondary"}
_LAN_RES_MODES = {"automatic", "no_operation", "manual"}
_LAN_HDR_PREP_MODES = {"automatic", "no_operation"}
_LAN_RC_MODES = {"vbr", "cbr"}
_LAN_MIC_BACKENDS = {"auto", "vb_cable", "usbip_experimental", "disabled"}
_LAN_GAMEPAD_MODES = {"auto", "x360", "ds4", "ds5", "xone", "switch"}


class EmbeddedTunnelClient:
    """Built-in multiplexed WSS reverse tunnel — completely replaces frpc.exe."""

    def __init__(
        self,
        server_url: str,
        join_token: str,
        client_id: str,
        display_name: str,
        local_port: int,
        local_sunshine_port: int = 47990,
        sunshine_user: str = "",
        sunshine_pass: str = "",
        insecure_tls: bool = False,
        disable_system_proxy: bool = True,
        static_dir: Optional[Path] = None,
        base_dir: Optional[Path] = None,
        ota_auto_restart: bool = True,
        node_id: str = "",
        log: Optional[Callable[[str], None]] = None,
        on_status: Optional[Callable[[bool, str], None]] = None,
    ) -> None:
        self.server_url = server_url
        self.join_token = join_token
        self.client_id = client_id
        self.display_name = display_name
        self.local_port = int(local_port)
        self.local_sunshine_port = int(local_sunshine_port)
        self.sunshine_user = sunshine_user
        self.sunshine_pass = sunshine_pass
        self.insecure_tls = insecure_tls
        self.disable_system_proxy = disable_system_proxy
        self._base_dir = Path(base_dir) if base_dir is not None else app_base_dir()
        self._ota_auto_restart = bool(ota_auto_restart)
        self._static_dir = Path(static_dir) if static_dir is not None else resolve_moonlight_static_dir(self._base_dir)
        self._node_id = str(node_id or "").strip()
        self._self_guard_secret = secrets.token_hex(24)
        self._ime_locker = _WinImeLocker()
        self._log = log or (lambda _m: None)
        self._gyro_bridge = LocalGyroBridge(log=self._log)
        self._on_status = on_status or (lambda _ok, _d: None)
        self._port_mapper = PortMapper(
            port_min=DEFAULT_WEBRTC_PORT_MIN,
            port_max=DEFAULT_WEBRTC_PORT_MAX,
            log_cb=self._log,
        )
        self._v6_bridge = IPv6UdpBridgeManager(
            port_mapper=self._port_mapper,
            log_cb=self._log,
        )
        self._p2p_probe = P2PProbeResponder(
            port_mapper=self._port_mapper,
            log_cb=self._log,
        )
        self._aggr_p2p = AggressiveP2PManager(
            port_mapper=self._port_mapper,
            log_cb=self._log,
        )
        self.last_net_profile: dict[str, Any] = {}
        self._last_net_fp: str = ""

        self._stop_evt = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._connected = False
        self._detail = "未启动"
        self.last_welcome: dict[str, Any] = {}

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def status_detail(self) -> str:
        return self._detail

    def _set_status(self, ok: bool, detail: str) -> None:
        self._connected = ok
        self._detail = detail
        try:
            self._on_status(ok, detail)
        except Exception:
            pass

    def start(self) -> None:
        if self.is_running:
            return
        self._stop_evt.clear()
        self._thread = threading.Thread(target=self._run_thread, name="lp-wss-tunnel", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_evt.set()
        try:
            self._gyro_bridge.stop()
        except Exception:
            pass
        loop = self._loop
        if loop and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(self._cancel_all, loop)
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=4)
        self._thread = None
        self._set_status(False, "已停止")

    @staticmethod
    def _cancel_all(loop: asyncio.AbstractEventLoop) -> None:
        for t in asyncio.all_tasks(loop):
            t.cancel()

    def _run_thread(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        try:
            loop.run_until_complete(self._main_loop())
        except asyncio.CancelledError:
            pass
        finally:
            try:
                pending = asyncio.all_tasks(loop)
                for t in pending:
                    t.cancel()
                if pending:
                    loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
                loop.close()
            except Exception:
                pass
            self._loop = None

    async def _main_loop(self) -> None:
        ws_url = to_ws_url(self.server_url)
        backoff = 2.0

        ssl_ctx: Any = None
        if ws_url.startswith("wss://") and self.insecure_tls:
            ssl_ctx = ssl.create_default_context()
            ssl_ctx.check_hostname = False
            ssl_ctx.verify_mode = ssl.CERT_NONE

        # Remote session (to Hub) and Local session (always bypass proxy for 127.0.0.1!)
        remote_session = aiohttp.ClientSession(trust_env=not self.disable_system_proxy)
        local_session = aiohttp.ClientSession(
            trust_env=False,
            auto_decompress=False,
            cookie_jar=aiohttp.DummyCookieJar(),
        )
        lan_runner: Optional[web.AppRunner] = None
        lan_api_port = int(self.local_port) + 1
        try:
            lan_runner = await self._start_lan_sunshine_bridge(local_session, lan_api_port)
        except Exception as exc:
            self._log(f"[局域网联动桥] 启动跳过 (:{lan_api_port}): {exc}")

        async def _ime_lock_loop() -> None:
            try:
                while not self._stop_evt.is_set():
                    if self._ime_locker.active:
                        await asyncio.to_thread(self._ime_locker.tick)
                        await asyncio.sleep(0.1)
                    else:
                        await asyncio.sleep(0.4)
            except asyncio.CancelledError:
                pass
            finally:
                self._ime_locker.set_enabled(False)

        ime_task = asyncio.create_task(_ime_lock_loop())

        try:
            while not self._stop_evt.is_set():
                self._set_status(False, "连接中...")
                try:
                    async with remote_session.ws_connect(
                        ws_url,
                        headers={"Authorization": f"Bearer {self.join_token}"},
                        ssl=ssl_ctx,
                        heartbeat=20,
                        compress=0,
                        max_msg_size=0,
                        timeout=15,
                    ) as ws:
                        await ws.send_str(
                            json.dumps(
                                {
                                    "type": "hello",
                                    "client_id": self.client_id,
                                    "display_name": self.display_name,
                                    "lan_ip": detect_lan_ipv4(),
                                    "web_port": int(self.local_port),
                                    "client_version": __version__,
                                    "overlay_rev": get_installed_overlay_rev(self._static_dir),
                                    "plugin_schema": PLUGIN_SCHEMA,
                                    "ota_rev": get_effective_ota_rev(self._base_dir),
                                    "ota_schema": OTA_SCHEMA,
                                },
                                ensure_ascii=False,
                            )
                        )
                        first = await asyncio.wait_for(ws.receive(), timeout=10)
                        if first.type != WSMsgType.TEXT:
                            raise RuntimeError("握手失败：服务端返回非文本帧")
                        welcome = json.loads(first.data)
                        if welcome.get("type") != "welcome":
                            raise RuntimeError(f"握手被拒绝: {welcome}")

                        self.last_welcome = welcome
                        nid = str(welcome.get("node_id") or "").strip()
                        if nid:
                            self._node_id = nid
                        sg_sec = str(welcome.get("self_guard_secret") or "").strip()
                        if sg_sec:
                            self._self_guard_secret = sg_sec
                        backoff = 2.0
                        self._set_status(True, f"已连接 ({nid})")
                        self._log(f"内置 WSS 隧道已连接服务端: 节点={nid} ({ws_url})")
                        try:
                            confirm_ota_healthy(self._base_dir, log=self._log)
                        except Exception:
                            pass

                        async def _probe_and_report_nat(changed: bool = False) -> None:
                            try:
                                pm_status = await asyncio.to_thread(self._port_mapper.map_ports)
                                t_host = str(welcome.get("turn_host") or "").strip()
                                t_port = int(welcome.get("turn_port") or 43478)
                                profile = await asyncio.to_thread(
                                    probe_network_profile, t_host, t_port, pm_status
                                )
                                self.last_net_profile = profile
                                self._last_net_fp = str(profile.get("net_fingerprint") or "")
                                tag = "网络变更重检" if changed else "网络诊断"
                                self._log(
                                    f"[{tag}] {profile.get('nat_label') or profile.get('nat_type')}, "
                                    f"分配={profile.get('port_allocation', 'unknown')}(步长={profile.get('port_stride', 0)}), "
                                    f"IPv6={profile.get('has_ipv6')}(UDP={profile.get('ipv6_udp_ok')}), "
                                    f"CGNAT={profile.get('possible_cgnat')}, "
                                    f"映射={(profile.get('port_mapping') or {}).get('protocol', 'none')}"
                                    f"(验证={(profile.get('port_mapping') or {}).get('mapping_verified', False)}), "
                                    f"建议={profile.get('recommendation')}"
                                )
                                if not ws.closed:
                                    await ws.send_str(
                                        json.dumps({"type": "nat_report", "changed": changed, **profile}, ensure_ascii=False)
                                    )
                            except Exception:
                                pass

                        async def _renew_port_map_loop() -> None:
                            ticks = 0
                            while not ws.closed and not self._stop_evt.is_set():
                                await asyncio.sleep(20)
                                if ws.closed or self._stop_evt.is_set():
                                    break
                                ticks += 1
                                try:
                                    fp = await asyncio.to_thread(compute_network_fingerprint)
                                    if self._last_net_fp and fp and fp != self._last_net_fp:
                                        self._log("[网络监听] 检测到本机网卡/网关/IPv6 前缀变化，立即重新映射并上报 NetCheck")
                                        await _probe_and_report_nat(changed=True)
                                        continue
                                    if ticks % 30 == 0:
                                        await asyncio.to_thread(self._port_mapper.renew_if_due)
                                except Exception:
                                    pass

                        asyncio.create_task(_probe_and_report_nat())
                        renew_task = asyncio.create_task(_renew_port_map_loop())
                        try:
                            await self._serve_tunnel(ws, local_session)
                        finally:
                            renew_task.cancel()
                except asyncio.CancelledError:
                    break
                except Exception as exc:
                    if self._stop_evt.is_set():
                        break
                    self._set_status(False, f"重连中 ({int(backoff)}s)...")
                    self._log(f"[隧道] 连接断开，{int(backoff)} 秒后自动重连: {exc}")
                    try:
                        await asyncio.sleep(backoff)
                    except asyncio.CancelledError:
                        break
                    backoff = min(backoff * 1.6, 15.0)
        finally:
            ime_task.cancel()
            try:
                await ime_task
            except Exception:
                pass
            self._ime_locker.set_enabled(False)
            try:
                self._v6_bridge.close_all()
            except Exception:
                pass
            try:
                self._p2p_probe.close_all()
            except Exception:
                pass
            try:
                self._aggr_p2p.close_all()
            except Exception:
                pass
            try:
                await asyncio.to_thread(self._port_mapper.release_all)
            except Exception:
                pass
            self._set_status(False, "已停止")
            if lan_runner is not None:
                try:
                    await lan_runner.cleanup()
                except Exception:
                    pass
            await local_session.close()
            await remote_session.close()

    async def _start_lan_sunshine_bridge(
        self, local_session: aiohttp.ClientSession, port: int, *, direct: bool = False
    ) -> Optional[web.AppRunner]:
        """Start a LAN-only HTTP bridge on 0.0.0.0:(web_port+1) so local LAN streaming shares identical Sunshine coupling."""
        if not 0 <= port <= 65535 or (not direct and port == 0):
            return None

        def _sun_headers(with_json: bool = False) -> dict[str, str]:
            h = {
                "Host": f"localhost:{self.local_sunshine_port}",
                "Origin": f"https://localhost:{self.local_sunshine_port}",
                "Referer": f"https://localhost:{self.local_sunshine_port}/",
                "Accept": "application/json",
            }
            if with_json:
                h["Content-Type"] = "application/json"
            if self.sunshine_user:
                cred = base64.b64encode(f"{self.sunshine_user}:{self.sunshine_pass}".encode("utf-8")).decode("ascii")
                h["Authorization"] = f"Basic {cred}"
            return h

        async def _sun_get(path: str, timeout: float = 5.0) -> tuple[int, dict[str, Any]]:
            url = f"https://127.0.0.1:{self.local_sunshine_port}{path}"
            try:
                async with local_session.get(
                    url,
                    headers=_sun_headers(False),
                    ssl=False,
                    timeout=aiohttp.ClientTimeout(total=timeout),
                ) as resp:
                    raw = await resp.read()
                    if resp.status != 200:
                        return resp.status, {}
                    obj = json.loads(raw.decode("utf-8", errors="ignore"))
                    return resp.status, obj if isinstance(obj, dict) else {}
            except Exception:
                return 0, {}

        async def _sun_post(path: str, payload: dict[str, Any], timeout: float = 8.0) -> tuple[int, dict[str, Any]]:
            url = f"https://127.0.0.1:{self.local_sunshine_port}{path}"
            try:
                async with local_session.post(
                    url,
                    headers=_sun_headers(True),
                    data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                    ssl=False,
                    timeout=aiohttp.ClientTimeout(total=timeout),
                ) as resp:
                    raw = await resp.read()
                    try:
                        obj = json.loads(raw.decode("utf-8", errors="ignore"))
                    except Exception:
                        obj = {}
                    return resp.status, obj if isinstance(obj, dict) else {}
            except Exception:
                return 0, {}

        def _cors_headers(request: Optional[web.Request] = None) -> dict[str, str]:
            origin = (request.headers.get("Origin") if request is not None else "") or "*"
            return {
                "Access-Control-Allow-Origin": origin,
                "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
                "Access-Control-Allow-Headers": "Content-Type",
                "Access-Control-Allow-Private-Network": "true",
                "Vary": "Origin",
                "Cache-Control": "no-store",
            }

        @web.middleware
        async def _lan_cors_mw(request: web.Request, handler):
            peer = request.remote or ""
            if not _is_lan_peer(peer):
                return web.json_response({"ok": False, "error": "lan_only"}, status=403)
            if direct and request.headers.get("X-LNX-Bridge") != self._self_guard_secret:
                return web.Response(status=403)
            if request.method == "OPTIONS":
                return web.Response(status=204, headers=_cors_headers(request))
            resp = await handler(request)
            if not getattr(resp, "prepared", False):
                for k, v in _cors_headers(request).items():
                    resp.headers[k] = v
            return resp

        async def handle_self_identity(request: web.Request) -> web.Response:
            peer = request.remote or ""
            same_host = is_own_host_ip(peer)
            nid = self._node_id or str(self.last_welcome.get("node_id") or "").strip()
            bucket = int(time.time()) // 300
            proof = ""
            if same_host and nid and self._self_guard_secret:
                msg = f"self:{nid}:{bucket}".encode("utf-8")
                proof = hmac.new(self._self_guard_secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
            return web.json_response(
                {
                    "ok": True,
                    "node_id": nid,
                    "display_name": self.display_name,
                    "web_port": int(self.local_port),
                    "bridge_port": int(port),
                    "is_same_host": same_host,
                    "self_proof": proof,
                    "bucket": bucket,
                }
            )

        async def handle_coupled_get(_request: web.Request) -> web.Response:
            (
                (st_cfg, cfg),
                (_, gp),
                (_, aud),
                (_, mic),
                (_, vdd),
                (_, sess),
                (_, sysinfo),
            ) = await asyncio.gather(
                _sun_get("/api/config", 6.0),
                _sun_get("/api/gamepad/config", 4.0),
                _sun_get("/api/audio/devices", 4.0),
                _sun_get("/api/microphone/status", 4.0),
                _sun_get("/api/vdd/status", 4.0),
                _sun_get("/api/runtime/sessions", 4.0),
                _sun_get("/api/runtime/system", 4.0),
            )
            if st_cfg == 401:
                return web.json_response({"ok": False, "error": "sunshine_auth_failed"}, status=502)
            if st_cfg != 200 or not cfg:
                return web.json_response({"ok": False, "error": f"sunshine_http_{st_cfg or 'unreachable'}"}, status=502)

            render_devices = [
                {
                    "id": str(d.get("id") or ""),
                    "name": str(d.get("name") or ""),
                    "default": bool(d.get("default")),
                    "state": str(d.get("state") or ""),
                    "virtual": d.get("virtual"),
                }
                for d in (aud.get("render") or [])
                if isinstance(d, dict) and d.get("name")
            ]
            active_sessions = [
                {
                    "session_id": s.get("session_id"),
                    "app_name": str(s.get("app_name") or ""),
                    "codec": str(s.get("codec") or ""),
                    "bitrate": _parse_int(s.get("bitrate"), 0),
                    "measured_bitrate_kbps": _parse_int(s.get("measured_bitrate_kbps"), 0),
                    "fps": _parse_int(s.get("fps"), 0),
                    "width": _parse_int(s.get("width"), 0),
                    "height": _parse_int(s.get("height"), 0),
                    "enable_hdr": bool(s.get("enable_hdr")),
                    "state": str(s.get("state") or ""),
                }
                for s in (sess.get("sessions") or [])
                if isinstance(s, dict)
            ]
            gpu_name = str(sysinfo.get("gpu_name") or "")
            if not gpu_name:
                adapters = cfg.get("adapters") or []
                if isinstance(adapters, list) and adapters and isinstance(adapters[0], dict):
                    gpu_name = str(adapters[0].get("name") or "")

            sun_max_kbps = _parse_int(cfg.get("max_bitrate"), 0)
            return web.json_response(
                {
                    "ok": True,
                    "sunshine_version": str(cfg.get("version") or ""),
                    "platform": str(cfg.get("platform") or ""),
                    "gpu_name": gpu_name,
                    "gpu_percent": sysinfo.get("gpu_percent"),
                    "active_encoder": str(cfg.get("active_encoder") or cfg.get("encoder") or ""),
                    "active_hevc_mode": _parse_int(cfg.get("active_hevc_mode"), 0),
                    "active_av1_mode": _parse_int(cfg.get("active_av1_mode"), 0),
                    "bitrate_limits": {
                        "min_kbps": 1000,
                        "safe_max_kbps": 12000,
                        "fps_max_kbps": 25000,
                        "p2p_fallback_max_kbps": 40000,
                        "sunshine_max_kbps": sun_max_kbps,
                        "p2p_effective_max_kbps": 40000,
                    },
                    "config": {
                        "max_bitrate": sun_max_kbps,
                        "hevc_mode": _parse_int(cfg.get("hevc_mode"), 0),
                        "av1_mode": _parse_int(cfg.get("av1_mode"), 0),
                        "hdr_prep": str(cfg.get("hdr_prep") or "automatic"),
                        "display_device_prep": str(cfg.get("display_device_prep") or "no_operation"),
                        "resolution_change": str(cfg.get("resolution_change") or "automatic"),
                        "refresh_rate_change": str(cfg.get("refresh_rate_change") or "automatic"),
                        "nvenc_rate_control": str(cfg.get("nvenc_rate_control") or "vbr").lower(),
                        "fec_percentage": _parse_int(cfg.get("fec_percentage"), 20),
                        "stream_audio": _parse_bool(cfg.get("stream_audio"), True),
                        "audio_sink": str(cfg.get("audio_sink") or ""),
                        "stream_mic": _parse_bool(cfg.get("stream_mic"), True),
                        "microphone_redirect_backend": str(cfg.get("microphone_redirect_backend") or "auto"),
                    },
                    "gamepad": {
                        "gamepad": str(gp.get("gamepad") or cfg.get("gamepad") or "auto").lower(),
                        "motion_as_ds4": _parse_bool(gp.get("motion_as_ds4"), True),
                        "touchpad_as_ds4": _parse_bool(gp.get("touchpad_as_ds4"), True),
                    },
                    "audio_devices": render_devices,
                    "mic_status": {
                        "component_available": bool(mic.get("component_available")),
                        "online": bool(mic.get("online")),
                        "state": str(mic.get("state") or "unknown"),
                        "active_backend": str(mic.get("active_backend") or ""),
                        "error_code": str(mic.get("error_code") or ""),
                    },
                    "vdd_status": {
                        "installed": bool(vdd.get("installed")),
                        "running": bool(vdd.get("running")),
                        "monitor_active": bool(vdd.get("monitor_active")),
                        "state": str(vdd.get("state") or "unknown"),
                    },
                    "active_sessions": active_sessions,
                }
            )

        async def handle_coupled_post(request: web.Request) -> web.Response:
            try:
                req_data = await request.json()
            except Exception:
                return web.json_response({"ok": False, "error": "invalid_json"}, status=400)
            if not isinstance(req_data, dict):
                return web.json_response({"ok": False, "error": "invalid_payload"}, status=400)
            cfg_in = req_data.get("config")
            gp_in = req_data.get("gamepad")
            updated_cfg: list[str] = []
            updated_gp: list[str] = []

            if isinstance(cfg_in, dict) and cfg_in:
                updates: dict[str, Any] = {}
                if "max_bitrate" in cfg_in:
                    updates["max_bitrate"] = max(0, min(200000, _parse_int(cfg_in["max_bitrate"], 0)))
                if "hevc_mode" in cfg_in and _parse_int(cfg_in["hevc_mode"], -1) in (0, 1, 2, 3):
                    updates["hevc_mode"] = _parse_int(cfg_in["hevc_mode"], 0)
                if "av1_mode" in cfg_in and _parse_int(cfg_in["av1_mode"], -1) in (0, 1, 2, 3):
                    updates["av1_mode"] = _parse_int(cfg_in["av1_mode"], 0)
                if "hdr_prep" in cfg_in and str(cfg_in["hdr_prep"]).strip() in _LAN_HDR_PREP_MODES:
                    updates["hdr_prep"] = str(cfg_in["hdr_prep"]).strip()
                if "display_device_prep" in cfg_in and str(cfg_in["display_device_prep"]).strip() in _LAN_PREP_MODES:
                    updates["display_device_prep"] = str(cfg_in["display_device_prep"]).strip()
                if "resolution_change" in cfg_in and str(cfg_in["resolution_change"]).strip() in _LAN_RES_MODES:
                    updates["resolution_change"] = str(cfg_in["resolution_change"]).strip()
                if "refresh_rate_change" in cfg_in and str(cfg_in["refresh_rate_change"]).strip() in _LAN_RES_MODES:
                    updates["refresh_rate_change"] = str(cfg_in["refresh_rate_change"]).strip()
                if "nvenc_rate_control" in cfg_in and str(cfg_in["nvenc_rate_control"]).strip().lower() in _LAN_RC_MODES:
                    updates["nvenc_rate_control"] = str(cfg_in["nvenc_rate_control"]).strip().lower()
                if "fec_percentage" in cfg_in:
                    updates["fec_percentage"] = max(0, min(80, _parse_int(cfg_in["fec_percentage"], 20)))
                if "stream_audio" in cfg_in:
                    updates["stream_audio"] = _parse_bool(cfg_in["stream_audio"], True)
                if "audio_sink" in cfg_in:
                    updates["audio_sink"] = str(cfg_in["audio_sink"] or "")[:240]
                if "stream_mic" in cfg_in:
                    updates["stream_mic"] = _parse_bool(cfg_in["stream_mic"], True)
                if "microphone_redirect_backend" in cfg_in and str(cfg_in["microphone_redirect_backend"]).strip() in _LAN_MIC_BACKENDS:
                    updates["microphone_redirect_backend"] = str(cfg_in["microphone_redirect_backend"]).strip()

                if updates:
                    st_cur, cur_cfg = await _sun_get("/api/config", 6.0)
                    if st_cur != 200 or not cur_cfg:
                        return web.json_response({"ok": False, "error": f"sunshine_read_failed_{st_cur}"}, status=502)
                    merged = dict(cur_cfg)
                    for k, val in updates.items():
                        if isinstance(cur_cfg.get(k), str) and isinstance(val, bool):
                            merged[k] = "enabled" if val else "disabled"
                        elif isinstance(cur_cfg.get(k), str) and isinstance(val, int):
                            merged[k] = str(val)
                        else:
                            merged[k] = val
                    st_post, resp_obj = await _sun_post("/api/config", merged, 8.0)
                    if st_post != 200 or (resp_obj and str(resp_obj.get("status", "true")).lower() == "false"):
                        return web.json_response({"ok": False, "error": f"sunshine_config_http_{st_post}"}, status=502)
                    updated_cfg = sorted(updates.keys())

            if isinstance(gp_in, dict) and gp_in:
                gp_updates: dict[str, Any] = {}
                if "gamepad" in gp_in:
                    gv = str(gp_in["gamepad"]).strip().lower()
                    if gv in _LAN_GAMEPAD_MODES:
                        gp_updates["gamepad"] = gv
                for bk in ("motion_as_ds4", "touchpad_as_ds4", "ds4_back_as_touchpad_click"):
                    if bk in gp_in:
                        gp_updates[bk] = _parse_bool(gp_in[bk], True)
                if gp_updates:
                    st_gp, cur_gp = await _sun_get("/api/gamepad/config", 4.0)
                    merged_gp = {k: v for k, v in cur_gp.items() if k != "status"} if st_gp == 200 else {}
                    merged_gp.update(gp_updates)
                    st_post, _ = await _sun_post("/api/gamepad/config", merged_gp, 6.0)
                    if st_post != 200:
                        return web.json_response({"ok": False, "error": f"sunshine_gamepad_http_{st_post}"}, status=502)
                    updated_gp = sorted(gp_updates.keys())

            return web.json_response({"ok": True, "updated_config": updated_cfg, "updated_gamepad": updated_gp})

        async def handle_stop_session(_request: web.Request) -> web.Response:
            st, _ = await _sun_post("/api/runtime/sessions/stop", {}, 6.0)
            if st != 200:
                st, _ = await _sun_post("/api/apps/close", {}, 6.0)
            if st != 200:
                return web.json_response({"ok": False, "error": f"sunshine_http_{st}"}, status=502)
            return web.json_response({"ok": True})

        async def handle_game_mode(request: web.Request) -> web.Response:
            try:
                req_data = await request.json()
            except Exception:
                req_data = {}
            if not isinstance(req_data, dict):
                req_data = {}
            enabled = bool(req_data.get("enabled", False))
            try:
                ttl = float(req_data.get("ttl_sec", 30.0) or 30.0)
            except Exception:
                ttl = 30.0
            # Only neutralize mouse on controlled host (NEVER on local controlling PC's 127.0.0.1:47999 beacon!)
            is_local_beacon = request.url.port == SELF_BEACON_PORT
            neutralize_mouse = bool(req_data.get("neutralize_mouse", not is_local_beacon)) and not is_local_beacon
            active = await asyncio.to_thread(self._ime_locker.set_enabled, enabled, ttl, neutralize_mouse)
            return web.json_response({"ok": True, "enabled": active, "mouse_neutralized": self._ime_locker._mouse_neutralized})

        async def handle_net_diag_get(_request: web.Request) -> web.Response:
            return web.json_response(
                {
                    "ok": True,
                    "node_id": self._node_id or str(self.last_welcome.get("node_id") or ""),
                    "display_name": self.display_name,
                    "host_netcheck": dict(self.last_net_profile or {}),
                }
            )

        def _is_loopback_peer(peer: str) -> bool:
            p = (peer or "").strip().lower()
            if p in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
                return True
            try:
                ip = ipaddress.ip_address(p.split("%", 1)[0])
                if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
                    ip = ip.ipv4_mapped
                return ip.is_loopback
            except Exception:
                return False

        async def handle_gyro_status(request: web.Request) -> web.Response:
            if not _is_loopback_peer(request.remote or ""):
                return web.json_response({"ok": False, "error": "loopback_only"}, status=403)
            dsu_port = _parse_int(request.query.get("dsu_port"), 26760)
            st = await asyncio.to_thread(self._gyro_bridge.get_status, dsu_port)
            return web.json_response(st)

        async def handle_gyro_ws(request: web.Request) -> web.StreamResponse:
            if not _is_loopback_peer(request.remote or ""):
                return web.json_response({"ok": False, "error": "loopback_only"}, status=403)
            source_pref = str(request.query.get("source") or "auto").strip().lower()
            dsu_port = _parse_int(request.query.get("dsu_port"), 26760)
            ws = web.WebSocketResponse(heartbeat=20.0, autoping=True, compress=False)
            await ws.prepare(request)
            loop = asyncio.get_running_loop()
            sub = self._gyro_bridge.subscribe(loop, source_pref=source_pref, dsu_port=dsu_port)
            try:
                init_st = await asyncio.to_thread(self._gyro_bridge.get_status, dsu_port)
                await ws.send_str(json.dumps({"t": "status", **init_st}, ensure_ascii=False))

                async def _send_loop() -> None:
                    last_st_ts = time.monotonic()
                    while not ws.closed:
                        try:
                            msg = await asyncio.wait_for(sub.queue.get(), timeout=1.5)
                            await ws.send_str(msg)
                        except asyncio.TimeoutError:
                            now_t = time.monotonic()
                            if now_t - last_st_ts >= 1.5 and not ws.closed:
                                last_st_ts = now_t
                                snap = await asyncio.to_thread(self._gyro_bridge.get_status, sub.dsu_port)
                                await ws.send_str(json.dumps({"t": "status", **snap}, ensure_ascii=False))
                        except asyncio.CancelledError:
                            break
                        except Exception:
                            break

                sender_task = asyncio.create_task(_send_loop())
                try:
                    async for msg in ws:
                        if msg.type == WSMsgType.TEXT:
                            try:
                                obj = json.loads(msg.data)
                                if isinstance(obj, dict) and obj.get("t") == "config":
                                    if obj.get("source") in ("auto", "hid", "dsu"):
                                        sub.source_pref = str(obj["source"])
                                    if "dsu_port" in obj:
                                        sub.dsu_port = max(1024, min(65535, _parse_int(obj["dsu_port"], 26760)))
                            except Exception:
                                pass
                        elif msg.type in (WSMsgType.ERROR, WSMsgType.CLOSE, WSMsgType.CLOSED):
                            break
                finally:
                    sender_task.cancel()
                    try:
                        await sender_task
                    except BaseException:
                        pass
            finally:
                self._gyro_bridge.unsubscribe(sub)
            return ws

        app = web.Application(middlewares=[_lan_cors_mw])
        app.router.add_get("/lp-api/self-identity", handle_self_identity)
        app.router.add_get("/lp-api/net-diag", handle_net_diag_get)
        app.router.add_post("/lp-api/game-mode", handle_game_mode)
        app.router.add_get("/lp-api/gyro/status", handle_gyro_status)
        app.router.add_get("/lp-api/gyro/ws", handle_gyro_ws)
        app.router.add_get("/lp-api/sunshine/coupled", handle_coupled_get)
        app.router.add_post("/lp-api/sunshine/coupled", handle_coupled_post)
        app.router.add_post("/lp-api/sunshine/stop-session", handle_stop_session)
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1" if direct else "0.0.0.0", port)
        await site.start()
        if not direct and port != SELF_BEACON_PORT:
            try:
                beacon_site = web.TCPSite(runner, "127.0.0.1", SELF_BEACON_PORT)
                await beacon_site.start()
            except Exception:
                pass
        self._log(f"[局域网联动桥] 已就绪 (0.0.0.0:{port}，仅限局域网/本机访问)")
        return runner

    async def _serve_tunnel(
        self, ws: aiohttp.ClientWebSocketResponse, local_session: aiohttp.ClientSession
    ) -> None:
        send_lock = asyncio.Lock()
        http_tasks: dict[str, asyncio.Task[Any]] = {}
        local_ws_map: dict[str, aiohttp.ClientWebSocketResponse] = {}

        async def send_json(obj: dict[str, Any]) -> None:
            async with send_lock:
                await ws.send_str(json.dumps(obj, ensure_ascii=False))

        async def send_bin(data: bytes) -> None:
            async with send_lock:
                await ws.send_bytes(data)

        async def handle_http_req(msg: dict[str, Any]) -> None:
            sid = msg["sid"]
            method = msg["method"]
            path = msg["path"]
            target = msg.get("target", "web")
            body_b64 = msg.get("body_b64", "")
            body = base64.b64decode(body_b64) if body_b64 else None
            if target == "sunshine_auth":
                # Strictly allowlisted authenticated Sunshine API endpoints
                base_path = path.split("?", 1)[0]
                if base_path not in (
                    "/api/config",
                    "/api/gamepad/config",
                    "/api/audio/devices",
                    "/api/microphone/status",
                    "/api/vdd/status",
                    "/api/runtime/sessions",
                    "/api/runtime/sessions/stop",
                    "/api/runtime/bitrate",
                    "/api/runtime/system",
                    "/api/runtime/hdr",
                    "/api/perf/current",
                    "/api/apps/close",
                ):
                    await send_json({
                        "type": "http_res_head",
                        "sid": sid,
                        "status": 403,
                        "reason": "Forbidden",
                        "headers": [["Content-Type", "application/json"]],
                    })
                    await send_bin(pack_frame(KIND_HTTP_CHUNK, sid, b'{"ok":false,"error":"forbidden_path"}'))
                    await send_json({"type": "http_res_end", "sid": sid})
                    return
                url = f"https://127.0.0.1:{self.local_sunshine_port}{path}"
                headers = {
                    "Host": f"localhost:{self.local_sunshine_port}",
                    "Origin": f"https://localhost:{self.local_sunshine_port}",
                    "Referer": f"https://localhost:{self.local_sunshine_port}/",
                    "Accept": "application/json",
                }
                if method.upper() in ("POST", "PUT", "PATCH"):
                    headers["Content-Type"] = "application/json"
                if self.sunshine_user:
                    cred = base64.b64encode(f"{self.sunshine_user}:{self.sunshine_pass}".encode("utf-8")).decode("ascii")
                    headers["Authorization"] = f"Basic {cred}"
                req_ssl: Any = False
            elif target == "sunshine":
                url = f"https://127.0.0.1:{self.local_sunshine_port}{path}"
                headers: dict[str, str] = {}
                for k, v in msg.get("headers", []):
                    kl = k.lower()
                    if kl == "host":
                        continue
                    if kl == "origin":
                        headers["Origin"] = f"https://localhost:{self.local_sunshine_port}"
                    elif kl == "referer":
                        headers["Referer"] = f"https://localhost:{self.local_sunshine_port}/"
                    else:
                        headers[k] = v
                headers["Host"] = f"localhost:{self.local_sunshine_port}"
                req_ssl: Any = False
            else:
                if _is_stream_path(path):
                    hdr_self = ""
                    for k, v in msg.get("headers", []):
                        if k.lower() == "x-lp-self-node":
                            hdr_self = str(v or "").strip().lower()
                            break
                    my_nid = (self._node_id or str(self.last_welcome.get("node_id") or "")).strip().lower()
                    is_self_hdr = bool(hdr_self and my_nid and hdr_self == my_nid)
                    is_self_sdp = (
                        method.upper() in ("POST", "PATCH")
                        and "/api/host/stream/webrtc" in path.lower()
                        and bool(body)
                        and sdp_contains_own_host_candidate(body)
                    )
                    if is_self_hdr or is_self_sdp:
                        reason_tag = "header" if is_self_hdr else "ice_host_ip"
                        self._log(f"[防自串流] 已在客户端底层拦截自串流请求 ({reason_tag}): {method} {path}")
                        err_body = json.dumps(
                            {
                                "ok": False,
                                "error": "self_stream_forbidden",
                                "message": "已禁止本机对自己串流，防止画面递归捕获导致界面无响应",
                            },
                            ensure_ascii=False,
                        ).encode("utf-8")
                        await send_json(
                            {
                                "type": "http_res_head",
                                "sid": sid,
                                "status": 403,
                                "reason": "Forbidden",
                                "headers": [["Content-Type", "application/json; charset=utf-8"]],
                            }
                        )
                        await send_bin(pack_frame(KIND_HTTP_CHUNK, sid, err_body))
                        await send_json({"type": "http_res_end", "sid": sid})
                        return
                url = f"http://127.0.0.1:{self.local_port}{path}"
                headers = {k: v for k, v in msg.get("headers", []) if k.lower() != "x-lp-self-node"}
                req_ssl = None
            try:
                if (
                    target == "web"
                    and method.upper() == "DELETE"
                    and "/host/stream/webrtc/" in path.lower()
                ):
                    self._v6_bridge.close_session(path)
                elif (
                    target == "web"
                    and method.upper() == "PATCH"
                    and "/host/stream/webrtc/" in path.lower()
                    and body
                ):
                    try:
                        self._v6_bridge.punch_from_trickle(path, body.decode("utf-8", errors="ignore"))
                    except Exception:
                        pass
                async with local_session.request(
                    method,
                    url,
                    headers=headers,
                    data=body,
                    allow_redirects=False,
                    ssl=req_ssl,
                    timeout=aiohttp.ClientTimeout(total=None, sock_connect=10, sock_read=3600),
                ) as resp:
                    clean_path = path.split("?", 1)[0].rstrip("/").lower()
                    is_webrtc_answer = (
                        target == "web"
                        and method.upper() == "POST"
                        and clean_path.endswith("/host/stream/webrtc")
                        and 200 <= resp.status < 300
                    )
                    if is_webrtc_answer:
                        raw_body = await resp.read()
                        out_body = raw_body
                        try:
                            sdp_txt = raw_body.decode("utf-8", errors="ignore")
                            loc_hdr = str(resp.headers.get("Location") or "")
                            allow_host_relay = any(
                                k.lower() == "x-lp-allow-host-relay" and str(v).strip() == "1"
                                for k, v in msg.get("headers", [])
                            )
                            browser_cands_hdr = ""
                            for k, v in msg.get("headers", []):
                                if k.lower() == "x-lp-browser-cands":
                                    browser_cands_hdr = str(v or "")
                                    break
                            extra_v6_peers = parse_browser_cands_header(browser_cands_hdr)
                            host_nat_cur = str(self.last_net_profile.get("nat_type") or "")
                            use_single_sided = (not allow_host_relay) and host_nat_cur in ("open", "cone", "symmetric")
                            new_sdp = self._v6_bridge.enhance_answer_sdp(
                                sdp_txt,
                                location=loc_hdr,
                                offer_sdp=body.decode("utf-8", errors="ignore") if body else "",
                                single_sided_turn=use_single_sided,
                                extra_v6_peers=extra_v6_peers,
                            )
                            if new_sdp != sdp_txt:
                                out_body = new_sdp.encode("utf-8")
                        except Exception:
                            out_body = raw_body
                        out_headers = [
                            [k, v]
                            for k, v in resp.headers.items()
                            if k.lower() not in ("content-length", "transfer-encoding")
                        ]
                        out_headers.append(["Content-Length", str(len(out_body))])
                        await send_json(
                            {
                                "type": "http_res_head",
                                "sid": sid,
                                "status": resp.status,
                                "reason": resp.reason or "",
                                "headers": out_headers,
                            }
                        )
                        if out_body:
                            await send_bin(pack_frame(KIND_HTTP_CHUNK, sid, out_body))
                        await send_json({"type": "http_res_end", "sid": sid})
                    else:
                        await send_json(
                            {
                                "type": "http_res_head",
                                "sid": sid,
                                "status": resp.status,
                                "reason": resp.reason or "",
                                "headers": [[k, v] for k, v in resp.headers.items()],
                            }
                        )
                        async for chunk in resp.content.iter_any():
                            await send_bin(pack_frame(KIND_HTTP_CHUNK, sid, chunk))
                        await send_json({"type": "http_res_end", "sid": sid})
            except asyncio.CancelledError:
                pass
            except Exception as exc:
                try:
                    await send_json({"type": "http_res_err", "sid": sid, "error": str(exc)})
                except Exception:
                    pass
            finally:
                http_tasks.pop(sid, None)

        async def handle_ws_open(msg: dict[str, Any]) -> None:
            sid = msg["sid"]
            path = msg["path"]
            target = msg.get("target", "web")
            protocols = msg.get("protocols") or []
            if target == "sunshine":
                url = f"wss://127.0.0.1:{self.local_sunshine_port}{path}"
                headers = {}
                for k, v in msg.get("headers", []):
                    if k.lower() == "origin":
                        headers["Origin"] = f"https://localhost:{self.local_sunshine_port}"
                    elif k.lower() != "host":
                        headers[k] = v
                ws_ssl: Any = False
            else:
                if _is_stream_path(path):
                    hdr_self = ""
                    for k, v in msg.get("headers", []):
                        if k.lower() == "x-lp-self-node":
                            hdr_self = str(v or "").strip().lower()
                            break
                    my_nid = (self._node_id or str(self.last_welcome.get("node_id") or "")).strip().lower()
                    if hdr_self and my_nid and hdr_self == my_nid:
                        self._log(f"[防自串流] 已在客户端底层拦截自串流 WebSocket: {path}")
                        await send_json({"type": "ws_err", "sid": sid, "error": "self_stream_forbidden"})
                        return
                url = f"ws://127.0.0.1:{self.local_port}{path}"
                headers = {k: v for k, v in msg.get("headers", []) if k.lower() != "x-lp-self-node"}
                ws_ssl = None
            try:
                async with local_session.ws_connect(
                    url, headers=headers, protocols=protocols, ssl=ws_ssl, compress=0, max_msg_size=0, heartbeat=30
                ) as lws:
                    local_ws_map[sid] = lws
                    await send_json({"type": "ws_opened", "sid": sid, "protocol": lws.protocol or ""})
                    async for m in lws:
                        if m.type == WSMsgType.BINARY:
                            await send_bin(pack_frame(KIND_WS_BIN, sid, m.data))
                        elif m.type == WSMsgType.TEXT:
                            await send_bin(pack_frame(KIND_WS_TEXT, sid, m.data.encode("utf-8")))
                        elif m.type in (WSMsgType.CLOSE, WSMsgType.ERROR):
                            break
                    await send_json({"type": "ws_close", "sid": sid})
            except asyncio.CancelledError:
                pass
            except Exception as exc:
                try:
                    await send_json({"type": "ws_err", "sid": sid, "error": str(exc)})
                except Exception:
                    pass
            finally:
                local_ws_map.pop(sid, None)

        try:
            async for msg in ws:
                if self._stop_evt.is_set():
                    break
                if msg.type == WSMsgType.TEXT:
                    try:
                        obj = json.loads(msg.data)
                    except Exception:
                        continue
                    t = obj.get("type")
                    sid = obj.get("sid", "")
                    if t == "http_req":
                        http_tasks[sid] = asyncio.create_task(handle_http_req(obj))
                    elif t == "http_abort":
                        task = http_tasks.pop(sid, None)
                        if task:
                            task.cancel()
                    elif t == "ws_open":
                        asyncio.create_task(handle_ws_open(obj))
                    elif t == "ws_close":
                        lws = local_ws_map.pop(sid, None)
                        if lws:
                            asyncio.create_task(lws.close())
                    elif t == "game_mode":
                        gm_en = bool(obj.get("enabled", False))
                        try:
                            gm_ttl = float(obj.get("ttl_sec", 30.0) or 30.0)
                        except Exception:
                            gm_ttl = 30.0
                        gm_mouse = bool(obj.get("neutralize_mouse", True))
                        asyncio.create_task(asyncio.to_thread(self._ime_locker.set_enabled, gm_en, gm_ttl, gm_mouse))
                    elif t == "overlay_export_req":
                        req_id = str(obj.get("req_id") or "")
                        async def _do_export(rid: str = req_id) -> None:
                            bundle = await asyncio.to_thread(export_overlay_bundle, self._static_dir, __version__)
                            await send_json(
                                {
                                    "type": "overlay_export_resp",
                                    "req_id": rid,
                                    "ok": bool(bundle),
                                    "bundle": bundle,
                                }
                            )
                        asyncio.create_task(_do_export())
                    elif t == "overlay_sync_push":
                        bundle = obj.get("bundle")
                        src_node = str(obj.get("from_node") or "")
                        async def _do_sync(b: Any = bundle, frm: str = src_node) -> None:
                            ok, detail, new_rev = await asyncio.to_thread(
                                apply_overlay_bundle,
                                self._static_dir,
                                b,
                                local_client_version=__version__,
                                upgrade_only=True,
                                log=self._log,
                            )
                            if ok:
                                self._log(f"[模块同步] 已从同账号节点 {frm} 热更新前端模块至 r{new_rev}")
                            await send_json(
                                {
                                    "type": "overlay_sync_ack",
                                    "ok": ok,
                                    "overlay_rev": new_rev,
                                    "detail": detail,
                                }
                            )
                        asyncio.create_task(_do_sync())
                    elif t == "ota_export_req":
                        req_id = str(obj.get("req_id") or "")
                        async def _do_ota_export(rid: str = req_id) -> None:
                            bundle = await asyncio.to_thread(
                                export_client_ota_bundle,
                                self._base_dir,
                                __version__,
                                None,
                                self._static_dir,
                            )
                            await send_json(
                                {
                                    "type": "ota_export_resp",
                                    "req_id": rid,
                                    "ok": bool(bundle),
                                    "bundle": bundle,
                                }
                            )
                        asyncio.create_task(_do_ota_export())
                    elif t == "ota_sync_push":
                        bundle = obj.get("bundle")
                        src_node = str(obj.get("from_node") or "hub")
                        async def _do_ota_sync(b: Any = bundle, frm: str = src_node) -> None:
                            ok, detail, new_rev = await asyncio.to_thread(
                                stage_and_activate_ota_bundle,
                                self._base_dir,
                                b,
                                self._static_dir,
                                upgrade_only=True,
                                run_selftest=True,
                                log=self._log,
                            )
                            await send_json(
                                {
                                    "type": "ota_sync_ack",
                                    "ok": ok,
                                    "ota_rev": new_rev,
                                    "detail": detail,
                                }
                            )
                            if ok and self._ota_auto_restart:
                                # Wait until no active stream session is running, then seamlessly respawn preserving elevation
                                for _ in range(180):
                                    if self._stop_evt.is_set():
                                        return
                                    busy = bool(local_ws_map)
                                    if not busy and self.sunshine_user:
                                        try:
                                            cred = base64.b64encode(
                                                f"{self.sunshine_user}:{self.sunshine_pass}".encode("utf-8")
                                            ).decode("ascii")
                                            async with local_session.get(
                                                f"https://127.0.0.1:{self.local_sunshine_port}/api/sessions",
                                                headers={
                                                    "Host": f"localhost:{self.local_sunshine_port}",
                                                    "Authorization": f"Basic {cred}",
                                                },
                                                ssl=False,
                                                timeout=aiohttp.ClientTimeout(total=2),
                                            ) as sr:
                                                if sr.status == 200:
                                                    sdata = await sr.json(content_type=None)
                                                    slist = sdata.get("sessions", sdata) if isinstance(sdata, dict) else sdata
                                                    if isinstance(slist, list) and any(
                                                        str(x.get("state", "RUNNING")).upper() == "RUNNING"
                                                        for x in slist if isinstance(x, dict)
                                                    ):
                                                        busy = True
                                        except Exception:
                                            pass
                                    if not busy:
                                        await asyncio.sleep(1.0)
                                        restart_client_preserving_elevation(self._base_dir, log=self._log)
                                        return
                                    await asyncio.sleep(5.0)
                        asyncio.create_task(_do_ota_sync())
                    elif t == "p2p_prepare":
                        # libp2p DCUtR-style pre-stream host warmup: ensure port mapping & NetCheck are fresh
                        async def _do_p2p_prepare() -> None:
                            try:
                                if not self._port_mapper.status().get("active"):
                                    await asyncio.to_thread(self._port_mapper.map_ports)
                                else:
                                    await asyncio.to_thread(self._port_mapper.renew_if_due)
                            except Exception:
                                pass
                        asyncio.create_task(_do_p2p_prepare())
                    elif t == "p2p_probe":
                        # ZeroTier-style post-relay background P2P reachability probe (dual-stack ICE-Lite)
                        req_id = str(obj.get("req_id") or "")
                        offer_sdp = str(obj.get("offer_sdp") or "")
                        async def _do_p2p_probe(rid: str = req_id, sdp: str = offer_sdp) -> None:
                            try:
                                t_host = str(self.last_welcome.get("turn_host") or "").strip()
                                t_port = int(self.last_welcome.get("turn_port") or 43478)
                                res = await asyncio.to_thread(
                                    self._p2p_probe.handle_probe_offer, sdp, t_host, t_port
                                )
                                await send_json({"type": "p2p_probe_resp", "req_id": rid, **res})
                            except Exception as exc:
                                await send_json({"type": "p2p_probe_resp", "req_id": rid, "ok": False, "error": str(exc)})
                        asyncio.create_task(_do_p2p_probe())
                    elif t == "p2p_punch_prepare":
                        req_id = str(obj.get("req_id") or "")
                        punch_id = str(obj.get("punch_id") or "")
                        role = str(obj.get("role") or "host")
                        secret_hex = str(obj.get("secret") or "")
                        max_bs = int(obj.get("max_birthday_sockets") or 256)
                        async def _do_punch_prepare(
                            rid: str = req_id,
                            pid: str = punch_id,
                            rl: str = role,
                            sec: str = secret_hex,
                            mbs: int = max_bs,
                        ) -> None:
                            try:
                                t_host = str(self.last_welcome.get("turn_host") or "").strip()
                                t_port = int(self.last_welcome.get("turn_port") or 43478)
                                res = await asyncio.to_thread(
                                    self._aggr_p2p.prepare, pid, rl, sec, t_host, t_port, mbs
                                )
                                await send_json({"type": "p2p_punch_ready", "req_id": rid, **res})
                            except Exception as exc:
                                await send_json({"type": "p2p_punch_ready", "req_id": rid, "punch_id": pid, "ok": False, "error": str(exc)})
                        asyncio.create_task(_do_punch_prepare())
                    elif t == "p2p_punch_go":
                        req_id = str(obj.get("req_id") or "")
                        punch_id = str(obj.get("punch_id") or "")
                        peer_info = obj.get("peer") if isinstance(obj.get("peer"), dict) else {}
                        timeout_s = float(obj.get("timeout_secs") or 2.6)
                        cur_loop = asyncio.get_running_loop()

                        def _on_punch_done(res_dict: dict[str, Any], rid: str = req_id) -> None:
                            try:
                                cur_loop.call_soon_threadsafe(
                                    asyncio.create_task,
                                    send_json({"type": "p2p_punch_result", "req_id": rid, **res_dict}),
                                )
                            except Exception:
                                pass

                        started = self._aggr_p2p.start_go(
                            punch_id,
                            peer_info,
                            on_result=_on_punch_done,
                            timeout_secs=timeout_s,
                        )
                        if not started:
                            await send_json(
                                {
                                    "type": "p2p_punch_result",
                                    "req_id": req_id,
                                    "punch_id": punch_id,
                                    "ok": False,
                                    "error": "punch_session_not_found",
                                }
                            )
                    elif t == "p2p_punch_bind":
                        punch_id = str(obj.get("punch_id") or "")
                        self._aggr_p2p.bind_webrtc(
                            punch_id=punch_id,
                            target_ipv4=str(obj.get("target_ipv4") or ""),
                            target_port=int(obj.get("target_port") or 0),
                            answer_ice_pwd=str(obj.get("answer_ice_pwd") or ""),
                            offer_ice_pwd=str(obj.get("offer_ice_pwd") or ""),
                        )
                    elif t == "p2p_punch_close":
                        punch_id = str(obj.get("punch_id") or "")
                        if punch_id:
                            self._aggr_p2p.close_session(punch_id)
                elif msg.type == WSMsgType.BINARY:
                    try:
                        kind, sid, payload = unpack_frame(msg.data)
                    except Exception:
                        continue
                    lws = local_ws_map.get(sid)
                    if lws and not lws.closed:
                        if kind == KIND_WS_BIN:
                            await lws.send_bytes(payload)
                        elif kind == KIND_WS_TEXT:
                            await lws.send_str(payload.decode("utf-8", errors="replace"))
                elif msg.type in (WSMsgType.CLOSE, WSMsgType.ERROR):
                    break
        finally:
            for t in list(http_tasks.values()):
                t.cancel()
            for lws in list(local_ws_map.values()):
                try:
                    await lws.close()
                except Exception:
                    pass
