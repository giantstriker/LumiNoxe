"""Common session lifecycle for the desktop UI and Android."""
import asyncio
import contextlib
import json
import secrets
import socket
import time

from cryptography.exceptions import InvalidSignature, InvalidTag

from . import auth, bootstrap, gateway, overlay, transport
from .. import net_traversal as nat


def _clean_name(value):
    return str(value or '').strip()[:40]


async def answer(stream, profile, approve, offer, on_rename=None, ota_offer=None):
    try:
        line = await stream.reader.readline()
        if offer and line.startswith(b'OVERLAY'):
            await offer.reply(stream, line.strip())
            return
        if ota_offer and line.strip() == b'OTA_BUNDLE':
            await ota_offer.reply(stream)
            return
        if line.startswith(b'RENAME '):
            obj = json.loads(line[7:].decode())
            name = _clean_name(obj.get('name'))
            ts = int(obj.get('ts', 0))
            if name and on_rename:
                res = on_rename(name, ts)
                if asyncio.iscoroutine(res):
                    await res
            await stream.write(b'OK\n')
            return
        if not line.startswith(b'APPROVE ') or profile['role'] != 'phone':
            return
        challenge = json.loads(line[8:])
        if await asyncio.to_thread(approve, challenge['device'][:12]):
            await stream.write(auth.sign(profile['key'], challenge).encode())
    finally:
        with contextlib.suppress(ConnectionError):
            await stream.finish()


