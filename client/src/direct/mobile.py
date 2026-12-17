"""Chaquopy adapter. Android owns storage, QR capture and user consent."""
import asyncio
import concurrent.futures
import json
import os
from pathlib import Path
import shutil
import threading
import time

from . import auth, bootstrap, gateway, overlay, session, transport

_HUBS_LOCK = threading.Lock()
_HUBS = {}


class _RelayOtaHub:
    """Shares the newest Ed25519-verified PC OTA bundle across all active phone->host tunnels."""

    def __init__(self, cache_dir):
        self._lock = threading.Lock()
        self._store_path = Path(cache_dir) / '_ota_relay.json'
        self._rev = 0
        self._bundle = None
        self._clients = set()
        self._load()

    def _load(self):
        if not self._store_path.is_file():
            return
        try:
            obj = json.loads(self._store_path.read_text(encoding='utf-8'))
            rev = int(obj.get('ota_rev') or 0)
            if rev > 0 and isinstance(obj.get('payload_gz_b64'), str) and isinstance(obj.get('files_manifest'), list):
                self._rev = rev
                self._bundle = obj
        except Exception:
            pass

    def snapshot(self):
        with self._lock:
            return self._rev, self._bundle

    def register(self, client):
        with self._lock:
            self._clients.add(client)

    def unregister(self, client):
        with self._lock:
            self._clients.discard(client)

    def accept_bundle(self, bundle):
        if not isinstance(bundle, dict):
            return False
        rev = int(bundle.get('ota_rev') or 0)
        if rev <= 0:
            return False
        with self._lock:
            if rev <= self._rev:
                return False
            self._rev = rev
            self._bundle = bundle
            targets = list(self._clients)
        try:
            self._store_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._store_path.with_suffix('.part')
            tmp.write_text(json.dumps(bundle, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
            os.replace(tmp, self._store_path)
        except Exception:
            pass
        for client in targets:
            client.push_ota_if_needed()
        return True


def _get_relay_hub(cache_dir):
    key = str(Path(cache_dir).resolve())
    with _HUBS_LOCK:
        hub = _HUBS.get(key)
        if hub is None:
            hub = _RelayOtaHub(cache_dir)
            _HUBS[key] = hub
        return hub


def bind(ticket):
    profile = auth.import_ticket(ticket)
    if profile['role'] != 'phone':
        raise ValueError('phone invitation required')
    return json.dumps(profile)


def code(profile):
    return auth.token(json.loads(profile)['secret'])


class Client:
    def __init__(self, raw, cache, library, ui, peers_json=None, device_name=''):
        self.loop = asyncio.new_event_loop()
        self._link = None
        self._ready = False
        self._remote_ota_rev = 0
        self._pushed_rev = 0
        profile = json.loads(raw)
        self._profile = profile
        self._hub = _get_relay_hub(cache)
        self._hub.register(self)
        if peers_json is None:
            peers = list(bootstrap.DEFAULT_PEERS)
        else:
            try:
                peers = bootstrap.parse_peers(json.loads(peers_json))
            except Exception:
                peers = []
        host_cache = Path(cache) / profile['host']
        host_overlay = host_cache / '_overlay'
        src_overlay = Path(cache).parent / 'overlay'
        if src_overlay.is_dir():
            host_overlay.mkdir(parents=True, exist_ok=True)
            for item in src_overlay.iterdir():
                if item.is_file():
                    dst = host_overlay / item.name
                    if not dst.exists():
                        shutil.copyfile(item, dst)
        on_rename = getattr(ui, 'renamed', None)
        relay_offer = overlay.RelayOtaOffer(profile['key'], self._hub)

        def on_remote_info(info):
            self._remote_ota_rev = int((info or {}).get('ota_rev') or 0)

        def on_connected(url):
            self._ready = True
            ui.connected(url)
            self.push_ota_if_needed()

        self.task = self.loop.create_task(session.join(profile, host_cache,
            bootstrap.EasyTier(library=library), ui.status, on_connected, approve=ui.approve,
            peer=tuple(peers), overlay_root=host_overlay, on_rename=on_rename,
            link_cb=lambda lnk: setattr(self, '_link', lnk),
            ota_offer=relay_offer, on_ota=self._hub.accept_bundle,
            validate_ota_files=False, remote_info_cb=on_remote_info,
            device_name=str(device_name or '').strip()[:40]))
        threading.Thread(target=self.run, args=(ui,), daemon=True).start()

    def push_ota_if_needed(self):
        if self.loop.is_closed() or not self._ready:
            return
        rev, bundle = self._hub.snapshot()
        if not bundle or rev <= max(self._remote_ota_rev, self._pushed_rev):
            return

        async def _push():
            lnk = self._link
            if not lnk or lnk.closed.is_set():
                return
            r, b = self._hub.snapshot()
            if not b or r <= max(self._remote_ota_rev, self._pushed_rev):
                return
            try:
                ok = await overlay.push_ota_bundle(lnk, self._profile['key'], b)
                if ok:
                    self._pushed_rev = r
            except Exception:
                pass

        try:
            self.loop.call_soon_threadsafe(lambda: asyncio.create_task(_push()))
        except RuntimeError:
            pass

    def unbind_self(self, timeout=1.5):
        lnk = self._link
        if not lnk or lnk.closed.is_set() or self.loop.is_closed():
            return False
        pub = auth.public(self._profile['key'])
        challenge = dict(pub=pub, ts=int(time.time()))
        sig = auth.sign(self._profile['key'], challenge)
        payload = b'UNBIND_SELF ' + auth.canonical([challenge, sig])
        fut = concurrent.futures.Future()

        async def _send_unbind():
            try:
                res = await asyncio.wait_for(gateway.exchange(lnk, payload, 128), max(0.3, float(timeout)))
                if not fut.done():
                    fut.set_result(res.strip() == b'OK')
            except Exception:
                if not fut.done():
                    fut.set_result(False)

        try:
            self.loop.call_soon_threadsafe(lambda: asyncio.create_task(_send_unbind()))
            return bool(fut.result(timeout=max(0.4, float(timeout) + 0.3)))
        except Exception:
            return False

    def rename(self, name, ts):
        name = str(name or '').strip()[:40]
        if not name or self.loop.is_closed():
            return
        payload = b'RENAME ' + auth.canonical({'name': name, 'ts': int(ts)})
        async def _push():
            lnk = self._link
            if lnk and not lnk.closed.is_set():
                try:
                    await asyncio.wait_for(gateway.exchange(lnk, payload, 256), 3)
                except Exception:
                    pass
        try:
            self.loop.call_soon_threadsafe(lambda: asyncio.create_task(_push()))
        except RuntimeError:
            pass

    def unbind_self(self, timeout=1.5):
        lnk = self._link
        if not lnk or lnk.closed.is_set() or self.loop.is_closed():
            return False
        pub = auth.public(self._profile['key'])
        challenge = dict(pub=pub, ts=int(time.time()))
        sig = auth.sign(self._profile['key'], challenge)
        payload = b'UNBIND_SELF ' + auth.canonical([challenge, sig])
        fut = concurrent.futures.Future()

        async def _send_unbind():
            try:
                res = await asyncio.wait_for(gateway.exchange(lnk, payload, 128), max(0.3, float(timeout)))
                if not fut.done():
                    fut.set_result(res.strip() == b'OK')
            except Exception:
                if not fut.done():
                    fut.set_result(False)

        try:
            self.loop.call_soon_threadsafe(lambda: asyncio.create_task(_send_unbind()))
            return bool(fut.result(timeout=max(0.4, float(timeout) + 0.3)))
        except Exception:
            return False

    def run(self, ui):
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_until_complete(self.task)
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            print(f'[direct-mobile] failed ({type(exc).__name__}): {exc}', flush=True)
            ui.failed(transport.REFUSED)
        finally:
            self._hub.unregister(self)
            self._link = None
            self.loop.run_until_complete(self.loop.shutdown_asyncgens())
            self.loop.run_until_complete(self.loop.shutdown_default_executor())
            self.loop.close()

    def stop(self):
        if not self.loop.is_closed():
            self.loop.call_soon_threadsafe(self.task.cancel)
