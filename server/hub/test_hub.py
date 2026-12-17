from __future__ import annotations

import asyncio
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

tmp = tempfile.mkdtemp(prefix="lphub_test_")
# Intentionally do NOT set ADMIN_USERNAME / ADMIN_PASSWORD / JOIN_TOKEN so first-time /setup is tested!
for k in ("ADMIN_USERNAME", "ADMIN_PASSWORD", "PORTAL_USERNAME", "PORTAL_PASSWORD", "JOIN_TOKEN", "SESSION_SECRET"):
    os.environ.pop(k, None)
os.environ.update(
    {
        "PUBLIC_HOST": "1.2.3.4",
        "TURN_PORT": "3478",
        "TURN_USER": "turnu",
        "TURN_PASS": "turnp",
        "DATA_DIR": tmp,
    }
)

suite_root = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(suite_root / "server" / "hub"))
sys.path.insert(0, str(suite_root / "client"))

import aiohttp
from aiohttp import web
import app as hub_app
from src.tunnel import EmbeddedTunnelClient


_SYNTHETIC_478_JS = (
    'class V{setCanvasSize(t,A){this.canvas&&!this.isTransferred&&(this.canvas.width=t,this.canvas.height=A)}'
    'draw(){this.base.setCanvasSize(r,n),A.clearRect(0,0,r,n),A.drawImage(t,0,0,r,n);'
    'this.base.setCanvasSize(r,n),A.clearRect(0,0,r,n),A.putImageData(t,0,0)}'
    'poll(A){return A>200&&this.decoder.decodeQueueSize>2}'
    'onError(t){var A;this.errored=!0,null===(A=this.logger)||void 0===A||A.debug(`VideoDecoder has an error ${"toString"in t?t.toString():`${t}`}`,{type:"fatal"}),console.error(t)}'
    'reset(){var t;this.translator?this.config&&this.translator.setBaseConfig(this.config):(this.decoder.reset(),this.needsKeyFrame=!0,this.config?this.decoder.configure(this.config):null===(t=this.logger)||void 0===t||t.debug("Failed to configure VideoDecoder because of missing config",{type:"fatal"}))}'
    'idr(){return"pollRequestIdr"in this.base&&"function"==typeof this.base.pollRequestIdr&&this.base.pollRequestIdr(...arguments)&&(t=!0),t&&(this.requestedIdr=!0),t}'
    'cleanup(){if(this.decoder.close(),"cleanup"in this.base&&"function"==typeof this.base.cleanup)return this.base.cleanup(arguments)}'
    'onError2(e){}'
    'onError(e){var t;this.errored=!0,null===(t=this.logger)||void 0===t||t.debug(`AudioDecoder has an error ${"toString"in e?e.toString():`${e}`}`,{type:"fatal"}),console.error(e)}onOutput(e){this.base.submitSample(e)}setup(e){"setup"in this.base&&"function"==typeof this.base.setup&&this.base.setup(e),this.decoder.configure({codec:"opus",numberOfChannels:e.channels,sampleRate:e.sampleRate})}'
    'cleanup(){"cleanup"in this.base&&"function"==typeof this.base.cleanup&&this.base.cleanup(),this.decoder.close()}'
    'onUserInteraction(){if(this.hadUserInteraction=!0,"onUserInteraction"in this.base&&"function"==typeof this.base.onUserInteraction)return this.base.onUserInteraction(...arguments)}}'
)
_SYNTHETIC_STREAM_JS = (
    _SYNTHETIC_478_JS
    + 'function s(){yield this.peer.setRemoteDescription({type:"answer",sdp:e.answerSdp})}'
    + 'class W{onIceCandidate(e){var t;if(!e.candidate)return void(null===(t=this.logger)||void 0===t||t.debug("ice gathering finished"));const n=e.candidate.toJSON().candidate;n&&this.pendingIceCandidates.push(n)}sendIceCandidates(){return Ql(this,void 0,void 0,function*(){var e;this.iceCandidateSendTimer=null,null!=this.iceCandidateSendTimer&&ys().clearTimeout(this.iceCandidateSendTimer);for(const t of this.pendingIceCandidates)null===(e=this.logger)||void 0===e||e.debug(`sending ice candidate: ${t}`);if(this.location&&this.pendingIceCandidates.length>0){const e=this.pendingIceCandidates.map(e=>`a=${e}`).join("\\r\\n");yield cs(this.api,this.location,"PATCH",{noUrlModify:!0,trickleIceSdpFrag:e,response:"ignore"}),this.pendingIceCandidates=[]}"complete"!=this.peer.iceGatheringState&&(this.iceCandidateSendTimer=ys().setTimeout(this.boundSendIceCandidates,2e3))})}}'
    + 'class I{setControlStream(e){this.raiseAllKeys(),this.controlStream=e}'
    + 'sendControllerAdd(e,t,n){this.controlStream?this.controlStream.send(new Mo.ControllerConnect({controllerNumber:e,ty:Co.Unknown,capabilities:n,supportedButtons:t})):d("Wait for the stream to start before adding a controller","error")}}'
    + 'function q(){return yield Promise.all(t),e.h264High8444=!1,e}'
)