class Host:
    def __init__(self, profile, persist, serve, factory, notify, peer=bootstrap.DEFAULT_PEERS,
                 upgrade=None, on_rename=None, ota_rev=0, on_ota=None):
        self.upgrade = upgrade
        self.on_rename = on_rename
        self.ota_rev = int(ota_rev or 0)
        self.on_ota = on_ota
        self.profile = profile
        self.persist = persist
        self.serve = serve
        self.factory = factory
        self.notify = notify
        self.peer = peer
        self.active = {}
        self.active_phones = {}
        self.tiers = {}
        self.attempts = 0
        self.discovery = bootstrap.Discovery(profile)
        self.listeners = []
        self.handlers = set()

    def _host_identity_info(self, info):
        name = _clean_name(self.profile.get('name') or socket.gethostname())
        ts = int(self.profile.get('name_ts') or 0)
        info['host_name'] = name
        info['host_name_ts'] = ts
        if self.ota_rev > 0:
            info['ota_rev'] = self.ota_rev
        return info

    async def broadcast_name(self, name, ts, skip_role=None):
        payload = b'RENAME ' + auth.canonical({'name': name, 'ts': int(ts)})
        for r, link in list(self.active.items()):
            if r == skip_role:
                continue
            with contextlib.suppress(Exception):
                await asyncio.wait_for(gateway.exchange(link, payload, 256), 3)

    async def apply_name(self, name, ts, skip_role=None):
        name = _clean_name(name)
        ts = int(ts or 0)
        cur_ts = int(self.profile.get('name_ts') or 0)
        if not name or ts < cur_ts:
            return
        if name == self.profile.get('name') and ts == cur_ts:
            return
        self.profile['name'] = name
        self.profile['name_ts'] = ts
        self.persist(self.profile)
        if self.on_rename:
            self.on_rename(name, ts)
        await self.broadcast_name(name, ts, skip_role=skip_role)

    def stop_tier(self, role):
        tier = self.tiers.pop(role, None)
        if tier:
            tier.close()

    def unbind_phone(self, pub=None):
        removed, remaining = auth.unbind_phone(self.profile, pub)
        if not removed:
            return False, remaining
        self.persist(self.profile)
        if pub is None:
            for link in list(self.active_phones.values()):
                link.close()
            self.active_phones.clear()
            self.active.pop('phone', None)
            self.stop_tier('phone')
        else:
            link = self.active_phones.pop(pub, None)
            if link:
                if self.active.get('phone') is link:
                    nxt = next(iter(self.active_phones.values()), None)
                    if nxt is not None:
                        self.active['phone'] = nxt
                    else:
                        self.active.pop('phone', None)
                link.close()
            ticket_open = float((self.profile.get('phone') or {}).get('expires') or 0) > time.time()
            if remaining == 0 and not ticket_open:
                self.stop_tier('phone')
        return True, remaining

    async def approve(self):
        candidates = list(self.active_phones.values())
        if not candidates and self.active.get('phone') is not None:
            candidates = [self.active['phone']]
        if not candidates:
            raise PermissionError('phone offline')
        challenge = dict(device=self.profile['pc']['pub'], nonce=secrets.token_hex(24))
        last_exc = None
        for phone in candidates:
            if getattr(phone, 'closed', None) and phone.closed.is_set():
                continue
            try:
                sig = await gateway.exchange(phone, b'APPROVE ' + auth.canonical(challenge), 128)
                peer_pub = getattr(phone, 'peer_pub', None) or self.profile['phone']['pub']
                auth.verify(peer_pub, challenge, sig)
                return
            except Exception as exc:
                last_exc = exc
        raise (last_exc if isinstance(last_exc, Exception) else PermissionError('phone offline'))

    async def handle(self, reader, writer, wan):
        link = None
        role = None
        peer_pub = None
        sockets = {}
        self.handlers.add(asyncio.current_task())
        self.attempts += 1
        try:
            if self.attempts > 8:
                return
            sockets, info = await asyncio.to_thread(transport.prepare, wan)
            self._host_identity_info(info)
            key, remote, role, approval, peer_pub = await asyncio.wait_for(
                auth.accept(reader, writer, self.profile, info, self.persist), 6)
            writer.close()
            allowed = asyncio.Event()

            async def incoming(stream):
                await allowed.wait()
                await self.serve(stream)

            link = transport.Link(key, True, incoming)
            link.peer_pub = peer_pub
            await link.punch(sockets, remote, wan, local_nat=info.get('nat', 0))
            if role == 'pc' or len(self.active_phones) + (0 if peer_pub in self.active_phones else 1) >= auth.MAX_BOUND_PHONES:
                self.stop_tier(role)
            if approval:
                await asyncio.wait_for(self.approve(), 25)
            if role == 'phone':
                previous = self.active_phones.get(peer_pub)
                if previous:
                    previous.close()
                self.active_phones[peer_pub] = link
                self.active['phone'] = link
            else:
                previous = self.active.get(role)
                if previous:
                    previous.close()
                self.active[role] = link
            r_name = _clean_name(remote.get('host_name'))
            r_ts = int(remote.get('host_name_ts') or 0)
            if r_name and r_ts > int(self.profile.get('name_ts') or 0):
                await self.apply_name(r_name, r_ts, skip_role=role)
            if self.upgrade and remote.get('revision'):
                await asyncio.wait_for(self.upgrade(link, peer_pub, remote['revision']), 25)
            await link.bind_media()
            allowed.set()
            self.notify(f'手机已直连 ({len(self.active_phones)}/{auth.MAX_BOUND_PHONES})' if role == 'phone' else '电脑已直连')
            self.attempts -= 1
            ota_task = None
            remote_ota_rev = int(remote.get('ota_rev') or 0)
            if self.on_ota and remote_ota_rev > self.ota_rev:
                async def _fetch_peer_ota():
                    try:
                        raw = await asyncio.wait_for(gateway.exchange(link, b'OTA_BUNDLE', 4 << 20), 20)
                        bundle = overlay.verify_ota_payload(raw, peer_pub, self.ota_rev)
                        if bundle:
                            self.on_ota(bundle)
                    except (OSError, ValueError, KeyError, InvalidSignature, asyncio.TimeoutError,
                            asyncio.IncompleteReadError) as exc:
                        print(f'[direct-ota] host fetch skipped ({type(exc).__name__}): {exc}', flush=True)
                ota_task = asyncio.create_task(_fetch_peer_ota())
            try:
                await link.closed.wait()
            finally:
                if ota_task:
                    ota_task.cancel()
                self.attempts += 1
        except (OSError, ValueError, KeyError, InvalidTag, InvalidSignature, asyncio.TimeoutError,
                asyncio.IncompleteReadError, TypeError) as exc:
            print(f'[direct-host] handle failed ({type(exc).__name__}): {exc}', flush=True)
            msg = str(exc)
            if 'phone bind limit' in msg:
                self.notify(f'绑定受限：最多允许绑定 {auth.MAX_BOUND_PHONES} 台手机，请先解绑旧设备')
            elif 'phone not enrolled' in msg:
                self.notify('鉴权失败：请先用手机扫码并完成至少一次配对连接')
            elif 'first binding requires phone code' in msg:
                self.notify('鉴权失败：首次绑定桌面端必须填写手机 8 位动态验证码')
            elif 'phone offline' in msg:
                self.notify('鉴权失败：当前被控端已关闭免确认重连，需手机在线确认或输入 8 位动态码')
            elif 'invalid or reused token' in msg:
                self.notify('鉴权失败：8 位动态验证码无效、已使用或时间偏差过大')
            elif 'expired ticket' in msg:
                self.notify('鉴权失败：首次配对授权令牌已过期，请重新签发')
            else:
                self.notify('直连失败，请检查绑定、设备授权和网络')
        finally:
            self.handlers.discard(asyncio.current_task())
            self.attempts -= 1
            writer.close()
            if link:
                link.close()
                if role == 'phone':
                    if peer_pub and self.active_phones.get(peer_pub) is link:
                        del self.active_phones[peer_pub]
                    if self.active.get('phone') is link:
                        nxt = next(iter(self.active_phones.values()), None)
                        if nxt is not None:
                            self.active['phone'] = nxt
                        else:
                            self.active.pop('phone', None)
                elif self.active.get(role) is link:
                    del self.active[role]
            else:
                for sock in sockets.values():
                    sock.close()

    async def run(self, wan):
        try:
            ip = nat.detect_lan_ipv4()
            if ip != transport.LOOP:
                self.listeners.append(await asyncio.start_server(
                    lambda r, w: self.handle(r, w, False), ip, bootstrap.PORT, limit=8192))
                with contextlib.suppress(OSError):
                    await self.discovery.start()
            if wan:
                self.listeners.append(await asyncio.start_server(
                    lambda r, w: self.handle(r, w, True), transport.LOOP, bootstrap.PORT, limit=8192))
            if not self.listeners:
                raise OSError('找不到局域网网卡')
            self.notify('等待直连')
            last = {}
            while True:
                bucket = 0
                for role in ('phone', 'pc'):
                    if not wan or role not in self.profile:
                        continue
                    if role == 'pc':
                        if 'pc' in self.active:
                            continue
                    else:
                        bound_cnt = len(auth.get_phones(self.profile))
                        ticket_open = float((self.profile.get('phone') or {}).get('expires') or 0) > time.time() and bound_cnt < auth.MAX_BOUND_PHONES
                        target_cnt = min(auth.MAX_BOUND_PHONES, bound_cnt + (1 if ticket_open else 0))
                        if target_cnt == 0 or len(self.active_phones) >= target_cnt:
                            continue
                    secret = self.profile[role]['secret']
                    existing = self.tiers.get(role)
                    alive = getattr(existing, 'alive', lambda: True)() if existing else False
                    if not alive or last.get(role) != (bucket, secret):
                        self.stop_tier(role)
                        tier = self.tiers[role] = self.factory()
                        tier.start(bootstrap.config(secret, peer=self.peer, bucket=bucket))
                        last[role] = bucket, secret
                await asyncio.sleep(1)
        finally:
            for server in self.listeners:
                server.close()
            if hasattr(self.discovery, 'transport'):
                self.discovery.transport.close()
            for task in list(self.handlers):
                task.cancel()
            await asyncio.gather(*self.handlers, return_exceptions=True)
            for role in list(self.tiers):
                self.stop_tier(role)


