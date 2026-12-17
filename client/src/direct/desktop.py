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
try:
    from tkinter import font as tkfont
except Exception:
    tkfont = None
import webbrowser
from pathlib import Path

import aiohttp
try:
    import pystray
except ImportError:
    pystray = None
try:
    import segno
except ImportError:
    segno = None
from PIL import Image, ImageTk
try:
    from PIL import ImageDraw
except Exception:
    ImageDraw = None

from .. import __version__ as _CLIENT_VERSION, ota_updater
from ..config_store import ClientConfig, app_base_dir, dpapi_protect, load_config, save_config
from ..installer import auto_pair, install_moonlight, install_sunshine, resource_path
from ..service_manager import (ManagedMoonlightWeb, ManagedSunshine,
                               get_sunshine_ports)
from ..tunnel import EmbeddedTunnelClient
from ..ui import PALETTE as _BASE_PALETTE, _RasterDraw, _measure_text_px, _rounded_pts
from . import auth, bootstrap, gateway, overlay, session, transport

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


async def host(state, user, password, wan, notify, persist=save, on_rename=None, host_cb=None, on_ota=None):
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
                def serve(stream):
                    return gateway.serve(
                        stream, assets, cfg.web_port, bridge_port, bridge._self_guard_secret,
                        on_rename=(lambda n, t: session_host.apply_name(n, t)) if session_host else None,
                        ota_offer=ota_offer, on_ota=on_ota, local_ota_rev=ota_offer.revision,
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
        await asyncio.to_thread(manager.stop, cfg, lambda _: None)
        await asyncio.to_thread(sun_mgr.stop, cfg, lambda _: None)


def _make_icons():
    """Render crisp 4x supersampled Sunshine & vector UI icons (with _RasterDraw fallback)."""
    out = {}
    lanczos = getattr(getattr(Image, 'Resampling', Image), 'LANCZOS', 1)

    def build(size, fn):
        scale = 4
        side = size * scale
        if ImageDraw is not None:
            img = Image.new('RGBA', (side, side), (0, 0, 0, 0))
            fn(ImageDraw.Draw(img), side)
        else:
            rd = _RasterDraw(side, side)
            fn(rd, side)
            img = Image.frombytes('RGBA', (side, side), bytes(rd.buf))
        resized = img.resize((size, size), lanczos)
        return ImageTk.PhotoImage(resized)

    def draw_sunshine(d, s):
        cx = cy = s / 2
        for i in range(8):
            ang = math.radians(i * 45)
            dx, dy = math.cos(ang), math.sin(ang)
            px, py = -dy, dx
            r0, r1 = s * 0.31, s * 0.47
            w = s * 0.065
            d.polygon([
                (cx + dx * r1, cy + dy * r1),
                (cx + dx * r0 - px * w, cy + dy * r0 - py * w),
                (cx + dx * r0 + px * w, cy + dy * r0 + py * w),
            ], fill=PALETTE['CLAY'])
        d.ellipse([s * 0.24, s * 0.24, s * 0.76, s * 0.76], fill='#F09A3E')
        d.ellipse([s * 0.33, s * 0.33, s * 0.67, s * 0.67], fill='#FFD88A')

    def draw_pc(d, s):
        lw = max(4, s // 14)
        d.rounded_rectangle([s * 0.10, s * 0.16, s * 0.90, s * 0.70], radius=s * 0.10,
                            fill=PALETTE['PEACH'], outline=PALETTE['INK'], width=lw)
        d.rounded_rectangle([s * 0.22, s * 0.28, s * 0.78, s * 0.58], radius=s * 0.05, fill=PALETTE['CARD'])
        d.ellipse([s * 0.43, s * 0.36, s * 0.57, s * 0.50], fill=PALETTE['CLAY'])
        d.line([s * 0.50, s * 0.70, s * 0.50, s * 0.84], fill=PALETTE['INK'], width=lw)
        d.line([s * 0.30, s * 0.84, s * 0.70, s * 0.84], fill=PALETTE['INK'], width=lw)

    def draw_android(d, s):
        lw = max(3, s // 16)
        d.line([s * 0.34, s * 0.30, s * 0.25, s * 0.16], fill=PALETTE['GREEN'], width=lw)
        d.line([s * 0.66, s * 0.30, s * 0.75, s * 0.16], fill=PALETTE['GREEN'], width=lw)
        d.arc([s * 0.20, s * 0.24, s * 0.80, s * 0.76], start=180, end=360, fill=PALETTE['GREEN'], width=max(4, s // 7))
        d.rounded_rectangle([s * 0.20, s * 0.48, s * 0.80, s * 0.84], radius=s * 0.08, fill=PALETTE['GREEN'])
        ew = s * 0.055
        d.ellipse([s * 0.36 - ew, s * 0.39 - ew, s * 0.36 + ew, s * 0.39 + ew], fill=PALETTE['WHITE'])
        d.ellipse([s * 0.64 - ew, s * 0.39 - ew, s * 0.64 + ew, s * 0.39 + ew], fill=PALETTE['WHITE'])

    def draw_bolt(color):
        def _fn(d, s):
            pts = [
                (s * 0.56, s * 0.10), (s * 0.24, s * 0.54), (s * 0.48, s * 0.54),
                (s * 0.42, s * 0.90), (s * 0.76, s * 0.44), (s * 0.52, s * 0.44),
            ]
            d.polygon(pts, fill=color)
        return _fn

    def draw_qr(color):
        def _fn(d, s):
            lw = max(3, s // 14)
            for (x, y) in ((0.14, 0.14), (0.56, 0.14), (0.14, 0.56)):
                d.rounded_rectangle([s * x, s * y, s * (x + 0.30), s * (y + 0.30)], radius=s * 0.05, outline=color, width=lw)
                d.rectangle([s * (x + 0.10), s * (y + 0.10), s * (x + 0.20), s * (y + 0.20)], fill=color)
            d.rectangle([s * 0.58, s * 0.58, s * 0.70, s * 0.70], fill=color)
            d.rectangle([s * 0.74, s * 0.74, s * 0.86, s * 0.86], fill=color)
        return _fn

    def draw_nodes(color):
        def _fn(d, s):
            lw = max(3, s // 14)
            for y in (0.18, 0.54):
                d.rounded_rectangle([s * 0.14, s * y, s * 0.86, s * (y + 0.26)], radius=s * 0.07, outline=color, width=lw)
                d.ellipse([s * 0.24, s * (y + 0.08), s * 0.34, s * (y + 0.18)], fill=PALETTE['CLAY'])
        return _fn

    def draw_refresh(color):
        def _fn(d, s):
            lw = max(3, s // 14)
            d.arc([s * 0.16, s * 0.16, s * 0.84, s * 0.84], start=35, end=310, fill=color, width=lw)
            d.polygon([(s * 0.84, s * 0.16), (s * 0.84, s * 0.44), (s * 0.58, s * 0.36)], fill=color)
        return _fn

    def draw_stop(color):
        def _fn(d, s):
            d.rounded_rectangle([s * 0.22, s * 0.22, s * 0.78, s * 0.78], radius=s * 0.14, fill=color)
        return _fn

    out['sunshine'] = build(32, draw_sunshine)
    out['pc'] = build(38, draw_pc)
    out['pc_sm'] = build(20, draw_pc)
    out['android'] = build(38, draw_android)
    out['bolt_white'] = build(16, draw_bolt(PALETTE['WHITE']))
    out['qr_ink'] = build(16, draw_qr(PALETTE['INK']))
    out['pc_ink'] = build(16, draw_pc)
    out['nodes_ink'] = build(16, draw_nodes(PALETTE['INK']))
    out['refresh_ink'] = build(15, draw_refresh(PALETTE['INK']))
    out['stop_red'] = build(15, draw_stop(PALETTE['RED']))
    return out


class PillBadge(tk.Canvas):
    """Smooth rounded status capsule matching APK status pills."""

    def __init__(self, parent, text='', bg=PALETTE['OAT'], fg=PALETTE['INK'], border=None, height=26, font=('Segoe UI', 9, 'bold')):
        super().__init__(parent, height=height, width=120, bg=parent.cget('bg'), highlightthickness=0, bd=0)
        self._text = text
        self._bg = bg
        self._fg = fg
        self._border = border
        self._font = font
        self._height = height
        self.bind('<Configure>', lambda _e: self._draw())
        self.set_badge(text, bg, fg, border)

    def set_badge(self, text, bg, fg, border=None):
        self._text = text
        self._bg = bg
        self._fg = fg
        self._border = border
        text_w = _measure_text_px(self, self._font, text, fallback_char_px=10)
        self.configure(width=max(72, text_w + 26))
        self._draw()

    def _draw(self):
        self.delete('all')
        w = max(int(self.winfo_width() or self['width']), 40)
        h = max(int(self.winfo_height() or self._height), 22)
        outline = self._border or self._bg
        self.create_polygon(_rounded_pts(1, 1, w - 2, h - 2, h / 2), smooth=True, fill=self._bg, outline=outline, width=1.1)
        self.create_text(w / 2, h / 2, text=self._text, fill=self._fg, font=self._font)


class PillButton(tk.Canvas):
    """Tactile rounded capsule button matching APK UI buttons."""

    def __init__(self, parent, text, command, *, bg, hover_bg, fg, border=None, icon=None,
                 height=40, radius=12, font=('Segoe UI', 10, 'bold'), width=None):
        super().__init__(
            parent, height=height, width=width or 140,
            bg=parent.cget('bg'), highlightthickness=0, bd=0, cursor='hand2',
        )
        self._text = text
        self._cmd = command
        self._bg = bg
        self._hover_bg = hover_bg
        self._fg = fg
        self._border = border
        self._icon = icon
        self._radius = radius
        self._font = font
        self._hover = False
        self._enabled = True
        self.bind('<Configure>', lambda _e: self._draw())
        self.bind('<Enter>', self._on_enter)
        self.bind('<Leave>', self._on_leave)
        self.bind('<ButtonRelease-1>', self._on_release)

    def configure_style(self, *, text=None, bg=None, hover_bg=None, fg=None, border=..., icon=...):
        if text is not None:
            self._text = text
        if bg is not None:
            self._bg = bg
        if hover_bg is not None:
            self._hover_bg = hover_bg
        if fg is not None:
            self._fg = fg
        if border is not ...:
            self._border = border
        if icon is not ...:
            self._icon = icon
        self._draw()

    def set_enabled(self, enabled):
        self._enabled = bool(enabled)
        self.configure(cursor='hand2' if self._enabled else 'arrow')
        self._draw()

    def _on_enter(self, _e):
        if self._enabled:
            self._hover = True
            self._draw()

    def _on_leave(self, _e):
        if self._hover:
            self._hover = False
            self._draw()

    def _on_release(self, e):
        if not self._enabled or not self._cmd:
            return
        if 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height():
            self._cmd()

    def _draw(self):
        self.delete('all')
        w = max(self.winfo_width(), 24)
        h = max(self.winfo_height(), 24)
        fill = PALETTE['OAT'] if not self._enabled else (self._hover_bg if self._hover else self._bg)
        outline = PALETTE['LINE'] if not self._enabled else (self._border or fill)
        fg = PALETTE['MUTED'] if not self._enabled else self._fg
        self.create_polygon(_rounded_pts(1, 1, w - 2, h - 2, self._radius), smooth=True, fill=fill, outline=outline, width=1.2)
        if self._icon is not None:
            text_px = _measure_text_px(self, self._font, self._text, fallback_char_px=12)
            gap = 8
            icon_w = 18
            total = icon_w + gap + text_px
            ix = max(16.0, (w - total) / 2.0 + icon_w / 2.0)
            self.create_image(ix, h / 2, image=self._icon, anchor='center')
            self.create_text(ix + icon_w / 2.0 + gap, h / 2, text=self._text, fill=fg, font=self._font, anchor='w')
        else:
            self.create_text(w / 2, h / 2, text=self._text, fill=fg, font=self._font, anchor='center')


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
    def __init__(self):
        self.root = tk.Tk()
        self.root.title('LumiNoxe Direct')
        self.root.configure(bg=PALETTE['PAPER'])
        self.root.minsize(520, 720)
        self.root.geometry('540x820')
        self.root.protocol('WM_DELETE_WINDOW', self.hide_to_tray)
        _apply_ico(self.root)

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
        self.active_host = None
        self.active_remote_link = None
        self.active_remote_host = None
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
        self.wan = tk.BooleanVar(value=True)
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

        outer_wrap = tk.Frame(self.root, bg=PALETTE['PAPER'])
        outer_wrap.pack(fill='both', expand=True)
        canvas = tk.Canvas(outer_wrap, bg=PALETTE['PAPER'], highlightthickness=0, bd=0)
        vsb = tk.Scrollbar(outer_wrap, orient='vertical', command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        canvas.pack(side='left', fill='both', expand=True)
        vsb.pack(side='right', fill='y')

        panel = tk.Frame(canvas, bg=PALETTE['PAPER'], padx=20, pady=18)
        win_id = canvas.create_window((0, 0), window=panel, anchor='nw')
        panel.bind('<Configure>', lambda _e: canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>', lambda e: canvas.itemconfigure(win_id, width=e.width))

        def _on_wheel(e):
            if isinstance(e.widget, tk.Text):
                return
            with _suppress_tk():
                canvas.yview_scroll(int(-1 * (e.delta / 120)), 'units')

        panel.bind('<MouseWheel>', _on_wheel)
        canvas.bind('<MouseWheel>', _on_wheel)

        # Header
        hdr = tk.Frame(panel, bg=PALETTE['PAPER'])
        hdr.pack(fill='x', pady=(0, 12))
        tk.Label(hdr, image=self._icons['sunshine'], bg=PALETTE['PAPER']).pack(side='left', padx=(0, 10))
        hdr_right = tk.Frame(hdr, bg=PALETTE['PAPER'])
        hdr_right.pack(side='right')
        self.header_badge = PillBadge(hdr_right, '● 服务未启动', PALETTE['OAT'], PALETTE['INK'], PALETTE['LINE'], height=28)
        self.header_badge.pack(side='right')
        self.upgrade_btn = PillButton(
            hdr_right, '一键升级', self.apply_pending_ota,
            bg=PALETTE['CLAY'], hover_bg=PALETTE['CLAY_HOVER'], fg=PALETTE['WHITE'],
            icon=self._icons['bolt_white'], height=28, radius=99, font=('Segoe UI', 8, 'bold'), width=102,
        )
        title_col = tk.Frame(hdr, bg=PALETTE['PAPER'])
        title_col.pack(side='left', fill='x', expand=True)
        title_row = tk.Frame(title_col, bg=PALETTE['PAPER'])
        title_row.pack(anchor='w')
        tk.Label(title_row, text='LumiNoxe Direct', bg=PALETTE['PAPER'], fg=PALETTE['INK'],
                 font=('Georgia', 17, 'bold')).pack(side='left')
        self.version_lbl = tk.Label(
            title_row, text=f'v{ota_updater.BUILD_DATE}', bg=PALETTE['PAPER'], fg=PALETTE['MUTED'],
            font=('Segoe UI', 8),
        )
        self.version_lbl.pack(side='left', padx=(6, 0), pady=(5, 0))
        tk.Label(title_col, text='端到端加密 P2P 串流控制台', bg=PALETTE['PAPER'], fg=PALETTE['MUTED'],
                 font=('Segoe UI', 9)).pack(anchor='w')

        # Segmented Mode Switcher
        seg_wrap = tk.Frame(panel, bg=PALETTE['OAT'], highlightbackground=PALETTE['LINE'], highlightthickness=1, padx=4, pady=4)
        seg_wrap.pack(fill='x', pady=(0, 12))
        self.tab_host_btn = PillButton(
            seg_wrap, '被控端模式（主机）', lambda: self._switch_mode('host'),
            bg=PALETTE['CARD'], hover_bg=PALETTE['CARD'], fg=PALETTE['INK'], border=PALETTE['LINE'],
            height=34, radius=9, font=('Segoe UI', 9, 'bold'),
        )
        self.tab_host_btn.pack(side='left', fill='x', expand=True, padx=(0, 4))
        self.tab_remote_btn = PillButton(
            seg_wrap, '控制端模式（客户端）', lambda: self._switch_mode('remote'),
            bg=PALETTE['OAT'], hover_bg=PALETTE['OAT_HOVER'], fg=PALETTE['MUTED'], border=None,
            height=34, radius=9, font=('Segoe UI', 9, 'bold'),
        )
        self.tab_remote_btn.pack(side='left', fill='x', expand=True)

        def add_field(parent, label, var, hidden=False):
            tk.Label(parent, text=label, bg=PALETTE['CARD'], fg=PALETTE['INK'], font=('Segoe UI', 9, 'bold')).pack(anchor='w')
            ent = tk.Entry(
                parent, textvariable=var, show='*' if hidden else '',
                bg=PALETTE['PAPER'], fg=PALETTE['INK'], relief='flat',
                highlightbackground=PALETTE['LINE'], highlightcolor=PALETTE['CLAY'], highlightthickness=1,
                font=('Segoe UI', 9),
            )
            ent.pack(fill='x', ipady=6, pady=(4, 10))
            return ent

        def step_title(parent, step_num, title, desc):
            tk.Label(parent, text=f'步骤 {step_num} · {title}', bg=PALETTE['CARD'], fg=PALETTE['INK'],
                     font=('Segoe UI', 10, 'bold')).pack(anchor='w')
            tk.Label(parent, text=desc, bg=PALETTE['CARD'], fg=PALETTE['MUTED'],
                     font=('Segoe UI', 8), wraplength=445, justify='left').pack(anchor='w', pady=(2, 8))

        # Mode Slots
        self.mode_slot = tk.Frame(panel, bg=PALETTE['PAPER'])
        self.mode_slot.pack(fill='x')
        self.mode_host = tk.Frame(self.mode_slot, bg=PALETTE['PAPER'])
        self.mode_remote = tk.Frame(self.mode_slot, bg=PALETTE['PAPER'])

        # ==================== HOST MODE (Strict Sequential Streaming Workflow) ====================
        # Topology Overview Card (only on Host tab)
        self.topo_card = tk.Frame(self.mode_host, bg=PALETTE['CARD'], highlightbackground=PALETTE['LINE'], highlightthickness=1, padx=14, pady=12)
        self.topo_card.pack(fill='x', pady=(0, 10))
        left_n = tk.Frame(self.topo_card, bg=PALETTE['CARD'])
        left_n.pack(side='left', fill='x', expand=True)
        tk.Label(left_n, image=self._icons['pc'], bg=PALETTE['CARD']).pack()
        tk.Label(left_n, textvariable=self.pc_name_var, bg=PALETTE['CARD'], fg=PALETTE['INK'],
                 font=('Segoe UI', 9, 'bold')).pack(pady=(3, 1))
        tk.Label(left_n, textvariable=self.pc_id_var, bg=PALETTE['CARD'], fg=PALETTE['MUTED'],
                 font=('Consolas', 8)).pack(pady=(0, 3))
        id_btns = tk.Frame(left_n, bg=PALETTE['CARD'])
        id_btns.pack()
        self.pc_badge = PillBadge(id_btns, '未启动', PALETTE['OAT'], PALETTE['MUTED'], height=22, font=('Segoe UI', 8, 'bold'))
        self.pc_badge.pack(side='left', padx=(0, 4))
        PillButton(
            id_btns, '重命名', self.rename_host_dialog,
            bg=PALETTE['PAPER'], hover_bg=PALETTE['OAT'], fg=PALETTE['INK'], border=PALETTE['LINE'],
            height=22, radius=99, font=('Segoe UI', 8, 'bold'), width=56,
        ).pack(side='left')

        mid_n = tk.Frame(self.topo_card, bg=PALETTE['CARD'])
        mid_n.pack(side='left', padx=8)
        PillBadge(mid_n, '⇄  P2P 加密直连  ⇄', PALETTE['OAT'], PALETTE['MUTED'], PALETTE['LINE'], height=24, font=('Segoe UI', 8, 'bold')).pack()

        right_n = tk.Frame(self.topo_card, bg=PALETTE['CARD'])
        right_n.pack(side='left', fill='x', expand=True)
        tk.Label(right_n, image=self._icons['android'], bg=PALETTE['CARD']).pack()
        tk.Label(right_n, text='控制端节点 (Mobile/PC)', bg=PALETTE['CARD'], fg=PALETTE['INK'], font=('Segoe UI', 9, 'bold')).pack(pady=(3, 3))
        self.peer_badge = PillBadge(right_n, '未授权', PALETTE['PEACH'], PALETTE['RUST'], height=22, font=('Segoe UI', 8, 'bold'))
        self.peer_badge.pack()

        # Step 1: Sunshine Service Credentials
        cred_card = tk.Frame(self.mode_host, bg=PALETTE['CARD'], highlightbackground=PALETTE['LINE'], highlightthickness=1, padx=14, pady=12)
        cred_card.pack(fill='x', pady=(0, 10))
        step_title(cred_card, 1, '串流服务端凭据配置', '用于自动化初始化与鉴权本地 Foundation Sunshine 及 Web 网关（由 Windows DPAPI 加密存储）')
        add_field(cred_card, 'Sunshine 管理员账号', self.user)
        add_field(cred_card, 'Sunshine 管理密码', self.password, True)
        tk.Checkbutton(
            cred_card, text='启用广域网 P2P 穿透（未达成 P2P 直连时自动拒绝外网串流）', variable=self.wan,
            bg=PALETTE['CARD'], fg=PALETTE['MUTED'], activebackground=PALETTE['CARD'],
            selectcolor=PALETTE['PAPER'], font=('Segoe UI', 9),
        ).pack(anchor='w')

        # Step 2: EasyTier Signaling Node Screening
        et_host_card = tk.Frame(self.mode_host, bg=PALETTE['CARD'], highlightbackground=PALETTE['LINE'], highlightthickness=1, padx=14, pady=12)
        et_host_card.pack(fill='x', pady=(0, 10))
        et_hdr = tk.Frame(et_host_card, bg=PALETTE['CARD'])
        et_hdr.pack(fill='x')
        tk.Label(et_hdr, text='步骤 2 · P2P 信令节点筛选 (EasyTier)', bg=PALETTE['CARD'], fg=PALETTE['INK'], font=('Segoe UI', 10, 'bold')).pack(side='left')
        self.et_badge = PillBadge(et_hdr, '待探测', PALETTE['OAT'], PALETTE['MUTED'], height=24, font=('Segoe UI', 8, 'bold'))
        self.et_badge.pack(side='right')
        self.et_summary = tk.StringVar(value='仅保留低延迟可达的信令中继节点用于 P2P 前置握手，屏蔽不可达节点')
        tk.Label(et_host_card, textvariable=self.et_summary, bg=PALETTE['CARD'], fg=PALETTE['MUTED'],
                 font=('Segoe UI', 8), wraplength=445, justify='left').pack(anchor='w', pady=(6, 8))
        et_btns = tk.Frame(et_host_card, bg=PALETTE['CARD'])
        et_btns.pack(fill='x')
        self.et_edit_btn = PillButton(
            et_btns, f'信令节点列表 ({len(self._configured_peers())})', self.edit_peers,
            bg=PALETTE['OAT'], hover_bg=PALETTE['OAT_HOVER'], fg=PALETTE['INK'], border=PALETTE['LINE'],
            icon=self._icons['nodes_ink'], height=36, radius=10, font=('Segoe UI', 9, 'bold'),
        )
        self.et_edit_btn.pack(side='left', fill='x', expand=True, padx=(0, 8))
        self.et_scan_btn = PillButton(
            et_btns, '执行节点探测', self.rescan_peers,
            bg=PALETTE['PAPER'], hover_bg=PALETTE['OAT'], fg=PALETTE['INK'], border=PALETTE['LINE'],
            icon=self._icons['refresh_ink'], height=36, radius=10, font=('Segoe UI', 9, 'bold'), width=142,
        )
        self.et_scan_btn.pack(side='right')

        # Step 3: Device Authentication & Pairing
        pair_card = tk.Frame(self.mode_host, bg=PALETTE['CARD'], highlightbackground=PALETTE['LINE'], highlightthickness=1, padx=14, pady=12)
        pair_card.pack(fill='x', pady=(0, 10))
        step_title(pair_card, 3, '控制端身份授权与配对', '未绑定前令牌按下方有效期过期（推荐更改为更短时间）；任意设备完成首次绑定即永久锁定')
        ttl_row = tk.Frame(pair_card, bg=PALETTE['CARD'])
        ttl_row.pack(fill='x', pady=(0, 8))
        tk.Label(ttl_row, text='首次绑定有效期', bg=PALETTE['CARD'], fg=PALETTE['INK'], font=('Segoe UI', 9, 'bold')).pack(side='left')
        ttl_menu = tk.OptionMenu(
            ttl_row,
            self.ticket_ttl_var,
            *[label for _, label in auth.TICKET_TTL_CHOICES],
            command=lambda _val: self._save_ticket_ttl(),
        )
        ttl_menu.configure(
            bg=PALETTE['PAPER'], fg=PALETTE['INK'], activebackground=PALETTE['OAT'], activeforeground=PALETTE['INK'],
            highlightbackground=PALETTE['LINE'], highlightthickness=1, relief='flat', font=('Segoe UI', 8, 'bold'), bd=0,
        )
        ttl_menu['menu'].configure(bg=PALETTE['CARD'], fg=PALETTE['INK'], activebackground=PALETTE['PEACH'], font=('Segoe UI', 9))
        ttl_menu.pack(side='right', fill='x', expand=True, padx=(10, 0))
        pair_row = tk.Frame(pair_card, bg=PALETTE['CARD'])
        pair_row.pack(fill='x')
        PillButton(
            pair_row, '生成移动端配对二维码', lambda: self.issue('phone'),
            bg=PALETTE['OAT'], hover_bg=PALETTE['OAT_HOVER'], fg=PALETTE['INK'], border=PALETTE['LINE'],
            icon=self._icons['qr_ink'], height=38, radius=11, font=('Segoe UI', 9, 'bold'),
        ).pack(side='left', fill='x', expand=True, padx=(0, 8))
        PillButton(
            pair_row, '签发桌面端授权令牌', lambda: self.issue('pc'),
            bg=PALETTE['PAPER'], hover_bg=PALETTE['OAT'], fg=PALETTE['INK'], border=PALETTE['LINE'],
            icon=self._icons['pc_ink'], height=38, radius=11, font=('Segoe UI', 9, 'bold'),
        ).pack(side='left', fill='x', expand=True)

        # Step 4: Service Lifecycle Control
        ctrl_card = tk.Frame(self.mode_host, bg=PALETTE['CARD'], highlightbackground=PALETTE['LINE'], highlightthickness=1, padx=14, pady=12)
        ctrl_card.pack(fill='x', pady=(0, 10))
        step_title(ctrl_card, 4, '串流服务与 P2P 握手控制', '启动后依次拉起本地媒体编码服务、mDNS/EasyTier 信令监听及 LNXP/LNXD 直连通道')
        self.start_btn = PillButton(
            ctrl_card, '启动串流服务并监听连接', self.start_host,
            bg=PALETTE['CLAY'], hover_bg=PALETTE['CLAY_HOVER'], fg=PALETTE['WHITE'],
            icon=self._icons['bolt_white'], height=42, radius=12, font=('Segoe UI', 10, 'bold'),
        )
        self.start_btn.pack(fill='x', pady=(0, 8))
        PillButton(
            ctrl_card, '停止服务并断开会话', self.stop,
            bg=PALETTE['RED_BG'], hover_bg=PALETTE['RED_HOVER'], fg=PALETTE['RED'], border=PALETTE['RED_BORDER'],
            icon=self._icons['stop_red'], height=38, radius=11, font=('Segoe UI', 9, 'bold'),
        ).pack(fill='x')

        # ==================== REMOTE CONTROL MODE (Connectable P2P Hosts + Auth & Launch) ====================
        # Connectable P2P Remote Hosts Card (compact icons)
        self.remote_hosts_card = tk.Frame(self.mode_remote, bg=PALETTE['CARD'], highlightbackground=PALETTE['LINE'], highlightthickness=1, padx=14, pady=12)
        self.remote_hosts_card.pack(fill='x', pady=(0, 10))
        rh_hdr = tk.Frame(self.remote_hosts_card, bg=PALETTE['CARD'])
        rh_hdr.pack(fill='x', pady=(0, 8))
        self.remote_hosts_title = tk.Label(rh_hdr, text='当前可连接的 P2P 被控端', bg=PALETTE['CARD'], fg=PALETTE['INK'], font=('Segoe UI', 10, 'bold'))
        self.remote_hosts_title.pack(side='left')
        PillButton(
            rh_hdr, '刷新', self.scan_remote_hosts,
            bg=PALETTE['PAPER'], hover_bg=PALETTE['OAT'], fg=PALETTE['INK'], border=PALETTE['LINE'],
            icon=self._icons['refresh_ink'], height=26, radius=99, font=('Segoe UI', 8, 'bold'), width=68,
        ).pack(side='right')
        self.remote_more_btn = PillButton(
            rh_hdr, '⋮', self._open_remote_overflow_menu,
            bg=PALETTE['OAT'], hover_bg=PALETTE['OAT_HOVER'], fg=PALETTE['INK'], border=PALETTE['LINE'],
            height=26, radius=99, font=('Segoe UI', 9, 'bold'), width=52,
        )
        self.remote_hosts_list = tk.Frame(self.remote_hosts_card, bg=PALETTE['CARD'])
        self.remote_hosts_list.pack(fill='x')

        # Step 1: Host Auth Token & Mobile Verification
        remote_cred = tk.Frame(self.mode_remote, bg=PALETTE['CARD'], highlightbackground=PALETTE['LINE'], highlightthickness=1, padx=14, pady=12)
        remote_cred.pack(fill='x', pady=(0, 10))
        step_title(remote_cred, 1, '新增绑定与动态码验证', '填入被控端签发的桌面端授权令牌（首次或重置后必填）及 8 位动态验证码；已绑定主机可点上方小图标直连')
        add_field(remote_cred, '被控端一次性授权令牌', self.ticket, True)
        add_field(remote_cred, '移动端 8 位动态验证码（留空则触发在线移动端签名确认）', self.code)

        # Step 2: Establish P2P & Launch Stream
        remote_ctrl = tk.Frame(self.mode_remote, bg=PALETTE['CARD'], highlightbackground=PALETTE['LINE'], highlightthickness=1, padx=14, pady=12)
        remote_ctrl.pack(fill='x', pady=(0, 10))
        step_title(remote_ctrl, 2, 'P2P 会话建立与串流接入', '完成双向鉴权与 UDP 穿透后，将在本机回环浏览器窗口打开串流会话')
        PillButton(
            remote_ctrl, '建立 P2P 直连并启动串流', self.start_remote,
            bg=PALETTE['CLAY'], hover_bg=PALETTE['CLAY_HOVER'], fg=PALETTE['WHITE'],
            icon=self._icons['bolt_white'], height=42, radius=12, font=('Segoe UI', 10, 'bold'),
        ).pack(fill='x', pady=(0, 8))
        PillButton(
            remote_ctrl, '中断握手并断开连接', self.stop,
            bg=PALETTE['RED_BG'], hover_bg=PALETTE['RED_HOVER'], fg=PALETTE['RED'], border=PALETTE['RED_BORDER'],
            icon=self._icons['stop_red'], height=38, radius=11, font=('Segoe UI', 9, 'bold'),
        ).pack(fill='x')
        tk.Label(
            remote_ctrl, textvariable=self.status, bg=PALETTE['CARD'], fg=PALETTE['RUST'],
            font=('Segoe UI', 8, 'bold'), wraplength=445, justify='left',
        ).pack(anchor='w', pady=(8, 0))

        # Live Telemetry Status Card
        self.status_card = tk.Frame(panel, bg=PALETTE['CARD'], highlightbackground=PALETTE['LINE'], highlightthickness=1, padx=14, pady=12)
        tk.Label(self.status_card, text='运行状态遥测', bg=PALETTE['CARD'], fg=PALETTE['MUTED'],
                 font=('Segoe UI', 8, 'bold')).pack(anchor='w')
        tk.Label(self.status_card, textvariable=self.status, bg=PALETTE['CARD'], fg=PALETTE['INK'],
                 font=('Segoe UI', 10, 'bold'), wraplength=445, justify='left').pack(anchor='w', pady=(2, 0))
        tk.Label(self.status_card, textvariable=self.status_sub, bg=PALETTE['CARD'], fg=PALETTE['MUTED'],
                 font=('Segoe UI', 8), wraplength=445, justify='left').pack(anchor='w', pady=(3, 0))
        self.status_card.pack(fill='x', pady=(0, 10))

        # Bottom Exit & Mode-Switch Row (explicitly shuts down Direct and returns to Hub or exits)
        footer = tk.Frame(panel, bg=PALETTE['PAPER'])
        footer.pack(fill='x')
        PillButton(
            footer, '切换回 Hub 云私服模式', self.switch_to_hub_mode,
            bg=PALETTE['OAT'], hover_bg=PALETTE['OAT_HOVER'], fg=PALETTE['INK'], border=PALETTE['LINE'],
            icon=self._icons['refresh_ink'], height=36, radius=10, font=('Segoe UI', 9, 'bold'),
        ).pack(fill='x', pady=(0, 6))
        PillButton(
            footer, '退出 Direct（关闭服务与同目录 Sunshine）', self.quit_app,
            bg=PALETTE['RED_BG'], hover_bg=PALETTE['RED_HOVER'], fg=PALETTE['RED'], border=PALETTE['RED_BORDER'],
            icon=self._icons['stop_red'], height=40, radius=10, font=('Segoe UI', 9, 'bold'),
        ).pack(fill='x')

        self.status.trace_add('write', lambda *_a: self._refresh_badges())
        self._switch_mode('host')
        self._refresh_identity_views()
        self._refresh_badges()
        self._refresh_et_card()

        self._poll_after_id = self.root.after(25, self._poll_ui_queue)
        self.root.after(120, self.rescan_peers)
        if reconnect_mode == 'remote' and 'remote' in self.state:
            self._switch_mode('remote')
            self.status.set('OTA 升级完成，正在自动重连远端主机...')
            self.root.after(220, self.start_remote)
        elif reconnect_mode == 'host' and self.user.get().strip() and self.password.get():
            self._switch_mode('host')
            self.host_wanted = True
            self.status.set('OTA 升级完成，正在自动恢复主机串流服务与监听...')
            self.root.after(180, self.start_host)
        elif self.user.get().strip() and self.password.get() and 'phone' in self.state:
            self.host_wanted = True
            self.status.set('检测到已授权设备，正在自动启动串流服务并监听连接...')
            self.root.after(180, self.start_host)

    def _configured_peers(self):
        return list(self.state.get('peers') or bootstrap.DEFAULT_PEERS)

    def _switch_mode(self, mode):
        self.mode = mode
        if mode == 'host':
            self.mode_remote.pack_forget()
            self.mode_host.pack(fill='x')
            self.tab_host_btn.configure_style(bg=PALETTE['CARD'], hover_bg=PALETTE['CARD'], fg=PALETTE['INK'], border=PALETTE['LINE'])
            self.tab_remote_btn.configure_style(bg=PALETTE['OAT'], hover_bg=PALETTE['OAT_HOVER'], fg=PALETTE['MUTED'], border=None)
            self.status_sub.set('按步骤顺序完成：服务凭据配置 → 信令节点筛选 → 设备授权配对 → 启动串流服务')
        else:
            self.mode_host.pack_forget()
            self.mode_remote.pack(fill='x')
            self.tab_remote_btn.configure_style(bg=PALETTE['CARD'], hover_bg=PALETTE['CARD'], fg=PALETTE['INK'], border=PALETTE['LINE'])
            self.tab_host_btn.configure_style(bg=PALETTE['OAT'], hover_bg=PALETTE['OAT_HOVER'], fg=PALETTE['MUTED'], border=None)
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
        self._ui(lambda: self.status.set(text))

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
            self.pc_badge.set_badge('服务已就绪', PALETTE['SAGE'], PALETTE['GREEN'])
        elif any(k in st for k in ('失败', '缺少', '未就绪', '拒绝', '波动', '鉴权')):
            self.header_badge.set_badge('● 状态异常', PALETTE['RED_BG'], PALETTE['RED'], PALETTE['RED_BORDER'])
            self.pc_badge.set_badge('服务异常', PALETTE['RED_BG'], PALETTE['RED'], PALETTE['RED_BORDER'])
        elif self.task is not None or self.host_wanted or '正在' in st:
            self.header_badge.set_badge('● 建链中', PALETTE['PEACH'], PALETTE['RUST'])
            self.pc_badge.set_badge('初始化中', PALETTE['PEACH'], PALETTE['RUST'])
        else:
            self.header_badge.set_badge('● 服务未启动', PALETTE['OAT'], PALETTE['INK'], PALETTE['LINE'])
            self.pc_badge.set_badge('未启动', PALETTE['OAT'], PALETTE['MUTED'])

        if 'phone' in self.state and self.state['phone'].get('pub'):
            self.peer_badge.set_badge('已授权配对', PALETTE['SAGE'], PALETTE['GREEN'])
        elif 'phone' in self.state:
            self.peer_badge.set_badge('待认证配对', PALETTE['PEACH'], PALETTE['RUST'])
        else:
            self.peer_badge.set_badge('未绑定', PALETTE['OAT'], PALETTE['MUTED'])

        if self.task is not None:
            self.start_btn.configure_style(
                text='串流服务与 P2P 监听运行中',
                bg=PALETTE['GREEN'], hover_bg=PALETTE['GREEN_HOVER'], fg=PALETTE['WHITE'],
            )
        else:
            self.start_btn.configure_style(
                text='启动串流服务并监听连接',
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

    def _on_state_persisted(self, state):
        save(state)
        def check():
            if not self.running:
                return
            for r in list(self._qr_popups):
                if state.get(r, {}).get('pub'):
                    self._close_paired_popup(r)
                    if r == 'phone':
                        self.status.set('移动端扫码鉴权成功，已完成配对')
            self._refresh_badges()
        self._ui(check)

    def selected_ticket_ttl(self):
        rev = {label: sec for sec, label in auth.TICKET_TTL_CHOICES}
        return rev.get(self.ticket_ttl_var.get(), auth.DEFAULT_TICKET_TTL)

    def _save_ticket_ttl(self):
        self.state['ticket_ttl'] = self.selected_ticket_ttl()
        save(self.state)

    def issue(self, role):
        if role in self.state and not messagebox.askyesno('重置设备授权', '重新签发将吊销旧设备的连接授权，是否继续？'):
            return
        old_popup = self._qr_popups.pop(role, None)
        if old_popup is not None and old_popup.winfo_exists():
            old_popup.destroy()
        if self.task and role == 'phone':
            # Only restart host when resetting phone slot; for pc slot, Host.run picks up state['pc'] automatically
            # without dropping active Sunshine or phone links.
            self.host_restart = bool(self.user.get().strip() and self.password.get())
            self.stop()
        ttl = self.selected_ticket_ttl()
        self.state['ticket_ttl'] = ttl
        ticket = auth.issue(self.state, role, ttl=ttl)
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
        tk.Label(wrap, text='移动端扫码授权二维码' if role == 'phone' else '控制端一次性授权令牌',
                 bg=PALETTE['PAPER'], fg=PALETTE['INK'], font=('Georgia', 14, 'bold')).pack(anchor='w', pady=(0, 10))

        card = tk.Frame(wrap, bg=PALETTE['CARD'], highlightbackground=PALETTE['LINE'], highlightthickness=1, padx=16, pady=14)
        card.pack(fill='x')

        def expire():
            if not popup.winfo_exists():
                self._qr_popups.pop(role, None)
                return
            entry_role = self.state.get(role) or {}
            if entry_role.get('pub') or entry_role.get('expires', 0) <= time.time():
                self._close_paired_popup(role)
            else:
                popup.after(250, expire)
        popup.after(250, expire)

        if role == 'phone':
            if segno is not None:
                out = io.BytesIO()
                segno.make(ticket).save(out, kind='png', scale=5)
                popup.qr = ImageTk.PhotoImage(Image.open(out))
                tk.Label(card, image=popup.qr, bg=PALETTE['CARD']).pack(pady=6)
            else:
                tk.Label(
                    card,
                    text='当前精简运行环境未内置二维码组件，请直接复制下方配对码。',
                    bg=PALETTE['PEACH'], fg=PALETTE['RUST'], font=('Segoe UI', 8, 'bold'),
                    padx=10, pady=8, wraplength=320,
                ).pack(pady=6)
            tk.Label(card, text=f'本机名称: {self.state.get("name", "")}  ·  识别 ID: {self.host_id}',
                     bg=PALETTE['CARD'], fg=PALETTE['INK'], font=('Consolas', 8, 'bold')).pack(pady=(2, 2))
            label = '请使用移动端 APK「扫码添加被控主机」扫描此二维码；认证通过后本窗口将自动关闭。'
            if self.user.get().strip() and self.password.get() and not self.task:
                self.root.after(50, self.start_host)
            elif not self.task:
                PillButton(wrap, '启动串流服务并监听连接', self.start_host, bg=PALETTE['CLAY'], hover_bg=PALETTE['CLAY_HOVER'],
                           fg=PALETTE['WHITE'], icon=self._icons['bolt_white'], height=38, radius=10).pack(fill='x', pady=(10, 0))
            tk.Label(card, textvariable=self.status, bg=PALETTE['CARD'], fg=PALETTE['MUTED'], font=('Segoe UI', 9)).pack(pady=(6, 0))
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
            copy_btn = PillButton(card, '复制一次性授权令牌', copy_ticket, bg=PALETTE['OAT'], hover_bg=PALETTE['OAT_HOVER'],
                                  fg=PALETTE['INK'], border=PALETTE['LINE'], height=34, radius=9, font=('Segoe UI', 9, 'bold'))
            copy_btn.pack(fill='x')
            if self.user.get().strip() and self.password.get() and not self.task:
                self.root.after(50, self.start_host)
            elif not self.task:
                PillButton(wrap, '启动串流服务并监听连接', self.start_host, bg=PALETTE['CLAY'], hover_bg=PALETTE['CLAY_HOVER'],
                           fg=PALETTE['WHITE'], icon=self._icons['bolt_white'], height=38, radius=10).pack(fill='x', pady=(10, 0))
            label = '请通过安全通道传递至控制端 PC 填入；授权认证完成后本窗口将自动关闭。'
        tk.Label(wrap, text=label, bg=PALETTE['PAPER'], fg=PALETTE['MUTED'], font=('Segoe UI', 9), wraplength=360, justify='left').pack(pady=(10, 0))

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
                self.upgrade_btn.pack(side='right', padx=(0, 8))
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
        def set_active_host(h):
            self.active_host = h
        try:
            while self.running and self.host_wanted:
                try:
                    await host(
                        self.state, user, password, wan, self._set_status,
                        persist=self._on_state_persisted,
                        on_rename=on_host_renamed,
                        host_cb=set_active_host,
                        on_ota=self._on_ota_available,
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
        tk.Label(wrap, text='支持批量粘贴多行或分隔节点 URI（tcp://、udp://、ws://、wss://），保存后自动执行连通性粗扫描并剔除不可达节点。',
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

    def start_remote(self):
        raw_ticket = self.ticket.get().strip().strip('"\'')
        if raw_ticket:
            try:
                profile = auth.import_ticket(raw_ticket)
            except (KeyError, ValueError, TypeError):
                msg = '被控端授权令牌格式无效，请从被控端重新复制完整的一次性“桌面端授权令牌”'
                self.status.set(msg)
                messagebox.showwarning('授权令牌无效', msg)
                return
            if profile['role'] == 'phone':
                msg = '当前填入的是移动端二维码凭据，请在被控端点击「签发桌面端授权令牌」再粘贴到此处'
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
            msg = '尚未绑定远端被控主机，被控端一次性授权令牌不可留空：请先在被控端点击「签发桌面端授权令牌」并粘贴到步骤 1 第一栏'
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
                )
            finally:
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
                transport.REFUSED + '。\n\n请检查：\n1. 被控端是否保持“启动串流服务并监听连接”运行中\n2. 手机动态码是否为 8 位有效数字（或留空改用手机端确认）\n3. 手机与系统时间是否准确且 EasyTier 节点可达',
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
        cfg = load_config()
        cfg.client_mode = 'hub'
        save_config(cfg)
        self.switch_to_mode = 'hub'
        self.close()

    def quit_app(self):
        self.close()

    def close(self):
        self.stop()
        self.running = False
        self._stop_tray()
        if self._poll_after_id is not None:
            with _suppress_tk():
                self.root.after_cancel(self._poll_after_id)
            self._poll_after_id = None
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
