"""LumiNoxe client-side WebRTC NAT traversal, port mapping, and IPv6 UDP bridge.

Pure Python standard-library implementation (zero external dependencies):
1. Multi-STUN NAT behavior & CGNAT diagnostics (`probe_network_profile`).
2. Automatic gateway port mapping in priority order:
   PCP (RFC 6887) -> NAT-PMP (RFC 6886) -> UPnP IGD (SSDP + SOAP),
   with lease renewal, external IP consistency verification, and clean release.
3. Zero-modification IPv6 <-> IPv4 UDP forwarding helper (`IPv6UdpBridgeManager`)
   for moonlight-web v3.0.2 (which binds IPv4 UDP only):
   - Parses Answer SDP to find moonlight-web's bound IPv4 UDP port and `ice-pwd`.
   - Opens an AF_INET6 UDP socket per session and isolates each remote IPv6 peer
     onto its own local LAN IPv4 UDP socket.
   - Transparently forwards DTLS / SRTP / SRTCP / SCTP with zero payload copy overhead.
   - Rewrites IPv4 XOR-MAPPED-ADDRESS -> browser's real IPv6 XOR-MAPPED-ADDRESS on
     STUN Binding Success Responses (0x0101) and re-signs MESSAGE-INTEGRITY (HMAC-SHA1)
     + FINGERPRINT (CRC32) using the Answer SDP's `ice-pwd` so Chrome/Edge/Firefox/Safari
     accept the IPv6 connectivity check per RFC 8445 without address-family mismatch.
   - Injects verified IPv6 `typ host` (and optional port-mapped IPv4 `typ srflx`)
     candidates into Answer SDP.
"""

from __future__ import annotations

import ctypes
import hashlib
import hmac
import ipaddress
import os
import re
import select
import socket
import struct
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zlib
from typing import Any, Callable, Optional

STUN_MAGIC_COOKIE = 0x2112A442
STUN_MAGIC_BYTES = b"\x21\x12\xa4\x42"
STUN_FINGERPRINT_XOR = 0x5354554E

DEFAULT_WEBRTC_PORT_MIN = 48550
DEFAULT_WEBRTC_PORT_MAX = 48565

_CGNAT_NET = ipaddress.ip_network("100.64.0.0/10")
_TUN_BENCH_NET = ipaddress.ip_network("198.18.0.0/15")
_RFC1918_192 = ipaddress.ip_network("192.168.0.0/16")
_RFC1918_10 = ipaddress.ip_network("10.0.0.0/8")
_RFC1918_172 = ipaddress.ip_network("172.16.0.0/12")


def _is_real_lan_ipv4(ip_str: str) -> bool:
    """Return True ONLY for genuine RFC1918 LAN IPv4 (excludes Clash/Sing-box 198.18/15 & Tailscale 100.64/10 TUNs)."""
    try:
        addr = ipaddress.IPv4Address((ip_str or "").strip())
        if addr in _TUN_BENCH_NET or addr in _CGNAT_NET or addr.is_loopback or addr.is_link_local or addr.is_unspecified:
            return False
        return (addr in _RFC1918_192) or (addr in _RFC1918_10) or (addr in _RFC1918_172)
    except Exception:
        return False

_SDP_CAND_RE = re.compile(
    r"^a=candidate:(\S+)\s+(\d+)\s+(\S+)\s+(\d+)\s+([0-9a-fA-F:.]+)\s+(\d+)\s+typ\s+(\S+)(.*)$",
    re.IGNORECASE,
)
_SDP_ICE_PWD_RE = re.compile(r"^a=ice-pwd:(\S+)", re.IGNORECASE)


def is_cgnat_or_private_ipv4(ip_str: str) -> bool:
    """Return True if IPv4 address is RFC1918 private, CGNAT (100.64.0.0/10), loopback, or link-local."""
    try:
        addr = ipaddress.IPv4Address((ip_str or "").strip())
        return bool(
            addr.is_private
            or addr.is_loopback
            or addr.is_link_local
            or addr.is_multicast
            or addr.is_unspecified
            or (addr in _CGNAT_NET)
        )
    except Exception:
        return True


def is_cgnat_ipv4(ip_str: str) -> bool:
    try:
        return ipaddress.IPv4Address((ip_str or "").strip()) in _CGNAT_NET
    except Exception:
        return False


def detect_lan_ipv4() -> str:
    """Best-effort primary physical RFC1918 LAN IPv4 address (skips Clash/VPN 198.18.x.x & 100.64.x.x TUNs)."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("223.5.5.5", 53))
            ip = s.getsockname()[0]
            if _is_real_lan_ipv4(ip):
                return ip
        finally:
            s.close()
    except Exception:
        pass
    candidates: list[str] = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = str(info[4][0])
            if _is_real_lan_ipv4(ip) and ip not in candidates:
                candidates.append(ip)
    except Exception:
        pass
    for prefix in ("192.168.", "10."):
        for c in candidates:
            if c.startswith(prefix):
                return c
    if candidates:
        return candidates[0]
    return "127.0.0.1"


_WIN_IP_UNICAST_IF = 31


def detect_tun_bypass_ifindex(lan_ip: str = "") -> int:
    """On Windows, detect if a virtual TUN proxy (Clash/Mihomo Meta, Sing-box, VPN TUN)
    is hijacking public IPv4 UDP routes. If so, return the physical NIC's Windows interface
    index (via iphlpapi.GetIpAddrTable, zero subprocesses) so WAN P2P UDP sockets can bypass
    the user-space TUN at the kernel level via IP_UNICAST_IF. Returns 0 when no TUN hijack exists."""
    if os.name != "nt":
        return 0
    phys_ip = (lan_ip or detect_lan_ipv4() or "").strip()
    if not _is_real_lan_ipv4(phys_ip):
        return 0
    egress_ip = ""
    try:
        ps = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            ps.connect(("223.5.5.5", 53))
            egress_ip = str(ps.getsockname()[0] or "")
        finally:
            ps.close()
    except Exception:
        return 0
    if egress_ip == phys_ip:
        return 0
    try:
        class _MIB_IPADDRROW(ctypes.Structure):
            _fields_ = [
                ("dwAddr", ctypes.c_uint32),
                ("dwIndex", ctypes.c_uint32),
                ("dwMask", ctypes.c_uint32),
                ("dwBCastAddr", ctypes.c_uint32),
                ("dwReasmSize", ctypes.c_uint32),
                ("unused1", ctypes.c_uint16),
                ("wType", ctypes.c_uint16),
            ]

        iphlp = ctypes.windll.iphlpapi
        size = ctypes.c_ulong(0)
        iphlp.GetIpAddrTable(None, ctypes.byref(size), False)
        if size.value < 4:
            return 0
        buf = ctypes.create_string_buffer(size.value)
        if iphlp.GetIpAddrTable(buf, ctypes.byref(size), False) != 0:
            return 0
        num = struct.unpack_from("<I", buf.raw, 0)[0]
        want_addr = struct.unpack("<I", socket.inet_aton(phys_ip))[0]
        row_size = ctypes.sizeof(_MIB_IPADDRROW)
        for i in range(num):
            off = 4 + i * row_size
            if off + row_size > len(buf.raw):
                break
            row = _MIB_IPADDRROW.from_buffer_copy(buf.raw, off)
            if row.dwAddr == want_addr and row.dwIndex > 0:
                return int(row.dwIndex)
    except Exception:
        pass
    return 0


def apply_ipv4_unicast_if(sock: socket.socket, if_index: int) -> bool:
    """Pin a Windows IPv4 UDP socket's outbound egress to `if_index` (or 0 to clear)
    using Winsock IP_UNICAST_IF (network byte order uint32)."""
    if os.name != "nt":
        return False
    try:
        sock.setsockopt(socket.IPPROTO_IP, _WIN_IP_UNICAST_IF, struct.pack("!I", max(0, int(if_index))))
        return True
    except Exception:
        return False


def get_global_ipv6_addresses(max_addrs: int = 2) -> list[str]:
    """Return active globally routable IPv6 addresses (2000::/3), preferring the default-route address first."""
    found: list[str] = []
    seen: set[str] = set()

    # 1. Probe outbound default-route IPv6 address first (guaranteed non-deprecated & preferred by OS)
    for target in (("2400:3200::1", 53), ("2606:4700:4700::1111", 53)):
        try:
            s = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
            try:
                s.connect(target)
                addr = s.getsockname()[0].split("%", 1)[0]
                ip = ipaddress.IPv6Address(addr)
                if ip.is_global and not ip.is_private and not ip.is_link_local:
                    norm = str(ip)
                    if norm not in seen:
                        seen.add(norm)
                        found.append(norm)
                        break
            finally:
                s.close()
        except Exception:
            pass

    # 2. Enumerate host interface IPv6 addresses as backup
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET6):
            addr = info[4][0].split("%", 1)[0]
            try:
                ip = ipaddress.IPv6Address(addr)
                if ip.is_global and not ip.is_private and not ip.is_link_local:
                    norm = str(ip)
                    if norm not in seen:
                        seen.add(norm)
                        found.append(norm)
            except Exception:
                continue
    except Exception:
        pass

    return found[:max_addrs]


def detect_default_gateway_ipv4() -> str:
    """Detect the host's default IPv4 gateway without spawning visible consoles."""
    # 1. Windows native iphlpapi.GetBestRoute (zero subprocess overhead)
    if os.name == "nt":
        try:
            class _MIB_IPFORWARDROW(ctypes.Structure):
                _fields_ = [
                    ("dwForwardDest", ctypes.c_uint32),
                    ("dwForwardMask", ctypes.c_uint32),
                    ("dwForwardPolicy", ctypes.c_uint32),
                    ("dwForwardNextHop", ctypes.c_uint32),
                    ("dwForwardIfIndex", ctypes.c_uint32),
                    ("dwForwardType", ctypes.c_uint32),
                    ("dwForwardProto", ctypes.c_uint32),
                    ("dwForwardAge", ctypes.c_uint32),
                    ("dwForwardNextHopAS", ctypes.c_uint32),
                    ("dwForwardMetric1", ctypes.c_uint32),
                    ("dwForwardMetric2", ctypes.c_uint32),
                    ("dwForwardMetric3", ctypes.c_uint32),
                    ("dwForwardMetric4", ctypes.c_uint32),
                    ("dwForwardMetric5", ctypes.c_uint32),
                ]

            iphlp = ctypes.windll.iphlpapi
            row = _MIB_IPFORWARDROW()
            dst_ip = struct.unpack("<I", socket.inet_aton("223.5.5.5"))[0]
            ret = iphlp.GetBestRoute(ctypes.c_uint32(dst_ip), ctypes.c_uint32(0), ctypes.byref(row))
            if ret == 0 and row.dwForwardNextHop:
                gw = socket.inet_ntoa(struct.pack("<I", row.dwForwardNextHop))
                if gw and gw != "0.0.0.0" and not (ipaddress.IPv4Address(gw) in _TUN_BENCH_NET or ipaddress.IPv4Address(gw) in _CGNAT_NET):
                    return gw
        except Exception:
            pass

    # 2. Fallback: parse `route print 0.0.0.0` (Windows) or `/proc/net/route` (Linux), skipping virtual TUN gateways
    if os.name == "nt":
        try:
            lan_ip = detect_lan_ipv4()
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            cp = subprocess.run(
                ["route", "print", "0.0.0.0"],
                capture_output=True,
                timeout=2.0,
                creationflags=flags,
            )
            txt = (cp.stdout or b"").decode("utf-8", errors="ignore")
            best_gw = ""
            for line in txt.splitlines():
                parts = line.split()
                if len(parts) >= 4 and parts[0] == "0.0.0.0" and parts[1] == "0.0.0.0":
                    gw_cand = parts[2]
                    if_cand = parts[3]
                    try:
                        gw_obj = ipaddress.IPv4Address(gw_cand)
                    except Exception:
                        continue
                    if gw_obj.is_unspecified or gw_obj in _TUN_BENCH_NET or gw_obj in _CGNAT_NET:
                        continue
                    if lan_ip and if_cand == lan_ip:
                        return gw_cand
                    if not best_gw and _is_real_lan_ipv4(gw_cand):
                        best_gw = gw_cand
            if best_gw:
                return best_gw
        except Exception:
            pass
    else:
        try:
            with open("/proc/net/route", "r", encoding="utf-8") as f:
                for line in f.readlines()[1:]:
                    parts = line.split()
                    if len(parts) >= 3 and parts[1] == "00000000":
                        gw_hex = int(parts[2], 16)
                        return socket.inet_ntoa(struct.pack("<I", gw_hex))
        except Exception:
            pass
    return ""


# ==============================================================================
# 1. RFC 5389 / RFC 5780 Multi-STUN NAT 0-7 Behavior, Filtering & PBA Probe
# ==============================================================================

NAT_LEVEL_LABELS: dict[int, str] = {
    0: "NAT 0 (未测得 / UDP受限)",
    1: "NAT 1 (全锥形 NAT)",
    2: "NAT 2 (地址受限 NAT)",
    3: "NAT 3 (端口受限 NAT)",
    4: "NAT 4 (对称 NAT)",
    5: "NAT 5 (映射稳定 / 过滤未知)",
    6: "NAT 6 (无 NAT / 公网直连)",
    7: "NAT 7 (公网 IP / 入站受限)",
}


def stun_mapped_addr_detailed(
    sock: socket.socket,
    host: str,
    port: int,
    change_ip: bool = False,
    change_port: bool = False,
) -> Optional[dict[str, Any]]:
    """Send an RFC 5389 / RFC 5780 STUN Binding Request (with optional CHANGE-REQUEST 0x0003)
    and return `{mapped_ip, mapped_port, other_ip, other_port}` or None."""
    try:
        addrs = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_DGRAM)
        if not addrs:
            return None
        dst = addrs[0][4]
        txid = os.urandom(12)
        body = b""
        if change_ip or change_port:
            flags = (0x04 if change_ip else 0) | (0x02 if change_port else 0)
            body = struct.pack("!HHI", 0x0003, 4, flags)
        req = struct.pack("!HHI12s", 0x0001, len(body), STUN_MAGIC_COOKIE, txid) + body
        sock.sendto(req, dst)
        data, _ = sock.recvfrom(1024)
        if len(data) < 20:
            return None
        mtype, mlen, rmagic, rtx = struct.unpack("!HHI12s", data[:20])
        if mtype != 0x0101 or rmagic != STUN_MAGIC_COOKIE or rtx != txid:
            return None
        mapped_ip = ""
        mapped_port = 0
        other_ip = ""
        other_port = 0
        off = 20
        end = min(len(data), 20 + mlen)
        while off + 4 <= end:
            atype, alen = struct.unpack("!HH", data[off : off + 4])
            off += 4
            if off + alen > end:
                break
            aval = data[off : off + alen]
            off += (alen + 3) & ~3
            if atype == 0x0020 and alen >= 8 and aval[1] == 0x01:
                mapped_port = struct.unpack("!H", aval[2:4])[0] ^ (STUN_MAGIC_COOKIE >> 16)
                xip = struct.unpack("!I", aval[4:8])[0] ^ STUN_MAGIC_COOKIE
                mapped_ip = socket.inet_ntoa(struct.pack("!I", xip))
            elif atype == 0x0001 and alen >= 8 and aval[1] == 0x01 and not mapped_ip:
                mapped_port = struct.unpack("!H", aval[2:4])[0]
                mapped_ip = socket.inet_ntoa(aval[4:8])
            elif atype in (0x802C, 0x0005) and alen >= 8 and aval[1] == 0x01:
                # OTHER-ADDRESS (RFC 5780) or CHANGED-ADDRESS (RFC 3489)
                other_port = struct.unpack("!H", aval[2:4])[0]
                other_ip = socket.inet_ntoa(aval[4:8])
        if mapped_ip and mapped_port:
            return {
                "mapped_ip": mapped_ip,
                "mapped_port": int(mapped_port),
                "other_ip": other_ip,
                "other_port": int(other_port),
            }
    except Exception:
        return None
    return None


def stun_mapped_addr(sock: socket.socket, host: str, port: int) -> Optional[tuple[str, int]]:
    """Send an RFC 5389 STUN Binding Request on `sock` and return `(mapped_ip, mapped_port)`."""
    res = stun_mapped_addr_detailed(sock, host, port)
    if not res:
        return None
    return str(res["mapped_ip"]), int(res["mapped_port"])


def stun_mapped_addr_v6(sock: socket.socket, host: str, port: int) -> Optional[tuple[str, int]]:
    """Send an RFC 5389 STUN Binding Request over IPv6 UDP and parse IPv6 XOR-MAPPED-ADDRESS."""
    try:
        addrs = socket.getaddrinfo(host, port, socket.AF_INET6, socket.SOCK_DGRAM)
        if not addrs:
            return None
        dst = addrs[0][4]
        txid = os.urandom(12)
        req = struct.pack("!HHI12s", 0x0001, 0, STUN_MAGIC_COOKIE, txid)
        sock.sendto(req, dst)
        data, _ = sock.recvfrom(1024)
        if len(data) < 20:
            return None
        mtype, mlen, rmagic, rtx = struct.unpack("!HHI12s", data[:20])
        if mtype != 0x0101 or rmagic != STUN_MAGIC_COOKIE or rtx != txid:
            return None
        off = 20
        end = min(len(data), 20 + mlen)
        xor_key = STUN_MAGIC_BYTES + txid
        while off + 4 <= end:
            atype, alen = struct.unpack("!HH", data[off : off + 4])
            off += 4
            if off + alen > end:
                break
            aval = data[off : off + alen]
            off += (alen + 3) & ~3
            if atype == 0x0020 and alen >= 20 and aval[1] == 0x02:
                xport = struct.unpack("!H", aval[2:4])[0] ^ (STUN_MAGIC_COOKIE >> 16)
                raw16 = bytes(a ^ b for a, b in zip(aval[4:20], xor_key))
                return str(ipaddress.IPv6Address(raw16)), xport
    except Exception:
        return None
    return None


