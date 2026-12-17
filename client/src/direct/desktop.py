"""Windows Direct entry point with warm card-and-pill UI matching the Android companion."""
import asyncio
import contextlib
import ctypes
import io
import json
import math
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import unicodedata
import tkinter as tk
from tkinter import messagebox
import webbrowser
from pathlib import Path

import aiohttp
try:
    import pystray
except ImportError:
    pystray = None
from PIL import Image, ImageTk

from .. import __version__ as _CLIENT_VERSION, ota_updater
from ..config_store import ClientConfig, app_base_dir, dpapi_protect, load_config, save_config
from ..installer import auto_pair, install_moonlight, install_sunshine, resource_path
from ..net_traversal import detect_lan_ipv4
from ..service_manager import (ManagedMoonlightWeb, ManagedSunshine,
                               get_sunshine_ports, is_hkcu_autostart_enabled,
                               register_autostart, relaunch_as_admin,
                               unregister_autostart)
from ..tunnel import EmbeddedTunnelClient
from ..ui import (BOTTOM_BAR_H, BOTTOM_BTN_H, BOTTOM_BTN_RADIUS,
                  BOTTOM_QUIT_W, BOTTOM_SLOT1_W, BOTTOM_SLOT2_W,
                  BOTTOM_SLOT3_W, BOTTOM_SLOT4_W, HEADER_CTRL_H,
                  HEADER_HEIGHT, LOG_BTN_H, LOG_BTN_RADIUS, LOG_BTN_W,
                  PALETTE as _BASE_PALETTE, STATUS_PILL_H,
                  STATUS_PILL_MIN_W, ModeSwitchBar, PillBadge, PillButton,
                  _SegmentedTabHost, _make_icons as _ui_make_icons,
                  bind_responsive_grid, build_admin_controls,
                  compute_responsive_geometry)
from . import auth, bootstrap, gateway, overlay, qrgen, session, transport

ROOT = Path(os.environ['LOCALAPPDATA']) / 'LumiNoxe-Direct'
STATE = ROOT / 'profile.dpapi'

PALETTE = _BASE_PALETTE


def protect(data, decrypt=False):
    return dpapi_protect(data, decrypt=decrypt, local_machine=False)


def save(state):
    ROOT.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix('.part')
    tmp.write_bytes(protect(auth.canonical(state)))
    os.replace(tmp, STATE)


def tier():
    return bootstrap.windows_tier(app_base_dir() / '.runtime' / 'easytier')


class SetupError(Exception):
    pass


def deploy(cfg, sun_mgr, manager):
    logs = []
    log = lambda m: logs.append(str(m))
    if not install_sunshine(cfg, sun_mgr, log, extract=False, direct=True):
        tail = logs[-1] if logs else '请检查便携运行时包与日志'
        raise SetupError(f'独立版 Foundation Sunshine 初始化失败: {tail}')
    if not install_moonlight(cfg, manager, log, extract=False, direct=True):
        raise SetupError('本地 moonlight-web 网关部署失败，请检查便携运行时包')
    if not manager.start(cfg, log):
        raise SetupError('本地 moonlight-web 网关启动失败')
    if not auto_pair(cfg, log, manager):
        raise SetupError('Sunshine 接口鉴权失败，请核对管理员凭据')


async def host(state, user, password, wan, notify, persist=save, on_rename=None, host_cb=None, on_ota=None, endpoint_cb=None, on_unbind=None):
    with socket.socket() as probe:
        probe.bind((transport.LOOP, 0))
        web_port = probe.getsockname()[1]
    cfg = ClientConfig(install_dir=str(ROOT), sunshine_user=user, sunshine_pass=password,
                       web_port=web_port, register_autostart=False)
    sun_mgr = ManagedSunshine(direct=True)
    manager = ManagedMoonlightWeb()
    manager.direct = True
    notify('正在初始化本地 Sunshine 与 Web 网关服务...')
    try:
        setup = asyncio.create_task(asyncio.to_thread(deploy, cfg, sun_mgr, manager))
        try:
            await asyncio.shield(setup)
        except asyncio.CancelledError:
            await setup
            raise
        if endpoint_cb:
            s_stream, s_web = get_sunshine_ports(cfg)
            endpoint_cb((detect_lan_ipv4() or transport.LOOP, int(cfg.web_port), s_stream, s_web))
        assets = gateway.Assets(cfg.moonlight_dir() / 'static', state['key'])
        bridge = EmbeddedTunnelClient('', '', '', 'Direct', cfg.web_port,
            get_sunshine_ports(cfg)[1], user, password, base_dir=ROOT)
        async with aiohttp.ClientSession(trust_env=False, connector=aiohttp.TCPConnector(ssl=False)) as client:
            runner = await bridge._start_lan_sunshine_bridge(client, 0, direct=True)
            bridge_port = runner.addresses[0][1]
            try:
                peers = state.get('peers') or list(bootstrap.DEFAULT_PEERS)
                if wan:
                    notify('正在执行 EasyTier 信令节点可达性探测...')
                    reachable, results = await asyncio.to_thread(bootstrap.filter_reachable_peers, peers)
                    peers = reachable
                    if reachable:
                        notify(f'EasyTier 可用节点 {len(reachable)}/{len(results)}，正在监听 P2P 握手...')
                    else:
                        notify('EasyTier 公网节点均不可达，当前仅监听局域网发现...')
                ota_offer = overlay.OtaOffer(app_base_dir(), _CLIENT_VERSION, state['key'], static_dir=cfg.moonlight_dir() / 'static')
                session_host = None
                def handle_unbind_self(peer_pub):
                    if session_host:
                        removed, _rem = session_host.unbind_phone(peer_pub)
                        if removed and on_unbind:
                            on_unbind(peer_pub)
                def serve(stream):
                    return gateway.serve(
                        stream, assets, cfg.web_port, bridge_port, bridge._self_guard_secret,
                        on_rename=(lambda n, t: session_host.apply_name(n, t)) if session_host else None,
                        ota_offer=ota_offer, on_ota=on_ota, local_ota_rev=ota_offer.revision,
                        on_unbind_self=handle_unbind_self,
                    )
                async def upgrade(link, peer, revision):
                    await overlay.upgrade(link, peer, revision, assets, cfg.moonlight_dir() / 'static',
                                          state['key'], notify)
                session_host = session.Host(
                    state, persist, serve, tier, notify, peer=tuple(peers),
                    upgrade=upgrade, on_rename=on_rename, ota_rev=ota_offer.revision, on_ota=on_ota,
                )
                if host_cb:
                    host_cb(session_host)
                try:
                    await session_host.run(wan)
                finally:
                    if host_cb:
                        host_cb(None)
            finally:
                await runner.cleanup()
                bridge._gyro_bridge.stop()
    finally:
        if endpoint_cb:
            endpoint_cb(None)
        await asyncio.to_thread(manager.stop, cfg, lambda _: None)
        await asyncio.to_thread(sun_mgr.stop, cfg, lambda _: None)


def _make_icons():
    """Reuse unified UI icons cleanly and map Direct keys."""
    icons = _ui_make_icons()
    icons.setdefault('pc', icons.get('pc_lg', icons.get('pc')))
    icons.setdefault('android', icons.get('android_lg', icons.get('sunshine')))
    icons.setdefault('pc_sm', icons.get('pc_ink', icons.get('pc')))
    return icons


def _apply_ico(win):
    try:
        ico = resource_path('assets/app.ico')
        if ico.is_file():
            win.iconbitmap(default=str(ico))
    except Exception:
        pass


def find_chromium_executable():
    """Locate any installed Chromium-based browser on Windows (Chrome, Edge, Brave, Vivaldi, Chromium, etc.)."""
    candidates = []
    if os.name == 'nt':
        import winreg
        roots = [
            os.environ.get('PROGRAMFILES', ''),
            os.environ.get('PROGRAMFILES(X86)', ''),
            os.environ.get('LOCALAPPDATA', ''),
        ]
        rel_paths = (
            r'Google\Chrome\Application\chrome.exe',
            r'Microsoft\Edge\Application\msedge.exe',
            r'Chromium\Application\chromium.exe',
            r'BraveSoftware\Brave-Browser\Application\brave.exe',
            r'Vivaldi\Application\vivaldi.exe',
            r'Programs\Opera\opera.exe',
            r'360Chrome\Chrome\Application\360chrome.exe',
            r'360ChromeX\Chrome\Application\360ChromeX.exe',
            r'Tencent\QQBrowser\QQBrowser.exe',
        )
        for base in roots:
            if not base:
                continue
            for rel in rel_paths:
                candidates.append(Path(base) / rel)
        app_names = ('chrome.exe', 'msedge.exe', 'chromium.exe', 'brave.exe', 'vivaldi.exe', 'opera.exe')
        for name in app_names:
            for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                try:
                    with winreg.OpenKey(hive, rf'Software\Microsoft\Windows\CurrentVersion\App Paths\{name}') as k:
                        val, _ = winreg.QueryValueEx(k, '')
                        if val:
                            candidates.append(Path(str(val).strip().strip('"')))
                except OSError:
                    pass
    for cmd in ('google-chrome', 'chromium', 'chromium-browser', 'microsoft-edge', 'chrome', 'msedge', 'brave', 'vivaldi'):
        found = shutil.which(cmd)
        if found:
            candidates.append(Path(found))
    seen = set()
    for path in candidates:
        try:
            resolved = str(path)
        except Exception:
            continue
        if resolved.lower() in seen:
            continue
        seen.add(resolved.lower())
        if path.is_file():
            return str(path)
    return None


def open_chromium_client(url, notify=None):
    """Launch a local Chromium-core app window for the verified loopback streaming URL."""
    exe = find_chromium_executable()
    if exe:
        flags = getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
        try:
            subprocess.Popen([exe, f'--app={url}'], creationflags=flags)
            if notify:
                notify(f'已建立 P2P 直连 · 已打开 {Path(exe).name}')
            return exe
        except OSError:
            pass
    webbrowser.open(url)
    if notify:
        notify('已建立 P2P 直连 · 已调用默认浏览器')
    return None


def _prevent_background_throttling():
    """Keep elevated priority and 1ms timer resolution on Windows even when minimized or dragged."""
    if os.name != 'nt':
        return
    try:
        from .. import net_traversal as nat
        nat._elevate_relay_thread_priority()
    except Exception:
        pass
    try:
        class _PowerThrottlingState(ctypes.Structure):
            _fields_ = [
                ('Version', ctypes.c_uint32),
                ('ControlMask', ctypes.c_uint32),
                ('StateMask', ctypes.c_uint32),
            ]
        # ProcessPowerThrottling = 4, PROCESS_POWER_THROTTLING_EXECUTION_SPEED = 0x1
        pts = _PowerThrottlingState(1, 0x1, 0x0)
        ctypes.windll.kernel32.SetProcessInformation(
            ctypes.windll.kernel32.GetCurrentProcess(),
            4,
            ctypes.byref(pts),
            ctypes.sizeof(pts),
        )
    except Exception:
        pass
    try:
        ctypes.windll.winmm.timeBeginPeriod(1)
    except Exception:
        pass


