from __future__ import annotations

import asyncio
import base64
import ipaddress
import json
import os
import socket
import ssl
import struct
import threading
from typing import Any, Callable, Optional

import aiohttp
from aiohttp import WSMsgType

KIND_HTTP_CHUNK = 0x01
KIND_WS_BIN = 0x02
KIND_WS_TEXT = 0x03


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


def detect_lan_ipv4() -> str:
    """Return the host's primary private LAN IPv4 (e.g. 192.168.x.x / 10.x.x.x / 172.16-31.x.x), never 127.0.0.x."""
    def _is_valid_lan(ip_str: str) -> bool:
        try:
            addr = ipaddress.IPv4Address(ip_str)
            return addr.is_private and not addr.is_loopback and not addr.is_link_local and not addr.is_unspecified
        except Exception:
            return False

    for probe in (("223.5.5.5", 53), ("8.8.8.8", 53)):
        s = None
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(0.2)
            s.connect(probe)
            cand = s.getsockname()[0]
            if _is_valid_lan(cand):
                return cand
        except Exception:
            pass
        finally:
            if s is not None:
                try:
                    s.close()
                except Exception:
                    pass

    candidates: list[str] = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            cand = str(info[4][0])
            if _is_valid_lan(cand) and cand not in candidates:
                candidates.append(cand)
    except Exception:
        pass
    for prefix in ("192.168.", "10.", "172."):
        for c in candidates:
            if c.startswith(prefix):
                return c
    return candidates[0] if candidates else ""


def _stun_mapped_addr(sock: socket.socket, host: str, port: int) -> tuple[str, int] | None:
    """Send a single RFC 5389 STUN Binding Request and parse XOR-MAPPED-ADDRESS / MAPPED-ADDRESS."""
    try:
        addrs = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_DGRAM)
        if not addrs:
            return None
        dst = addrs[0][4]
        magic = 0x2112A442
        txid = os.urandom(12)
        req = struct.pack("!HHI12s", 0x0001, 0, magic, txid)
        sock.sendto(req, dst)
        data, _ = sock.recvfrom(1024)
        if len(data) < 20:
            return None
        mtype, mlen, rmagic, rtx = struct.unpack("!HHI12s", data[:20])
        if mtype != 0x0101 or rmagic != magic or rtx != txid:
            return None
        off = 20
        end = min(len(data), 20 + mlen)
        while off + 4 <= end:
            atype, alen = struct.unpack("!HH", data[off : off + 4])
            off += 4
            if off + alen > end:
                break
            aval = data[off : off + alen]
            off += (alen + 3) & ~3
            if atype == 0x0020 and alen >= 8 and aval[1] == 0x01:  # XOR-MAPPED-ADDRESS (IPv4)
                xport = struct.unpack("!H", aval[2:4])[0] ^ (magic >> 16)
                xip = struct.unpack("!I", aval[4:8])[0] ^ magic
                return socket.inet_ntoa(struct.pack("!I", xip)), xport
            if atype == 0x0001 and alen >= 8 and aval[1] == 0x01:  # MAPPED-ADDRESS (IPv4)
                mport = struct.unpack("!H", aval[2:4])[0]
                return socket.inet_ntoa(aval[4:8]), mport
    except Exception:
        return None
    return None


def detect_nat_type() -> str:
    """Lightweight RFC 5389 dual-STUN NAT probe: 'open' | 'cone' | 'symmetric' | 'blocked' | 'unknown'."""
    servers = (
        ("stun.miwifi.com", 3478),
        ("stun.qq.com", 3478),
        ("stun.cloudflare.com", 3478),
        ("stun.l.google.com", 19302),
    )
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.settimeout(1.2)
        s.bind(("0.0.0.0", 0))
        local_port = s.getsockname()[1]
        local_ip = detect_lan_ipv4()
        results: list[tuple[str, int]] = []
        for h, p in servers:
            res = _stun_mapped_addr(s, h, p)
            if res:
                results.append(res)
                if len(results) >= 2:
                    break
        if not results:
            return "blocked"
        ip1, port1 = results[0]
        if local_ip and ip1 == local_ip and port1 == local_port:
            return "open"
        if len(results) >= 2:
            ip2, port2 = results[1]
            if ip1 == ip2 and port1 == port2:
                return "cone"
            return "symmetric"
        return "unknown"
    except Exception:
        return "unknown"
    finally:
        try:
            s.close()
        except Exception:
            pass


