"""LNXP rendezvous, then encrypted LNXD datagrams and ordered control streams."""
import asyncio
import contextlib
import hmac
import ipaddress
import os
import socket
import struct
import time

from cryptography.exceptions import InvalidTag
from .auth import ChaCha20Poly1305

from .. import net_traversal as nat

REFUSED = '未建立 P2P 直连，已拒绝外网串流'
HEADER = struct.Struct('!BII')
DATA, ACK, MEDIA, PING = range(4)
LOOP = '127.0.0.1'


def prepare(wan):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(('0.0.0.0', 0))
    sockets = {4: sock}
    port = sock.getsockname()[1]
    local = nat.detect_lan_ipv4()
    info = {'addresses': [], 'nat': 0, 'stride': 0}
    if not wan:
        info['addresses'].append([local, port])
        return sockets, info
    if os.name == 'nt':
        nat.apply_ipv4_unicast_if(sock, nat.detect_tun_bypass_ifindex(local))
    v6 = nat.get_global_ipv6_addresses()
    if v6:
        with contextlib.suppress(OSError):
            s = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
            s.bind(('::', 0))
            sockets[6] = s
            info['addresses'].extend([ip, s.getsockname()[1]] for ip in v6)
    sock.settimeout(.22)
    found = []
    filtering = 'unknown'
    for server in ('stun.miwifi.com', 'stun.chat.bilibili.com'):
        result = nat.stun_mapped_addr_detailed(sock, server, 3478)
        if not result:
            continue
        found.append((result['mapped_ip'], result['mapped_port']))
        if result.get('other_ip') and filtering == 'unknown':
            if nat.stun_mapped_addr_detailed(sock, server, 3478, change_ip=True, change_port=True):
                filtering = 'endpoint_independent'
            elif nat.stun_mapped_addr_detailed(sock, server, 3478, change_port=True):
                filtering = 'address_dependent'
            else:
                filtering = 'address_and_port_dependent'
    if found:
        ip, mapped = found[-1]
        info['addresses'].append([ip, mapped])
        behavior = 'unknown'
        if len(found) > 1:
            info['stride'] = mapped - found[0][1]
            behavior = 'endpoint_independent' if found[0] == found[1] else 'address_or_port_dependent'
        info['nat'] = nat.classify_nat_level(ipv4_udp_ok=True, local_ipv4=local,
            external_ipv4=ip, local_port=port, mapped_port=mapped,
            mapping_behavior=behavior, filtering_behavior=filtering)[0]
    return sockets, info


class Endpoint(asyncio.DatagramProtocol):
    def __init__(self, callback):
        self.callback = callback

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, addr):
        self.callback(self.transport, data, addr)


class Stream:
    def __init__(self, link, number):
        self.link = link
        self.number = number
        self.reader = asyncio.StreamReader()
        self.finished = False

    async def write(self, data):
        for i in range(0, len(data), 1100):
            await self.link.send(self.number, data[i:i+1100])

    async def finish(self):
        if not self.finished:
            self.finished = True
            await self.link.send(self.number, b'')


