"""Local origin, content-addressed static assets, and fixed-upstream HTTP/WS."""
import asyncio
import contextlib
import hashlib
import json
import mimetypes
import os
import re
import secrets
import time
import zlib
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidSignature

from .auth import canonical, sign, verify
from .transport import LOOP

MAX = 16 << 20
NAME = re.compile(r'(?:lp-overlay/)?[a-zA-Z0-9_.-]+')
TYPES = {'.js': 'application/javascript', '.wasm': 'application/wasm', '.svg': 'image/svg+xml'}


def digest(data):
    return hashlib.sha256(data).hexdigest()


class Assets:
    def __init__(self, root, private):
        self.files = {}
        root = Path(root)
        for p in root.rglob('*'):
            name = p.relative_to(root).as_posix()
            if p.is_file() and NAME.fullmatch(name):
                self.files[name] = p.read_bytes()
        rev = json.loads(self.files['lp-overlay/manifest.json'])['overlay_rev']
        self.manifest = dict(overlay_rev=rev, files={k: digest(v) for k, v in self.files.items()})
        self.signed = canonical([self.manifest, sign(private, self.manifest)])


async def exchange(link, request, limit):
    stream = link.open()
    try:
        await stream.write(request + b'\n')
        buf = bytearray()
        while True:
            chunk = await stream.reader.read(65536)
            if not chunk:
                return bytes(buf)
            buf.extend(chunk)
            if len(buf) > limit:
                raise ValueError('oversized asset')
    finally:
        await stream.finish()


async def sync(link, cache, host, notify):
    cache = Path(cache)
    cache.mkdir(parents=True, exist_ok=True)
    manifest, sig = json.loads(await exchange(link, b'MANIFEST', 65536))
    verify(host, manifest, sig)
    current = cache / 'current.json'
    if current.exists():
        old, old_sig = json.loads(current.read_bytes())
        verify(host, old, old_sig)
        if old['overlay_rev'] > manifest['overlay_rev']:
            manifest, sig = old, old_sig
    result = {}
    if len(manifest['files']) > 512:
        raise ValueError('too many assets')
    total = 0
    updated = False
    for name, sha in manifest['files'].items():
        if not NAME.fullmatch(name) or not re.fullmatch('[a-f0-9]{64}', sha):
            raise ValueError('invalid asset')
        path = cache / sha
        raw = path.read_bytes() if path.is_file() else b''
        if not path.exists() or digest(raw) != sha:
            if not updated:
                notify('正在同步网页 r%d' % manifest['overlay_rev'])
                updated = True
            packed = await exchange(link, b'FILE ' + name.encode(), MAX)
            decoder = zlib.decompressobj()
            raw = decoder.decompress(packed, MAX)
            if not decoder.eof or digest(raw) != sha:
                raise ValueError('asset hash mismatch')
            tmp = path.with_suffix('.part')
            tmp.write_bytes(raw)
            os.replace(tmp, path)
        total += len(raw)
        if total > 64 << 20:
            raise ValueError('asset bundle too large')
        result[name] = raw
    tmp = current.with_suffix('.part')
    tmp.write_bytes(canonical([manifest, sig]))
    os.replace(tmp, current)
    return result


async def pipe(reader, writer, stream):
    async def upstream():
        while True:
            data = await reader.read(32768)
            if not data:
                return
            await stream.write(data)

    async def downstream():
        while True:
            data = await stream.reader.read(32768)
            if not data:
                return
            writer.write(data)
            await writer.drain()

    tasks = [asyncio.create_task(f()) for f in (upstream, downstream)]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def serve(stream, assets, web_port, bridge_port, bridge_key="", on_rename=None,
                ota_offer=None, on_ota=None, local_ota_rev=0, on_unbind_self=None):
    writer = None
    try:
        line = (await asyncio.wait_for(stream.reader.readline(), 5)).rstrip()
        if line == b'MANIFEST':
            await stream.write(assets.signed)
        elif line == b'OTA_BUNDLE':
            if ota_offer:
                await ota_offer.reply(stream)
        elif line.startswith(b'OTA_PUSH '):
            peer_pub = getattr(stream.link, 'peer_pub', None)
            if on_ota and peer_pub:
                length = int(line[9:].strip())
                if 0 < length <= (4 << 20):
                    payload = await asyncio.wait_for(stream.reader.readexactly(length), 20)
                    from .overlay import verify_ota_payload
                    bundle = verify_ota_payload(payload, peer_pub, local_ota_rev)
                    if bundle:
                        on_ota(bundle)
                    await stream.write(b'OK\n')
        elif line.startswith(b'FILE '):
            data = assets.files[line[5:].decode()]
            await stream.write(await asyncio.to_thread(zlib.compress, data, 3))
        elif line.startswith(b'RENAME '):
            if on_rename:
                obj = json.loads(line[7:].decode())
                res = on_rename(str(obj.get('name', '')).strip()[:40], int(obj.get('ts', 0)))
                if asyncio.iscoroutine(res):
                    await res
            await stream.write(b'OK\n')
        elif line.startswith(b'UNBIND_SELF '):
            peer_pub = getattr(stream.link, 'peer_pub', None)
            if not peer_pub or not on_unbind_self:
                raise PermissionError('unbind unavailable')
            challenge, sig = json.loads(line[12:].decode())
            if challenge.get('pub') != peer_pub or abs(time.time() - int(challenge.get('ts') or 0)) > 65:
                raise PermissionError('stale unbind challenge')
            verify(peer_pub, challenge, sig)
            await stream.write(b'OK\n')
            res = on_unbind_self(peer_pub)
            if asyncio.iscoroutine(res):
                await res
        elif line in (b'WEB', b'BRIDGE'):
            port = web_port if line == b'WEB' else bridge_port
            reader, writer = await asyncio.open_connection(LOOP, port)
            if line == b'BRIDGE':
                first = await stream.reader.readline()
                writer.write(first + b'X-LNX-Bridge: ' + bridge_key.encode() + b'\r\n')
            await pipe(reader, writer, stream)
    except (OSError, ValueError, KeyError, InvalidSignature, asyncio.TimeoutError, asyncio.IncompleteReadError):
        pass
    finally:
        if writer:
            writer.close()
        with contextlib.suppress(ConnectionError):
            await stream.finish()