def to_ws_url(server_url: str, path: str = "/lp-tunnel") -> str:
    u = server_url.strip().rstrip("/")
    if u.startswith("https://"):
        return "wss://" + u[len("https://") :] + path
    if u.startswith("http://"):
        return "ws://" + u[len("http://") :] + path
    return "wss://" + u + path


class EmbeddedTunnelClient:
    """Built-in multiplexed WSS reverse tunnel — completely replaces frpc.exe."""

    def __init__(
        self,
        server_url: str,
        join_token: str,
        client_id: str,
        display_name: str,
        local_port: int,
        local_sunshine_port: int = 47990,
        sunshine_user: str = "",
        sunshine_pass: str = "",
        insecure_tls: bool = False,
        disable_system_proxy: bool = True,
        log: Optional[Callable[[str], None]] = None,
        on_status: Optional[Callable[[bool, str], None]] = None,
    ) -> None:
        self.server_url = server_url
        self.join_token = join_token
        self.client_id = client_id
        self.display_name = display_name
        self.local_port = int(local_port)
        self.local_sunshine_port = int(local_sunshine_port)
        self.sunshine_user = sunshine_user
        self.sunshine_pass = sunshine_pass
        self.insecure_tls = insecure_tls
        self.disable_system_proxy = disable_system_proxy
        self._log = log or (lambda _m: None)
        self._on_status = on_status or (lambda _ok, _d: None)

        self._stop_evt = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._connected = False
        self._detail = "未启动"
        self.last_welcome: dict[str, Any] = {}

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def status_detail(self) -> str:
        return self._detail

    def _set_status(self, ok: bool, detail: str) -> None:
        self._connected = ok
        self._detail = detail
        try:
            self._on_status(ok, detail)
        except Exception:
            pass

    def start(self) -> None:
        if self.is_running:
            return
        self._stop_evt.clear()
        self._thread = threading.Thread(target=self._run_thread, name="lp-wss-tunnel", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_evt.set()
        loop = self._loop
        if loop and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(self._cancel_all, loop)
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=4)
        self._thread = None
        self._set_status(False, "已停止")

    @staticmethod
    def _cancel_all(loop: asyncio.AbstractEventLoop) -> None:
        for t in asyncio.all_tasks(loop):
            t.cancel()

    def _run_thread(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        try:
            loop.run_until_complete(self._main_loop())
        except asyncio.CancelledError:
            pass
        finally:
            try:
                pending = asyncio.all_tasks(loop)
                for t in pending:
                    t.cancel()
                if pending:
                    loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
                loop.close()
            except Exception:
                pass
            self._loop = None

    async def _main_loop(self) -> None:
        ws_url = to_ws_url(self.server_url)
        backoff = 2.0

        ssl_ctx: Any = None
        if ws_url.startswith("wss://") and self.insecure_tls:
            ssl_ctx = ssl.create_default_context()
            ssl_ctx.check_hostname = False
            ssl_ctx.verify_mode = ssl.CERT_NONE

        # Remote session (to Hub) and Local session (always bypass proxy for 127.0.0.1!)
        remote_session = aiohttp.ClientSession(trust_env=not self.disable_system_proxy)
        local_session = aiohttp.ClientSession(
            trust_env=False,
            auto_decompress=False,
            cookie_jar=aiohttp.DummyCookieJar(),
        )

        try:
            while not self._stop_evt.is_set():
                self._set_status(False, "连接中...")
                try:
                    async with remote_session.ws_connect(
                        ws_url,
                        headers={"Authorization": f"Bearer {self.join_token}"},
                        ssl=ssl_ctx,
                        heartbeat=20,
                        compress=0,
                        max_msg_size=0,
                        timeout=15,
                    ) as ws:
                        await ws.send_str(
                            json.dumps(
                                {
                                    "type": "hello",
                                    "client_id": self.client_id,
                                    "display_name": self.display_name,
                                    "lan_ip": detect_lan_ipv4(),
                                    "web_port": int(self.local_port),
                                },
                                ensure_ascii=False,
                            )
                        )
                        first = await asyncio.wait_for(ws.receive(), timeout=10)
                        if first.type != WSMsgType.TEXT:
                            raise RuntimeError("握手失败：服务端返回非文本帧")
                        welcome = json.loads(first.data)
                        if welcome.get("type") != "welcome":
                            raise RuntimeError(f"握手被拒绝: {welcome}")

                        self.last_welcome = welcome
                        nid = welcome.get("node_id", "")
                        backoff = 2.0
                        self._set_status(True, f"已连接 ({nid})")
                        self._log(f"内置 WSS 隧道已连接服务端: 节点={nid} ({ws_url})")

                        async def _probe_and_report_nat() -> None:
                            try:
                                nat = await asyncio.to_thread(detect_nat_type)
                                if not ws.closed:
                                    await ws.send_str(json.dumps({"type": "nat_report", "nat_type": nat}))
                            except Exception:
                                pass

                        asyncio.create_task(_probe_and_report_nat())
                        await self._serve_tunnel(ws, local_session)
                except asyncio.CancelledError:
                    break
                except Exception as exc:
                    if self._stop_evt.is_set():
                        break
                    self._set_status(False, f"重连中 ({int(backoff)}s)...")
                    self._log(f"[隧道] 连接断开，{int(backoff)} 秒后自动重连: {exc}")
                    try:
                        await asyncio.sleep(backoff)
                    except asyncio.CancelledError:
                        break
                    backoff = min(backoff * 1.6, 15.0)
        finally:
            self._set_status(False, "已停止")
            await local_session.close()
            await remote_session.close()

    async def _serve_tunnel(
        self, ws: aiohttp.ClientWebSocketResponse, local_session: aiohttp.ClientSession
    ) -> None:
        send_lock = asyncio.Lock()
        http_tasks: dict[str, asyncio.Task[Any]] = {}
        local_ws_map: dict[str, aiohttp.ClientWebSocketResponse] = {}

        async def send_json(obj: dict[str, Any]) -> None:
            async with send_lock:
                await ws.send_str(json.dumps(obj, ensure_ascii=False))

        async def send_bin(data: bytes) -> None:
            async with send_lock:
                await ws.send_bytes(data)

        async def handle_http_req(msg: dict[str, Any]) -> None:
            sid = msg["sid"]
            method = msg["method"]
            path = msg["path"]
            target = msg.get("target", "web")
            body_b64 = msg.get("body_b64", "")
            body = base64.b64decode(body_b64) if body_b64 else None
            if target == "sunshine_auth":
                # Strictly allowlisted authenticated Sunshine API endpoints (gamepad switching & live runtime bitrate)
                base_path = path.split("?", 1)[0]
                if base_path not in ("/api/gamepad/config", "/api/runtime/sessions", "/api/runtime/bitrate"):
                    await send_json({
                        "type": "http_res_head",
                        "sid": sid,
                        "status": 403,
                        "reason": "Forbidden",
                        "headers": [["Content-Type", "application/json"]],
                    })
                    await send_bin(pack_frame(KIND_HTTP_CHUNK, sid, b'{"ok":false,"error":"forbidden_path"}'))
                    await send_json({"type": "http_res_end", "sid": sid})
                    return
                url = f"https://127.0.0.1:{self.local_sunshine_port}{path}"
                headers = {
                    "Host": f"localhost:{self.local_sunshine_port}",
                    "Accept": "application/json",
                }
                if method.upper() in ("POST", "PUT", "PATCH"):
                    headers["Content-Type"] = "application/json"
                if self.sunshine_user:
                    cred = base64.b64encode(f"{self.sunshine_user}:{self.sunshine_pass}".encode("utf-8")).decode("ascii")
                    headers["Authorization"] = f"Basic {cred}"
                req_ssl: Any = False
            elif target == "sunshine":
                url = f"https://127.0.0.1:{self.local_sunshine_port}{path}"
                headers: dict[str, str] = {}
                for k, v in msg.get("headers", []):
                    kl = k.lower()
                    if kl == "host":
                        continue
                    if kl == "origin":
                        headers["Origin"] = f"https://localhost:{self.local_sunshine_port}"
                    elif kl == "referer":
                        headers["Referer"] = f"https://localhost:{self.local_sunshine_port}/"
                    else:
                        headers[k] = v
                headers["Host"] = f"localhost:{self.local_sunshine_port}"
                req_ssl: Any = False
            else:
                url = f"http://127.0.0.1:{self.local_port}{path}"
                headers = {k: v for k, v in msg.get("headers", [])}
                req_ssl = None
            try:
                async with local_session.request(
                    method,
                    url,
                    headers=headers,
                    data=body,
                    allow_redirects=False,
                    ssl=req_ssl,
                    timeout=aiohttp.ClientTimeout(total=None, sock_connect=10, sock_read=3600),
                ) as resp:
                    await send_json(
                        {
                            "type": "http_res_head",
                            "sid": sid,
                            "status": resp.status,
                            "reason": resp.reason or "",
                            "headers": [[k, v] for k, v in resp.headers.items()],
                        }
                    )
                    async for chunk in resp.content.iter_any():
                        await send_bin(pack_frame(KIND_HTTP_CHUNK, sid, chunk))
                    await send_json({"type": "http_res_end", "sid": sid})
            except asyncio.CancelledError:
                pass
            except Exception as exc:
                try:
                    await send_json({"type": "http_res_err", "sid": sid, "error": str(exc)})
                except Exception:
                    pass
            finally:
                http_tasks.pop(sid, None)

        async def handle_ws_open(msg: dict[str, Any]) -> None:
            sid = msg["sid"]
            path = msg["path"]
            target = msg.get("target", "web")
            protocols = msg.get("protocols") or []
            if target == "sunshine":
                url = f"wss://127.0.0.1:{self.local_sunshine_port}{path}"
                headers = {}
                for k, v in msg.get("headers", []):
                    if k.lower() == "origin":
                        headers["Origin"] = f"https://localhost:{self.local_sunshine_port}"
                    elif k.lower() != "host":
                        headers[k] = v
                ws_ssl: Any = False
            else:
                url = f"ws://127.0.0.1:{self.local_port}{path}"
                headers = {k: v for k, v in msg.get("headers", [])}
                ws_ssl = None
            try:
                async with local_session.ws_connect(
                    url, headers=headers, protocols=protocols, ssl=ws_ssl, compress=0, max_msg_size=0, heartbeat=30
                ) as lws:
                    local_ws_map[sid] = lws
                    await send_json({"type": "ws_opened", "sid": sid, "protocol": lws.protocol or ""})
                    async for m in lws:
                        if m.type == WSMsgType.BINARY:
                            await send_bin(pack_frame(KIND_WS_BIN, sid, m.data))
                        elif m.type == WSMsgType.TEXT:
                            await send_bin(pack_frame(KIND_WS_TEXT, sid, m.data.encode("utf-8")))
                        elif m.type in (WSMsgType.CLOSE, WSMsgType.ERROR):
                            break
                    await send_json({"type": "ws_close", "sid": sid})
            except asyncio.CancelledError:
                pass
            except Exception as exc:
                try:
                    await send_json({"type": "ws_err", "sid": sid, "error": str(exc)})
                except Exception:
                    pass
            finally:
                local_ws_map.pop(sid, None)

        try:
            async for msg in ws:
                if self._stop_evt.is_set():
                    break
                if msg.type == WSMsgType.TEXT:
                    try:
                        obj = json.loads(msg.data)
                    except Exception:
                        continue
                    t = obj.get("type")
                    sid = obj.get("sid", "")
                    if t == "http_req":
                        http_tasks[sid] = asyncio.create_task(handle_http_req(obj))
                    elif t == "http_abort":
                        task = http_tasks.pop(sid, None)
                        if task:
                            task.cancel()
                    elif t == "ws_open":
                        asyncio.create_task(handle_ws_open(obj))
                    elif t == "ws_close":
                        lws = local_ws_map.pop(sid, None)
                        if lws:
                            asyncio.create_task(lws.close())
                elif msg.type == WSMsgType.BINARY:
                    try:
                        kind, sid, payload = unpack_frame(msg.data)
                    except Exception:
                        continue
                    lws = local_ws_map.get(sid)
                    if lws and not lws.closed:
                        if kind == KIND_WS_BIN:
                            await lws.send_bytes(payload)
                        elif kind == KIND_WS_TEXT:
                            await lws.send_str(payload.decode("utf-8", errors="replace"))
                elif msg.type in (WSMsgType.CLOSE, WSMsgType.ERROR):
                    break
        finally:
            for t in list(http_tasks.values()):
                t.cancel()
            for lws in list(local_ws_map.values()):
                try:
                    await lws.close()
                except Exception:
                    pass