async def join(profile, cache, tier, notify, ready, code='', approve=lambda _: False,
               peer=bootstrap.DEFAULT_PEERS, overlay_root=None, on_rename=None, link_cb=None,
               ota_offer=None, ota_rev=0, on_ota=None, validate_ota_files=True, remote_info_cb=None,
               gateway_cb=None, device_name='', gateway_alias=False):
    notify('正在发现局域网主机')
    ip = await asyncio.to_thread(bootstrap.discover, profile['secret'])
    wan = not ip
    offer = overlay.Offer(overlay_root, profile['key']) if overlay_root else None
    local_ota_rev = int((ota_offer.revision if ota_offer else ota_rev) or 0)
    sockets, info = await asyncio.to_thread(transport.prepare, wan)
    if device_name:
        info['device_name'] = _clean_name(device_name)
    if profile.get('name'):
        info['host_name'] = _clean_name(profile.get('name'))
        info['host_name_ts'] = int(profile.get('name_ts') or 0)
    if offer:
        info['revision'] = offer.revision
    if local_ota_rev > 0:
        info['ota_rev'] = local_ota_rev
    link = writer = server = ota_task = None

    async def handshake():
        nonlocal writer
        if wan:
            if not peer:
                notify('当前无可连通的 EasyTier 节点')
                raise ConnectionError(transport.REFUSED)
            notify('正在进行 EasyTier 握手')
            port = bootstrap.forward_port(tier, profile['secret'], peer)
            last_err = ''
            tries = 0
            try:
                while True:
                    tries += 1
                    try:
                        reader, writer = await asyncio.open_connection(transport.LOOP, port, limit=8192)
                        return await asyncio.wait_for(auth.connect(reader, writer, profile, info, code), 5.0)
                    except (ConnectionError, OSError, asyncio.TimeoutError) as exc:
                        last_err = f'{type(exc).__name__}:{exc}'
                        if writer:
                            writer.close()
                            writer = None
                        await asyncio.sleep(.15)
            except asyncio.CancelledError:
                print(f'[direct-mobile] handshake cancelled after {tries} tries, last={last_err}, et={tier.debug_summary()}', flush=True)
                raise
        reader, writer = await asyncio.open_connection(ip, bootstrap.PORT, limit=8192)
        return await auth.connect(reader, writer, profile, info, code)

    try:
        try:
            key, remote = await asyncio.wait_for(handshake(), 20)
            writer.close()
            def handle_remote_rename(name, ts):
                cur_ts = int(profile.get('name_ts') or 0)
                if name and (ts >= cur_ts or not profile.get('name')):
                    profile['name'] = name
                    profile['name_ts'] = ts
                    if on_rename:
                        on_rename(name, ts)
            link = transport.Link(key, False, lambda s: answer(s, profile, approve, offer, handle_remote_rename, ota_offer=ota_offer))
            notify(f'正在建立 UDP 直连 (NAT {info.get("nat", 0)}→{remote.get("nat", 0)})')
            print(f'[direct-mobile] handshake OK, local_nat={info.get("nat")}, remote_nat={remote.get("nat")}, addrs={len(info.get("addresses", []))}/{len(remote.get("addresses", []))}', flush=True)
            await link.punch(sockets, remote, wan, local_nat=info.get('nat', 0))
        finally:
            tier.close()
            if writer:
                writer.close()
        r_name = _clean_name(remote.get('host_name'))
        r_ts = int(remote.get('host_name_ts') or 0)
        cur_ts = int(profile.get('name_ts') or 0)
        if r_name and (r_ts > cur_ts or not profile.get('name')):
            profile['name'] = r_name
            profile['name_ts'] = r_ts
            if on_rename:
                on_rename(r_name, r_ts)
        if link_cb:
            link_cb(link)
        if remote_info_cb:
            remote_info_cb(remote)
        if profile['role'] == 'pc' and not code:
            notify('正在完成公钥信任校验并初始化通道...')
        ports = await link.bind_media()
        files = await asyncio.wait_for(gateway.sync(link, cache, profile['host'], notify), 90)
        server = gateway.Gateway(link, files, ports)
        url = await server.start(prefer_alias=gateway_alias)
        if gateway_cb:
            gateway_cb(server)
        notify('已建立 P2P 直连')
        ready(url)
        remote_ota_rev = int(remote.get('ota_rev') or 0)
        if on_ota and remote_ota_rev > local_ota_rev:
            async def _fetch_host_ota():
                try:
                    raw = await asyncio.wait_for(gateway.exchange(link, b'OTA_BUNDLE', 4 << 20), 20)
                    bundle = overlay.verify_ota_payload(raw, profile['host'], local_ota_rev, validate_files=validate_ota_files)
                    if bundle:
                        on_ota(bundle)
                except (OSError, ValueError, KeyError, InvalidSignature, asyncio.TimeoutError,
                        asyncio.IncompleteReadError) as exc:
                    print(f'[direct-ota] client fetch skipped ({type(exc).__name__}): {exc}', flush=True)
            ota_task = asyncio.create_task(_fetch_host_ota())
        await link.closed.wait()
        raise ConnectionError(transport.REFUSED)
    finally:
        if ota_task:
            ota_task.cancel()
        if gateway_cb:
            gateway_cb(None)
        if server and hasattr(server, 'close'):
            server.close()
        elif server and hasattr(server, 'server'):
            server.server.close()
        if link:
            link.close()
        else:
            for sock in sockets.values():
                sock.close()
