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


async def run_tests() -> None:
    js_hits = {"count": 0}
    zp = suite_root / "client" / "packages" / "moonlight-web-v3.0.2-windows.zip"
    import zipfile
    raw_478_bytes = zipfile.ZipFile(zp).read("package/static/478.js")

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
        t_admin = EmbeddedTunnelClient(base, admin_token, "cid-admin", "admin-pc", 19890)
        t_alice = EmbeddedTunnelClient(base, alice_token, "cid-alice", "alice-pc", 19891)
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

        with zipfile.ZipFile(zp) as zf:
            for js_fn in ("stream.js", "478.js"):
                raw_txt = zf.read(f"package/static/{js_fn}").decode("utf-8")
                p_txt, miss = patch_moonlight_js_checked(raw_txt, js_fn, strict=True)
                assert not miss and patch_moonlight_js_checked(p_txt, js_fn, strict=True)[0] == p_txt

        stop_src = inspect.getsource(ManagedMoonlightWeb.stop)
        assert "sunshinesvc" not in stop_src.lower() and "SUNSHINE_SVC_NAME" not in stop_src

        c0 = ClientConfig(server_url="https://a.example", join_token="t1", web_port=18080, language="zh-CN")
        assert plan_reload(c0, replace(c0, language="ja")) == set()
        assert plan_reload(c0, replace(c0, join_token="t2")) == {"restart_tunnel"}
        assert plan_reload(c0, replace(c0, web_port=18081)) == {"restart_web", "restart_tunnel"}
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

        print("ALL LUMINOXE TOKEN-ONLY CLIENT, WEB INVITE, STREAMING & 4-LANG TESTS PASSED!")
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