async def run_tests() -> None:
    js_hits = {"count": 0}
    zp = suite_root / "client" / "packages" / "moonlight-web-v3.0.2-windows.zip"
    import zipfile
    if zp.is_file():
        raw_478_bytes = zipfile.ZipFile(zp).read("package/static/478.js")
    else:
        raw_478_bytes = _SYNTHETIC_478_JS.encode("utf-8")

    # Mock local moonlight-web servers for admin (19890) and alice (19891)
    async def make_mw(port: int, prefix: str, tag: str) -> web.AppRunner:
        mw = web.Application()
        mw.router.add_get(f"{prefix}/api/ping", lambda r: web.json_response({"from": tag}))
        mw.router.add_get(
            f"{prefix}/",
            lambda r: web.Response(
                text='<html><head><title>Index</title><script src="./lp-overlay/qos_defaults.js?v=30"></script></head><body><div class=settings></div></body></html>',
                content_type="text/html",
            ),
        )
        mw.router.add_get(
            f"{prefix}/stream.html",
            lambda r: web.Response(text="<html><head><title>Stream</title></head><body><script src=stream.js></script></body></html>", content_type="text/html"),
        )
        def _serve_478(_r: web.Request) -> web.Response:
            js_hits["count"] += 1
            return web.Response(body=raw_478_bytes, content_type="application/javascript")
        mw.router.add_get(f"{prefix}/static/478.js", _serve_478)
        mw.router.add_post(f"{prefix}/host/stream/webrtc", lambda r: web.json_response({"sdp": "ok"}))
        runner = web.AppRunner(mw)
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", port).start()
        return runner

    r_mw1 = await make_mw(19890, "/n/admin-pc", "admin-box")
    r_mw2 = await make_mw(19891, "/n/alice-pc", "alice-box")

    hub = hub_app.create_app()
    r_hub = web.AppRunner(hub)
    await r_hub.setup()
    await web.TCPSite(r_hub, "127.0.0.1", 19800).start()
    base = "http://127.0.0.1:19800"

    s_admin = aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True))
    s_alice = aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True))
    s_bob = aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True))

    def fresh_cap(mode: str = "intl") -> dict[str, str]:
        cap = hub["captcha"].create(mode)
        ans = hub["captcha"]._items[cap["id"]]["answers"][0]
        return {"captcha_id": cap["id"], "captcha_answer": ans}

    t_admin = None
    t_alice = None
    try:
        # 0. Fresh server MUST be uninitialized and redirect /, /admin, /lp-auth/login to /setup!
        async with s_admin.get(f"{base}/lp-api/health") as r:
            h = await r.json()
            assert h["ok"] is True and h["initialized"] is False
        for path in ("/", "/admin", "/lp-auth/login", "/lp-auth/register"):
            async with s_admin.get(f"{base}{path}", allow_redirects=False) as r:
                assert r.status == 302 and r.headers["Location"] == "/setup", f"{path} did not redirect to /setup"
        # Verify automatic 4-language detection via Accept-Language + boxed switcher
        for hdr, expected, box in (
            ("zh-CN,zh;q=0.9", "设置管理员账号", ">简<"),
            ("zh-TW,zh;q=0.9", "設定管理員帳號", ">繁<"),
            ("en-US,en;q=0.9", "Create Administrator Account", ">EN<"),
            ("ja-JP,ja;q=0.9", "管理者アカウントを作成", ">日<"),
        ):
            async with s_admin.get(f"{base}/setup", headers={"Accept-Language": hdr}) as r:
                txt = await r.text()
                assert r.status == 200 and expected in txt and box in txt, f"i18n failed for {hdr}"

        # Weak passwords (<8 chars, missing uppercase, missing lowercase) MUST fail with 400 on /setup!
        for bad_pw in ("Ab12345", "alllowercase123", "ALLUPPERCASE123", "12345678"):
            async with s_admin.post(
                f"{base}/setup",
                data={"username": "playadmin", "password": bad_pw, "password2": bad_pw},
                allow_redirects=False,
            ) as r:
                assert r.status == 400, f"Weak setup password {bad_pw!r} was not rejected"

        # Verify live password strength meter renders on /setup
        async with s_admin.get(f"{base}/setup", headers={"Accept-Language": "zh-CN"}) as r:
            stxt = await r.text()
            assert 'id="pwMeter"' in stxt and "密码强度" in stxt

        # Mismatched password fails with 400
        async with s_admin.post(
            f"{base}/setup",
            data={"username": "playadmin", "password": "AdminPassword1", "password2": "wrong"},
            allow_redirects=False,
        ) as r:
            assert r.status == 400

        # Manually create first admin via /setup -> returns one-time join_token & sets session cookie!
        async with s_admin.post(
            f"{base}/setup",
            data={"username": "playadmin", "password": "AdminPassword1", "password2": "AdminPassword1"},
            allow_redirects=False,
        ) as r:
            assert r.status == 200
            setup_html = await r.text()
            m_adm = re.search(r'<div id="tok" class="tok">([a-f0-9]{32})</div>', setup_html)
            assert m_adm, "admin one-time join_token missing on /setup"
            admin_token = m_adm.group(1)

        # After init, /setup is permanently locked (GET -> 302, POST -> 403) and health reports initialized=True!
        async with s_admin.get(f"{base}/lp-api/health") as r:
            assert (await r.json())["initialized"] is True
        async with s_bob.get(f"{base}/setup", allow_redirects=False) as r:
            assert r.status == 302
        async with s_bob.post(
            f"{base}/setup",
            data={"username": "hacker", "password": "HackerPass1", "password2": "HackerPass1"},
            allow_redirects=False,
        ) as r:
            assert r.status == 403

        # 1. Admin creates ONE invite code (already logged in via /setup session cookie!)
        async with s_admin.post(f"{base}/lp-api/admin/invites", json={"note": "for alice"}) as r:
            assert r.status == 200
            inv = await r.json()
            code = inv["code"]
            assert len(code) == 12

        # Verify Geo-split CAPTCHA modes on /lp-auth/captcha/new & /lp-auth/login & /lp-auth/register!
        async with s_bob.get(f"{base}/lp-auth/captcha/new", headers={"X-Forwarded-For": "223.5.5.5"}) as r:
            d_cn = await r.json()
            assert r.status == 200 and d_cn["mode"] == "cn" and "＝" in d_cn["svg"]
        async with s_bob.get(f"{base}/lp-auth/captcha/new", headers={"X-Forwarded-For": "8.8.8.8"}) as r:
            d_intl = await r.json()
            assert r.status == 200 and d_intl["mode"] == "intl" and "<svg" in d_intl["svg"] and "＝" not in d_intl["svg"]
        async with s_bob.get(f"{base}/lp-auth/login", headers={"X-Forwarded-For": "223.5.5.5", "Accept-Language": "zh-CN"}) as r:
            ltxt = await r.text()
            assert r.status == 200 and 'id="capBox"' in ltxt and "输入图片计算结果" in ltxt
        async with s_bob.get(f"{base}/lp-auth/login", headers={"X-Forwarded-For": "8.8.8.8", "Accept-Language": "en-US"}) as r:
            ltxt2 = await r.text()
            assert r.status == 200 and 'id="capBox"' in ltxt2 and "Enter 5 characters" in ltxt2

        # Wrong captcha on /lp-auth/register MUST fail (400) and NOT consume invite code!
        async with s_alice.post(
            f"{base}/lp-auth/register",
            data={"invite_code": code, "username": "alice", "password": "AlicePass1", "password2": "AlicePass1", "captcha_id": d_cn["id"], "captcha_answer": "wrong"},
            allow_redirects=False,
        ) as r:
            assert r.status == 400

        # Weak passwords on /lp-auth/register MUST fail (400) and NOT consume invite code!
        async with s_alice.get(f"{base}/lp-auth/register", headers={"Accept-Language": "en-US"}) as r:
            rtxt = await r.text()
            assert r.status == 200 and 'id="pwMeter"' in rtxt and "Uppercase (A-Z)" in rtxt and 'id="capBox"' in rtxt
        for bad_pw in ("Ab12345", "alicepass", "ALICEPASS", "12345678"):
            async with s_alice.post(
                f"{base}/lp-auth/register",
                data={"invite_code": code, "username": "alice", "password": bad_pw, "password2": bad_pw, **fresh_cap("cn")},
                allow_redirects=False,
            ) as r:
                assert r.status == 400, f"Weak register password {bad_pw!r} was not rejected"

        # 2. Alice registers with that invite code -> receives one-time token page (HTTP 200)
        async with s_alice.post(
            f"{base}/lp-auth/register",
            data={"invite_code": code, "username": "alice", "password": "AlicePass1", "password2": "AlicePass1", **fresh_cap("cn")},
            allow_redirects=False,
        ) as r:
            assert r.status == 200
            once_html = await r.text()
            m = re.search(r'<div id="tok" class="tok">([a-f0-9]{32})</div>', once_html)
            assert m, "alice one-time join_token missing"
            alice_token = m.group(1)
            assert alice_token != admin_token

        # 3. Bob tries to reuse the SAME invite code -> MUST FAIL (400)!
        async with s_bob.post(
            f"{base}/lp-auth/register",
            data={"invite_code": code, "username": "bob", "password": "BobPassword1", "password2": "BobPassword1", **fresh_cap("intl")},
            allow_redirects=False,
        ) as r:
            assert r.status == 400

        # Verify ZERO plaintext secrets on disk in users.json & invites.json!
        users_disk = (Path(tmp) / "users.json").read_text(encoding="utf-8")
        invites_disk = (Path(tmp) / "invites.json").read_text(encoding="utf-8")
        assert alice_token not in users_disk, "plaintext join_token leaked on disk!"
        assert admin_token not in users_disk, "plaintext admin join_token leaked on disk!"
        assert "AlicePass1" not in users_disk and "AdminPassword1" not in users_disk
        assert code not in invites_disk, "plaintext invite code leaked on disk!"

        # 4. Connect Admin's tunnel and Alice's tunnel using their respective personal tokens
        admin_base = Path(tmp) / "client_admin"
        alice_base = Path(tmp) / "client_alice"
        admin_base.mkdir(parents=True, exist_ok=True)
        alice_base.mkdir(parents=True, exist_ok=True)
        t_admin = EmbeddedTunnelClient(base, admin_token, "cid-admin", "admin-pc", 19890, base_dir=admin_base, ota_auto_restart=False)
        t_alice = EmbeddedTunnelClient(base, alice_token, "cid-alice", "alice-pc", 19891, base_dir=alice_base, ota_auto_restart=False)
        t_admin.start()
        t_alice.start()
        for _ in range(40):
            if t_admin.is_connected and t_alice.is_connected:
                break
            await asyncio.sleep(0.1)
        assert t_admin.is_connected and t_alice.is_connected

        # Update Alice's display name to a distinct private name to test admin privacy
        async with s_alice.post(
            f"{base}/lp-api/register",
            json={"client_id": "cid-alice", "display_name": "爱丽丝的私密电脑"},
            headers={"Authorization": f"Bearer {alice_token}"},
        ) as r:
            assert r.status == 200

        # 5. Portal isolation check (includes remote Sunshine settings button for online nodes)
        async with s_admin.get(f"{base}/") as r:
            h = await r.text()
            assert "admin-pc" in h and "/s/admin-pc/config" not in h and "爱丽丝的私密电脑" not in h and "alice-pc" not in h
        async with s_alice.get(f"{base}/") as r:
            h = await r.text()
            assert "爱丽丝的私密电脑" in h and "/s/alice-pc/config" not in h and "admin-pc" not in h

        # 6. Own node works, cross-user access -> 403 Forbidden!
        async with s_alice.get(f"{base}/n/alice-pc/api/ping") as r:
            assert r.status == 200 and (await r.json())["from"] == "alice-box"
        async with s_admin.get(f"{base}/lp-api/nodes/alice-pc/sunshine/coupled") as r:
            assert r.status in (403, 503)
        async with s_admin.post(f"{base}/lp-api/nodes/alice-pc/sunshine/coupled", json={"config": {"max_bitrate": 0}}) as r:
            assert r.status in (403, 503)
        async with s_admin.post(f"{base}/lp-api/nodes/alice-pc/sunshine/stop-session") as r:
            assert r.status in (403, 503)
        async with s_alice.get(f"{base}/lp-api/nodes/alice-pc/lan-info") as r:
            lan_d = await r.json()
            assert r.status == 200 and lan_d["ok"] is True and lan_d["web_port"] == 19891
            assert not str(lan_d["lan_ip"]).startswith("127.")
            if lan_d["lan_ip"]:
                assert lan_d["lan_url"] == f"http://{lan_d['lan_ip']}:19891/n/alice-pc/"
        async with s_admin.get(f"{base}/lp-api/nodes/alice-pc/lan-info") as r:
            assert r.status in (403, 503)

        # 6d. Verify per-account single-stream preemption (new stream succeeds & kicks older stream!)
        async with s_alice.post(f"{base}/n/alice-pc/host/stream/webrtc", json={"sdp": "offer1"}) as r:
            assert r.status == 200
        async with s_alice.post(f"{base}/lp-api/nodes/alice-pc/stream-lease", json={}) as r:
            l1 = await r.json()
            assert r.status == 200 and l1["kicked"] is False and l1["gen"] >= 1
            old_gen = l1["gen"]
        # Starting a 2nd stream on the same account succeeds (200) and preempts the 1st!
        async with s_alice.post(f"{base}/n/alice-pc/host/stream/webrtc", json={"sdp": "offer2"}) as r:
            assert r.status == 200
        assert len(hub["active_streams"]["alice"]) == 1
        # Old stream's lease heartbeat is immediately told kicked=True so it disconnects cleanly without reconnecting
        async with s_alice.post(f"{base}/lp-api/nodes/alice-pc/stream-lease", json={"gen": old_gen}) as r:
            l2 = await r.json()
            assert r.status == 200 and l2["kicked"] is True and l2["gen"] > old_gen
        async with s_alice.post(f"{base}/lp-api/nodes/alice-pc/stream-release") as r:
            assert r.status == 200

        # 6b. Verify real 478.js proxy patching + ETag + 304 zero-tunnel-hit session cache!
        js_hits["count"] = 0
        async with s_alice.get(f"{base}/n/alice-pc/static/478.js") as r:
            assert r.status == 200
            etag_478 = r.headers.get("ETag", "")
            body_478 = await r.text()
            assert etag_478.startswith('"lp17-')
            assert "A>500&&this.decoder.decodeQueueSize>10" in body_478
            assert "this.canvas.width!==t&&(this.canvas.width=t)" in body_478
            assert js_hits["count"] == 1
        async with s_alice.get(f"{base}/n/alice-pc/static/478.js", headers={"If-None-Match": etag_478}) as r:
            assert r.status == 304 and js_hits["count"] == 1
        async with s_alice.get(f"{base}/n/alice-pc/static/478.js") as r:
            assert r.status == 200 and (await r.text()) == body_478 and js_hits["count"] == 1

        # 6c. Verify WS keyframe-safe video queue flush, audio/control preservation, and time-aware metrics!
        alice_sess = hub["tunnels"]["alice-pc"]
        test_q: asyncio.Queue = asyncio.Queue(maxsize=256)
        alice_sess.ws_queues["vtest"] = test_q
        alice_sess.ws_video_sids.add("vtest")
        alice_sess.ws_video_counts["vtest"] = 0
        # Enqueue control(0x00), 14 stale delta video frames(0x01,0x00), audio(0x02)
        alice_sess.dispatch_binary(hub_app.pack_frame(hub_app.KIND_WS_BIN, "vtest", bytes([0, 77])))
        for vi in range(14):
            alice_sess.dispatch_binary(hub_app.pack_frame(hub_app.KIND_WS_BIN, "vtest", bytes([1, 0, vi])))
        alice_sess.dispatch_binary(hub_app.pack_frame(hub_app.KIND_WS_BIN, "vtest", bytes([2, 88])))
        await asyncio.sleep(0.02)
        qm_before = alice_sess.video_queue_metrics()
        assert qm_before["queued_video_packets"] == 14 and qm_before["oldest_video_age_ms"] >= 10
        # Arrival of fresh IDR keyframe (0x01, 0x01) flushes the 14 stale delta frames while preserving control & audio in order!
        alice_sess.dispatch_binary(hub_app.pack_frame(hub_app.KIND_WS_BIN, "vtest", bytes([1, 1, 99])))
        qm_after = alice_sess.video_queue_metrics()
        assert qm_after["queued_video_packets"] == 1 and qm_after["keyframe_flushes"] == 1 and qm_after["dropped_video_packets"] == 14
        drained = []
        while not test_q.empty():
            drained.append(test_q.get_nowait()[1])
        assert drained == [bytes([0, 77]), bytes([2, 88]), bytes([1, 1, 99])], f"Unexpected queue order: {drained}"
        alice_sess.ws_queues.pop("vtest", None)
        alice_sess.ws_video_sids.discard("vtest")
        alice_sess.ws_video_counts.pop("vtest", None)
        alice_sess.ws_video_ts.pop("vtest", None)
        async with s_alice.get(f"{base}/n/admin-pc/api/ping") as r:
            assert r.status == 403
        async with s_alice.get(f"{base}/s/admin-pc/config") as r:
            assert r.status == 403
        async with s_admin.get(f"{base}/n/alice-pc/api/ping") as r:
            assert r.status == 403
        async with s_admin.get(f"{base}/s/alice-pc/config") as r:
            assert r.status == 403
        async with s_alice.post(f"{base}/lp-api/nodes/admin-pc/delete") as r:
            assert r.status == 403
        async with s_alice.get(f"{base}/admin") as r:
            assert r.status == 403

        # 7. Admin panel at /admin shows Alice's stats + used invite preview WITHOUT device nickname!
        # Used invites must NOT appear in the invite list; revoking deletes directly; max 10 active shown!
        async with s_admin.get(f"{base}/admin", headers={"Accept-Language": "zh-CN"}) as r:
            assert r.status == 200
            ah = await r.text()
            assert "alice" in ah and "1 / 1" in ah
            assert inv["code_preview"] in ah  # shown in user table!
            assert "暂无未使用的邀请码" in ah  # used invite NOT shown in invite table!
            assert "爱丽丝的私密电脑" not in ah, "privacy leak: device display_name shown in admin panel!"
            assert code not in ah, "plaintext invite code leaked in admin panel!"

        # Create 12 unused invites -> /admin shows at most 10 rows; revoking 1 deletes it directly from storage!
        created_invs = []
        for idx in range(12):
            async with s_admin.post(f"{base}/lp-api/admin/invites", json={"note": f"n{idx}"}) as r:
                assert r.status == 200
                created_invs.append(await r.json())
        async with s_admin.get(f"{base}/admin", headers={"Accept-Language": "zh-CN"}) as r:
            ah12 = await r.text()
            assert ah12.count("revokeInv(this)") == 10, f"Expected 10 invite rows, got {ah12.count('revokeInv(this)')}"
        victim = created_invs[-1]
        async with s_admin.post(f"{base}/lp-api/admin/invites/{victim['id']}/revoke") as r:
            assert r.status == 200
        assert victim["id"] not in (Path(tmp) / "invites.json").read_text(encoding="utf-8")

        # 8. Alice resets her join token -> old tunnel kicked offline!
        async with s_alice.post(f"{base}/lp-api/me/reset-token") as r:
            assert r.status == 200
            new_tok = (await r.json())["join_token"]
            assert new_tok != alice_token

        # 9. Admin disables Alice -> Alice can no longer log in
        async with s_admin.post(f"{base}/lp-api/admin/users/alice/disable") as r:
            assert r.status == 200
        async with s_alice.post(
            f"{base}/lp-auth/login",
            data={"username": "alice", "password": "AlicePass1", "next": "/", **fresh_cap()},
            allow_redirects=False,
        ) as r:
            assert r.status == 401

        # 10. Test 5-attempt duplicate username warning via web /lp-auth/register -> 5th invalidates invite permanently!
        async with s_admin.post(f"{base}/lp-api/admin/invites", json={"note": "lockout-test"}) as r:
            c2 = (await r.json())["code"]

        # Format error must NOT consume attempts
        async with s_bob.post(
            f"{base}/lp-auth/register",
            data={"invite_code": c2, "username": "坏名字", "password": "ValidPass1", "password2": "ValidPass1", **fresh_cap()},
        ) as r:
            assert r.status == 400

        for i in range(1, 5):
            async with s_bob.post(
                f"{base}/lp-auth/register",
                data={"invite_code": c2, "username": "alice", "password": "ValidPass1", "password2": "ValidPass1", **fresh_cap()},
            ) as r:
                assert r.status == 409

        # 5th duplicate attempt -> 403 exhausted
        async with s_bob.post(
            f"{base}/lp-auth/register",
            data={"invite_code": c2, "username": "alice", "password": "ValidPass1", "password2": "ValidPass1", **fresh_cap()},
        ) as r:
            assert r.status == 403

        # Even with a brand-new unique username, exhausted code c2 must stay rejected!
        async with s_bob.post(
            f"{base}/lp-auth/register",
            data={"invite_code": c2, "username": "charlie", "password": "CharliePass1", "password2": "CharliePass1", **fresh_cap()},
        ) as r:
            assert r.status == 403

        # 11. Client-side /lp-api/activate must NOT exist anymore (404/405); token verification on /lp-api/register works!
        async with s_bob.post(f"{base}/lp-api/activate", json={}) as r:
            assert r.status in (404, 405)

        # Invalid token rejected with 401
        async with s_bob.post(
            f"{base}/lp-api/register",
            json={"client_id": "cid-bad", "display_name": "BadPC", "sync_password": "NewSunshine1"},
            headers={"Authorization": "Bearer invalid-token"},
        ) as r:
            assert r.status == 401

        # 12. Local-Sunshine-first password sync via verified personal join_token!
        # Weak sync_password must be rejected (400) even with valid token
        async with s_admin.post(
            f"{base}/lp-api/register",
            json={"client_id": "cid-admin", "display_name": "admin-pc", "sync_password": "weak"},
            headers={"Authorization": f"Bearer {admin_token}"},
        ) as r:
            assert r.status == 400

        # Valid token + strong local Sunshine password -> server updates portal password (salted scrypt)!
        async with s_admin.post(
            f"{base}/lp-api/register",
            json={"client_id": "cid-admin", "display_name": "admin-pc", "sync_password": "LocalSunPass99"},
            headers={"Authorization": f"Bearer {admin_token}"},
        ) as r:
            assert r.status == 200
            d = await r.json()
            assert d["password_synced"] is True and d["password_in_sync"] is True

        # Re-sending identical password is idempotent (password_synced=False, password_in_sync=True)
        async with s_admin.post(
            f"{base}/lp-api/sync-password",
            json={"sync_password": "LocalSunPass99"},
            headers={"Authorization": f"Bearer {admin_token}"},
        ) as r:
            assert r.status == 200
            d2 = await r.json()
            assert d2["password_synced"] is False and d2["password_in_sync"] is True

        # Verify old password no longer works, wrong captcha blocked (400), new synced Sunshine password logs in cleanly, ZERO plaintext on disk!
        async with s_bob.post(
            f"{base}/lp-auth/login",
            data={"username": "playadmin", "password": "LocalSunPass99", "next": "/", "captcha_id": "bad", "captcha_answer": "bad"},
            allow_redirects=False,
        ) as r:
            assert r.status == 400
        async with s_bob.post(
            f"{base}/lp-auth/login",
            data={"username": "playadmin", "password": "AdminPassword1", "next": "/", **fresh_cap()},
            allow_redirects=False,
        ) as r:
            assert r.status == 401
        cap_once = fresh_cap()
        async with s_bob.post(
            f"{base}/lp-auth/login",
            data={"username": "playadmin", "password": "LocalSunPass99", "next": "/", **cap_once},
            allow_redirects=False,
        ) as r:
            assert r.status == 302
        # Reusing the same captcha_id MUST fail (400)!
        async with s_bob.post(
            f"{base}/lp-auth/login",
            data={"username": "playadmin", "password": "LocalSunPass99", "next": "/", **cap_once},
            allow_redirects=False,
        ) as r:
            assert r.status == 400
        assert "LocalSunPass99" not in (Path(tmp) / "users.json").read_text(encoding="utf-8")

        # 13. Regression checks for upstream JS strict patcher, client plan_reload / backoff, and DB corruption guard!
        from dataclasses import replace
        import inspect
        from storage import HubStore
        from src.config_store import ClientConfig
        from src.installer import patch_moonlight_js_checked
        from src.service_manager import ManagedMoonlightWeb
        from src.service_runner import plan_reload, web_restart_backoff

        if zp.is_file():
            with zipfile.ZipFile(zp) as zf:
                for js_fn in ("stream.js", "478.js"):
                    raw_txt = zf.read(f"package/static/{js_fn}").decode("utf-8")
                    p_txt, miss = patch_moonlight_js_checked(raw_txt, js_fn, strict=True)
                    assert not miss and patch_moonlight_js_checked(p_txt, js_fn, strict=True)[0] == p_txt
        else:
            for js_fn, raw_txt in (("stream.js", _SYNTHETIC_STREAM_JS), ("478.js", _SYNTHETIC_478_JS)):
                p_txt, miss = patch_moonlight_js_checked(raw_txt, js_fn, strict=True)
                assert not miss and patch_moonlight_js_checked(p_txt, js_fn, strict=True)[0] == p_txt

        stop_src = inspect.getsource(ManagedMoonlightWeb.stop)
        assert "sunshinesvc" not in stop_src.lower() and "SUNSHINE_SVC_NAME" not in stop_src

        c0 = ClientConfig(server_url="https://a.example", join_token="t1", web_port=18080, language="zh-CN")
        assert plan_reload(c0, replace(c0, language="ja")) == set()
        assert plan_reload(c0, replace(c0, join_token="t2")) == {"restart_tunnel"}
        assert plan_reload(c0, replace(c0, web_port=18081)) == {"restart_web", "restart_tunnel"}
        c_dir = replace(c0, client_mode="direct")
        assert plan_reload(c0, c_dir) == {"stop_hub_stack"}
        assert plan_reload(c_dir, replace(c_dir, join_token="ignored")) == set()
        assert plan_reload(c_dir, c0) == {"restart_web", "restart_tunnel"}
        assert [web_restart_backoff(k) for k in (1, 2, 3, 6, 8)] == [2.0, 4.0, 8.0, 60.0, 60.0]

        with tempfile.TemporaryDirectory() as bad_dir:
            bp = Path(bad_dir) / "users.json"
            bp.write_text("{corrupted_json", encoding="utf-8")
            raised = False
            try:
                HubStore(Path(bad_dir))
            except RuntimeError:
                raised = True
            assert raised, "Corrupted non-empty Hub DB must raise RuntimeError instead of wiping!"

        # 14. Modular overlay bundle validation + same-account peer distribution & portal version badge!
        from src import __version__ as client_ver
        from src.overlay_bundle import (
            OVERLAY_REV,
            apply_overlay_bundle,
            export_overlay_bundle,
            get_installed_overlay_rev,
            seed_overlay_from_assets,
            validate_overlay_bundle,
        )

        assets_ov = Path(__file__).resolve().parents[2] / "client" / "assets" / "web_overlay"
        with tempfile.TemporaryDirectory() as ov_tmp:
            s_old = Path(ov_tmp) / "old_static"
            s_new = Path(ov_tmp) / "new_static"
            for sd in (s_old, s_new):
                sd.mkdir(parents=True, exist_ok=True)
                (sd / "index.html").write_text("<html><head></head><body>idx</body></html>", encoding="utf-8")
                (sd / "stream.html").write_text("<html><head></head><body>stm</body></html>", encoding="utf-8")

            rev_new = seed_overlay_from_assets(s_new, assets_ov, client_version=client_ver)
            assert rev_new == OVERLAY_REV
            exported = export_overlay_bundle(s_new, client_ver)
            assert exported and validate_overlay_bundle(exported)[0]

            # Tamper check must fail SHA-256 verification
            tampered = dict(exported)
            tampered["files"] = dict(exported["files"])
            tampered["files"]["qos_defaults.js"] = "// tampered"
            assert not validate_overlay_bundle(tampered)[0]

            # Seed old node at r10, then verify live peer sync upgrades old node to OVERLAY_REV
            old_bundle = dict(exported)
            old_bundle["overlay_rev"] = 10
            ok_old, _, r_old = apply_overlay_bundle(s_old, old_bundle, local_client_version=client_ver, upgrade_only=False)
            assert ok_old and r_old == 10

            t_peer_old = EmbeddedTunnelClient(
                server_url=base,
                join_token=admin_token,
                client_id="admin-old-peer",
                display_name="Admin Old PC",
                local_port=19890,
                static_dir=s_old,
            )
            t_peer_new = EmbeddedTunnelClient(
                server_url=base,
                join_token=admin_token,
                client_id="admin-new-peer",
                display_name="Admin New PC",
                local_port=19892,
                static_dir=s_new,
            )
            try:
                t_peer_old.start()
                for _ in range(40):
                    if t_peer_old.is_connected:
                        break
                    await asyncio.sleep(0.1)
                assert t_peer_old.is_connected
                assert get_installed_overlay_rev(s_old) == 10

                t_peer_new.start()
                for _ in range(60):
                    if get_installed_overlay_rev(s_old) == OVERLAY_REV:
                        break
                    await asyncio.sleep(0.1)
                assert get_installed_overlay_rev(s_old) == OVERLAY_REV, "Old same-account PC must auto-upgrade via peer sync!"
                assert f'window.__LP_CLIENT_VERSION__="{client_ver}"' in (s_old / "stream.html").read_text(encoding="utf-8")

                # Portal must show client version & overlay rev badge for Admin's upgraded nodes
                async with s_admin.get(f"{base}/") as r:
                    portal_html = await r.text()
                    assert r.status == 200
                    assert f"v{client_ver} · r{OVERLAY_REV}" in portal_html

                # Legacy node (/n/admin-pc/ with overlay_rev=0) automatically receives peer-cached overlay bridge!
                async with s_admin.get(f"{base}/n/admin-pc/") as r:
                    idx_html = await r.text()
                    assert r.status == 200 and '/lp-assets/qos_defaults.js' in idx_html and '/lp-assets/sunshine_sync.js' in idx_html
                    assert '/lp-assets/stats_hud.js' not in idx_html
                async with s_admin.get(f"{base}/n/admin-pc/stream.html") as r:
                    st_html = await r.text()
                    assert r.status == 200 and '/lp-assets/stats_hud.js' in st_html and '/lp-assets/touch_controls.js' in st_html and '/lp-assets/gyro_motion.js' in st_html
                    assert '/lp-assets/sunshine_sync.js' not in st_html

                # Strict owner isolation: unauthenticated visitor must NOT access Admin's peer-cached overlay via /lp-assets/
                async with aiohttp.ClientSession() as s_anon:
                    async with s_anon.get(f"{base}/lp-assets/qos_defaults.js") as r:
                        assert r.status == 401
                async with s_admin.get(f"{base}/lp-assets/sunshine_sync.js") as r:
                    ss_js = await r.text()
                    assert r.status == 200 and "lp-sun-topbar" in ss_js and "/lp-api/sunshine" in ss_js and "computeConflicts" in ss_js
                async with s_admin.get(f"{base}/lp-assets/qos_defaults.js") as r:
                    qd_js = await r.text()
                    assert r.status == 200 and "lp-back-portal-btn" in qd_js and "lp-client-ver-badge" in qd_js
                async with s_admin.get(f"{base}/lp-assets/stats_hud.js") as r:
                    st_js = await r.text()
                    assert r.status == 200 and "currentRoundTripTime" in st_js and "lp-stats-hud" in st_js
                async with s_admin.get(f"{base}/lp-assets/touch_controls.js") as r:
                    tc_js = await r.text()
                    assert r.status == 200 and "lp-tc-ball" in tc_js and "lp_touch_controls_v3" in tc_js
                async with s_admin.get(f"{base}/lp-assets/plugin_core.js") as r:
                    pc_js = await r.text()
                    assert r.status == 200 and "LumiNoxePlugins" in pc_js and "lp-ui-cursor-open" in pc_js and "lp-sb-ver" in pc_js
                async with s_admin.get(f"{base}/lp-assets/cursor_hide.js") as r:
                    ch_js = await r.text()
                    assert r.status == 200 and "lp-hide-cursor" in ch_js and "lp-ui-cursor-open" in ch_js
                async with s_admin.get(f"{base}/lp-assets/game_mode.js") as r:
                    gm_js = await r.text()
                    assert r.status == 200 and "hiddeninput" in gm_js and "/lp-api/game-mode" in gm_js

                # 15. Core Self-Stream Guard (Remote + Local underlying block)
                from src.tunnel import sdp_contains_own_host_candidate
                own_set = {"127.0.0.1", "::1", "192.168.9.182", "2409:8a00::1234"}
                assert sdp_contains_own_host_candidate("a=candidate:1 1 udp 2122260223 192.168.9.182 54321 typ host", own_set) is True
                assert sdp_contains_own_host_candidate("a=candidate:1 1 udp 2122260223 127.0.0.1 54321 typ host", own_set) is True
                assert sdp_contains_own_host_candidate("a=candidate:1 1 udp 2122260223 2409:8a00::1234 54321 typ host", own_set) is True
                assert sdp_contains_own_host_candidate("a=candidate:1 1 udp 2122260223 192.168.9.200 54321 typ host", own_set) is False
                assert sdp_contains_own_host_candidate("a=candidate:1 1 udp 1686052607 192.168.9.182 54321 typ srflx", own_set) is False

                # Query local loopback bridge /lp-api/self-identity on t_peer_new (port = local_port + 1)
                new_bridge_port = t_peer_new.local_port + 1
                async with aiohttp.ClientSession() as s_probe:
                    async with s_probe.get(f"http://127.0.0.1:{new_bridge_port}/lp-api/self-identity") as r:
                        assert r.status == 200
                        ident = await r.json()
                        assert ident["ok"] is True and ident["is_same_host"] is True
                        assert ident["node_id"] == "admin-new-pc" and ident["self_proof"]

                # Hub must reject forged self_proof with 403
                async with s_admin.post(
                    f"{base}/lp-api/self-guard/bind",
                    json={"node_id": "admin-new-pc", "self_proof": "0" * 64, "bucket": ident["bucket"]},
                ) as r:
                    assert r.status == 403

                # Hub accepts valid cryptographic self_proof and sets HttpOnly lp_self_node cookie
                async with s_admin.post(
                    f"{base}/lp-api/self-guard/bind",
                    json={"node_id": ident["node_id"], "self_proof": ident["self_proof"], "bucket": ident["bucket"]},
                ) as r:
                    assert r.status == 200
                    assert (await r.json())["bound_node"] == "admin-new-pc"

                # Self-stream endpoints on admin-new-pc are HARD-BLOCKED (403) at Hub layer
                async with s_admin.get(f"{base}/n/admin-new-pc/stream.html?lang=zh-CN") as r:
                    blk_html = await r.text()
                    assert r.status == 403 and "admin-new-pc" in blk_html and ("已禁止本机自串流" in blk_html or "Self-Streaming Blocked" in blk_html)
                async with s_admin.post(f"{base}/n/admin-new-pc/api/host/stream/webrtc", data="v=0\r\n") as r:
                    assert r.status == 403
                    assert (await r.json())["error"] == "self_stream_forbidden"
                async with s_admin.get(
                    f"{base}/n/admin-new-pc/api/host/stream/web_socket",
                    headers={"Upgrade": "websocket", "Connection": "Upgrade"},
                ) as r:
                    assert r.status == 403

                # Portal marks admin-new-pc as self-host blocked, while streaming OTHER node (admin-pc) still works!
                async with s_admin.get(f"{base}/?lang=zh-CN") as r:
                    p_html2 = await r.text()
                    assert r.status == 200 and "self-host" in p_html2 and "已禁止自串流" in p_html2
                async with s_admin.get(f"{base}/n/admin-pc/stream.html") as r:
                    assert r.status == 200

                # 16. Game Mode dual-end IME lock API (Hub tunnel + local bridge)
                async with s_admin.post(f"{base}/lp-api/nodes/admin-new-pc/game-mode", json={"enabled": True, "ttl_sec": 20}) as r:
                    assert r.status == 200
                    gm_res = await r.json()
                    assert gm_res["ok"] is True and gm_res["enabled"] is True
                async with s_admin.post(f"{base}/lp-api/nodes/admin-new-pc/game-mode", json={"enabled": False}) as r:
                    assert r.status == 200 and (await r.json())["enabled"] is False
                async with aiohttp.ClientSession() as s_gm:
                    async with s_gm.post(f"http://127.0.0.1:{new_bridge_port}/lp-api/game-mode", json={"enabled": False}) as r:
                        assert r.status == 200 and (await r.json())["ok"] is True

                # 17. Explicit stream-claim takeover: NEW request ALWAYS kicks OLD active stream (zero race!)
                async with s_admin.post(
                    f"{base}/lp-api/nodes/admin-new-pc/stream-claim",
                    json={"tab_id": "tab-old-A", "device_id": "dev-A"},
                ) as r:
                    assert r.status == 200
                    ca = await r.json()
                    assert ca["ok"] is True and ca["gen"] >= 1 and ca["claim_id"]
                async with s_admin.post(
                    f"{base}/lp-api/nodes/admin-new-pc/stream-lease",
                    json={"gen": ca["gen"], "claim_id": ca["claim_id"], "tab_id": "tab-old-A", "device_id": "dev-A"},
                ) as r:
                    la = await r.json()
                    assert la["ok"] is True and la["kicked"] is False

                # Device B clicks Start/Takeover Stream -> bumps gen and binds claim_b immediately
                async with s_admin.post(
                    f"{base}/lp-api/nodes/admin-new-pc/stream-claim",
                    json={"tab_id": "tab-new-B", "device_id": "dev-B"},
                ) as r:
                    assert r.status == 200
                    cb = await r.json()
                    assert cb["ok"] is True and cb["gen"] > ca["gen"] and cb["claim_id"] != ca["claim_id"]
                    assert cb["kicked"] >= 1

                # Race test: OLD stream A heartbeats BEFORE new stream B sends its first lease -> A MUST be kicked!
                async with s_admin.post(
                    f"{base}/lp-api/nodes/admin-new-pc/stream-lease",
                    json={"gen": ca["gen"], "claim_id": ca["claim_id"], "tab_id": "tab-old-A", "device_id": "dev-A"},
                ) as r:
                    la2 = await r.json()
                    assert la2["ok"] is True and la2["kicked"] is True, f"Old stream A must be kicked! {la2}"

                # Kicked old stream A releasing on unload MUST NOT wipe new stream B's slot
                async with s_admin.post(
                    f"{base}/lp-api/nodes/admin-new-pc/stream-release",
                    json={"claim_id": ca["claim_id"], "tab_id": "tab-old-A"},
                ) as r:
                    rel_a = await r.json()
                    assert rel_a["ok"] is True and rel_a["released"] == 0

                # New stream B heartbeats -> MUST remain alive and renewed!
                async with s_admin.post(
                    f"{base}/lp-api/nodes/admin-new-pc/stream-lease",
                    json={"gen": cb["gen"], "claim_id": cb["claim_id"], "tab_id": "tab-new-B", "device_id": "dev-B", "transport": "p2p"},
                ) as r:
                    lb = await r.json()
                    assert lb["ok"] is True and lb["kicked"] is False and lb["renewed"] >= 1, f"New stream B must win! {lb}"

                # 18. Multi-host P2P exemption vs cloud-relay (TURN/WSS) limit!
                # 18a. Two different hosts BOTH using P2P -> BOTH stay alive simultaneously!
                async with s_admin.post(
                    f"{base}/lp-api/nodes/admin-old-pc/stream-claim",
                    json={"tab_id": "tab-old-host", "device_id": "dev-1"},
                ) as r:
                    c_old = await r.json()
                    assert c_old["ok"] is True
                async with s_admin.post(
                    f"{base}/lp-api/nodes/admin-old-pc/stream-lease",
                    json={"gen": c_old["gen"], "claim_id": c_old["claim_id"], "tab_id": "tab-old-host", "device_id": "dev-1", "transport": "p2p"},
                ) as r:
                    assert (await r.json())["kicked"] is False
                # Existing P2P stream on admin-new-pc MUST still be alive too!
                async with s_admin.post(
                    f"{base}/lp-api/nodes/admin-new-pc/stream-lease",
                    json={"gen": cb["gen"], "claim_id": cb["claim_id"], "tab_id": "tab-new-B", "device_id": "dev-B", "transport": "p2p"},
                ) as r:
                    assert (await r.json())["kicked"] is False, "Cross-host P2P streams must coexist!"

                # 18b. admin-old-pc switches to TURN relay while admin-new-pc is P2P -> BOTH stay alive!
                async with s_admin.post(
                    f"{base}/lp-api/nodes/admin-old-pc/stream-lease",
                    json={"gen": c_old["gen"], "claim_id": c_old["claim_id"], "tab_id": "tab-old-host", "device_id": "dev-1", "transport": "relay"},
                ) as r:
                    assert (await r.json())["kicked"] is False
                async with s_admin.post(
                    f"{base}/lp-api/nodes/admin-new-pc/stream-lease",
                    json={"gen": cb["gen"], "claim_id": cb["claim_id"], "tab_id": "tab-new-B", "device_id": "dev-B", "transport": "p2p"},
                ) as r:
                    assert (await r.json())["kicked"] is False, "P2P stream must NOT be kicked by another host's TURN relay!"

                # 18c. Now a NEWER claim on admin-new-pc uses TURN relay -> newer relay wins & kicks older relay on admin-old-pc!
                async with s_admin.post(
                    f"{base}/lp-api/nodes/admin-new-pc/stream-claim",
                    json={"tab_id": "tab-new-relay", "device_id": "dev-2"},
                ) as r:
                    c_new_r = await r.json()
                    assert c_new_r["ok"] is True
                async with s_admin.post(
                    f"{base}/lp-api/nodes/admin-new-pc/stream-lease",
                    json={"gen": c_new_r["gen"], "claim_id": c_new_r["claim_id"], "tab_id": "tab-new-relay", "device_id": "dev-2", "transport": "relay"},
                ) as r:
                    lnr = await r.json()
                    assert lnr["kicked"] is False, f"Newer relay must win: {lnr}"
                async with s_admin.post(
                    f"{base}/lp-api/nodes/admin-old-pc/stream-lease",
                    json={"gen": c_old["gen"], "claim_id": c_old["claim_id"], "tab_id": "tab-old-host", "device_id": "dev-1", "transport": "relay"},
                ) as r:
                    lor = await r.json()
                    assert lor["kicked"] is True and lor.get("reason") == "relay_limit", f"Older relay must be kicked with relay_limit: {lor}"

                # 18d. Fail-closed pending timeout: unverified pending stream aged > 8s is promoted to "relay" and evicted by newer relay!
                async with s_admin.post(
                    f"{base}/lp-api/nodes/admin-old-pc/stream-claim",
                    json={"tab_id": "tab-silent-pending", "device_id": "dev-old"},
                ) as r:
                    c_pend = await r.json()
                    assert c_pend["ok"] is True
                # Age that pending slot past 8s grace window and make its seq older than c_new_r
                for entry in hub["active_streams"]["playadmin"].values():
                    if entry.get("claim_id") == c_pend["claim_id"]:
                        entry["started_at"] -= 15.0
                        entry["seq"] = 0
                async with s_admin.post(
                    f"{base}/lp-api/nodes/admin-old-pc/stream-lease",
                    json={"gen": c_pend["gen"], "claim_id": c_pend["claim_id"], "tab_id": "tab-silent-pending", "device_id": "dev-old"},
                ) as r:
                    lp = await r.json()
                    assert lp["kicked"] is True and lp.get("reason") == "relay_limit", f"Aged unverified pending must be promoted & evicted: {lp}"
            finally:
                t_peer_old.stop()
                t_peer_new.stop()

        # 19. WebRTC Traversal Upgrade: TURN TCP/TURNS Link enrichment, ephemeral HMAC creds, ICE diag API & rich net profile
        from app import _enrich_webrtc_link_headers, _mint_ephemeral_turn_cred
        import app as hub_app_mod

        orig_turns_host = hub_app_mod.TURNS_HOST
        orig_auth_sec = hub_app_mod.TURN_AUTH_SECRET
        try:
            hub_app_mod.TURNS_HOST = "turn.example.test"
            hub_app_mod.TURN_AUTH_SECRET = "unit-test-turn-secret"
            sample_links = [
                ["Link", '<stun:1.2.3.4:43478>; rel="ice-server"'],
                ["Link", '<turn:1.2.3.4:43478?transport=udp>; rel="ice-server"; username="static"; credential="old"'],
            ]
            enriched = _enrich_webrtc_link_headers(sample_links, "playadmin", "admin-pc")
            link_vals = [v for k, v in enriched if k.lower() == "link"]
            assert any("?transport=udp" in v for v in link_vals), link_vals
            assert any("?transport=tcp" in v and "<turn:" in v for v in link_vals), f"Missing TURN TCP: {link_vals}"
            assert any("<turns:turn.example.test:443?transport=tcp>" in v for v in link_vals), f"Missing TURNS: {link_vals}"
            assert all('credential="old"' not in v for v in link_vals), "Ephemeral cred must replace static cred!"
            eph = _mint_ephemeral_turn_cred("playadmin", "admin-pc")
            assert eph and ":playadmin:admin-pc" in eph[0]
        finally:
            hub_app_mod.TURNS_HOST = orig_turns_host
            hub_app_mod.TURN_AUTH_SECRET = orig_auth_sec

        # Rich lan-info & ICE diagnostics POST/GET
        async with s_admin.get(f"{base}/lp-api/nodes/admin-pc/lan-info") as r:
            li = await r.json()
            assert r.status == 200 and li["ok"] is True
            assert "possible_cgnat" in li and "port_mapping" in li and "mapping_behavior" in li
        async with s_admin.post(
            f"{base}/lp-api/nodes/admin-pc/ice-diag",
            json={
                "selected_route": "p2p_ipv6",
                "local_candidate": "host",
                "remote_candidate": "host",
                "protocol": "udp",
                "p2p_strategy": "smart",
                "offer_time_ms": 25,
                "answer_time_ms": 210,
                "ice_connected_ms": 340,
                "first_frame_ms": 480,
                "rtt_ms": 14,
                "candidates_gathered": 6,
                "candidates_sent": 6,
            },
        ) as r:
            d_post = await r.json()
            assert r.status == 200 and d_post["ok"] is True and d_post["count"] == 1
        async with s_admin.get(f"{base}/lp-api/nodes/admin-pc/ice-diag") as r:
            d_get = await r.json()
            assert r.status == 200 and d_get["ok"] is True
            assert d_get["total"] == 1 and d_get["p2p_count"] == 1 and d_get["p2p_rate"] == 1.0
            assert d_get["avg_answer_ms"] == 210 and d_get["avg_first_frame_ms"] == 480 and d_get["avg_rtt_ms"] == 14

        # 20. DCUtR Adaptive Strategy Matrix + Live WSS p2p-probe roundtrip + 3-KPI Duration-Weighted Upgrade Telemetry
        from app import _compute_adaptive_p2p_plan

        sess_admin = hub["tunnels"]["admin-pc"]
        orig_nat, orig_v6, orig_prof = sess_admin.nat_type, sess_admin.has_ipv6, dict(sess_admin.net_profile)
        try:
            # 20a. Dual symmetric without IPv6/mapping -> immediate standard relay (zero wasted wait)
            sess_admin.nat_type = "symmetric"
            sess_admin.has_ipv6 = False
            sess_admin.net_profile = {"ipv6_udp_ok": False, "port_mapping": {"mapping_verified": False}}
            p_sym = _compute_adaptive_p2p_plan(sess_admin, {"browser_nat": "symmetric", "browser_ipv6": False, "browser_udp_ok": True})
            assert p_sym["strategy"] == "standard" and p_sym["prefer"] == "turn_fast" and p_sym["single_sided_turn"] is True

            # 20b. Host has IPv6 + Browser has IPv6 -> p2p_first ipv6_direct
            sess_admin.has_ipv6 = True
            sess_admin.net_profile = {"ipv6_udp_ok": True, "port_mapping": {"mapping_verified": False}}
            p_v6 = _compute_adaptive_p2p_plan(sess_admin, {"browser_nat": "symmetric", "browser_ipv6": True, "browser_udp_ok": True})
            assert p_v6["strategy"] == "p2p_first" and p_v6["prefer"] == "ipv6_direct"

            # 20c. Host has verified UPnP/PCP port mapping vs 4G symmetric browser -> p2p_first port_mapped_ipv4
            sess_admin.has_ipv6 = False
            sess_admin.net_profile = {"ipv6_udp_ok": False, "port_mapping": {"mapping_verified": True, "protocol": "pcp"}}
            p_pm = _compute_adaptive_p2p_plan(sess_admin, {"browser_nat": "symmetric", "browser_ipv6": False, "browser_udp_ok": True})
            assert p_pm["strategy"] == "p2p_first" and p_pm["prefer"] == "port_mapped_ipv4"

            # 20d. Browser UDP blocked -> standard turn_tcp_tls
            p_blk = _compute_adaptive_p2p_plan(sess_admin, {"browser_nat": "blocked", "browser_udp_ok": False})
            assert p_blk["strategy"] == "standard" and p_blk["prefer"] == "turn_tcp_tls"
        finally:
            sess_admin.nat_type, sess_admin.has_ipv6, sess_admin.net_profile = orig_nat, orig_v6, orig_prof

        # 20e. Live POST /p2p-coordinate + Live WSS roundtrip POST /p2p-probe through EmbeddedTunnelClient!
        async with s_admin.post(
            f"{base}/lp-api/nodes/admin-pc/p2p-coordinate",
            json={"browser_nat": "cone", "browser_ipv6": True, "browser_udp_ok": True},
        ) as r:
            coord = await r.json()
            assert r.status == 200 and coord["ok"] is True and "plan" in coord and "host_netcheck" in coord

        probe_offer = (
            "v=0\r\n"
            "o=- 1 2 IN IP4 127.0.0.1\r\n"
            "s=-\r\n"
            "t=0 0\r\n"
            "a=group:BUNDLE 0\r\n"
            "m=application 9 UDP/DTLS/SCTP webrtc-datachannel\r\n"
            "c=IN IP4 0.0.0.0\r\n"
            "a=ice-ufrag:b123\r\n"
            "a=ice-pwd:browserpwd12345678901234\r\n"
            "a=mid:0\r\n"
            "a=sctp-port:5000\r\n"
        )
        async with s_admin.post(
            f"{base}/lp-api/nodes/admin-pc/p2p-probe",
            json={"offer_sdp": probe_offer},
        ) as r:
            pr = await r.json()
            assert r.status == 200 and pr["ok"] is True, f"Live WSS p2p-probe failed: {pr}"
            assert "a=ice-lite" in pr["answer_sdp"] and "a=candidate:" in pr["answer_sdp"]

        # 20f. 3-KPI Duration-Weighted Post-Relay Upgrade Scenario (10s TURN -> 3590s P2P = 99.72% P2P duration ratio!)
        hub["ice_diag"].pop("admin-pc", None)
        async with s_admin.post(
            f"{base}/lp-api/nodes/admin-pc/ice-diag",
            json={
                "session_id": "sess-zt-upgrade-1",
                "initial_route": "turn_udp",
                "final_route": "turn_udp",
                "selected_route": "turn_udp",
                "turn_secs": 10.0,
                "p2p_secs": 0.0,
                "upgrade_probes": 1,
                "upgrade_probe_hits": 1,
                "answer_time_ms": 180,
                "first_frame_ms": 420,
                "rtt_ms": 42,
            },
        ) as r:
            u1 = await r.json()
            assert r.status == 200 and u1["ok"] is True and u1["updated"] is False
        async with s_admin.post(
            f"{base}/lp-api/nodes/admin-pc/ice-diag",
            json={
                "session_id": "sess-zt-upgrade-1",
                "final_route": "p2p_ipv6",
                "selected_route": "p2p_ipv6",
                "turn_secs": 10.0,
                "p2p_secs": 3590.0,
                "upgraded_to_p2p": True,
                "rtt_ms": 16,
            },
        ) as r:
            u2 = await r.json()
            assert r.status == 200 and u2["ok"] is True and u2["updated"] is True and u2["count"] == 1
        async with s_admin.get(f"{base}/lp-api/nodes/admin-pc/ice-diag") as r:
            kpi = await r.json()
            assert r.status == 200 and kpi["ok"] is True
            assert kpi["total"] == 1
            assert kpi["first_p2p_rate"] == 0.0
            assert kpi["final_p2p_rate"] == 1.0
            assert abs(kpi["p2p_duration_ratio"] - 0.9972) < 0.0005, f"Bad ratio: {kpi}"
            assert kpi["upgrades_completed"] == 1 and kpi["upgrade_probes_succeeded"] == 1

        # 21. Layer 2/3 Network Quality Diagnostics APIs (/net-diag/ping, /download, /report) & Owner Isolation
        async with s_admin.get(f"{base}/lp-api/nodes/admin-pc/net-diag/ping") as r:
            p_res = await r.json()
            assert r.status == 200 and p_res["ok"] is True and isinstance(p_res["ts_ms"], int)
            assert "no-store" in r.headers.get("Cache-Control", "")
        async with s_alice.get(f"{base}/lp-api/nodes/admin-pc/net-diag/ping") as r:
            assert r.status in (401, 403, 503), f"Cross-user net-diag ping must be denied, got {r.status}"
        async with s_admin.get(f"{base}/lp-api/nodes/admin-pc/net-diag/download?bytes=131072") as r:
            dl_bytes = await r.read()
            assert r.status == 200 and len(dl_bytes) == 131072
            assert r.headers.get("Content-Encoding") == "identity"
        async with s_admin.post(
            f"{base}/lp-api/nodes/admin-pc/net-diag/report",
            json={
                "https_mbps": 85.4,
                "udp_mbps": 5.2,
                "idle_rtt_ms": 24,
                "loaded_rtt_ms": 38,
                "bufferbloat_ms": 14,
                "bottleneck": "udp_throttled",
                "recommended_kbps": 4000,
                "stepped_results": [
                    {"target_mbps": 2, "actual_mbps": 1.98, "loss_pct": 0.0, "rtt_ms": 22},
                    {"target_mbps": 5, "actual_mbps": 4.91, "loss_pct": 0.2, "rtt_ms": 23},
                    {"target_mbps": 10, "actual_mbps": 5.03, "loss_pct": 24.0, "rtt_ms": 25},
                ],
            },
        ) as r:
            rep = await r.json()
            assert r.status == 200 and rep["ok"] is True and rep["report"]["bottleneck"] == "udp_throttled"
        async with s_admin.get(f"{base}/lp-api/nodes/admin-pc/ice-diag") as r:
            d2 = await r.json()
            assert r.status == 200 and d2["latest_net_diag"]["https_mbps"] == 85.4
            assert len(d2["latest_net_diag"]["stepped_results"]) == 3

        # 22. A/B Dual-Slot Safe Incremental Client OTA Sync (/lp-api/ota/status, /lp-api/ota/upload, live WSS push & account cache)
        import json as _json
        from src import ota_updater as _ota_mod

        async with aiohttp.ClientSession() as s_anon:
            async with s_anon.get(f"{base}/lp-api/ota/status") as r:
                assert r.status == 401, f"expected 401 for unauth ota/status, got {r.status}"
            async with s_anon.post(f"{base}/lp-api/ota/upload", json={}) as r:
                assert r.status == 401, f"expected 401 for unauth ota/upload, got {r.status}"

        # Wait briefly for initial hello -> ota_export_req -> account cache of rev 1
        for _ in range(40):
            async with s_admin.get(f"{base}/lp-api/ota/status") as r:
                ost = await r.json()
            if r.status == 200 and ost.get("cached_ota_rev", 0) >= 1:
                break
            await asyncio.sleep(0.1)
        assert ost["ok"] is True and ost["cached_ota_rev"] >= 1, f"Initial peer OTA cache failed: {ost}"
        assert any(n["node_id"] == "admin-pc" and n["ota_rev"] >= 1 for n in ost["online_nodes"])

        # Tampered OTA upload must be rejected (400)
        next_ota_rev = _ota_mod.OTA_PATCH_REV + 1
        bundle_r2 = _ota_mod.export_client_ota_bundle(suite_root / "client", client_version="1.0.99-ota", ota_rev=next_ota_rev)
        assert bundle_r2 is not None
        tampered_ota = _json.loads(_json.dumps(bundle_r2))
        tampered_ota["payload_sha256"] = "0" * 64
        async with s_admin.post(f"{base}/lp-api/ota/upload", json=tampered_ota) as r:
            assert r.status == 400

        # Valid OTA upload (next_ota_rev) caches on Hub & pushes over live WSS to admin-pc -> stages slot_a!
        async with s_admin.post(f"{base}/lp-api/ota/upload", json=bundle_r2) as r:
            up = await r.json()
            assert r.status == 200 and up["ok"] is True and up["ota_rev"] == next_ota_rev and up["pushed_nodes"] == 1, f"OTA upload failed: {up}"

        admin_ota_state = admin_base / ".ota" / "state.json"
        for _ in range(80):
            if admin_ota_state.is_file():
                st_a = _json.loads(admin_ota_state.read_text(encoding="utf-8"))
                if int(st_a.get("pending_rev") or 0) == next_ota_rev:
                    break
            await asyncio.sleep(0.15)
        assert admin_ota_state.is_file(), "admin-pc did not write .ota/state.json after live WSS ota_sync_push"
        st_a = _json.loads(admin_ota_state.read_text(encoding="utf-8"))
        assert st_a["pending_slot"] == "slot_a" and st_a["pending_rev"] == next_ota_rev
        assert (admin_base / ".ota" / "slot_a" / "src" / "tunnel.py").is_file()

        # Alice's node MUST NOT receive admin's OTA upload (account isolation)
        assert not (alice_base / ".ota" / "state.json").is_file(), "Cross-account OTA leak!"

        # Newly connecting same-account peer (admin-pc2) automatically pulls next_ota_rev from Hub cache!
        admin2_base = Path(tmp) / "client_admin2"
        admin2_base.mkdir(parents=True, exist_ok=True)
        t_admin2 = EmbeddedTunnelClient(base, admin_token, "cid-admin2", "admin-pc2", 19892, base_dir=admin2_base, ota_auto_restart=False)
        t_admin2.start()
        try:
            admin2_state = admin2_base / ".ota" / "state.json"
            for _ in range(80):
                if admin2_state.is_file():
                    st_a2 = _json.loads(admin2_state.read_text(encoding="utf-8"))
                    if int(st_a2.get("pending_rev") or 0) == next_ota_rev:
                        break
                await asyncio.sleep(0.15)
            assert admin2_state.is_file(), "admin-pc2 did not auto-pull next_ota_rev from account cache"
            st_a2 = _json.loads(admin2_state.read_text(encoding="utf-8"))
            assert st_a2["pending_slot"] == "slot_a" and st_a2["pending_rev"] == next_ota_rev

            # 23. NAT 0-7 /net-diag + Real Dual-EmbeddedTunnelClient LAN Helper Aggressive P2P Punch Test!
            async with s_alice.get(f"{base}/lp-api/nodes/admin-pc/net-diag") as r_iso1:
                assert r_iso1.status in (401, 403), f"Cross-user net-diag must be denied, got {r_iso1.status}"
            async with s_alice.post(f"{base}/lp-api/nodes/admin-pc/helper-punch-test") as r_iso2:
                assert r_iso2.status in (401, 403), f"Cross-user helper-punch-test must be denied, got {r_iso2.status}"
            async with s_admin.get(f"{base}/lp-api/nodes/admin-pc/net-diag") as r_nd:
                nd_j = await r_nd.json()
                assert r_nd.status == 200 and nd_j["ok"] is True, f"net-diag failed: {nd_j}"
                assert nd_j["lan_helper"]["available"] is True, f"Expected admin-pc2 as LAN helper: {nd_j}"
            async with s_admin.post(f"{base}/lp-api/nodes/admin-pc/helper-punch-test") as r_hp:
                hp_j = await r_hp.json()
                assert r_hp.status == 200 and hp_j["ok"] is True and hp_j["method"] != "failed", f"helper-punch-test failed: {hp_j}"
                print(f"[test_hub] Live Dual-Client Helper Punch OK: {hp_j['method']} ({hp_j['elapsed_ms']}ms, sockets={hp_j['sockets_opened']})")

            # 24. X-LP-Local-Helper proxy/dual-stack bypass + Asymmetric NAT 3 (Cone) <-> NAT 4 (Symmetric) Birthday Punch
            # Even when viewer X-Forwarded-For differs completely from Helper's tunnel IP (e.g. proxy or IPv6 vs IPv4),
            # explicit X-LP-Local-Helper header must still select admin-pc2 cleanly (and reject cross-user/self).
            async with s_admin.get(
                f"{base}/lp-api/nodes/admin-pc/net-diag",
                headers={"X-Forwarded-For": "203.0.113.99", "X-LP-Local-Helper": "admin-pc2"},
            ) as r_lh:
                lh_j = await r_lh.json()
                assert r_lh.status == 200 and lh_j["ok"] is True
                assert lh_j["lan_helper"]["available"] is True and lh_j["lan_helper"]["helper_node_id"] == "admin-pc2", f"X-LP-Local-Helper failed: {lh_j}"
            async with s_admin.get(
                f"{base}/lp-api/nodes/admin-pc/net-diag",
                headers={"X-Forwarded-For": "203.0.113.99", "X-LP-Local-Helper": "admin-pc"},
            ) as r_self_lh:
                slh_j = await r_self_lh.json()
                assert r_self_lh.status == 200 and slh_j["lan_helper"]["available"] is False, "Target host must never be selected as its own helper"

            # Verify asymmetric NAT 3 (strict APDF Cone, scanner) <-> NAT 4 (Symmetric random, opener) via live loopback NAT 3 APDF relay!
            import select as _sel, socket as _sock, threading as _thr
            from src import net_traversal as _nt_mod

            sec_hex = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
            h_sess = _nt_mod._AggressivePunchSession("nat34-test", "host", sec_hex, max_birthday_sockets=256)
            b_sess = _nt_mod._AggressivePunchSession("nat34-test", "helper", sec_hex, max_birthday_sockets=256)
            # Strict Port-Restricted Cone (NAT 3 APDF) wrapper directly on h_sess._v4_sock:
            # - Outbound sendto((ip, port)): records `port` in allowed_src_ports and sends via real UDP socket.
            # - Inbound recvfrom(): reads from real UDP socket and DROPS any packet whose src port is NOT in allowed_src_ports!
            allowed_src_ports: set[int] = set()
            dropped_by_apdf = [0]
            orig_h_sock = h_sess._v4_sock
            nat3_wan_port = h_sess.v4_local_port

            class _Nat3ApdfSock:
                def __init__(self, inner: _sock.socket) -> None:
                    self._inner = inner
                def fileno(self) -> int:
                    return self._inner.fileno()
                def sendto(self, data: bytes, addr: tuple) -> int:
                    allowed_src_ports.add(int(addr[1]))
                    return self._inner.sendto(data, addr)
                def recvfrom(self, bufsize: int):
                    while True:
                        pkt, src = self._inner.recvfrom(bufsize)
                        if int(src[1]) in allowed_src_ports:
                            return pkt, src
                        dropped_by_apdf[0] += 1
                def setsockopt(self, *a, **kw):
                    return self._inner.setsockopt(*a, **kw)
                def close(self):
                    return self._inner.close()

            h_sess._v4_sock = _Nat3ApdfSock(orig_h_sock)  # type: ignore[assignment]
            try:
                # Stage 1/2 MUST fail: host is told bogus peer port 1025 (simulating NAT 4 changing port per destination)
                h_sess.pub_ip, h_sess.pub_port = "127.0.0.1", nat3_wan_port
                b_sess.pub_ip, b_sess.pub_port = "127.0.0.1", 1025
                if h_sess._v6_sock:
                    h_sess._v6_sock.close(); h_sess._v6_sock = None
                if b_sess._v6_sock:
                    b_sess._v6_sock.close(); b_sess._v6_sock = None
                res_box: dict[str, dict] = {}
                done_evt = asyncio.Event()
                loop_cur = asyncio.get_running_loop()

                def _cb(role_k: str):
                    def _inner(d: dict):
                        res_box[role_k] = d
                        if len(res_box) >= 2:
                            loop_cur.call_soon_threadsafe(done_evt.set)
                    return _inner

                # Host is NAT 3 (Cone, scanner); Helper is NAT 4 (Symmetric random, opener -> aims all 256 sockets at nat3_wan_port!)
                h_sess.start_go(
                    {
                        "lan_ip": "", "v4_local_port": 0,
                        "pub_ip": "127.0.0.1", "pub_port": 1025,
                        "port_stride": -15000, "port_allocation": "random",
                        "self_nat_type": "cone", "self_nat_level": 3,
                        "peer_nat_type": "symmetric", "peer_nat_level": 4,
                    },
                    on_result=_cb("host"),
                    timeout_secs=3.0,
                )
                b_sess.start_go(
                    {
                        "lan_ip": "", "v4_local_port": 0,
                        "pub_ip": "127.0.0.1", "pub_port": nat3_wan_port,
                        "port_stride": 0, "port_allocation": "stable_mapped",
                        "self_nat_type": "symmetric", "self_nat_level": 4,
                        "peer_nat_type": "cone", "peer_nat_level": 3,
                    },
                    on_result=_cb("helper"),
                    timeout_secs=3.0,
                )
                await asyncio.wait_for(done_evt.wait(), timeout=4.2)
                assert res_box["host"]["ok"] is True and res_box["helper"]["ok"] is True, f"Asymmetric NAT 3/4 punch failed: {res_box}"
                assert res_box["host"]["bday_role"] == "scanner" and res_box["helper"]["bday_role"] == "opener", f"Wrong roles: {res_box}"
                assert res_box["host"]["method"] == "birthday_collision" and res_box["helper"]["method"] == "birthday_collision", f"Expected birthday_collision: {res_box}"
                assert dropped_by_apdf[0] > 0, "NAT 3 APDF simulator should have dropped Stage 1/unmatched packets"
                print(
                    f"[test_hub] Strict NAT 3(APDF)<->NAT 4 Birthday Punch OK: "
                    f"host({res_box['host']['bday_role']}, probes={res_box['host']['probes_sent']}) <-> "
                    f"helper({res_box['helper']['bday_role']}, socks={res_box['helper']['sockets_opened']}), "
                    f"apdf_drops={dropped_by_apdf[0]}, elapsed={res_box['helper']['elapsed_ms']}ms"
                )

                # 25. Helper anti-STUN-hijack media peer locking + txid-routed STUN responses + 0% RTP burst loss
                import struct as _st25
                from src import net_traversal as _nt
                mw_sock = _sock.socket(_sock.AF_INET, _sock.SOCK_DGRAM)
                mw_sock.bind(("127.0.0.1", 0))
                mw_sock.settimeout(1.5)
                mw_port = int(mw_sock.getsockname()[1])
                browser_a = _sock.socket(_sock.AF_INET, _sock.SOCK_DGRAM)
                browser_a.bind(("127.0.0.1", 0))
                browser_a.settimeout(1.5)
                browser_a_port = int(browser_a.getsockname()[1])
                browser_b = _sock.socket(_sock.AF_INET, _sock.SOCK_DGRAM)
                browser_b.bind(("127.0.0.1", 0))
                browser_b.settimeout(1.5)
                browser_b_port = int(browser_b.getsockname()[1])
                try:
                    h_sess.bind_webrtc("127.0.0.1", mw_port, answer_ice_pwd="anspwd1234", offer_ice_pwd="offpwd1234")
                    b_sess.bind_webrtc(answer_ice_pwd="anspwd1234", offer_ice_pwd="offpwd1234")
                    hlp_addr = ("127.0.0.1", b_sess.helper_lan_port)

                    # Browser A sends active RTCP/media packet -> locks Helper's media peer to Browser A
                    rtcp_pkt = b"\x80\xc8\x00\x06" + b"\x11" * 24
                    browser_a.sendto(rtcp_pkt, hlp_addr)
                    got_rtcp, mw_src = mw_sock.recvfrom(4096)
                    assert got_rtcp == rtcp_pkt, f"RTCP mismatch: got={got_rtcp!r} expected={rtcp_pkt!r}"

                    # Browser B (backup ICE candidate) sends STUN Binding Request (no USE-CANDIDATE)
                    txid_b = b"TXIDBACKUP01"
                    stun_req_b = _st25.pack("!HHI12s", 0x0001, 0, _nt.STUN_MAGIC_COOKIE, txid_b)
                    browser_b.sendto(stun_req_b, hlp_addr)
                    got_stun_req, _ = mw_sock.recvfrom(4096)
                    assert got_stun_req == stun_req_b
                    assert b_sess.stun_hijacks_blocked >= 1, f"Expected backup STUN hijack blocked, got {b_sess.stun_hijacks_blocked}"
                    assert b_sess._browser_peer == ("127.0.0.1", browser_a_port), f"Media peer hijacked: {b_sess._browser_peer}"

                    # Host sends back STUN 0x0101 response for txid_b + 40 x 1200B video RTP packets!
                    xport = mw_port ^ (_nt.STUN_MAGIC_COOKIE >> 16)
                    xip = _st25.unpack("!I", _sock.inet_aton("127.0.0.1"))[0] ^ _nt.STUN_MAGIC_COOKIE
                    xma_attr = _st25.pack("!HHBBHI", 0x0020, 8, 0, 0x01, xport, xip)
                    stun_resp_b = _st25.pack("!HHI12s", 0x0101, len(xma_attr), _nt.STUN_MAGIC_COOKIE, txid_b) + xma_attr
                    mw_sock.sendto(stun_resp_b, mw_src)
                    for seq_i in range(40):
                        rtp_pkt = _st25.pack("!BBH", 0x80, 0x60, seq_i) + (b"\xAB" * 1196)
                        mw_sock.sendto(rtp_pkt, mw_src)

                    # Browser B must receive its STUN 0x0101 reply (and NO video RTP!)
                    got_b_resp, _ = browser_b.recvfrom(4096)
                    assert got_b_resp[0:2] == b"\x01\x01" and got_b_resp[8:20] == txid_b, "STUN 0x0101 not routed to Browser B"

                    # Browser A must receive all 40/40 video RTP packets with 0% loss!
                    got_seqs = set()
                    for _ in range(40):
                        rp, _ = browser_a.recvfrom(4096)
                        assert rp[0:2] == b"\x80\x60" and len(rp) == 1200
                        got_seqs.add(_st25.unpack("!H", rp[2:4])[0])
                    assert len(got_seqs) == 40, f"Expected 40/40 RTP packets at Browser A, got {len(got_seqs)}"

                    # Verify Browser B receives zero leaked RTP packets
                    browser_b.settimeout(0.08)
                    try:
                        leaked, _ = browser_b.recvfrom(4096)
                        raise AssertionError(f"Video RTP leaked to non-nominated Browser B: len={len(leaked)}")
                    except _sock.timeout:
                        pass

                    # Now Browser B sends STUN Binding Request WITH USE-CANDIDATE (0x0025) -> legitimate nomination switch!
                    use_cand_attr = _st25.pack("!HH", 0x0025, 0)
                    stun_nom_b = _st25.pack("!HHI12s", 0x0001, len(use_cand_attr), _nt.STUN_MAGIC_COOKIE, b"TXIDNOMINAT2") + use_cand_attr
                    browser_b.sendto(stun_nom_b, hlp_addr)
                    mw_sock.recvfrom(4096)
                    assert b_sess._browser_peer == ("127.0.0.1", browser_b_port), f"USE-CANDIDATE switch failed: {b_sess._browser_peer}"
                    rtp_after = _st25.pack("!BBH", 0x80, 0x60, 999) + (b"\xCD" * 100)
                    mw_sock.sendto(rtp_after, mw_src)
                    browser_b.settimeout(1.5)
                    got_after, _ = browser_b.recvfrom(4096)
                    assert got_after == rtp_after, "Post-USE-CANDIDATE RTP did not route to Browser B"
                    print(
                        f"[test_hub] Anti-STUN-Hijack & RTP Burst OK: 40/40 RTP (0% loss), "
                        f"hijacks_blocked={b_sess.stun_hijacks_blocked}, paced_yields={h_sess.paced_yields}"
                    )
                finally:
                    mw_sock.close()
                    browser_a.close()
                    browser_b.close()
            finally:
                h_sess.close()
                b_sess.close()
        finally:
            t_admin2.stop()

        print("ALL LUMINOXE TOKEN-ONLY CLIENT, WEB INVITE, STREAMING, OTA & 4-LANG TESTS PASSED!")
    finally:
        if t_admin:
            t_admin.stop()
        if t_alice:
            t_alice.stop()
        await s_admin.close()
        await s_alice.close()
        await s_bob.close()
        await r_hub.cleanup()
        await r_mw1.cleanup()
        await r_mw2.cleanup()


if __name__ == "__main__":
    try:
        asyncio.run(run_tests())
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