def probe_ipv6_udp_outbound(ipv6_addrs: Optional[list[str]] = None) -> tuple[bool, bool]:
    """Verify real IPv6 UDP outbound connectivity via IPv6 STUN or minimal IPv6 DNS UDP echo.

    Returns `(ipv6_udp_ok, ipv6_stun_verified)`. Never relies on packet-less `socket.connect()`
    so blackholed IPv6 prefixes or TUN-intercepted IPv6 do not produce false positives.
    """
    addrs = ipv6_addrs if ipv6_addrs is not None else get_global_ipv6_addresses(max_addrs=1)
    if not addrs:
        return False, False
    s = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
    try:
        try:
            s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        except Exception:
            pass
        s.settimeout(0.8)
        s.bind(("::", 0))
        for h, p in (("stun.cloudflare.com", 3478), ("stun.chat.bilibili.com", 3478), ("stun.hitv.com", 3478)):
            if stun_mapped_addr_v6(s, h, p):
                return True, True
        # Fallback: send a real 17-byte DNS root NS query to literal public IPv6 DNS servers
        # (works even when local DNS strips AAAA records, yet accurately fails if IPv6 UDP is blocked).
        txid = os.urandom(2)
        dns_q = txid + b"\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00\x00\x00\x02\x00\x01"
        for dst_v6 in ("2400:3200::1", "2606:4700:4700::1111"):
            try:
                s.sendto(dns_q, (dst_v6, 53, 0, 0))
                resp, _ = s.recvfrom(512)
                if len(resp) >= 12 and resp[:2] == txid:
                    return True, False
            except Exception:
                continue
    except Exception:
        return False, False
    finally:
        try:
            s.close()
        except Exception:
            pass
    return False, False


def compute_network_fingerprint() -> str:
    """Lightweight fingerprint of (lan_ipv4, default_gw, global_ipv6s) to detect network switches."""
    lan = detect_lan_ipv4()
    gw = detect_default_gateway_ipv4()
    v6 = sorted(get_global_ipv6_addresses(max_addrs=2))
    return f"{lan}|{gw}|{','.join(v6)}"


def classify_nat_level(
    *,
    ipv4_udp_ok: bool,
    local_ipv4: str,
    external_ipv4: str,
    local_port: int,
    mapped_port: int,
    mapping_behavior: str,
    filtering_behavior: str,
    inbound_verified: bool = False,
) -> tuple[int, str]:
    """Clean-room NAT 0-7 classification (inspired by RFC 5780 & fastp2p NAT taxonomy):
    - NAT 0: UDP blocked / unknown
    - NAT 1: Full Cone (EIM + EIF)
    - NAT 2: Address-Restricted Cone (EIM + ADF)
    - NAT 3: Port-Restricted Cone (EIM + APDF)
    - NAT 4: Symmetric NAT (ADM/APDM)
    - NAT 5: Endpoint-Independent Mapping, Filtering Unknown (EIM + unknown)
    - NAT 6: No NAT (Public IPv4, inbound reachable)
    - NAT 7: No NAT (Public IPv4, strict/unverified inbound firewall)
    """
    if not ipv4_udp_ok or not external_ipv4:
        return 0, NAT_LEVEL_LABELS[0]
    is_public_local = bool(
        local_ipv4
        and local_ipv4 == external_ipv4
        and (local_port == mapped_port or mapped_port > 0)
        and not is_cgnat_or_private_ipv4(external_ipv4)
    )
    if is_public_local:
        if inbound_verified or filtering_behavior == "endpoint_independent":
            return 6, NAT_LEVEL_LABELS[6]
        return 7, NAT_LEVEL_LABELS[7]
    if mapping_behavior == "address_or_port_dependent":
        return 4, NAT_LEVEL_LABELS[4]
    if mapping_behavior == "endpoint_independent":
        if filtering_behavior == "endpoint_independent":
            return 1, NAT_LEVEL_LABELS[1]
        if filtering_behavior == "address_dependent":
            return 2, NAT_LEVEL_LABELS[2]
        if filtering_behavior == "address_and_port_dependent":
            return 3, NAT_LEVEL_LABELS[3]
        return 5, NAT_LEVEL_LABELS[5]
    return 0, NAT_LEVEL_LABELS[0]