class Link:
    def __init__(self, key, host, incoming=None):
        self.host = host
        self.role = 'host' if host else 'helper'
        self.key = key
        self.hdr_magic = hmac.digest(key, b'lnxd-hdr-v2', 'sha256')[:4]
        self.tx, self.rx = [ChaCha20Poly1305(hmac.digest(key, label, 'sha256'))
                            for label in ((b'h', b'c') if host else (b'c', b'h'))]
        self.transports = []
        self.tasks = set()
        self.connected = asyncio.Event()
        self.closed = asyncio.Event()
        self.last = time.monotonic()
        self.pending = {}
        self.reorder = {}
        self.window = asyncio.Event()
        self.streams = {}
        self.next_id = 2 if host else 1
        self.incoming = incoming
        self.tx_seq = self.rx_seq = 0
        self.counter = 0
        self.latest = -1
        self.seen = set()
        self.media = {}

    def spawn(self, work):
        task = asyncio.create_task(work)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return task

    async def punch(self, sockets, info, wan, local_nat=0):
        try:
            await asyncio.wait_for(self._punch(sockets, info, wan, local_nat=local_nat), 6 if wan else 3)
            self.last = time.monotonic()
            self.spawn(self.tick())
        except BaseException as exc:
            self.close()
            for sock in list(sockets.values())[len(self.transports):]:
                sock.close()
            if isinstance(exc, asyncio.TimeoutError):
                raise ConnectionError(REFUSED) from exc
            raise

    async def _punch(self, sockets, info, wan, local_nat=0):
        targets = []
        extra_transports = []
        remote_role = 'helper' if self.host else 'host'
        remote_nat = int(info.get('nat', 0) or 0)
        bday_count = 160 if (wan and local_nat >= 4 and remote_nat < 4) else 0
        unicast_if = nat.detect_tun_bypass_ifindex(nat.detect_lan_ipv4()) if (wan and os.name == 'nt') else 0
        for version, sock in sockets.items():
            nat._tune_udp_socket(sock, 4 << 20, True)
            sock.setblocking(False)
            transport, _ = await asyncio.get_running_loop().create_datagram_endpoint(
                lambda: Endpoint(self.receive), sock=sock)
            self.transports.append(transport)
            for ip, port in info['addresses'][:12]:
                addr = ipaddress.ip_address(ip)
                if addr.version != version or not 1024 <= port <= 65535:
                    continue
                if addr.is_multicast or addr.is_unspecified or (wan and not addr.is_global):
                    continue
                if not wan and not (nat._is_real_lan_ipv4(ip) or addr.is_loopback):
                    continue
                targets.append((transport, (ip, port), 1))
                if wan and version == 4:
                    for p in nat.generate_stride_and_pba_ports(port, info['stride'], 'pba_block'):
                        targets.append((transport, (ip, p), 2))
                    if local_nat < 4:
                        for p in nat.generate_birthday_ports(self.key, remote_role, port):
                            targets.append((transport, (ip, p), 3))
                    if bday_count:
                        for _ in range(bday_count):
                            es = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                            try:
                                es.bind(('0.0.0.0', 0))
                                if unicast_if:
                                    nat.apply_ipv4_unicast_if(es, unicast_if)
                                nat._tune_udp_socket(es, 256 * 1024, True)
                                es.setblocking(False)
                                et, _ = await asyncio.get_running_loop().create_datagram_endpoint(
                                    lambda: Endpoint(self.receive), sock=es)
                                self.transports.append(et)
                                extra_transports.append(et)
                                targets.append((et, (ip, port), 3))
                            except OSError:
                                es.close()
                                break
        start = time.monotonic()
        seq = 0
        try:
            while not self.connected.is_set():
                elapsed = time.monotonic() - start
                stage = 1 + (elapsed > .35) + (elapsed > 1.0)
                packet = nat._pack_punch_packet(self.key, stage, 0, seq, self.role)
                for i, (transport, addr, level) in enumerate(targets):
                    if level == 1 or (level <= stage and i % 8 == seq % 8):
                        transport.sendto(packet, addr)
                seq += 1
                try:
                    await asyncio.wait_for(self.connected.wait(), .045)
                except asyncio.TimeoutError:
                    pass
        finally:
            winner = getattr(self, 'path', (None, None))[0]
            for et in extra_transports:
                if et is not winner:
                    et.close()
                    if et in self.transports:
                        self.transports.remove(et)

    def receive(self, transport, data, addr):
        if self.closed.is_set():
            return
        probe = nat._unpack_punch_packet(data, self.key, self.role)
        if probe:
            stage, kind, seq = probe
            # The helper nominates a single path when IPv4 and IPv6 race.
            if self.connected.is_set() and (transport, addr) != self.path:
                return
            if kind == 0:
                transport.sendto(nat._pack_punch_packet(self.key, stage, 1, seq, self.role), addr)
            if kind == 1 and not self.host:
                for _ in range(3):
                    transport.sendto(nat._pack_punch_packet(self.key, stage, 2, seq, self.role), addr)
            if (kind == 1 and not self.host) or (kind == 2 and self.host):
                self.path = transport, addr
                self.connected.set()
            return
        if not self.connected.is_set() or (transport, addr) != self.path:
            return
        if len(data) < 41 or (data[:4] != self.hdr_magic and data[:4] != b'LNXD'):
            return
        aad = data[:4]
        nonce = data[4:16]
        counter = int.from_bytes(nonce, 'big')
        if counter in self.seen or counter <= self.latest - 2048:
            return
        try:
            body = self.rx.decrypt(nonce, data[16:], aad)
        except InvalidTag:
            return
        self.last = time.monotonic()
        self.latest = max(self.latest, counter)
        self.seen.add(counter)
        if len(self.seen) >= 4096:
            self.seen = {x for x in self.seen if x > self.latest-2048}
        kind, channel, seq = HEADER.unpack_from(body)
        payload = body[HEADER.size:]
        if kind == ACK:
            self.pending.pop(seq, None)
            self.window.set()
        elif kind == DATA and seq < self.rx_seq + 128:
            self.emit(ACK, channel, seq)
            if seq >= self.rx_seq:
                self.reorder[seq] = channel, payload
            while self.rx_seq in self.reorder:
                channel, payload = self.reorder.pop(self.rx_seq)
                self.rx_seq += 1
                stream = self.streams.get(channel)
                if stream is None and payload and channel % 2 != self.next_id % 2 and self.incoming:
                    if len(self.streams) >= 64:
                        return self.close()
                    stream = self.streams[channel] = Stream(self, channel)
                    self.spawn(self.incoming(stream))
                if stream:
                    if payload:
                        if len(stream.reader._buffer) > 16 << 20:
                            return self.close()
                        stream.reader.feed_data(payload)
                    else:
                        stream.reader.feed_eof()
                        self.streams.pop(channel, None)
        elif kind == MEDIA and channel in self.media:
            udp, target = self.media[channel]
            if target:
                udp.sendto(payload, target)
            elif self.host:
                for ip in getattr(self, 'media_targets', (LOOP,)):
                    with contextlib.suppress(OSError):
                        udp.sendto(payload, (ip, channel))

    def emit(self, kind, channel=0, seq=0, payload=b''):
        if self.closed.is_set() or not self.connected.is_set():
            raise ConnectionError(REFUSED)
        self.counter += 1
        nonce = self.counter.to_bytes(12, 'big')
        frame = HEADER.pack(kind, channel, seq) + payload
        transport, addr = self.path
        transport.sendto(self.hdr_magic + nonce + self.tx.encrypt(nonce, frame, self.hdr_magic), addr)

    async def send(self, channel, data):
        while self.pending and self.tx_seq - min(self.pending) >= 64:
            self.window.clear()
            await self.window.wait()
        seq = self.tx_seq
        self.tx_seq += 1
        self.emit(DATA, channel, seq, data)
        self.pending[seq] = (time.monotonic(), channel, data)

    def open(self):
        number = self.next_id
        self.next_id += 2
        self.streams[number] = Stream(self, number)
        return self.streams[number]

    async def tick(self):
        heartbeat = 0
        while not self.closed.is_set():
            now = time.monotonic()
            if now - self.last > 12:
                return self.close()
            if now > heartbeat:
                self.emit(PING)
                heartbeat = now + 1
            for seq, (stamp, channel, data) in list(self.pending.items()):
                if now-stamp > .18:
                    self.emit(DATA, channel, seq, data)
                    self.pending[seq] = (now, channel, data)
            await asyncio.sleep(.035)

    async def bind_media(self):
        mapping = {}
        lan_ip = nat.detect_lan_ipv4() if self.host else ''
        targets = tuple(dict.fromkeys(ip for ip in (lan_ip, LOOP) if ip))
        self.media_targets = targets
        local_ips = set(targets)
        for port in range(48550, 48566):
            def relay(udp, data, addr, channel=port):
                if self.closed.is_set() or not data:
                    return
                if self.host:
                    if addr[0] not in local_ips or addr[1] != channel:
                        return
                    self.media[channel] = udp, addr
                elif data[4:8] == nat.STUN_MAGIC_BYTES or self.media[channel][1] == addr:
                    self.media[channel] = udp, addr
                else:
                    return
                self.emit(MEDIA, channel, 0, data)
            msock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            nat._tune_udp_socket(msock, 4 << 20, True)
            msock.bind(('0.0.0.0', 0))
            msock.setblocking(False)
            udp, _ = await asyncio.get_running_loop().create_datagram_endpoint(
                lambda: Endpoint(relay), sock=msock)
            self.transports.append(udp)
            self.media[port] = udp, None
            mapping[port] = udp.get_extra_info('sockname')[1]
        return mapping

    def close(self):
        self.closed.set()
        self.pending.clear()
        self.window.set()
        for stream in self.streams.values():
            stream.reader.feed_eof()
        for task in self.tasks:
            task.cancel()
        for transport in self.transports:
            transport.close()
