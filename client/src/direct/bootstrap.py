"""Short-lived EasyTier control plane and private mDNS host discovery."""
import asyncio
import concurrent.futures
import contextlib
import ctypes
import json
import re
import socket
import struct
import subprocess
import tempfile
import threading
import time
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

try:
    from dnslib import A, DNSRecord, QTYPE, RR, DNSError
except ImportError:
    DNSRecord = None  # Pure-stdlib mDNS A-record fallback below for legacy frozen EXEs

    class DNSError(Exception):
        pass

from .. import net_traversal as nat
from .auth import derive
from .transport import LOOP


def _encode_qname(name):
    out = bytearray()
    for lbl in str(name).strip('.').split('.'):
        b = lbl.encode('ascii')
        out.append(len(b))
        out.extend(b)
    out.append(0)
    return bytes(out)


def _decode_qname(data, offset):
    labels = []
    visited = set()
    pos = offset
    jumped = False
    end_pos = offset
    while pos < len(data):
        ln = data[pos]
        if ln == 0:
            if not jumped:
                end_pos = pos + 1
            break
        if (ln & 0xC0) == 0xC0:
            if pos + 1 >= len(data):
                return '', len(data)
            ptr = ((ln & 0x3F) << 8) | data[pos + 1]
            if ptr in visited:
                return '', len(data)
            visited.add(ptr)
            if not jumped:
                end_pos = pos + 2
            jumped = True
            pos = ptr
        else:
            pos += 1
            labels.append(data[pos:pos + ln].decode('ascii', errors='ignore'))
            pos += ln
    return '.'.join(labels) + '.', (end_pos if jumped else end_pos)


def _build_mdns_query_raw(name):
    return b'\x00\x00\x00\x00\x00\x01\x00\x00\x00\x00\x00\x00' + _encode_qname(name) + b'\x00\x01\x00\x01'


def _build_mdns_reply_raw(qid, name, ip_str):
    qn = _encode_qname(name)
    hdr = struct.pack('!HHHHHH', qid, 0x8400, 0, 1, 0, 0)
    ans = qn + struct.pack('!HHIH', 1, 1, 10, 4) + socket.inet_aton(ip_str)
    return hdr + ans


def _parse_mdns_query_raw(data):
    if len(data) < 17:
        return None
    qid, flags, qd = struct.unpack('!HHH', data[:6])
    if (flags & 0x8000) or qd < 1:
        return None
    qname, off = _decode_qname(data, 12)
    if off + 4 > len(data):
        return None
    qtype, _qclass = struct.unpack('!HH', data[off:off + 4])
    return (qid, qname, qtype)


def _parse_mdns_answers_raw(data):
    if len(data) < 12:
        return []
    _qid, _fl, qd, an, _ns, _ar = struct.unpack('!HHHHHH', data[:12])
    off = 12
    for _ in range(qd):
        _qn, off = _decode_qname(data, off)
        off += 4
    out = []
    for _ in range(an):
        if off >= len(data):
            break
        rname, off = _decode_qname(data, off)
        if off + 10 > len(data):
            break
        rtype, _rclass, _ttl, rdlen = struct.unpack('!HHIH', data[off:off + 10])
        off += 10
        rdata = data[off:off + rdlen]
        off += rdlen
        if rtype == 1 and len(rdata) == 4:
            out.append((rname, socket.inet_ntoa(rdata)))
    return out

PORT = 47823
GROUP = '224.0.0.251'
DEFAULT_PEERS = (
    'tcp://et-cn-02.kivotos.online:11010',
    'tcp://et.sumnight.top:11010',
    'tcp://183.230.36.171:11010',
    'tcp://225284.xyz:11010',
)
DEFAULT_PEER = DEFAULT_PEERS[0]


def hostname(secret):
    return 'lnx-' + derive(secret, 'mdns').hex()[:24] + '.local.'


def mdns_socket():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(nat.detect_lan_ipv4()))
    return sock


class Discovery(asyncio.DatagramProtocol):
    def __init__(self, host):
        self.host = host

    async def start(self):
        sock = mdns_socket()
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(('', 5353))
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                        socket.inet_aton(GROUP) + socket.inet_aton(nat.detect_lan_ipv4()))
        self.transport, _ = await asyncio.get_running_loop().create_datagram_endpoint(lambda: self, sock=sock)

    def datagram_received(self, data, addr):
        try:
            if DNSRecord is not None:
                query = DNSRecord.parse(data)
                if query.header.qr or query.q.qtype != QTYPE.A:
                    return
                qname = str(query.q.qname)
            else:
                parsed = _parse_mdns_query_raw(data)
                if not parsed or parsed[2] != 1:
                    return
                qid, qname = parsed[0], parsed[1]
            for role in ('phone', 'pc'):
                if role not in self.host:
                    continue
                name = hostname(self.host[role]['secret'])
                if qname == name:
                    if DNSRecord is not None:
                        reply = query.reply()
                        reply.add_answer(RR(name, QTYPE.A, ttl=10, rdata=A(nat.detect_lan_ipv4())))
                        pkt = reply.pack()
                    else:
                        pkt = _build_mdns_reply_raw(qid, name, nat.detect_lan_ipv4())
                    self.transport.sendto(pkt, addr)
        except (DNSError, OSError):
            pass


