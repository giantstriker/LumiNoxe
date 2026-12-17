"""Mutually authenticated bootstrap. No user data is accepted on this socket."""
import asyncio
import base64
import hashlib
import hmac
import json
import os
import secrets
import time

try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
    from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
except ImportError:  # Legacy frozen PyInstaller EXEs ship _rust.pyd without hazmat wrappers
    from cryptography.hazmat.bindings._rust import openssl as _rust_openssl

    class Ed25519PrivateKey:
        generate = staticmethod(_rust_openssl.ed25519.generate_key)
        from_private_bytes = staticmethod(_rust_openssl.ed25519.from_private_bytes)

    class Ed25519PublicKey:
        from_public_bytes = staticmethod(_rust_openssl.ed25519.from_public_bytes)

    class X25519PrivateKey:
        generate = staticmethod(_rust_openssl.x25519.generate_key)
        from_private_bytes = staticmethod(_rust_openssl.x25519.from_private_bytes)

    class X25519PublicKey:
        from_public_bytes = staticmethod(_rust_openssl.x25519.from_public_bytes)

    ChaCha20Poly1305 = _rust_openssl.aead.ChaCha20Poly1305


def enc(data):
    return base64.urlsafe_b64encode(data).decode()


def dec(data):
    return base64.b64decode(data, altchars=b'-_', validate=True)


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':')).encode()


def derive(secret, purpose):
    return hmac.digest(dec(secret), purpose.encode(), 'sha256')


def token(secret, bucket=None):
    if bucket is None:
        bucket = int(time.time()) // 30
    n = int.from_bytes(derive(secret, 'phone/%d' % bucket)[:8], 'big')
    return '%08d' % (n % 100000000)


def identity():
    return enc(Ed25519PrivateKey.generate().private_bytes_raw())


def public(private):
    return enc(Ed25519PrivateKey.from_private_bytes(dec(private)).public_key().public_bytes_raw())


def sign(private, obj):
    return enc(Ed25519PrivateKey.from_private_bytes(dec(private)).sign(canonical(obj)))


def verify(key, obj, signature):
    Ed25519PublicKey.from_public_bytes(dec(key)).verify(dec(signature), canonical(obj))


def host_code(pub_key):
    return str(pub_key or '')[:10]


DEFAULT_TICKET_TTL = 7 * 86400
TICKET_TTL_CHOICES = (
    (600, '10 分钟（最安全）'),
    (3600, '1 小时（较安全）'),
    (86400, '24 小时（跨日）'),
    (7 * 86400, '7 天（默认，推荐更改为更短时间）'),
)


def issue(host, role, ttl=DEFAULT_TICKET_TTL):
    if role not in ('phone', 'pc'):
        raise ValueError('role')
    ttl = max(60, int(ttl or DEFAULT_TICKET_TTL))
    secret = enc(os.urandom(32))
    host[role] = {'secret': secret, 'expires': time.time() + ttl}
    payload = dict(role=role, secret=secret, host=public(host['key']))
    name = str(host.get('name') or '').strip()[:40]
    if name:
        payload['name'] = name
    return enc(canonical(payload))


def import_ticket(ticket):
    obj = json.loads(dec(ticket.strip()))
    allowed_keys = {'role', 'secret', 'host', 'name'}
    if (not {'role', 'secret', 'host'}.issubset(obj) or not set(obj).issubset(allowed_keys)
            or obj['role'] not in ('pc', 'phone')
            or any(len(dec(obj[k])) != 32 for k in ('secret', 'host'))):
        raise ValueError('invalid ticket')
    res = dict(obj, key=identity())
    if 'name' in obj:
        res['name'] = str(obj['name'] or '').strip()[:40]
    return res


