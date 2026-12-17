"""Only paired clients may offer a newer overlay or OTA bundle, never arbitrary filesystem paths."""
import asyncio
import contextlib
import json
import zlib
from pathlib import Path

from . import auth, gateway


class Offer:
    def __init__(self, root, key):
        self.files = {}
        root = Path(root)
        manifest = json.loads((root / 'manifest.json').read_bytes())
        for spec in manifest['modules']:
            name = spec['file']
            if not gateway.NAME.fullmatch(name) or not name.endswith('.js'):
                raise ValueError('bad plugin')
            raw = (root / name).read_bytes().replace(b'\r', b'')
            if spec['sha256'] != gateway.digest(raw):
                raise ValueError('bundled asset digest mismatch')
            self.files[name] = raw
        self.revision = manifest['overlay_rev']
        self.signed = auth.canonical([manifest, auth.sign(key, manifest)])

    async def reply(self, stream, line):
        if line == b'OVERLAY':
            await stream.write(self.signed)
        else:
            name = line[8:].decode()
            if name in self.files:
                await stream.write(zlib.compress(self.files[name]))


async def upgrade(link, peer_key, revision, assets, root, key, notify):
    from ..overlay_bundle import ALLOWED_MODULE_FILES, apply_overlay_bundle

    if revision <= assets.manifest['overlay_rev']:
        return
    raw = await gateway.exchange(link, b'OVERLAY', 65536)
    manifest, sig = json.loads(raw)
    auth.verify(peer_key, manifest, sig)
    modules = manifest['modules']
    if (revision != manifest['overlay_rev'] or len(modules) != len(ALLOWED_MODULE_FILES)
            or {m['file'] for m in modules} != ALLOWED_MODULE_FILES):
        raise ValueError('invalid overlay')
    files = {}
    remaining = 3 << 20
    for spec in modules:
        name = spec['file']
        data = assets.files.get('lp-overlay/' + name, b'').replace(b'\r\n', b'\n')
        if gateway.digest(data) != spec['sha256']:
            packed = await gateway.exchange(link, b'OVERLAY ' + name.encode(), 3 << 20)
            decoder = zlib.decompressobj()
            data = decoder.decompress(packed, remaining + 1)
            if not decoder.eof or gateway.digest(data) != spec['sha256']:
                raise ValueError('bad overlay data')
        remaining -= len(data)
        if remaining < 0:
            raise ValueError('large overlay')
        files[name] = data.decode()
    ok, _, rev = apply_overlay_bundle(root, dict(manifest, files=files))
    if ok:
        updated = gateway.Assets(root, key)
        assets.manifest, assets.files, assets.signed = updated.manifest, updated.files, updated.signed
        notify('网页已同步至 r%d' % rev)


class OtaOffer:
    """Signs local client OTA bundle with the peer's Ed25519 identity for P2P delivery."""

    def __init__(self, base_dir, version, key, static_dir=None, bundle=None):
        from .. import ota_updater

        self.base_dir = Path(base_dir)
        self.version = str(version or '1.0.0')
        self.key = key
        self.static_dir = Path(static_dir) if static_dir else None
        self._bundle = bundle
        if bundle is not None:
            self.revision = int(bundle.get('ota_rev') or 0)
        else:
            self.revision = int(ota_updater.get_effective_ota_rev(self.base_dir) or 0)
        self._signed = None

    def bundle_bytes(self):
        if self._signed is not None:
            return self._signed
        from .. import ota_updater

        bundle = self._bundle
        if bundle is None:
            bundle = ota_updater.export_client_ota_bundle(
                self.base_dir,
                self.version,
                ota_rev=self.revision,
                static_dir=self.static_dir,
            )
        if not bundle:
            return b''
        sig = auth.sign(self.key, bundle)
        self._signed = auth.canonical({'bundle': bundle, 'sig': sig})
        return self._signed

    async def reply(self, stream):
        data = await asyncio.to_thread(self.bundle_bytes)
        if data:
            await stream.write(data)


def sign_ota_bundle(key, bundle):
    """Wrap an OTA bundle dict with an Ed25519 signature under `key`."""
    return auth.canonical({'bundle': bundle, 'sig': auth.sign(key, bundle)})


class RelayOtaOffer:
    """Dynamic OtaOffer backed by a shared phone relay store (zero PC `ota_updater` dependency)."""

    def __init__(self, key, store):
        self.key = key
        self.store = store

    @property
    def revision(self):
        rev, _ = self.store.snapshot()
        return int(rev or 0)

    def bundle_bytes(self):
        _rev, bundle = self.store.snapshot()
        if not bundle:
            return b''
        return sign_ota_bundle(self.key, bundle)

    async def reply(self, stream):
        data = await asyncio.to_thread(self.bundle_bytes)
        if data:
            await stream.write(data)


def verify_ota_payload(raw_bytes, peer_key, local_rev, validate_files=True):
    """Verify Ed25519 signature + bundle integrity and return bundle only if strictly newer."""
    if not raw_bytes:
        return None
    obj = json.loads(raw_bytes)
    bundle = obj['bundle']
    sig = obj['sig']
    if not isinstance(bundle, dict) or not isinstance(sig, str):
        raise ValueError('invalid_ota_envelope')
    auth.verify(peer_key, bundle, sig)
    if int(bundle.get('schema') or 0) != 1:
        raise ValueError('unsupported_ota_schema')
    rev = int(bundle.get('ota_rev') or 0)
    if rev <= 0 or rev > 1000000:
        raise ValueError('ota_rev_out_of_range')
    if not isinstance(bundle.get('payload_gz_b64'), str) or not isinstance(bundle.get('files_manifest'), list):
        raise ValueError('invalid_ota_meta')
    if validate_files:
        from .. import ota_updater
        ok, err, _ = ota_updater.validate_client_ota_bundle(bundle)
        if not ok:
            raise ValueError(f'invalid_ota_bundle:{err}')
    if rev <= int(local_rev):
        return None
    return bundle


async def push_ota_bundle(link, key, bundle):
    """Push a signed OTA bundle directly over an established LNXD session."""
    if not link or link.closed.is_set() or not bundle:
        return False
    raw = sign_ota_bundle(key, bundle)
    if len(raw) > (4 << 20):
        return False
    stream = link.open()
    try:
        await stream.write(f'OTA_PUSH {len(raw)}\n'.encode() + raw)
        ack = await asyncio.wait_for(stream.reader.read(64), 25)
        return ack.strip() == b'OK'
    finally:
        with contextlib.suppress(ConnectionError):
            await stream.finish()