class Gateway:
    PREFERRED_PORTS = (18090, 18091, 18092, 18093, 18094, 0)

    def __init__(self, link, files, ports):
        self.link = link
        self.files = files
        self.script = b'<script>window.__LNX_DIRECT_PORTS__=' + canonical(ports) + b'</script>'
        self.ticket = secrets.token_urlsafe(32)
        self.cookie = 'lnx_' + secrets.token_hex(6) + '=' + secrets.token_hex(32)
        self.port = 0
        self.origin = ''
        self.alias_origin = ''
        self.base_url = ''
        self._allowed_hosts = set()
        self._allowed_origins = set()

    async def start(self, prefer_alias=False):
        self.server = None
        for cand_port in self.PREFERRED_PORTS:
            try:
                self.server = await asyncio.start_server(self.handle, LOOP, cand_port)
                break
            except OSError:
                if cand_port == 0:
                    raise
        self.server_v6 = None
        self.port = int(self.server.sockets[0].getsockname()[1])
        self.origin = f'{LOOP}:{self.port}'
        self.alias_origin = f'direct.luminoxe.localhost:{self.port}'
        self.base_url = f'http://{self.origin}'
        self._allowed_hosts = {self.origin, f'localhost:{self.port}', self.alias_origin}
        self._allowed_origins = {f'http://{h}' for h in self._allowed_hosts}
        with contextlib.suppress(OSError):
            self.server_v6 = await asyncio.start_server(self.handle, '::1', self.port)
        return self.issue_open_url(self.alias_origin if prefer_alias else None)

    def close(self):
        for srv in (getattr(self, 'server', None), getattr(self, 'server_v6', None)):
            if srv is not None:
                srv.close()

    def issue_open_url(self, host=None):
        self.ticket = secrets.token_urlsafe(32)
        target_host = host or self.origin
        return f'http://{target_host}/open/{self.ticket}'

    async def handle(self, reader, writer):
        stream = None
        try:
            header = await asyncio.wait_for(reader.readuntil(b'\r\n\r\n'), 5)
            first, *rows = header[:-4].decode('latin1').split('\r\n')
            method, target, version = first.split(' ')
            path = urlsplit(target).path
            headers = {}
            for row in rows:
                k, value = row.split(':', 1)
                headers[k.lower()] = value.strip()
            req_host = headers.get('host', '')
            if req_host not in self._allowed_hosts or self.link.closed.is_set():
                raise PermissionError()
            req_origin = headers.get('origin')
            if req_origin is not None and req_origin not in self._allowed_origins:
                raise PermissionError()
            if headers.get('sec-fetch-site', 'none') not in ('none', 'same-origin'):
                raise PermissionError()
            if self.ticket and path == '/open/' + self.ticket:
                self.ticket = None
                writer.write(('HTTP/1.1 303 See Other\r\nLocation: /\r\nSet-Cookie: ' + self.cookie +
                              '; Path=/; HttpOnly; SameSite=Strict\r\nReferrer-Policy: no-referrer\r\n'
                              'Connection: close\r\nContent-Length: 0\r\n\r\n').encode())
            elif self.cookie not in headers.get('cookie', '').split('; '):
                raise PermissionError()
            elif path == '/config.js' or path.startswith(('/api/', '/lp-api/')) or headers.get('upgrade', '').lower() == 'websocket':
                stream = self.link.open()
                route = b'BRIDGE\n' if path.startswith('/lp-api/') else b'WEB\n'
                headers.pop('cookie', None)
                if 'upgrade' not in headers:
                    headers['connection'] = 'close'
                raw = first + ''.join('\r\n%s: %s' % item for item in headers.items()) + '\r\n\r\n'
                await stream.write(route + raw.encode('latin1'))
                await pipe(reader, writer, stream)
            else:
                name = path.lstrip('/').removeprefix('resources/') or 'index.html'
                body = self.files[name]
                ext = Path(name).suffix
                if ext == '.html':
                    body = body.replace(b'<head>', b'<head>' + self.script, 1)
                mime = TYPES.get(ext) or mimetypes.guess_type(name)[0] or 'application/octet-stream'
                writer.write(('HTTP/1.1 200 OK\r\nContent-Type: %s\r\nContent-Length: %d\r\n'
                              'Cache-Control: no-store\r\nX-Frame-Options: SAMEORIGIN\r\n'
                              'Cross-Origin-Opener-Policy: same-origin\r\n'
                              'Cross-Origin-Embedder-Policy: require-corp\r\n'
                              'Connection: close\r\n\r\n' % (mime, len(body))).encode())
                if method != 'HEAD':
                    writer.write(body)
            await writer.drain()
        except (ValueError, OSError, KeyError, asyncio.TimeoutError, asyncio.IncompleteReadError,
                asyncio.LimitOverrunError):
            if not stream and not writer.is_closing():
                writer.write(b'HTTP/1.1 403 Forbidden\r\nConnection: close\r\nContent-Length: 0\r\n\r\n')
        finally:
            writer.close()
            if stream:
                with contextlib.suppress(ConnectionError):
                    await stream.finish()
