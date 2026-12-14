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

COOKIE_NAME = "lp_portal_session"
SUNSHINE_COOKIE = "lp_sun_node"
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
        if kv.split("=", 1)[0].strip() not in (COOKIE_NAME, SUNSHINE_COOKIE):
            kept.append(kv)
    return "; ".join(kept)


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
QOS_DEFAULTS_PATH = Path(__file__).resolve().parent / "qos_defaults.js"
STATS_HUD_PATH = Path(__file__).resolve().parent / "stats_hud.js"
TOUCH_CTRL_PATH = Path(__file__).resolve().parent / "touch_controls.js"
QOS_DEFAULTS_TAG = '<script src="/lp-assets/qos_defaults.js?v=30"></script>'
STATS_HUD_TAG = '<script src="/lp-assets/stats_hud.js?v=30"></script>'
TOUCH_CTRL_TAG = '<script src="/lp-assets/touch_controls.js?v=30"></script>'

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

_PATCHED_JS_CACHE: collections.OrderedDict[str, tuple[bytes, str]] = collections.OrderedDict()
_PATCHED_JS_CACHE_MAX = 12


def _patch_moonlight_canvas_js_checked(js_txt: str, asset_name: str = "") -> tuple[str, list[str]]:
    """Apply and verify all 4 WSS black-screen patch groups on moonlight-web stream.js / 478.js."""
    missing: list[str] = []
    for group_name, variants in _MOONLIGHT_JS_PATCH_GROUPS:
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


async def handle_qos_defaults_js(_: web.Request) -> web.Response:
    if not QOS_DEFAULTS_PATH.exists():
        return web.Response(status=404, text="// qos_defaults.js missing")
    return web.Response(
        text=QOS_DEFAULTS_PATH.read_text(encoding="utf-8"),
        content_type="application/javascript",
        headers={"Cache-Control": "no-cache"},
    )


async def handle_stats_hud_js(_: web.Request) -> web.Response:
    if not STATS_HUD_PATH.exists():
        return web.Response(status=404, text="// stats_hud.js missing")
    return web.Response(
        text=STATS_HUD_PATH.read_text(encoding="utf-8"),
        content_type="application/javascript",
        headers={"Cache-Control": "no-cache"},
    )


async def handle_touch_controls_js(_: web.Request) -> web.Response:
    if not TOUCH_CTRL_PATH.exists():
        return web.Response(status=404, text="// touch_controls.js missing")
    return web.Response(
        text=TOUCH_CTRL_PATH.read_text(encoding="utf-8"),
        content_type="application/javascript",
        headers={"Cache-Control": "no-cache"},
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
    return _html_resp(request, render_portal(PORTAL_TITLE, u, nodes_out, lang=lang), lang)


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
    tunnels[nid] = session

    await session.send_json(
        {
            "type": "welcome",
            "owner": u["username"],
            "node_id": nid,
            "display_name": node["display_name"],
            "url_prefix": node["url_prefix"],
            **_turn_payload(request),
        }
    )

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

    if request.headers.get("Upgrade", "").lower() == "websocket":
        return await _proxy_ws_over_tunnel(request, session)
    return await _proxy_http_over_tunnel(request, session)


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
) -> tuple[int, bytes]:
    # Preempt older streams on the same account when starting a new WebRTC stream
    is_webrtc_start = (
        target == "web"
        and request.method == "POST"
        and request.path.rstrip("/").endswith("/host/stream/webrtc")
    )
    rtc_lease_key = ""
    if is_webrtc_start:
        rtc_lease_key = f"rtc:{session.node_id}:{uuid.uuid4().hex[:8]}"
        await _acquire_stream_slot(
            request.app, session.owner, rtc_lease_key, "webrtc", session.node_id, ttl_secs=30.0
        )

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
        kind, payload = await asyncio.wait_for(q.get(), timeout=15)
        if kind != "head":
            return 502, b""
        status = int(payload["status"])
        resp_headers = payload.get("headers", [])
        chunks: list[bytes] = []
        while True:
            ev, val = await asyncio.wait_for(q.get(), timeout=15)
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
) -> int:
    """Register a new stream slot; if account limit is reached, preempt (close) the oldest active stream(s)."""
    gens: dict[str, int] = app["stream_gen"]
    new_gen = gens.get(username, 0) + 1
    gens[username] = new_gen

    kicked = 0
    all_map: dict[str, dict[str, dict[str, Any]]] = app["active_streams"]
    user_map = _prune_expired_streams(app, username)
    if MAX_STREAMS_PER_USER > 0 and len(user_map) >= MAX_STREAMS_PER_USER:
        ordered = sorted(user_map.items(), key=lambda kv: float(kv[1].get("started_at", 0.0)))
        need_kick = len(user_map) - MAX_STREAMS_PER_USER + 1
        for old_k, old_entry in ordered[:need_kick]:
            user_map.pop(old_k, None)
            await _kick_stream_entry(old_entry)
            kicked += 1

    all_map.setdefault(username, {})[stream_key] = {
        "kind": kind,
        "node_id": node_id,
        "gen": new_gen,
        "started_at": time.monotonic(),
        "expires_at": (time.monotonic() + ttl_secs) if ttl_secs is not None else None,
        "ws_client": ws_client,
        "session": session,
        "sid": sid,
    }
    return kicked


