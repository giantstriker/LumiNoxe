from __future__ import annotations

import asyncio
import base64
import collections
import gzip
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import socket
import time
import urllib.parse
import uuid
from pathlib import Path
from typing import Any

from aiohttp import WSMsgType, web

from captcha import CaptchaStore, detect_captcha_mode
from i18n import LANG_COOKIE, detect_request_lang, normalize_lang, tr
from storage import HubStore, NODE_ID_RE
from templates import render_admin, render_login, render_portal, render_register, render_setup, render_token_once

# -------------------- Configuration --------------------
HUB_LISTEN_HOST = os.environ.get("HUB_LISTEN_HOST", "0.0.0.0")
HUB_LISTEN_PORT = int(os.environ.get("HUB_LISTEN_PORT", "18000"))
PORTAL_TITLE = os.environ.get("PORTAL_TITLE", "LumiNoxe 私有云串流中心")

# Optional headless bootstrap env vars (left empty in normal installs so admin is created manually via /setup)
ADMIN_USERNAME = (os.environ.get("ADMIN_USERNAME") or os.environ.get("PORTAL_USERNAME") or "").strip()
ADMIN_PASSWORD = (os.environ.get("ADMIN_PASSWORD") or os.environ.get("PORTAL_PASSWORD") or "").strip()
INITIAL_ADMIN_JOIN_TOKEN = os.environ.get("JOIN_TOKEN", "").strip()
SESSION_SECRET_ENV = os.environ.get("SESSION_SECRET", "").strip()

PUBLIC_HOST = os.environ.get("PUBLIC_HOST", "").strip()
TURN_HOST = os.environ.get("TURN_HOST", "").strip() or PUBLIC_HOST
TURN_PORT = int(os.environ.get("TURN_PORT", "43478"))
TURN_USER = os.environ.get("TURN_USER", "luminoxe")
TURN_PASS = os.environ.get("TURN_PASS", "")

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
MAX_STREAMS_PER_USER = max(0, int(os.environ.get("MAX_STREAMS_PER_USER", "1")))
PENDING_TRANSPORT_GRACE_SECS = max(0.0, float(os.environ.get("PENDING_TRANSPORT_GRACE_SECS", "8.0")))

COOKIE_NAME = "lp_portal_session"
SUNSHINE_COOKIE = "lp_sun_node"
SELF_NODE_COOKIE = "lp_self_node"
COOKIE_TTL = 7 * 24 * 3600
SUNSHINE_ROOT_PAGES = (
    "/config",
    "/apps",
    "/appasset",
    "/pin",
    "/troubleshooting",
    "/password",
    "/welcome",
    "/login",
    "/dualsense",
    "/downloads",
)

KIND_HTTP_CHUNK = 0x01
KIND_WS_BIN = 0x02
KIND_WS_TEXT = 0x03

HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "content-length",
    "host",
}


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


def client_ip(request: web.Request) -> str:
    xff = request.headers.get("X-Forwarded-For", "").strip()
    if xff:
        return xff.split(",")[0].strip()
    xri = request.headers.get("X-Real-IP", "").strip()
    if xri:
        return xri
    return request.remote or ""


# -------------------- Reverse Tunnel Session --------------------
class TunnelSession:
    def __init__(self, node_id: str, owner: str, ip: str, ws: web.WebSocketResponse) -> None:
        self.node_id = node_id
        self.owner = owner
        self.ip = ip
        self.ws = ws
        self.connected_at = time.time()
        self.bytes_transferred = 0
        self._send_lock = asyncio.Lock()
        self.http_queues: dict[str, asyncio.Queue[tuple[str, Any]]] = {}
        self.ws_open_futures: dict[str, asyncio.Future[tuple[bool, str]]] = {}
        self.ws_queues: dict[str, asyncio.Queue[tuple[int, bytes] | None]] = {}
        self.ws_video_sids: set[str] = set()
        self.ws_video_counts: dict[str, int] = {}
        self.ws_video_ts: dict[str, collections.deque[float]] = {}
        self.ws_keyframe_flushes: int = 0
        self.ws_dropped_video_packets: int = 0
        self.js_asset_cache: dict[str, tuple[bytes, str, str]] = {}
        self.lan_ip: str = ""
        self.web_port: int = 0
        self.nat_type: str = ""
        self.has_ipv6: bool = False
        self.client_version: str = ""
        self.overlay_rev: int = 0
        self.plugin_schema: int = 1
        self.overlay_export_futures: dict[str, asyncio.Future[dict[str, Any] | None]] = {}
        self.self_guard_secret: str = secrets.token_hex(24)
        self.closed = False

    def video_queue_metrics(self) -> dict[str, int]:
        now = time.monotonic()
        queued = sum(self.ws_video_counts.values())
        oldest_ms = max(
            (max(0, round((now - dq[0]) * 1000)) for dq in self.ws_video_ts.values() if dq),
            default=0,
        )
        return {
            "queued_video_packets": queued,
            "oldest_video_age_ms": oldest_ms,
            "keyframe_flushes": self.ws_keyframe_flushes,
            "dropped_video_packets": self.ws_dropped_video_packets,
        }

    def live_seconds(self) -> int:
        return max(0, int(time.time() - self.connected_at))

    async def send_json(self, obj: dict[str, Any]) -> None:
        raw = json.dumps(obj, ensure_ascii=False)
        self.bytes_transferred += len(raw.encode("utf-8"))
        async with self._send_lock:
            await self.ws.send_str(raw)

    async def send_binary(self, data: bytes) -> None:
        self.bytes_transferred += len(data)
        async with self._send_lock:
            await self.ws.send_bytes(data)

    def fail_all_pending(self, reason: str = "tunnel_closed") -> None:
        self.closed = True
        for q in list(self.http_queues.values()):
            q.put_nowait(("err", reason))
        for fut in list(self.ws_open_futures.values()):
            if not fut.done():
                fut.set_result((False, reason))
        for fut in list(self.overlay_export_futures.values()):
            if not fut.done():
                fut.set_result(None)
        for q in list(self.ws_queues.values()):
            q.put_nowait(None)

    def dispatch_text(self, raw: str) -> None:
        self.bytes_transferred += len(raw.encode("utf-8"))
        try:
            msg = json.loads(raw)
        except Exception:
            return
        mtype = msg.get("type")
        sid = msg.get("sid", "")
        if mtype == "http_res_head":
            q = self.http_queues.get(sid)
            if q:
                q.put_nowait(("head", msg))
        elif mtype == "http_res_end":
            q = self.http_queues.get(sid)
            if q:
                q.put_nowait(("end", None))
        elif mtype == "http_res_err":
            q = self.http_queues.get(sid)
            if q:
                q.put_nowait(("err", msg.get("error", "upstream_error")))
        elif mtype == "ws_opened":
            fut = self.ws_open_futures.get(sid)
            if fut and not fut.done():
                fut.set_result((True, msg.get("protocol", "")))
        elif mtype == "ws_err":
            fut = self.ws_open_futures.get(sid)
            if fut and not fut.done():
                fut.set_result((False, msg.get("error", "ws_error")))
        elif mtype == "ws_close":
            q = self.ws_queues.get(sid)
            if q:
                q.put_nowait(None)
        elif mtype == "nat_report":
            nt = str(msg.get("nat_type") or "").strip().lower()
            if nt in ("open", "cone", "symmetric", "blocked", "unknown"):
                self.nat_type = nt
            if "has_ipv6" in msg:
                self.has_ipv6 = bool(msg.get("has_ipv6"))
        elif mtype == "overlay_export_resp":
            rid = str(msg.get("req_id") or "")
            fut = self.overlay_export_futures.pop(rid, None)
            if fut and not fut.done():
                fut.set_result(msg.get("bundle") if msg.get("ok") else None)
        elif mtype == "overlay_sync_ack":
            try:
                rev = int(msg.get("overlay_rev") or 0)
                if rev > self.overlay_rev:
                    self.overlay_rev = rev
            except Exception:
                pass

    def dispatch_binary(self, raw: bytes) -> None:
        self.bytes_transferred += len(raw)
        try:
            kind, sid, payload = unpack_frame(raw)
        except Exception:
            return
        if kind == KIND_HTTP_CHUNK:
            q = self.http_queues.get(sid)
            if q:
                q.put_nowait(("chunk", payload))
        elif kind in (KIND_WS_BIN, KIND_WS_TEXT):
            q = self.ws_queues.get(sid)
            if not q:
                return
            is_video_stream = sid in self.ws_video_sids
            is_video_pkt = is_video_stream and kind == KIND_WS_BIN and len(payload) >= 2 and payload[0] == 1
            if is_video_pkt:
                is_key = payload[1] != 0
                cur_vid = self.ws_video_counts.get(sid, 0)
                # Keyframe-safe video backpressure: when a fresh IDR keyframe arrives with >12 actual video frames
                # queued, flush stale queued video packets ahead of it (preserving 100% of control 0x00 & audio 0x02).
                if is_key and cur_vid > 12:
                    kept: list[tuple[int, bytes] | None] = []
                    while not q.empty():
                        try:
                            it = q.get_nowait()
                        except asyncio.QueueEmpty:
                            break
                        if it is None or not (it[0] == KIND_WS_BIN and len(it[1]) >= 2 and it[1][0] == 1):
                            kept.append(it)
                    for it in kept:
                        try:
                            q.put_nowait(it)
                        except asyncio.QueueFull:
                            break
                    self.ws_keyframe_flushes += 1
                    self.ws_dropped_video_packets += cur_vid
                    self.ws_video_counts[sid] = 0
                    if sid in self.ws_video_ts:
                        self.ws_video_ts[sid].clear()
                if q.full():
                    if not is_key:
                        # Hard cap reached on stalled consumer: drop incoming delta frame instead of leaking RAM
                        self.ws_dropped_video_packets += 1
                        return
                    # Make room for fresh keyframe by draining one queued item
                    try:
                        dropped = q.get_nowait()
                        if dropped is not None and dropped[0] == KIND_WS_BIN and len(dropped[1]) >= 2 and dropped[1][0] == 1:
                            self.ws_video_counts[sid] = max(0, self.ws_video_counts.get(sid, 0) - 1)
                            self.ws_dropped_video_packets += 1
                            ts_dq = self.ws_video_ts.get(sid)
                            if ts_dq:
                                ts_dq.popleft()
                    except asyncio.QueueEmpty:
                        pass
                try:
                    q.put_nowait((kind, payload))
                    self.ws_video_counts[sid] = self.ws_video_counts.get(sid, 0) + 1
                    self.ws_video_ts.setdefault(sid, collections.deque()).append(time.monotonic())
                except asyncio.QueueFull:
                    self.ws_dropped_video_packets += 1
                return
            # Non-video (control / audio / text): always prioritize; if full, evict one queued item first
            if q.full():
                try:
                    dropped = q.get_nowait()
                    if is_video_stream and dropped is not None and dropped[0] == KIND_WS_BIN and len(dropped[1]) >= 2 and dropped[1][0] == 1:
                        self.ws_video_counts[sid] = max(0, self.ws_video_counts.get(sid, 0) - 1)
                        self.ws_dropped_video_packets += 1
                        ts_dq = self.ws_video_ts.get(sid)
                        if ts_dq:
                            ts_dq.popleft()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait((kind, payload))
            except asyncio.QueueFull:
                pass


# -------------------- Session Cookie (User-Bound HMAC) --------------------
def _sign_session(secret: str, username: str, expires_at: int) -> str:
    payload = f"{username}:{expires_at}"
    sig = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def current_user(request: web.Request) -> dict[str, Any] | None:
    token = request.cookies.get(COOKIE_NAME, "")
    if "." not in token:
        return None
    payload, sig = token.rsplit(".", 1)
    if ":" not in payload:
        return None
    uname, exp_s = payload.rsplit(":", 1)
    try:
        exp = int(exp_s)
    except ValueError:
        return None
    if exp < int(time.time()):
        return None
    secret: str = request.app["session_secret"]
    expected = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    store: HubStore = request.app["store"]
    u = store.get_user(uname)
    if not u or u.get("disabled"):
        return None
    return u


def _set_session_cookie(request: web.Request, resp: web.StreamResponse, username: str) -> None:
    exp = int(time.time()) + COOKIE_TTL
    is_https = request.headers.get("X-Forwarded-Proto", request.scheme) == "https"
    secret: str = request.app["session_secret"]
    resp.set_cookie(
        COOKIE_NAME,
        _sign_session(secret, username, exp),
        max_age=COOKIE_TTL,
        httponly=True,
        samesite="Lax",
        secure=is_https,
        path="/",
    )


def _strip_hub_cookie(cookie_header: str) -> str:
    if not cookie_header:
        return ""
    kept = []
    for part in cookie_header.split(";"):
        kv = part.strip()
        if not kv:
            continue
        if kv.split("=", 1)[0].strip() not in (COOKIE_NAME, SUNSHINE_COOKIE, SELF_NODE_COOKIE):
            kept.append(kv)
    return "; ".join(kept)


def _sign_self_node(secret: str, node_id: str, expires_at: int) -> str:
    payload = f"self:{node_id}:{expires_at}"
    sig = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def _verified_self_node(request: web.Request) -> str:
    tok = (request.cookies.get(SELF_NODE_COOKIE) or "").strip()
    if "." not in tok:
        return ""
    payload, sig = tok.rsplit(".", 1)
    parts = payload.split(":")
    if len(parts) != 3 or parts[0] != "self":
        return ""
    nid, exp_s = parts[1], parts[2]
    if not NODE_ID_RE.match(nid):
        return ""
    try:
        if int(exp_s) < int(time.time()):
            return ""
    except ValueError:
        return ""
    secret: str = request.app["session_secret"]
    expected = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return ""
    return nid


def _is_stream_endpoint(path: str) -> bool:
    base = (path or "").split("?", 1)[0].rstrip("/").lower()
    return (
        base.endswith("/stream.html")
        or base.endswith("/api/host/stream/webrtc")
        or "/api/host/stream/webrtc/" in base
        or base.endswith("/api/host/stream/web_socket")
        or "/api/host/stream/web_socket/" in base
    )