def discover(secret):
    name = hostname(secret)
    with mdns_socket() as sock:
        if DNSRecord is not None:
            query = DNSRecord.question(name)
            query.header.rd = 0
            q_pkt = query.pack()
        else:
            q_pkt = _build_mdns_query_raw(name)
        sock.sendto(q_pkt, (GROUP, 5353))
        end = time.monotonic() + .55
        while time.monotonic() < end:
            sock.settimeout(max(.01, end - time.monotonic()))
            try:
                data, addr = sock.recvfrom(1500)
                if DNSRecord is not None:
                    ans = [(str(rr.rname), str(rr.rdata)) for rr in DNSRecord.parse(data).rr if rr.rtype == QTYPE.A]
                else:
                    ans = _parse_mdns_answers_raw(data)
                for rname, rdata in ans:
                    if rname == name and rdata == addr[0] and nat._is_real_lan_ipv4(addr[0]):
                        return addr[0]
            except DNSError:
                continue
            except socket.timeout:
                break


def config(secret, port=0, peer=DEFAULT_PEERS, bucket=None):
    if bucket is None:
        bucket = 0
    room = derive(secret, 'room/%d' % bucket).hex()[:32]
    password = derive(secret, 'network/%d' % bucket).hex()
    virtual = '10.253.247.'
    peers = [peer] if isinstance(peer, str) else list(peer)
    peer_blocks = ''.join(f'[[peer]]\nuri = {json.dumps(u)}\n' for u in peers if u)
    result = f'''instance_name = "{room}"
ipv4 = "{virtual}{2 if port else 1}/24"
dhcp = false
listeners = []
tcp_whitelist = ["{PORT if not port else 0}"]
udp_whitelist = ["0"]
[network_identity]
network_name = "{room}"
network_secret = "{password}"
{peer_blocks}[flags]
no_tun = true
enable_encryption = true
disable_upnp = true
disable_p2p = true
bind_device = false
relay_network_whitelist = "none"
'''
    if port:
        result += f'''[[port_forward]]
bind_addr = "{LOOP}:{port}"
dst_addr = "{virtual}1:{PORT}"
proto = "tcp"
'''
    return result.encode()


class _KV(ctypes.Structure):
    _fields_ = [('key', ctypes.c_void_p), ('value', ctypes.c_void_p)]