def _release_stream_slot(app: web.Application, username: str, stream_key: str) -> None:
    all_map: dict[str, dict[str, dict[str, Any]]] = app["active_streams"]
    user_map = all_map.get(username)
    if user_map:
        user_map.pop(stream_key, None)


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
    tab_id = str(body.get("tab_id") or "").strip()[:64]
    device_id = str(body.get("device_id") or "").strip()[:64]
    v_ip = client_ip(request)
    cur_gen = int(request.app["stream_gen"].get(uname, 0))
    latest_meta: dict[str, dict[str, Any]] = request.app["stream_owner_meta"]
    cur_meta = latest_meta.get(uname)

    # First heartbeat for the current generation binds (tab_id, device_id, ip)
    if tab_id and (not cur_meta or cur_meta.get("gen", 0) < cur_gen):
        cur_meta = {"gen": cur_gen, "tab_id": tab_id, "device_id": device_id, "ip": v_ip}
        latest_meta[uname] = cur_meta

    if MAX_STREAMS_PER_USER > 0:
        # Older generation -> kicked unless it is the exact same tab reloading
        if client_gen > 0 and cur_gen > client_gen:
            if not (tab_id and cur_meta and cur_meta.get("tab_id") == tab_id):
                return web.json_response({"ok": True, "kicked": True, "gen": cur_gen})
        # Same generation but different tab_id on same or different device -> older tab kicked
        if tab_id and cur_meta and cur_meta.get("gen") == cur_gen and cur_meta.get("tab_id") and cur_meta.get("tab_id") != tab_id:
            return web.json_response({"ok": True, "kicked": True, "gen": cur_gen})

    user_map = _prune_expired_streams(request.app, uname)
    renewed = 0
    now = time.monotonic()
    for info in user_map.values():
        if info.get("kind") == "webrtc" and info.get("node_id") == nid:
            info["expires_at"] = now + 30.0
            renewed += 1
    return web.json_response({"ok": True, "kicked": False, "renewed": renewed, "gen": cur_gen})


async def handle_node_stream_release(request: web.Request) -> web.Response:
    u = current_user(request)
    if not u:
        return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
    nid = request.match_info["node_id"]
    user_map = _prune_expired_streams(request.app, u["username"])
    to_del = [k for k, v in user_map.items() if v.get("kind") == "webrtc" and v.get("node_id") == nid]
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
        }
    )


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
        await _acquire_stream_slot(
            request.app, session.owner, rtc_lease_key, "webrtc", session.node_id, ttl_secs=30.0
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
        if kl == "cookie":
            cleaned = _strip_hub_cookie(v)
            if cleaned:
                fwd_headers.append(["Cookie", cleaned])
            continue
        fwd_headers.append([k, v])
    fwd_headers.append(["X-Forwarded-Host", request.host])
    fwd_headers.append(["X-Forwarded-Proto", request.headers.get("X-Forwarded-Proto", request.scheme)])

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
                    inject = ""
                    if "qos_defaults.js" not in html_txt:
                        inject += QOS_DEFAULTS_TAG
                    if is_stream_html:
                        if "stats_hud.js" not in html_txt:
                            inject += STATS_HUD_TAG
                        if "touch_controls.js" not in html_txt:
                            inject += TOUCH_CTRL_TAG
                    if inject:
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
        await _acquire_stream_slot(
            request.app, session.owner, rtc_lease_key, "webrtc", session.node_id, ttl_secs=30.0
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
    app["stream_owner_meta"] = {}
    app.on_startup.append(_on_startup)
    app.on_shutdown.append(_on_shutdown)

    app.router.add_get("/lp-api/health", handle_health)
    app.router.add_get("/lp-assets/qos_defaults.js", handle_qos_defaults_js)
    app.router.add_get("/lp-assets/stats_hud.js", handle_stats_hud_js)
    app.router.add_get("/lp-assets/touch_controls.js", handle_touch_controls_js)
    app.router.add_post("/lp-api/register", handle_register_node)
    app.router.add_post("/lp-api/sync-password", handle_sync_password)
    app.router.add_post("/lp-api/me/reset-token", handle_reset_my_token)
    app.router.add_post("/lp-api/nodes/{node_id}/delete", handle_delete_node)
    app.router.add_get("/lp-api/nodes/{node_id}/lan-info", handle_node_lan_info)
    app.router.add_post("/lp-api/nodes/{node_id}/stream-lease", handle_node_stream_lease)
    app.router.add_post("/lp-api/nodes/{node_id}/stream-release", handle_node_stream_release)
    app.router.add_get("/lp-api/nodes/{node_id}/gamepad", handle_node_gamepad_get)
    app.router.add_post("/lp-api/nodes/{node_id}/gamepad", handle_node_gamepad_post)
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