def _render_self_stream_blocked_html(lang: str, nid: str) -> str:
    heading = tr(lang, "self_block_heading")
    desc = tr(lang, "self_block_desc")
    back = tr(lang, "self_block_back")
    safe_nid = re.sub(r"[^a-zA-Z0-9._-]", "", nid or "")
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{heading}</title>
<style>
  body{{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#09111f;color:#e2e8f0;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI','Microsoft YaHei',sans-serif;padding:24px;box-sizing:border-box;}}
  .box{{max-width:480px;width:100%;background:#111c32;border:1px solid #7f1d1d;border-radius:16px;padding:28px 24px;text-align:center;box-shadow:0 20px 50px rgba(0,0,0,.45);}}
  .ico{{font-size:44px;margin-bottom:10px;}}
  h1{{margin:0 0 12px;font-size:21px;color:#fca5a5;}}
  p{{margin:0 0 18px;font-size:14px;line-height:1.7;color:#cbd5e1;}}
  .nid{{display:inline-block;margin-bottom:18px;padding:4px 10px;border-radius:999px;background:#1e293b;color:#94a3b8;font-size:12px;font-family:ui-monospace,Consolas,monospace;}}
  a.btn{{display:inline-block;padding:10px 20px;border-radius:10px;background:#2563eb;color:#fff;text-decoration:none;font-weight:600;font-size:14px;}}
  a.btn:hover{{background:#1d4ed8;}}
</style>
</head>
<body>
  <div class="box">
    <div class="ico">🚫</div>
    <h1>{heading}</h1>
    <div class="nid">{safe_nid}</div>
    <p>{desc}</p>
    <a class="btn" href="/">{back}</a>
  </div>
</body>
</html>"""


def _user_from_bearer(request: web.Request) -> dict[str, Any] | None:
    auth = request.headers.get("Authorization", "")
    token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    if not token:
        return None
    store: HubStore = request.app["store"]
    return store.get_user_by_token(token)


def _turn_payload(request: web.Request) -> dict[str, Any]:
    req_host = request.headers.get("X-Forwarded-Host") or request.host or ""
    host_no_port = req_host.split(":", 1)[0]
    turn_host = TURN_HOST or PUBLIC_HOST or host_no_port
    return {
        "turn_host": turn_host,
        "turn_port": TURN_PORT,
        "turn_user": TURN_USER,
        "turn_pass": TURN_PASS,
    }


async def _kick_user_tunnels(app: web.Application, username: str, reason: str) -> None:
    tunnels: dict[str, TunnelSession] = app["tunnels"]
    for nid, sess in list(tunnels.items()):
        if sess.owner == username:
            sess.fail_all_pending(reason)
            try:
                await sess.ws.close()
            except Exception:
                pass


def request_lang(request: web.Request) -> str:
    return detect_request_lang(
        request.query.get("lang"),
        request.cookies.get(LANG_COOKIE),
        request.headers.get("Accept-Language"),
    )


def _html_resp(request: web.Request, text: str, lang: str, status: int = 200) -> web.Response:
    resp = web.Response(text=text, content_type="text/html", status=status)
    ql = normalize_lang(request.query.get("lang"))
    if ql:
        resp.set_cookie(LANG_COOKIE, ql, max_age=365 * 24 * 3600, samesite="Lax", path="/")
    return resp


# -------------------- Auth, Setup & Registration Handlers --------------------
# Modular web plugins now live exclusively on clients (`client/assets/web_overlay/`).
# Hub acts as a manifest-driven same-account version coordinator & cache (supports schema 1 & 2+).
_SAFE_PLUGIN_FILE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}\.js$")
_VALID_PLUGIN_SCOPES = frozenset(("all", "index", "stream"))
_MAX_PLUGIN_MODULES = 32
_MAX_PLUGIN_BUNDLE_BYTES = 3 * 1024 * 1024


def _validate_peer_overlay_bundle(bundle: Any) -> tuple[bool, str]:
    if not isinstance(bundle, dict):
        return False, "invalid_bundle"
    try:
        rev = int(bundle.get("overlay_rev") or 0)
    except Exception:
        return False, "invalid_rev"
    if rev <= 0 or rev > 1_000_000:
        return False, "rev_out_of_range"
    files = bundle.get("files")
    modules = bundle.get("modules")
    if not isinstance(files, dict) or not isinstance(modules, list) or not modules:
        return False, "missing_files"
    if len(modules) > _MAX_PLUGIN_MODULES:
        return False, "too_many_modules"
    seen: set[str] = set()
    total = 0
    for m in modules:
        if not isinstance(m, dict):
            return False, "invalid_module"
        fname = str(m.get("file") or "")
        scope = str(m.get("scope") or "stream")
        if not _SAFE_PLUGIN_FILE_RE.match(fname) or fname in seen:
            return False, f"bad_file:{fname}"
        if scope not in _VALID_PLUGIN_SCOPES:
            return False, f"bad_scope:{fname}"
        content = files.get(fname)
        if not isinstance(content, str) or not content.strip():
            return False, f"empty_file:{fname}"
        raw = content.encode("utf-8")
        total += len(raw)
        if total > _MAX_PLUGIN_BUNDLE_BYTES:
            return False, "bundle_too_large"
        expected = str(m.get("sha256") or "").lower()
        actual = hashlib.sha256(raw).hexdigest()
        if not expected or expected != actual:
            return False, f"sha256_mismatch:{fname}"
        seen.add(fname)
    if "qos_defaults.js" not in seen:
        return False, "incomplete_bundle"
    return True, "ok"


def _owner_overlay_cache_path(owner: str) -> Path:
    safe_owner = re.sub(r"[^a-zA-Z0-9._-]", "_", owner or "unknown")[:64]
    return DATA_DIR / "overlay_cache" / f"{safe_owner}.json"


def _load_owner_overlay_cache(app: web.Application, owner: str) -> dict[str, Any] | None:
    cache: dict[str, dict[str, Any]] = app["overlay_cache"]
    if owner in cache:
        return cache[owner]
    p = _owner_overlay_cache_path(owner)
    if not p.is_file():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        ok, _ = _validate_peer_overlay_bundle(data)
        if ok:
            cache[owner] = data
            return data
    except Exception:
        pass
    return None


def _save_owner_overlay_cache(app: web.Application, owner: str, bundle: dict[str, Any]) -> None:
    app["overlay_cache"][owner] = bundle
    try:
        p = _owner_overlay_cache_path(owner)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, p)
    except Exception:
        pass


async def _request_overlay_export(session: TunnelSession, timeout: float = 8.0) -> dict[str, Any] | None:
    if session.closed:
        return None
    rid = secrets.token_hex(8)
    loop = asyncio.get_running_loop()
    fut: asyncio.Future[dict[str, Any] | None] = loop.create_future()
    session.overlay_export_futures[rid] = fut
    try:
        await session.send_json({"type": "overlay_export_req", "req_id": rid})
        return await asyncio.wait_for(fut, timeout=timeout)
    except Exception:
        return None
    finally:
        session.overlay_export_futures.pop(rid, None)


async def _coordinate_owner_overlay_sync(app: web.Application, owner: str, session: TunnelSession) -> None:
    """Coordinate same-account peer distribution: pull from newest node & push to older online nodes."""
    if session.closed or session.overlay_rev <= 0:
        return
    cached = _load_owner_overlay_cache(app, owner)
    cached_rev = int(cached.get("overlay_rev") or 0) if cached else 0
    cached_schema = int(cached.get("schema") or 1) if cached else 0
    tunnels: dict[str, TunnelSession] = app["tunnels"]

    if session.overlay_rev > cached_rev or (
        session.overlay_rev == cached_rev and session.plugin_schema > cached_schema
    ):
        bundle = await _request_overlay_export(session)
        if not bundle:
            return
        ok, err = _validate_peer_overlay_bundle(bundle)
        if not ok:
            print(f"[hub] Rejected overlay bundle from {session.node_id}: {err}")
            return
        new_rev = int(bundle["overlay_rev"])
        new_schema = int(bundle.get("schema") or 1)
        if new_rev > cached_rev or (new_rev == cached_rev and new_schema > cached_schema):
            _save_owner_overlay_cache(app, owner, bundle)
            b_schema = int(bundle.get("schema") or 1)
            print(f"[hub] Cached same-account overlay bundle r{new_rev} (schema={b_schema}, plugins={len(bundle.get('modules') or [])}) from {owner}/{session.node_id}")
            for other in list(tunnels.values()):
                if (
                    other is not session
                    and not other.closed
                    and other.owner == owner
                    and 0 < other.overlay_rev < new_rev
                    and other.plugin_schema >= b_schema
                ):
                    try:
                        await other.send_json(
                            {
                                "type": "overlay_sync_push",
                                "from_node": session.node_id,
                                "bundle": bundle,
                            }
                        )
                    except Exception:
                        pass
    elif cached and 0 < session.overlay_rev < cached_rev and session.plugin_schema >= int(cached.get("schema") or 1):
        try:
            await session.send_json(
                {
                    "type": "overlay_sync_push",
                    "from_node": "account-cache",
                    "bundle": cached,
                }
            )
        except Exception:
            pass

_MOONLIGHT_JS_PATCH_GROUPS: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    (
        "setCanvasSize",
        (
            (
                "setCanvasSize(e,t){this.canvas&&!this.isTransferred&&(this.canvas.width=e,this.canvas.height=t)}",
                "setCanvasSize(e,t){this.canvas&&!this.isTransferred&&(this.canvas.width!==e&&(this.canvas.width=e),this.canvas.height!==t&&(this.canvas.height=t))}",
            ),
            (
                "setCanvasSize(t,A){this.canvas&&!this.isTransferred&&(this.canvas.width=t,this.canvas.height=A)}",
                "setCanvasSize(t,A){this.canvas&&!this.isTransferred&&(this.canvas.width!==t&&(this.canvas.width=t),this.canvas.height!==A&&(this.canvas.height=A))}",
            ),
        ),
    ),
    (
        "drawImage_no_clearRect",
        (
            (
                "this.base.setCanvasSize(r,o),t.clearRect(0,0,r,o),t.drawImage(e,0,0,r,o)",
                "this.base.setCanvasSize(r,o),t.drawImage(e,0,0,r,o)",
            ),
            (
                "this.base.setCanvasSize(r,n),A.clearRect(0,0,r,n),A.drawImage(t,0,0,r,n)",
                "this.base.setCanvasSize(r,n),A.drawImage(t,0,0,r,n)",
            ),
        ),
    ),
    (
        "putImageData_no_clearRect",
        (
            (
                "this.base.setCanvasSize(r,o),t.clearRect(0,0,r,o),t.putImageData(e,0,0)",
                "this.base.setCanvasSize(r,o),t.putImageData(e,0,0)",
            ),
            (
                "this.base.setCanvasSize(r,n),A.clearRect(0,0,r,n),A.putImageData(t,0,0)",
                "this.base.setCanvasSize(r,n),A.putImageData(t,0,0)",
            ),
        ),
    ),
    (
        "idr_queue_threshold",
        (
            ("t>200&&this.decoder.decodeQueueSize>2", "t>500&&this.decoder.decodeQueueSize>10"),
            ("A>200&&this.decoder.decodeQueueSize>2", "A>500&&this.decoder.decodeQueueSize>10"),
        ),
    ),
)

_MOONLIGHT_STREAM_ICE_PATCH_GROUPS: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    (
        "trickle_ice_flush_on_answer",
        (
            (
                'yield this.peer.setRemoteDescription({type:"answer",sdp:e.answerSdp})}',
                'yield this.peer.setRemoteDescription({type:"answer",sdp:e.answerSdp}),this.sendIceCandidates()}',
            ),
        ),
    ),
    (
        "trickle_ice_fast_splice",
        (
            (
                'onIceCandidate(e){var t;if(!e.candidate)return void(null===(t=this.logger)||void 0===t||t.debug("ice gathering finished"));const n=e.candidate.toJSON().candidate;n&&this.pendingIceCandidates.push(n)}sendIceCandidates(){return Ql(this,void 0,void 0,function*(){var e;this.iceCandidateSendTimer=null,null!=this.iceCandidateSendTimer&&ys().clearTimeout(this.iceCandidateSendTimer);for(const t of this.pendingIceCandidates)null===(e=this.logger)||void 0===e||e.debug(`sending ice candidate: ${t}`);if(this.location&&this.pendingIceCandidates.length>0){const e=this.pendingIceCandidates.map(e=>`a=${e}`).join("\\r\\n");yield cs(this.api,this.location,"PATCH",{noUrlModify:!0,trickleIceSdpFrag:e,response:"ignore"}),this.pendingIceCandidates=[]}"complete"!=this.peer.iceGatheringState&&(this.iceCandidateSendTimer=ys().setTimeout(this.boundSendIceCandidates,2e3))})}',
                'onIceCandidate(e){var t;if(!e.candidate)return null===(t=this.logger)||void 0===t||t.debug("ice gathering finished"),void(this.location&&this.pendingIceCandidates.length>0&&this.sendIceCandidates());const n=e.candidate.toJSON().candidate;n&&(this.pendingIceCandidates.push(n),this.location&&null==this.iceCandidateSendTimer&&(this.iceCandidateSendTimer=ys().setTimeout(this.boundSendIceCandidates,30)))}sendIceCandidates(){return Ql(this,void 0,void 0,function*(){var e;if(null!=this.iceCandidateSendTimer&&(ys().clearTimeout(this.iceCandidateSendTimer),this.iceCandidateSendTimer=null),this._iceSending)return;if(this.location&&this.pendingIceCandidates.length>0){this._iceSending=!0;const n=this.pendingIceCandidates.splice(0);for(const t of n)null===(e=this.logger)||void 0===e||e.debug(`sending ice candidate: ${t}`);try{const t=n.map(e=>`a=${e}`).join("\\r\\n");yield cs(this.api,this.location,"PATCH",{noUrlModify:!0,trickleIceSdpFrag:t,response:"ignore"}),this._iceRetry=0}catch(t){this.pendingIceCandidates.unshift(...n),this._iceRetry=(this._iceRetry||0)+1,this._iceRetry<=5&&(this.iceCandidateSendTimer=ys().setTimeout(this.boundSendIceCandidates,300*this._iceRetry))}finally{this._iceSending=!1}this.location&&this.pendingIceCandidates.length>0&&null==this.iceCandidateSendTimer&&(this.iceCandidateSendTimer=ys().setTimeout(this.boundSendIceCandidates,30))}else!this.location&&"complete"!=this.peer.iceGatheringState&&null==this.iceCandidateSendTimer&&(this.iceCandidateSendTimer=ys().setTimeout(this.boundSendIceCandidates,150))})}',
            ),
        ),
    ),
    (
        "stream_input_bridge",
        (
            (
                "setControlStream(e){this.raiseAllKeys(),this.controlStream=e}",
                "setControlStream(e){this.raiseAllKeys(),this.controlStream=e,window.__LP_STREAM_BRIDGE__={input:this,Ko,Mo,Co,Lo,Oo}}",
            ),
        ),
    ),
    (
        "gamepad_auto_type",
        (
            (
                'sendControllerAdd(e,t,n){this.controlStream?this.controlStream.send(new Mo.ControllerConnect({controllerNumber:e,ty:Co.Unknown,capabilities:n,supportedButtons:t})):d("Wait for the stream to start before adding a controller","error")}',
                'sendControllerAdd(e,t,n){if(!this.controlStream)return void d("Wait for the stream to start before adding a controller","error");let r=Co.Unknown,o=n;try{const i=this.gamepads&&this.gamepads[e],s=i&&navigator.getGamepads?navigator.getGamepads()[i.gamepadIndex]:null,a=(s&&s.id?s.id:"").toLowerCase();a.includes("054c")||a.includes("dualsense")||a.includes("dualshock")||a.includes("wireless controller")||a.includes("playstation")?(r=Co.PlayStation,o=Object.assign({},n,{analogTriggers:!0,touchpad:!0,gyro:!0,accel:!0})):a.includes("057e")||a.includes("pro controller")||a.includes("joy-con")||a.includes("nintendo")?(r=Co.Nintendo,o=Object.assign({},n,{gyro:!0,accel:!0})):(a.includes("045e")||a.includes("xbox")||a.includes("xinput"))&&(r=Co.Xbox,o=Object.assign({},n,{analogTriggers:!0}))}catch(e){}this.controlStream.send(new Mo.ControllerConnect({controllerNumber:e,ty:r,capabilities:o,supportedButtons:t}))}',
            ),
        ),
    ),
)

_PATCHED_JS_CACHE: collections.OrderedDict[str, tuple[bytes, str]] = collections.OrderedDict()
_PATCHED_JS_CACHE_MAX = 12


def _patch_moonlight_canvas_js_checked(js_txt: str, asset_name: str = "") -> tuple[str, list[str]]:
    """Apply and verify WSS black-screen + Trickle ICE patches on moonlight-web stream.js / 478.js."""
    missing: list[str] = []
    groups = list(_MOONLIGHT_JS_PATCH_GROUPS)
    if asset_name.endswith("stream.js") or "sendIceCandidates()" in js_txt:
        groups.extend(_MOONLIGHT_STREAM_ICE_PATCH_GROUPS)
    for group_name, variants in groups:
        matched = False
        for old, new in variants:
            cnt = js_txt.count(old)
            if cnt > 0:
                js_txt = js_txt.replace(old, new)
                matched = True
            elif new in js_txt:
                matched = True
        if not matched:
            missing.append(group_name)
    if missing and asset_name:
        print(f"[hub] WARNING: JS patch miss on {asset_name}: {', '.join(missing)}")
    return js_txt, missing


def _patch_moonlight_canvas_js(js_txt: str) -> str:
    return _patch_moonlight_canvas_js_checked(js_txt)[0]


def _get_or_patch_moonlight_js_bytes(raw_body: bytes, asset_name: str = "") -> tuple[bytes, str]:
    """Content-addressed bounded memory cache for patched stream.js / 478.js + weak-safe strong ETag."""
    raw_sha = hashlib.sha256(raw_body).hexdigest()
    cached = _PATCHED_JS_CACHE.get(raw_sha)
    if cached is not None:
        _PATCHED_JS_CACHE.move_to_end(raw_sha)
        return cached
    patched_txt, _ = _patch_moonlight_canvas_js_checked(raw_body.decode("utf-8"), asset_name=asset_name)
    patched_bytes = patched_txt.encode("utf-8")
    out_sha = hashlib.sha256(patched_bytes).hexdigest()[:16]
    etag = f'"lp17-{out_sha}"'
    if len(patched_bytes) <= 2_500_000:
        _PATCHED_JS_CACHE[raw_sha] = (patched_bytes, etag)
        while len(_PATCHED_JS_CACHE) > _PATCHED_JS_CACHE_MAX:
            _PATCHED_JS_CACHE.popitem(last=False)
    return patched_bytes, etag


async def handle_peer_overlay_asset(request: web.Request) -> web.Response:
    """Serve peer-cached modular plugin JS assets strictly for the logged-in user's legacy/older-schema nodes."""
    u = current_user(request)
    if not u:
        return web.Response(status=401, text="// auth required")
    fname = request.match_info.get("fname", "")
    if not _SAFE_PLUGIN_FILE_RE.match(fname):
        return web.Response(status=404, text="// unknown overlay module")
    cached = _load_owner_overlay_cache(request.app, u["username"])
    if not cached:
        return web.Response(status=404, text="// no peer overlay bundle cached for account yet")
    txt = (cached.get("files") or {}).get(fname)
    if not isinstance(txt, str):
        return web.Response(status=404, text="// module missing")
    return web.Response(
        text=txt,
        content_type="application/javascript",
        headers={"Cache-Control": "private, no-cache"},
    )


async def handle_health(request: web.Request) -> web.Response:
    store: HubStore = request.app["store"]
    tunnels: dict[str, TunnelSession] = request.app["tunnels"]
    return web.json_response(
        {
            "ok": True,
            "service": "luminoxe-hub",
            "mode": "multi-user-wss",
            "initialized": store.has_admin(),
            "online_nodes": len(tunnels),
        }
    )


async def handle_setup_get(request: web.Request) -> web.Response:
    store: HubStore = request.app["store"]
    if store.has_admin():
        return web.HTTPFound("/")
    lang = request_lang(request)
    return _html_resp(request, render_setup(PORTAL_TITLE, lang=lang), lang)


async def handle_setup_post(request: web.Request) -> web.Response:
    lang = request_lang(request)
    store: HubStore = request.app["store"]
    if store.has_admin():
        return web.Response(status=403, text=tr(lang, "err_setup_already"))

    form = await request.post()
    uname = str(form.get("username", "")).strip()
    pw = str(form.get("password", ""))
    pw2 = str(form.get("password2", ""))

    if pw != pw2:
        return _html_resp(request, render_setup(PORTAL_TITLE, error=tr(lang, "err_pw_mismatch"), lang=lang), lang, status=400)

    user, plain_token, err = await store.setup_initial_admin(uname, pw, ip=client_ip(request), lang=lang)
    if err or not user:
        return _html_resp(
            request,
            render_setup(PORTAL_TITLE, error=err.get("message", "Setup failed"), lang=lang),
            lang,
            status=int(err.get("status", 400)),
        )

    resp = _html_resp(
        request,
        render_token_once(PORTAL_TITLE, user["username"], plain_token, is_admin=True, lang=lang),
        lang,
    )
    _set_session_cookie(request, resp, user["username"])
    return resp


def _issue_captcha(request: web.Request, lang: str) -> dict[str, str]:
    store: CaptchaStore = request.app["captcha"]
    mode = detect_captcha_mode(client_ip(request), request.headers, lang)
    return store.create(mode)


async def handle_captcha_new(request: web.Request) -> web.Response:
    lang = request_lang(request)
    cap = _issue_captcha(request, lang)
    return web.json_response(cap, headers={"Cache-Control": "no-store"})


async def handle_login_get(request: web.Request) -> web.Response:
    store: HubStore = request.app["store"]
    if not store.has_admin():
        return web.HTTPFound("/setup")
    if current_user(request):
        return web.HTTPFound("/")
    nxt = request.query.get("next", "/")
    if not nxt.startswith("/") or nxt.startswith("//"):
        nxt = "/"
    lang = request_lang(request)
    cap = _issue_captcha(request, lang)
    return _html_resp(request, render_login(PORTAL_TITLE, next_url=nxt, lang=lang, captcha=cap), lang)


async def handle_login_post(request: web.Request) -> web.Response:
    store: HubStore = request.app["store"]
    if not store.has_admin():
        return web.HTTPFound("/setup")
    lang = request_lang(request)
    form = await request.post()
    uname = str(form.get("username", "")).strip()
    pw = str(form.get("password", ""))
    nxt = str(form.get("next", "/"))
    if not nxt.startswith("/") or nxt.startswith("//"):
        nxt = "/"

    cap_store: CaptchaStore = request.app["captcha"]
    if not cap_store.verify(str(form.get("captcha_id", "")), str(form.get("captcha_answer", ""))):
        return _html_resp(
            request,
            render_login(PORTAL_TITLE, error=tr(lang, "err_captcha"), next_url=nxt, lang=lang, captcha=_issue_captcha(request, lang)),
            lang,
            status=400,
        )

    u = await store.authenticate_user_async(uname, pw)
    if u:
        await store.record_user_activity(u["username"], ip=client_ip(request))
        resp = web.HTTPFound(nxt)
        _set_session_cookie(request, resp, u["username"])
        return resp
    return _html_resp(
        request,
        render_login(PORTAL_TITLE, error=tr(lang, "err_login_failed"), next_url=nxt, lang=lang, captcha=_issue_captcha(request, lang)),
        lang,
        status=401,
    )


async def handle_logout(_: web.Request) -> web.Response:
    resp = web.HTTPFound("/lp-auth/login")
    resp.del_cookie(COOKIE_NAME, path="/")
    return resp


async def handle_register_get(request: web.Request) -> web.Response:
    store: HubStore = request.app["store"]
    if not store.has_admin():
        return web.HTTPFound("/setup")
    lang = request_lang(request)
    code = request.query.get("code", "")
    cap = _issue_captcha(request, lang)
    return _html_resp(request, render_register(PORTAL_TITLE, prefill_code=code, lang=lang, captcha=cap), lang)


async def handle_register_post(request: web.Request) -> web.Response:
    store: HubStore = request.app["store"]
    if not store.has_admin():
        return web.HTTPFound("/setup")
    lang = request_lang(request)
    form = await request.post()
    code = str(form.get("invite_code", "")).strip()
    uname = str(form.get("username", "")).strip()
    pw = str(form.get("password", ""))
    pw2 = str(form.get("password2", ""))

    cap_store: CaptchaStore = request.app["captcha"]
    if not cap_store.verify(str(form.get("captcha_id", "")), str(form.get("captcha_answer", ""))):
        return _html_resp(
            request,
            render_register(PORTAL_TITLE, error=tr(lang, "err_captcha"), prefill_code=code, lang=lang, captcha=_issue_captcha(request, lang)),
            lang,
            status=400,
        )

    if pw != pw2:
        return _html_resp(
            request,
            render_register(PORTAL_TITLE, error=tr(lang, "err_pw_mismatch"), prefill_code=code, lang=lang, captcha=_issue_captcha(request, lang)),
            lang,
            status=400,
        )

    user, plain_token, err = await store.register_with_invite(code, uname, pw, ip=client_ip(request), lang=lang)
    if err or not user:
        return _html_resp(
            request,
            render_register(PORTAL_TITLE, error=err.get("message", "Register failed"), prefill_code=code, lang=lang, captcha=_issue_captcha(request, lang)),
            lang,
            status=int(err.get("status", 400)),
        )

    resp = _html_resp(request, render_token_once(PORTAL_TITLE, user["username"], plain_token, lang=lang), lang)
    _set_session_cookie(request, resp, user["username"])
    return resp


# -------------------- User Portal & Self-Service API --------------------
def _check_same_network(host_pub_ip: str, host_lan_ip: str, viewer_ip: str) -> tuple[bool, bool]:
    """Compare controlling device IP against controlled PC's public IP and /24 private LAN IP segment."""
    hp = (host_pub_ip or "").strip()
    hl = (host_lan_ip or "").strip()
    vp = (viewer_ip or "").strip()
    same_pub = bool(hp and vp and hp == vp)
    same_sub = False
    if hl and vp:
        try:
            a = ipaddress.IPv4Address(hl)
            b = ipaddress.IPv4Address(vp)
            if a.is_private and b.is_private and not a.is_loopback and not b.is_loopback:
                same_sub = str(a).rsplit(".", 1)[0] == str(b).rsplit(".", 1)[0]
        except Exception:
            pass
    return same_pub, same_sub


async def handle_portal(request: web.Request) -> web.Response:
    store: HubStore = request.app["store"]
    if not store.has_admin():
        return web.HTTPFound("/setup")
    u = current_user(request)
    if not u:
        return web.HTTPFound("/lp-auth/login")

    lang = request_lang(request)
    tunnels: dict[str, TunnelSession] = request.app["tunnels"]
    viewer_ip = client_ip(request)

    # Strict isolation: ONLY return nodes owned by this logged-in user!
    nodes_out = []
    for n in store.nodes_for_user(u["username"]):
        item = dict(n)
        t = tunnels.get(n["node_id"])
        online = bool(t and not t.closed and t.owner == u["username"])
        item["online"] = online
        item["client_version"] = (t.client_version if (online and t) else "")
        item["overlay_rev"] = (t.overlay_rev if (online and t) else 0)
        item["bridge_port"] = ((t.web_port + 1) if (online and t and t.web_port) else 0)
        if online and t and t.lan_ip and t.web_port:
            same_pub, same_sub = _check_same_network(t.ip, t.lan_ip, viewer_ip)
            item["lan_ip"] = t.lan_ip
            item["lan_url"] = f"http://{t.lan_ip}:{t.web_port}/n/{n['node_id']}/"
            item["same_lan_hint"] = bool(same_pub or same_sub)
        else:
            item["lan_ip"] = ""
            item["lan_url"] = ""
            item["same_lan_hint"] = False
        nodes_out.append(item)

    nodes_out.sort(key=lambda x: (not x["online"], x.get("display_name", "")))
    return _html_resp(
        request,
        render_portal(PORTAL_TITLE, u, nodes_out, lang=lang, self_node_id=_verified_self_node(request)),
        lang,
    )


async def handle_reset_my_token(request: web.Request) -> web.Response:
    u = current_user(request)
    if not u:
        return web.json_response({"error": "unauthorized"}, status=401)
    store: HubStore = request.app["store"]
    new_tok = await store.reset_join_token(u["username"])
    await _kick_user_tunnels(request.app, u["username"], "token_reset")
    return web.json_response({"join_token": new_tok})


async def handle_delete_node(request: web.Request) -> web.Response:
    u = current_user(request)
    if not u:
        return web.json_response({"error": "unauthorized"}, status=401)
    nid = request.match_info["node_id"]
    store: HubStore = request.app["store"]
    node = store.get_node(nid)
    if not node:
        return web.json_response({"error": "not_found"}, status=404)
    if node.get("owner") != u["username"]:
        return web.json_response({"error": "forbidden"}, status=403)

    tunnels: dict[str, TunnelSession] = request.app["tunnels"]
    old = tunnels.pop(nid, None)
    if old:
        old.fail_all_pending("node_deleted")
        await old.ws.close()
    ok = await store.delete_node_for_user(nid, u["username"])
    return web.json_response({"deleted": ok, "node_id": nid})


# -------------------- Admin Panel & Admin APIs --------------------
def _require_admin(request: web.Request) -> dict[str, Any] | None:
    u = current_user(request)
    if not u or u.get("role") != "admin":
        return None
    return u


async def handle_admin_page(request: web.Request) -> web.Response:
    store: HubStore = request.app["store"]
    if not store.has_admin():
        return web.HTTPFound("/setup")
    lang = request_lang(request)
    admin = _require_admin(request)
    if not admin:
        return web.HTTPFound("/lp-auth/login?next=/admin") if not current_user(request) else web.Response(status=403, text=tr(lang, "err_admin_only"))

    tunnels: dict[str, TunnelSession] = request.app["tunnels"]
    all_nodes = store.all_nodes()

    users_stats = []
    for u in store.all_users():
        uname = u["username"]
        user_nodes = [n for n in all_nodes if n.get("owner") == uname]
        active_tunnels = [t for t in tunnels.values() if t.owner == uname and not t.closed]
        live_secs = sum(t.live_seconds() for t in active_tunnels)
        live_bytes = sum(t.bytes_transferred for t in active_tunnels)
        latest_ip = active_tunnels[-1].ip if active_tunnels else u.get("last_ip", "")
        users_stats.append(
            {
                "username": uname,
                "role": u.get("role", "user"),
                "invite_preview": u.get("invite_preview", ""),
                "invite_note": u.get("invite_note", ""),
                "disabled": u.get("disabled", False),
                "online_devices": len(active_tunnels),
                "total_devices": len(user_nodes),
                "last_ip": latest_ip,
                "effective_online_secs": int(u.get("total_online_secs", 0)) + live_secs,
                "effective_bytes": int(u.get("total_bytes", 0)) + live_bytes,
            }
        )

    users_stats.sort(key=lambda x: (x["role"] != "admin", x["username"]))
    visible_invites, total_active = store.active_invites(limit=10)
    return _html_resp(
        request,
        render_admin(
            PORTAL_TITLE,
            admin["username"],
            users_stats,
            visible_invites,
            lang=lang,
            total_active_invites=total_active,
        ),
        lang,
    )


async def handle_admin_create_invite(request: web.Request) -> web.Response:
    admin = _require_admin(request)
    if not admin:
        return web.json_response({"error": "forbidden"}, status=403)
    try:
        body = await request.json()
    except Exception:
        body = {}
    store: HubStore = request.app["store"]
    inv = await store.create_invite(admin["username"], str(body.get("note", "")))
    return web.json_response(inv)


async def handle_admin_revoke_invite(request: web.Request) -> web.Response:
    if not _require_admin(request):
        return web.json_response({"error": "forbidden"}, status=403)
    code = request.match_info["code"]
    store: HubStore = request.app["store"]
    ok = await store.revoke_invite(code)
    return web.json_response({"revoked": ok}, status=200 if ok else 404)


async def handle_admin_user_action(request: web.Request) -> web.Response:
    if not _require_admin(request):
        return web.json_response({"error": "forbidden"}, status=403)
    uname = request.match_info["username"]
    act = request.match_info["action"]
    store: HubStore = request.app["store"]
    if act == "disable":
        ok = await store.set_user_disabled(uname, True)
        if ok:
            await _kick_user_tunnels(request.app, uname, "user_disabled")
        return web.json_response({"ok": ok}, status=200 if ok else 400)
    if act == "enable":
        ok = await store.set_user_disabled(uname, False)
        return web.json_response({"ok": ok}, status=200 if ok else 400)
    if act == "delete":
        await _kick_user_tunnels(request.app, uname, "user_deleted")
        removed = await store.delete_user(uname)
        return web.json_response({"deleted": True, "removed_nodes": removed})
    return web.json_response({"error": "unknown_action"}, status=400)


# -------------------- Client Register & Tunnel Endpoints --------------------
async def handle_register_node(request: web.Request) -> web.Response:
    u = _user_from_bearer(request)
    if not u:
        return web.json_response({"error": "invalid_join_token"}, status=401)
    lang = request_lang(request)
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "invalid_json"}, status=400)

    client_id = str(body.get("client_id", "")).strip()
    display_name = str(body.get("display_name", "")).strip()[:48]
    preferred_id = str(body.get("preferred_id", "")).strip()
    sync_pw = str(body.get("sync_password") or "")
    if not client_id:
        return web.json_response({"error": "client_id_required"}, status=400)

    store: HubStore = request.app["store"]
    pw_synced = False
    pw_in_sync = False
    if sync_pw:
        try:
            pw_synced, pw_in_sync = await store.sync_user_password(u["username"], sync_pw)
        except ValueError:
            return web.json_response(
                {"error": "invalid_password_policy", "message": tr(lang, "err_pw_short")},
                status=400,
            )

    node = await store.register_node(u["username"], client_id, display_name, preferred_id, ip=client_ip(request))
    return web.json_response(
        {
            "owner": u["username"],
            "node_id": node["node_id"],
            "display_name": node["display_name"],
            "url_prefix": node["url_prefix"],
            "tunnel_path": "/lp-tunnel",
            "password_synced": pw_synced,
            "password_in_sync": pw_in_sync,
            **_turn_payload(request),
        }
    )


async def handle_sync_password(request: web.Request) -> web.Response:
    u = _user_from_bearer(request)
    if not u:
        return web.json_response({"error": "invalid_join_token"}, status=401)
    lang = request_lang(request)
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "invalid_json"}, status=400)
    sync_pw = str(body.get("sync_password") or "")
    if not sync_pw:
        return web.json_response({"error": "password_required"}, status=400)
    store: HubStore = request.app["store"]
    try:
        pw_synced, pw_in_sync = await store.sync_user_password(u["username"], sync_pw)
    except ValueError:
        return web.json_response(
            {"error": "invalid_password_policy", "message": tr(lang, "err_pw_short")},
            status=400,
        )
    return web.json_response(
        {
            "owner": u["username"],
            "password_synced": pw_synced,
            "password_in_sync": pw_in_sync,
        }
    )


def _enable_tcp_nodelay(request: web.Request) -> None:
    try:
        transport = request.transport
        sock = transport.get_extra_info("socket") if transport else None
        if sock is not None:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    except Exception:
        pass


async def handle_tunnel_ws(request: web.Request) -> web.WebSocketResponse:
    u = _user_from_bearer(request)
    if not u:
        return web.Response(status=401, text="invalid_join_token")

    _enable_tcp_nodelay(request)
    # compress=False is CRITICAL: prevents Python zlib from re-compressing already compressed H.264/H.265 video frames!
    ws = web.WebSocketResponse(max_msg_size=0, heartbeat=20, compress=False)
    await ws.prepare(request)

    try:
        first = await asyncio.wait_for(ws.receive(), timeout=10)
    except asyncio.TimeoutError:
        await ws.close()
        return ws

    if first.type != WSMsgType.TEXT:
        await ws.close()
        return ws

    try:
        hello = json.loads(first.data)
        assert hello.get("type") == "hello"
        client_id = str(hello.get("client_id", "")).strip()
        assert client_id
    except Exception:
        await ws.close()
        return ws

    display_name = str(hello.get("display_name", "")).strip()[:48]
    preferred_id = str(hello.get("preferred_id", "")).strip()
    ip = client_ip(request)

    store: HubStore = request.app["store"]
    node = await store.register_node(u["username"], client_id, display_name, preferred_id, ip=ip)
    nid = node["node_id"]

    tunnels: dict[str, TunnelSession] = request.app["tunnels"]
    prev = tunnels.get(nid)
    if prev:
        prev.fail_all_pending("replaced_by_new_connection")
        try:
            await prev.ws.close()
        except Exception:
            pass

    session = TunnelSession(nid, u["username"], ip, ws)
    raw_lan_ip = str(hello.get("lan_ip", "")).strip()
    if raw_lan_ip:
        try:
            lan_addr = ipaddress.IPv4Address(raw_lan_ip)
            if lan_addr.is_private and not lan_addr.is_loopback and not lan_addr.is_link_local and not lan_addr.is_unspecified:
                session.lan_ip = str(lan_addr)
        except Exception:
            pass
    try:
        wp = int(hello.get("web_port", 0) or 0)
        if 1 <= wp <= 65535:
            session.web_port = wp
    except Exception:
        pass
    session.client_version = str(hello.get("client_version", "")).strip()[:24]
    try:
        ov_rev = int(hello.get("overlay_rev", 0) or 0)
        if 0 <= ov_rev <= 1_000_000:
            session.overlay_rev = ov_rev
    except Exception:
        pass
    try:
        ps = int(hello.get("plugin_schema", 1) or 1)
        if 1 <= ps <= 100:
            session.plugin_schema = ps
    except Exception:
        pass
    tunnels[nid] = session

    await session.send_json(
        {
            "type": "welcome",
            "owner": u["username"],
            "node_id": nid,
            "display_name": node["display_name"],
            "url_prefix": node["url_prefix"],
            "self_guard_secret": session.self_guard_secret,
            **_turn_payload(request),
        }
    )

    if session.overlay_rev > 0:
        asyncio.create_task(_coordinate_owner_overlay_sync(request.app, u["username"], session))

    try:
        async for msg in ws:
            if msg.type == WSMsgType.TEXT:
                session.dispatch_text(msg.data)
            elif msg.type == WSMsgType.BINARY:
                session.dispatch_binary(msg.data)
            elif msg.type in (WSMsgType.ERROR, WSMsgType.CLOSE):
                break
    finally:
        session.fail_all_pending("tunnel_disconnected")
        if tunnels.get(nid) is session:
            del tunnels[nid]
        # Persist accumulated online time & transferred bytes for admin stats
        await store.record_user_activity(
            u["username"],
            ip=ip,
            add_secs=session.live_seconds(),
            add_bytes=session.bytes_transferred,
        )
    return ws


# -------------------- Node Proxy (Strictly Owner-Isolated) --------------------
async def handle_node_redirect(request: web.Request) -> web.Response:
    nid = request.match_info["node_id"]
    if not NODE_ID_RE.match(nid):
        return web.Response(status=404, text="Node not found")
    return web.HTTPMovedPermanently(f"/n/{nid}/")


async def handle_node_proxy(request: web.Request) -> web.StreamResponse:
    u = current_user(request)
    if not u:
        if request.headers.get("Upgrade", "").lower() == "websocket" or "/api/" in request.path:
            return web.json_response({"error": "portal_auth_required"}, status=401)
        return web.HTTPFound(f"/lp-auth/login?next={request.rel_url}")

    nid = request.match_info["node_id"]
    if not NODE_ID_RE.match(nid):
        return web.Response(status=404, text="Invalid node")

    lang = request_lang(request)
    store: HubStore = request.app["store"]
    node = store.get_node(nid)
    if not node:
        return web.Response(status=404, text=tr(lang, "err_node_not_found"))
    if node.get("owner") != u["username"]:
        return web.Response(status=403, text=tr(lang, "err_node_forbidden"))

    tunnels: dict[str, TunnelSession] = request.app["tunnels"]
    session = tunnels.get(nid)
    if not session or session.closed or session.owner != u["username"]:
        return web.Response(
            status=502,
            text=tr(lang, "err_node_offline"),
            content_type="text/plain",
        )

    self_node = _verified_self_node(request)
    if self_node and self_node == nid and _is_stream_endpoint(request.path):
        if request.headers.get("Upgrade", "").lower() == "websocket" or "/api/" in request.path:
            return web.json_response(
                {
                    "ok": False,
                    "error": "self_stream_forbidden",
                    "message": tr(lang, "self_block_desc"),
                },
                status=403,
            )
        return web.Response(
            status=403,
            text=_render_self_stream_blocked_html(lang, nid),
            content_type="text/html",
        )

    if request.headers.get("Upgrade", "").lower() == "websocket":
        return await _proxy_ws_over_tunnel(request, session)
    return await _proxy_http_over_tunnel(request, session)


async def handle_self_guard_bind(request: web.Request) -> web.Response:
    """Verify cryptographic self-identity proof from a local LumiNoxeClient and bind HttpOnly self-node cookie."""
    u = current_user(request)
    if not u:
        return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "invalid_json"}, status=400)
    if not isinstance(body, dict):
        return web.json_response({"ok": False, "error": "invalid_payload"}, status=400)
    nid = str(body.get("node_id") or "").strip()
    proof = str(body.get("self_proof") or "").strip().lower()
    try:
        bucket = int(body.get("bucket") or 0)
    except Exception:
        return web.json_response({"ok": False, "error": "invalid_bucket"}, status=400)
    if not nid or not NODE_ID_RE.match(nid) or not proof:
        return web.json_response({"ok": False, "error": "invalid_params"}, status=400)
    tunnels: dict[str, TunnelSession] = request.app["tunnels"]
    session = tunnels.get(nid)
    if not session or session.closed or session.owner != u["username"]:
        return web.json_response({"ok": False, "error": "node_not_online"}, status=404)
    now_bucket = int(time.time()) // 300
    if abs(now_bucket - bucket) > 1:
        return web.json_response({"ok": False, "error": "proof_expired"}, status=403)
    expected = hmac.new(
        session.self_guard_secret.encode("utf-8"),
        f"self:{nid}:{bucket}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(expected, proof):
        return web.json_response({"ok": False, "error": "invalid_self_proof"}, status=403)

    resp = web.json_response({"ok": True, "bound_node": nid})
    is_https = request.headers.get("X-Forwarded-Proto", request.scheme) == "https"
    exp = int(time.time()) + 12 * 3600
    resp.set_cookie(
        SELF_NODE_COOKIE,
        _sign_self_node(request.app["session_secret"], nid, exp),
        max_age=12 * 3600,
        httponly=True,
        samesite="Lax",
        secure=is_https,
        path="/",
    )
    return resp


async def handle_sunshine_redirect(request: web.Request) -> web.Response:
    nid = request.match_info["node_id"]
    if not NODE_ID_RE.match(nid):
        return web.Response(status=404, text="Node not found")
    return web.HTTPFound(f"/s/{nid}/config")


async def _resolve_owned_session(request: web.Request, nid: str) -> tuple[TunnelSession | None, web.Response | None]:
    u = current_user(request)
    if not u:
        if request.headers.get("Upgrade", "").lower() == "websocket" or request.path.startswith("/api/") or "/api/" in request.path:
            return None, web.json_response({"error": "portal_auth_required"}, status=401)
        return None, web.HTTPFound(f"/lp-auth/login?next={request.rel_url}")
    if not nid or not NODE_ID_RE.match(nid):
        return None, web.Response(status=404, text="Invalid node")
    lang = request_lang(request)
    store: HubStore = request.app["store"]
    node = store.get_node(nid)
    if not node:
        return None, web.Response(status=404, text=tr(lang, "err_node_not_found"))
    if node.get("owner") != u["username"]:
        return None, web.Response(status=403, text=tr(lang, "err_node_forbidden"))
    tunnels: dict[str, TunnelSession] = request.app["tunnels"]
    session = tunnels.get(nid)
    if not session or session.closed or session.owner != u["username"]:
        return None, web.Response(status=502, text=tr(lang, "err_node_offline"), content_type="text/plain")
    return session, None


GAMEPAD_MODE_TO_SUNSHINE = {
    "xbox": "x360",
    "x360": "x360",
    "xone": "x360",
    "ps4": "ds4",
    "ds4": "ds4",
    "ns": "x360",
    "switch": "x360",
}


async def _tunnel_request_bytes(
    session: TunnelSession,
    method: str,
    path: str,
    target: str,
    body: bytes = b"",
    headers: list[list[str]] | None = None,
    timeout: float = 15.0,
) -> tuple[int, bytes]:
    sid = uuid.uuid4().hex[:12]
    q: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()
    session.http_queues[sid] = q
    try:
        await session.send_json(
            {
                "type": "http_req",
                "sid": sid,
                "target": target,
                "method": method,
                "path": path,
                "headers": headers or [],
                "body_b64": base64.b64encode(body).decode("ascii") if body else "",
            }
        )
        kind, payload = await asyncio.wait_for(q.get(), timeout=timeout)
        if kind != "head":
            return 502, b""
        status = int(payload["status"])
        resp_headers = payload.get("headers", [])
        chunks: list[bytes] = []
        while True:
            ev, val = await asyncio.wait_for(q.get(), timeout=timeout)
            if ev == "chunk":
                chunks.append(val)
            elif ev in ("end", "err"):
                break
        raw = b"".join(chunks)
        for k, v in resp_headers:
            if k.lower() == "content-encoding" and "gzip" in v.lower():
                try:
                    raw = gzip.decompress(raw)
                except Exception:
                    pass
                break
        return status, raw
    finally:
        session.http_queues.pop(sid, None)


# -------------------- Per-Account Stream Concurrency Limiter --------------------
def _prune_expired_streams(app: web.Application, username: str) -> dict[str, dict[str, Any]]:
    all_map: dict[str, dict[str, dict[str, Any]]] = app["active_streams"]
    user_map = all_map.get(username)
    if not user_map:
        return {}
    now = time.monotonic()
    stale = [k for k, v in user_map.items() if v.get("expires_at") is not None and now > float(v["expires_at"])]
    for k in stale:
        user_map.pop(k, None)
    return user_map


async def _kick_stream_entry(entry: dict[str, Any]) -> None:
    if entry.get("kind") == "ws":
        sess = entry.get("session")
        old_sid = entry.get("sid")
        old_ws = entry.get("ws_client")
        if sess is not None and old_sid:
            q = sess.ws_queues.get(old_sid)
            if q:
                try:
                    q.put_nowait(None)
                except Exception:
                    pass
            try:
                await sess.send_json({"type": "ws_close", "sid": old_sid})
            except Exception:
                pass
        if old_ws is not None and not old_ws.closed:
            try:
                await old_ws.close(code=4009, message=b"kicked_by_new_stream")
            except Exception:
                pass


def _record_kicked_claim(app: web.Application, claim_id: str, reason: str = "relay_limit") -> None:
    if not claim_id:
        return
    kc: dict[str, tuple[float, str]] = app.setdefault("kicked_claims", {})
    now = time.monotonic()
    # Prune old tombstones (> 120s)
    for old_c in [k for k, (ts, _) in kc.items() if now - ts > 120.0]:
        kc.pop(old_c, None)
    kc[claim_id] = (now, reason)


async def _enforce_relay_limit(
    app: web.Application,
    username: str,
    *,
    keep_claim_id: str = "",
    keep_node_id: str = "",
) -> int:
    """Enforce MAX_STREAMS_PER_USER ONLY across cloud-bandwidth-consuming relay/ws streams.
    P2P (direct LAN/WAN WebRTC) streams consume zero cloud relay bandwidth and are NEVER evicted!
    """
    if MAX_STREAMS_PER_USER <= 0:
        return 0
    user_map = _prune_expired_streams(app, username)
    now = time.monotonic()
    # Group relay/ws entries by logical stream (node_id, claim_id or key).
    # Fail-closed guard: any "pending" WebRTC slot that has NOT confirmed "p2p" within
    # PENDING_TRANSPORT_GRACE_SECS (default 8s) is conservatively promoted to "relay"
    # so hidden-HUD / throttled / legacy clients can never bypass cloud relay accounting.
    groups: dict[tuple[str, str], list[tuple[str, dict[str, Any]]]] = {}
    for k, v in user_map.items():
        tr = str(v.get("transport") or ("ws" if v.get("kind") == "ws" else "pending"))
        if tr == "pending" and (now - float(v.get("started_at", now))) >= PENDING_TRANSPORT_GRACE_SECS:
            tr = "relay"
            v["transport"] = "relay"
        if tr not in ("relay", "ws"):
            continue
        gid = (str(v.get("node_id") or ""), str(v.get("claim_id") or k))
        groups.setdefault(gid, []).append((k, v))

    if len(groups) <= MAX_STREAMS_PER_USER:
        return 0

    def _group_sort_key(item: tuple[tuple[str, str], list[tuple[str, dict[str, Any]]]]) -> tuple[int, int, float]:
        (nid, cid), entries = item
        is_keep = 1 if ((keep_claim_id and cid == keep_claim_id) or (not keep_claim_id and keep_node_id and nid == keep_node_id)) else 0
        max_seq = max(int(e.get("seq", 0)) for _, e in entries)
        max_ts = max(float(e.get("started_at", 0.0)) for _, e in entries)
        return (is_keep, max_seq, max_ts)

    ordered = sorted(groups.items(), key=_group_sort_key)
    need_kick = len(ordered) - MAX_STREAMS_PER_USER
    kicked = 0
    for (old_nid, old_cid), entries in ordered[:need_kick]:
        for old_k, old_entry in entries:
            popped = user_map.pop(old_k, None)
            if popped is not None:
                await _kick_stream_entry(popped)
                kicked += 1
        if old_cid:
            _record_kicked_claim(app, old_cid, "relay_limit")
        # Also bump node_gen on the evicted node if it had no claim_id (legacy)
        meta_key = (username, old_nid)
        cur_m = app["stream_owner_meta"].get(meta_key)
        if cur_m and (not old_cid or cur_m.get("claim_id") == old_cid):
            app["stream_owner_meta"].pop(meta_key, None)
    return kicked


async def _acquire_stream_slot(
    app: web.Application,
    username: str,
    stream_key: str,
    kind: str,
    node_id: str,
    ttl_secs: float | None = None,
    ws_client: web.WebSocketResponse | None = None,
    session: TunnelSession | None = None,
    sid: str = "",
    claim_id: str = "",
    tab_id: str = "",
    device_id: str = "",
    v_ip: str = "",
    transport: str = "",
) -> tuple[int, int, str]:
    """Register a stream slot:
    - Per-node (username, node_id): newer explicit request ALWAYS preempts older stream on the SAME host (Sunshine limit).
    - Cross-node (same account, different hosts): P2P streams are unlimited; ONLY cloud-relay (TURN/WSS) streams
      are capped by MAX_STREAMS_PER_USER, with newer relay requests preempting older relay streams.
    """
    node_key = (username, node_id)
    gens: dict[tuple[str, str], int] = app["stream_gen"]
    latest_meta: dict[tuple[str, str], dict[str, Any]] = app["stream_owner_meta"]
    cur_meta = latest_meta.get(node_key)
    cur_gen = int(gens.get(node_key, 0))

    reusing_claim = bool(
        claim_id
        and cur_meta
        and cur_meta.get("claim_id") == claim_id
        and int(cur_meta.get("gen", 0)) == cur_gen
        and cur_gen > 0
    )
    if reusing_claim:
        new_gen = cur_gen
        eff_claim_id = claim_id
        seq = int(cur_meta.get("seq", 0)) if cur_meta else 0
    else:
        new_gen = cur_gen + 1
        gens[node_key] = new_gen
        seq = int(app.get("stream_seq", 0)) + 1
        app["stream_seq"] = seq
        eff_claim_id = claim_id
        latest_meta[node_key] = {
            "gen": new_gen,
            "seq": seq,
            "claim_id": eff_claim_id,
            "tab_id": tab_id,
            "device_id": device_id,
            "node_id": node_id,
            "ip": v_ip,
            "claimed_at": time.monotonic(),
        }

    eff_transport = transport or ("ws" if kind == "ws" else "pending")
    kicked = 0
    all_map: dict[str, dict[str, dict[str, Any]]] = app["active_streams"]
    user_map = _prune_expired_streams(app, username)

    # 1. Per-node preemption: kick any older/different stream targeting the SAME host (node_id)
    same_node_old = [
        k
        for k, v in user_map.items()
        if v.get("node_id") == node_id
        and (
            (eff_claim_id and v.get("claim_id") != eff_claim_id)
            or int(v.get("gen", 0)) < new_gen
        )
    ]
    for old_k in same_node_old:
        old_entry = user_map.pop(old_k, None)
        if old_entry is not None:
            if old_entry.get("claim_id"):
                _record_kicked_claim(app, str(old_entry["claim_id"]), "same_node")
            await _kick_stream_entry(old_entry)
            kicked += 1

    # Replace placeholder claim slot on the same claim_id so each logical stream holds 1 clean entry
    if reusing_claim and eff_claim_id:
        placeholder_key = f"claim:{node_id}:{eff_claim_id}"
        if placeholder_key != stream_key:
            user_map.pop(placeholder_key, None)

    all_map.setdefault(username, {})[stream_key] = {
        "kind": kind,
        "transport": eff_transport,
        "node_id": node_id,
        "gen": new_gen,
        "seq": seq,
        "claim_id": eff_claim_id,
        "tab_id": tab_id or (cur_meta.get("tab_id", "") if cur_meta else ""),
        "started_at": time.monotonic(),
        "expires_at": (time.monotonic() + ttl_secs) if ttl_secs is not None else None,
        "ws_client": ws_client,
        "session": session,
        "sid": sid,
    }

    # 2. Cross-node cloud-relay limit: ONLY enforce when this stream is confirmed cloud-relay (TURN/WSS)
    if eff_transport in ("relay", "ws"):
        kicked += await _enforce_relay_limit(
            app, username, keep_claim_id=eff_claim_id, keep_node_id=node_id
        )

    return kicked, new_gen, eff_claim_id


def _release_stream_slot(app: web.Application, username: str, stream_key: str) -> None:
    all_map: dict[str, dict[str, dict[str, Any]]] = app["active_streams"]
    user_map = all_map.get(username)
    if user_map:
        user_map.pop(stream_key, None)


async def handle_node_stream_claim(request: web.Request) -> web.Response:
    """Explicit button-click stream claim: atomically increments per-node generation and preempts older stream on this node."""
    u = current_user(request)
    if not u:
        return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
    nid = request.match_info["node_id"]
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    uname = u["username"]
    tab_id = str(body.get("tab_id") or "").strip()[:64]
    device_id = str(body.get("device_id") or "").strip()[:64]
    v_ip = client_ip(request)
    claim_id = uuid.uuid4().hex[:16]
    lease_key = f"claim:{nid}:{claim_id}"
    kicked, new_gen, eff_claim_id = await _acquire_stream_slot(
        request.app,
        uname,
        lease_key,
        "webrtc",
        nid,
        ttl_secs=45.0,
        claim_id=claim_id,
        tab_id=tab_id,
        device_id=device_id,
        v_ip=v_ip,
        transport="pending",
    )
    return web.json_response(
        {
            "ok": True,
            "gen": new_gen,
            "claim_id": eff_claim_id,
            "kicked": kicked,
        }
    )


async def handle_node_stream_lease(request: web.Request) -> web.Response:
    u = current_user(request)
    if not u:
        return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
    nid = request.match_info["node_id"]
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    uname = u["username"]
    client_gen = int(body.get("gen") or 0)
    claim_id = str(body.get("claim_id") or "").strip()[:64]
    tab_id = str(body.get("tab_id") or "").strip()[:64]
    device_id = str(body.get("device_id") or "").strip()[:64]
    raw_transport = str(body.get("transport") or "").strip().lower()
    transport = raw_transport if raw_transport in ("p2p", "relay", "ws") else ""
    v_ip = client_ip(request)

    node_key = (uname, nid)
    cur_gen = int(request.app["stream_gen"].get(node_key, 0))
    latest_meta: dict[tuple[str, str], dict[str, Any]] = request.app["stream_owner_meta"]
    cur_meta = latest_meta.get(node_key)

    # 0. Check if this specific claim was explicitly evicted (by same-node takeover or cross-node cloud relay limit)
    kicked_claims: dict[str, tuple[float, str]] = request.app.get("kicked_claims") or {}
    if claim_id and claim_id in kicked_claims:
        _, k_reason = kicked_claims[claim_id]
        return web.json_response({"ok": True, "kicked": True, "reason": k_reason, "gen": cur_gen})

    if cur_gen > 0:
        # 1. Per-node check: an older generation on THIS node can NEVER hijack cur_gen — ALWAYS kicked!
        if client_gen > 0 and client_gen < cur_gen:
            return web.json_response({"ok": True, "kicked": True, "reason": "same_node", "gen": cur_gen})
        # 2. Verify ownership of THIS node's current generation
        if cur_meta and int(cur_meta.get("gen", 0)) == cur_gen:
            owner_claim = str(cur_meta.get("claim_id") or "")
            owner_tab = str(cur_meta.get("tab_id") or "")
            if claim_id and owner_claim and claim_id != owner_claim:
                return web.json_response({"ok": True, "kicked": True, "reason": "same_node", "gen": cur_gen})
            if owner_tab and tab_id and tab_id != owner_tab:
                return web.json_response({"ok": True, "kicked": True, "reason": "same_node", "gen": cur_gen})
            if owner_claim and not claim_id and (not owner_tab or tab_id != owner_tab):
                return web.json_response({"ok": True, "kicked": True, "reason": "same_node", "gen": cur_gen})
            if not owner_tab and tab_id and (client_gen == 0 or client_gen == cur_gen):
                cur_meta["tab_id"] = tab_id
                if device_id:
                    cur_meta["device_id"] = device_id
                cur_meta["ip"] = v_ip
        elif tab_id and (client_gen == 0 or client_gen == cur_gen):
            cur_meta = {
                "gen": cur_gen,
                "seq": int(request.app.get("stream_seq", 0)),
                "claim_id": claim_id,
                "tab_id": tab_id,
                "device_id": device_id,
                "node_id": nid,
                "ip": v_ip,
            }
            latest_meta[node_key] = cur_meta

    user_map = _prune_expired_streams(request.app, uname)
    renewed = 0
    now = time.monotonic()
    for info in user_map.values():
        if info.get("kind") == "webrtc" and info.get("node_id") == nid:
            if claim_id and info.get("claim_id") and info.get("claim_id") != claim_id:
                continue
            info["expires_at"] = now + 30.0
            if transport:
                info["transport"] = transport
            renewed += 1

    # 3. Always evaluate account-wide cloud-relay limit when this stream reports relay/ws
    #    OR when any pending slot has aged past PENDING_TRANSPORT_GRACE_SECS.
    #    (Newest relay wins & kicks older relay; confirmed P2P streams are NEVER touched!)
    has_aged_pending = any(
        str(info.get("transport") or "pending") == "pending"
        and (now - float(info.get("started_at", now))) >= PENDING_TRANSPORT_GRACE_SECS
        for info in user_map.values()
    )
    if transport in ("relay", "ws") or has_aged_pending:
        await _enforce_relay_limit(
            request.app, uname, keep_claim_id=claim_id if transport in ("relay", "ws") else "", keep_node_id=nid if transport in ("relay", "ws") else ""
        )
        # Re-check whether THIS stream itself was just evicted after aging out as unverified pending
        if claim_id and claim_id in (request.app.get("kicked_claims") or {}):
            _, k_reason = request.app["kicked_claims"][claim_id]
            return web.json_response({"ok": True, "kicked": True, "reason": k_reason, "gen": cur_gen})

    return web.json_response(
        {
            "ok": True,
            "kicked": False,
            "renewed": renewed,
            "gen": cur_gen,
            "transport": transport or "pending",
            "claim_id": str((cur_meta or {}).get("claim_id") or claim_id),
        }
    )


async def handle_node_stream_release(request: web.Request) -> web.Response:
    u = current_user(request)
    if not u:
        return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
    nid = request.match_info["node_id"]
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    claim_id = str(body.get("claim_id") or "").strip()[:64]
    tab_id = str(body.get("tab_id") or "").strip()[:64]
    user_map = _prune_expired_streams(request.app, u["username"])
    to_del = []
    for k, v in user_map.items():
        if v.get("kind") != "webrtc" or v.get("node_id") != nid:
            continue
        # Only release slots belonging to THIS claim_id / tab_id so a kicked old tab closing
        # NEVER accidentally wipes the newly active winning stream!
        if claim_id and v.get("claim_id") and v.get("claim_id") != claim_id:
            continue
        if not claim_id and tab_id and v.get("tab_id") and v.get("tab_id") != tab_id:
            continue
        to_del.append(k)
    for k in to_del:
        user_map.pop(k, None)
    return web.json_response({"ok": True, "released": len(to_del)})


async def handle_node_lan_info(request: web.Request) -> web.Response:
    nid = request.match_info["node_id"]
    session, err_resp = await _resolve_owned_session(request, nid)
    if err_resp or not session:
        if err_resp and err_resp.status == 302:
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        return web.json_response({"ok": False, "error": "node_offline"}, status=503)
    lan_url = f"http://{session.lan_ip}:{session.web_port}/n/{nid}/" if (session.lan_ip and session.web_port) else ""
    same_pub, same_sub = _check_same_network(session.ip, session.lan_ip, client_ip(request))
    return web.json_response(
        {
            "ok": True,
            "node_id": nid,
            "lan_ip": session.lan_ip,
            "web_port": session.web_port,
            "lan_url": lan_url,
            "same_public_ip": same_pub,
            "same_lan_subnet": same_sub,
            "host_nat": session.nat_type or "unknown",
            "host_ipv6": bool(session.has_ipv6),
        }
    )


async def handle_node_game_mode_post(request: web.Request) -> web.Response:
    """Toggle Game Mode (Win32 IME suppression) on the controlled host via its WSS tunnel."""
    nid = request.match_info["node_id"]
    session, err_resp = await _resolve_owned_session(request, nid)
    if err_resp or not session:
        if err_resp and err_resp.status == 302:
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        return web.json_response({"ok": False, "error": "node_offline"}, status=503)
    try:
        req_data = await request.json()
    except Exception:
        req_data = {}
    if not isinstance(req_data, dict):
        return web.json_response({"ok": False, "error": "invalid_payload"}, status=400)
    enabled = bool(req_data.get("enabled", False))
    neutralize_mouse = bool(req_data.get("neutralize_mouse", True))
    try:
        ttl_sec = max(5.0, min(60.0, float(req_data.get("ttl_sec", 30.0) or 30.0)))
    except Exception:
        ttl_sec = 30.0
    try:
        await session.send_json(
            {"type": "game_mode", "enabled": enabled, "ttl_sec": ttl_sec, "neutralize_mouse": neutralize_mouse}
        )
    except Exception:
        return web.json_response({"ok": False, "error": "tunnel_send_failed"}, status=502)
    return web.json_response({"ok": True, "enabled": enabled, "ttl_sec": ttl_sec, "neutralize_mouse": neutralize_mouse})


async def handle_node_gamepad_get(request: web.Request) -> web.Response:
    nid = request.match_info["node_id"]
    session, err_resp = await _resolve_owned_session(request, nid)
    if err_resp or not session:
        if err_resp and err_resp.status == 302:
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        return web.json_response({"ok": False, "error": "node_offline"}, status=503)
    try:
        status, raw = await _tunnel_request_bytes(session, "GET", "/api/gamepad/config", target="sunshine_auth")
    except asyncio.TimeoutError:
        return web.json_response({"ok": False, "error": "timeout"}, status=504)
    if status == 404:
        return web.json_response({"ok": False, "error": "client_upgrade_required"}, status=501)
    if status == 401:
        return web.json_response({"ok": False, "error": "sunshine_auth_failed"}, status=502)
    if status != 200:
        return web.json_response({"ok": False, "error": f"sunshine_http_{status}"}, status=502)
    try:
        data = json.loads(raw.decode("utf-8", errors="ignore"))
    except Exception:
        return web.json_response({"ok": False, "error": "invalid_sunshine_response"}, status=502)
    cur = str(data.get("gamepad", "auto")).lower()
    return web.json_response({"ok": True, "gamepad": cur, "supported": ["xbox", "ps4", "ns"]})


async def handle_node_gamepad_post(request: web.Request) -> web.Response:
    nid = request.match_info["node_id"]
    session, err_resp = await _resolve_owned_session(request, nid)
    if err_resp or not session:
        if err_resp and err_resp.status == 302:
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        return web.json_response({"ok": False, "error": "node_offline"}, status=503)
    try:
        req_data = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "invalid_json"}, status=400)
    gp = str(req_data.get("gamepad", "")).strip().lower()
    sun_gp = GAMEPAD_MODE_TO_SUNSHINE.get(gp)
    if not sun_gp:
        return web.json_response({"ok": False, "error": "invalid_gamepad_type"}, status=400)
    payload = json.dumps({"gamepad": sun_gp}).encode("utf-8")
    try:
        status, raw = await _tunnel_request_bytes(session, "POST", "/api/gamepad/config", target="sunshine_auth", body=payload)
    except asyncio.TimeoutError:
        return web.json_response({"ok": False, "error": "timeout"}, status=504)
    if status == 404:
        return web.json_response({"ok": False, "error": "client_upgrade_required"}, status=501)
    if status == 401:
        return web.json_response({"ok": False, "error": "sunshine_auth_failed"}, status=502)
    if status != 200:
        return web.json_response({"ok": False, "error": f"sunshine_http_{status}"}, status=502)
    try:
        data = json.loads(raw.decode("utf-8", errors="ignore"))
    except Exception:
        data = {}
    if str(data.get("status", "")).lower() != "true":
        return web.json_response({"ok": False, "error": "sunshine_rejected"}, status=502)
    return web.json_response({"ok": True, "gamepad": gp, "sunshine_gamepad": sun_gp})


def _parse_sunshine_bool(val: Any, default: bool = True) -> bool:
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


def _parse_sunshine_int(val: Any, default: int = 0) -> int:
    try:
        return int(float(val))
    except Exception:
        return default


async def _sunshine_get_json(session: TunnelSession, path: str, timeout: float = 5.0) -> tuple[int, dict[str, Any]]:
    try:
        status, raw = await _tunnel_request_bytes(session, "GET", path, target="sunshine_auth", timeout=timeout)
    except Exception:
        return 0, {}
    if status != 200:
        return status, {}
    try:
        obj = json.loads(raw.decode("utf-8", errors="ignore"))
        return status, obj if isinstance(obj, dict) else {}
    except Exception:
        return status, {}


_SUNSHINE_PREP_MODES = {"no_operation", "ensure_active", "ensure_primary", "ensure_only_display", "ensure_secondary"}
_SUNSHINE_RES_MODES = {"automatic", "no_operation", "manual"}
_SUNSHINE_HDR_PREP_MODES = {"automatic", "no_operation"}
_SUNSHINE_RC_MODES = {"vbr", "cbr"}
_SUNSHINE_MIC_BACKENDS = {"auto", "vb_cable", "usbip_experimental", "disabled"}
_SUNSHINE_GAMEPAD_MODES = {"auto", "x360", "ds4", "ds5", "xone", "switch"}


async def handle_node_sunshine_coupled_get(request: web.Request) -> web.Response:
    """Aggregate coupled Foundation Sunshine settings + live hardware/audio/mic/VDD/session status."""
    nid = request.match_info["node_id"]
    session, err_resp = await _resolve_owned_session(request, nid)
    if err_resp or not session:
        if err_resp and err_resp.status == 302:
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        return web.json_response({"ok": False, "error": "node_offline"}, status=503)

    (
        (st_cfg, cfg),
        (_, gp),
        (_, aud),
        (_, mic),
        (_, vdd),
        (_, sess),
        (_, sysinfo),
    ) = await asyncio.gather(
        _sunshine_get_json(session, "/api/config", timeout=6.0),
        _sunshine_get_json(session, "/api/gamepad/config", timeout=4.0),
        _sunshine_get_json(session, "/api/audio/devices", timeout=4.0),
        _sunshine_get_json(session, "/api/microphone/status", timeout=4.0),
        _sunshine_get_json(session, "/api/vdd/status", timeout=4.0),
        _sunshine_get_json(session, "/api/runtime/sessions", timeout=4.0),
        _sunshine_get_json(session, "/api/runtime/system", timeout=4.0),
    )
    if st_cfg in (403, 404):
        return web.json_response({"ok": False, "error": "client_upgrade_required"}, status=501)
    if st_cfg == 401:
        return web.json_response({"ok": False, "error": "sunshine_auth_failed"}, status=502)
    if st_cfg != 200 or not cfg:
        return web.json_response({"ok": False, "error": f"sunshine_http_{st_cfg or 'unreachable'}"}, status=502)

    render_devices = []
    for dev in (aud.get("render") or []):
        if isinstance(dev, dict) and dev.get("name"):
            render_devices.append(
                {
                    "id": str(dev.get("id") or ""),
                    "name": str(dev.get("name") or ""),
                    "default": bool(dev.get("default")),
                    "state": str(dev.get("state") or ""),
                    "virtual": dev.get("virtual"),
                }
            )

    active_sessions = []
    for s in (sess.get("sessions") or []):
        if isinstance(s, dict):
            active_sessions.append(
                {
                    "session_id": s.get("session_id"),
                    "app_name": str(s.get("app_name") or ""),
                    "codec": str(s.get("codec") or ""),
                    "bitrate": _parse_sunshine_int(s.get("bitrate"), 0),
                    "measured_bitrate_kbps": _parse_sunshine_int(s.get("measured_bitrate_kbps"), 0),
                    "fps": _parse_sunshine_int(s.get("fps"), 0),
                    "width": _parse_sunshine_int(s.get("width"), 0),
                    "height": _parse_sunshine_int(s.get("height"), 0),
                    "enable_hdr": bool(s.get("enable_hdr")),
                    "state": str(s.get("state") or ""),
                }
            )

    gpu_name = str(sysinfo.get("gpu_name") or "")
    if not gpu_name:
        adapters = cfg.get("adapters") or []
        if isinstance(adapters, list) and adapters and isinstance(adapters[0], dict):
            gpu_name = str(adapters[0].get("name") or "")

    return web.json_response(
        {
            "ok": True,
            "sunshine_version": str(cfg.get("version") or ""),
            "platform": str(cfg.get("platform") or ""),
            "gpu_name": gpu_name,
            "gpu_percent": sysinfo.get("gpu_percent"),
            "active_encoder": str(cfg.get("active_encoder") or cfg.get("encoder") or ""),
            "active_hevc_mode": _parse_sunshine_int(cfg.get("active_hevc_mode"), 0),
            "active_av1_mode": _parse_sunshine_int(cfg.get("active_av1_mode"), 0),
            "config": {
                "max_bitrate": _parse_sunshine_int(cfg.get("max_bitrate"), 0),
                "hevc_mode": _parse_sunshine_int(cfg.get("hevc_mode"), 0),
                "av1_mode": _parse_sunshine_int(cfg.get("av1_mode"), 0),
                "hdr_prep": str(cfg.get("hdr_prep") or "automatic"),
                "display_device_prep": str(cfg.get("display_device_prep") or "no_operation"),
                "resolution_change": str(cfg.get("resolution_change") or "automatic"),
                "refresh_rate_change": str(cfg.get("refresh_rate_change") or "automatic"),
                "nvenc_rate_control": str(cfg.get("nvenc_rate_control") or "vbr").lower(),
                "fec_percentage": _parse_sunshine_int(cfg.get("fec_percentage"), 20),
                "stream_audio": _parse_sunshine_bool(cfg.get("stream_audio"), True),
                "audio_sink": str(cfg.get("audio_sink") or ""),
                "stream_mic": _parse_sunshine_bool(cfg.get("stream_mic"), True),
                "microphone_redirect_backend": str(cfg.get("microphone_redirect_backend") or "auto"),
            },
            "gamepad": {
                "gamepad": str(gp.get("gamepad") or cfg.get("gamepad") or "auto").lower(),
                "motion_as_ds4": _parse_sunshine_bool(gp.get("motion_as_ds4"), True),
                "touchpad_as_ds4": _parse_sunshine_bool(gp.get("touchpad_as_ds4"), True),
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


async def handle_node_sunshine_coupled_post(request: web.Request) -> web.Response:
    """Safely read-modify-write whitelisted coupled settings to Foundation Sunshine."""
    nid = request.match_info["node_id"]
    session, err_resp = await _resolve_owned_session(request, nid)
    if err_resp or not session:
        if err_resp and err_resp.status == 302:
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        return web.json_response({"ok": False, "error": "node_offline"}, status=503)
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
            updates["max_bitrate"] = max(0, min(200000, _parse_sunshine_int(cfg_in["max_bitrate"], 0)))
        if "hevc_mode" in cfg_in:
            v = _parse_sunshine_int(cfg_in["hevc_mode"], 0)
            if v in (0, 1, 2, 3):
                updates["hevc_mode"] = v
        if "av1_mode" in cfg_in:
            v = _parse_sunshine_int(cfg_in["av1_mode"], 0)
            if v in (0, 1, 2, 3):
                updates["av1_mode"] = v
        if "hdr_prep" in cfg_in:
            v = str(cfg_in["hdr_prep"]).strip()
            if v in _SUNSHINE_HDR_PREP_MODES:
                updates["hdr_prep"] = v
        if "display_device_prep" in cfg_in:
            v = str(cfg_in["display_device_prep"]).strip()
            if v in _SUNSHINE_PREP_MODES:
                updates["display_device_prep"] = v
        if "resolution_change" in cfg_in:
            v = str(cfg_in["resolution_change"]).strip()
            if v in _SUNSHINE_RES_MODES:
                updates["resolution_change"] = v
        if "refresh_rate_change" in cfg_in:
            v = str(cfg_in["refresh_rate_change"]).strip()
            if v in _SUNSHINE_RES_MODES:
                updates["refresh_rate_change"] = v
        if "nvenc_rate_control" in cfg_in:
            v = str(cfg_in["nvenc_rate_control"]).strip().lower()
            if v in _SUNSHINE_RC_MODES:
                updates["nvenc_rate_control"] = v
        if "fec_percentage" in cfg_in:
            updates["fec_percentage"] = max(0, min(80, _parse_sunshine_int(cfg_in["fec_percentage"], 20)))
        if "stream_audio" in cfg_in:
            updates["stream_audio"] = _parse_sunshine_bool(cfg_in["stream_audio"], True)
        if "audio_sink" in cfg_in:
            updates["audio_sink"] = str(cfg_in["audio_sink"] or "")[:240]
        if "stream_mic" in cfg_in:
            updates["stream_mic"] = _parse_sunshine_bool(cfg_in["stream_mic"], True)
        if "microphone_redirect_backend" in cfg_in:
            v = str(cfg_in["microphone_redirect_backend"]).strip()
            if v in _SUNSHINE_MIC_BACKENDS:
                updates["microphone_redirect_backend"] = v

        if updates:
            st_cur, cur_cfg = await _sunshine_get_json(session, "/api/config", timeout=6.0)
            if st_cur == 401:
                return web.json_response({"ok": False, "error": "sunshine_auth_failed"}, status=502)
            if st_cur != 200 or not cur_cfg:
                return web.json_response({"ok": False, "error": f"sunshine_read_failed_{st_cur}"}, status=502)
            merged = dict(cur_cfg)
            for k, val in updates.items():
                # Preserve existing Sunshine wire type when matching existing key
                if isinstance(cur_cfg.get(k), str) and isinstance(val, bool):
                    merged[k] = "enabled" if val else "disabled"
                elif isinstance(cur_cfg.get(k), str) and isinstance(val, int):
                    merged[k] = str(val)
                else:
                    merged[k] = val
            body = json.dumps(merged, ensure_ascii=False).encode("utf-8")
            try:
                st_post, raw_post = await _tunnel_request_bytes(
                    session,
                    "POST",
                    "/api/config",
                    target="sunshine_auth",
                    body=body,
                    headers=[["Content-Type", "application/json"]],
                    timeout=8.0,
                )
            except asyncio.TimeoutError:
                return web.json_response({"ok": False, "error": "timeout"}, status=504)
            if st_post != 200:
                return web.json_response({"ok": False, "error": f"sunshine_config_http_{st_post}"}, status=502)
            try:
                resp_obj = json.loads(raw_post.decode("utf-8", errors="ignore"))
            except Exception:
                resp_obj = {}
            if resp_obj and str(resp_obj.get("status", "true")).lower() == "false":
                return web.json_response(
                    {"ok": False, "error": str(resp_obj.get("error") or "sunshine_rejected")}, status=502
                )
            updated_cfg = sorted(updates.keys())

    if isinstance(gp_in, dict) and gp_in:
        gp_updates: dict[str, Any] = {}
        if "gamepad" in gp_in:
            gv = str(gp_in["gamepad"]).strip().lower()
            gv = GAMEPAD_MODE_TO_SUNSHINE.get(gv, gv)
            if gv in _SUNSHINE_GAMEPAD_MODES:
                gp_updates["gamepad"] = gv
        for bk in ("motion_as_ds4", "touchpad_as_ds4", "ds4_back_as_touchpad_click"):
            if bk in gp_in:
                gp_updates[bk] = _parse_sunshine_bool(gp_in[bk], True)
        if gp_updates:
            st_gp, cur_gp = await _sunshine_get_json(session, "/api/gamepad/config", timeout=4.0)
            merged_gp = {k: v for k, v in cur_gp.items() if k != "status"} if st_gp == 200 else {}
            merged_gp.update(gp_updates)
            try:
                st_post, _ = await _tunnel_request_bytes(
                    session,
                    "POST",
                    "/api/gamepad/config",
                    target="sunshine_auth",
                    body=json.dumps(merged_gp, ensure_ascii=False).encode("utf-8"),
                    headers=[["Content-Type", "application/json"]],
                    timeout=6.0,
                )
            except asyncio.TimeoutError:
                return web.json_response({"ok": False, "error": "timeout"}, status=504)
            if st_post != 200:
                return web.json_response({"ok": False, "error": f"sunshine_gamepad_http_{st_post}"}, status=502)
            updated_gp = sorted(gp_updates.keys())

    return web.json_response(
        {
            "ok": True,
            "updated_config": updated_cfg,
            "updated_gamepad": updated_gp,
        }
    )


async def handle_node_sunshine_stop_session(request: web.Request) -> web.Response:
    """Stop active Sunshine streaming session(s) cleanly from pre-stream UI."""
    nid = request.match_info["node_id"]
    session, err_resp = await _resolve_owned_session(request, nid)
    if err_resp or not session:
        if err_resp and err_resp.status == 302:
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        return web.json_response({"ok": False, "error": "node_offline"}, status=503)
    try:
        st, _ = await _tunnel_request_bytes(
            session,
            "POST",
            "/api/runtime/sessions/stop",
            target="sunshine_auth",
            body=b"{}",
            headers=[["Content-Type", "application/json"]],
            timeout=6.0,
        )
    except asyncio.TimeoutError:
        return web.json_response({"ok": False, "error": "timeout"}, status=504)
    if st != 200:
        try:
            st, _ = await _tunnel_request_bytes(
                session,
                "POST",
                "/api/apps/close",
                target="sunshine_auth",
                body=b"{}",
                headers=[["Content-Type", "application/json"]],
                timeout=6.0,
            )
        except asyncio.TimeoutError:
            return web.json_response({"ok": False, "error": "timeout"}, status=504)
    if st != 200:
        return web.json_response({"ok": False, "error": f"sunshine_http_{st}"}, status=502)
    return web.json_response({"ok": True})


async def _fetch_sunshine_sessions(session: TunnelSession) -> tuple[int, list[dict[str, Any]]]:
    status, raw = await _tunnel_request_bytes(session, "GET", "/api/runtime/sessions", target="sunshine_auth")
    if status != 200:
        return status, []
    try:
        data = json.loads(raw.decode("utf-8", errors="ignore"))
        sessions = data.get("sessions") or []
        return 200, sessions if isinstance(sessions, list) else []
    except Exception:
        return 502, []


async def handle_node_bitrate_get(request: web.Request) -> web.Response:
    nid = request.match_info["node_id"]
    session, err_resp = await _resolve_owned_session(request, nid)
    if err_resp or not session:
        if err_resp and err_resp.status == 302:
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        return web.json_response({"ok": False, "error": "node_offline"}, status=503)
    try:
        status, sessions = await _fetch_sunshine_sessions(session)
    except asyncio.TimeoutError:
        return web.json_response({"ok": False, "error": "timeout"}, status=504)
    if status == 403:
        return web.json_response({"ok": False, "error": "client_upgrade_required"}, status=501)
    if status == 401:
        return web.json_response({"ok": False, "error": "sunshine_auth_failed"}, status=502)
    if status != 200:
        return web.json_response({"ok": False, "error": f"sunshine_http_{status}"}, status=502)

    active = [s for s in sessions if str(s.get("state", "RUNNING")).upper() == "RUNNING"] or sessions
    primary = active[0] if active else {}
    return web.json_response(
        {
            "ok": True,
            "sessions": active,
            "bitrate_kbps": primary.get("bitrate"),
            "measured_bitrate_kbps": primary.get("measured_bitrate_kbps"),
            "hub_queue": session.video_queue_metrics(),
        }
    )


async def handle_node_bitrate_post(request: web.Request) -> web.Response:
    nid = request.match_info["node_id"]
    session, err_resp = await _resolve_owned_session(request, nid)
    if err_resp or not session:
        if err_resp and err_resp.status == 302:
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        return web.json_response({"ok": False, "error": "node_offline"}, status=503)
    try:
        req_data = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "invalid_json"}, status=400)
    try:
        kbps = int(req_data.get("bitrate_kbps", 0))
    except Exception:
        return web.json_response({"ok": False, "error": "invalid_bitrate"}, status=400)
    if kbps < 200 or kbps > 800000:
        return web.json_response({"ok": False, "error": "bitrate_out_of_range"}, status=400)
    wanted_client = str(req_data.get("clientname") or "").strip()

    try:
        status, sessions = await _fetch_sunshine_sessions(session)
    except asyncio.TimeoutError:
        return web.json_response({"ok": False, "error": "timeout"}, status=504)
    if status == 403:
        return web.json_response({"ok": False, "error": "client_upgrade_required"}, status=501)
    if status == 401:
        return web.json_response({"ok": False, "error": "sunshine_auth_failed"}, status=502)
    if status != 200:
        return web.json_response({"ok": False, "error": f"sunshine_http_{status}"}, status=502)

    active = [s for s in sessions if str(s.get("state", "RUNNING")).upper() == "RUNNING"] or sessions
    if wanted_client:
        targets = [s for s in active if str(s.get("client_name", "")) == wanted_client]
    else:
        targets = active

    if not targets:
        return web.json_response({"ok": True, "bitrate_kbps": kbps, "applied": [], "no_active_session": True})

    prev_kbps = None
    applied: list[str] = []
    last_err = ""
    for sess_info in targets:
        cname = str(sess_info.get("client_name") or "").strip()
        if not cname:
            continue
        if prev_kbps is None and sess_info.get("bitrate"):
            try:
                prev_kbps = int(sess_info.get("bitrate"))
            except Exception:
                pass
        qs = urllib.parse.urlencode({"bitrate": str(kbps), "clientname": cname})
        try:
            st2, raw2 = await _tunnel_request_bytes(session, "GET", f"/api/runtime/bitrate?{qs}", target="sunshine_auth")
        except asyncio.TimeoutError:
            last_err = "timeout"
            continue
        if st2 == 200:
            applied.append(cname)
        elif st2 == 403:
            return web.json_response({"ok": False, "error": "client_upgrade_required"}, status=501)
        else:
            last_err = f"http_{st2}:{raw2.decode('utf-8', errors='ignore')[:120]}"

    if not applied and last_err:
        return web.json_response({"ok": False, "error": last_err}, status=502)
    return web.json_response(
        {
            "ok": True,
            "bitrate_kbps": kbps,
            "applied": applied,
            "previous_bitrate_kbps": prev_kbps,
        }
    )


async def handle_sunshine_proxy(request: web.Request) -> web.StreamResponse:
    nid = request.match_info["node_id"]
    session, err_resp = await _resolve_owned_session(request, nid)
    if err_resp or not session:
        return err_resp  # type: ignore[return-value]
    tail = request.match_info.get("tail", "")
    fwd_path = "/" + tail.lstrip("/")
    if request.query_string:
        fwd_path += "?" + request.query_string
    if request.headers.get("Upgrade", "").lower() == "websocket":
        return await _proxy_ws_over_tunnel(request, session, target="sunshine", forward_path=fwd_path)
    return await _proxy_http_over_tunnel(request, session, target="sunshine", forward_path=fwd_path, set_sunshine_cookie=nid)


async def handle_sunshine_root_proxy(request: web.Request) -> web.StreamResponse:
    nid = (request.cookies.get(SUNSHINE_COOKIE) or "").strip()
    if not nid:
        return web.Response(status=404, text="Not found")
    session, err_resp = await _resolve_owned_session(request, nid)
    if err_resp or not session:
        return err_resp  # type: ignore[return-value]
    if request.headers.get("Upgrade", "").lower() == "websocket":
        return await _proxy_ws_over_tunnel(request, session, target="sunshine", forward_path=request.raw_path)
    return await _proxy_http_over_tunnel(request, session, target="sunshine", forward_path=request.raw_path)


async def _proxy_http_over_tunnel(
    request: web.Request,
    session: TunnelSession,
    target: str = "web",
    forward_path: str | None = None,
    set_sunshine_cookie: str | None = None,
) -> web.StreamResponse:
    is_canvas_js_req = (
        target == "web"
        and request.method in ("GET", "HEAD")
        and (request.path.endswith("/stream.js") or request.path.endswith("/478.js"))
    )
    req_inm = request.headers.get("If-None-Match", "")
    if is_canvas_js_req and request.path in session.js_asset_cache:
        c_body, c_etag, c_ct = session.js_asset_cache[request.path]
        if c_etag and (c_etag in req_inm or req_inm.strip() == "*"):
            return web.Response(
                status=304,
                headers={"ETag": c_etag, "Cache-Control": "private, no-cache"},
            )
        return web.Response(
            status=200,
            body=b"" if request.method == "HEAD" else c_body,
            headers={
                "Content-Type": c_ct or "application/javascript; charset=utf-8",
                "ETag": c_etag,
                "Cache-Control": "private, no-cache",
            },
        )

    # Preempt older streams on the same account when starting a new WebRTC stream
    is_webrtc_start = (
        target == "web"
        and request.method == "POST"
        and request.path.rstrip("/").endswith("/host/stream/webrtc")
    )
    rtc_lease_key = ""
    if is_webrtc_start:
        rtc_lease_key = f"rtc:{session.node_id}:{uuid.uuid4().hex[:8]}"
        req_claim_id = str(request.headers.get("X-LP-Stream-Claim") or "").strip()[:64]
        req_tab_id = str(request.headers.get("X-LP-Stream-Tab") or "").strip()[:64]
        await _acquire_stream_slot(
            request.app,
            session.owner,
            rtc_lease_key,
            "webrtc",
            session.node_id,
            ttl_secs=30.0,
            claim_id=req_claim_id,
            tab_id=req_tab_id,
            v_ip=client_ip(request),
        )

    sid = uuid.uuid4().hex[:12]
    q: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()
    session.http_queues[sid] = q

    fwd_headers: list[list[str]] = []
    for k, v in request.headers.items():
        kl = k.lower()
        if kl in HOP_BY_HOP:
            continue
        if is_canvas_js_req and kl in ("if-none-match", "if-modified-since"):
            # Ensure first-time fetch on this tunnel session gets full 200 payload for Hub cache
            continue
        if target == "web" and kl == "authorization" and v.lstrip().lower().startswith("basic "):
            # Strip stale browser HTTP Basic Auth headers so moonlight-web never throws AuthorizationNotBearer
            continue
        if kl in ("x-lp-stream-claim", "x-lp-stream-tab"):
            continue
        if kl == "cookie":
            cleaned = _strip_hub_cookie(v)
            if cleaned:
                fwd_headers.append(["Cookie", cleaned])
            continue
        fwd_headers.append([k, v])
    fwd_headers.append(["X-Forwarded-Host", request.host])
    fwd_headers.append(["X-Forwarded-Proto", request.headers.get("X-Forwarded-Proto", request.scheme)])
    self_node_hdr = _verified_self_node(request)
    if self_node_hdr:
        fwd_headers.append(["X-LP-Self-Node", self_node_hdr])

    body = await request.read()
    try:
        await session.send_json(
            {
                "type": "http_req",
                "sid": sid,
                "target": target,
                "method": request.method,
                "path": forward_path or request.raw_path,
                "headers": fwd_headers,
                "body_b64": base64.b64encode(body).decode("ascii") if body else "",
            }
        )

        kind, payload = await asyncio.wait_for(q.get(), timeout=30)
        if kind == "err":
            return web.Response(status=502, text=f"被控端本地服务未响应: {payload}", content_type="text/plain")
        if kind != "head":
            return web.Response(status=502, text="隧道协议异常", content_type="text/plain")

        status_code = int(payload["status"])
        if rtc_lease_key and status_code >= 400:
            _release_stream_slot(request.app, session.owner, rtc_lease_key)
            rtc_lease_key = ""
        resp_headers = payload.get("headers", [])
        is_stream_html = (
            target == "web"
            and status_code == 200
            and request.path.endswith("/stream.html")
        )
        is_index_html = (
            target == "web"
            and status_code == 200
            and (request.path.endswith("/") or request.path.endswith("/index.html"))
        )
        is_canvas_js = (
            target == "web"
            and status_code == 200
            and (request.path.endswith("/stream.js") or request.path.endswith("/478.js"))
        )
        if is_stream_html or is_index_html or is_canvas_js:
            chunks: list[bytes] = []
            stream_err = ""
            while True:
                ev, val = await q.get()
                if ev == "chunk":
                    chunks.append(val)
                elif ev == "err":
                    stream_err = str(val or "tunnel_error")
                    break
                elif ev == "end":
                    break
            if stream_err:
                return web.Response(status=502, text=f"被控端资源传输中断: {stream_err}", content_type="text/plain")
            raw_body = b"".join(chunks)
            ce = ""
            ct = ""
            for k, v in resp_headers:
                kl = k.lower()
                if kl == "content-encoding":
                    ce = v.lower()
                elif kl == "content-type":
                    ct = v.lower()
            decompressed = False
            if "gzip" in ce:
                try:
                    raw_body = gzip.decompress(raw_body)
                    ce = ""
                    decompressed = True
                except Exception:
                    pass
            patched_etag = ""
            if not ce and is_canvas_js:
                try:
                    asset_label = "stream.js" if request.path.endswith("/stream.js") else "478.js"
                    raw_body, patched_etag = _get_or_patch_moonlight_js_bytes(raw_body, asset_name=asset_label)
                    if is_canvas_js_req and len(session.js_asset_cache) < 8 and len(raw_body) <= 2_500_000:
                        session.js_asset_cache[request.path] = (
                            raw_body,
                            patched_etag,
                            ct or "application/javascript; charset=utf-8",
                        )
                    if patched_etag and (patched_etag in req_inm or req_inm.strip() == "*"):
                        return web.Response(
                            status=304,
                            headers={"ETag": patched_etag, "Cache-Control": "private, no-cache"},
                        )
                except Exception:
                    pass
            elif not ce and (is_stream_html or "text/html" in ct or not ct):
                try:
                    html_txt = raw_body.decode("utf-8")
                    # Modular plugin-schema-matching clients serve their own ./lp-overlay/*.js directly!
                    # Bridge legacy (overlay_rev == 0) OR older-schema clients seamlessly using the account's latest cached plugin bundle!
                    cached = _load_owner_overlay_cache(request.app, session.owner)
                    c_schema = int(cached.get("schema") or 1) if cached else 1
                    c_rev = int(cached.get("overlay_rev") or 1) if cached else 0
                    need_hub_bridge = bool(
                        cached
                        and (
                            session.overlay_rev <= 0
                            or (session.plugin_schema < c_schema and c_rev > session.overlay_rev)
                        )
                    )
                    if need_hub_bridge and cached:
                        html_txt = re.sub(
                            r'<script\s+data-lp-meta="1">.*?</script>'
                            r'|<script\s+src="\./lp-overlay/[a-z0-9][a-z0-9_-]{0,47}\.js(?:\?[^"]*)?"\s*></script>',
                            "",
                            html_txt,
                            flags=re.DOTALL,
                        )
                        mods = sorted(
                            (cached.get("modules") or []),
                            key=lambda m: int(m.get("order", 100)),
                        )
                        meta_mods = [
                            {
                                "id": str(m.get("id") or m["file"][:-3]),
                                "file": str(m["file"]),
                                "scope": str(m.get("scope") or "stream"),
                                "core": bool(m.get("core", False)),
                                "sig": str(m.get("sha256") or "")[:4],
                                "size": int(m.get("size") or 0),
                            }
                            for m in mods
                        ]
                        ver_meta = (
                            f'<script data-lp-meta="1">'
                            f'window.__LP_CLIENT_VERSION__={json.dumps(session.client_version or "1.0.1")};'
                            f'window.__LP_OVERLAY_REV__={c_rev};'
                            f'window.__LP_PLUGIN_MANIFEST__={json.dumps(meta_mods, ensure_ascii=False)};'
                            f'</script>'
                        )
                        scopes = ("all", "stream") if is_stream_html else ("all", "index")
                        inject = ver_meta + "".join(
                            f'<script src="/lp-assets/{m["file"]}?v={c_rev}"></script>'
                            for m in mods
                            if m.get("scope") in scopes and f'/lp-assets/{m["file"]}' not in html_txt
                        )
                        if "</head>" in html_txt:
                            html_txt = html_txt.replace("</head>", inject + "</head>", 1)
                        else:
                            html_txt = inject + html_txt
                        raw_body = html_txt.encode("utf-8")
                except Exception:
                    pass
            out_resp = web.Response(status=status_code, reason=payload.get("reason", ""), body=raw_body)
            drop_headers = {"content-length", "etag", "cache-control"}
            if decompressed or not ce:
                drop_headers.add("content-encoding")
            for k, v in resp_headers:
                kl = k.lower()
                if kl in HOP_BY_HOP or kl in drop_headers:
                    continue
                out_resp.headers.add(k, v)
            if patched_etag:
                out_resp.headers["ETag"] = patched_etag
                out_resp.headers["Cache-Control"] = "private, no-cache"
            else:
                out_resp.headers["Cache-Control"] = "no-cache"
            return out_resp

        resp = web.StreamResponse(status=status_code, reason=payload.get("reason", ""))
        for k, v in resp_headers:
            if k.lower() in HOP_BY_HOP:
                continue
            resp.headers.add(k, v)
        if set_sunshine_cookie:
            is_https = request.headers.get("X-Forwarded-Proto", request.scheme) == "https"
            resp.set_cookie(
                SUNSHINE_COOKIE,
                set_sunshine_cookie,
                max_age=24 * 3600,
                httponly=True,
                samesite="Lax",
                secure=is_https,
                path="/",
            )
        await resp.prepare(request)

        while True:
            ev, val = await q.get()
            if ev == "chunk":
                await resp.write(val)
            elif ev in ("end", "err"):
                break
        await resp.write_eof()
        return resp
    except asyncio.TimeoutError:
        if rtc_lease_key:
            _release_stream_slot(request.app, session.owner, rtc_lease_key)
        return web.Response(status=504, text="等待被控端响应超时", content_type="text/plain")
    except (ConnectionResetError, asyncio.CancelledError):
        if rtc_lease_key:
            _release_stream_slot(request.app, session.owner, rtc_lease_key)
        try:
            await session.send_json({"type": "http_abort", "sid": sid})
        except Exception:
            pass
        raise
    finally:
        session.http_queues.pop(sid, None)


async def _proxy_ws_over_tunnel(
    request: web.Request,
    session: TunnelSession,
    target: str = "web",
    forward_path: str | None = None,
) -> web.WebSocketResponse:
    # Preempt older streams on the same account when starting a new WebRTC stream
    is_webrtc_start = (
        target == "web"
        and request.method == "POST"
        and request.path.rstrip("/").endswith("/host/stream/webrtc")
    )
    rtc_lease_key = ""
    if is_webrtc_start:
        rtc_lease_key = f"rtc:{session.node_id}:{uuid.uuid4().hex[:8]}"
        req_claim_id = str(request.headers.get("X-LP-Stream-Claim") or "").strip()[:64]
        req_tab_id = str(request.headers.get("X-LP-Stream-Tab") or "").strip()[:64]
        await _acquire_stream_slot(
            request.app,
            session.owner,
            rtc_lease_key,
            "webrtc",
            session.node_id,
            ttl_secs=30.0,
            claim_id=req_claim_id,
            tab_id=req_tab_id,
            v_ip=client_ip(request),
        )

    sid = uuid.uuid4().hex[:12]
    loop = asyncio.get_running_loop()
    open_fut: asyncio.Future[tuple[bool, str]] = loop.create_future()
    q: asyncio.Queue[tuple[int, bytes] | None] = asyncio.Queue(maxsize=256)
    req_ws_path = forward_path or request.raw_path
    is_ws_video = target == "web" and "/host/stream/web_socket" in req_ws_path
    ws_slot_key = ""
    session.ws_open_futures[sid] = open_fut
    session.ws_queues[sid] = q
    if is_ws_video:
        session.ws_video_sids.add(sid)
        session.ws_video_counts[sid] = 0
        session.ws_video_ts[sid] = collections.deque()

    fwd_headers: list[list[str]] = []
    cleaned_cookie = _strip_hub_cookie(request.headers.get("Cookie", ""))
    if cleaned_cookie:
        fwd_headers.append(["Cookie", cleaned_cookie])
    if "Origin" in request.headers:
        fwd_headers.append(["Origin", request.headers["Origin"]])
    self_node_hdr = _verified_self_node(request)
    if self_node_hdr:
        fwd_headers.append(["X-LP-Self-Node", self_node_hdr])
    protocols = [p.strip() for p in request.headers.get("Sec-WebSocket-Protocol", "").split(",") if p.strip()]

    try:
        await session.send_json(
            {
                "type": "ws_open",
                "sid": sid,
                "target": target,
                "path": forward_path or request.raw_path,
                "headers": fwd_headers,
                "protocols": protocols,
            }
        )
        ok, info = await asyncio.wait_for(open_fut, timeout=15)
        if not ok:
            return web.Response(status=502, text=f"WebSocket 连接被控端失败: {info}")

        _enable_tcp_nodelay(request)
        # compress=False avoids permessage-deflate CPU bottleneck & 100ms+ jitter on 60fps WSS video frames
        ws_client = web.WebSocketResponse(
            protocols=[info] if info else protocols,
            max_msg_size=0,
            heartbeat=20,
            compress=False,
        )
        await ws_client.prepare(request)
        if is_ws_video:
            ws_slot_key = f"ws:{sid}"
            ws_claim_id = str(request.query.get("lp_claim") or request.headers.get("X-LP-Stream-Claim") or "").strip()[:64]
            ws_tab_id = str(request.query.get("lp_tab") or request.headers.get("X-LP-Stream-Tab") or "").strip()[:64]
            await _acquire_stream_slot(
                request.app,
                session.owner,
                ws_slot_key,
                "ws",
                session.node_id,
                ttl_secs=None,
                ws_client=ws_client,
                session=session,
                sid=sid,
                claim_id=ws_claim_id,
                tab_id=ws_tab_id,
                v_ip=client_ip(request),
            )

        async def client_to_tunnel() -> None:
            async for msg in ws_client:
                if msg.type == WSMsgType.BINARY:
                    await session.send_binary(pack_frame(KIND_WS_BIN, sid, msg.data))
                elif msg.type == WSMsgType.TEXT:
                    await session.send_binary(pack_frame(KIND_WS_TEXT, sid, msg.data.encode("utf-8")))
                elif msg.type in (WSMsgType.CLOSE, WSMsgType.ERROR):
                    break

        async def tunnel_to_client() -> None:
            while True:
                item = await q.get()
                if item is None:
                    break
                kind, data = item
                if sid in session.ws_video_sids and kind == KIND_WS_BIN and len(data) >= 2 and data[0] == 1:
                    session.ws_video_counts[sid] = max(0, session.ws_video_counts.get(sid, 0) - 1)
                    ts_dq = session.ws_video_ts.get(sid)
                    if ts_dq:
                        ts_dq.popleft()
                if kind == KIND_WS_BIN:
                    await ws_client.send_bytes(data)
                elif kind == KIND_WS_TEXT:
                    await ws_client.send_str(data.decode("utf-8", errors="replace"))

        t1 = asyncio.create_task(client_to_tunnel())
        t2 = asyncio.create_task(tunnel_to_client())
        done, pending = await asyncio.wait([t1, t2], return_when=asyncio.FIRST_COMPLETED)
        for t in pending:
            t.cancel()
        try:
            await session.send_json({"type": "ws_close", "sid": sid})
        except Exception:
            pass
        await ws_client.close()
        return ws_client
    except asyncio.TimeoutError:
        return web.Response(status=504, text="WebSocket 握手超时")
    finally:
        if ws_slot_key:
            _release_stream_slot(request.app, session.owner, ws_slot_key)
        session.ws_open_futures.pop(sid, None)
        session.ws_queues.pop(sid, None)
        session.ws_video_sids.discard(sid)
        session.ws_video_counts.pop(sid, None)
        session.ws_video_ts.pop(sid, None)


async def _maintenance_loop(app: web.Application) -> None:
    """Periodic server self-cleaning: sweep closed tunnels & prune stale cache/tmp/invites."""
    store: HubStore = app["store"]
    tunnels: dict[str, TunnelSession] = app["tunnels"]
    cap_store: CaptchaStore = app["captcha"]
    tick = 0
    try:
        while True:
            cap_store.cleanup()
            # Sweep any closed/dead tunnels every 60s
            for nid, sess in list(tunnels.items()):
                if sess.closed or sess.ws.closed:
                    tunnels.pop(nid, None)
                    sess.fail_all_pending("tunnel_swept")
            # Run cache & expired-invite cleanup every 6 hours (360 ticks of 60s)
            if tick % 360 == 0:
                try:
                    stats = await store.cleanup_caches()
                    if stats["removed_tmp"] or stats["removed_invites"]:
                        print(f"[maintenance] cleaned caches: {stats}")
                except Exception as exc:
                    print(f"[maintenance] cleanup error: {exc}")
            tick += 1
            await asyncio.sleep(60)
    except asyncio.CancelledError:
        pass


async def _on_startup(app: web.Application) -> None:
    store: HubStore = app["store"]
    stats = await store.cleanup_caches()
    print(f"[startup] LumiNoxe Hub cache cleanup: {stats}")
    app["maintenance_task"] = asyncio.create_task(_maintenance_loop(app))


async def _on_shutdown(app: web.Application) -> None:
    task = app.get("maintenance_task")
    if task:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    tunnels: dict[str, TunnelSession] = app["tunnels"]
    for nid, sess in list(tunnels.items()):
        sess.fail_all_pending("server_shutdown")
        try:
            await sess.ws.close()
        except Exception:
            pass
    tunnels.clear()


def create_app() -> web.Application:
    app = web.Application(client_max_size=20 * 1024 * 1024)
    store = HubStore(DATA_DIR)
    if not store.has_admin() and ADMIN_USERNAME and ADMIN_PASSWORD:
        store.ensure_admin(ADMIN_USERNAME, ADMIN_PASSWORD, INITIAL_ADMIN_JOIN_TOKEN)
    app["store"] = store
    app["captcha"] = CaptchaStore()
    app["session_secret"] = store.get_or_create_session_secret(SESSION_SECRET_ENV)
    app["tunnels"] = {}
    app["active_streams"] = {}
    app["stream_gen"] = {}
    app["stream_seq"] = 0
    app["stream_owner_meta"] = {}
    app["kicked_claims"] = {}
    app["overlay_cache"] = {}
    app.on_startup.append(_on_startup)
    app.on_shutdown.append(_on_shutdown)

    app.router.add_get("/lp-api/health", handle_health)
    app.router.add_post("/lp-api/self-guard/bind", handle_self_guard_bind)
    app.router.add_get("/lp-assets/{fname}", handle_peer_overlay_asset)
    app.router.add_post("/lp-api/register", handle_register_node)
    app.router.add_post("/lp-api/sync-password", handle_sync_password)
    app.router.add_post("/lp-api/me/reset-token", handle_reset_my_token)
    app.router.add_post("/lp-api/nodes/{node_id}/delete", handle_delete_node)
    app.router.add_get("/lp-api/nodes/{node_id}/lan-info", handle_node_lan_info)
    app.router.add_post("/lp-api/nodes/{node_id}/stream-claim", handle_node_stream_claim)
    app.router.add_post("/lp-api/nodes/{node_id}/stream-lease", handle_node_stream_lease)
    app.router.add_post("/lp-api/nodes/{node_id}/stream-release", handle_node_stream_release)
    app.router.add_get("/lp-api/nodes/{node_id}/gamepad", handle_node_gamepad_get)
    app.router.add_post("/lp-api/nodes/{node_id}/gamepad", handle_node_gamepad_post)
    app.router.add_post("/lp-api/nodes/{node_id}/game-mode", handle_node_game_mode_post)
    app.router.add_get("/lp-api/nodes/{node_id}/sunshine/coupled", handle_node_sunshine_coupled_get)
    app.router.add_post("/lp-api/nodes/{node_id}/sunshine/coupled", handle_node_sunshine_coupled_post)
    app.router.add_post("/lp-api/nodes/{node_id}/sunshine/stop-session", handle_node_sunshine_stop_session)
    app.router.add_get("/lp-api/nodes/{node_id}/bitrate", handle_node_bitrate_get)
    app.router.add_post("/lp-api/nodes/{node_id}/bitrate", handle_node_bitrate_post)
    app.router.add_get("/lp-tunnel", handle_tunnel_ws)

    app.router.add_get("/setup", handle_setup_get)
    app.router.add_post("/setup", handle_setup_post)
    app.router.add_get("/lp-auth/captcha/new", handle_captcha_new)
    app.router.add_get("/lp-auth/login", handle_login_get)
    app.router.add_post("/lp-auth/login", handle_login_post)
    app.router.add_post("/lp-auth/logout", handle_logout)
    app.router.add_get("/lp-auth/register", handle_register_get)
    app.router.add_post("/lp-auth/register", handle_register_post)

    app.router.add_get("/admin", handle_admin_page)
    app.router.add_get("/admin/", lambda _: web.HTTPMovedPermanently("/admin"))
    app.router.add_post("/lp-api/admin/invites", handle_admin_create_invite)
    app.router.add_post("/lp-api/admin/invites/{code}/revoke", handle_admin_revoke_invite)
    app.router.add_post("/lp-api/admin/users/{username}/{action}", handle_admin_user_action)

    app.router.add_get("/", handle_portal)
    app.router.add_get("/n/{node_id}", handle_node_redirect)
    app.router.add_route("*", "/n/{node_id}/{tail:.*}", handle_node_proxy)

    # Remote Sunshine Web UI proxy (strictly owner-isolated via portal session + lp_sun_node cookie)
    app.router.add_get("/s/{node_id}", handle_sunshine_redirect)
    app.router.add_route("*", "/s/{node_id}/{tail:.*}", handle_sunshine_proxy)
    for prefix in ("/assets/{tail:.*}", "/images/{tail:.*}", "/api/{tail:.*}", "/ws/{tail:.*}", "/boxart/{tail:.*}", "/cover/{tail:.*}"):
        app.router.add_route("*", prefix, handle_sunshine_root_proxy)
    for page in SUNSHINE_ROOT_PAGES:
        app.router.add_route("*", page, handle_sunshine_root_proxy)
    return app


if __name__ == "__main__":
    web.run_app(create_app(), host=HUB_LISTEN_HOST, port=HUB_LISTEN_PORT)