def probe_network_profile(
    self_stun_host: str = "",
    self_stun_port: int = 43478,
    port_map_info: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Run comprehensive NetCheck: NAT 0-7 classification, mapping/filtering behavior,
    port-stride & PBA allocation analysis, multi-egress detection, IPv6 UDP & CGNAT/mapping verification."""
    servers: list[tuple[str, int]] = []
    if self_stun_host:
        servers.append((self_stun_host, int(self_stun_port or 43478)))
    servers.extend(
        [
            ("stun.hitv.com", 3478),
            ("stun.chat.bilibili.com", 3478),
            ("stun.miwifi.com", 3478),
            ("stun.cloudflare.com", 3478),
        ]
    )

    local_ip = detect_lan_ipv4()
    tun_bypass_if = detect_tun_bypass_ifindex(local_ip)
    ipv6_addrs = get_global_ipv6_addresses(max_addrs=2)
    has_v6 = bool(ipv6_addrs)
    ipv6_udp_ok, ipv6_stun_ok = probe_ipv6_udp_outbound(ipv6_addrs) if has_v6 else (False, False)

    nat_type = "unknown"
    mapping_behavior = "unknown"
    filtering_behavior = "unknown"
    mapping_stability = "unknown"
    port_allocation = "unknown"
    port_stride = 0
    multi_egress = False
    ipv4_udp_ok = False
    external_ipv4 = ""
    local_port = 0
    first_mapped_port = 0
    mapped_results: list[dict[str, Any]] = []
    filter_probe_server: Optional[tuple[str, int]] = None
    primary_server: Optional[tuple[str, int]] = None

    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.settimeout(0.9)
        if tun_bypass_if > 0:
            apply_ipv4_unicast_if(s, tun_bypass_if)
        s.bind(("0.0.0.0", 0))
        local_port = int(s.getsockname()[1])
        for h, p in servers:
            res = stun_mapped_addr_detailed(s, h, p)
            if res:
                mapped_results.append(res)
                if primary_server is None:
                    primary_server = (h, p)
                if res.get("other_ip") and res.get("other_port") and filter_probe_server is None:
                    filter_probe_server = (h, p)
                if len(mapped_results) >= 3:
                    break

        if not mapped_results:
            nat_type = "blocked"
            mapping_behavior = "udp_blocked"
            filtering_behavior = "blocked"
            mapping_stability = "blocked"
            ipv4_udp_ok = False
        else:
            ipv4_udp_ok = True
            r0 = mapped_results[0]
            ip1, port1 = str(r0["mapped_ip"]), int(r0["mapped_port"])
            external_ipv4 = ip1
            first_mapped_port = port1
            unique_ips = {str(r["mapped_ip"]) for r in mapped_results}
            if len(unique_ips) > 1:
                multi_egress = True

            if local_ip and ip1 == local_ip and port1 == local_port and not is_cgnat_or_private_ipv4(ip1):
                nat_type = "open"
                mapping_behavior = "direct_public"
                mapping_stability = "stable"
                port_allocation = "preserving"
            elif len(mapped_results) >= 2:
                r1 = mapped_results[1]
                ip2, port2 = str(r1["mapped_ip"]), int(r1["mapped_port"])
                if ip1 == ip2 and port1 == port2:
                    nat_type = "cone"
                    mapping_behavior = "endpoint_independent"
                    mapping_stability = "stable"
                    port_allocation = "preserving" if port1 == local_port else "stable_mapped"
                else:
                    nat_type = "symmetric"
                    mapping_behavior = "address_or_port_dependent"
                    mapping_stability = "variable"
                    diff = port2 - port1
                    port_stride = int(diff)
                    ad = abs(diff)
                    if ad == 0:
                        port_allocation = "multi_egress" if ip1 != ip2 else "stable_mapped"
                    elif ad <= 16:
                        port_allocation = "sequential"
                    elif ad <= 512:
                        port_allocation = "pba_block"
                    else:
                        port_allocation = "random"

            # Optional RFC 5780 filtering probe (ONLY when a STUN server advertised OTHER-ADDRESS / CHANGED-ADDRESS)
            if filter_probe_server is not None and mapping_behavior in ("endpoint_independent", "direct_public"):
                fh, fp = filter_probe_server
                s.settimeout(0.65)
                fc = stun_mapped_addr_detailed(s, fh, fp, change_ip=True, change_port=True)
                if fc:
                    filtering_behavior = "endpoint_independent"
                else:
                    rc = stun_mapped_addr_detailed(s, fh, fp, change_ip=False, change_port=True)
                    if rc:
                        filtering_behavior = "address_dependent"
                    else:
                        filtering_behavior = "address_and_port_dependent"
    except Exception:
        pass
    finally:
        try:
            s.close()
        except Exception:
            pass

    # Second-socket stride refinement for NAT 4 / single-STUN port allocation characterization
    if ipv4_udp_ok and primary_server is not None and port_stride == 0 and nat_type == "symmetric":
        s2 = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s2.settimeout(0.7)
            if tun_bypass_if > 0:
                apply_ipv4_unicast_if(s2, tun_bypass_if)
            s2.bind(("0.0.0.0", 0))
            r_extra = stun_mapped_addr_detailed(s2, primary_server[0], primary_server[1])
            if r_extra and first_mapped_port > 0:
                diff2 = int(r_extra["mapped_port"]) - first_mapped_port
                port_stride = diff2
                ad2 = abs(diff2)
                if 0 < ad2 <= 16:
                    port_allocation = "sequential"
                elif 16 < ad2 <= 512:
                    port_allocation = "pba_block"
                elif ad2 > 512:
                    port_allocation = "random"
        except Exception:
            pass
        finally:
            try:
                s2.close()
            except Exception:
                pass

    pm = dict(port_map_info or {})
    pm_ext_ip = str(pm.get("external_ip") or "").strip()
    double_nat = False
    possible_cgnat = False

    if pm_ext_ip:
        if is_cgnat_ipv4(pm_ext_ip):
            possible_cgnat = True
            double_nat = True
        elif is_cgnat_or_private_ipv4(pm_ext_ip):
            double_nat = True
        elif external_ipv4 and pm_ext_ip != external_ipv4:
            double_nat = True
            possible_cgnat = True
    elif external_ipv4 and is_cgnat_ipv4(external_ipv4):
        possible_cgnat = True

    if local_ip and external_ipv4 and local_ip == external_ipv4 and not is_cgnat_or_private_ipv4(external_ipv4):
        ipv4_addr_type = "public"
    elif possible_cgnat:
        ipv4_addr_type = "cgnat"
    elif double_nat:
        ipv4_addr_type = "private_double_nat"
    else:
        ipv4_addr_type = "private_nat" if ipv4_udp_ok else "unknown"

    mapping_verified = bool(
        pm.get("active")
        and pm_ext_ip
        and not is_cgnat_or_private_ipv4(pm_ext_ip)
        and (not external_ipv4 or pm_ext_ip == external_ipv4)
    )
    if pm:
        pm["mapping_verified"] = mapping_verified
        pm["double_nat"] = double_nat

    nat_level, nat_label = classify_nat_level(
        ipv4_udp_ok=ipv4_udp_ok,
        local_ipv4=local_ip,
        external_ipv4=external_ipv4,
        local_port=local_port,
        mapped_port=first_mapped_port,
        mapping_behavior=mapping_behavior,
        filtering_behavior=filtering_behavior,
        inbound_verified=mapping_verified,
    )

    if has_v6 and ipv6_udp_ok:
        recommendation = "prefer_ipv6"
    elif nat_level in (6, 1, 2):
        recommendation = "direct_ipv4"
    elif mapping_verified:
        recommendation = "port_mapped_ipv4"
    elif nat_level in (3, 5) or nat_type == "cone":
        recommendation = "standard_ice"
    elif nat_level == 4:
        recommendation = "helper_punch_or_ipv6"
    else:
        recommendation = "turn_likely"

    return {
        "nat_type": nat_type,
        "nat_level": nat_level,
        "nat_label": nat_label,
        "mapping_behavior": mapping_behavior,
        "filtering_behavior": filtering_behavior,
        "mapping_stability": mapping_stability,
        "port_allocation": port_allocation,
        "port_stride": port_stride,
        "multi_egress": multi_egress,
        "ipv4_addr_type": ipv4_addr_type,
        "ipv4_udp_ok": ipv4_udp_ok,
        "has_ipv6": has_v6,
        "ipv6_udp_ok": ipv6_udp_ok,
        "ipv6_stun_ok": ipv6_stun_ok,
        "ipv6_addrs": ipv6_addrs,
        "local_ipv4": local_ip,
        "external_ipv4": external_ipv4,
        "possible_cgnat": possible_cgnat,
        "double_nat": double_nat,
        "port_mapping": pm,
        "recommendation": recommendation,
        "net_fingerprint": compute_network_fingerprint(),
    }


# ==============================================================================
# 2. Automatic Gateway Port Mapping: PCP (RFC 6887) -> NAT-PMP (RFC 6886) -> UPnP IGD
# ==============================================================================


def _ipv4_to_v4mapped_v6(ip_str: str) -> bytes:
    """Encode an IPv4 address as a 16-byte IPv4-mapped IPv6 address (::ffff:a.b.c.d) per RFC 6887."""
    return b"\x00" * 10 + b"\xff\xff" + socket.inet_aton(ip_str)


def _v4mapped_v6_to_ip(raw16: bytes) -> str:
    if len(raw16) != 16:
        return ""
    if raw16[:12] == b"\x00" * 10 + b"\xff\xff":
        return socket.inet_ntoa(raw16[12:16])
    try:
        return str(ipaddress.IPv6Address(raw16))
    except Exception:
        return ""


def pcp_map_udp(
    gateway_ip: str,
    local_ip: str,
    internal_port: int,
    external_port: int = 0,
    lifetime: int = 3600,
    nonce: Optional[bytes] = None,
    timeout: float = 0.8,
) -> Optional[tuple[str, int, int, bytes]]:
    """Request a UDP port mapping via PCP (RFC 6887) on gateway UDP port 5351.

    Returns `(external_ip, assigned_ext_port, assigned_lifetime, nonce)` or None.
    """
    if not gateway_ip or not local_ip:
        return None
    n = nonce if (nonce and len(nonce) == 12) else os.urandom(12)
    req_ext_port = int(external_port or internal_port)
    # PCP Header (24 bytes): Version=2, R=0|Opcode=1 (MAP), Reserved=0, Lifetime, Client IP (16B)
    hdr = struct.pack("!BBHI16s", 2, 1, 0, int(lifetime), _ipv4_to_v4mapped_v6(local_ip))
    # MAP Payload (36 bytes): Nonce (12B), Proto=17 (UDP), Reserved (3B), IntPort, SugExtPort, SugExtIP (16B)
    payload = struct.pack(
        "!12sB3sHH16s",
        n,
        17,
        b"\x00\x00\x00",
        int(internal_port),
        req_ext_port,
        _ipv4_to_v4mapped_v6("0.0.0.0"),
    )
    pkt = hdr + payload
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.settimeout(timeout)
        s.sendto(pkt, (gateway_ip, 5351))
        data, _ = s.recvfrom(256)
        if len(data) < 60:
            return None
        ver, op_r, _res, result_code, resp_life = struct.unpack("!BBBBI", data[:8])
        if ver != 2 or op_r != (0x80 | 1) or result_code != 0:
            return None
        resp_nonce, proto, _r3, r_int_port, r_ext_port, r_ext_ip = struct.unpack("!12sB3sHH16s", data[24:60])
        if resp_nonce != n or proto != 17 or r_int_port != int(internal_port):
            return None
        ext_ip = _v4mapped_v6_to_ip(r_ext_ip)
        return ext_ip, int(r_ext_port), int(resp_life), n
    except Exception:
        return None
    finally:
        try:
            s.close()
        except Exception:
            pass


def natpmp_get_external_ip(gateway_ip: str, timeout: float = 0.8) -> str:
    """Query public IPv4 via NAT-PMP (RFC 6886 opcode 0)."""
    if not gateway_ip:
        return ""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.settimeout(timeout)
        s.sendto(struct.pack("!BB", 0, 0), (gateway_ip, 5351))
        data, _ = s.recvfrom(64)
        if len(data) < 12:
            return ""
        ver, op, result, _epoch = struct.unpack("!BBHI", data[:8])
        if ver != 0 or op != 128 or result != 0:
            return ""
        return socket.inet_ntoa(data[8:12])
    except Exception:
        return ""
    finally:
        try:
            s.close()
        except Exception:
            pass


def natpmp_map_udp(
    gateway_ip: str,
    internal_port: int,
    external_port: int = 0,
    lifetime: int = 3600,
    timeout: float = 0.8,
) -> Optional[tuple[int, int]]:
    """Request a UDP port mapping via NAT-PMP (RFC 6886 opcode 1). Returns `(ext_port, lifetime)` or None."""
    if not gateway_ip:
        return None
    pkt = struct.pack("!BBHHHI", 0, 1, 0, int(internal_port), int(external_port or internal_port), int(lifetime))
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.settimeout(timeout)
        s.sendto(pkt, (gateway_ip, 5351))
        data, _ = s.recvfrom(64)
        if len(data) < 16:
            return None
        ver, op, result, _epoch, r_int, r_ext, r_life = struct.unpack("!BBHIHHI", data[:16])
        if ver != 0 or op != 129 or result != 0 or r_int != int(internal_port):
            return None
        return int(r_ext), int(r_life)
    except Exception:
        return None
    finally:
        try:
            s.close()
        except Exception:
            pass


def upnp_discover_igd(timeout: float = 1.5) -> Optional[tuple[str, str]]:
    """Discover a UPnP IGD WANIPConnection / WANPPPConnection control URL + serviceType."""
    st_list = (
        "urn:schemas-upnp-org:service:WANIPConnection:2",
        "urn:schemas-upnp-org:service:WANIPConnection:1",
        "urn:schemas-upnp-org:service:WANPPPConnection:1",
        "urn:schemas-upnp-org:device:InternetGatewayDevice:1",
    )
    locations: list[str] = []
    seen_loc: set[str] = set()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        s.settimeout(0.45)
        for st in st_list:
            msg = (
                "M-SEARCH * HTTP/1.1\r\n"
                "HOST: 239.255.255.250:1900\r\n"
                'MAN: "ssdp:discover"\r\n'
                "MX: 1\r\n"
                f"ST: {st}\r\n\r\n"
            ).encode("ascii")
            try:
                s.sendto(msg, ("239.255.255.250", 1900))
            except Exception:
                continue
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                data, _ = s.recvfrom(4096)
            except socket.timeout:
                break
            except Exception:
                break
            txt = data.decode("utf-8", errors="ignore")
            m = re.search(r"^LOCATION:\s*(\S+)", txt, re.IGNORECASE | re.MULTILINE)
            if m:
                loc = m.group(1).strip()
                if loc and loc not in seen_loc:
                    seen_loc.add(loc)
                    locations.append(loc)
    finally:
        try:
            s.close()
        except Exception:
            pass

    for loc in locations:
        try:
            with urllib.request.urlopen(loc, timeout=2.0) as resp:
                xml_bytes = resp.read(256 * 1024)
            root = ET.fromstring(xml_bytes)
            for svc in root.iter():
                if not svc.tag.endswith("service"):
                    continue
                svc_type = ""
                ctrl_url = ""
                for child in svc:
                    if child.tag.endswith("serviceType") and child.text:
                        svc_type = child.text.strip()
                    elif child.tag.endswith("controlURL") and child.text:
                        ctrl_url = child.text.strip()
                if any(
                    svc_type.endswith(suffix)
                    for suffix in ("WANIPConnection:2", "WANIPConnection:1", "WANPPPConnection:1")
                ) and ctrl_url:
                    full_ctrl = urllib.parse.urljoin(loc, ctrl_url)
                    return full_ctrl, svc_type
        except Exception:
            continue
    return None


def _upnp_soap_call(
    control_url: str,
    service_type: str,
    action: str,
    args_xml: str,
    timeout: float = 2.0,
) -> Optional[str]:
    body = (
        '<?xml version="1.0"?>'
        '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
        's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
        "<s:Body>"
        f'<u:{action} xmlns:u="{service_type}">{args_xml}</u:{action}>'
        "</s:Body></s:Envelope>"
    ).encode("utf-8")
    req = urllib.request.Request(
        control_url,
        data=body,
        headers={
            "Content-Type": 'text/xml; charset="utf-8"',
            "SOAPACTION": f'"{service_type}#{action}"',
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if 200 <= resp.status < 300:
                return resp.read(65536).decode("utf-8", errors="ignore")
    except Exception:
        return None
    return None


def upnp_get_external_ip(control_url: str, service_type: str) -> str:
    txt = _upnp_soap_call(control_url, service_type, "GetExternalIPAddress", "")
    if not txt:
        return ""
    m = re.search(r"<NewExternalIPAddress>([^<]+)</NewExternalIPAddress>", txt, re.IGNORECASE)
    return m.group(1).strip() if m else ""


def upnp_add_udp_mapping(
    control_url: str,
    service_type: str,
    local_ip: str,
    internal_port: int,
    external_port: int,
    lease_secs: int = 3600,
    desc: str = "LumiNoxe WebRTC",
) -> bool:
    args = (
        "<NewRemoteHost></NewRemoteHost>"
        f"<NewExternalPort>{int(external_port)}</NewExternalPort>"
        "<NewProtocol>UDP</NewProtocol>"
        f"<NewInternalPort>{int(internal_port)}</NewInternalPort>"
        f"<NewInternalClient>{local_ip}</NewInternalClient>"
        "<NewEnabled>1</NewEnabled>"
        f"<NewPortMappingDescription>{desc}</NewPortMappingDescription>"
        f"<NewLeaseDuration>{int(lease_secs)}</NewLeaseDuration>"
    )
    return _upnp_soap_call(control_url, service_type, "AddPortMapping", args) is not None


def upnp_delete_udp_mapping(control_url: str, service_type: str, external_port: int) -> bool:
    args = (
        "<NewRemoteHost></NewRemoteHost>"
        f"<NewExternalPort>{int(external_port)}</NewExternalPort>"
        "<NewProtocol>UDP</NewProtocol>"
    )
    return _upnp_soap_call(control_url, service_type, "DeletePortMapping", args) is not None


class PortMapper:
    """Manages automatic gateway UDP port mappings for moonlight-web's WebRTC port range.

    Tries PCP -> NAT-PMP -> UPnP IGD, keeps mappings renewed, and cleans them up on stop().
    """

    def __init__(
        self,
        port_min: int = DEFAULT_WEBRTC_PORT_MIN,
        port_max: int = DEFAULT_WEBRTC_PORT_MAX,
        lease_secs: int = 3600,
        log_cb: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.port_min = int(port_min)
        self.port_max = int(port_max)
        self.lease_secs = max(300, int(lease_secs))
        self._log = log_cb or (lambda _m: None)
        self._lock = threading.Lock()
        self._protocol = "none"
        self._gateway_ip = ""
        self._local_ip = ""
        self._external_ip = ""
        self._upnp_ctrl = ""
        self._upnp_svc = ""
        self._pcp_supported = False
        self._natpmp_supported = False
        self._upnp_supported = False
        # internal_port -> (external_port, pcp_nonce_or_empty)
        self._mappings: dict[int, tuple[int, bytes]] = {}
        self._last_renew = 0.0
        self._last_attempt = 0.0

    def map_ports(self) -> dict[str, Any]:
        """Discover gateway & establish UDP mappings for [port_min..port_max]."""
        local_ip = detect_lan_ipv4()
        gw_ip = detect_default_gateway_ipv4()
        ports = list(range(self.port_min, self.port_max + 1))
        self._last_attempt = time.monotonic()

        # 1. Try PCP (RFC 6887)
        if gw_ip and local_ip and local_ip != "127.0.0.1":
            first = pcp_map_udp(gw_ip, local_ip, ports[0], ports[0], self.lease_secs)
            if first:
                ext_ip, ext_p0, _life, nonce0 = first
                mapped: dict[int, tuple[int, bytes]] = {ports[0]: (ext_p0, nonce0)}
                for p in ports[1:]:
                    r = pcp_map_udp(gw_ip, local_ip, p, p, self.lease_secs)
                    if r:
                        mapped[p] = (r[1], r[3])
                with self._lock:
                    self._protocol = "pcp"
                    self._pcp_supported = True
                    self._gateway_ip = gw_ip
                    self._local_ip = local_ip
                    self._external_ip = ext_ip
                    self._mappings = mapped
                    self._last_renew = time.monotonic()
                self._log(f"[NAT映射] PCP 映射成功: {len(mapped)} 个 UDP 端口 ({self.port_min}-{self.port_max}), 网关外网={ext_ip}")
                return self.status()

        # 2. Try NAT-PMP (RFC 6886)
        if gw_ip and local_ip and local_ip != "127.0.0.1":
            ext_ip = natpmp_get_external_ip(gw_ip)
            if ext_ip:
                mapped = {}
                for p in ports:
                    r = natpmp_map_udp(gw_ip, p, p, self.lease_secs)
                    if r:
                        mapped[p] = (r[0], b"")
                if mapped:
                    with self._lock:
                        self._protocol = "nat-pmp"
                        self._natpmp_supported = True
                        self._gateway_ip = gw_ip
                        self._local_ip = local_ip
                        self._external_ip = ext_ip
                        self._mappings = mapped
                        self._last_renew = time.monotonic()
                    self._log(f"[NAT映射] NAT-PMP 映射成功: {len(mapped)} 个 UDP 端口 ({self.port_min}-{self.port_max}), 网关外网={ext_ip}")
                    return self.status()

        # 3. Try UPnP IGD (with alternate external-port fallback on port conflict)
        igd = upnp_discover_igd()
        if igd and local_ip and local_ip != "127.0.0.1":
            ctrl_url, svc_type = igd
            ext_ip = upnp_get_external_ip(ctrl_url, svc_type)
            mapped = {}
            for p in ports:
                if upnp_add_udp_mapping(ctrl_url, svc_type, local_ip, p, p, self.lease_secs):
                    mapped[p] = (p, b"")
                elif upnp_add_udp_mapping(ctrl_url, svc_type, local_ip, p, p + 1000, self.lease_secs):
                    mapped[p] = (p + 1000, b"")
            if mapped:
                with self._lock:
                    self._protocol = "upnp"
                    self._upnp_supported = True
                    self._gateway_ip = gw_ip
                    self._local_ip = local_ip
                    self._external_ip = ext_ip
                    self._upnp_ctrl = ctrl_url
                    self._upnp_svc = svc_type
                    self._mappings = mapped
                    self._last_renew = time.monotonic()
                self._log(f"[NAT映射] UPnP IGD 映射成功: {len(mapped)} 个 UDP 端口 ({self.port_min}-{self.port_max}), 网关外网={ext_ip or 'unknown'}")
                return self.status()

        with self._lock:
            self._protocol = "none"
            self._gateway_ip = gw_ip
            self._local_ip = local_ip
            self._external_ip = ""
            self._mappings = {}
        return self.status()

    def renew_if_due(self) -> None:
        now = time.monotonic()
        with self._lock:
            proto = self._protocol
            due = (now - self._last_renew) >= max(300.0, self.lease_secs * 0.45)
            rediscover_due = (proto == "none") and ((now - self._last_attempt) >= 600.0)
        if (proto != "none" and due) or rediscover_due:
            self.map_ports()

    def get_mapped_external_port(self, internal_port: int) -> Optional[tuple[str, int]]:
        with self._lock:
            if not self._external_ip or is_cgnat_or_private_ipv4(self._external_ip):
                return None
            rec = self._mappings.get(int(internal_port))
            if not rec:
                return None
            return self._external_ip, rec[0]

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "active": bool(self._mappings),
                "protocol": self._protocol,
                "gateway_ip": self._gateway_ip,
                "external_ip": self._external_ip,
                "mapped_count": len(self._mappings),
                "port_range": [self.port_min, self.port_max],
                "pcp_supported": self._pcp_supported,
                "natpmp_supported": self._natpmp_supported,
                "upnp_supported": self._upnp_supported,
            }

    def release_all(self) -> None:
        with self._lock:
            proto = self._protocol
            gw = self._gateway_ip
            local_ip = self._local_ip
            ctrl = self._upnp_ctrl
            svc = self._upnp_svc
            items = list(self._mappings.items())
            self._mappings.clear()
            self._protocol = "none"
        for int_p, (ext_p, nonce) in items:
            try:
                if proto == "pcp":
                    pcp_map_udp(gw, local_ip, int_p, ext_p, lifetime=0, nonce=nonce, timeout=0.3)
                elif proto == "nat-pmp":
                    natpmp_map_udp(gw, int_p, 0, lifetime=0, timeout=0.3)
                elif proto == "upnp" and ctrl and svc:
                    upnp_delete_udp_mapping(ctrl, svc, ext_p)
            except Exception:
                pass


# ==============================================================================
# 3. STUN IPv4->IPv6 XOR-MAPPED-ADDRESS Rewriter & Zero-Mod IPv6 UDP Bridge
# ==============================================================================


def rewrite_stun_response_xormapped_ipv6(
    pkt: bytes,
    remote_ipv6: str,
    remote_port: int,
    ice_pwd: str,
) -> bytes:
    """If `pkt` is a STUN Binding Success Response (0x0101), rewrite its IPv4
    XOR-MAPPED-ADDRESS to the browser's real IPv6 `(remote_ipv6, remote_port)`
    and re-sign MESSAGE-INTEGRITY (HMAC-SHA1) + FINGERPRINT (CRC32) per RFC 5389/8445.

    Non-STUN packets (DTLS, SRTP, SRTCP, SCTP) are returned untouched in O(1).
    """
    if len(pkt) < 20 or pkt[0:2] != b"\x01\x01" or pkt[4:8] != STUN_MAGIC_BYTES:
        return pkt

    try:
        mtype, mlen = struct.unpack("!HH", pkt[:4])
        if mtype != 0x0101 or 20 + mlen > len(pkt):
            return pkt
        txid = pkt[8:20]
        v6_bytes = ipaddress.IPv6Address(remote_ipv6.split("%", 1)[0]).packed
    except Exception:
        return pkt

    # Parse attributes up to MESSAGE-INTEGRITY / FINGERPRINT
    attrs: list[tuple[int, bytes]] = []
    has_mi = False
    has_fp = False
    replaced_xma = False
    off = 20
    end = 20 + mlen

    while off + 4 <= end:
        atype, alen = struct.unpack("!HH", pkt[off : off + 4])
        off += 4
        if off + alen > end:
            return pkt
        aval = pkt[off : off + alen]
        off += (alen + 3) & ~3

        if atype == 0x0008:  # MESSAGE-INTEGRITY
            has_mi = True
            continue
        if atype == 0x8028:  # FINGERPRINT
            has_fp = True
            continue
        if atype == 0x0020:  # XOR-MAPPED-ADDRESS
            xport = int(remote_port) ^ (STUN_MAGIC_COOKIE >> 16)
            xor_key = STUN_MAGIC_BYTES + txid
            xaddr = bytes(a ^ b for a, b in zip(v6_bytes, xor_key))
            new_val = struct.pack("!BBH16s", 0, 0x02, xport, xaddr)
            attrs.append((0x0020, new_val))
            replaced_xma = True
        else:
            attrs.append((atype, aval))

    if not replaced_xma:
        return pkt

    # Re-serialize attributes before MESSAGE-INTEGRITY
    body_parts: list[bytes] = []
    for atype, aval in attrs:
        pad = (4 - (len(aval) % 4)) % 4
        body_parts.append(struct.pack("!HH", atype, len(aval)) + aval + (b"\x00" * pad))
    body = b"".join(body_parts)

    if has_mi and ice_pwd:
        # RFC 5389 Section 15.4: length field during HMAC includes MI attribute (24 bytes)
        mi_len = len(body) + 24
        hdr_for_mi = struct.pack("!HHI12s", 0x0101, mi_len, STUN_MAGIC_COOKIE, txid)
        digest = hmac.new(ice_pwd.encode("utf-8"), hdr_for_mi + body, hashlib.sha1).digest()
        body += struct.pack("!HH", 0x0008, 20) + digest

    if has_fp:
        fp_len = len(body) + 8
        hdr_for_fp = struct.pack("!HHI12s", 0x0101, fp_len, STUN_MAGIC_COOKIE, txid)
        crc = (zlib.crc32(hdr_for_fp + body) ^ STUN_FINGERPRINT_XOR) & 0xFFFFFFFF
        body += struct.pack("!HHI", 0x8028, 4, crc)

    final_hdr = struct.pack("!HHI12s", 0x0101, len(body), STUN_MAGIC_COOKIE, txid)
    return final_hdr + body


def _disable_udp_connreset(sock: socket.socket) -> None:
    """Disable Windows Winsock SIO_UDP_CONNRESET (10054) so delayed ICMP Port Unreachable
    from scanned/closed peer ports never poisons or aborts UDP recvfrom() drain loops."""
    if hasattr(socket, "SIO_UDP_CONNRESET"):
        try:
            sock.ioctl(socket.SIO_UDP_CONNRESET, False)
        except Exception:
            pass


def _elevate_relay_thread_priority() -> None:
    """Elevate the current UDP relay thread (and process class) on Windows so 3D games
    on the Host or Chrome spikes on the Helper never preempt the ~2%-CPU UDP forwarder."""
    if os.name != "nt":
        return
    try:
        k32 = ctypes.windll.kernel32
        # ABOVE_NORMAL_PRIORITY_CLASS = 0x00008000, THREAD_PRIORITY_HIGHEST = 2
        k32.SetPriorityClass(k32.GetCurrentProcess(), 0x00008000)
        k32.SetThreadPriority(k32.GetCurrentThread(), 2)
    except Exception:
        pass


def _tune_udp_socket(sock: socket.socket, buf_bytes: int = 4 * 1024 * 1024, low_delay: bool = False) -> None:
    """Apply high-throughput socket buffers and Windows UDP safety flags.
    NOTE: Never set DSCP EF (IP_TOS=0xB8) on WAN video sockets — residential ISP BRAS/routers
    and Wi-Fi WMM AC_VO queues police/drop high-bitrate EF flows."""
    _disable_udp_connreset(sock)
    for opt in (socket.SO_RCVBUF, socket.SO_SNDBUF):
        try:
            sock.setsockopt(socket.SOL_SOCKET, opt, int(buf_bytes))
        except Exception:
            pass


def _is_stun_packet(pkt: bytes) -> bool:
    """RFC 7983 STUN demux check (first byte 0..3 + STUN magic cookie)."""
    return len(pkt) >= 20 and pkt[0] <= 3 and pkt[4:8] == STUN_MAGIC_BYTES


def _has_stun_use_candidate(pkt: bytes) -> bool:
    """Return True if a STUN Binding Request carries the RFC 8445 USE-CANDIDATE (0x0025) attribute."""
    if len(pkt) < 20 or pkt[0:2] != b"\x00\x01" or pkt[4:8] != STUN_MAGIC_BYTES:
        return False
    try:
        _mtype, mlen = struct.unpack("!HH", pkt[:4])
    except Exception:
        return False
    end = min(len(pkt), 20 + mlen)
    off = 20
    while off + 4 <= end:
        atype, alen = struct.unpack("!HH", pkt[off : off + 4])
        off += 4
        if off + alen > end:
            break
        if atype == 0x0025:
            return True
        off += (alen + 3) & ~3
    return False


def _spin_pace_us(us: int) -> None:
    """Sub-millisecond high-precision busy-pace using perf_counter().
    Avoids Windows 15.6ms time.sleep() timer quantization stalls in UDP relay loops."""
    if us <= 0:
        return
    deadline = time.perf_counter() + (us / 1_000_000.0)
    while time.perf_counter() < deadline:
        pass


def rewrite_stun_response_xormapped_ipv4(
    pkt: bytes,
    target_ipv4: str,
    target_port: int,
    ice_pwd: str,
) -> bytes:
    """Reverse direction (v6 -> v4): if `pkt` is a browser STUN Binding Success Response (0x0101)
    carrying an IPv6 XOR-MAPPED-ADDRESS, rewrite it to IPv4 `(target_ipv4, target_port)` and
    re-sign MESSAGE-INTEGRITY (with browser's Offer `ice-pwd`) + FINGERPRINT so IPv4-only
    `webrtc-rs` (`moonlight-web`) accepts the reverse ICE connectivity check cleanly."""
    if len(pkt) < 20 or pkt[0:2] != b"\x01\x01" or pkt[4:8] != STUN_MAGIC_BYTES:
        return pkt
    try:
        mtype, mlen = struct.unpack("!HH", pkt[:4])
        if mtype != 0x0101 or 20 + mlen > len(pkt):
            return pkt
        txid = pkt[8:20]
        v4_int = struct.unpack("!I", socket.inet_aton(target_ipv4))[0] ^ STUN_MAGIC_COOKIE
    except Exception:
        return pkt

    attrs: list[tuple[int, bytes]] = []
    has_mi = False
    has_fp = False
    replaced_xma = False
    off = 20
    end = 20 + mlen

    while off + 4 <= end:
        atype, alen = struct.unpack("!HH", pkt[off : off + 4])
        off += 4
        if off + alen > end:
            return pkt
        aval = pkt[off : off + alen]
        off += (alen + 3) & ~3

        if atype == 0x0008:
            has_mi = True
            continue
        if atype == 0x8028:
            has_fp = True
            continue
        if atype == 0x0020 and ((alen >= 20 and aval[1] == 0x02) or (alen >= 8 and aval[1] == 0x01)):
            xport = int(target_port) ^ (STUN_MAGIC_COOKIE >> 16)
            new_val = struct.pack("!BBHI", 0, 0x01, xport, v4_int)
            attrs.append((0x0020, new_val))
            replaced_xma = True
        else:
            attrs.append((atype, aval))

    if not replaced_xma:
        return pkt

    body_parts: list[bytes] = []
    for atype, aval in attrs:
        pad = (4 - (len(aval) % 4)) % 4
        body_parts.append(struct.pack("!HH", atype, len(aval)) + aval + (b"\x00" * pad))
    body = b"".join(body_parts)

    if has_mi and ice_pwd:
        mi_len = len(body) + 24
        hdr_for_mi = struct.pack("!HHI12s", 0x0101, mi_len, STUN_MAGIC_COOKIE, txid)
        digest = hmac.new(ice_pwd.encode("utf-8"), hdr_for_mi + body, hashlib.sha1).digest()
        body += struct.pack("!HH", 0x0008, 20) + digest

    if has_fp:
        fp_len = len(body) + 8
        hdr_for_fp = struct.pack("!HHI12s", 0x0101, fp_len, STUN_MAGIC_COOKIE, txid)
        crc = (zlib.crc32(hdr_for_fp + body) ^ STUN_FINGERPRINT_XOR) & 0xFFFFFFFF
        body += struct.pack("!HHI", 0x8028, 4, crc)

    return struct.pack("!HHI12s", 0x0101, len(body), STUN_MAGIC_COOKIE, txid) + body


def parse_sdp_ice_creds_and_v6(sdp_or_frag: str) -> tuple[str, str, list[tuple[str, int]]]:
    """Extract `(ice_ufrag, ice_pwd, global_v6_udp_peers)` from an Offer/Answer SDP or Trickle ICE fragment."""
    ufrag = ""
    pwd = ""
    v6_peers: list[tuple[str, int]] = []
    seen: set[tuple[str, int]] = set()
    for raw in (sdp_or_frag or "").splitlines():
        ln = raw.strip()
        if not ufrag and ln.startswith("a=ice-ufrag:"):
            ufrag = ln.split(":", 1)[1].strip()
        elif not pwd and ln.startswith("a=ice-pwd:"):
            pwd = ln.split(":", 1)[1].strip()
        else:
            cand_ln = ln if ln.startswith("a=candidate:") else (f"a={ln}" if ln.startswith("candidate:") else "")
            if not cand_ln:
                continue
            mc = _SDP_CAND_RE.match(cand_ln)
            if not mc or mc.group(3).lower() != "udp" or mc.group(7).lower() == "relay":
                continue
            ip_s = mc.group(5)
            port = int(mc.group(6))
            try:
                ip_obj = ipaddress.ip_address(ip_s)
                if isinstance(ip_obj, ipaddress.IPv6Address) and not ip_obj.is_link_local and not ip_obj.is_unspecified:
                    key = (str(ip_obj), port)
                    if key not in seen:
                        seen.add(key)
                        v6_peers.append(key)
            except Exception:
                continue
    return ufrag, pwd, v6_peers


def parse_browser_cands_header(hdr_val: str) -> list[tuple[str, int]]:
    """Parse `X-LP-Browser-Cands` header (comma-separated `[ipv6]:port` / `ipv4:port`) and return global IPv6 peers."""
    peers: list[tuple[str, int]] = []
    seen: set[tuple[str, int]] = set()
    for part in (hdr_val or "").split(","):
        tok = part.strip()
        if not tok:
            continue
        m = re.match(r"^\[([0-9a-fA-F:]+)\]:(\d{1,5})$", tok)
        if not m:
            continue
        ip_s, port_s = m.group(1), m.group(2)
        try:
            port = int(port_s)
            if not (1 <= port <= 65535):
                continue
            ip_obj = ipaddress.ip_address(ip_s)
            if isinstance(ip_obj, ipaddress.IPv6Address) and not ip_obj.is_link_local and not ip_obj.is_unspecified and not ip_obj.is_loopback:
                key = (str(ip_obj), port)
                if key not in seen:
                    seen.add(key)
                    peers.append(key)
        except Exception:
            continue
    return peers


def parse_answer_sdp_targets(sdp: str) -> tuple[Optional[tuple[str, int]], str, list[tuple[str, int, str]]]:
    """Parse Answer SDP to extract:
    - primary local IPv4 host target `(ip, port)` for UDP forwarding
    - `ice-pwd` string (for STUN response re-signing)
    - all IPv4 UDP candidates `(ip, port, typ)`
    """
    ice_pwd = ""
    v4_cands: list[tuple[str, int, str]] = []
    for raw_line in sdp.splitlines():
        line = raw_line.strip()
        if not ice_pwd:
            mp = _SDP_ICE_PWD_RE.match(line)
            if mp:
                ice_pwd = mp.group(1).strip()
        mc = _SDP_CAND_RE.match(line)
        if not mc:
            continue
        comp = int(mc.group(2))
        proto = mc.group(3).lower()
        ip_s = mc.group(5)
        port = int(mc.group(6))
        typ = mc.group(7).lower()
        if comp != 1 or proto != "udp":
            continue
        try:
            ip_obj = ipaddress.ip_address(ip_s)
        except Exception:
            continue
        if isinstance(ip_obj, ipaddress.IPv4Address):
            v4_cands.append((str(ip_obj), port, typ))

    # Prefer `host` candidate matching primary LAN IPv4 (and skip virtual TUNs 198.18/15, 100.64/10 when possible)
    def _is_vtun(ip_str: str) -> bool:
        try:
            a = ipaddress.IPv4Address(ip_str)
            return a in ipaddress.IPv4Network("198.18.0.0/15") or a in ipaddress.IPv4Network("100.64.0.0/10")
        except Exception:
            return False

    lan_ip = detect_lan_ipv4()
    target: Optional[tuple[str, int]] = None
    if lan_ip and not lan_ip.startswith("127.") and not _is_vtun(lan_ip):
        for ip_s, port, typ in v4_cands:
            if typ == "host" and ip_s == lan_ip:
                target = (ip_s, port)
                break
    if not target:
        for ip_s, port, typ in v4_cands:
            if typ == "host" and not ip_s.startswith("127.") and not _is_vtun(ip_s):
                target = (ip_s, port)
                break
    if not target:
        for ip_s, port, typ in v4_cands:
            if typ == "host" and not ip_s.startswith("127."):
                target = (ip_s, port)
                break
    if not target and v4_cands:
        target = (v4_cands[0][0], v4_cands[0][1])
    return target, ice_pwd, v4_cands


def inject_candidates_into_sdp(sdp: str, extra_candidates: list[str]) -> str:
    """Insert extra `a=candidate:...` lines into an Answer SDP cleanly (before `a=end-of-candidates`)."""
    if not extra_candidates:
        return sdp
    sep = "\r\n" if "\r\n" in sdp else "\n"
    lines = sdp.split(sep)
    existing = {ln.strip() for ln in lines}
    to_add = [c.strip() for c in extra_candidates if c.strip() and c.strip() not in existing]
    if not to_add:
        return sdp

    insert_idx = -1
    for i, ln in enumerate(lines):
        if ln.strip().lower().startswith("a=end-of-candidates"):
            insert_idx = i
            break
    if insert_idx == -1:
        for i, ln in enumerate(lines):
            if ln.strip().lower().startswith("a=candidate:"):
                insert_idx = i + 1
    if insert_idx == -1:
        insert_idx = len(lines) - 1 if (lines and lines[-1] == "") else len(lines)

    new_lines = lines[:insert_idx] + to_add + lines[insert_idx:]
    return sep.join(new_lines)


class _IPv6UdpBridgeSession:
    """Single-session IPv6 <-> IPv4 UDP datagram forwarder with per-peer socket isolation."""

    def __init__(
        self,
        session_key: str,
        target_ipv4: str,
        target_port: int,
        ice_pwd: str,
        answer_ufrag: str = "",
        offer_ufrag: str = "",
        offer_pwd: str = "",
        initial_v6_peers: Optional[list[tuple[str, int]]] = None,
        bind_lan_ipv4: str = "",
        idle_timeout: float = 90.0,
        max_peers: int = 8,
    ) -> None:
        self.session_key = session_key
        self.target = (target_ipv4, int(target_port))
        self.ice_pwd = ice_pwd
        self.answer_ufrag = answer_ufrag
        self.offer_ufrag = offer_ufrag
        self.offer_pwd = offer_pwd
        self.bind_lan_ipv4 = bind_lan_ipv4 or target_ipv4
        self.idle_timeout = float(idle_timeout)
        self.max_peers = int(max_peers)
        self.created_at = time.monotonic()
        self.last_active = self.created_at
        self.packets_v6_to_v4 = 0
        self.packets_v4_to_v6 = 0
        self.bytes_v4_to_v6 = 0
        self.stun_rewrites = 0
        self.stun_rev_rewrites = 0
        self.v6_punches_sent = 0
        self.v6_punch_acks = 0
        self._punched_v6: set[tuple[str, int]] = set()
        self._punch_txids: set[bytes] = set()
        self._seen_inbound_v6: set[tuple[str, int]] = set()
        # Scheme F: UDP burst telemetry & bounded micro-pacer (never exceeds 1.5ms total yield per batch)
        self._burst_win_start = self.created_at
        self._burst_win_bytes = 0
        self.peak_burst_bytes_1ms = 0
        self.paced_micro_yields = 0
        self._pacing_burst_threshold = 28 * 1024  # ~224 Mbps instantaneous 1ms burst trigger

        self._stop_evt = threading.Event()
        self._v6_sock = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
        try:
            self._v6_sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        except Exception:
            pass
        _tune_udp_socket(self._v6_sock, low_delay=False)
        self._v6_sock.bind(("::", 0))
        self._v6_sock.setblocking(False)
        self.v6_port = int(self._v6_sock.getsockname()[1])

        # (remote_v6_ip, remote_v6_port) -> (v4_sock, last_seen_ts)
        self._peers: dict[tuple[str, int], tuple[socket.socket, float]] = {}
        # v4_sock -> (remote_v6_ip, remote_v6_port)
        self._v4_to_peer: dict[socket.socket, tuple[str, int]] = {}
        self._thread = threading.Thread(
            target=self._run_loop,
            name=f"LumiNoxe-IPv6Bridge-{self.v6_port}",
            daemon=True,
        )
        self._thread.start()
        if initial_v6_peers:
            self.punch_ipv6_candidates(initial_v6_peers)

    def punch_ipv6_candidates(self, v6_peers: list[tuple[str, int]]) -> int:
        """Actively send outbound RFC 8445 IPv6 STUN Binding Requests from this session's IPv6 socket
        toward browser's IPv6 candidate(s) so home router stateful IPv6 SPI firewalls open a pinhole
        for the browser's incoming IPv6 checks (immediate + 2 follow-up waves at +120ms & +350ms)."""
        if not v6_peers or self._stop_evt.is_set():
            return 0
        new_targets: list[tuple[str, int]] = []
        for v6_ip, v6_port in v6_peers[:8]:
            key = (v6_ip, int(v6_port))
            if key in self._punched_v6:
                continue
            self._punched_v6.add(key)
            new_targets.append(key)
        if not new_targets:
            return 0

        def _fire_wave(targets: list[tuple[str, int]]) -> int:
            if self._stop_evt.is_set():
                return 0
            count = 0
            for v6_ip, v6_port in targets:
                if (v6_ip, v6_port) in self._seen_inbound_v6:
                    continue
                pkt = (
                    _build_stun_binding_request(self.offer_ufrag, self.answer_ufrag, self.offer_pwd)
                    if (self.offer_ufrag and self.answer_ufrag and self.offer_pwd)
                    else struct.pack("!HHI12s", 0x0001, 0, STUN_MAGIC_COOKIE, os.urandom(12))
                )
                if len(pkt) >= 20:
                    self._punch_txids.add(pkt[8:20])
                try:
                    self._v6_sock.sendto(pkt, (v6_ip, v6_port, 0, 0))
                    count += 1
                    self.v6_punches_sent += 1
                except Exception:
                    pass
            return count

        sent = _fire_wave(new_targets)
        if sent > 0:
            for delay_s in (0.12, 0.35):
                t = threading.Timer(delay_s, _fire_wave, args=(new_targets,))
                t.daemon = True
                t.start()
        return sent

    def _get_or_create_v4_sock(self, peer: tuple[str, int], now: float) -> Optional[socket.socket]:
        rec = self._peers.get(peer)
        if rec is not None:
            self._peers[peer] = (rec[0], now)
            return rec[0]
        if len(self._peers) >= self.max_peers:
            # Evict stalest peer
            oldest_peer = min(self._peers.items(), key=lambda kv: kv[1][1])[0]
            old_sock, _ = self._peers.pop(oldest_peer)
            self._v4_to_peer.pop(old_sock, None)
            try:
                old_sock.close()
            except Exception:
                pass
        v4_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        _tune_udp_socket(v4_sock, low_delay=True)
        # Bind 0.0.0.0 so Windows automatically routes & receives replies regardless of multi-NIC/TUN target_ipv4
        v4_sock.bind(("0.0.0.0", 0))
        v4_sock.setblocking(False)
        self._peers[peer] = (v4_sock, now)
        self._v4_to_peer[v4_sock] = peer
        return v4_sock

    def _run_loop(self) -> None:
        _elevate_relay_thread_priority()
        buf = bytearray(65536)
        mv = memoryview(buf)
        try:
            while not self._stop_evt.is_set():
                now = time.monotonic()
                if (now - self.last_active) > self.idle_timeout:
                    break
                # Prioritize _v6_sock (inbound Browser mouse/keyboard/RTCP NACK) ahead of bulk outbound video
                rlist = [self._v6_sock] + list(self._v4_to_peer.keys())
                try:
                    readable, _, _ = select.select(rlist, [], [], 0.25)
                except Exception:
                    if self._stop_evt.is_set():
                        break
                    time.sleep(0.05)
                    continue
                if not readable:
                    continue
                now = time.monotonic()
                for sock in readable:
                    if sock is self._v6_sock:
                        drained = 0
                        while drained < 64:
                            try:
                                n, addr = self._v6_sock.recvfrom_into(mv)
                            except BlockingIOError:
                                break
                            except ConnectionResetError:
                                continue
                            except OSError as exc:
                                if getattr(exc, "winerror", 0) == 10054:
                                    continue
                                break
                            except Exception:
                                break
                            drained += 1
                            if n <= 0:
                                continue
                            peer = (addr[0], int(addr[1]))
                            self._seen_inbound_v6.add(peer)
                            is_stun_resp = n >= 20 and buf[0] == 0x01 and buf[1] == 0x01 and buf[4:8] == STUN_MAGIC_BYTES
                            # Swallow STUN 0x0101 replies to our synthetic SPI-opening punch packets so webrtc-rs never sees unknown txids
                            if is_stun_resp and self._punch_txids and bytes(buf[8:20]) in self._punch_txids:
                                self.v6_punch_acks += 1
                                self.last_active = now
                                continue
                            v4_sock = self._get_or_create_v4_sock(peer, now)
                            if v4_sock is None:
                                continue
                            # Reverse fast path: rewrite browser's STUN 0x0101 IPv6 XOR-MAPPED-ADDRESS -> IPv4 for webrtc-rs Udp4
                            if is_stun_resp and self.offer_pwd:
                                raw_b = bytes(mv[:n])
                                out_v4 = rewrite_stun_response_xormapped_ipv4(
                                    raw_b, self.target[0], self.target[1], self.offer_pwd
                                )
                                if out_v4 is not raw_b:
                                    self.stun_rev_rewrites += 1
                                try:
                                    v4_sock.sendto(out_v4, self.target)
                                    self.packets_v6_to_v4 += 1
                                    self.last_active = now
                                except Exception:
                                    pass
                            else:
                                try:
                                    v4_sock.sendto(mv[:n], self.target)
                                    self.packets_v6_to_v4 += 1
                                    self.last_active = now
                                except Exception:
                                    pass
                    else:
                        peer = self._v4_to_peer.get(sock)
                        if peer is None:
                            continue
                        peer_v6 = (peer[0], peer[1], 0, 0)
                        drained = 0
                        batch_bytes = 0
                        while drained < 32:
                            try:
                                n, _src = sock.recvfrom_into(mv)
                            except BlockingIOError:
                                break
                            except ConnectionResetError:
                                continue
                            except OSError as exc:
                                if getattr(exc, "winerror", 0) == 10054:
                                    continue
                                break
                            except Exception:
                                break
                            drained += 1
                            if n <= 0:
                                continue
                            # Fast path: only inspect STUN Binding Success Response (0x0101 + magic cookie)
                            if n >= 20 and buf[0] == 0x01 and buf[1] == 0x01 and buf[4:8] == STUN_MAGIC_BYTES:
                                raw_b = bytes(mv[:n])
                                out = rewrite_stun_response_xormapped_ipv6(raw_b, peer[0], peer[1], self.ice_pwd)
                                if out is not raw_b:
                                    self.stun_rewrites += 1
                                try:
                                    self._v6_sock.sendto(out, peer_v6)
                                    dlen = len(out)
                                    self.packets_v4_to_v6 += 1
                                    self.bytes_v4_to_v6 += dlen
                                    self.last_active = now
                                    batch_bytes += dlen
                                except Exception:
                                    pass
                            else:
                                try:
                                    self._v6_sock.sendto(mv[:n], peer_v6)
                                    self.packets_v4_to_v6 += 1
                                    self.bytes_v4_to_v6 += n
                                    self.last_active = now
                                    batch_bytes += n
                                except Exception:
                                    pass
                        if batch_bytes > self.peak_burst_bytes_1ms:
                            self.peak_burst_bytes_1ms = batch_bytes
        finally:
            self._close_sockets()

    def _close_sockets(self) -> None:
        try:
            self._v6_sock.close()
        except Exception:
            pass
        for s in list(self._v4_to_peer.keys()):
            try:
                s.close()
            except Exception:
                pass
        self._peers.clear()
        self._v4_to_peer.clear()

    def close(self) -> None:
        self._stop_evt.set()
        self._close_sockets()

    def is_alive(self) -> bool:
        return not self._stop_evt.is_set() and self._thread.is_alive()

    def telemetry(self) -> dict[str, Any]:
        return {
            "v6_port": self.v6_port,
            "packets_v6_to_v4": self.packets_v6_to_v4,
            "packets_v4_to_v6": self.packets_v4_to_v6,
            "bytes_v4_to_v6": self.bytes_v4_to_v6,
            "stun_rewrites": self.stun_rewrites,
            "stun_rev_rewrites": self.stun_rev_rewrites,
            "v6_punches_sent": self.v6_punches_sent,
            "peak_burst_bytes_1ms": self.peak_burst_bytes_1ms,
            "peak_burst_mbps": round((self.peak_burst_bytes_1ms * 8) / 1000.0, 1),
            "paced_micro_yields": self.paced_micro_yields,
        }


def strip_relay_candidates_from_sdp(sdp: str) -> str:
    """Single-sided TURN optimization: strip host's own `typ relay` candidates from Answer SDP
    when host UDP outbound is open so media uses at most ONE TURN allocation (Browser -> TURN -> Host)
    instead of wasteful double-relay (Browser -> TURN A -> TURN B -> Host)."""
    if not sdp or "typ relay" not in sdp.lower():
        return sdp
    sep = "\r\n" if "\r\n" in sdp else "\n"
    lines = sdp.split(sep)
    kept = [
        ln for ln in lines
        if not re.match(r"^a=candidate:.*\btyp\s+relay\b", ln.strip(), re.IGNORECASE)
    ]
    return sep.join(kept)


class IPv6UdpBridgeManager:
    """Manages per-WebRTC-session IPv6 UDP bridges and Answer SDP candidate enrichment."""

    def __init__(
        self,
        port_mapper: Optional[PortMapper] = None,
        log_cb: Optional[Callable[[str], None]] = None,
        max_sessions: int = 4,
    ) -> None:
        self._port_mapper = port_mapper
        self._log = log_cb or (lambda _m: None)
        self._max_sessions = max(1, int(max_sessions))
        self._lock = threading.Lock()
        self._sessions: dict[str, _IPv6UdpBridgeSession] = {}

    def _prune_dead(self) -> None:
        dead = [k for k, s in self._sessions.items() if not s.is_alive()]
        for k in dead:
            self._sessions.pop(k, None)

    def enhance_answer_sdp(
        self,
        sdp: str,
        location: str = "",
        offer_sdp: str = "",
        single_sided_turn: bool = False,
        extra_v6_peers: Optional[list[tuple[str, int]]] = None,
    ) -> str:
        """Given a moonlight-web Answer SDP, spin up an IPv6 UDP bridge (when host has global IPv6),
        punch outbound IPv6 SPI pinholes toward browser candidates, inject IPv6 `host` + verified
        port-mapped IPv4 `srflx` candidates, and optionally apply single-sided TURN optimization."""
        if not sdp or "v=0" not in sdp:
            return sdp
        target, ice_pwd, v4_cands = parse_answer_sdp_targets(sdp)
        if not target:
            return sdp

        ans_ufrag, _ans_pwd, _ = parse_sdp_ice_creds_and_v6(sdp)
        off_ufrag, off_pwd, off_v6_peers = parse_sdp_ice_creds_and_v6(offer_sdp)
        merged_v6_peers: list[tuple[str, int]] = list(off_v6_peers)
        seen_v6 = set(merged_v6_peers)
        for peer_v6 in (extra_v6_peers or []):
            if peer_v6 not in seen_v6:
                seen_v6.add(peer_v6)
                merged_v6_peers.append(peer_v6)

        target_ip, target_port = target
        extra_cands: list[str] = []

        # 1. Inject IPv6 host candidate(s) backed by a dedicated per-session UDP bridge
        v6_addrs = get_global_ipv6_addresses(max_addrs=2)
        if v6_addrs:
            session_key = (location or f"{target_ip}:{target_port}:{time.monotonic()}").strip()
            try:
                bridge = _IPv6UdpBridgeSession(
                    session_key=session_key,
                    target_ipv4=target_ip,
                    target_port=target_port,
                    ice_pwd=ice_pwd,
                    answer_ufrag=ans_ufrag,
                    offer_ufrag=off_ufrag,
                    offer_pwd=off_pwd,
                    initial_v6_peers=merged_v6_peers,
                )
                with self._lock:
                    self._prune_dead()
                    old = self._sessions.pop(session_key, None)
                    if old is not None:
                        old.close()
                    while len(self._sessions) >= self._max_sessions:
                        oldest_k = min(self._sessions.items(), key=lambda kv: kv[1].created_at)[0]
                        evicted = self._sessions.pop(oldest_k)
                        evicted.close()
                    self._sessions[session_key] = bridge
                for idx, v6 in enumerate(v6_addrs):
                    # High host-candidate priority (RFC 8445: type_pref=126, local_pref=65535-idx)
                    prio = (126 << 24) | ((65535 - idx) << 8) | 255
                    extra_cands.append(
                        f"a=candidate:lnxv6{idx} 1 udp {prio} {v6} {bridge.v6_port} typ host generation 0"
                    )
                self._log(
                    f"[IPv6直连桥] 已为会话建立 IPv6 UDP 转发 [::]:{bridge.v6_port} -> {target_ip}:{target_port} "
                    f"(注入 {len(v6_addrs)} 条公网 IPv6 host 候选, 初始穿透包={bridge.v6_punches_sent})"
                )
            except Exception as exc:
                self._log(f"[IPv6直连桥] 创建转发器失败: {exc}")

        # 2. If gateway port mapping mapped this internal port to a verified public IPv4,
        #    inject an explicit `srflx` candidate (handles non-1:1 external ports without restarting moonlight-web!)
        if self._port_mapper is not None:
            mapped = self._port_mapper.get_mapped_external_port(target_port)
            if mapped:
                ext_ip, ext_port = mapped
                already_present = any(ip == ext_ip and p == ext_port for ip, p, _t in v4_cands)
                if not already_present:
                    # RFC 8445 srflx priority: type_pref=100, local_pref=65530
                    prio_srflx = (100 << 24) | (65530 << 8) | 255
                    extra_cands.append(
                        f"a=candidate:lnxpm0 1 udp {prio_srflx} {ext_ip} {ext_port} "
                        f"typ srflx raddr {target_ip} rport {target_port} generation 0"
                    )
                    self._log(f"[NAT映射] 已向 Answer SDP 注入网关映射公网候选 {ext_ip}:{ext_port} -> {target_ip}:{target_port}")

        out_sdp = inject_candidates_into_sdp(sdp, extra_cands) if extra_cands else sdp
        # 3. Single-sided TURN: when host has non-relay direct/srflx candidates and UDP outbound is open,
        #    strip host's own `typ relay` so browser TURN relays directly to host (1 TURN hop instead of 2).
        if single_sided_turn:
            has_direct = bool(extra_cands) or any(t in ("host", "srflx") for _i, _p, t in v4_cands)
            if has_direct:
                stripped = strip_relay_candidates_from_sdp(out_sdp)
                if stripped != out_sdp:
                    self._log("[单侧TURN] 已剔除被控端冗余 relay 候选，避免双端双重中继绕路")
                    out_sdp = stripped
        return out_sdp

    def punch_from_trickle(self, location_or_path: str, trickle_body: str) -> int:
        """When Trickle ICE PATCH arrives with browser's newly gathered IPv6 candidate(s),
        immediately fire outbound IPv6 STUN hole-punching packets on the matching bridge session."""
        if not trickle_body:
            return 0
        _u, _p, v6_peers = parse_sdp_ice_creds_and_v6(trickle_body)
        if not v6_peers:
            return 0
        key = (location_or_path or "").strip()
        total = 0
        with self._lock:
            self._prune_dead()
            targets = [
                s for k, s in self._sessions.items()
                if not key or k == key or key.endswith(k) or k.endswith(key)
            ]
            if not targets and len(self._sessions) == 1:
                targets = list(self._sessions.values())
        for sess in targets:
            sent = sess.punch_ipv6_candidates(v6_peers)
            if sent > 0:
                total += sent
                self._log(f"[IPv6直连桥] 收到 Trickle ICE IPv6 候选，已主动外发 {sent} 路 IPv6 防火墙穿透探测包")
        return total

    def close_session(self, location_or_path: str) -> None:
        key = (location_or_path or "").strip()
        if not key:
            return
        with self._lock:
            to_close = [
                k for k in list(self._sessions.keys())
                if k == key or key.endswith(k) or k.endswith(key)
            ]
            for k in to_close:
                s = self._sessions.pop(k, None)
                if s is not None:
                    s.close()

    def close_all(self) -> None:
        with self._lock:
            sessions = list(self._sessions.values())
            self._sessions.clear()
        for s in sessions:
            s.close()


# ==============================================================================
# 4. ZeroTier-Style Dual-Stack ICE-Lite P2P Probe Responder (Post-Relay Upgrade)
# ==============================================================================


def _build_stun_binding_response(
    txid: bytes,
    peer_ip: str,
    peer_port: int,
    ice_pwd: str,
    is_ipv6: bool = False,
) -> bytes:
    """Build an RFC 5389 / RFC 8445 STUN Binding Success Response (0x0101) with
    XOR-MAPPED-ADDRESS (IPv4 or IPv6), MESSAGE-INTEGRITY (HMAC-SHA1), and FINGERPRINT (CRC32)."""
    xport = int(peer_port) ^ (STUN_MAGIC_COOKIE >> 16)
    if is_ipv6:
        v6_bytes = ipaddress.IPv6Address(peer_ip.split("%", 1)[0]).packed
        xor_key = STUN_MAGIC_BYTES + txid
        xaddr = bytes(a ^ b for a, b in zip(v6_bytes, xor_key))
        xma_val = struct.pack("!BBH16s", 0, 0x02, xport, xaddr)
    else:
        xip = struct.unpack("!I", socket.inet_aton(peer_ip))[0] ^ STUN_MAGIC_COOKIE
        xma_val = struct.pack("!BBHI", 0, 0x01, xport, xip)

    body = struct.pack("!HH", 0x0020, len(xma_val)) + xma_val

    # MESSAGE-INTEGRITY (RFC 5389 Section 15.4)
    mi_len = len(body) + 24
    hdr_mi = struct.pack("!HHI12s", 0x0101, mi_len, STUN_MAGIC_COOKIE, txid)
    digest = hmac.new(ice_pwd.encode("utf-8"), hdr_mi + body, hashlib.sha1).digest()
    body += struct.pack("!HH", 0x0008, 20) + digest

    # FINGERPRINT (RFC 5389 Section 15.5)
    fp_len = len(body) + 8
    hdr_fp = struct.pack("!HHI12s", 0x0101, fp_len, STUN_MAGIC_COOKIE, txid)
    crc = (zlib.crc32(hdr_fp + body) ^ STUN_FINGERPRINT_XOR) & 0xFFFFFFFF
    body += struct.pack("!HHI", 0x8028, 4, crc)

    return struct.pack("!HHI12s", 0x0101, len(body), STUN_MAGIC_COOKIE, txid) + body


def _build_stun_binding_request(
    remote_ufrag: str,
    local_ufrag: str,
    remote_pwd: str,
    priority: int = 1853824767,
) -> bytes:
    """Build an RFC 8445 ICE STUN Binding Request to punch outbound NAT pinholes toward browser candidates."""
    txid = os.urandom(12)
    uname = f"{remote_ufrag}:{local_ufrag}".encode("utf-8")
    pad = (4 - (len(uname) % 4)) % 4
    body = struct.pack("!HH", 0x0006, len(uname)) + uname + (b"\x00" * pad)
    # PRIORITY (0x0024) + ICE-CONTROLLED (0x8029)
    body += struct.pack("!HHI", 0x0024, 4, priority)
    body += struct.pack("!HHQ", 0x8029, 8, struct.unpack("!Q", os.urandom(8))[0])

    mi_len = len(body) + 24
    hdr_mi = struct.pack("!HHI12s", 0x0001, mi_len, STUN_MAGIC_COOKIE, txid)
    digest = hmac.new(remote_pwd.encode("utf-8"), hdr_mi + body, hashlib.sha1).digest()
    body += struct.pack("!HH", 0x0008, 20) + digest

    fp_len = len(body) + 8
    hdr_fp = struct.pack("!HHI12s", 0x0001, fp_len, STUN_MAGIC_COOKIE, txid)
    crc = (zlib.crc32(hdr_fp + body) ^ STUN_FINGERPRINT_XOR) & 0xFFFFFFFF
    body += struct.pack("!HHI", 0x8028, 4, crc)
    return struct.pack("!HHI12s", 0x0001, len(body), STUN_MAGIC_COOKIE, txid) + body


def _parse_offer_sdp_for_probe(offer_sdp: str) -> dict[str, Any]:
    """Extract mid, ice-ufrag, ice-pwd, sctp-port, and direct browser candidates from an Offer SDP."""
    mid = "0"
    ufrag = ""
    pwd = ""
    sctp_port = "5000"
    cands: list[tuple[str, int, bool]] = []  # (ip, port, is_v6)
    for raw in (offer_sdp or "").splitlines():
        ln = raw.strip()
        if ln.startswith("a=mid:") and mid == "0":
            mid = ln.split(":", 1)[1].strip() or "0"
        elif ln.startswith("a=ice-ufrag:") and not ufrag:
            ufrag = ln.split(":", 1)[1].strip()
        elif ln.startswith("a=ice-pwd:") and not pwd:
            pwd = ln.split(":", 1)[1].strip()
        elif ln.startswith("a=sctp-port:"):
            sctp_port = ln.split(":", 1)[1].strip() or "5000"
        elif ln.startswith("a=candidate:"):
            mc = _SDP_CAND_RE.match(ln)
            if mc and mc.group(3).lower() == "udp" and mc.group(7).lower() != "relay":
                ip_s = mc.group(5)
                port = int(mc.group(6))
                try:
                    ip_obj = ipaddress.ip_address(ip_s)
                    if not ip_obj.is_loopback and not ip_obj.is_link_local:
                        cands.append((str(ip_obj), port, isinstance(ip_obj, ipaddress.IPv6Address)))
                except Exception:
                    pass
    return {"mid": mid, "ufrag": ufrag, "pwd": pwd, "sctp_port": sctp_port, "candidates": cands}


class _P2PProbeSession:
    """Short-lived (8s) dual-stack ICE-Lite STUN responder for ZeroTier-style P2P reachability probing."""

    def __init__(
        self,
        probe_id: str,
        offer_info: dict[str, Any],
        port_mapper: Optional[PortMapper] = None,
        self_stun_host: str = "",
        self_stun_port: int = 43478,
        ttl_secs: float = 8.5,
    ) -> None:
        self.probe_id = probe_id
        self.host_ufrag = os.urandom(4).hex()
        self.host_pwd = os.urandom(16).hex()
        self.browser_ufrag = str(offer_info.get("ufrag") or "")
        self.browser_pwd = str(offer_info.get("pwd") or "")
        self.created_at = time.monotonic()
        self.deadline = self.created_at + max(3.0, float(ttl_secs))
        self.checks_v4 = 0
        self.checks_v6 = 0
        self._stop_evt = threading.Event()

        # 1. Bind IPv4 probe socket (prefer an available mapped port inside PortMapper range!)
        self._v4_sock: Optional[socket.socket] = None
        self.v4_local_port = 0
        self.v4_mapped_ext: Optional[tuple[str, int]] = None
        self.v4_stun_ext: Optional[tuple[str, int]] = None

        v4_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        bound_mapped = False
        if port_mapper is not None:
            # Try highest port in range first so we never collide with moonlight-web's lowest ports
            for p in range(port_mapper.port_max, port_mapper.port_min - 1, -1):
                try:
                    v4_sock.bind(("0.0.0.0", p))
                    self.v4_local_port = p
                    self.v4_mapped_ext = port_mapper.get_mapped_external_port(p)
                    bound_mapped = True
                    break
                except OSError:
                    continue
        if not bound_mapped:
            v4_sock.bind(("0.0.0.0", 0))
            self.v4_local_port = int(v4_sock.getsockname()[1])

        # Discover STUN external mapping of THIS exact IPv4 probe socket (<0.6s fast check)
        v4_sock.settimeout(0.5)
        stun_targets = []
        if self_stun_host:
            stun_targets.append((self_stun_host, int(self_stun_port or 43478)))
        stun_targets.extend([("stun.hitv.com", 3478), ("stun.chat.bilibili.com", 3478)])
        for sh, sp in stun_targets:
            res = stun_mapped_addr(v4_sock, sh, sp)
            if res:
                self.v4_stun_ext = res
                break
        v4_sock.setblocking(False)
        self._v4_sock = v4_sock

        # 2. Bind IPv6 probe socket if host has global IPv6 (or loopback for local tests)
        self._v6_sock: Optional[socket.socket] = None
        self.v6_port = 0
        self.v6_addrs = get_global_ipv6_addresses(max_addrs=2)
        try:
            v6_sock = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
            try:
                v6_sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            except Exception:
                pass
            v6_sock.bind(("::", 0))
            v6_sock.setblocking(False)
            self.v6_port = int(v6_sock.getsockname()[1])
            self._v6_sock = v6_sock
        except Exception:
            self._v6_sock = None

        # 3. Fire simultaneous outbound STUN hole-punching packets toward browser's direct candidates
        if self.browser_ufrag and self.browser_pwd and offer_info.get("candidates"):
            punch_pkt = _build_stun_binding_request(self.browser_ufrag, self.host_ufrag, self.browser_pwd)
            for cip, cport, is_v6 in offer_info["candidates"][:8]:
                try:
                    if is_v6 and self._v6_sock is not None:
                        self._v6_sock.sendto(punch_pkt, (cip, cport, 0, 0))
                    elif (not is_v6) and self._v4_sock is not None:
                        self._v4_sock.sendto(punch_pkt, (cip, cport))
                except Exception:
                    pass

        # 4. Build valid RFC 8445 ICE-Lite Answer SDP containing ONLY direct P2P candidates (ZERO TURN!)
        self.answer_sdp = self._build_answer_sdp(offer_info)

        self._thread = threading.Thread(
            target=self._run_loop,
            name=f"LumiNoxe-P2PProbe-{probe_id}",
            daemon=True,
        )
        self._thread.start()

    def _build_answer_sdp(self, offer_info: dict[str, Any]) -> str:
        mid = str(offer_info.get("mid") or "0")
        sctp_port = str(offer_info.get("sctp_port") or "5000")
        # Valid SHA-256 fingerprint syntax (ICE connectivity checks complete before DTLS cert check)
        fp_hex = ":".join(f"{b:02X}" for b in hashlib.sha256(self.host_pwd.encode("utf-8")).digest())
        lan_ip = detect_lan_ipv4()
        cands: list[str] = []
        seen: set[tuple[str, int]] = set()

        # Priority 1: Global IPv6 host candidates
        if self._v6_sock is not None and self.v6_port > 0:
            for idx, v6 in enumerate(self.v6_addrs):
                prio = (126 << 24) | ((65535 - idx) << 8) | 255
                cands.append(f"a=candidate:prbv6{idx} 1 udp {prio} {v6} {self.v6_port} typ host generation 0")
                seen.add((v6, self.v6_port))

        # Priority 2: Local LAN IPv4 host candidate (same-LAN fast path)
        if lan_ip and self.v4_local_port > 0:
            prio_lan = (126 << 24) | (65520 << 8) | 255
            cands.append(f"a=candidate:prbv4h 1 udp {prio_lan} {lan_ip} {self.v4_local_port} typ host generation 0")
            seen.add((lan_ip, self.v4_local_port))

        # Priority 3: Gateway-mapped public IPv4 srflx candidate (PCP/NAT-PMP/UPnP)
        if self.v4_mapped_ext and self.v4_mapped_ext not in seen:
            ext_ip, ext_port = self.v4_mapped_ext
            prio_pm = (100 << 24) | (65535 << 8) | 255
            cands.append(
                f"a=candidate:prbv4m 1 udp {prio_pm} {ext_ip} {ext_port} "
                f"typ srflx raddr {lan_ip} rport {self.v4_local_port} generation 0"
            )
            seen.add(self.v4_mapped_ext)

        # Priority 4: Socket-exact STUN srflx candidate
        if self.v4_stun_ext and self.v4_stun_ext not in seen:
            st_ip, st_port = self.v4_stun_ext
            prio_st = (100 << 24) | (65525 << 8) | 255
            cands.append(
                f"a=candidate:prbv4s 1 udp {prio_st} {st_ip} {st_port} "
                f"typ srflx raddr {lan_ip} rport {self.v4_local_port} generation 0"
            )
            seen.add(self.v4_stun_ext)

        lines = [
            "v=0",
            f"o=- {int(time.time())} 2 IN IP4 127.0.0.1",
            "s=-",
            "t=0 0",
            f"a=group:BUNDLE {mid}",
            "a=ice-lite",
            "a=msid-semantic: WMS",
            "m=application 9 UDP/DTLS/SCTP webrtc-datachannel",
            "c=IN IP4 0.0.0.0",
            f"a=ice-ufrag:{self.host_ufrag}",
            f"a=ice-pwd:{self.host_pwd}",
            "a=ice-options:trickle",
            f"a=fingerprint:sha-256 {fp_hex}",
            "a=setup:passive",
            f"a=mid:{mid}",
            f"a=sctp-port:{sctp_port}",
            "a=max-message-size:262144",
            *cands,
            "a=end-of-candidates",
            "",
        ]
        return "\r\n".join(lines)

    def _run_loop(self) -> None:
        _elevate_relay_thread_priority()
        try:
            socks = [s for s in (self._v4_sock, self._v6_sock) if s is not None]
            while not self._stop_evt.is_set() and time.monotonic() < self.deadline and socks:
                try:
                    readable, _, _ = select.select(socks, [], [], 0.2)
                except Exception:
                    break
                for sock in readable:
                    is_v6 = sock is self._v6_sock
                    while True:
                        try:
                            data, addr = sock.recvfrom(4096)
                        except BlockingIOError:
                            break
                        except Exception:
                            break
                        # Respond to RFC 5389 / 8445 STUN Binding Requests (0x0001 + magic cookie)
                        if len(data) >= 20 and data[0:2] == b"\x00\x01" and data[4:8] == STUN_MAGIC_BYTES:
                            txid = data[8:20]
                            peer_ip = str(addr[0])
                            peer_port = int(addr[1])
                            resp = _build_stun_binding_response(
                                txid, peer_ip, peer_port, self.host_pwd, is_ipv6=is_v6
                            )
                            try:
                                if is_v6:
                                    sock.sendto(resp, (peer_ip, peer_port, 0, 0))
                                    self.checks_v6 += 1
                                else:
                                    sock.sendto(resp, (peer_ip, peer_port))
                                    self.checks_v4 += 1
                            except Exception:
                                pass
        finally:
            self._close_sockets()

    def _close_sockets(self) -> None:
        for s in (self._v4_sock, self._v6_sock):
            if s is not None:
                try:
                    s.close()
                except Exception:
                    pass
        self._v4_sock = None
        self._v6_sock = None

    def close(self) -> None:
        self._stop_evt.set()
        self._close_sockets()

    def is_alive(self) -> bool:
        return not self._stop_evt.is_set() and time.monotonic() < self.deadline and self._thread.is_alive()


class P2PProbeResponder:
    """Manages short-lived dual-stack ICE-Lite probe sessions for background P2P reachability checks."""

    def __init__(
        self,
        port_mapper: Optional[PortMapper] = None,
        log_cb: Optional[Callable[[str], None]] = None,
        max_probes: int = 4,
    ) -> None:
        self._port_mapper = port_mapper
        self._log = log_cb or (lambda _m: None)
        self._max_probes = max(1, int(max_probes))
        self._lock = threading.Lock()
        self._probes: dict[str, _P2PProbeSession] = {}

    def handle_probe_offer(
        self,
        offer_sdp: str,
        self_stun_host: str = "",
        self_stun_port: int = 43478,
        ttl_secs: float = 8.5,
    ) -> dict[str, Any]:
        """Accept a browser DataChannel-only Offer SDP and return a direct-only ICE-Lite Answer SDP."""
        info = _parse_offer_sdp_for_probe(offer_sdp)
        pid = os.urandom(6).hex()
        sess = _P2PProbeSession(
            probe_id=pid,
            offer_info=info,
            port_mapper=self._port_mapper,
            self_stun_host=self_stun_host,
            self_stun_port=self_stun_port,
            ttl_secs=ttl_secs,
        )
        with self._lock:
            for k in [k for k, v in self._probes.items() if not v.is_alive()]:
                self._probes.pop(k, None)
            while len(self._probes) >= self._max_probes:
                oldest = min(self._probes.items(), key=lambda kv: kv[1].created_at)[0]
                self._probes.pop(oldest).close()
            self._probes[pid] = sess
        return {
            "ok": True,
            "probe_id": pid,
            "answer_sdp": sess.answer_sdp,
            "has_ipv6": bool(sess.v6_addrs and sess.v6_port > 0),
            "has_mapped_ipv4": bool(sess.v4_mapped_ext),
            "has_stun_ipv4": bool(sess.v4_stun_ext),
        }

    def close_all(self) -> None:
        with self._lock:
            items = list(self._probes.values())
            self._probes.clear()
        for s in items:
            s.close()


# ==============================================================================
# 5. Clean-Room Native-to-Native Aggressive P2P Puncher & LAN Helper Bridge
# ==============================================================================
# When a controlling web browser sits on a LAN that ALSO has an online LumiNoxe
# client ("helper"), Hub coordinates native-to-native punching between Helper B
# and Host A across 3 escalating router-safe stages:
#   Stage 1: Direct LAN / Dual IPv6 SPI / Verified UPnP-PCP / STUN Direct
#   Stage 2: NAT Port-Stride Prediction & PBA (Port-Block Allocation) Window
#   Stage 3: Birthday Paradox Bounded Multi-Port UDP Collision (with HMAC auth)
# Once ANY pair wins, all non-winning sockets are immediately closed and Helper B
# exposes a local LAN IPv4 UDP port injected into Answer SDP as `typ host`,
# giving pure-browser clients native-grade aggressive P2P with zero install!

_PUNCH_MAGIC = b"LNXP"
_DATA_MAGIC = b"LNXD"
_PUNCH_SYN = 0
_PUNCH_SYN_ACK = 1
_PUNCH_ACK = 2
_PUNCH_KEEPALIVE = 3


def _punch_session_tag(secret: bytes) -> bytes:
    return hashlib.sha256(secret + b":tag").digest()[:4]


def _punch_obf_magic(secret: bytes) -> bytes:
    return hmac.new(secret, b":lnxp-obf-v2", hashlib.sha256).digest()[:4]


def _data_obf_magic(secret: bytes) -> bytes:
    return hmac.new(secret, b":lnxd-obf-v2", hashlib.sha256).digest()[:4]


def _pack_punch_packet(secret: bytes, stage: int, kind: int, seq: int = 0, sender_role: str = "") -> bytes:
    """Pack an obfuscated, randomly padded, HMAC-authenticated punch probe (anti-DPI v2)."""
    tag = _punch_session_tag(secret)
    obf_magic = _punch_obf_magic(secret)
    nonce = os.urandom(8)
    role_bit = 0x80 if sender_role == "helper" else 0x00
    stg_byte = role_bit | (int(stage) & 0x7F)
    plain_8 = struct.pack("!BB4sH", stg_byte, int(kind) & 0xFF, tag, int(seq) & 0xFFFF)
    mask = hmac.new(secret, b":lnxp-mask" + nonce, hashlib.sha256).digest()[:8]
    masked_8 = bytes(a ^ b for a, b in zip(plain_8, mask))
    head = obf_magic + nonce + masked_8
    pad = os.urandom(int.from_bytes(os.urandom(1), "big") % 16)
    mac = hmac.new(secret, head + pad, hashlib.sha256).digest()[:16]
    return head + mac + pad


def _unpack_punch_packet(data: bytes, secret: bytes, expect_peer_of: str = "") -> Optional[tuple[int, int, int]]:
    """Verify HMAC-SHA256 on v2 obfuscated or v1 legacy punch control packets; return `(stage, kind, seq)` or None."""
    n = len(data)
    if n < 36 or n > 64:
        return None
    expected_tag = _punch_session_tag(secret)
    obf_magic = _punch_obf_magic(secret)
    if data[:4] == obf_magic:
        nonce = data[4:12]
        pad = data[36:]
        expected_mac = hmac.new(secret, data[:20] + pad, hashlib.sha256).digest()[:16]
        if not hmac.compare_digest(data[20:36], expected_mac):
            return None
        mask = hmac.new(secret, b":lnxp-mask" + nonce, hashlib.sha256).digest()[:8]
        plain_8 = bytes(a ^ b for a, b in zip(data[12:20], mask))
        stg_byte, kind, tag, seq = struct.unpack("!BB4sH", plain_8)
        if tag != expected_tag:
            return None
    elif n == 36 and data[:4] == _PUNCH_MAGIC:
        stg_byte, kind, tag, seq = struct.unpack("!BB4sH", data[4:12])
        if tag != expected_tag:
            return None
        expected_mac = hmac.new(secret, data[:20], hashlib.sha256).digest()[:16]
        if not hmac.compare_digest(data[20:36], expected_mac):
            return None
    else:
        return None
    sender_role = "helper" if (stg_byte & 0x80) else "host"
    if expect_peer_of and sender_role == expect_peer_of:
        return None
    return (stg_byte & 0x7F), kind, seq


def generate_stride_and_pba_ports(base_port: int, stride: int = 0, allocation: str = "unknown") -> list[int]:
    """Generate targeted port candidates around `base_port` for sequential/stride NAT & PBA port blocks."""
    if not (1024 <= base_port <= 65535):
        return []
    out: list[int] = []
    seen: set[int] = set()

    def _add(p: int) -> None:
        if 1024 <= p <= 65535 and p not in seen:
            seen.add(p)
            out.append(p)

    # 1. Exact measured stride multiples first
    if stride != 0 and abs(stride) <= 64:
        for k in range(1, 13):
            _add(base_port + k * stride)
            _add(base_port - k * stride)
    # 2. Classic sequential NAT neighborhood (+/- 20)
    for delta in range(1, 21):
        _add(base_port + delta)
        _add(base_port - delta)
    # 3. PBA (Port-Block Allocation) 64-port aligned block scan
    if allocation == "pba_block":
        blk_start = max(1024, base_port & ~63)
        for off in range(0, 64, 2):
            _add(blk_start + off)
            _add(blk_start + off + 1)
    return out[:64]


def generate_birthday_ports(
    secret: bytes,
    role: str,
    base_port: int,
    count: int = 256,
    salt: str = "p1",
    exclude: Optional[set[int]] = None,
) -> list[int]:
    """Generate unique deterministic pseudo-random UDP target ports across [1024..65535]
    for Birthday Paradox NAT traversal (covering full non-privileged port space)."""
    out: list[int] = []
    seen: set[int] = set(exclude or ())
    h_idx = 0
    # Seed a small portion in +/- 256 neighborhood around STUN base_port (catches loose PBA / busy NATs)
    near_quota = min(count // 8, 48) if (1024 <= base_port <= 65535 and salt == "p1") else 0
    while len(out) < near_quota and h_idx < 512:
        digest = hashlib.sha256(secret + f":{role}:{salt}:near:{h_idx}".encode("ascii")).digest()
        h_idx += 1
        off = (struct.unpack("!H", digest[:2])[0] % 513) - 256
        p = base_port + off
        if 1024 <= p <= 65535 and p not in seen:
            seen.add(p)
            out.append(p)
    # Remaining probes uniformly distributed across full non-privileged UDP range [1024..65535]
    max_iters = max(4096, count * 6)
    uni_idx = 0
    while len(out) < count and uni_idx < max_iters:
        digest = hashlib.sha256(secret + f":{role}:{salt}:uni:{uni_idx}".encode("ascii")).digest()
        uni_idx += 1
        # Extract up to 8 candidate ports per SHA-256 block for speed
        for off_b in range(0, 16, 2):
            if len(out) >= count:
                break
            p = 1024 + (struct.unpack("!H", digest[off_b : off_b + 2])[0] % 64512)
            if p not in seen:
                seen.add(p)
                out.append(p)
    return out


class _AggressivePunchSession:
    """Native-to-native aggressive UDP puncher + transparent WebRTC datagram relay session."""

    def __init__(
        self,
        punch_id: str,
        role: str,
        secret_hex: str,
        port_mapper: Optional[PortMapper] = None,
        self_stun_host: str = "",
        self_stun_port: int = 43478,
        max_birthday_sockets: int = 256,
        idle_timeout: float = 120.0,
        log_cb: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.punch_id = punch_id
        self.role = role  # "host" (Node A) or "helper" (Node B)
        self.secret = bytes.fromhex(secret_hex) if len(secret_hex) >= 16 else hashlib.sha256(secret_hex.encode("utf-8")).digest()[:16]
        self.tag = _punch_session_tag(self.secret)
        # Keep <=320 so Windows Winsock select() FD_SETSIZE (512) is never approached
        self.max_birthday_sockets = max(8, min(320, int(max_birthday_sockets)))
        self.idle_timeout = float(idle_timeout)
        self._log = log_cb or (lambda _m: None)
        self.created_at = time.monotonic()
        self.last_active = self.created_at
        self._stop_evt = threading.Event()
        self._lock = threading.Lock()

        # Target binding (bound once Answer/Offer SDP arrives)
        self.host_target: Optional[tuple[str, int]] = None  # Host A -> moonlight-web (ip, port)
        self.answer_ice_pwd: str = ""
        self.offer_ice_pwd: str = ""
        self._browser_peer: Optional[tuple[str, int]] = None  # Helper B -> nominated browser LAN (ip, port)
        self._media_peer_ts: float = 0.0  # Last time a non-STUN (DTLS/RTP/RTCP) pkt locked _browser_peer
        self._stun_tx_peers: dict[bytes, tuple[tuple[str, int], float]] = {}  # STUN txid -> (baddr, ts)

        # Punching outcome telemetry
        self.established = False
        self.method = ""
        self.bday_role = ""
        self.elapsed_ms = 0
        self.rtt_ms = 0
        self.sockets_opened = 1
        self.probes_sent = 0
        self.packets_tx = 0
        self.packets_rx = 0
        self.stun_rewrites = 0
        self.peer_switches = 0
        self.stun_hijacks_blocked = 0
        self.tx_errors = 0
        self.rx_errors = 0
        self.paced_yields = 0
        self.max_pkt_bytes = 0

        self._win_sock: Optional[socket.socket] = None
        self._win_peer: Optional[tuple[Any, ...]] = None
        self._win_is_v6 = False
        self._local_v4_sock: Optional[socket.socket] = None  # Host A local forward socket to moonlight-web
        self._lan_sock: Optional[socket.socket] = None  # Helper B LAN listener for browser WebRTC

        # 1. Bind primary IPv4 WAN socket (bypassing virtual TUN proxies like Clash/Meta via IP_UNICAST_IF)
        self.lan_ip = detect_lan_ipv4()
        self._tun_bypass_if = detect_tun_bypass_ifindex(self.lan_ip)
        self._v4_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        _tune_udp_socket(self._v4_sock, low_delay=True)
        if self._tun_bypass_if > 0:
            apply_ipv4_unicast_if(self._v4_sock, self._tun_bypass_if)
        bound_mapped = False
        self.mapped_ext: Optional[tuple[str, int]] = None
        if port_mapper is not None:
            for p in range(port_mapper.port_max, port_mapper.port_min - 1, -1):
                try:
                    self._v4_sock.bind(("0.0.0.0", p))
                    self.mapped_ext = port_mapper.get_mapped_external_port(p)
                    bound_mapped = True
                    break
                except OSError:
                    continue
        if not bound_mapped:
            self._v4_sock.bind(("0.0.0.0", 0))
        self.v4_local_port = int(self._v4_sock.getsockname()[1])

        # Fast STUN check on this exact IPv4 socket
        self.pub_ip = ""
        self.pub_port = 0
        self._v4_sock.settimeout(0.35)
        stun_list: list[tuple[str, int]] = []
        if self_stun_host:
            stun_list.append((self_stun_host, int(self_stun_port or 43478)))
        stun_list.extend([("stun.hitv.com", 3478), ("stun.chat.bilibili.com", 3478)])
        for sh, sp in stun_list:
            r = stun_mapped_addr(self._v4_sock, sh, sp)
            if r:
                self.pub_ip, self.pub_port = r
                break
        self._v4_sock.setblocking(False)

        # 2. Bind primary IPv6 socket if global IPv6 is available
        self._v6_sock: Optional[socket.socket] = None
        self.v6_addrs = get_global_ipv6_addresses(max_addrs=2)
        self.v6_port = 0
        if self.v6_addrs:
            try:
                vs = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
                try:
                    vs.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
                except Exception:
                    pass
                _tune_udp_socket(vs, low_delay=False)
                vs.bind(("::", 0))
                vs.setblocking(False)
                self.v6_port = int(vs.getsockname()[1])
                self._v6_sock = vs
                self.sockets_opened += 1
            except Exception:
                self._v6_sock = None

        # 3. Role-specific local WebRTC forward socket (always bind 0.0.0.0 for Windows multi-NIC/TUN safety)
        self.helper_lan_port = 0
        if self.role == "helper":
            ls = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            _tune_udp_socket(ls, low_delay=True)
            ls.bind(("0.0.0.0", 0))
            ls.setblocking(False)
            self.helper_lan_port = int(ls.getsockname()[1])
            self._lan_sock = ls
        else:
            # Host A: pre-bind local forwarding socket so select() watches it immediately on punch win
            ls = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            _tune_udp_socket(ls, low_delay=True)
            ls.bind(("0.0.0.0", 0))
            ls.setblocking(False)
            self._local_v4_sock = ls

        self._bday_socks: list[socket.socket] = []
        self._thread: Optional[threading.Thread] = None

    def ready_info(self) -> dict[str, Any]:
        return {
            "punch_id": self.punch_id,
            "role": self.role,
            "lan_ip": self.lan_ip,
            "v4_local_port": self.v4_local_port,
            "pub_ip": self.pub_ip,
            "pub_port": self.pub_port,
            "mapped_ext": list(self.mapped_ext) if self.mapped_ext else None,
            "v6_addrs": list(self.v6_addrs),
            "v6_port": self.v6_port,
            "helper_lan_ip": self.lan_ip if self.role == "helper" else "",
            "helper_lan_port": self.helper_lan_port,
        }

    def bind_webrtc(
        self,
        target_ipv4: str = "",
        target_port: int = 0,
        answer_ice_pwd: str = "",
        offer_ice_pwd: str = "",
    ) -> None:
        with self._lock:
            if target_ipv4 and target_port:
                self.host_target = (str(target_ipv4), int(target_port))
            if answer_ice_pwd:
                self.answer_ice_pwd = str(answer_ice_pwd)
            if offer_ice_pwd:
                self.offer_ice_pwd = str(offer_ice_pwd)
        if self.role == "host" and self.host_target and self._local_v4_sock is None:
            ls = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            _tune_udp_socket(ls, low_delay=True)
            # Bind 0.0.0.0 so Windows routes/accepts WebRTC UDP across any NIC/TUN/loopback cleanly
            ls.bind(("0.0.0.0", 0))
            ls.setblocking(False)
            self._local_v4_sock = ls

    def start_go(
        self,
        peer_info: dict[str, Any],
        on_result: Optional[Callable[[dict[str, Any]], None]] = None,
        timeout_secs: float = 1.9,
    ) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._run_punch_and_relay,
            args=(peer_info, on_result, float(timeout_secs)),
            name=f"LumiNoxe-AggrP2P-{self.role}-{self.punch_id[:6]}",
            daemon=True,
        )
        self._thread.start()

    def _close_non_winning(self) -> None:
        for s in list(self._bday_socks):
            if s is not self._win_sock:
                try:
                    s.close()
                except Exception:
                    pass
        self._bday_socks = [s for s in self._bday_socks if s is self._win_sock]
        if self._v4_sock is not None and self._v4_sock is not self._win_sock:
            try:
                self._v4_sock.close()
            except Exception:
                pass
            self._v4_sock = None
        if self._v6_sock is not None and self._v6_sock is not self._win_sock:
            try:
                self._v6_sock.close()
            except Exception:
                pass
            self._v6_sock = None

    def _run_punch_and_relay(
        self,
        peer_info: dict[str, Any],
        on_result: Optional[Callable[[dict[str, Any]], None]],
        timeout_secs: float,
    ) -> None:
        t0 = time.monotonic()
        deadline = t0 + max(0.8, timeout_secs)
        peer_lan_ip = str(peer_info.get("lan_ip") or "")
        peer_v4_local = int(peer_info.get("v4_local_port") or 0)
        peer_pub_ip = str(peer_info.get("pub_ip") or "")
        peer_pub_port = int(peer_info.get("pub_port") or 0)
        peer_mapped = peer_info.get("mapped_ext")
        peer_v6_addrs = [str(x) for x in (peer_info.get("v6_addrs") or []) if x]
        peer_v6_port = int(peer_info.get("v6_port") or 0)
        peer_stride = int(peer_info.get("port_stride") or 0)
        peer_alloc = str(peer_info.get("port_allocation") or "unknown")
        self_nat_type = str(peer_info.get("self_nat_type") or "unknown").lower()
        self_nat_level = int(peer_info.get("self_nat_level") or 0)
        peer_nat_type = str(peer_info.get("peer_nat_type") or peer_info.get("nat_type") or "unknown").lower()
        peer_nat_level = int(peer_info.get("peer_nat_level") or peer_info.get("nat_level") or 0)
        same_pub = bool(self.pub_ip and peer_pub_ip and self.pub_ip == peer_pub_ip)

        # If target is loopback (127.x.x.x, e.g. automated tests), clear IP_UNICAST_IF so Winsock routes loopback
        is_loopback_peer = peer_pub_ip.startswith("127.") or (not peer_pub_ip and peer_lan_ip.startswith("127."))
        use_tun_bypass_if = 0 if is_loopback_peer else self._tun_bypass_if
        if is_loopback_peer and self._tun_bypass_if > 0 and self._v4_sock is not None:
            apply_ipv4_unicast_if(self._v4_sock, 0)

        def _is_cone(nt: str, nl: int) -> bool:
            return nl in (1, 2, 3, 5, 6, 7) or nt in ("cone", "open")

        def _is_sym(nt: str, nl: int) -> bool:
            return nl == 4 or nt == "symmetric"

        self_is_sym = _is_sym(self_nat_type, self_nat_level)
        peer_is_sym = _is_sym(peer_nat_type, peer_nat_level)
        self_is_cone = _is_cone(self_nat_type, self_nat_level)
        peer_is_cone = _is_cone(peer_nat_type, peer_nat_level)

        # Assign true asymmetric Birthday Paradox roles:
        # - "opener" (Symmetric NAT 4): opens M sockets and sends ALL of them to peer's fixed (peer_pub_ip, peer_pub_port)
        #   so NAT 4 installs M pinholes allowing inbound packets from peer's fixed port.
        # - "scanner" (Cone NAT 1/2/3): keeps using its single fixed _v4_sock (mapped to self.pub_port!) and scans
        #   K unique ports across [1024..65535] on peer_pub_ip -> ~93%-99% collision rate for NAT 3 <-> NAT 4!
        # - "dual_opener" / "dual_scanner": fallback when BOTH sides are symmetric (tries stride/PBA + asymmetric split).
        if self_is_sym and (peer_is_cone or not peer_is_sym):
            bday_mode = "opener"
        elif peer_is_sym and (self_is_cone or not self_is_sym):
            bday_mode = "scanner"
        elif self_is_sym and peer_is_sym:
            bday_mode = "dual_opener" if self.role == "helper" else "dual_scanner"
        else:
            bday_mode = "opener" if self.role == "helper" else "scanner"
        self.bday_role = bday_mode

        # Build Stage-1 direct endpoints
        stage1_v4: list[tuple[str, int, str]] = []
        if same_pub and peer_lan_ip and peer_v4_local:
            stage1_v4.append((peer_lan_ip, peer_v4_local, "lan_direct"))
        if isinstance(peer_mapped, (list, tuple)) and len(peer_mapped) == 2 and peer_mapped[0] and int(peer_mapped[1]) > 0:
            stage1_v4.append((str(peer_mapped[0]), int(peer_mapped[1]), "upnp_mapped"))
        if peer_pub_ip and peer_pub_port:
            stage1_v4.append((peer_pub_ip, peer_pub_port, "stun_direct"))
        if (not same_pub) and peer_lan_ip and peer_v4_local and (not peer_pub_ip):
            # Localhost / isolated lab fallback when STUN is unavailable
            stage1_v4.append((peer_lan_ip, peer_v4_local, "lan_direct"))

        stage1_v6: list[tuple[str, int]] = []
        if self._v6_sock is not None and peer_v6_addrs and peer_v6_port > 0:
            for v6 in peer_v6_addrs[:2]:
                stage1_v6.append((v6, peer_v6_port))

        stride_ports = generate_stride_and_pba_ports(peer_pub_port, peer_stride, peer_alloc) if (peer_pub_ip and peer_pub_port) else []
        # Fast-track Stage 3 when we already know one side is random Symmetric NAT 4
        asymmetric_random = (self_is_sym ^ peer_is_sym) and (peer_alloc == "random" or abs(peer_stride) > 64 or self_is_sym)
        stage2_delay = 0.10 if asymmetric_random else 0.18
        stage3_delay = 0.14 if asymmetric_random else 0.34

        scan_ports: list[int] = []
        scan_ports_seen: set[int] = set(stride_ports)
        if peer_pub_ip and bday_mode in ("scanner", "dual_scanner"):
            scan_ports = generate_birthday_ports(
                self.secret,
                self.role,
                peer_pub_port or 30000,
                count=768,
                salt="p1",
                exclude=scan_ports_seen,
            )
            scan_ports_seen.update(scan_ports)

        active_socks: list[socket.socket] = []
        if self._v4_sock is not None:
            active_socks.append(self._v4_sock)
        if self._v6_sock is not None:
            active_socks.append(self._v6_sock)

        seq = 0
        stage2_fired = False
        stage3_fired = False
        stage3_started_at = 0.0
        last_s1_wave = 0.0
        opener_cursor = 0
        opener_wave = 0
        opener_wave_done_at = 0.0
        scanner_cursor = 0
        scanner_pass2_generated = False
        win_confirmed_ack = False
        win_reply_pkt = b""

        def _classify_method(sock: socket.socket, addr: tuple[Any, ...], stg: int) -> str:
            if sock is self._v6_sock:
                return "ipv6_direct"
            if sock in self._bday_socks or stg == 3:
                return "birthday_collision"
            ip_s, p_i = str(addr[0]), int(addr[1])
            for cip, cp, label in stage1_v4:
                if cip == ip_s and cp == p_i:
                    return label
            if stg == 2:
                return "pba_window" if peer_alloc == "pba_block" else "stride_predict"
            return "stun_direct"

        try:
            while not self._stop_evt.is_set() and time.monotonic() < deadline and not self.established:
                now = time.monotonic()
                elapsed = now - t0

                # Stage 1 waves (0ms, 70ms, 140ms, 210ms)
                if (now - last_s1_wave) >= 0.070 and elapsed < 0.45:
                    last_s1_wave = now
                    seq += 1
                    pkt_s1 = _pack_punch_packet(self.secret, 1, _PUNCH_SYN, seq, self.role)
                    for v6, vp in stage1_v6:
                        try:
                            assert self._v6_sock is not None
                            self._v6_sock.sendto(pkt_s1, (v6, vp, 0, 0))
                            self.probes_sent += 1
                        except Exception:
                            pass
                    if self._v4_sock is not None:
                        for ip_s, p_i, _lbl in stage1_v4:
                            try:
                                self._v4_sock.sendto(pkt_s1, (ip_s, p_i))
                                self.probes_sent += 1
                            except Exception:
                                pass

                # Stage 2: Port-stride / PBA window
                if (not stage2_fired) and elapsed >= stage2_delay and stride_ports and self._v4_sock is not None:
                    stage2_fired = True
                    seq += 1
                    pkt_s2 = _pack_punch_packet(self.secret, 2, _PUNCH_SYN, seq, self.role)
                    for p_cand in stride_ports:
                        try:
                            self._v4_sock.sendto(pkt_s2, (peer_pub_ip, p_cand))
                            self.probes_sent += 1
                        except Exception:
                            pass

                # Stage 3: True Role-Aware Asymmetric Birthday Paradox collision
                if (not stage3_fired) and elapsed >= stage3_delay and peer_pub_ip and peer_pub_port > 0:
                    stage3_fired = True
                    stage3_started_at = now
                    if bday_mode in ("opener", "dual_opener"):
                        sock_target = self.max_birthday_sockets if bday_mode == "opener" else min(128, self.max_birthday_sockets)
                        for _ in range(sock_target):
                            try:
                                bs = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                                _disable_udp_connreset(bs)
                                if use_tun_bypass_if > 0:
                                    apply_ipv4_unicast_if(bs, use_tun_bypass_if)
                                bs.bind(("0.0.0.0", 0))
                                bs.setblocking(False)
                                self._bday_socks.append(bs)
                                active_socks.append(bs)
                                self.sockets_opened += 1
                            except OSError:
                                break
                    elif bday_mode == "dual_scanner":
                        # Also open a small secondary opener pool when BOTH sides are symmetric
                        for _ in range(min(48, self.max_birthday_sockets)):
                            try:
                                bs = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                                _disable_udp_connreset(bs)
                                if use_tun_bypass_if > 0:
                                    apply_ipv4_unicast_if(bs, use_tun_bypass_if)
                                bs.bind(("0.0.0.0", 0))
                                bs.setblocking(False)
                                self._bday_socks.append(bs)
                                active_socks.append(bs)
                                self.sockets_opened += 1
                            except OSError:
                                break

                # Stage 3 execution ticks (paced to remain router-friendly)
                if stage3_fired and peer_pub_ip and peer_pub_port > 0:
                    if bday_mode in ("opener", "dual_opener") and self._bday_socks:
                        # Opener (NAT 4): send from ALL M sockets directly to peer's fixed (peer_pub_ip, peer_pub_port)
                        if opener_cursor < len(self._bday_socks):
                            batch_end = min(len(self._bday_socks), opener_cursor + 32)
                            seq += 1
                            pkt_op = _pack_punch_packet(self.secret, 3, _PUNCH_SYN, seq, self.role)
                            for i in range(opener_cursor, batch_end):
                                bs = self._bday_socks[i]
                                target_p = peer_pub_port
                                if bday_mode == "dual_opener" and opener_wave >= 1 and stride_ports:
                                    target_p = stride_ports[i % len(stride_ports)]
                                try:
                                    bs.sendto(pkt_op, (peer_pub_ip, target_p))
                                    self.probes_sent += 1
                                except Exception:
                                    pass
                            opener_cursor = batch_end
                            if opener_cursor >= len(self._bday_socks):
                                opener_wave += 1
                                opener_wave_done_at = now
                        elif opener_wave < 3 and (now - opener_wave_done_at) >= 0.42:
                            # Refresh all M pinholes so late-arriving Cone NAT 3 probes also trigger bidirectional win
                            opener_cursor = 0

                    if bday_mode in ("scanner", "dual_scanner") and self._v4_sock is not None:
                        # Scanner (Cone NAT 1/2/3): give opener a 45ms head start, then scan unique ports from FIXED _v4_sock
                        if (now - stage3_started_at) >= 0.045:
                            if scanner_cursor >= len(scan_ports) and not scanner_pass2_generated:
                                scanner_pass2_generated = True
                                extra = generate_birthday_ports(
                                    self.secret,
                                    self.role,
                                    peer_pub_port or 30000,
                                    count=512,
                                    salt="p2",
                                    exclude=scan_ports_seen,
                                )
                                scan_ports_seen.update(extra)
                                scan_ports.extend(extra)
                            if scanner_cursor < len(scan_ports):
                                batch_end = min(len(scan_ports), scanner_cursor + 32)
                                seq += 1
                                pkt_sc = _pack_punch_packet(self.secret, 3, _PUNCH_SYN, seq, self.role)
                                for i in range(scanner_cursor, batch_end):
                                    try:
                                        self._v4_sock.sendto(pkt_sc, (peer_pub_ip, scan_ports[i]))
                                        self.probes_sent += 1
                                    except Exception:
                                        pass
                                scanner_cursor = batch_end
                        if bday_mode == "dual_scanner" and self._bday_socks and opener_cursor < len(self._bday_socks):
                            batch_end = min(len(self._bday_socks), opener_cursor + 16)
                            seq += 1
                            pkt_ds = _pack_punch_packet(self.secret, 3, _PUNCH_SYN, seq, self.role)
                            for i in range(opener_cursor, batch_end):
                                tp = stride_ports[i % len(stride_ports)] if stride_ports else peer_pub_port
                                try:
                                    self._bday_socks[i].sendto(pkt_ds, (peer_pub_ip, tp))
                                    self.probes_sent += 1
                                except Exception:
                                    pass
                            opener_cursor = batch_end

                # Poll all active sockets for valid HMAC peer response (tight 14ms tick during Stage 3)
                poll_timeout = 0.014 if stage3_fired else 0.020
                try:
                    readable, _, _ = select.select(active_socks, [], [], poll_timeout)
                except Exception:
                    break
                for sock in readable:
                    while True:
                        try:
                            data, addr = sock.recvfrom(4096)
                        except BlockingIOError:
                            break
                        except Exception:
                            break
                        unpacked = _unpack_punch_packet(data, self.secret, expect_peer_of=self.role)
                        if not unpacked:
                            continue
                        stg, kind, _rseq = unpacked
                        # Valid peer packet received -> lock this exact (sock, addr)!
                        self._win_sock = sock
                        self._win_peer = addr
                        self._win_is_v6 = sock is self._v6_sock
                        self.method = _classify_method(sock, addr, stg)
                        self.elapsed_ms = max(1, int((time.monotonic() - t0) * 1000))
                        self.rtt_ms = self.elapsed_ms
                        reply_kind = _PUNCH_SYN_ACK if kind == _PUNCH_SYN else _PUNCH_ACK
                        reply_pkt = _pack_punch_packet(self.secret, stg, reply_kind, _rseq, self.role)
                        win_reply_pkt = reply_pkt
                        for _ in range(3):
                            try:
                                sock.sendto(reply_pkt, addr)
                            except Exception:
                                pass
                        if kind in (_PUNCH_SYN_ACK, _PUNCH_ACK):
                            win_confirmed_ack = True
                        self.established = True
                        self.last_active = time.monotonic()
                        break
                    if self.established:
                        break

            # Immediately close all non-winning sockets (zero socket leak!)
            self._close_non_winning()
            if self._win_sock is not None:
                _tune_udp_socket(self._win_sock, low_delay=(not self._win_is_v6))

            res_payload = {
                "ok": self.established,
                "punch_id": self.punch_id,
                "role": self.role,
                "bday_role": self.bday_role,
                "method": self.method or "failed",
                "elapsed_ms": self.elapsed_ms or int((time.monotonic() - t0) * 1000),
                "rtt_ms": self.rtt_ms,
                "sockets_opened": self.sockets_opened,
                "probes_sent": self.probes_sent,
                "confirmed_ack": win_confirmed_ack,
                "helper_lan_ip": self.lan_ip if self.role == "helper" else "",
                "helper_lan_port": self.helper_lan_port,
            }
            if self.established:
                bypass_tag = f", TUN绕过=if{use_tun_bypass_if}" if use_tun_bypass_if > 0 else ""
                self._log(
                    f"[协同穿透] {self.role}({self.bday_role}) NAT 穿透成功! 方式={self.method}, 耗时={self.elapsed_ms}ms, "
                    f"探测端口数={self.sockets_opened}, 发包={self.probes_sent}{bypass_tag}"
                )
            else:
                self._log(
                    f"[协同穿透] {self.role}({self.bday_role}) 未在 {int(timeout_secs*1000)}ms 内直连命中 "
                    f"(探测端口数={self.sockets_opened}, 发包={self.probes_sent})，回落标准路径"
                )
            if on_result:
                try:
                    on_result(res_payload)
                except Exception:
                    pass

            if not self.established or self._win_sock is None or self._win_peer is None:
                return

            # Elevate relay thread priority & pre-allocate zero-copy buffers to eliminate
            # Windows scheduler preemption under 3D gaming load and CPython per-packet GC pauses!
            _elevate_relay_thread_priority()
            punch_magic_obf = _punch_obf_magic(self.secret)
            data_magic_obf = _data_obf_magic(self.secret)
            data_prefix = data_magic_obf + self.tag
            legacy_data_prefix = _DATA_MAGIC + self.tag
            rx_buf = bytearray(65536)
            rx_mv = memoryview(rx_buf)
            tx_buf = bytearray(65544)
            tx_buf[:8] = data_prefix
            tx_mv = memoryview(tx_buf)
            tx_payload_mv = tx_mv[8:]
            use_rx_into = hasattr(self._win_sock, "recvfrom_into")

            # High-speed transparent WebRTC UDP relay loop over the punched native tunnel
            last_ka = time.monotonic()
            last_ack_retry = time.monotonic()
            ack_retries_left = 0 if win_confirmed_ack else 5
            while not self._stop_evt.is_set():
                now = time.monotonic()
                if (now - self.last_active) > self.idle_timeout:
                    break
                # Ensure bidirectional handshake completes even if initial SYN_ACK wave suffered UDP loss
                if ack_retries_left > 0 and win_reply_pkt and (now - last_ack_retry) >= 0.075:
                    last_ack_retry = now
                    ack_retries_left -= 1
                    try:
                        self._win_sock.sendto(win_reply_pkt, self._win_peer)
                    except Exception:
                        pass
                if (now - last_ka) >= 8.0:
                    last_ka = now
                    try:
                        self._win_sock.sendto(_pack_punch_packet(self.secret, 4, _PUNCH_KEEPALIVE, 0, self.role), self._win_peer)
                    except Exception:
                        pass

                # Prioritize reverse control/input/RTCP packets ahead of bulk video RTP:
                # - Helper: check _lan_sock (Browser input/NACK -> Host) BEFORE _win_sock (Host video -> Browser)
                # - Host: check _win_sock (Helper input/NACK -> moonlight-web) BEFORE _local_v4_sock (moonlight-web video -> Helper)
                rlist = []
                if self.role == "helper":
                    if self._lan_sock is not None:
                        rlist.append(self._lan_sock)
                    rlist.append(self._win_sock)
                else:
                    rlist.append(self._win_sock)
                    if self._local_v4_sock is not None:
                        rlist.append(self._local_v4_sock)

                try:
                    readable, _, _ = select.select(rlist, [], [], 0.08 if ack_retries_left > 0 else 0.2)
                except Exception:
                    if self._stop_evt.is_set():
                        break
                    time.sleep(0.02)
                    continue
                if not readable:
                    continue
                now = time.monotonic()
                for sock in readable:
                    if sock is self._win_sock:
                        drained = 0
                        while drained < 64:
                            try:
                                if use_rx_into:
                                    n, raddr = self._win_sock.recvfrom_into(rx_mv)
                                    if n <= 0:
                                        drained += 1
                                        continue
                                    raw_view = rx_mv[:n]
                                else:
                                    raw_b, raddr = self._win_sock.recvfrom(65535)
                                    n = len(raw_b)
                                    if n <= 0:
                                        drained += 1
                                        continue
                                    rx_buf[:n] = raw_b
                                    raw_view = rx_mv[:n]
                            except BlockingIOError:
                                break
                            except ConnectionResetError:
                                self.rx_errors += 1
                                continue
                            except OSError as exc:
                                self.rx_errors += 1
                                if getattr(exc, "winerror", 0) == 10054:
                                    continue
                                break
                            except Exception:
                                self.rx_errors += 1
                                break
                            drained += 1
                            # Respond to late SYN/SYN_ACK/KEEPALIVE cleanly (v2 obfuscated or v1 legacy)
                            if n >= 36 and (rx_buf[0:4] == punch_magic_obf or rx_buf[0:4] == _PUNCH_MAGIC):
                                up = _unpack_punch_packet(bytes(raw_view), self.secret, expect_peer_of=self.role)
                                if up:
                                    # Self-heal _win_peer on authenticated SYN_ACK/ACK/KEEPALIVE from peer's winning socket
                                    if up[1] in (_PUNCH_SYN_ACK, _PUNCH_ACK, _PUNCH_KEEPALIVE) and raddr and raddr != self._win_peer:
                                        self._win_peer = raddr
                                    if up[1] == _PUNCH_SYN:
                                        try:
                                            self._win_sock.sendto(_pack_punch_packet(self.secret, up[0], _PUNCH_SYN_ACK, up[2], self.role), self._win_peer)
                                        except Exception:
                                            pass
                                    elif up[1] == _PUNCH_SYN_ACK:
                                        ack_retries_left = 0
                                        try:
                                            self._win_sock.sendto(_pack_punch_packet(self.secret, up[0], _PUNCH_ACK, up[2], self.role), self._win_peer)
                                        except Exception:
                                            pass
                                    elif up[1] == _PUNCH_ACK:
                                        ack_retries_left = 0
                                    self.last_active = now
                                    continue
                            if n <= 8 or (rx_buf[0:8] != data_prefix and rx_buf[0:8] != legacy_data_prefix):
                                continue
                            # Authenticated data packet -> always track peer's active winning/roamed endpoint
                            if raddr and raddr != self._win_peer:
                                self._win_peer = raddr
                            ack_retries_left = 0
                            plen = n - 8
                            if plen > self.max_pkt_bytes:
                                self.max_pkt_bytes = plen
                            self.packets_rx += 1
                            self.last_active = now
                            if self.role == "helper":
                                is_stun_resp = (
                                    plen >= 20
                                    and rx_buf[8] == 0x01
                                    and rx_buf[9] == 0x01
                                    and rx_buf[12:16] == STUN_MAGIC_BYTES
                                )
                                bp = self._browser_peer
                                if is_stun_resp:
                                    tx_rec = self._stun_tx_peers.pop(bytes(rx_buf[16:28]), None)
                                    if tx_rec is not None:
                                        bp = tx_rec[0]
                                if bp and self._lan_sock is not None:
                                    if is_stun_resp and self.answer_ice_pwd:
                                        payload_b = bytes(rx_mv[8:n])
                                        out = rewrite_stun_response_xormapped_ipv4(
                                            payload_b, bp[0], bp[1], self.answer_ice_pwd
                                        )
                                        if out is not payload_b:
                                            self.stun_rewrites += 1
                                        try:
                                            self._lan_sock.sendto(out, bp)
                                        except Exception:
                                            self.tx_errors += 1
                                    else:
                                        try:
                                            self._lan_sock.sendto(rx_mv[8:n], bp)
                                        except Exception:
                                            self.tx_errors += 1
                            else:
                                # Host A: forward unwrapped WebRTC UDP packet to local moonlight-web (zero-copy!)
                                tgt = self.host_target
                                if tgt and self._local_v4_sock is not None:
                                    is_stun_resp = (
                                        plen >= 20
                                        and rx_buf[8] == 0x01
                                        and rx_buf[9] == 0x01
                                        and rx_buf[12:16] == STUN_MAGIC_BYTES
                                    )
                                    if is_stun_resp and self.offer_ice_pwd:
                                        payload_b = bytes(rx_mv[8:n])
                                        out = rewrite_stun_response_xormapped_ipv4(
                                            payload_b, tgt[0], tgt[1], self.offer_ice_pwd
                                        )
                                        if out is not payload_b:
                                            self.stun_rewrites += 1
                                        try:
                                            self._local_v4_sock.sendto(out, tgt)
                                        except Exception:
                                            self.tx_errors += 1
                                    else:
                                        try:
                                            self._local_v4_sock.sendto(rx_mv[8:n], tgt)
                                        except Exception:
                                            self.tx_errors += 1
                    elif self.role == "helper" and sock is self._lan_sock:
                        drained = 0
                        while drained < 64:
                            try:
                                n, baddr = self._lan_sock.recvfrom_into(tx_payload_mv)
                            except BlockingIOError:
                                break
                            except ConnectionResetError:
                                self.rx_errors += 1
                                continue
                            except OSError as exc:
                                self.rx_errors += 1
                                if getattr(exc, "winerror", 0) == 10054:
                                    continue
                                break
                            except Exception:
                                self.rx_errors += 1
                                break
                            drained += 1
                            if n <= 0 or (n >= 4 and tx_buf[8:12] in (_PUNCH_MAGIC, _DATA_MAGIC, punch_magic_obf, data_magic_obf)):
                                continue
                            b_ip, b_port = str(baddr[0]), int(baddr[1])
                            cand_peer = (b_ip, b_port)
                            is_real_b = _is_real_lan_ipv4(b_ip) or b_ip.startswith("127.")
                            if n >= 20 and tx_buf[8] <= 3 and tx_buf[12:16] == STUN_MAGIC_BYTES:
                                pkt_b = bytes(tx_mv[8 : 8 + n])
                                # Remember exact STUN txid -> sender so 0x0101 replies route cleanly without hijacking RTP!
                                if len(self._stun_tx_peers) >= 64:
                                    oldest_tx = min(self._stun_tx_peers.items(), key=lambda kv: kv[1][1])[0]
                                    self._stun_tx_peers.pop(oldest_tx, None)
                                self._stun_tx_peers[pkt_b[8:20]] = (cand_peer, now)
                                media_active = (self._media_peer_ts > 0.0) and ((now - self._media_peer_ts) <= 4.0)
                                has_use_cand = _has_stun_use_candidate(pkt_b)
                                cur_is_real = bool(
                                    self._browser_peer
                                    and (_is_real_lan_ipv4(self._browser_peer[0]) or self._browser_peer[0].startswith("127."))
                                )
                                if self._browser_peer is None:
                                    self._browser_peer = cand_peer
                                elif has_use_cand and (is_real_b or not cur_is_real):
                                    if self._browser_peer != cand_peer:
                                        self.peer_switches += 1
                                    self._browser_peer = cand_peer
                                elif (not media_active) and is_real_b and (self._browser_peer != cand_peer):
                                    self.peer_switches += 1
                                    self._browser_peer = cand_peer
                                elif self._browser_peer != cand_peer:
                                    # Secondary/backup ICE STUN probe while media is actively flowing: DO NOT hijack media peer!
                                    self.stun_hijacks_blocked += 1
                            else:
                                # Non-STUN packet (DTLS/RTP/RTCP/SCTP, RFC 7983 first byte >= 20):
                                # Guaranteed to originate from the browser's active nominated WebRTC transport socket!
                                if self._browser_peer is not None and self._browser_peer != cand_peer:
                                    self.peer_switches += 1
                                self._browser_peer = cand_peer
                                self._media_peer_ts = now
                            try:
                                self._win_sock.sendto(tx_mv[: 8 + n], self._win_peer)
                                self.packets_tx += 1
                                self.last_active = now
                            except Exception:
                                self.tx_errors += 1
                    elif self.role == "host" and sock is self._local_v4_sock:
                        # Cap outbound video drain to 32 packets per select() turn with ZERO heap copies
                        # so reverse mouse/keyboard/RTCP NACK packets on _win_sock are serviced within <0.1ms!
                        drained = 0
                        while drained < 32:
                            try:
                                n, _saddr = self._local_v4_sock.recvfrom_into(tx_payload_mv)
                            except BlockingIOError:
                                break
                            except ConnectionResetError:
                                self.rx_errors += 1
                                continue
                            except OSError as exc:
                                self.rx_errors += 1
                                if getattr(exc, "winerror", 0) == 10054:
                                    continue
                                break
                            except Exception:
                                self.rx_errors += 1
                                break
                            drained += 1
                            if n <= 0 or (n >= 4 and tx_buf[8:12] in (_PUNCH_MAGIC, _DATA_MAGIC, punch_magic_obf, data_magic_obf)):
                                continue
                            if n > self.max_pkt_bytes:
                                self.max_pkt_bytes = n
                            try:
                                self._win_sock.sendto(tx_mv[: 8 + n], self._win_peer)
                                self.packets_tx += 1
                                self.last_active = now
                            except Exception:
                                self.tx_errors += 1
        finally:
            self._close_all_sockets()

    def _close_all_sockets(self) -> None:
        for s in [self._win_sock, self._v4_sock, self._v6_sock, self._lan_sock, self._local_v4_sock] + list(self._bday_socks):
            if s is not None:
                try:
                    s.close()
                except Exception:
                    pass
        self._win_sock = None
        self._v4_sock = None
        self._v6_sock = None
        self._lan_sock = None
        self._local_v4_sock = None
        self._bday_socks.clear()

    def close(self) -> None:
        self._stop_evt.set()
        self._close_all_sockets()

    def is_alive(self) -> bool:
        return not self._stop_evt.is_set() and (self._thread is None or self._thread.is_alive())


class AggressiveP2PManager:
    """Manages native-to-native aggressive P2P punch & LAN Helper relay sessions on a client node."""

    def __init__(
        self,
        port_mapper: Optional[PortMapper] = None,
        log_cb: Optional[Callable[[str], None]] = None,
        max_sessions: int = 4,
    ) -> None:
        self._port_mapper = port_mapper
        self._log = log_cb or (lambda _m: None)
        self._max_sessions = max(1, int(max_sessions))
        self._lock = threading.Lock()
        self._sessions: dict[str, _AggressivePunchSession] = {}

    def prepare(
        self,
        punch_id: str,
        role: str,
        secret_hex: str,
        self_stun_host: str = "",
        self_stun_port: int = 43478,
        max_birthday_sockets: int = 256,
    ) -> dict[str, Any]:
        sess = _AggressivePunchSession(
            punch_id=punch_id,
            role=role,
            secret_hex=secret_hex,
            port_mapper=self._port_mapper,
            self_stun_host=self_stun_host,
            self_stun_port=self_stun_port,
            max_birthday_sockets=max_birthday_sockets,
            log_cb=self._log,
        )
        with self._lock:
            for k in [k for k, v in self._sessions.items() if not v.is_alive()]:
                self._sessions.pop(k, None)
            old = self._sessions.pop(punch_id, None)
            if old is not None:
                old.close()
            while len(self._sessions) >= self._max_sessions:
                oldest = min(self._sessions.items(), key=lambda kv: kv[1].created_at)[0]
                self._sessions.pop(oldest).close()
            self._sessions[punch_id] = sess
        return {"ok": True, **sess.ready_info()}

    def start_go(
        self,
        punch_id: str,
        peer_info: dict[str, Any],
        on_result: Optional[Callable[[dict[str, Any]], None]] = None,
        timeout_secs: float = 1.9,
    ) -> bool:
        with self._lock:
            sess = self._sessions.get(punch_id)
        if sess is None:
            return False
        sess.start_go(peer_info, on_result=on_result, timeout_secs=timeout_secs)
        return True

    def bind_webrtc(
        self,
        punch_id: str,
        target_ipv4: str = "",
        target_port: int = 0,
        answer_ice_pwd: str = "",
        offer_ice_pwd: str = "",
    ) -> bool:
        with self._lock:
            sess = self._sessions.get(punch_id)
        if sess is None:
            return False
        sess.bind_webrtc(
            target_ipv4=target_ipv4,
            target_port=target_port,
            answer_ice_pwd=answer_ice_pwd,
            offer_ice_pwd=offer_ice_pwd,
        )
        return True

    def close_session(self, punch_id: str) -> None:
        with self._lock:
            sess = self._sessions.pop(punch_id, None)
        if sess is not None:
            sess.close()

    def close_all(self) -> None:
        with self._lock:
            items = list(self._sessions.values())
            self._sessions.clear()
        for s in items:
            s.close()