class EasyTier:
    instances = set()
    _lock = threading.Lock()
    def __init__(self, library=None, executable=None):
        self.library = library
        self.executable = executable
        self.proc = self.ffi = self.temp = None

    def start(self, data):
        if self.library:
            with self._lock:
                ffi = ctypes.CDLL(str(self.library))
                ffi.run_network_instance.argtypes = [ctypes.c_char_p]
                ffi.retain_network_instance.argtypes = [ctypes.POINTER(ctypes.c_char_p), ctypes.c_size_t]
                if ffi.run_network_instance(data) != 0:
                    raise RuntimeError('EasyTier FFI startup failed')
                self.name = data.split(b'"', 2)[1]
                self.instances.add(self.name)
                self.ffi = ffi
        else:
            if self.executable and Path(self.executable).name == 'easytier-core.exe' and not Path(self.executable).is_file():
                ensure_windows_tier(Path(self.executable).parent)
            self.temp = tempfile.TemporaryDirectory(prefix='lnx-')
            path = Path(self.temp.name) / 'network.toml'
            path.write_bytes(data)
            self.proc = subprocess.Popen([str(self.executable), '-c', str(path)],
                cwd=self.temp.name, creationflags=subprocess.CREATE_NO_WINDOW,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def debug_summary(self):
        if not self.ffi:
            return 'no_ffi'
        try:
            self.ffi.collect_network_infos.argtypes = [ctypes.POINTER(_KV), ctypes.c_size_t]
            self.ffi.collect_network_infos.restype = ctypes.c_int
            self.ffi.free_string.argtypes = [ctypes.c_void_p]
            arr = (_KV * 4)()
            n = self.ffi.collect_network_infos(arr, 4)
            out = []
            for i in range(max(0, n)):
                k = ctypes.cast(arr[i].key, ctypes.c_char_p).value.decode(errors='replace') if arr[i].key else ''
                v = ctypes.cast(arr[i].value, ctypes.c_char_p).value.decode(errors='replace') if arr[i].value else ''
                if arr[i].key:
                    self.ffi.free_string(arr[i].key)
                if arr[i].value:
                    self.ffi.free_string(arr[i].value)
                info = json.loads(v) if v else {}
                routes = info.get('routes', [])
                peers = info.get('peers', [])
                events = info.get('events', [])[-4:]
                err = info.get('error_msg')
                out.append(f'{k[:8]}:routes={len(routes)},peers={len(peers)},err={err},ev={events}')
            return '; '.join(out) or f'n={n}'
        except Exception as exc:
            return f'dbg_err={exc}'

    def alive(self):
        if self.proc:
            return self.proc.poll() is None
        return bool(self.ffi)

    def close(self):
        if self.proc:
            with contextlib.suppress(OSError):
                self.proc.terminate()
            try:
                self.proc.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                with contextlib.suppress(OSError):
                    self.proc.kill()
            self.proc = None
        if self.temp:
            self.temp.cleanup()
            self.temp = None
        if self.ffi:
            with self._lock:
                remaining = self.instances.difference([self.name])
                keep = (ctypes.c_char_p * len(remaining))(*remaining) if remaining else None
                if self.ffi.retain_network_instance(keep, len(remaining)) != 0:
                    raise RuntimeError('EasyTier shutdown failed')
                self.instances.discard(self.name)
                self.ffi = None


def parse_peers(raw):
    if isinstance(raw, (list, tuple)):
        tokens = [str(x).strip() for x in raw]
    else:
        norm_raw = unicodedata.normalize('NFKC', str(raw or '')).replace('・', '.').replace('。', '.')
        tokens = []
        for line in norm_raw.splitlines():
            line = line.split('#', 1)[0].strip()
            if not line:
                continue
            tokens.extend(re.split(r'[\s,;]+', line))
    out = []
    seen = set()
    for tok in tokens:
        if not tok:
            continue
        if '://' not in tok:
            tok = 'tcp://' + tok
        u = urlsplit(tok)
        if not u.hostname or not u.port or u.scheme not in ('tcp', 'udp', 'ws', 'wss', 'tls'):
            continue
        norm = f'{u.scheme}://{u.hostname}:{u.port}'
        if norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out


def probe_peer(uri, timeout=1.5):
    u = urlsplit(uri)
    host, port, scheme = u.hostname, u.port, (u.scheme or 'tcp').lower()
    if not host or not port:
        return uri, None
    t0 = time.perf_counter()
    try:
        if scheme == 'udp':
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_DGRAM)
            if not infos:
                return uri, None
            af, socktype, proto, _, sa = infos[0]
            with socket.socket(af, socktype, proto) as sock:
                sock.settimeout(0.35)
                sock.connect(sa)
                sock.send(b'\x00')
                try:
                    sock.recv(64)
                except socket.timeout:
                    pass
            return uri, max(1, int((time.perf_counter() - t0) * 1000))
        with socket.create_connection((host, port), timeout=timeout):
            return uri, max(1, int((time.perf_counter() - t0) * 1000))
    except OSError:
        return uri, None


def probe_peers(peers, timeout=1.5):
    items = parse_peers(peers)
    if not items:
        return []
    workers = min(16, len(items))
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(lambda p: probe_peer(p, timeout=timeout), items))


def filter_reachable_peers(peers, timeout=1.5):
    results = probe_peers(peers, timeout=timeout)
    reachable = [uri for uri, rtt in sorted(results, key=lambda x: (x[1] is None, x[1] or 0)) if rtt is not None]
    return reachable, results


EASYTIER_WIN_SHA256 = '27af91e270e554709b048bd32327fefd2dfce5062ae1e8701af7550c6f525f84'
EASYTIER_WIN_URL = 'https://api.github.com/repos/EasyTier/EasyTier/releases/assets/418406680'


def windows_tier(root):
    root = Path(root)
    dll = root / 'easytier_ffi.dll'
    return EasyTier(library=dll if dll.exists() else None, executable=root / 'easytier-core.exe')


def ensure_windows_tier(root, log=None):
    """Ensure EasyTier Windows runtime exists, downloading & verifying SHA-256 if missing."""
    import hashlib
    import io
    import os
    import urllib.request
    import zipfile

    root = Path(root)
    if (root / 'easytier_ffi.dll').is_file() or (root / 'easytier-core.exe').is_file():
        return windows_tier(root)
    if log:
        log('正在自动下载并校验 EasyTier P2P 运行时组件...')
    req = urllib.request.Request(
        EASYTIER_WIN_URL,
        headers={'Accept': 'application/octet-stream', 'User-Agent': 'LumiNoxe'},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler())
    with opener.open(req, timeout=120) as resp:
        data = resp.read()
    if hashlib.sha256(data).hexdigest() != EASYTIER_WIN_SHA256:
        raise ValueError('EasyTier package digest mismatch')
    root.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for name in ('easytier-core.exe', 'Packet.dll', 'wintun.dll'):
            tmp = root / f'.{name}.part'
            tmp.write_bytes(archive.read('easytier-windows-x86_64/' + name))
            os.replace(tmp, root / name)
    if log:
        log('EasyTier P2P 运行时准备就绪')
    return windows_tier(root)


def forward_port(tier, secret, peer=DEFAULT_PEERS):
    with socket.socket() as sock:
        sock.bind((LOOP, 0))
        port = sock.getsockname()[1]
    tier.start(config(secret, port, peer))
    return port