def check_phone(host, code, now):
    phone = host['phone']
    if not phone.get('pub'):
        raise PermissionError('phone not enrolled')
    used = [i for i in phone.get('used', []) if i >= now - 2]
    for i in range(now - 2, now + 3):
        if i not in used and secrets.compare_digest(token(phone['secret'], i), code):
            phone['used'] = used + [i]
            return
    raise PermissionError('invalid or reused token')


async def receive(reader, secret, label):
    line = await reader.readline()
    if not line:
        raise ConnectionError('closed during bootstrap')
    if len(line) > 8192:
        raise ValueError('bad frame')
    data = dec(line.strip())
    return json.loads(ChaCha20Poly1305(derive(secret, label)).decrypt(data[:12], data[12:], None))


async def send(writer, secret, label, obj):
    nonce = os.urandom(12)
    data = ChaCha20Poly1305(derive(secret, label)).encrypt(nonce, canonical(obj), None)
    writer.write(enc(nonce + data).encode() + b'\n')
    await writer.drain()


def session_key(secret, private, remote, challenge):
    shared = private.exchange(X25519PublicKey.from_public_bytes(dec(remote)))
    return derive(secret, 'session/' + challenge + '/' + enc(shared))


async def accept(reader, writer, host, info, persist):
    role = {b'P': 'phone', b'C': 'pc'}[await reader.readexactly(1)]
    peer = host[role]
    secret = peer['secret']
    ephemeral = X25519PrivateKey.generate()
    nonce = secrets.token_hex(24)
    hello = dict(nonce=nonce, dh=enc(ephemeral.public_key().public_bytes_raw()), info=info)
    await send(writer, secret, 'hello', [hello, sign(host['key'], hello)])
    req, sig = await receive(reader, secret, 'request')
    if req['nonce'] != nonce or abs(time.time() - req['ts']) > 65:
        raise PermissionError('stale')
    verify(peer.get('pub', req['pub']), req, sig)
    if peer.get('pub', req['pub']) != req['pub'] or host[role] is not peer:
        raise PermissionError('device changed')
    if not peer.get('pub') and time.time() > peer['expires']:
        raise PermissionError('expired ticket')
    key = session_key(secret, ephemeral, req['dh'], nonce)
    is_bound = bool(peer.get('pub'))
    trust_bound = bool(host.get('trust_bound_pc', True))
    code = str(req.get('code') or '').strip()
    if role == 'pc':
        if not is_bound:
            if not code:
                raise PermissionError('first binding requires phone code')
            check_phone(host, code, int(time.time()) // 30)
            approval = False
        elif code:
            check_phone(host, code, int(time.time()) // 30)
            approval = False
        elif trust_bound:
            # Known Ed25519 pubkey already verified above with fresh nonce + X25519 secret
            approval = False
        else:
            approval = True
    else:
        approval = False
        if not any(secrets.compare_digest(token(secret, i), code)
                   for i in range(int(time.time()) // 30 - 2, int(time.time()) // 30 + 3)):
            raise PermissionError('phone clock')
    peer['pub'] = req['pub']
    persist(host)
    await send(writer, enc(key), 'ok', nonce)
    return key, req['info'], role, approval


async def connect(reader, writer, profile, info, code=''):
    secret = profile['secret']
    phone = profile['role'] == 'phone'
    writer.write(b'P' if phone else b'C')
    await writer.drain()
    hello, sig = await receive(reader, secret, 'hello')
    verify(profile['host'], hello, sig)
    ephemeral = X25519PrivateKey.generate()
    nonce = hello['nonce']
    key = session_key(secret, ephemeral, hello['dh'], nonce)
    req = dict(nonce=nonce, dh=enc(ephemeral.public_key().public_bytes_raw()),
               ts=int(time.time()), pub=public(profile['key']), info=info,
               code=token(secret) if phone else code)
    await send(writer, secret, 'request', [req, sign(profile['key'], req)])
    if await receive(reader, enc(key), 'ok') != nonce:
        raise PermissionError('bad acknowledgement')
    return key, hello['info']
