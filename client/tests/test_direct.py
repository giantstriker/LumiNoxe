import asyncio
import contextlib
import json
import os
import socket
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import aiohttp
from aiohttp import web
from cryptography.exceptions import InvalidSignature
from src.direct import auth, bootstrap, desktop, gateway, overlay, session, transport


def setUpModule():
    if os.name == 'nt':
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


class Direct(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        asyncio.get_running_loop().set_debug(False)
        self.host = dict(key=auth.identity())
        self.phone = auth.import_ticket(auth.issue(self.host, 'phone'))

    def test_token(self):
        secret = self.phone['secret']
        self.host['phone']['pub'] = auth.public(self.phone['key'])
        now = int(time.time()) // 30
        for offset in (-2, 0, 2):
            code = auth.token(secret, now + offset)
            auth.check_phone(self.host, code, now)
            with self.assertRaises(PermissionError):
                auth.check_phone(self.host, code, now)
        with self.assertRaises(PermissionError):
            auth.check_phone(self.host, auth.token(secret, now-3), now)
        self.assertNotEqual(bootstrap.config(secret, bucket=1), bootstrap.config(secret, bucket=2))
        self.assertIn(b'no_tun = true', bootstrap.config(secret, 12345))

    async def test_signed_incremental_update(self):
        from src.overlay_bundle import seed_overlay_from_assets
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            source = Path(__file__).resolve().parents[1] / 'assets/web_overlay'
            (root/'index.html').write_text('<head></head>')
            seed_overlay_from_assets(root, source)
            assets = gateway.Assets(root, self.host['key'])
            offer = overlay.Offer(source, self.phone['key'])
            manifest, sig = json.loads(offer.signed)
            revision = manifest['overlay_rev'] + 1
            manifest['overlay_rev'] = revision
            changed = 'direct_shim.js'
            offer.files[changed] += b'\n// update'
            item = next(m for m in manifest['modules'] if m['file'] == changed)
            item.update(sha256=gateway.digest(offer.files[changed]), size=len(offer.files[changed]))
            calls = []

            async def exchange(link, request, limit):
                import zlib
                if request == b'OVERLAY':
                    return offer.signed
                name = request.split()[1].decode()
                calls.append(name)
                return zlib.compress(offer.files[name])

            async def upgrade():
                await overlay.upgrade(None, auth.public(self.phone['key']), revision, assets,
                                      root, self.host['key'], lambda _: None)

            with patch.object(gateway, 'exchange', exchange):
                offer.signed = auth.canonical([manifest, sig])
                with self.assertRaises(InvalidSignature):
                    await upgrade()
                offer.signed = auth.canonical([manifest, auth.sign(self.phone['key'],manifest)])
                original = offer.files[changed]
                offer.files[changed] = b'tamper'
                with self.assertRaises(ValueError):
                    await upgrade()
                self.assertLess(assets.manifest['overlay_rev'], revision)
                calls.clear()
                offer.files[changed] = original
                await upgrade()
                await upgrade()
                self.assertEqual(calls,[changed])
                self.assertEqual(assets.manifest['overlay_rev'], revision)
                self.assertEqual((root/'lp-overlay'/changed).read_bytes(),original)

    async def test_pinned_key_and_ticket_expiry(self):
        async def attempt(profile):
            status = asyncio.get_running_loop().create_future()

            async def accept(reader, writer):
                try:
                    await auth.accept(reader,writer,self.host,{},lambda _:None)
                    status.set_result(True)
                except (PermissionError, InvalidSignature):
                    status.set_result(False)
                finally:
                    writer.close()

            server = await asyncio.start_server(accept,'127.0.0.1',0)
            async with server:
                reader,writer = await asyncio.open_connection(*server.sockets[0].getsockname())
                try:
                    with contextlib.suppress(ConnectionError):
                        await auth.connect(reader,writer,profile,{})
                    return await asyncio.wait_for(status,1)
                finally:
                    writer.close()
        self.assertIn('推荐更改为更短时间', dict(auth.TICKET_TTL_CHOICES)[auth.DEFAULT_TICKET_TTL])
        default_ttl_host = dict(key=auth.identity())
        auth.issue(default_ttl_host, 'pc')
        delta = default_ttl_host['pc']['expires'] - time.time()
        self.assertTrue(7 * 86400 - 15 <= delta <= 7 * 86400 + 5)

        short_host = dict(key=auth.identity())
        auth.issue(short_host, 'pc', ttl=600)
        short_delta = short_host['pc']['expires'] - time.time()
        self.assertTrue(585 <= short_delta <= 605)

        self.host['phone']['expires'] = 0
        self.assertFalse(await attempt(self.phone))
        self.host['phone']['expires'] = time.time()+600
        self.assertTrue(await attempt(self.phone))
        self.assertFalse(await attempt(dict(self.phone,key=auth.identity())))

    async def test_bridge_is_private(self):
        import sys
        if sys.platform != 'win32':
            self.skipTest('Windows bridge')
        from src.tunnel import EmbeddedTunnelClient
        bridge = EmbeddedTunnelClient('', '', '', 'Direct', 48080)
        async with aiohttp.ClientSession() as http:
            runner = await bridge._start_lan_sunshine_bridge(http, 0, direct=True)
            self.addAsyncCleanup(runner.cleanup)
            self.addCleanup(bridge._gyro_bridge.stop)
            self.assertEqual(len(runner.addresses), 1)
            self.assertEqual(runner.addresses[0][0], '127.0.0.1')
            url = 'http://127.0.0.1:%d/lp-api/self-identity' % runner.addresses[0][1]
            self.assertEqual((await http.get(url)).status,403)
            response = await http.get(url,headers={'X-LNX-Bridge':bridge._self_guard_secret})
            self.assertEqual(response.status,200)

    async def test_timeout(self):
        sockets, info = transport.prepare(False)
        info['addresses'] = []
        link = transport.Link(b'a'*32, False)
        start = time.monotonic()
        with self.assertRaisesRegex(ConnectionError, 'P2P'):
            await link.punch(sockets, info, False)
        self.assertTrue(link.closed.is_set())
        self.assertLess(time.monotonic() - start, 3.3)

    async def test_end_to_end(self):
        async def echo(request):
            if request.path.endswith('ws'):
                ws = web.WebSocketResponse()
                await ws.prepare(request)
                async for message in ws:
                    await ws.send_bytes(message.data)
                return ws
            return web.Response(body=await request.read())

        app = web.Application()
        app.router.add_route('*', '/{tail:.*}', echo)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, '127.0.0.1', 0)
        await site.start()
        self.addAsyncCleanup(runner.cleanup)
        port = site._server.sockets[0].getsockname()[1]
        with tempfile.TemporaryDirectory() as d, patch.object(bootstrap, 'discover', return_value='127.0.0.1'), \
                patch.object(transport.nat, 'detect_lan_ipv4', return_value='127.0.0.1'):
            root = Path(d)
            (root/'lp-overlay').mkdir()
            (root/'lp-overlay/manifest.json').write_text('{"overlay_rev":111}')
            (root/'index.html').write_text('<head></head>Direct')
            assets = gateway.Assets(root, self.host['key'])
            host = session.Host(self.host, lambda _: None,
                lambda s: gateway.serve(s, assets, port, port), None, print)
            listener = await asyncio.start_server(lambda r,w: host.handle(r,w,False), '127.0.0.1', 0)
            self.addCleanup(listener.close)
            with patch.object(bootstrap, 'PORT', listener.sockets[0].getsockname()[1]):
                async def start(profile, code=''):
                    future = asyncio.get_running_loop().create_future()
                    task = asyncio.create_task(session.join(profile, root/'cache', bootstrap.EasyTier(),
                        print, future.set_result, code, lambda _: True))
                    self.addAsyncCleanup(cancel, task)
                    done, _ = await asyncio.wait([future, task], timeout=6, return_when=asyncio.FIRST_COMPLETED)
                    if task in done:
                        await task
                    return task, future.result()

                phone, url = await start(self.phone)
                async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True),
                                                  timeout=aiohttp.ClientTimeout(total=5)) as client:
                    response = await client.get(url)
                    self.assertIn('__LNX_DIRECT_PORTS__', await response.text())
                    origin = str(response.url.origin())
                    self.assertEqual((await client.get(origin, headers={'Origin':'https://example.org'})).status, 403)
                    body = b'data' * 50000
                    link = host.active['phone']
                    original = link.emit
                    lost = []
                    def drop(kind, *args):
                        if kind == transport.DATA and not lost:
                            lost.append(1)
                        else:
                            original(kind, *args)
                    link.emit = drop
                    response = await client.post(origin+'/api/test', data=body)
                    self.assertEqual(len(await response.read()), len(body))
                    self.assertTrue(lost)
                    async with client.ws_connect(origin+'/lp-api/gyro/ws') as ws:
                        await ws.send_bytes(b'gyro')
                        self.assertEqual(await ws.receive_bytes(timeout=2), b'gyro')
                pc = auth.import_ticket(auth.issue(self.host, 'pc'))
                first, _ = await start(pc, auth.token(self.phone['secret']))
                await cancel(first)
                await start(pc)
                self.assertEqual(set(host.active), {'phone','pc'})

    def test_isolated_foundation_sunshine_config(self):
        import io
        import sys
        import zipfile
        from unittest.mock import patch as sync_patch
        from src import installer
        from src.config_store import ClientConfig
        from src.service_manager import ManagedSunshine, get_sunshine_ports

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, 'w') as zf:
                zf.writestr('Sunshine/sunshine.exe', b'MZ')
                zf.writestr('Sunshine/assets/apps.json', b'{}')
            zpath = root / 'sun.zip'
            zpath.write_bytes(buf.getvalue())
            sun_dir = root / '.runtime' / 'sunshine'
            installer.extract_sunshine_archive(zpath, sun_dir)
            self.assertTrue((sun_dir / 'sunshine.exe').is_file())
            self.assertTrue((sun_dir / 'assets' / 'apps.json').is_file())

            cfg = ClientConfig(install_dir=str(root), register_autostart=False)
            logs = []
            with sync_patch.object(installer, 'is_sunshine_port_block_free', side_effect=lambda p: p >= 48219), \
                    sync_patch.object(installer, 'find_free_sunshine_port_block', return_value=48219):
                port = installer.ensure_direct_sunshine_config(cfg, logs.append)
            self.assertEqual(port, 48219)
            self.assertEqual(get_sunshine_ports(cfg), (48219, 48220))
            conf_txt = cfg.sunshine_conf().read_text(encoding='utf-8')
            self.assertIn('port = 48219', conf_txt)
            self.assertIn('upnp = disabled', conf_txt)

            mgr = ManagedSunshine(direct=True)
            if sys.platform == 'win32':
                with sync_patch('src.service_manager.is_sunshine_service_installed', side_effect=AssertionError('must not query SunshineService')), \
                        sync_patch('src.service_manager.process_running', side_effect=AssertionError('must not query global sunshine.exe')):
                    mgr.stop(cfg, logs.append)

    async def test_ipv6_punch_and_selector_policy(self):
        if os.name == 'nt':
            self.assertIsInstance(asyncio.get_running_loop(), asyncio.SelectorEventLoop)
            fake_ui = unittest.mock.MagicMock()
            with patch.object(desktop, 'Desktop', return_value=fake_ui):
                desktop.launch()
                self.assertIsInstance(asyncio.get_event_loop_policy(), asyncio.WindowsSelectorEventLoopPolicy)
                fake_ui.run_mainloop.assert_called_once()
        v6s = transport.nat.get_global_ipv6_addresses()
        ip = v6s[0] if v6s else '::1'
        wan = bool(v6s)
        s1 = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
        s2 = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
        s1.bind(('::', 0))
        s2.bind(('::', 0))
        p1, p2 = s1.getsockname()[1], s2.getsockname()[1]
        key = os.urandom(32)
        host = transport.Link(key, True)
        client = transport.Link(key, False)
        try:
            await asyncio.gather(
                host.punch({6: s1}, {'addresses': [[ip, p2]], 'nat': 0, 'stride': 0}, wan, local_nat=0),
                client.punch({6: s2}, {'addresses': [[ip, p1]], 'nat': 0, 'stride': 0}, wan, local_nat=0),
            )
            self.assertTrue(host.connected.is_set() and client.connected.is_set())
        finally:
            host.close()
            client.close()

    async def test_host_media_lan_target_and_overlay_guards(self):
        lan_ip = transport.nat.detect_lan_ipv4()
        key = os.urandom(32)
        with patch.object(transport.nat, 'detect_lan_ipv4', return_value=transport.LOOP):
            a, local = transport.prepare(False)
            b, remote = transport.prepare(False)
        host = transport.Link(key, True)
        client = transport.Link(key, False)
        server = None
        browser = None
        try:
            await asyncio.gather(host.punch(a, remote, False), client.punch(b, local, False))
            with patch.object(transport.nat, 'detect_lan_ipv4', return_value=lan_ip):
                await host.bind_media()
            ports = await client.bind_media()
            received = asyncio.get_running_loop().create_future()
            reply_seen = asyncio.get_running_loop().create_future()

            def on_server(udp, data, addr):
                if not received.done():
                    received.set_result((data, addr))
                udp.sendto(b'PONG', addr)

            def on_browser(udp, data, addr):
                if data == b'PONG' and not reply_seen.done():
                    reply_seen.set_result(addr)

            bind_ip = lan_ip or transport.LOOP
            test_port = None
            for cand in range(48550, 48566):
                try:
                    server, _ = await asyncio.get_running_loop().create_datagram_endpoint(
                        lambda: transport.Endpoint(on_server), local_addr=(bind_ip, cand))
                    test_port = cand
                    break
                except OSError:
                    continue
            self.assertIsNotNone(test_port)
            browser, _ = await asyncio.get_running_loop().create_datagram_endpoint(
                lambda: transport.Endpoint(on_browser), local_addr=(transport.LOOP, 0))
            stun = b'\x00\x01\x00\x00' + transport.nat.STUN_MAGIC_BYTES + os.urandom(12)
            browser.sendto(stun, (transport.LOOP, ports[test_port]))
            got_data, _ = await asyncio.wait_for(received, 2)
            self.assertEqual(got_data, stun)
            await asyncio.wait_for(reply_seen, 2)
            self.assertEqual(host.media[test_port][1], (bind_ip, test_port))
        finally:
            if server:
                server.close()
            if browser:
                browser.close()
            host.close()
            client.close()
        overlay_dir = Path(__file__).resolve().parent.parent / 'assets' / 'web_overlay'
        self.assertIn('window.__LNX_DIRECT_PORTS__', (overlay_dir / 'qos_defaults.js').read_text(encoding='utf-8'))
        self.assertIn('strip444Offer', (overlay_dir / 'direct_shim.js').read_text(encoding='utf-8'))

    async def test_stable_bucket_and_tier_respawn(self):
        secret = self.phone['secret']
        with patch.object(bootstrap.time, 'time', return_value=299.9):
            c1 = bootstrap.config(secret)
        with patch.object(bootstrap.time, 'time', return_value=300.1):
            c2 = bootstrap.config(secret)
        self.assertEqual(c1, c2)

        tiers = []

        class FakeTier:
            def __init__(self):
                self.up = True
                self.closed = False
                tiers.append(self)

            def start(self, _cfg):
                pass

            def alive(self):
                return self.up

            def close(self):
                self.closed = True

        h = session.Host(self.host, lambda _: None, lambda _s: None, FakeTier, lambda _m: None)
        with patch.object(bootstrap, 'PORT', 0), \
                patch.object(session.nat, 'detect_lan_ipv4', return_value='127.0.0.1'):
            task = asyncio.create_task(h.run(True))
            try:
                for _ in range(30):
                    if len(tiers) >= 1:
                        break
                    await asyncio.sleep(.05)
                self.assertEqual(len(tiers), 1)
                tiers[0].up = False
                for _ in range(30):
                    if len(tiers) >= 2:
                        break
                    await asyncio.sleep(.1)
                self.assertGreaterEqual(len(tiers), 2)
                self.assertTrue(tiers[0].closed)
            finally:
                await cancel(task)

    async def test_peer_parse_and_coarse_filter(self):
        srv = await asyncio.start_server(lambda _r, w: w.close(), '127.0.0.1', 0)
        try:
            open_port = srv.sockets[0].getsockname()[1]
            with socket.socket() as probe:
                probe.bind(('127.0.0.1', 0))
                closed_port = probe.getsockname()[1]
            raw = f'''
            # comment line
            127.0.0.1:{open_port}
            tcp://127.0.0.1:{open_port}
            tcp://127.0.0.1:{closed_port}, bad://nope
            '''
            parsed = bootstrap.parse_peers(raw)
            self.assertEqual(parsed, [f'tcp://127.0.0.1:{open_port}', f'tcp://127.0.0.1:{closed_port}'])
            nfkc = bootstrap.parse_peers(f'１２７．０．０．１：{open_port}\nｔｃｐ：／／１２７．０．０．１：{closed_port}')
            self.assertEqual(nfkc, [f'tcp://127.0.0.1:{open_port}', f'tcp://127.0.0.1:{closed_port}'])
            reachable, results = bootstrap.filter_reachable_peers(parsed, timeout=0.4)
            self.assertEqual(reachable, [f'tcp://127.0.0.1:{open_port}'])
            self.assertEqual(len(results), 2)
        finally:
            srv.close()
            await srv.wait_closed()

    def test_installer_upgrade_overwrite_and_uninstall(self):
        import io
        import sys
        import zipfile
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        import direct_setup

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            target = root / 'LumiNoxe-Direct'
            p1 = root / 'p1.zip'
            with zipfile.ZipFile(p1, 'w') as zf:
                zf.writestr('LumiNoxeClient.exe', b'MZ-v1')
                zf.writestr('uninstall.exe', b'MZ-uninst-v1')
                zf.writestr('stale_old.txt', b'old')
            exe1 = direct_setup.install(p1, target, allow_upgrade=True, register_system=False)
            self.assertEqual(exe1.read_bytes(), b'MZ-v1')
            self.assertTrue((target / 'uninstall.exe').is_file())
            self.assertTrue((target / 'unistall.exe').is_file())
            self.assertTrue((target / 'stale_old.txt').is_file())

            # Upgrade overwrite in same directory replaces stale files cleanly
            p2 = root / 'p2.zip'
            with zipfile.ZipFile(p2, 'w') as zf:
                zf.writestr('LumiNoxeClient.exe', b'MZ-v2')
                zf.writestr('uninstall.exe', b'MZ-uninst-v2')
            exe2 = direct_setup.install(p2, target, allow_upgrade=True, register_system=False)
            self.assertEqual(exe2.read_bytes(), b'MZ-v2')
            self.assertEqual((target / 'uninstall.exe').read_bytes(), b'MZ-uninst-v2')
            self.assertFalse((target / 'stale_old.txt').exists())

            # Unrelated non-empty folder is still protected unless force_overwrite=True
            unrelated = root / 'OtherDir'
            unrelated.mkdir()
            (unrelated / 'notes.txt').write_text('keep', encoding='utf-8')
            with self.assertRaises(FileExistsError):
                direct_setup.install(p2, unrelated, allow_upgrade=True, register_system=False)

            direct_setup.uninstall_dir(target, remove_user_data=False, register_system=False, spawn_self_delete=False)
            self.assertFalse(target.exists())

    def test_desktop_claude_ui_smoke(self):
        with tempfile.TemporaryDirectory() as d:
            fake_root = Path(d)
            with patch.object(desktop, 'ROOT', fake_root), \
                    patch.object(desktop, 'STATE', fake_root / 'profile.dpapi'), \
                    patch.object(desktop.Desktop, 'rescan_peers', lambda _self: None):
                ui = desktop.Desktop()
                try:
                    ui.root.withdraw()
                    self.assertEqual(ui.version_lbl.cget('text'), 'v2026.12.17')
                    ui._switch_mode('remote')
                    ui._switch_mode('host')
                    ui.probe_results = [('tcp://183.230.36.171:11010', 42), ('tcp://127.0.0.1:19999', None)]
                    ui._refresh_et_card()
                    self.assertIn('已剔除 1 个不可达节点', ui.et_summary.get())
                    self.assertIn(ui.host_id, ui.pc_id_var.get())
                    ui.apply_local_rename('测试主机-Alpha', ts=123456, push_peers=False)
                    self.assertEqual(ui.pc_name_var.get(), '测试主机-Alpha')
                    ui.root.update_idletasks()
                    # Verify cards inside mode_host (topo + 4 steps) and compact mode_remote (connectable hosts + add/code + launch)
                    ys = [c.winfo_y() for c in ui.mode_host.winfo_children()]
                    self.assertEqual(len(ys), 5)
                    self.assertEqual(ys, sorted(ys))
                    self.assertEqual(len(ui.mode_remote.winfo_children()), 3)
                    self.assertIs(ui.topo_card.master, ui.mode_host)
                    # Connectable remote P2P hosts: <=6 render as small PC icon tiles; >6 spill into three-dot dropdown; right-click can delete
                    rem_a = auth.import_ticket(auth.issue(dict(key=auth.identity(), name='HomePC'), 'pc'))
                    rem_b = auth.import_ticket(auth.issue(dict(key=auth.identity(), name='LabPC'), 'pc'))
                    ui._store_remote(rem_a)
                    ui._store_remote(rem_b)
                    ui.remote_lan_ips[rem_a['host']] = '192.168.1.50'
                    ui._refresh_remote_hosts()
                    self.assertEqual(len(ui.remote_hosts_list.winfo_children()), 2)
                    self.assertEqual(ui.remote_more_btn.winfo_manager(), '')
                    self.assertEqual(ui.state['remote']['host'], rem_b['host'])
                    with patch.object(ui, 'start_remote') as mock_sr:
                        ui.connect_remote_host(rem_a['host'])
                        self.assertEqual(ui.state['remote']['host'], rem_a['host'])
                        mock_sr.assert_called_once()

                    # Add 5 more (total 7 > 6): grid caps at 6 small-PC tiles and reveals three-dot overflow menu
                    extras = []
                    for i in range(5):
                        r = auth.import_ticket(auth.issue(dict(key=auth.identity(), name=f'Node-{i+3}'), 'pc'))
                        extras.append(r)
                        ui._store_remote(r)
                    ui._refresh_remote_hosts()
                    self.assertEqual(len(ui._get_remotes()), 7)
                    self.assertEqual(len(ui.remote_hosts_list.winfo_children()), 6)
                    self.assertNotEqual(ui.remote_more_btn.winfo_manager(), '')

                    # Delete one host (7 -> 6): three-dot overflow disappears and all 6 tiles remain visible
                    with patch.object(desktop.messagebox, 'askyesno', return_value=True):
                        ui.remove_remote_host(extras[-1]['host'])
                    self.assertEqual(len(ui._get_remotes()), 6)
                    self.assertEqual(len(ui.remote_hosts_list.winfo_children()), 6)
                    self.assertEqual(ui.remote_more_btn.winfo_manager(), '')
                    # Verify QR pairing window auto-closes immediately once phone pub is persisted
                    ui.issue('phone')
                    self.assertIn('phone', ui._qr_popups)
                    self.assertTrue(ui._qr_popups['phone'].winfo_exists())
                    ui.state['phone']['pub'] = auth.public(auth.identity())
                    ui._on_state_persisted(ui.state)
                    ui.root.update()
                    self.assertNotIn('phone', ui._qr_popups)
                    self.assertEqual(ui.peer_badge._text, '已授权配对')
                finally:
                    ui.running = False
                    ui.root.destroy()

    async def test_multi_host_mobile_client_isolation(self):
        from src.direct import mobile
        h2 = dict(key=auth.identity())
        p1 = json.loads(mobile.bind(auth.issue(self.host, 'phone')))
        p2 = json.loads(mobile.bind(auth.issue(h2, 'phone')))
        self.assertNotEqual(p1['host'], p2['host'])
        # Confirm per-host code() derives distinct TOTP tokens cleanly
        self.assertNotEqual(mobile.code(json.dumps(p1)), mobile.code(json.dumps(p2)))
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            (base / 'overlay').mkdir()
            (base / 'overlay' / 'manifest.json').write_text('{"overlay_rev":114}', encoding='utf-8')
            web_cache = base / 'web'
            calls = []
            async def fake_join(profile, cache_dir, _tier, _status, _conn, approve=None, peer=(), overlay_root=None, **_kw):
                calls.append((profile['host'], Path(cache_dir), Path(overlay_root)))
                await asyncio.sleep(0.02)
            ui = unittest.mock.MagicMock()
            with patch.object(mobile.session, 'join', fake_join):
                c1 = mobile.Client(json.dumps(p1), str(web_cache), '', ui, json.dumps([]))
                c2 = mobile.Client(json.dumps(p2), str(web_cache), '', ui, json.dumps([]))
                for _ in range(40):
                    if len(calls) >= 2:
                        break
                    await asyncio.sleep(0.02)
                c1.stop()
                c2.stop()
            self.assertEqual(len(calls), 2)
            self.assertNotEqual(calls[0][1], calls[1][1])
            self.assertNotEqual(calls[0][2], calls[1][2])
            self.assertTrue((calls[0][2] / 'manifest.json').is_file())
            self.assertTrue((calls[1][2] / 'manifest.json').is_file())

    async def test_bidirectional_device_rename_sync(self):
        self.host['name'] = 'Study-PC'
        self.host['name_ts'] = 100
        phone = auth.import_ticket(auth.issue(self.host, 'phone'))
        self.assertEqual(phone.get('name'), 'Study-PC')
        self.assertEqual(auth.host_code(phone['host']), auth.host_code(auth.public(self.host['key'])))

        with tempfile.TemporaryDirectory() as d, patch.object(bootstrap, 'discover', return_value='127.0.0.1'), \
                patch.object(transport.nat, 'detect_lan_ipv4', return_value='127.0.0.1'):
            root = Path(d)
            (root / 'lp-overlay').mkdir()
            (root / 'lp-overlay/manifest.json').write_text('{"overlay_rev":114}')
            (root / 'index.html').write_text('<head></head>Direct')
            assets = gateway.Assets(root, self.host['key'])

            host_events = []
            phone_events = []
            h = None
            def serve(stream):
                return gateway.serve(stream, assets, 1, 1, on_rename=lambda n, t: h.apply_name(n, t))
            h = session.Host(self.host, lambda _: None, serve, None, lambda _m: None,
                             on_rename=lambda n, t: host_events.append((n, t)))
            listener = await asyncio.start_server(lambda r, w: h.handle(r, w, False), '127.0.0.1', 0)
            self.addCleanup(listener.close)
            with patch.object(bootstrap, 'PORT', listener.sockets[0].getsockname()[1]):
                link_holder = {}
                url_fut = asyncio.get_running_loop().create_future()
                task = asyncio.create_task(session.join(
                    phone, root / 'cache', bootstrap.EasyTier(), lambda _m: None, url_fut.set_result,
                    on_rename=lambda n, t: phone_events.append((n, t)),
                    link_cb=lambda lnk: link_holder.setdefault('link', lnk),
                ))
                self.addAsyncCleanup(cancel, task)
                await asyncio.wait_for(url_fut, 5)
                # Host received initial name sync at handshake
                self.assertEqual(phone.get('name'), 'Study-PC')
                # 1. Host renames -> Phone receives live update
                await h.apply_name('LivingRoom-PC', 200)
                self.assertEqual(self.host['name'], 'LivingRoom-PC')
                self.assertEqual(phone.get('name'), 'LivingRoom-PC')
                self.assertIn(('LivingRoom-PC', 200), phone_events)
                # 2. Phone renames -> Host receives live update
                resp = await gateway.exchange(link_holder['link'], b'RENAME ' + auth.canonical({'name': 'Phone-Named-PC', 'ts': 300}), 256)
                self.assertEqual(resp.strip(), b'OK')
                self.assertEqual(self.host['name'], 'Phone-Named-PC')
                self.assertIn(('Phone-Named-PC', 300), host_events)

    def test_pc_remote_dynamic_code_and_chromium_launch(self):
        # 1. Verify local Chromium detection & --app launch
        with patch.object(desktop.subprocess, 'Popen') as fake_popen:
            found = desktop.find_chromium_executable()
            if os.name == 'nt':
                self.assertIsNotNone(found)
            msgs = []
            launched = desktop.open_chromium_client('http://127.0.0.1:43210/open/tok', notify=msgs.append)
            if found:
                self.assertEqual(launched, found)
                fake_popen.assert_called_once()
                self.assertEqual(fake_popen.call_args[0][0], [found, '--app=http://127.0.0.1:43210/open/tok'])
                self.assertTrue(any('已建立 P2P 直连' in m for m in msgs))

        # 2. Verify Desktop.issue('pc') preserves running host & start_remote cleans formatted dynamic code
        with tempfile.TemporaryDirectory() as d:
            fake_root = Path(d)
            with patch.object(desktop, 'ROOT', fake_root), \
                    patch.object(desktop, 'STATE', fake_root / 'profile.dpapi'), \
                    patch.object(desktop.Desktop, 'rescan_peers', lambda _self: None):
                ui = desktop.Desktop()
                try:
                    ui.root.withdraw()
                    ui.user.set('admin')
                    ui.password.set('Pass1234')
                    fake_task = unittest.mock.MagicMock()
                    ui.task = fake_task
                    ui.host_wanted = True
                    # Default TTL preset is 7 days; switching to 10 minutes applies cleanly on issue()
                    self.assertEqual(ui.selected_ticket_ttl(), 7 * 86400)
                    ui.ticket_ttl_var.set(dict(auth.TICKET_TTL_CHOICES)[600])
                    ui._save_ticket_ttl()
                    # Issuing PC token must NOT stop/kill the active host task
                    ui.issue('pc')
                    self.assertEqual(ui.state['ticket_ttl'], 600)
                    self.assertLess(ui.state['pc']['expires'] - time.time(), 610)
                    self.assertIs(ui.task, fake_task)
                    self.assertTrue(ui.host_wanted)
                    fake_task.cancel.assert_not_called()

                    # Unbound ticket / phone QR pasted as PC ticket gives visible status + warning
                    ui.task = None
                    with patch.object(desktop.messagebox, 'showwarning') as warn_mock:
                        ui.ticket.set('')
                        ui.start_remote()
                        self.assertIn('尚未绑定远端被控主机', ui.status.get())
                        warn_mock.assert_called_once()

                        warn_mock.reset_mock()
                        phone_t = auth.issue(ui.state, 'phone')
                        ui.ticket.set(phone_t)
                        ui.start_remote()
                        self.assertIn('移动端二维码凭据', ui.status.get())
                        warn_mock.assert_called_once()

                    # Valid PC ticket while host auto-started stops host and queues remote_pending_start
                    ui.state['phone']['pub'] = auth.public(auth.identity())
                    pc_t = auth.issue(ui.state, 'pc')
                    ui.ticket.set(pc_t)
                    ui.code.set('12345678')
                    ui.task = fake_task
                    ui.host_wanted = True
                    ui.start_remote()
                    self.assertTrue(ui.remote_pending_start)
                    self.assertFalse(ui.host_wanted)
                    fake_task.cancel.assert_called_once()

                    # Valid PC ticket + formatted 8-digit dynamic code ('1234 · 5678') triggers clean join
                    ui.task = None
                    ui.remote_pending_start = False
                    ui.ticket.set(pc_t)
                    ui.code.set('１２３４ · ５６７８')
                    captured = {}
                    async def fake_join(profile, cache, _tier, _notify, _ready, code='', **_kw):
                        captured['role'] = profile['role']
                        captured['code'] = code
                    loop = asyncio.new_event_loop()
                    try:
                        with patch.object(desktop.bootstrap, 'filter_reachable_peers', return_value=([], [])), \
                                patch.object(desktop.session, 'join', fake_join):
                            async def drive():
                                ui.start_remote()
                                if ui.task:
                                    await ui.task
                            loop.run_until_complete(drive())
                    finally:
                        loop.close()
                    self.assertEqual(captured.get('role'), 'pc')
                    self.assertEqual(captured.get('code'), '12345678')
                finally:
                    ui.running = False
                    ui.root.destroy()

    def test_ota_bundle_export_validate_and_slot_finder(self):
        import importlib.util
        import sys
        client_dir = Path(__file__).resolve().parent.parent
        sys.path.insert(0, str(client_dir))
        import run as run_mod
        from src import ota_updater

        bundle = ota_updater.export_client_ota_bundle(client_dir, '1.0.0', ota_rev=99)
        self.assertIsNotNone(bundle)
        ok, err, files_map = ota_updater.validate_client_ota_bundle(bundle)
        self.assertTrue(ok, err)
        self.assertIn('src/direct/desktop.py', files_map)
        self.assertIn('src/direct/session.py', files_map)
        self.assertIn('src/ota_updater.py', files_map)
        self.assertIn('assets/web_overlay/qos_defaults.js', files_map)

        with tempfile.TemporaryDirectory() as d:
            slot_dir = Path(d) / 'slot_a'
            for rel, txt in files_map.items():
                dest = slot_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(txt, encoding='utf-8')
            finder = run_mod._OtaSrcFinder(slot_dir)
            spec_pkg = finder.find_spec('src.direct', None)
            self.assertIsNotNone(spec_pkg)
            self.assertEqual(spec_pkg.origin, str(slot_dir / 'src' / 'direct' / '__init__.py'))
            self.assertEqual(spec_pkg.submodule_search_locations, [str(slot_dir / 'src' / 'direct')])
            spec_mod = finder.find_spec('src.direct.overlay', None)
            self.assertIsNotNone(spec_mod)
            self.assertEqual(spec_mod.origin, str(slot_dir / 'src' / 'direct' / 'overlay.py'))

        # Unmocked real stage + --self-test --ota-probe-dir + slot activation + health confirmation
        with tempfile.TemporaryDirectory() as d2:
            fake_base = Path(d2)
            ok_s, det_s, rev_s = ota_updater.stage_and_activate_ota_bundle(
                fake_base, bundle, builtin_rev=28, upgrade_only=True, run_selftest=True,
            )
            self.assertTrue(ok_s, det_s)
            self.assertEqual(rev_s, 99)
            staged_js = (fake_base / '.ota' / 'slot_a' / 'assets' / 'web_overlay' / 'direct_shim.js').read_bytes()
            self.assertNotIn(b'\r\r\n', staged_js)
            chosen = ota_updater.select_boot_slot(fake_base, builtin_rev=28)
            self.assertEqual(chosen, fake_base / '.ota' / 'slot_a')
            self.assertTrue(ota_updater.confirm_ota_healthy(fake_base))
            self.assertEqual(ota_updater.get_effective_ota_rev(fake_base, builtin_rev=28), 99)

    async def test_signed_p2p_ota_exchange_both_directions_and_tamper_reject(self):
        from cryptography.exceptions import InvalidSignature
        from src import ota_updater

        client_dir = Path(__file__).resolve().parent.parent
        bundle = ota_updater.export_client_ota_bundle(client_dir, '1.0.0', ota_rev=99)
        self.assertIsNotNone(bundle)

        # Case A: Host newer (r99) -> Remote Client older (r20) fetches verified bundle
        self.host['phone']['pub'] = auth.public(self.phone['key'])
        pc_profile = auth.import_ticket(auth.issue(self.host, 'pc'))
        pc_code = auth.token(self.phone['secret'])
        with tempfile.TemporaryDirectory() as d, patch.object(bootstrap, 'discover', return_value='127.0.0.1'), \
                patch.object(transport.nat, 'detect_lan_ipv4', return_value='127.0.0.1'):
            root = Path(d)
            (root / 'lp-overlay').mkdir()
            (root / 'lp-overlay/manifest.json').write_text('{"overlay_rev":114}')
            (root / 'index.html').write_text('<head></head>Direct')
            assets = gateway.Assets(root, self.host['key'])

            # 1) Host offers r99, Remote Client at r20
            host_offer = overlay.OtaOffer(client_dir, '1.0.0', self.host['key'], bundle=bundle)
            h = session.Host(
                self.host, lambda _: None,
                lambda s: gateway.serve(s, assets, 1, 1, ota_offer=host_offer),
                None, lambda _m: None, ota_rev=99,
            )
            listener = await asyncio.start_server(lambda r, w: h.handle(r, w, False), '127.0.0.1', 0)
            self.addCleanup(listener.close)
            got_client_fut = asyncio.get_running_loop().create_future()
            with patch.object(bootstrap, 'PORT', listener.sockets[0].getsockname()[1]):
                url_fut = asyncio.get_running_loop().create_future()
                task = asyncio.create_task(session.join(
                    pc_profile, root / 'cache_c', bootstrap.EasyTier(), lambda _m: None, url_fut.set_result,
                    code=pc_code, ota_rev=20,
                    on_ota=lambda b: got_client_fut.done() or got_client_fut.set_result(b),
                ))
                await asyncio.wait_for(url_fut, 5)
                got_client = await asyncio.wait_for(got_client_fut, 5)
                self.assertEqual(got_client['ota_rev'], 99)
                await cancel(task)

            # 2) Remote Client offers r99, Host at r20
            pc_offer = overlay.OtaOffer(client_dir, '1.0.0', pc_profile['key'], bundle=bundle)
            pc_code2 = auth.token(self.phone['secret'], bucket=int(time.time()) // 30 + 1)
            got_host_fut = asyncio.get_running_loop().create_future()
            h2 = session.Host(
                self.host, lambda _: None,
                lambda s: gateway.serve(s, assets, 1, 1),
                None, lambda _m: None, ota_rev=20,
                on_ota=lambda b: got_host_fut.done() or got_host_fut.set_result(b),
            )
            listener2 = await asyncio.start_server(lambda r, w: h2.handle(r, w, False), '127.0.0.1', 0)
            self.addCleanup(listener2.close)
            with patch.object(bootstrap, 'PORT', listener2.sockets[0].getsockname()[1]):
                url_fut2 = asyncio.get_running_loop().create_future()
                task2 = asyncio.create_task(session.join(
                    pc_profile, root / 'cache_c2', bootstrap.EasyTier(), lambda _m: None, url_fut2.set_result,
                    code=pc_code2, ota_offer=pc_offer,
                ))
                await asyncio.wait_for(url_fut2, 5)
                got_host = await asyncio.wait_for(got_host_fut, 5)
                self.assertEqual(got_host['ota_rev'], 99)
                await cancel(task2)

            # 3) Wrong signer or tampered bundle must fail Ed25519 verification
            rogue_offer = overlay.OtaOffer(client_dir, '1.0.0', auth.identity(), bundle=bundle)
            with self.assertRaises(InvalidSignature):
                overlay.verify_ota_payload(rogue_offer.bundle_bytes(), auth.public(self.host['key']), 20)

    def test_desktop_topbar_upgrade_restart_and_auto_reconnect(self):
        from src import ota_updater
        client_dir = Path(__file__).resolve().parent.parent
        bundle = ota_updater.export_client_ota_bundle(client_dir, '1.0.0', ota_rev=99)
        self.assertIsNotNone(bundle)

        with tempfile.TemporaryDirectory() as d:
            fake_root = Path(d)
            with patch.object(desktop, 'ROOT', fake_root), \
                    patch.object(desktop, 'STATE', fake_root / 'profile.dpapi'), \
                    patch.object(desktop.Desktop, 'rescan_peers', lambda _self: None), \
                    patch.object(desktop.ota_updater, 'confirm_ota_healthy', return_value=True) as mock_confirm, \
                    patch.object(desktop.ota_updater, 'stage_and_activate_ota_bundle', return_value=(True, 'staged', 99)) as mock_stage, \
                    patch.object(desktop.ota_updater, 'restart_client_preserving_elevation') as mock_restart:
                ui = desktop.Desktop()
                try:
                    ui.root.withdraw()
                    mock_confirm.assert_called()
                    # Top-bar upgrade button starts hidden
                    self.assertEqual(ui.upgrade_btn.winfo_manager(), '')

                    # Setup remote mode state + deliver pending OTA
                    host_priv = auth.identity()
                    host_state = {'key': host_priv, 'name': 'HostPC'}
                    ui.state['remote'] = auth.import_ticket(auth.issue(host_state, 'pc'))
                    desktop.save(ui.state)
                    ui._switch_mode('remote')
                    ui._on_ota_available(bundle)

                    loop = asyncio.new_event_loop()
                    try:
                        async def drive_upgrade():
                            for _ in range(30):
                                ui.root.update()
                                if ui.upgrade_btn.winfo_manager():
                                    break
                                await asyncio.sleep(0.02)
                            self.assertNotEqual(ui.upgrade_btn.winfo_manager(), '')
                            ui.apply_pending_ota()
                            for _ in range(60):
                                ui.root.update()
                                if not ui.running:
                                    break
                                await asyncio.sleep(0.02)
                        loop.run_until_complete(drive_upgrade())
                    finally:
                        loop.close()

                    mock_stage.assert_called_once()
                    self.assertEqual(ui.pending_restart_args, ['--ota-reconnect-remote'])
                    persisted = json.loads(desktop.protect((fake_root / 'profile.dpapi').read_bytes(), True))
                    self.assertEqual(persisted.get('ota_reconnect'), 'remote')
                    asyncio.run(ui.main())
                    mock_restart.assert_called_once()
                    self.assertTrue(mock_restart.call_args.kwargs.get('direct'))
                    self.assertEqual(mock_restart.call_args.kwargs.get('extra_args'), ['--ota-reconnect-remote'])
                finally:
                    if ui.running:
                        ui.running = False
                        ui.root.destroy()

                # Next boot sees persisted ota_reconnect='remote', switches tab & schedules start_remote
                started = []
                with patch.object(desktop.Desktop, 'start_remote', lambda _self: started.append('remote')):
                    ui2 = desktop.Desktop()
                    try:
                        ui2.root.withdraw()
                        self.assertEqual(ui2.mode, 'remote')
                        self.assertNotIn('ota_reconnect', ui2.state)
                        t_end = time.time() + 1.0
                        while time.time() < t_end and not started:
                            ui2.root.update()
                            time.sleep(0.02)
                        self.assertEqual(started, ['remote'])
                    finally:
                        ui2.running = False
                        ui2.root.destroy()

    def test_net_loop_survives_ui_thread_freeze(self):
        with tempfile.TemporaryDirectory() as d:
            fake_root = Path(d)
            with patch.object(desktop, 'ROOT', fake_root), \
                    patch.object(desktop, 'STATE', fake_root / 'profile.dpapi'), \
                    patch.object(desktop.Desktop, 'rescan_peers', lambda _self: None):
                ui = desktop.Desktop()
                try:
                    ui.root.withdraw()
                    ticks = []

                    async def heartbeat():
                        for i in range(40):
                            ticks.append(i)
                            ui._set_status(f'tick-{i}')
                            await asyncio.sleep(0.02)

                    fut = ui._submit(heartbeat())
                    self.assertIsNotNone(ui._net_loop)
                    self.assertIsNotNone(ui._net_thread)
                    self.assertNotEqual(ui._net_thread.ident, ui._ui_tid)

                    # Simulate a Windows modal drag/minimize freeze on the Tk main thread
                    time.sleep(0.45)
                    ui._drain_ui_queue()
                    self.assertGreaterEqual(len(ticks), 15)
                    self.assertTrue(ui.status.get().startswith('tick-'))
                    fut.cancel()
                finally:
                    ui.close()
                    ui._shutdown_net_loop()
                    ui.root.destroy()

    def test_tray_hide_bottom_exit_and_same_dir_sunshine_stop(self):
        with tempfile.TemporaryDirectory() as d:
            fake_root = Path(d) / 'direct_root'
            fake_base = Path(d) / 'install_dir'
            with patch.object(desktop, 'ROOT', fake_root), \
                    patch.object(desktop, 'STATE', fake_root / 'profile.dpapi'), \
                    patch.object(desktop, 'app_base_dir', return_value=fake_base), \
                    patch.object(desktop.Desktop, 'rescan_peers', lambda _self: None):
                ui = desktop.Desktop()
                try:
                    ui.root.withdraw()
                    fake_tray = unittest.mock.MagicMock()
                    ui._tray_icon = fake_tray
                    fake_task = unittest.mock.MagicMock()
                    ui.task = fake_task

                    # 1. WM_DELETE_WINDOW hides to tray without stopping task/running
                    self.assertEqual(ui.root.protocol('WM_DELETE_WINDOW'), ui.root.protocol('WM_DELETE_WINDOW'))
                    with patch.object(ui.root, 'withdraw') as w_mock, \
                            patch.object(ui.root, 'deiconify') as d_mock:
                        ui.hide_to_tray()
                        w_mock.assert_called_once()
                        self.assertTrue(ui.running)
                        fake_task.cancel.assert_not_called()
                        ui.restore_from_tray()
                        d_mock.assert_called_once()

                    # 2. _stop_same_dir_sunshine stops ManagedSunshine(direct=True) ONLY for Direct dirs
                    stopped_dirs = []
                    class FakeSun:
                        def __init__(self, direct=False):
                            self.direct = direct
                        def stop(self, cfg, _log):
                            stopped_dirs.append((self.direct, Path(cfg.install_dir)))

                    class FakeWeb:
                        def stop(self, _cfg, _log):
                            pass

                    with patch.object(desktop, 'ManagedSunshine', FakeSun), \
                            patch.object(desktop, 'ManagedMoonlightWeb', FakeWeb):
                        ui._stop_same_dir_sunshine()
                    self.assertEqual(len(stopped_dirs), 2)
                    self.assertTrue(all(d_flag for d_flag, _ in stopped_dirs))
                    self.assertEqual({p for _, p in stopped_dirs}, {fake_base, fake_root})

                    # 3. quit_app closes cleanly and stops tray
                    ui.quit_app()
                    self.assertFalse(ui.running)
                    fake_tray.stop.assert_called_once()
                finally:
                    ui.running = False
                    ui.root.destroy()

    async def test_phone_bridges_ota_between_two_pcs(self):
        from src import ota_updater
        from src.direct import mobile

        client_dir = Path(__file__).resolve().parent.parent
        bundle = ota_updater.export_client_ota_bundle(client_dir, '1.0.7', ota_rev=99)
        self.assertIsNotNone(bundle)

        host_a_state = dict(key=auth.identity(), name='HighVerPC')
        host_b_state = dict(key=auth.identity(), name='LowVerPC-Live')
        host_c_state = dict(key=auth.identity(), name='LowVerPC-Reconnect')
        phone_a_raw = mobile.bind(auth.issue(host_a_state, 'phone'))
        phone_b_raw = mobile.bind(auth.issue(host_b_state, 'phone'))
        phone_c_raw = mobile.bind(auth.issue(host_c_state, 'phone'))

        with tempfile.TemporaryDirectory() as d, patch.object(transport.nat, 'detect_lan_ipv4', return_value='127.0.0.1'):
            import shutil
            root = Path(d)
            web_dir = root / 'web'
            (web_dir / 'lp-overlay').mkdir(parents=True)
            (web_dir / 'lp-overlay' / 'manifest.json').write_text('{"overlay_rev":114}')
            (web_dir / 'index.html').write_text('<head></head>Direct')
            overlay_src = client_dir / 'assets' / 'web_overlay'
            ov_dst = root / 'overlay'
            shutil.copytree(overlay_src, ov_dst)
            web_cache = root / 'phone_cache'
            web_cache.mkdir()

            assets_a = gateway.Assets(web_dir, host_a_state['key'])
            assets_b = gateway.Assets(web_dir, host_b_state['key'])
            assets_c = gateway.Assets(web_dir, host_c_state['key'])
            offer_a = overlay.OtaOffer(client_dir, '1.0.7', host_a_state['key'], bundle=bundle)

            got_b_fut = asyncio.get_running_loop().create_future()
            got_c_fut = asyncio.get_running_loop().create_future()

            h_a = session.Host(host_a_state, lambda _: None,
                               lambda s: gateway.serve(s, assets_a, 1, 1, ota_offer=offer_a),
                               None, lambda _m: None, ota_rev=99)
            h_b = session.Host(host_b_state, lambda _: None,
                               lambda s: gateway.serve(s, assets_b, 1, 1,
                                                       on_ota=lambda b: got_b_fut.done() or got_b_fut.set_result(b),
                                                       local_ota_rev=20),
                               None, lambda _m: None, ota_rev=20,
                               on_ota=lambda b: got_b_fut.done() or got_b_fut.set_result(b))
            h_c = session.Host(host_c_state, lambda _: None,
                               lambda s: gateway.serve(s, assets_c, 1, 1,
                                                       on_ota=lambda b: got_c_fut.done() or got_c_fut.set_result(b),
                                                       local_ota_rev=25),
                               None, lambda _m: None, ota_rev=25,
                               on_ota=lambda b: got_c_fut.done() or got_c_fut.set_result(b))

            l_a = await asyncio.start_server(lambda r, w: h_a.handle(r, w, False), '127.0.0.1', 0)
            l_b = await asyncio.start_server(lambda r, w: h_b.handle(r, w, False), '127.0.0.1', 0)
            l_c = await asyncio.start_server(lambda r, w: h_c.handle(r, w, False), '127.0.0.1', 0)
            self.addCleanup(l_a.close)
            self.addCleanup(l_b.close)
            self.addCleanup(l_c.close)

            port_map = {
                auth.derive(json.loads(phone_a_raw)['secret'], 'mdns'): l_a.sockets[0].getsockname()[1],
                auth.derive(json.loads(phone_b_raw)['secret'], 'mdns'): l_b.sockets[0].getsockname()[1],
                auth.derive(json.loads(phone_c_raw)['secret'], 'mdns'): l_c.sockets[0].getsockname()[1],
            }
            orig_open = asyncio.open_connection

            async def fake_open(host_ip, port, **kw):
                return await orig_open(host_ip, port, **kw)

            def fake_discover(secret):
                fake_discover.last_port = port_map[auth.derive(secret, 'mdns')]
                return '127.0.0.1'

            class UI:
                def __init__(self, name):
                    self.name = name
                    self.done = asyncio.Event()
                def status(self, _m): pass
                def connected(self, _u):
                    self.loop.call_soon_threadsafe(self.done.set)
                def approve(self, _d): return True
                def failed(self, _m): pass
                def renamed(self, _n, _t): pass

            loop = asyncio.get_running_loop()
            ui_a, ui_b, ui_c = UI('a'), UI('b'), UI('c')
            ui_a.loop = ui_b.loop = ui_c.loop = loop

            # Connect low-ver Host B FIRST, then high-ver Host A -> Phone live-pushes r99 to Host B
            with patch.object(bootstrap, 'discover', return_value='127.0.0.1'):
                with patch.object(bootstrap, 'PORT', l_b.sockets[0].getsockname()[1]):
                    c_b = mobile.Client(phone_b_raw, str(web_cache), '', ui_b, json.dumps([]))
                    self.addCleanup(c_b.stop)
                    await asyncio.wait_for(ui_b.done.wait(), 5)
                with patch.object(bootstrap, 'PORT', l_a.sockets[0].getsockname()[1]):
                    c_a = mobile.Client(phone_a_raw, str(web_cache), '', ui_a, json.dumps([]))
                    self.addCleanup(c_a.stop)
                    await asyncio.wait_for(ui_a.done.wait(), 5)

                got_b = await asyncio.wait_for(got_b_fut, 8)
                self.assertEqual(got_b['ota_rev'], 99)

                # Later Host C connects to Phone -> Phone already has cached r99 and serves it at handshake/push
                with patch.object(bootstrap, 'PORT', l_c.sockets[0].getsockname()[1]):
                    c_c = mobile.Client(phone_c_raw, str(web_cache), '', ui_c, json.dumps([]))
                    self.addCleanup(c_c.stop)
                    await asyncio.wait_for(ui_c.done.wait(), 5)
                got_c = await asyncio.wait_for(got_c_fut, 8)
                self.assertEqual(got_c['ota_rev'], 99)
                self.assertTrue((web_cache / '_ota_relay.json').is_file())

    def test_ota_ignores_crlf_poisoned_static_lp_overlay_and_handles_selftest_error(self):
        import shutil
        from src import main as client_main, ota_updater, overlay_bundle

        client_dir = Path(__file__).resolve().parent.parent
        key = auth.identity()
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            # 1) Create a static lp-overlay whose manifest hashes raw CRLF bytes (as older runtime did)
            static_dir = tmp / 'static'
            lp_ov = static_dir / 'lp-overlay'
            shutil.copytree(client_dir / 'assets' / 'web_overlay', lp_ov)
            for p in lp_ov.glob('*.js'):
                p.write_bytes(p.read_bytes().replace(b'\r', b'').replace(b'\n', b'\r\n'))
            crlf_mf = overlay_bundle.build_manifest_dict(lp_ov, overlay_rev=114, client_version='1.0.0')
            (lp_ov / 'manifest.json').write_text(json.dumps(crlf_mf), encoding='utf-8')

            # Export OTA bundle with static_dir -> must fall back to valid LF assets/web_overlay!
            bundle = ota_updater.export_client_ota_bundle(client_dir, '1.0.0', static_dir=static_dir, ota_rev=120)
            self.assertIsNotNone(bundle)
            ok, reason, files = ota_updater.validate_client_ota_bundle(bundle)
            self.assertTrue(ok, reason)
            exported_mf = json.loads(files['assets/web_overlay/manifest.json'])
            self.assertNotEqual(
                exported_mf['modules'][0]['sha256'],
                crlf_mf['modules'][0]['sha256'],
            )

            # 2) overlay.Offer must accept double-CR (\r\r\n) unpacked by legacy write_text
            double_cr_ov = tmp / 'double_cr_ov'
            shutil.copytree(client_dir / 'assets' / 'web_overlay', double_cr_ov)
            for p in double_cr_ov.glob('*.js'):
                p.write_bytes(p.read_bytes().replace(b'\r', b'').replace(b'\n', b'\r\r\n'))
            offer = overlay.Offer(double_cr_ov, key)
            self.assertEqual(offer.revision, exported_mf['overlay_rev'])

            # 3) run_self_test returns 1 cleanly without throwing when overlay digest is corrupt
            corrupt_root = tmp / 'corrupt_probe'
            shutil.copytree(client_dir / 'assets' / 'web_overlay', corrupt_root / 'assets' / 'web_overlay')
            corrupt_js = corrupt_root / 'assets' / 'web_overlay' / 'direct_shim.js'
            corrupt_js.write_bytes(b'// corrupted')
            out_log = tmp / 'selftest.log'
            with patch.dict(os.environ, {'LUMINOXE_OTA_DIR': str(corrupt_root)}), \
                    patch.object(sys, 'argv', ['LumiNoxeClient', '--self-test', '--ota-probe-dir', str(corrupt_root)]):
                rc = client_main.run_self_test(str(out_log))
            self.assertEqual(rc, 1)
            self.assertIn('Direct self-test failed', out_log.read_text(encoding='utf-8'))


async def cancel(task):
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