class Desktop:
    def __init__(
        self,
        master=None,
        container=None,
        on_switch_hub=None,
        on_quit_app=None,
        on_elevate=None,
        shared_icons=None,
        start_in_background=False,
    ):
        self._embedded = master is not None
        self._on_switch_hub = on_switch_hub
        self._on_quit_app = on_quit_app
        self._on_elevate = on_elevate
        self._start_in_background = bool(start_in_background or ('--background' in sys.argv))
        if master is None:
            self.root = tk.Tk()
            self.root.title('LumiNoxe Direct')
            self.root.configure(bg=PALETTE['PAPER'])
            geom, min_w, min_h = compute_responsive_geometry(self.root)
            self.root.minsize(min_w, min_h)
            self.root.geometry(geom)
            self.root.protocol('WM_DELETE_WINDOW', self.hide_to_tray)
            _apply_ico(self.root)
            self._host_parent = self.root
        else:
            self.root = master
            self._host_parent = container or master

        if shared_icons is not None:
            self._icons = dict(shared_icons)
            self._icons.setdefault('pc', self._icons.get('pc_lg', self._icons.get('pc')))
            self._icons.setdefault('android', self._icons.get('android_lg', self._icons.get('sunshine')))
            self._icons.setdefault('pc_sm', self._icons.get('pc_ink', self._icons.get('pc')))
        else:
            self._icons = _make_icons()
        self.running = True
        self._tray_icon = None
        self._tray_notified = False
        self._ui_tid = threading.get_ident()
        self._ui_queue = queue.Queue()
        self._net_loop = None
        self._net_thread = None
        self._net_lock = threading.Lock()
        self._poll_after_id = None
        self.task = None
        self.host_wanted = False
        self.host_restart = False
        self.remote_pending_start = False
        self._qr_popups = {}
        self._qr_phone_base_count = 0
        self.active_host = None
        self.active_remote_link = None
        self.active_remote_host = None
        self.active_gateway = None
        self.remote_lan_ips = {}
        self.pending_ota_bundle = None
        self.ota_applying = False
        self.pending_restart_args = None
        self.switch_to_mode = None
        ota_updater.confirm_ota_healthy(app_base_dir())
        self.state = json.loads(protect(STATE.read_bytes(), True)) if STATE.exists() else dict(key=auth.identity())
        if not str(self.state.get('name') or '').strip():
            self.state['name'] = socket.gethostname()[:40]
            self.state.setdefault('name_ts', 0)
        reconnect_mode = str(self.state.pop('ota_reconnect', '') or '')
        if '--ota-reconnect-remote' in sys.argv:
            reconnect_mode = 'remote'
        elif '--ota-reconnect-host' in sys.argv:
            reconnect_mode = 'host'
        save(self.state)

        self.host_id = auth.host_code(auth.public(self.state['key']))
        self.pc_name_var = tk.StringVar()
        self.pc_id_var = tk.StringVar()
        self.remote_identity_var = tk.StringVar()
        self.status = tk.StringVar(value='服务未启动 · 就绪')
        self.status_sub = tk.StringVar(value='按步骤顺序完成：服务凭据配置 → 信令节点筛选 → 设备授权配对 → 启动串流服务')
        self.host_endpoint_var = tk.StringVar(value='本地监听: 服务启动后显示本地与局域网 IP / 端口')
        self.remote_stream_url_var = tk.StringVar(value='本地入口: 建立 P2P 直连后显示 IP:端口 与 .localhost 别名')
        self.wan = tk.BooleanVar(value=True)
        self.trust_bound_pc_var = tk.BooleanVar(value=bool(self.state.get('trust_bound_pc', True)))
        cfg_cur = load_config()
        self.autostart_var = tk.BooleanVar(value=bool(cfg_cur.register_autostart or is_hkcu_autostart_enabled()))
        self.user = tk.StringVar(value=self.state.get('user', ''))
        self.password = tk.StringVar(value=self.state.get('password', ''))
        saved_ttl = int(self.state.get('ticket_ttl') or auth.DEFAULT_TICKET_TTL)
        ttl_labels = dict(auth.TICKET_TTL_CHOICES)
        if saved_ttl not in ttl_labels:
            saved_ttl = auth.DEFAULT_TICKET_TTL
        self.ticket_ttl_var = tk.StringVar(value=ttl_labels[saved_ttl])
        self.code = tk.StringVar()
        self.ticket = tk.StringVar()
        self.mode = 'host'
        self.probe_results = []
        self.scan_in_progress = False
        self._logs = []
        self._log_box = None

        # ---- Unified Header matching Hub (ui.py _build_header, HEADER_HEIGHT) ----
        hdr = tk.Frame(self._host_parent, bg=PALETTE['PAPER'], height=HEADER_HEIGHT)
        hdr.pack(fill='x', side='top', padx=12, pady=(6, 2))
        hdr.pack_propagate(False)

        left = tk.Frame(hdr, bg=PALETTE['PAPER'])
        left.pack(side='left', pady=2)
        tk.Label(left, image=self._icons['sunshine'], bg=PALETTE['PAPER']).pack(side='left', padx=(0, 8))
        title_col = tk.Frame(left, bg=PALETTE['PAPER'])
        title_col.pack(side='left')
        title_row = tk.Frame(title_col, bg=PALETTE['PAPER'])
        title_row.pack(anchor='w')
        tk.Label(title_row, text='LumiNoxe Direct', bg=PALETTE['PAPER'], fg=PALETTE['INK'],
                 font=('Georgia', 14, 'bold')).pack(side='left')
        self.version_lbl = tk.Label(
            title_row, text=f'v{ota_updater.BUILD_DATE}', bg=PALETTE['PAPER'], fg=PALETTE['MUTED'],
            font=('Microsoft YaHei UI', 8),
        )
        self.version_lbl.pack(side='left', padx=(6, 0), pady=(3, 0))
        tk.Label(title_col, text='去中心化端到端加密 P2P 串流控制台', bg=PALETTE['PAPER'], fg=PALETTE['MUTED'],
                 font=('Microsoft YaHei UI', 8)).pack(anchor='w')

        right = tk.Frame(hdr, bg=PALETTE['PAPER'])
        right.pack(side='right', pady=2)
        top_row = tk.Frame(right, bg=PALETTE['PAPER'])
        top_row.pack(anchor='e')
        # Global hierarchy (rightmost): Admin privilege/elevate -> hairline -> ModeSwitchBar -> left status/upgrade
        build_admin_controls(top_row, self._icons, self.elevate_restart)
        tk.Frame(top_row, width=1, bg=PALETTE['LINE']).pack(side='right', fill='y', padx=7, pady=3)
        self._mode_switch = ModeSwitchBar(
            top_row, current_mode='direct',
            on_select=lambda m: self.switch_to_hub_mode() if m == 'hub' else None,
        )
        self._mode_switch.pack(side='right')
        self.header_badge = PillBadge(
            top_row, '● 服务未启动', PALETTE['OAT'], PALETTE['INK'], PALETTE['LINE'],
            height=HEADER_CTRL_H, min_width=92, font=('Microsoft YaHei UI', 8, 'bold'),
        )
        self.header_badge.pack(side='right', padx=(0, 6))
        self.upgrade_btn = PillButton(
            top_row, '一键升级', self.apply_pending_ota,
            bg=PALETTE['CLAY'], hover_bg=PALETTE['CLAY_HOVER'], fg=PALETTE['WHITE'], border=None,
            icon=self._icons['bolt_white'], height=HEADER_CTRL_H, radius=9, font=('Microsoft YaHei UI', 8, 'bold'), width=92,
        )

        pills = tk.Frame(right, bg=PALETTE['PAPER'])
        pills.pack(anchor='e', pady=(6, 0))
        self.pc_badge = PillBadge(pills, '主机: 未启动', PALETTE['OAT'], PALETTE['MUTED'], PALETTE['LINE'], height=STATUS_PILL_H, min_width=STATUS_PILL_MIN_W, font=('Microsoft YaHei UI', 8, 'bold'))
        self.pc_badge.pack(side='left', padx=(6, 0))
        self.peer_badge = PillBadge(pills, '授权: 未绑定', PALETTE['OAT'], PALETTE['MUTED'], PALETTE['LINE'], height=STATUS_PILL_H, min_width=STATUS_PILL_MIN_W, font=('Microsoft YaHei UI', 8, 'bold'))
        self.peer_badge.pack(side='left', padx=(6, 0))
        self.et_badge = PillBadge(pills, '信令: 待探测', PALETTE['OAT'], PALETTE['MUTED'], PALETTE['LINE'], height=STATUS_PILL_H, min_width=STATUS_PILL_MIN_W, font=('Microsoft YaHei UI', 8, 'bold'))
        self.et_badge.pack(side='left', padx=(6, 0))

        # ---- Unified 3-Tab Segmented Host matching Hub (_SegmentedTabHost) ----
        def _on_tab(idx):
            if idx == 0:
                self.mode = 'host'
                self.status_sub.set('按步骤顺序完成：服务凭据配置 → 信令节点筛选 → 设备授权配对 → 启动串流服务')
            elif idx == 1:
                self.mode = 'remote'
                self.status_sub.set('选择已绑定 P2P 被控端一键连接，或填入新授权令牌添加设备')
                self._refresh_remote_hosts()
                self.scan_remote_hosts()

        self._nb = _SegmentedTabHost(self._host_parent, on_change=_on_tab)
        self._nb.pack(fill='both', expand=True)

        tab_host_page = tk.Frame(self._nb._slot, bg=PALETTE['PAPER'])
        tab_remote_page = tk.Frame(self._nb._slot, bg=PALETTE['PAPER'])
        tab_log_page = tk.Frame(self._nb._slot, bg=PALETTE['PAPER'])
        self._nb.add(tab_host_page, text='1. 被控主机配置')
        self._nb.add(tab_remote_page, text='2. 控制端与直连')
        self._nb.add(tab_log_page, text='3. 运行日志')

        def _make_scrollable_tab(page):
            wrap = tk.Frame(page, bg=PALETTE['PAPER'])
            wrap.pack(fill='both', expand=True)
            cvs = tk.Canvas(wrap, bg=PALETTE['PAPER'], highlightthickness=0, bd=0)
            vsb = tk.Scrollbar(wrap, orient='vertical', command=cvs.yview)
            cvs.configure(yscrollcommand=vsb.set)
            body = tk.Frame(cvs, bg=PALETTE['PAPER'], padx=14, pady=4)
            wid = cvs.create_window((0, 0), window=body, anchor='nw')
            body.bind('<Configure>', lambda _e, c=cvs: c.configure(scrollregion=c.bbox('all')))
            cvs.bind('<Configure>', lambda e, c=cvs, w=wid: c.itemconfigure(w, width=e.width))
            def _wheel(e, c=cvs):
                if isinstance(e.widget, tk.Text):
                    return
                with _suppress_tk():
                    c.yview_scroll(int(-1 * (e.delta / 120)), 'units')
            body.bind('<MouseWheel>', _wheel)
            cvs.bind('<MouseWheel>', _wheel)
            cvs.pack(side='left', fill='both', expand=True)
            vsb.pack(side='right', fill='y')
            return body

        def _make_bottom_bar(page):
            outer = tk.Frame(page, bg=PALETTE['LINE'], height=BOTTOM_BAR_H)
            outer.pack(fill='x', side='bottom')
            outer.pack_propagate(False)
            bar = tk.Frame(outer, bg=PALETTE['OAT'], height=BOTTOM_BAR_H - 1)
            bar.pack(fill='both', expand=True, pady=(1, 0))
            bar.pack_propagate(False)
            return bar

        def add_field(parent, label, var, hidden=False):
            tk.Label(parent, text=label, bg=PALETTE['CARD'], fg=PALETTE['INK'], font=('Microsoft YaHei UI', 9, 'bold')).pack(anchor='w')
            box = tk.Frame(parent, bg=PALETTE['CARD'])
            box.pack(fill='x', pady=(2, 6))
            ent = tk.Entry(
                box, textvariable=var, show='●' if hidden else '',
                bg=PALETTE['PAPER'], fg=PALETTE['INK'], relief='flat',
                highlightbackground=PALETTE['LINE'], highlightcolor=PALETTE['CLAY'], highlightthickness=1,
                font=('Microsoft YaHei UI', 9),
            )
            ent.pack(side='left', fill='x', expand=True, ipady=3)
            if hidden:
                sh = tk.BooleanVar(value=False)
                PillButton(
                    box,
                    '显',
                    lambda e=ent, f=sh: (f.set(not f.get()), e.configure(show='' if f.get() else '●')),
                    bg=PALETTE['OAT'],
                    hover_bg=PALETTE['OAT_HOVER'],
                    fg=PALETTE['INK'],
                    border=PALETTE['LINE'],
                    height=24,
                    radius=7,
                    width=40,
                    font=('Microsoft YaHei UI', 8, 'bold'),
                ).pack(side='left', padx=(4, 0))
            return ent

        def step_title(parent, step_num, title, desc):
            tk.Label(parent, text=f'步骤 {step_num} · {title}', bg=PALETTE['CARD'], fg=PALETTE['INK'],
                     font=('Microsoft YaHei UI', 10, 'bold')).pack(anchor='w')
            tk.Label(parent, text=desc, bg=PALETTE['CARD'], fg=PALETTE['MUTED'],
                     font=('Microsoft YaHei UI', 8), wraplength=380, justify='left').pack(anchor='w', pady=(1, 6))

        # Fixed bottom bars matching Hub (ui.py _build_main_tab)
        host_bar = _make_bottom_bar(tab_host_page)
        self.start_btn = PillButton(
            host_bar, '一键启动服务', self.start_host,
            bg=PALETTE['CLAY'], hover_bg=PALETTE['CLAY_HOVER'], fg=PALETTE['WHITE'], border=None,
            icon=self._icons['bolt_white'], height=BOTTOM_BTN_H, radius=BOTTOM_BTN_RADIUS, width=BOTTOM_SLOT1_W,
            font=('Microsoft YaHei UI', 9, 'bold'),
        )
        self.start_btn.pack(side='left', padx=(12, 5), pady=8)
        PillButton(
            host_bar, '停止并断开', self.stop,
            bg=PALETTE['CARD'], hover_bg=PALETTE['CARD_HOVER'], fg=PALETTE['INK'], border=PALETTE['LINE'],
            icon=self._icons['stop_red'], height=BOTTOM_BTN_H, radius=BOTTOM_BTN_RADIUS, width=BOTTOM_SLOT2_W,
            font=('Microsoft YaHei UI', 8, 'bold'),
        ).pack(side='left', padx=3, pady=8)
        PillButton(
            host_bar, '节点探测', self.rescan_peers,
            bg=PALETTE['CARD'], hover_bg=PALETTE['CARD_HOVER'], fg=PALETTE['INK'], border=PALETTE['LINE'],
            icon=self._icons['refresh_ink'], height=BOTTOM_BTN_H, radius=BOTTOM_BTN_RADIUS, width=BOTTOM_SLOT3_W,
            font=('Microsoft YaHei UI', 8, 'bold'),
        ).pack(side='left', padx=3, pady=8)
        PillButton(
            host_bar, 'EasyTier 校验', self.prepare_easytier_manual,
            bg=PALETTE['CARD'], hover_bg=PALETTE['CARD_HOVER'], fg=PALETTE['INK'], border=PALETTE['LINE'],
            icon=self._icons.get('diag_ink', self._icons['nodes_ink']), height=BOTTOM_BTN_H, radius=BOTTOM_BTN_RADIUS, width=BOTTOM_SLOT4_W,
            font=('Microsoft YaHei UI', 8, 'bold'),
        ).pack(side='left', padx=3, pady=8)
        PillButton(
            host_bar, '彻底退出', self.quit_app,
            bg=PALETTE['RED_BG'], hover_bg=PALETTE['RED_HOVER'], fg=PALETTE['RED'], border=PALETTE['RED_BORDER'],
            icon=self._icons.get('exit_red', self._icons['stop_red']), height=BOTTOM_BTN_H, radius=BOTTOM_BTN_RADIUS, width=BOTTOM_QUIT_W,
            font=('Microsoft YaHei UI', 8, 'bold'),
        ).pack(side='right', padx=(4, 12), pady=8)

        remote_bar = _make_bottom_bar(tab_remote_page)
        PillButton(
            remote_bar, '一键启动串流', self.start_remote,
            bg=PALETTE['CLAY'], hover_bg=PALETTE['CLAY_HOVER'], fg=PALETTE['WHITE'], border=None,
            icon=self._icons['bolt_white'], height=BOTTOM_BTN_H, radius=BOTTOM_BTN_RADIUS, width=BOTTOM_SLOT1_W,
            font=('Microsoft YaHei UI', 9, 'bold'),
        ).pack(side='left', padx=(12, 5), pady=8)
        PillButton(
            remote_bar, '停止并断开', self.stop,
            bg=PALETTE['CARD'], hover_bg=PALETTE['CARD_HOVER'], fg=PALETTE['INK'], border=PALETTE['LINE'],
            icon=self._icons['stop_red'], height=BOTTOM_BTN_H, radius=BOTTOM_BTN_RADIUS, width=BOTTOM_SLOT2_W,
            font=('Microsoft YaHei UI', 8, 'bold'),
        ).pack(side='left', padx=3, pady=8)
        PillButton(
            remote_bar, '刷新主机', self.scan_remote_hosts,
            bg=PALETTE['CARD'], hover_bg=PALETTE['CARD_HOVER'], fg=PALETTE['INK'], border=PALETTE['LINE'],
            icon=self._icons['refresh_ink'], height=BOTTOM_BTN_H, radius=BOTTOM_BTN_RADIUS, width=BOTTOM_SLOT3_W,
            font=('Microsoft YaHei UI', 8, 'bold'),
        ).pack(side='left', padx=3, pady=8)
        PillButton(
            remote_bar, '彻底退出', self.quit_app,
            bg=PALETTE['RED_BG'], hover_bg=PALETTE['RED_HOVER'], fg=PALETTE['RED'], border=PALETTE['RED_BORDER'],
            icon=self._icons.get('exit_red', self._icons['stop_red']), height=BOTTOM_BTN_H, radius=BOTTOM_BTN_RADIUS, width=BOTTOM_QUIT_W,
            font=('Microsoft YaHei UI', 8, 'bold'),
        ).pack(side='right', padx=(4, 12), pady=8)

        # Scrollable bodies keeping mode_host (5 cards) & mode_remote (3 cards) in a horizontal 2-col responsive grid
        self.mode_slot = self._nb._slot
        self.mode_host = _make_scrollable_tab(tab_host_page)
        self.mode_remote = _make_scrollable_tab(tab_remote_page)

        # ==================== HOST MODE (5 Cards Inside Tab 0, 2-Column Horizontal) ====================
        self.topo_card = tk.Frame(self.mode_host, bg=PALETTE['CARD'], highlightbackground=PALETTE['LINE'], highlightthickness=1, padx=12, pady=8)
        left_n = tk.Frame(self.topo_card, bg=PALETTE['CARD'])
        left_n.pack(side='left', fill='x', expand=True)
        tk.Label(left_n, image=self._icons['pc'], bg=PALETTE['CARD']).pack(side='left', padx=(0, 8))
        left_info = tk.Frame(left_n, bg=PALETTE['CARD'])
        left_info.pack(side='left')
        tk.Label(left_info, textvariable=self.pc_name_var, bg=PALETTE['CARD'], fg=PALETTE['INK'],
                 font=('Microsoft YaHei UI', 9, 'bold')).pack(anchor='w')
        id_row = tk.Frame(left_info, bg=PALETTE['CARD'])
        id_row.pack(anchor='w')
        tk.Label(id_row, textvariable=self.pc_id_var, bg=PALETTE['CARD'], fg=PALETTE['MUTED'],
                 font=('Consolas', 8)).pack(side='left', padx=(0, 6))
        PillButton(
            id_row, '重命名', self.rename_host_dialog,
            bg=PALETTE['PAPER'], hover_bg=PALETTE['OAT'], fg=PALETTE['INK'], border=PALETTE['LINE'],
            height=26, radius=8, font=('Microsoft YaHei UI', 8, 'bold'), width=68,
        ).pack(side='left')

        mid_n = tk.Frame(self.topo_card, bg=PALETTE['CARD'])
        mid_n.pack(side='left', padx=12)
        PillBadge(mid_n, '⇄  去中心化 P2P 加密通道  ⇄', PALETTE['OAT'], PALETTE['MUTED'], PALETTE['LINE'], height=24, font=('Microsoft YaHei UI', 8, 'bold')).pack()

        right_n = tk.Frame(self.topo_card, bg=PALETTE['CARD'])
        right_n.pack(side='left', fill='x', expand=True)
        tk.Label(right_n, image=self._icons['android'], bg=PALETTE['CARD']).pack(side='left', padx=(0, 8))
        right_info = tk.Frame(right_n, bg=PALETTE['CARD'])
        right_info.pack(side='left')
        tk.Label(right_info, text='控制端节点 (Mobile / PC)', bg=PALETTE['CARD'], fg=PALETTE['INK'], font=('Microsoft YaHei UI', 9, 'bold')).pack(anchor='w')
        tk.Label(right_info, textvariable=self.remote_identity_var, bg=PALETTE['CARD'], fg=PALETTE['MUTED'], font=('Microsoft YaHei UI', 8)).pack(anchor='w')

        cred_card = tk.Frame(self.mode_host, bg=PALETTE['CARD'], highlightbackground=PALETTE['LINE'], highlightthickness=1, padx=12, pady=10)
        step_title(cred_card, 1, '串流凭据与自启设置', '本地 Sunshine 与 Web 网关凭据（DPAPI 加密）及按模式重连设置')
        add_field(cred_card, 'Sunshine 管理员账号', self.user)
        add_field(cred_card, 'Sunshine 管理密码', self.password, True)
        tk.Checkbutton(
            cred_card, text='启用广域网 P2P 穿透（未直连时拒绝外网串流）', variable=self.wan,
            bg=PALETTE['CARD'], fg=PALETTE['MUTED'], activebackground=PALETTE['CARD'],
            selectcolor=PALETTE['PAPER'], font=('Microsoft YaHei UI', 8),
        ).pack(anchor='w')
        tk.Checkbutton(
            cred_card, text='开机自动启动并按上次选择模式重连', variable=self.autostart_var,
            command=self._on_toggle_autostart,
            bg=PALETTE['CARD'], fg=PALETTE['MUTED'], activebackground=PALETTE['CARD'],
            selectcolor=PALETTE['PAPER'], font=('Microsoft YaHei UI', 8),
        ).pack(anchor='w')

        et_host_card = tk.Frame(self.mode_host, bg=PALETTE['CARD'], highlightbackground=PALETTE['LINE'], highlightthickness=1, padx=12, pady=10)
        et_hdr = tk.Frame(et_host_card, bg=PALETTE['CARD'])
        et_hdr.pack(fill='x')
        tk.Label(et_hdr, text='步骤 2 · P2P 信令节点 (EasyTier)', bg=PALETTE['CARD'], fg=PALETTE['INK'], font=('Microsoft YaHei UI', 10, 'bold')).pack(side='left')
        self.et_summary = tk.StringVar(value='仅保留低延迟可达的信令中继节点用于 P2P 前置握手，屏蔽不可达节点')
        tk.Label(et_host_card, textvariable=self.et_summary, bg=PALETTE['CARD'], fg=PALETTE['MUTED'],
                 font=('Microsoft YaHei UI', 8), wraplength=380, justify='left').pack(anchor='w', pady=(4, 8))
        et_btns = tk.Frame(et_host_card, bg=PALETTE['CARD'])
        et_btns.pack(fill='x')
        et_btns.columnconfigure(0, weight=1, uniform='et_pair')
        et_btns.columnconfigure(1, weight=1, uniform='et_pair')
        self.et_edit_btn = PillButton(
            et_btns, f'信令节点列表 ({len(self._configured_peers())})', self.edit_peers,
            bg=PALETTE['OAT'], hover_bg=PALETTE['OAT_HOVER'], fg=PALETTE['INK'], border=PALETTE['LINE'],
            icon=self._icons['nodes_ink'], height=32, radius=9, width=1, font=('Microsoft YaHei UI', 8, 'bold'),
        )
        self.et_edit_btn.grid(row=0, column=0, sticky='ew', padx=(0, 6))
        self.et_scan_btn = PillButton(
            et_btns, '节点探测', self.rescan_peers,
            bg=PALETTE['PAPER'], hover_bg=PALETTE['OAT'], fg=PALETTE['INK'], border=PALETTE['LINE'],
            icon=self._icons['refresh_ink'], height=32, radius=9, width=1, font=('Microsoft YaHei UI', 8, 'bold'),
        )
        self.et_scan_btn.grid(row=0, column=1, sticky='ew')

        pair_card = tk.Frame(self.mode_host, bg=PALETTE['CARD'], highlightbackground=PALETTE['LINE'], highlightthickness=1, padx=12, pady=10)
        step_title(pair_card, 3, '控制端身份授权与配对', '移动端最多同时绑定 2 台手机（共享通道可分别单独解绑）；桌面端凭公钥绑定')
        ttl_row = tk.Frame(pair_card, bg=PALETTE['CARD'])
        ttl_row.pack(fill='x', pady=(0, 6))
        tk.Label(ttl_row, text='首次绑定有效期', bg=PALETTE['CARD'], fg=PALETTE['INK'], font=('Microsoft YaHei UI', 8, 'bold')).pack(side='left')
        ttl_menu = tk.OptionMenu(
            ttl_row, self.ticket_ttl_var, *[label for _, label in auth.TICKET_TTL_CHOICES],
            command=lambda _val: self._save_ticket_ttl(),
        )
        ttl_menu.configure(
            bg=PALETTE['PAPER'], fg=PALETTE['INK'], activebackground=PALETTE['OAT'], activeforeground=PALETTE['INK'],
            highlightbackground=PALETTE['LINE'], highlightthickness=1, relief='flat', font=('Microsoft YaHei UI', 8, 'bold'), bd=0,
        )
        ttl_menu['menu'].configure(bg=PALETTE['CARD'], fg=PALETTE['INK'], activebackground=PALETTE['PEACH'], font=('Microsoft YaHei UI', 9))
        ttl_menu.pack(side='right', fill='x', expand=True, padx=(8, 0))
        tk.Checkbutton(
            pair_card, text='已绑定桌面端凭公钥直接重连（首次绑定仍须 8 位动态码）',
            variable=self.trust_bound_pc_var,
            command=self._on_toggle_trust_bound_pc,
            bg=PALETTE['CARD'], fg=PALETTE['MUTED'], activebackground=PALETTE['CARD'],
            selectcolor=PALETTE['PAPER'], font=('Microsoft YaHei UI', 8),
        ).pack(anchor='w', pady=(0, 6))
        pair_row = tk.Frame(pair_card, bg=PALETTE['CARD'])
        pair_row.pack(fill='x')
        pair_row.columnconfigure(0, weight=1, uniform='auth_pair')
        pair_row.columnconfigure(1, weight=1, uniform='auth_pair')
        PillButton(
            pair_row, '移动端配对二维码', lambda: self.issue('phone'),
            bg=PALETTE['OAT'], hover_bg=PALETTE['OAT_HOVER'], fg=PALETTE['INK'], border=PALETTE['LINE'],
            icon=self._icons['qr_ink'], height=32, radius=9, width=1, font=('Microsoft YaHei UI', 8, 'bold'),
        ).grid(row=0, column=0, sticky='ew', padx=(0, 6))
        PillButton(
            pair_row, '桌面端授权令牌', lambda: self.issue('pc'),
            bg=PALETTE['PAPER'], hover_bg=PALETTE['OAT'], fg=PALETTE['INK'], border=PALETTE['LINE'],
            icon=self._icons['pc_ink'], height=32, radius=9, width=1, font=('Microsoft YaHei UI', 8, 'bold'),
        ).grid(row=0, column=1, sticky='ew')
        phones_hdr = tk.Frame(pair_card, bg=PALETTE['CARD'])
        phones_hdr.pack(fill='x', pady=(8, 4))
        self.phones_hdr_var = tk.StringVar(value=f'已绑定移动端 (0/{auth.MAX_BOUND_PHONES})')
        tk.Label(phones_hdr, textvariable=self.phones_hdr_var, bg=PALETTE['CARD'], fg=PALETTE['INK'],
                 font=('Microsoft YaHei UI', 8, 'bold')).pack(side='left')
        self.revoke_phones_btn = PillButton(
            phones_hdr, '全部吊销重签', self.revoke_all_phones,
            bg=PALETTE['RED_BG'], hover_bg=PALETTE['RED_HOVER'], fg=PALETTE['RED'], border=PALETTE['RED_BORDER'],
            height=22, radius=7, width=88, font=('Microsoft YaHei UI', 8, 'bold'),
        )
        self.revoke_phones_btn.pack(side='right')
        self.phones_list_frame = tk.Frame(pair_card, bg=PALETTE['CARD'])
        self.phones_list_frame.pack(fill='x')

        ctrl_card = tk.Frame(self.mode_host, bg=PALETTE['CARD'], highlightbackground=PALETTE['LINE'], highlightthickness=1, padx=12, pady=10)
        tk.Label(ctrl_card, text='步骤 4 · 运行状态与开机重连', bg=PALETTE['CARD'], fg=PALETTE['INK'], font=('Microsoft YaHei UI', 10, 'bold')).pack(anchor='w')
        tk.Label(ctrl_card, textvariable=self.status, bg=PALETTE['CARD'], fg=PALETTE['INK'], font=('Microsoft YaHei UI', 9, 'bold'), wraplength=380, justify='left').pack(anchor='w', pady=(4, 2))
        tk.Label(ctrl_card, textvariable=self.status_sub, bg=PALETTE['CARD'], fg=PALETTE['MUTED'], font=('Microsoft YaHei UI', 8), wraplength=380, justify='left').pack(anchor='w', pady=(0, 6))
        tk.Label(
            ctrl_card, textvariable=self.host_endpoint_var, bg=PALETTE['PAPER'], fg=PALETTE['INK'],
            highlightbackground=PALETTE['LINE'], highlightthickness=1, padx=8, pady=5,
            font=('Consolas', 8), anchor='w', justify='left', wraplength=380,
        ).pack(fill='x')

        bind_responsive_grid(self.mode_host, [self.topo_card], [(cred_card, et_host_card), (pair_card, ctrl_card)], break_w=640)

        # ==================== REMOTE CONTROL MODE (3 Cards Inside Tab 1, 2-Column Horizontal) ====================
        self.remote_hosts_card = tk.Frame(self.mode_remote, bg=PALETTE['CARD'], highlightbackground=PALETTE['LINE'], highlightthickness=1, padx=12, pady=10)
        rh_hdr = tk.Frame(self.remote_hosts_card, bg=PALETTE['CARD'])
        rh_hdr.pack(fill='x', pady=(0, 6))
        self.remote_hosts_title = tk.Label(rh_hdr, text='当前可连接的 P2P 被控端', bg=PALETTE['CARD'], fg=PALETTE['INK'], font=('Microsoft YaHei UI', 10, 'bold'))
        self.remote_hosts_title.pack(side='left')
        PillButton(
            rh_hdr, '刷新', self.scan_remote_hosts,
            bg=PALETTE['PAPER'], hover_bg=PALETTE['OAT'], fg=PALETTE['INK'], border=PALETTE['LINE'],
            icon=self._icons['refresh_ink'], height=26, radius=8, font=('Microsoft YaHei UI', 8, 'bold'), width=68,
        ).pack(side='right')
        self.remote_more_btn = PillButton(
            rh_hdr, '⋮', self._open_remote_overflow_menu,
            bg=PALETTE['OAT'], hover_bg=PALETTE['OAT_HOVER'], fg=PALETTE['INK'], border=PALETTE['LINE'],
            height=26, radius=8, font=('Microsoft YaHei UI', 9, 'bold'), width=56,
        )
        self.remote_hosts_list = tk.Frame(self.remote_hosts_card, bg=PALETTE['CARD'])
        self.remote_hosts_list.pack(fill='x')

        remote_cred = tk.Frame(self.mode_remote, bg=PALETTE['CARD'], highlightbackground=PALETTE['LINE'], highlightthickness=1, padx=12, pady=10)
        step_title(remote_cred, 1, '新增绑定与重连验证', '首次需填入配对令牌 + 手机动态码；绑定后点上方磁贴直接用本地私钥重连')
        add_field(remote_cred, '首次配对授权令牌（已绑定主机请留空）', self.ticket, True)
        add_field(remote_cred, '手机 8 位动态码（已绑定且主机允许免确认时可留空）', self.code)

        remote_ctrl = tk.Frame(self.mode_remote, bg=PALETTE['CARD'], highlightbackground=PALETTE['LINE'], highlightthickness=1, padx=12, pady=10)
        tk.Label(remote_ctrl, text='步骤 2 · P2P 会话状态', bg=PALETTE['CARD'], fg=PALETTE['INK'], font=('Microsoft YaHei UI', 10, 'bold')).pack(anchor='w')
        tk.Label(remote_ctrl, textvariable=self.status, bg=PALETTE['CARD'], fg=PALETTE['RUST'],
                 font=('Microsoft YaHei UI', 9, 'bold'), wraplength=380, justify='left').pack(anchor='w', pady=(4, 4))
        tk.Label(remote_ctrl, textvariable=self.status_sub, bg=PALETTE['CARD'], fg=PALETTE['MUTED'],
                 font=('Microsoft YaHei UI', 8), wraplength=380, justify='left').pack(anchor='w', pady=(0, 6))
        tk.Label(
            remote_ctrl, textvariable=self.remote_stream_url_var, bg=PALETTE['PAPER'], fg=PALETTE['INK'],
            highlightbackground=PALETTE['LINE'], highlightthickness=1, padx=8, pady=5,
            font=('Consolas', 8), anchor='w', justify='left', wraplength=380,
        ).pack(fill='x', pady=(0, 8))
        rem_act_row = tk.Frame(remote_ctrl, bg=PALETTE['CARD'])
        rem_act_row.pack(fill='x')
        rem_act_row.columnconfigure(0, weight=1, uniform='rem_act')
        rem_act_row.columnconfigure(1, weight=1, uniform='rem_act')
        rem_act_row.columnconfigure(2, weight=1, uniform='rem_act')
        self.remote_open_btn = PillButton(
            rem_act_row, '打开串流界面', self._open_remote_stream_url,
            bg=PALETTE['CLAY'], hover_bg=PALETTE['CLAY_HOVER'], fg=PALETTE['WHITE'], border=None,
            icon=self._icons['globe_white'], height=32, radius=9, width=1, font=('Microsoft YaHei UI', 8, 'bold'),
        )
        self.remote_open_btn.grid(row=0, column=0, sticky='ew', padx=(0, 5))
        self.remote_open_btn.set_enabled(False)
        self.remote_settings_btn = PillButton(
            rem_act_row, '画质与防黑边设置', self._open_remote_settings_url,
            bg=PALETTE['SAGE'], hover_bg=PALETTE['SAGE'], fg=PALETTE['GREEN'], border=PALETTE['LINE'],
            icon=self._icons.get('settings_ink', self._icons['globe_ink']), height=32, radius=9, width=1, font=('Microsoft YaHei UI', 8, 'bold'),
        )
        self.remote_settings_btn.grid(row=0, column=1, sticky='ew', padx=(0, 5))
        self.remote_settings_btn.set_enabled(False)
        self.remote_copy_btn = PillButton(
            rem_act_row, '复制串流地址', self._copy_remote_stream_url,
            bg=PALETTE['OAT'], hover_bg=PALETTE['OAT_HOVER'], fg=PALETTE['INK'], border=PALETTE['LINE'],
            icon=self._icons['copy_ink'], height=32, radius=9, width=1, font=('Microsoft YaHei UI', 8, 'bold'),
        )
        self.remote_copy_btn.grid(row=0, column=2, sticky='ew')
        self.remote_copy_btn.set_enabled(False)

        bind_responsive_grid(self.mode_remote, [self.remote_hosts_card], [(remote_cred, remote_ctrl)], break_w=640)

        # ==================== LOG & TELEMETRY TAB (Tab 2 matching Hub Log Console) ====================
        log_top = tk.Frame(tab_log_page, bg=PALETTE['PAPER'])
        log_top.pack(fill='x', padx=14, pady=(6, 6))
        tk.Label(log_top, text='实时运行日志与连接遥测', bg=PALETTE['PAPER'], fg=PALETTE['MUTED'], font=('Microsoft YaHei UI', 9, 'bold')).pack(side='left')
        PillButton(
            log_top, '清空日志', self._clear_logs,
            bg=PALETTE['RED_BG'], hover_bg=PALETTE['RED_HOVER'], fg=PALETTE['RED'], border=PALETTE['RED_BORDER'],
            icon=self._icons.get('trash_ink', self._icons['stop_red']), height=LOG_BTN_H, radius=LOG_BTN_RADIUS, width=LOG_BTN_W, font=('Microsoft YaHei UI', 8, 'bold'),
        ).pack(side='right', padx=(6, 0))
        PillButton(
            log_top, '复制日志', self._copy_logs,
            bg=PALETTE['OAT'], hover_bg=PALETTE['OAT_HOVER'], fg=PALETTE['INK'], border=PALETTE['LINE'],
            icon=self._icons.get('copy_ink', self._icons['refresh_ink']), height=LOG_BTN_H, radius=LOG_BTN_RADIUS, width=LOG_BTN_W, font=('Microsoft YaHei UI', 8, 'bold'),
        ).pack(side='right', padx=(6, 0))
        PillButton(
            log_top, '组件校验', self.prepare_easytier_manual,
            bg=PALETTE['CARD'], hover_bg=PALETTE['CARD_HOVER'], fg=PALETTE['INK'], border=PALETTE['LINE'],
            icon=self._icons['nodes_ink'], height=LOG_BTN_H, radius=LOG_BTN_RADIUS, width=LOG_BTN_W, font=('Microsoft YaHei UI', 8, 'bold'),
        ).pack(side='right')

        self.status_card = tk.Frame(tab_log_page, bg=PALETTE['CARD'], highlightbackground=PALETTE['LINE'], highlightthickness=1, padx=14, pady=10)
        self.status_card.pack(fill='x', padx=14, pady=(0, 8))
        tk.Label(self.status_card, text='运行状态遥测', bg=PALETTE['CARD'], fg=PALETTE['MUTED'], font=('Microsoft YaHei UI', 8, 'bold')).pack(anchor='w')
        tk.Label(self.status_card, textvariable=self.status, bg=PALETTE['CARD'], fg=PALETTE['INK'], font=('Microsoft YaHei UI', 9, 'bold'), wraplength=700, justify='left').pack(anchor='w', pady=(2, 0))
        tk.Label(self.status_card, textvariable=self.status_sub, bg=PALETTE['CARD'], fg=PALETTE['MUTED'], font=('Microsoft YaHei UI', 8), wraplength=700, justify='left').pack(anchor='w', pady=(2, 0))

        con_wrap = tk.Frame(tab_log_page, bg=PALETTE['CONSOLE_BG'], highlightbackground=PALETTE['LINE'], highlightthickness=1)
        con_wrap.pack(fill='both', expand=True, padx=14, pady=(0, 12))
        con_vsb = tk.Scrollbar(con_wrap, orient='vertical')
        self._log_box = tk.Text(
            con_wrap, bg=PALETTE['CONSOLE_BG'], fg=PALETTE['CONSOLE_FG'], insertbackground=PALETTE['CONSOLE_FG'],
            relief='flat', bd=0, padx=10, pady=8, font=('Consolas', 9), state='disabled', wrap='word',
            yscrollcommand=con_vsb.set,
        )
        con_vsb.configure(command=self._log_box.yview)
        self._log_box.pack(side='left', fill='both', expand=True)
        con_vsb.pack(side='right', fill='y')

        self.status.trace_add('write', lambda *_a: self._refresh_badges())
        self._switch_mode('host')
        self._refresh_identity_views()
        self._refresh_badges()
        self._refresh_et_card()

        self._poll_after_id = self.root.after(25, self._poll_ui_queue)
        self.root.after(120, self.rescan_peers)
        last_role = str(self.state.get('last_mode') or 'host')
        if reconnect_mode == 'remote' and 'remote' in self.state:
            self._switch_mode('remote')
            self.status.set('OTA 升级完成，正在自动重连远端主机...')
            self.root.after(220, self.start_remote)
        elif reconnect_mode == 'host' and self.user.get().strip() and self.password.get():
            self._switch_mode('host')
            self.host_wanted = True
            self.status.set('OTA 升级完成，正在自动恢复主机串流服务与监听...')
            self.root.after(180, self.start_host)
        elif last_role == 'remote' and ('remote' in self.state or self._get_remotes()):
            self._switch_mode('remote')
            self.status.set('已恢复控制端模式并扫描可连主机')
        elif self.user.get().strip() and self.password.get() and ('phone' in self.state or 'pc' in self.state):
            self.host_wanted = True
            self.status.set('检测到已授权设备，正在自动启动串流服务并监听连接...')
            self.root.after(180, self.start_host)

    def _on_toggle_autostart(self):
        want = bool(self.autostart_var.get())
        cfg = load_config()
        cfg.register_autostart = want
        cfg.client_mode = 'direct'
        save_config(cfg)
        if want:
            register_autostart(self._set_status)
        else:
            unregister_autostart(self._set_status)

    def _on_toggle_trust_bound_pc(self):
        val = bool(self.trust_bound_pc_var.get())
        self.state['trust_bound_pc'] = val
        save(self.state)
        self._set_status('已开启：已绑定桌面端可凭公钥直接免二次确认重连' if val else '已关闭：已绑定桌面端重连仍需手机 8 位动态码或在线审批')

    def elevate_restart(self):
        if self._on_elevate is not None:
            self._on_elevate()
            return
        cfg = load_config()
        cfg.client_mode = 'direct'
        save_config(cfg)
        self.suspend_for_switch(stop_sunshine=True)
        if relaunch_as_admin('--direct'):
            self.close()

    def _configured_peers(self):
        return list(self.state.get('peers') or bootstrap.DEFAULT_PEERS)

    def _switch_mode(self, mode):
        self.mode = mode
        if self.state.get('last_mode') != mode:
            self.state['last_mode'] = mode
            with contextlib.suppress(Exception):
                save(self.state)
        if hasattr(self, '_nb') and self._nb is not None:
            want_idx = 0 if mode == 'host' else 1
            if self._nb.select() != want_idx:
                self._nb.select(want_idx)
        if mode == 'host':
            self.status_sub.set('按步骤顺序完成：服务凭据配置 → 信令节点筛选 → 设备授权配对 → 启动串流服务')
        else:
            self.status_sub.set('选择已绑定 P2P 被控端一键连接，或填入新授权令牌添加设备')
            self._refresh_remote_hosts()
            self.scan_remote_hosts()

    def _get_remotes(self):
        remotes = self.state.get('remotes')
        if not isinstance(remotes, dict):
            remotes = {}
        cur = self.state.get('remote')
        if isinstance(cur, dict) and cur.get('host') and cur['host'] not in remotes:
            remotes = dict(remotes)
            remotes[cur['host']] = cur
            self.state['remotes'] = remotes
            save(self.state)
        return remotes

    def _store_remote(self, profile):
        remotes = dict(self._get_remotes())
        remotes[profile['host']] = profile
        self.state['remotes'] = remotes
        self.state['remote'] = profile
        save(self.state)

    def _remote_host_status(self, h_pub, wan_ready):
        lan_ip = self.remote_lan_ips.get(h_pub)
        if self.active_remote_host == h_pub:
            return '● 已直连', PALETTE['GREEN']
        if lan_ip:
            return f'● 局域网 {lan_ip}', PALETTE['GREEN']
        if wan_ready:
            return '● P2P 就绪', PALETTE['RUST']
        return '● 已绑定', PALETTE['MUTED']

    def _show_remote_tile_menu(self, event, h_pub, r_name):
        menu = tk.Menu(self.root, tearoff=0, bg=PALETTE['CARD'], fg=PALETTE['INK'],
                       activebackground=PALETTE['PEACH'], activeforeground=PALETTE['INK'], font=('Segoe UI', 9))
        menu.add_command(label=f'连接 {r_name}', command=lambda p=h_pub: self.connect_remote_host(p))
        menu.add_command(label='重命名', command=lambda p=h_pub: self.rename_remote_dialog(p))
        menu.add_separator()
        menu.add_command(label=f'删除 {r_name}', command=lambda p=h_pub: self.remove_remote_host(p))
        with _suppress_tk():
            menu.tk_popup(event.x_root, event.y_root)

    def _open_remote_overflow_menu(self):
        remotes = list(self._get_remotes().items())
        overflow = remotes[6:]
        if not overflow:
            return
        wan_ready = any(r is not None for _u, r in self.probe_results)
        menu = tk.Menu(self.root, tearoff=0, bg=PALETTE['CARD'], fg=PALETTE['INK'],
                       activebackground=PALETTE['PEACH'], activeforeground=PALETTE['INK'], font=('Segoe UI', 9))
        for h_pub, prof in overflow:
            r_id = auth.host_code(h_pub)
            r_name = str(prof.get('name') or '').strip() or f'主机 ({r_id})'
            st_text, _ = self._remote_host_status(h_pub, wan_ready)
            sub = tk.Menu(menu, tearoff=0, bg=PALETTE['CARD'], fg=PALETTE['INK'],
                          activebackground=PALETTE['PEACH'], activeforeground=PALETTE['INK'], font=('Segoe UI', 9))
            sub.add_command(label=f'连接 {r_name}', command=lambda p=h_pub: self.connect_remote_host(p))
            sub.add_command(label='重命名', command=lambda p=h_pub: self.rename_remote_dialog(p))
            sub.add_separator()
            sub.add_command(label=f'删除 {r_name}', command=lambda p=h_pub: self.remove_remote_host(p))
            menu.add_cascade(label=f'{r_name} · {r_id} ({st_text})', menu=sub)
        bx = self.remote_more_btn.winfo_rootx()
        by = self.remote_more_btn.winfo_rooty() + self.remote_more_btn.winfo_height() + 2
        with _suppress_tk():
            menu.tk_popup(bx, by)

    def _refresh_remote_hosts(self):
        if not self.running or not hasattr(self, 'remote_hosts_list'):
            return
        for w in list(self.remote_hosts_list.winfo_children()):
            w.destroy()
        remotes = self._get_remotes()
        items = list(remotes.items())
        if hasattr(self, 'remote_hosts_title'):
            suffix = f' ({len(items)})' if items else ''
            self.remote_hosts_title.configure(text=f'当前可连接的 P2P 被控端{suffix}')
        if hasattr(self, 'remote_more_btn'):
            if len(items) > 6:
                self.remote_more_btn.configure_style(text=f'⋮ +{len(items) - 6}')
                if not self.remote_more_btn.winfo_manager():
                    self.remote_more_btn.pack(side='right', padx=(0, 6))
            else:
                self.remote_more_btn.pack_forget()
        if not items:
            tk.Label(
                self.remote_hosts_list,
                text='暂无已绑定的 P2P 被控端 · 请在下方步骤 1 填入桌面端授权令牌完成首次绑定',
                bg=PALETTE['CARD'], fg=PALETTE['MUTED'], font=('Segoe UI', 8), wraplength=440, justify='left',
            ).pack(anchor='w', pady=2)
            return
        cur_host = (self.state.get('remote') or {}).get('host')
        wan_ready = any(r is not None for _u, r in self.probe_results)
        visible = items[:6]
        for col in range(3):
            self.remote_hosts_list.columnconfigure(col, weight=1, uniform='rhost')
        for idx, (h_pub, prof) in enumerate(visible):
            selected = (h_pub == cur_host)
            r_id = auth.host_code(h_pub)
            r_name = str(prof.get('name') or '').strip() or f'主机 ({r_id})'
            short_name = (r_name[:10] + '…') if len(r_name) > 11 else r_name
            st_text, st_fg = self._remote_host_status(h_pub, wan_ready)
            tile_bg = PALETTE['PEACH'] if selected else PALETTE['PAPER']
            tile = tk.Frame(
                self.remote_hosts_list, bg=tile_bg, cursor='hand2',
                highlightbackground=PALETTE['CLAY'] if selected else PALETTE['LINE'],
                highlightthickness=1, padx=8, pady=7,
            )
            tile.grid(row=idx // 3, column=idx % 3, sticky='nsew',
                      padx=(0, 6 if idx % 3 < 2 else 0), pady=(0, 6 if idx // 3 == 0 and len(visible) > 3 else 0))

            top = tk.Frame(tile, bg=tile_bg, cursor='hand2')
            top.pack(fill='x')
            ico_lbl = tk.Label(top, image=self._icons['pc_sm'], bg=tile_bg, cursor='hand2')
            ico_lbl.pack(side='left', padx=(0, 5))
            id_lbl = tk.Label(top, text=r_id[:6], bg=tile_bg, fg=PALETTE['MUTED'], font=('Consolas', 7), cursor='hand2')
            id_lbl.pack(side='right')
            name_lbl = tk.Label(tile, text=short_name, bg=tile_bg, fg=PALETTE['INK'],
                                font=('Segoe UI', 8, 'bold'), anchor='w', cursor='hand2')
            name_lbl.pack(fill='x', pady=(3, 1))
            st_lbl = tk.Label(tile, text=st_text, bg=tile_bg, fg=st_fg, font=('Segoe UI', 7), anchor='w', cursor='hand2')
            st_lbl.pack(fill='x')

            for widget in (tile, top, ico_lbl, id_lbl, name_lbl, st_lbl):
                widget.bind('<Button-1>', lambda _e, p=h_pub: self.connect_remote_host(p))
                widget.bind('<Button-3>', lambda e, p=h_pub, n=r_name: self._show_remote_tile_menu(e, p, n))

    def scan_remote_hosts(self):
        remotes = dict(self._get_remotes())
        if not remotes:
            self._refresh_remote_hosts()
            return
        def worker():
            found = {}
            for h_pub, prof in remotes.items():
                sec = prof.get('secret')
                if not sec:
                    continue
                with contextlib.suppress(Exception):
                    ip = bootstrap.discover(sec)
                    if ip:
                        found[h_pub] = ip
            def apply():
                if not self.running:
                    return
                self.remote_lan_ips = found
                self._refresh_remote_hosts()
            self._ui(apply)
        threading.Thread(target=worker, daemon=True).start()

    def connect_remote_host(self, host_pub):
        remotes = self._get_remotes()
        prof = remotes.get(host_pub)
        if not prof:
            return
        self._store_remote(prof)
        self._refresh_identity_views()
        self.start_remote()

    def remove_remote_host(self, host_pub):
        remotes = dict(self._get_remotes())
        if host_pub not in remotes:
            return
        name = str(remotes[host_pub].get('name') or auth.host_code(host_pub))
        if not messagebox.askyesno('移除已绑定主机', f'确定从列表中移除“{name}”吗？之后如需连接需重新填入授权令牌。'):
            return
        remotes.pop(host_pub, None)
        self.state['remotes'] = remotes
        if (self.state.get('remote') or {}).get('host') == host_pub:
            if remotes:
                self.state['remote'] = next(iter(remotes.values()))
            else:
                self.state.pop('remote', None)
        save(self.state)
        self._refresh_identity_views()

    def _refresh_identity_views(self):
        if not self.running:
            return
        local_name = str(self.state.get('name') or socket.gethostname()).strip() or 'PC-Host'
        self.pc_name_var.set(local_name)
        self.pc_id_var.set(f'识别 ID: {self.host_id}')
        rem = self.state.get('remote')
        if isinstance(rem, dict) and rem.get('host'):
            r_id = auth.host_code(rem['host'])
            r_name = str(rem.get('name') or '').strip() or f'被控主机 ({r_id})'
            self.remote_identity_var.set(f'目标主机: {r_name}  ·  识别 ID: {r_id}')
        else:
            self.remote_identity_var.set('尚未绑定远端被控主机')
        self._refresh_remote_hosts()

    def apply_local_rename(self, name, ts=None, push_peers=True):
        clean = str(name or '').strip()[:40]
        if not clean:
            return
        ts = int(time.time() * 1000) if ts is None else int(ts)
        if ts < int(self.state.get('name_ts') or 0):
            return
        self.state['name'] = clean
        self.state['name_ts'] = ts
        save(self.state)
        self._refresh_identity_views()
        if push_peers and self.active_host is not None:
            self._submit(self.active_host.broadcast_name(clean, ts))

    def _ui(self, fn):
        if not self.running:
            return
        if threading.get_ident() == self._ui_tid:
            with _suppress_tk():
                fn()
        else:
            self._ui_queue.put(fn)

    def _set_status(self, msg):
        text = str(msg)
        ts = time.strftime('%H:%M:%S')
        line = f'[{ts}] {text}'
        self._logs.append(line)
        if len(self._logs) > 400:
            self._logs = self._logs[-300:]
        def apply():
            self.status.set(text)
            if self._log_box is not None:
                with _suppress_tk():
                    self._log_box.configure(state='normal')
                    self._log_box.insert('end', line + '\n')
                    self._log_box.see('end')
                    self._log_box.configure(state='disabled')
        self._ui(apply)

    def _copy_logs(self):
        with _suppress_tk():
            self.root.clipboard_clear()
            self.root.clipboard_append('\n'.join(self._logs))
            self.status.set('已复制 Direct 运行日志到剪贴板')

    def _clear_logs(self):
        self._logs.clear()
        if self._log_box is not None:
            with _suppress_tk():
                self._log_box.configure(state='normal')
                self._log_box.delete('1.0', 'end')
                self._log_box.configure(state='disabled')

    def prepare_easytier_manual(self):
        self._set_status('正在检查并校验 EasyTier P2P 运行时组件...')
        def work():
            try:
                t = bootstrap.ensure_windows_tier(app_base_dir() / '.runtime' / 'easytier', self._set_status)
                ready = bool((t.library and Path(t.library).is_file()) or (t.executable and Path(t.executable).is_file()))
                if ready:
                    self._set_status('EasyTier 与本地运行时检查完成，可立即启动 P2P 直连')
                else:
                    self._set_status('EasyTier 组件未就绪，请检查网络连接后重试')
            except Exception as exc:
                self._set_status(f'EasyTier 下载校验失败: {exc}')
        threading.Thread(target=work, daemon=True).start()

    def _drain_ui_queue(self):
        for _ in range(128):
            try:
                fn = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            if self.running:
                with _suppress_tk():
                    fn()

    def _poll_ui_queue(self):
        if not self.running:
            return
        self._drain_ui_queue()
        with _suppress_tk():
            self._poll_after_id = self.root.after(25, self._poll_ui_queue)

    def _ensure_net_loop(self):
        with self._net_lock:
            if self._net_loop is not None and not self._net_loop.is_closed():
                return self._net_loop
            ready = threading.Event()
            holder = {}

            def runner():
                if os.name == 'nt':
                    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
                _prevent_background_throttling()
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                holder['loop'] = loop
                ready.set()
                try:
                    loop.run_forever()
                finally:
                    pending = asyncio.all_tasks(loop)
                    for t in pending:
                        t.cancel()
                    if pending:
                        loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
                    loop.close()

            self._net_thread = threading.Thread(target=runner, name='LumiNoxeDirectNet', daemon=True)
            self._net_thread.start()
            ready.wait(5)
            self._net_loop = holder.get('loop')
            return self._net_loop

    def _submit(self, coro):
        try:
            asyncio.get_running_loop()
            return asyncio.create_task(coro)
        except RuntimeError:
            loop = self._ensure_net_loop()
            return asyncio.run_coroutine_threadsafe(coro, loop)

    def _shutdown_net_loop(self):
        deadline = time.monotonic() + 4.0
        while self.task is not None and not self.task.done() and time.monotonic() < deadline:
            time.sleep(0.03)
        loop = self._net_loop
        thread = self._net_thread
        if loop is not None and not loop.is_closed():
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(loop.stop)
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)
        self._net_loop = None
        self._net_thread = None

    def rename_host_dialog(self):
        self._open_rename_dialog(
            title='重命名本机被控端',
            subtitle=f'识别 ID: {self.host_id}（修改后将实时同步至已连接的手机与控制端）',
            initial=str(self.state.get('name') or ''),
            on_save=lambda n: self.apply_local_rename(n, push_peers=True),
        )

    def rename_remote_dialog(self, host_pub=None):
        remotes = self._get_remotes()
        rem = remotes.get(host_pub) if host_pub else self.state.get('remote')
        if not isinstance(rem, dict) or not rem.get('host'):
            messagebox.showinfo('提示', '请先输入授权令牌或连接一次远端被控主机后再重命名。')
            return
        r_id = auth.host_code(rem['host'])
        def on_save(n):
            clean = n.strip()[:40]
            if not clean:
                return
            ts = int(time.time() * 1000)
            rem['name'] = clean
            rem['name_ts'] = ts
            self._store_remote(rem)
            self._refresh_identity_views()
            lnk = self.active_remote_link
            if lnk is not None and not lnk.closed.is_set() and self.active_remote_host == rem.get('host'):
                payload = b'RENAME ' + auth.canonical({'name': clean, 'ts': ts})
                self._submit(gateway.exchange(lnk, payload, 256))
        self._open_rename_dialog(
            title='重命名远端被控主机',
            subtitle=f'识别 ID: {r_id}（修改后将同步至被控端及同组客户端）',
            initial=str(rem.get('name') or ''),
            on_save=on_save,
        )

    def _open_rename_dialog(self, title, subtitle, initial, on_save):
        popup = tk.Toplevel(self.root)
        popup.title(title)
        popup.configure(bg=PALETTE['PAPER'])
        popup.resizable(False, False)
        _apply_ico(popup)
        wrap = tk.Frame(popup, bg=PALETTE['PAPER'], padx=20, pady=18)
        wrap.pack(fill='both', expand=True)
        tk.Label(wrap, text=title, bg=PALETTE['PAPER'], fg=PALETTE['INK'], font=('Georgia', 14, 'bold')).pack(anchor='w')
        tk.Label(wrap, text=subtitle, bg=PALETTE['PAPER'], fg=PALETTE['MUTED'], font=('Segoe UI', 8), wraplength=360, justify='left').pack(anchor='w', pady=(4, 10))
        var = tk.StringVar(value=initial)
        ent = tk.Entry(wrap, textvariable=var, width=38, bg=PALETTE['CARD'], fg=PALETTE['INK'], relief='flat',
                       highlightbackground=PALETTE['LINE'], highlightcolor=PALETTE['CLAY'], highlightthickness=1, font=('Segoe UI', 10))
        ent.pack(fill='x', ipady=7, pady=(0, 12))
        ent.focus_set()
        def submit():
            val = var.get().strip()[:40]
            if not val:
                return
            on_save(val)
            popup.destroy()
        row = tk.Frame(wrap, bg=PALETTE['PAPER'])
        row.pack(fill='x')
        PillButton(row, '取消', popup.destroy, bg=PALETTE['OAT'], hover_bg=PALETTE['OAT_HOVER'],
                   fg=PALETTE['INK'], border=PALETTE['LINE'], height=36, radius=10).pack(side='left', fill='x', expand=True, padx=(0, 8))
        PillButton(row, '保存并同步', submit, bg=PALETTE['CLAY'], hover_bg=PALETTE['CLAY_HOVER'],
                   fg=PALETTE['WHITE'], height=36, radius=10).pack(side='left', fill='x', expand=True)

    def _refresh_badges(self):
        if not self.running:
            return
        st = self.status.get()
        if any(k in st for k in ('已直连', '已建立', '监听 P2P', '等待直连')):
            self.header_badge.set_badge('● 监听运行中', PALETTE['SAGE'], PALETTE['GREEN'])
            self.pc_badge.set_badge('主机: 运行中', PALETTE['SAGE'], PALETTE['GREEN'])
        elif any(k in st for k in ('失败', '缺少', '未就绪', '拒绝', '波动', '鉴权')):
            self.header_badge.set_badge('● 状态异常', PALETTE['RED_BG'], PALETTE['RED'], PALETTE['RED_BORDER'])
            self.pc_badge.set_badge('主机: 异常', PALETTE['RED_BG'], PALETTE['RED'], PALETTE['RED_BORDER'])
        elif self.task is not None or self.host_wanted or '正在' in st:
            self.header_badge.set_badge('● 建链中', PALETTE['PEACH'], PALETTE['RUST'])
            self.pc_badge.set_badge('主机: 启动中', PALETTE['PEACH'], PALETTE['RUST'])
        else:
            self.header_badge.set_badge('● 服务未启动', PALETTE['OAT'], PALETTE['INK'], PALETTE['LINE'])
            self.pc_badge.set_badge('主机: 未启动', PALETTE['OAT'], PALETTE['MUTED'])

        phones = auth.get_phones(self.state)
        if phones:
            self.peer_badge.set_badge(f'已绑手机 {len(phones)}/{auth.MAX_BOUND_PHONES}', PALETTE['SAGE'], PALETTE['GREEN'])
        elif 'phone' in self.state:
            self.peer_badge.set_badge('待认证配对', PALETTE['PEACH'], PALETTE['RUST'])
        else:
            self.peer_badge.set_badge('未绑定', PALETTE['OAT'], PALETTE['MUTED'])
        self._refresh_bound_phones_list(phones)

        if self.task is not None:
            self.start_btn.configure_style(
                text='服务监听运行中',
                bg=PALETTE['GREEN'], hover_bg=PALETTE['GREEN_HOVER'], fg=PALETTE['WHITE'],
            )
        else:
            self.start_btn.configure_style(
                text='一键启动服务',
                bg=PALETTE['CLAY'], hover_bg=PALETTE['CLAY_HOVER'], fg=PALETTE['WHITE'],
            )

    def _refresh_et_card(self):
        if not self.running:
            return
        peers = self._configured_peers()
        btn_txt = f'信令节点列表 ({len(peers)})'
        self.et_edit_btn.configure_style(text=btn_txt)
        if self.scan_in_progress:
            self.et_badge.set_badge('● 节点探测中', PALETTE['PEACH'], PALETTE['RUST'])
            self.et_summary.set(f'正在并行探测 {len(peers)} 个 EasyTier 信令节点连通性，不可达节点将被自动剔除...')
            self.et_scan_btn.set_enabled(False)
            return
        self.et_scan_btn.set_enabled(True)
        if not self.probe_results:
            self.et_badge.set_badge(f'共 {len(peers)} 节点', PALETTE['OAT'], PALETTE['MUTED'])
            self.et_summary.set('仅保留低延迟可达的信令节点用于 P2P 前置握手，屏蔽不可达公网节点')
            return
        ok = sorted([(u, r) for u, r in self.probe_results if r is not None], key=lambda x: x[1])
        dead = max(0, len(self.probe_results) - len(ok))
        if ok:
            badge_txt = f'● 可用 {len(ok)}/{len(self.probe_results)} · {ok[0][1]}ms'
            self.et_badge.set_badge(badge_txt, PALETTE['SAGE'], PALETTE['GREEN'])
            preview = '  '.join(f'✓ {u.split("://", 1)[-1].split(":", 1)[0]}({r}ms)' for u, r in ok[:2])
            extra = f' 等{len(ok)}节点' if len(ok) > 2 else ''
            tail = f' · 已剔除 {dead} 个不可达节点' if dead > 0 else ' · 全部可达'
            self.et_summary.set(f'{preview}{extra}{tail}')
        else:
            self.et_badge.set_badge(f'● 0/{len(self.probe_results)} 不可达', PALETTE['RED_BG'], PALETTE['RED'], PALETTE['RED_BORDER'])
            self.et_summary.set('当前配置节点均不可达（已全部屏蔽），请打开节点列表更换或检查网络连通性')

    def rescan_peers(self):
        if self.scan_in_progress:
            return
        peers = self._configured_peers()
        self.scan_in_progress = True
        self._refresh_et_card()

        def worker():
            _reachable, results = bootstrap.filter_reachable_peers(peers)
            def apply():
                if not self.running:
                    return
                self.scan_in_progress = False
                self.probe_results = results
                self._refresh_et_card()
            self._ui(apply)

        threading.Thread(target=worker, daemon=True).start()

    def _close_paired_popup(self, role):
        popup = self._qr_popups.get(role)
        if popup is not None and popup.winfo_exists():
            popup.destroy()
        self._qr_popups.pop(role, None)
        self._refresh_badges()

    def _refresh_bound_phones_list(self, phones=None):
        if not hasattr(self, 'phones_list_frame'):
            return
        if phones is None:
            phones = auth.get_phones(self.state)
        self.phones_hdr_var.set(f'已绑定移动端 ({len(phones)}/{auth.MAX_BOUND_PHONES})')
        for w in self.phones_list_frame.winfo_children():
            w.destroy()
        active_map = getattr(self.active_host, 'active_phones', {}) if self.active_host else {}
        if not phones:
            tk.Label(
                self.phones_list_frame,
                text=f'暂未绑定移动端，点击上方「移动端配对二维码」可绑定 1~{auth.MAX_BOUND_PHONES} 台手机',
                bg=PALETTE['PAPER'], fg=PALETTE['MUTED'], font=('Microsoft YaHei UI', 8),
                highlightbackground=PALETTE['LINE'], highlightthickness=1, padx=8, pady=5, anchor='w',
            ).pack(fill='x')
            return
        for entry in phones:
            pub = entry['pub']
            label = entry.get('label') or '移动端'
            online = bool(pub in active_map and not active_map[pub].closed.is_set())
            row = tk.Frame(self.phones_list_frame, bg=PALETTE['PAPER'], highlightbackground=PALETTE['LINE'],
                           highlightthickness=1, padx=8, pady=4)
            row.pack(fill='x', pady=(0, 4))
            dot_fg = PALETTE['GREEN'] if online else PALETTE['MUTED']
            dot_txt = '● 在线' if online else '○ 离线'
            tk.Label(row, text=dot_txt, bg=PALETTE['PAPER'], fg=dot_fg, font=('Microsoft YaHei UI', 8, 'bold')).pack(side='left', padx=(0, 6))
            tk.Label(row, text=f'{label} · {pub[:8]}', bg=PALETTE['PAPER'], fg=PALETTE['INK'],
                     font=('Consolas', 8, 'bold')).pack(side='left')
            PillButton(
                row, '解绑', lambda p=pub, lb=label: self.unbind_single_phone(p, lb),
                bg=PALETTE['RED_BG'], hover_bg=PALETTE['RED_HOVER'], fg=PALETTE['RED'], border=PALETTE['RED_BORDER'],
                height=22, radius=7, width=48, font=('Microsoft YaHei UI', 8, 'bold'),
            ).pack(side='right')

    def unbind_single_phone(self, pub, label):
        if not messagebox.askyesno('解绑移动端', f'确认解绑「{label}」({pub[:8]})？\n解绑后将断开该设备直连并释放 1 个名额，其余已绑定设备不受影响。'):
            return
        removed = False
        if self.active_host is not None:
            removed, _ = self.active_host.unbind_phone(pub)
        else:
            removed, _ = auth.unbind_phone(self.state, pub)
            if removed:
                save(self.state)
        self._refresh_badges()
        if removed:
            self.status.set(f'已解绑 {label}，移动端名额已释放')

    def revoke_all_phones(self):
        phones = auth.get_phones(self.state)
        if not phones and 'phone' not in self.state:
            messagebox.showinfo('暂无绑定', '当前没有已绑定或待配对的移动端设备。')
            return
        if not messagebox.askyesno('全部吊销并重签', '将清空所有已绑定手机（最多 2 台）并重新生成全新配对密钥，确定继续？'):
            return
        self.issue('phone', reset=True)

    def _on_state_persisted(self, state):
        save(state)
        def check():
            if not self.running:
                return
            for r in list(self._qr_popups):
                if r == 'phone':
                    if len(auth.get_phones(state)) > self._qr_phone_base_count:
                        self._close_paired_popup('phone')
                        self.status.set(f'移动端扫码鉴权成功 ({len(auth.get_phones(state))}/{auth.MAX_BOUND_PHONES})')
                elif state.get(r, {}).get('pub'):
                    self._close_paired_popup(r)
            self._refresh_badges()
        self._ui(check)

    def selected_ticket_ttl(self):
        rev = {label: sec for sec, label in auth.TICKET_TTL_CHOICES}
        return rev.get(self.ticket_ttl_var.get(), auth.DEFAULT_TICKET_TTL)

    def _save_ticket_ttl(self):
        self.state['ticket_ttl'] = self.selected_ticket_ttl()
        save(self.state)

    def issue(self, role, reset=False):
        phones = auth.get_phones(self.state) if role == 'phone' else []
        if role == 'pc' and role in self.state and not messagebox.askyesno('重置设备授权', '重新签发将吊销旧桌面端的连接授权，是否继续？'):
            return
        if role == 'phone' and not reset:
            if len(phones) >= auth.MAX_BOUND_PHONES:
                if not messagebox.askyesno(
                    f'移动端绑定已达上限 ({auth.MAX_BOUND_PHONES}/{auth.MAX_BOUND_PHONES})',
                    f'当前已绑定 {auth.MAX_BOUND_PHONES} 台手机。\n如需替换其中一台，建议先在列表中点击单个「解绑」；若点击「是」，将吊销全部 {auth.MAX_BOUND_PHONES} 台手机并重签二维码。',
                ):
                    return
                reset = True
        old_popup = self._qr_popups.pop(role, None)
        if old_popup is not None and old_popup.winfo_exists():
            old_popup.destroy()
        if self.task and role == 'phone' and reset:
            # Only restart host when rotating the shared phone channel secret; adding a 2nd phone reuses secret without dropping phone #1.
            self.host_restart = bool(self.user.get().strip() and self.password.get())
            self.stop()
        ttl = self.selected_ticket_ttl()
        self.state['ticket_ttl'] = ttl
        ticket = auth.issue(self.state, role, ttl=ttl, reset=reset)
        if role == 'phone':
            self._qr_phone_base_count = len(auth.get_phones(self.state))
        save(self.state)
        self._refresh_badges()

        short_ttl = self.ticket_ttl_var.get().split('（', 1)[0]
        popup = tk.Toplevel(self.root)
        self._qr_popups[role] = popup
        popup.title(f'一次性设备授权 · 首次绑定 {short_ttl} 内有效')
        popup.configure(bg=PALETTE['PAPER'])
        popup.resizable(False, False)
        _apply_ico(popup)

        wrap = tk.Frame(popup, bg=PALETTE['PAPER'], padx=22, pady=18)
        wrap.pack(fill='both', expand=True)
        tk.Label(wrap, text='移动端扫码授权二维码' if role == 'phone' else '桌面端首次配对授权令牌',
                 bg=PALETTE['PAPER'], fg=PALETTE['INK'], font=('Georgia', 14, 'bold')).pack(anchor='w', pady=(0, 10))

        card = tk.Frame(wrap, bg=PALETTE['CARD'], highlightbackground=PALETTE['LINE'], highlightthickness=1, padx=16, pady=14)
        card.pack(fill='x')

        def expire():
            if not popup.winfo_exists():
                self._qr_popups.pop(role, None)
                return
            entry_role = self.state.get(role) or {}
            paired_done = (
                len(auth.get_phones(self.state)) > self._qr_phone_base_count
                if role == 'phone'
                else bool(entry_role.get('pub'))
            )
            if paired_done or float(entry_role.get('expires') or 0) <= time.time():
                self._close_paired_popup(role)
            else:
                popup.after(250, expire)
        popup.after(250, expire)

        if role == 'phone':
            qr_img = qrgen.render_qr_pil(ticket, box_size=5, border=3)
            popup.qr = ImageTk.PhotoImage(qr_img)
            tk.Label(card, image=popup.qr, bg=PALETTE['CARD']).pack(pady=6)
            tk.Label(card, text=f'本机名称: {self.state.get("name", "")}  ·  识别 ID: {self.host_id}',
                     bg=PALETTE['CARD'], fg=PALETTE['INK'], font=('Consolas', 8, 'bold')).pack(pady=(2, 4))
            entry_p = tk.Entry(card, width=48, bg=PALETTE['PAPER'], fg=PALETTE['INK'], relief='flat',
                               highlightbackground=PALETTE['LINE'], highlightthickness=1, font=('Consolas', 8))
            entry_p.insert(0, ticket)
            entry_p.configure(state='readonly')
            entry_p.pack(fill='x', ipady=5, pady=(2, 6))
            def copy_phone_ticket():
                self.root.clipboard_clear()
                self.root.clipboard_append(ticket)
                copy_p_btn.configure_style(text='✓ 已复制配对码', bg=PALETTE['SAGE'], hover_bg=PALETTE['SAGE'], fg=PALETTE['GREEN'])
            copy_p_btn = PillButton(card, '复制配对码', copy_phone_ticket, bg=PALETTE['OAT'], hover_bg=PALETTE['OAT_HOVER'],
                                    fg=PALETTE['INK'], border=PALETTE['LINE'], height=32, radius=9, font=('Microsoft YaHei UI', 8, 'bold'))
            copy_p_btn.pack(fill='x', pady=(0, 4))
            label = '请使用移动端 APK「扫码添加被控主机」扫描此二维码；认证通过后本窗口将自动关闭。'
            if self.user.get().strip() and self.password.get() and not self.task:
                self.root.after(50, self.start_host)
            elif not self.task:
                PillButton(wrap, '一键启动服务', self.start_host, bg=PALETTE['CLAY'], hover_bg=PALETTE['CLAY_HOVER'],
                           fg=PALETTE['WHITE'], icon=self._icons['bolt_white'], height=38, radius=10).pack(fill='x', pady=(10, 0))
            tk.Label(card, textvariable=self.status, bg=PALETTE['CARD'], fg=PALETTE['MUTED'], font=('Microsoft YaHei UI', 8), wraplength=380, justify='left').pack(pady=(6, 0))
        else:
            entry = tk.Entry(card, width=48, bg=PALETTE['PAPER'], fg=PALETTE['INK'], relief='flat',
                             highlightbackground=PALETTE['LINE'], highlightthickness=1, font=('Consolas', 9))
            entry.insert(0, ticket)
            entry.configure(state='readonly')
            entry.pack(ipady=6, pady=6)
            tk.Label(card, text=f'本机名称: {self.state.get("name", "")}  ·  识别 ID: {self.host_id}',
                     bg=PALETTE['CARD'], fg=PALETTE['INK'], font=('Consolas', 8, 'bold')).pack(pady=(2, 6))
            def copy_ticket():
                self.root.clipboard_clear()
                self.root.clipboard_append(ticket)
                copy_btn.configure_style(text='✓ 已复制到剪贴板', bg=PALETTE['SAGE'], hover_bg=PALETTE['SAGE'], fg=PALETTE['GREEN'])
            copy_btn = PillButton(card, '复制首次配对授权令牌', copy_ticket, bg=PALETTE['OAT'], hover_bg=PALETTE['OAT_HOVER'],
                                  fg=PALETTE['INK'], border=PALETTE['LINE'], height=34, radius=9, font=('Microsoft YaHei UI', 9, 'bold'))
            copy_btn.pack(fill='x')
            if self.user.get().strip() and self.password.get() and not self.task:
                self.root.after(50, self.start_host)
            elif not self.task:
                PillButton(wrap, '一键启动服务', self.start_host, bg=PALETTE['CLAY'], hover_bg=PALETTE['CLAY_HOVER'],
                           fg=PALETTE['WHITE'], icon=self._icons['bolt_white'], height=38, radius=10).pack(fill='x', pady=(10, 0))
            label = '请复制给控制端 PC 完成首次绑定（绑定后即永久锁定该设备公钥，无需反复签发）。'
        tk.Label(wrap, text=label, bg=PALETTE['PAPER'], fg=PALETTE['MUTED'], font=('Microsoft YaHei UI', 9), wraplength=400, justify='left').pack(pady=(10, 0))

    def start_host(self):
        if self.task:
            return
        self.host_wanted = True
        user, password = self.user.get().strip(), self.password.get()
        if not user or not password:
            self.host_wanted = False
            self.status.set('请先完成步骤 1：填写 Sunshine 管理员账号与密码')
            return
        if 'phone' not in self.state:
            self.issue('phone')
        self.state.update(user=user, password=password)
        save(self.state)
        self.task = self._submit(self.run_host(user, password, self.wan.get()))
        self._refresh_badges()

    def _on_ota_available(self, bundle):
        if not isinstance(bundle, dict) or not bundle.get('ota_rev'):
            return
        cur_pending = int((self.pending_ota_bundle or {}).get('ota_rev') or 0)
        incoming_rev = int(bundle['ota_rev'])
        if incoming_rev <= cur_pending:
            return
        self.pending_ota_bundle = bundle
        def show_btn():
            if not self.running:
                return
            self.upgrade_btn.configure_style(text=f'升级 r{incoming_rev}', bg=PALETTE['CLAY'], hover_bg=PALETTE['CLAY_HOVER'], fg=PALETTE['WHITE'])
            self.upgrade_btn.set_enabled(True)
            if not self.upgrade_btn.winfo_manager():
                self.upgrade_btn.pack(side='right', padx=(0, 6))
            self.status.set(f'检测到对端更新 r{incoming_rev} · 点击顶部「升级 r{incoming_rev}」自动升级并重连')
        self._ui(show_btn)

    def _finish_ota_stage(self, ok, detail, new_rev, reconnect_mode):
        if not self.running:
            return
        if not ok:
            self.ota_applying = False
            rev = int((self.pending_ota_bundle or {}).get('ota_rev') or new_rev or 0)
            self.upgrade_btn.configure_style(text=f'升级 r{rev}' if rev else '重试升级')
            self.upgrade_btn.set_enabled(True)
            self.status.set(f'增量更新校验失败（{detail}），保持当前版本运行')
            return
        if reconnect_mode:
            self.state['ota_reconnect'] = reconnect_mode
        if reconnect_mode == 'host' and self.user.get().strip() and self.password.get():
            self.state.update(user=self.user.get().strip(), password=self.password.get())
        save(self.state)
        self.status.set(f'更新 r{new_rev} 自检通过，正在重启并自动重连...')
        self.pending_restart_args = [f'--ota-reconnect-{reconnect_mode}'] if reconnect_mode else []
        self.root.after(60, self.close)

    def apply_pending_ota(self):
        bundle = self.pending_ota_bundle
        if self.ota_applying or not bundle:
            return
        self.ota_applying = True
        if self.active_remote_link is not None or (self.mode == 'remote' and 'remote' in self.state):
            reconnect_mode = 'remote'
        elif self.host_wanted or (self.user.get().strip() and self.password.get()):
            reconnect_mode = 'host'
        else:
            reconnect_mode = None
        rev = int(bundle.get('ota_rev') or 0)
        self.upgrade_btn.set_enabled(False)
        self.upgrade_btn.configure_style(text='升级中...')
        self.status.set(f'正在校验并应用 P2P 增量更新 r{rev}...')

        msg_box = []
        res_box = []

        def worker():
            try:
                res = ota_updater.stage_and_activate_ota_bundle(
                    app_base_dir(),
                    bundle,
                    upgrade_only=True,
                    run_selftest=True,
                    log=msg_box.append,
                )
            except Exception as exc:
                res = (False, f'stage_err:{exc}', rev)
            res_box.append(res)

        def poll_stage():
            if not self.running:
                return
            while msg_box:
                self.status.set(msg_box.pop(0))
            if res_box:
                ok, detail, new_rev = res_box[0]
                self._finish_ota_stage(ok, detail, new_rev, reconnect_mode)
            else:
                self.root.after(40, poll_stage)

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(40, poll_stage)

    async def run_host(self, user, password, wan):
        def on_host_renamed(name, ts):
            self._ui(lambda n=name, t=ts: self.apply_local_rename(n, t, push_peers=False))
        def on_phone_unbound(_pub):
            self._ui(lambda: (self._refresh_badges(), self._set_status('一台移动端已主动解绑，绑定名额已释放')))
        def set_active_host(h):
            self.active_host = h
        def set_host_endpoint(ep):
            def apply():
                if ep:
                    lan_ip, w_port, s_stream, s_web = ep
                    self.host_endpoint_var.set(f'本地网关: 127.0.0.1:{w_port}  ·  局域网: {lan_ip}  ·  Sunshine: :{s_web}/:{s_stream}')
                else:
                    self.host_endpoint_var.set('本地监听: 服务已停止（启动后显示本地与局域网 IP / 端口）')
            self._ui(apply)
        try:
            while self.running and self.host_wanted:
                try:
                    await host(
                        self.state, user, password, wan, self._set_status,
                        persist=self._on_state_persisted,
                        on_rename=on_host_renamed,
                        host_cb=set_active_host,
                        on_ota=self._on_ota_available,
                        endpoint_cb=set_host_endpoint,
                        on_unbind=on_phone_unbound,
                    )
                    break
                except (SetupError, FileNotFoundError) as exc:
                    self.host_wanted = False
                    self._set_status(str(exc) if isinstance(exc, SetupError) else '缺少运行组件，请检查 EasyTier 与便携运行时包')
                    break
                except asyncio.CancelledError:
                    break
                except Exception as exc:
                    print(f'[direct-host] transient error ({type(exc).__name__}): {exc}', flush=True)
                    if not (self.running and self.host_wanted):
                        break
                    self._set_status('P2P 信令或本地网络波动，2 秒后自动重试...')
                    await asyncio.sleep(2)
        finally:
            self.task = None
            self._ui(self._refresh_badges)
            if self.remote_pending_start and self.running:
                self.remote_pending_start = False
                self._ui(lambda: self.root.after(50, self.start_remote))
            elif self.host_restart and self.running:
                self.host_restart = False
                self._ui(lambda: self.root.after(50, self.start_host))

    def edit_peers(self):
        popup = tk.Toplevel(self.root)
        popup.title('EasyTier 信令节点配置')
        popup.configure(bg=PALETTE['PAPER'])
        popup.minsize(460, 480)
        _apply_ico(popup)

        wrap = tk.Frame(popup, bg=PALETTE['PAPER'], padx=20, pady=18)
        wrap.pack(fill='both', expand=True)
        tk.Label(wrap, text='EasyTier 信令节点列表', bg=PALETTE['PAPER'], fg=PALETTE['INK'],
                 font=('Georgia', 15, 'bold')).pack(anchor='w')
        tk.Label(wrap, text='支持批量粘贴多行或分隔节点 URI（tcp://、udp://、ws://、wss://），保存后自动执行连通性探测并剔除不可达节点。',
                 bg=PALETTE['PAPER'], fg=PALETTE['MUTED'], font=('Segoe UI', 8), wraplength=440, justify='left').pack(anchor='w', pady=(4, 10))

        if self.probe_results:
            rep = tk.Frame(wrap, bg=PALETTE['CARD'], highlightbackground=PALETTE['LINE'], highlightthickness=1, padx=10, pady=8)
            rep.pack(fill='x', pady=(0, 10))
            ok_first = sorted(self.probe_results, key=lambda x: (x[1] is None, x[1] or 0))
            lines = [
                f'✓  {u}  ({r}ms)' if r is not None else f'✗  {u}  (不可达·已屏蔽)'
                for u, r in ok_first[:10]
            ]
            if len(ok_first) > 10:
                lines.append(f'... 共 {len(ok_first)} 个节点')
            tk.Label(rep, text='\n'.join(lines), bg=PALETTE['CARD'], fg=PALETTE['INK'],
                     font=('Consolas', 8), justify='left').pack(anchor='w')

        box = tk.Text(
            wrap, width=54, height=9, bg=PALETTE['CARD'], fg=PALETTE['INK'],
            relief='flat', highlightbackground=PALETTE['LINE'], highlightcolor=PALETTE['CLAY'],
            highlightthickness=1, font=('Consolas', 9), padx=10, pady=8,
        )
        box.insert('1.0', '\n'.join(self._configured_peers()))
        box.pack(fill='both', expand=True, pady=(0, 8))

        info = tk.StringVar(value='')
        tk.Label(wrap, textvariable=info, bg=PALETTE['PAPER'], fg=PALETTE['RUST'], font=('Segoe UI', 9)).pack(anchor='w', pady=(0, 8))

        def save_and_probe():
            parsed = bootstrap.parse_peers(box.get('1.0', 'end'))
            if not parsed:
                info.set('请至少输入一个有效的 EasyTier 节点 URI')
                return
            self.state['peers'] = parsed
            save(self.state)
            save_btn.set_enabled(False)
            info.set(f'正在并行探测 {len(parsed)} 个节点连通性...')

            def worker():
                reachable, results = bootstrap.filter_reachable_peers(parsed)
                def done():
                    if not self.running:
                        return
                    self.probe_results = results
                    self._refresh_et_card()
                    if self.task and self.host_wanted:
                        self.host_restart = True
                        self.stop()
                    if popup.winfo_exists():
                        info.set(f'探测完成：可用 {len(reachable)}/{len(results)} 个节点（已屏蔽不可达节点）')
                        popup.after(650, popup.destroy)
                self._ui(done)

            threading.Thread(target=worker, daemon=True).start()

        def reset_default():
            box.delete('1.0', 'end')
            box.insert('1.0', '\n'.join(bootstrap.DEFAULT_PEERS))

        save_btn = PillButton(
            wrap, '保存并执行节点探测', save_and_probe,
            bg=PALETTE['CLAY'], hover_bg=PALETTE['CLAY_HOVER'], fg=PALETTE['WHITE'],
            icon=self._icons['bolt_white'], height=40, radius=11,
        )
        save_btn.pack(fill='x', pady=(0, 8))

        bottom = tk.Frame(wrap, bg=PALETTE['PAPER'])
        bottom.pack(fill='x')
        PillButton(
            bottom, '恢复默认列表', reset_default,
            bg=PALETTE['OAT'], hover_bg=PALETTE['OAT_HOVER'], fg=PALETTE['INK'], border=PALETTE['LINE'],
            icon=self._icons['refresh_ink'], height=36, radius=10, font=('Segoe UI', 9, 'bold'),
        ).pack(side='left', fill='x', expand=True, padx=(0, 8))
        PillButton(
            bottom, '取消', popup.destroy,
            bg=PALETTE['CARD'], hover_bg=PALETTE['CARD_HOVER'], fg=PALETTE['MUTED'], border=PALETTE['LINE'],
            height=36, radius=10, font=('Segoe UI', 9, 'bold'),
        ).pack(side='left', fill='x', expand=True)

    def _set_active_gateway(self, gw):
        def apply():
            self.active_gateway = gw
            if gw is not None:
                self.remote_stream_url_var.set(f'串流地址: http://{gw.alias_origin}  (回环备用 http://{gw.origin})')
                if hasattr(self, 'remote_open_btn'):
                    self.remote_open_btn.set_enabled(True)
                if hasattr(self, 'remote_settings_btn'):
                    self.remote_settings_btn.set_enabled(True)
                if hasattr(self, 'remote_copy_btn'):
                    self.remote_copy_btn.set_enabled(True)
            else:
                self.remote_stream_url_var.set('本地入口: 建立 P2P 直连后显示独立本地域名入口 (.localhost)')
                if hasattr(self, 'remote_open_btn'):
                    self.remote_open_btn.set_enabled(False)
                if hasattr(self, 'remote_settings_btn'):
                    self.remote_settings_btn.set_enabled(False)
                if hasattr(self, 'remote_copy_btn'):
                    self.remote_copy_btn.set_enabled(False)
        self._ui(apply)

    def _open_remote_stream_url(self):
        gw = self.active_gateway
        if gw is None:
            return
        open_chromium_client(gw.issue_open_url(gw.alias_origin), notify=self._set_status)

    def _open_remote_settings_url(self):
        gw = self.active_gateway
        if gw is None:
            return
        open_chromium_client(f'{gw.issue_open_url(gw.alias_origin)}#settings', notify=self._set_status)

    def _copy_remote_stream_url(self):
        gw = self.active_gateway
        if gw is None:
            return
        url = gw.issue_open_url(gw.alias_origin)
        with _suppress_tk():
            self.root.clipboard_clear()
            self.root.clipboard_append(url)
        self.status.set(f'已复制独立直连串流地址 (http://{gw.alias_origin})')

    def start_remote(self):
        raw_ticket = self.ticket.get().strip().strip('"\'')
        if raw_ticket:
            try:
                profile = auth.import_ticket(raw_ticket)
            except (KeyError, ValueError, TypeError):
                msg = '被控端授权令牌格式无效，请从被控端重新复制完整的“桌面端授权令牌”'
                self.status.set(msg)
                messagebox.showwarning('授权令牌无效', msg)
                return
            if profile['role'] == 'phone':
                msg = '当前填入的是移动端二维码凭据，请在被控端点击「桌面端授权令牌」再粘贴到此处'
                self.status.set(msg)
                messagebox.showwarning('凭据类型不匹配', msg)
                return
            if profile['role'] != 'pc':
                msg = '仅支持桌面端（pc）授权令牌'
                self.status.set(msg)
                messagebox.showwarning('凭据类型无效', msg)
                return
            self._store_remote(profile)
            self.ticket.set('')
        elif 'remote' in self.state:
            profile = self.state['remote']
        elif self._get_remotes():
            profile = next(iter(self._get_remotes().values()))
            self._store_remote(profile)
        else:
            msg = '尚未绑定远端被控主机：首次绑定请先在被控端点击「桌面端授权令牌」并粘贴到步骤 1 第一栏（绑定后即可点磁贴重连）'
            self.status.set(msg)
            messagebox.showwarning('缺少被控端授权令牌', msg)
            return

        raw_code = unicodedata.normalize('NFKC', self.code.get())
        code = re.sub(r'\D', '', raw_code)
        if raw_code.strip() and len(code) != 8:
            msg = '移动端动态验证码应为 8 位数字（例如 12345678），或留空触发手机确认'
            self.status.set(msg)
            messagebox.showwarning('动态验证码格式错误', msg)
            return

        if self.task:
            if self.host_wanted:
                self.remote_pending_start = True
                self.host_wanted = False
                self.host_restart = False
                self.task.cancel()
                self.status.set('正在停止本机被控监听并切换至控制端直连...')
                return
            self.status.set('正在执行 P2P 直连握手，请稍候（或点击“中断握手并断开连接”后重试）')
            return

        peers = list(self._configured_peers())
        self.status.set('正在执行 EasyTier 信令节点可达性探测...')
        self._refresh_identity_views()

        async def remote_runner():
            reachable, results = await asyncio.to_thread(bootstrap.filter_reachable_peers, peers)
            self.probe_results = results
            self._ui(self._refresh_et_card)
            def on_rem_renamed(name, ts):
                profile['name'] = name
                profile['name_ts'] = ts
                self._store_remote(profile)
                self._ui(self._refresh_identity_views)
            def on_ready(url):
                self._ui(lambda: self.code.set(''))
                open_chromium_client(url, notify=self._set_status)
            ota_offer = overlay.OtaOffer(app_base_dir(), _CLIENT_VERSION, profile['key'])
            def on_link(lnk):
                self.active_remote_link = lnk
                self.active_remote_host = profile.get('host')
                self._ui(self._refresh_remote_hosts)
            try:
                await session.join(
                    profile, ROOT / 'cache' / profile['host'], tier(), self._set_status,
                    on_ready, code, peer=tuple(reachable), overlay_root=resource_path('assets/web_overlay'),
                    on_rename=on_rem_renamed, link_cb=on_link,
                    ota_offer=ota_offer, ota_rev=ota_offer.revision, on_ota=self._on_ota_available,
                    gateway_cb=self._set_active_gateway, gateway_alias=True,
                )
            finally:
                self._set_active_gateway(None)
                self.active_remote_link = None
                self.active_remote_host = None
                self._ui(self._refresh_remote_hosts)

        self.task = self._submit(self.run(remote_runner()))
        self._refresh_badges()

    async def run(self, work):
        try:
            await work
        except SetupError as exc:
            self._set_status(str(exc))
        except FileNotFoundError:
            self._set_status('缺少运行组件，请检查 EasyTier 与便携运行时包')
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            print(f'[direct-client] connect failed ({type(exc).__name__}): {exc}', flush=True)
            self._set_status(transport.REFUSED)
            self._ui(lambda: messagebox.showwarning(
                'P2P 直连建立失败',
                transport.REFUSED + '。\n\n请检查：\n1. 被控端是否保持“一键启动服务”运行中\n2. 首次绑定需填手机 8 位动态码；若被控端关闭了免确认重连也需手机动态码或在线确认\n3. 系统时间是否准确且 EasyTier 节点可达',
            ))
        finally:
            self.task = None
            self._ui(self._refresh_badges)

    def stop(self):
        self.host_wanted = False
        if self.task:
            self.task.cancel()
        self.status.set('服务已停止')
        self._refresh_badges()

    def launch_uninstall(self):
        base = app_base_dir()
        uninst = next((base / name for name in ('uninstall.exe', 'unistall.exe') if (base / name).is_file()), None)
        if uninst is None:
            messagebox.showinfo('卸载提示', '当前为源码运行环境，安装版本可在安装目录直接运行 uninstall.exe / unistall.exe 进行卸载。')
            return
        self.quit_app()
        subprocess.Popen([str(uninst)], cwd=str(base))

    def _start_tray(self):
        if pystray is None or self._tray_icon is not None:
            return
        try:
            ico_path = resource_path('assets/app.ico')
            if ico_path.exists():
                img = Image.open(ico_path)
            else:
                img = Image.new('RGB', (64, 64), PALETTE['CLAY'])
            menu = pystray.Menu(
                pystray.MenuItem('打开 LumiNoxe Direct', lambda _i, _m: self._ui(self.restore_from_tray), default=True),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem('退出并关闭同目录 Sunshine', lambda _i, _m: self._ui(self.quit_app)),
            )
            self._tray_icon = pystray.Icon('LumiNoxeDirect', img, 'LumiNoxe Direct', menu)
            threading.Thread(target=self._tray_icon.run, name='lnx-direct-tray', daemon=True).start()
        except Exception:
            self._tray_icon = None

    def _stop_tray(self):
        icon = self._tray_icon
        self._tray_icon = None
        if icon is not None:
            with contextlib.suppress(Exception):
                icon.stop()

    def hide_to_tray(self):
        if not self.running:
            return
        if self._tray_icon is not None:
            with _suppress_tk():
                self.root.withdraw()
            if not self._tray_notified:
                self._tray_notified = True
                with contextlib.suppress(Exception):
                    self._tray_icon.notify('LumiNoxe Direct 已隐藏到系统托盘，点击底部“退出 Direct”可完全关闭', 'LumiNoxe Direct')
        else:
            self.quit_app()

    def restore_from_tray(self):
        if not self.running:
            return
        with _suppress_tk():
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()

    def _stop_same_dir_sunshine(self):
        seen = set()
        for install_dir in (app_base_dir(), ROOT):
            try:
                key = str(Path(install_dir).resolve()).lower()
            except Exception:
                key = str(install_dir).lower()
            if key in seen:
                continue
            seen.add(key)
            cfg = ClientConfig(install_dir=str(install_dir))
            with contextlib.suppress(Exception):
                ManagedMoonlightWeb().stop(cfg, lambda _m: None)
            with contextlib.suppress(Exception):
                ManagedSunshine(direct=True).stop(cfg, lambda _m: None)

    def switch_to_hub_mode(self):
        if self._on_switch_hub is not None:
            self._on_switch_hub()
            return
        cfg = load_config()
        cfg.client_mode = 'hub'
        save_config(cfg)
        self.switch_to_mode = 'hub'
        self.close()

    def suspend_for_switch(self, stop_sunshine=False):
        self.stop()
        self.running = False
        if self._poll_after_id is not None:
            with _suppress_tk():
                self.root.after_cancel(self._poll_after_id)
            self._poll_after_id = None
        self._shutdown_net_loop()
        if stop_sunshine:
            self._stop_same_dir_sunshine()

    def resume_in_shell(self):
        if self.running:
            return
        self.running = True
        cfg_cur = load_config()
        self.autostart_var.set(bool(cfg_cur.register_autostart or is_hkcu_autostart_enabled()))
        self._poll_after_id = self.root.after(25, self._poll_ui_queue)
        self._refresh_identity_views()
        self._refresh_badges()
        self._refresh_et_card()

    def quit_app(self):
        if self._on_quit_app is not None:
            self._on_quit_app()
            return
        self.close()

    def close(self):
        self.stop()
        self.running = False
        self._stop_tray()
        if self._poll_after_id is not None:
            with _suppress_tk():
                self.root.after_cancel(self._poll_after_id)
            self._poll_after_id = None
        if not self._embedded:
            with _suppress_tk():
                self.root.quit()

    def run_mainloop(self):
        self._start_tray()
        self.root.mainloop()
        self.close()
        self._shutdown_net_loop()
        self._stop_same_dir_sunshine()
        with _suppress_tk():
            self.root.destroy()
        if self.pending_restart_args is not None:
            ota_updater.restart_client_preserving_elevation(
                app_base_dir(),
                direct=True,
                extra_args=self.pending_restart_args,
            )

    async def main(self):
        while self.running or self.task:
            self._drain_ui_queue()
            self.root.update()
            await asyncio.sleep(.02)
        self._shutdown_net_loop()
        self.root.destroy()
        if self.pending_restart_args is not None:
            ota_updater.restart_client_preserving_elevation(
                app_base_dir(),
                direct=True,
                extra_args=self.pending_restart_args,
            )


class _suppress_tk:
    def __enter__(self):
        return self
    def __exit__(self, *_args):
        return True


def launch():
    if os.name == 'nt':
        # Windows ProactorEventLoop fails AF_INET6 UDP WSARecvFrom with WSAEINVAL (10022).
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    _prevent_background_throttling()
    d = Desktop()
    d.run_mainloop()
    return d.switch_to_mode
