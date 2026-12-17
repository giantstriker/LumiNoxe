from __future__ import annotations

import math
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk
try:
    from tkinter import font as tkfont
except Exception:
    tkfont = None  # Frozen builds predating tkinter.font fallback to Tcl `font measure`
import webbrowser

from PIL import Image, ImageTk
try:
    from PIL import ImageDraw
except Exception:
    ImageDraw = None  # Frozen builds predating ImageDraw fallback to pure-Python _RasterDraw
import pystray

from . import __version__
from .config_store import ClientConfig, app_base_dir, config_file_path, evaluate_password_strength, load_config, save_config
from .i18n import LANG_META, SUPPORTED_LANGS, active_lang, tr
from .installer import auto_pair, check_bundled_packages, full_connect_and_deploy, resource_path
from .net_traversal import detect_lan_ipv4
from .service_manager import (
    ManagedMoonlightWeb,
    ManagedSunshine,
    cleanup_client_caches,
    ensure_web_firewall_rule,
    get_service_statuses,
    get_sunshine_ports,
    install_system_boot_service,
    is_admin,
    is_hkcu_autostart_enabled,
    is_system_boot_service_enabled,
    is_system_daemon_alive,
    kill_other_client_instances,
    read_log_tail,
    register_autostart,
    relaunch_as_admin,
    request_system_daemon_reload,
    run_elevated_action,
    stop_system_boot_service_runtime,
    uninstall_system_boot_service,
    unregister_autostart,
)
from .tunnel import EmbeddedTunnelClient

PALETTE = {
    "PAPER": "#F9F8F5",
    "OAT": "#F0EEE6",
    "OAT_HOVER": "#E5E2D7",
    "CARD": "#FFFEFA",
    "CARD_HOVER": "#F5F3EC",
    "LINE": "#E5E3DB",
    "INK": "#292824",
    "MUTED": "#706E65",
    "CLAY": "#D97757",
    "CLAY_HOVER": "#C86747",
    "RUST": "#AD4F32",
    "PEACH": "#FAECE4",
    "GREEN": "#34684F",
    "GREEN_HOVER": "#2A5741",
    "SAGE": "#E6EFE7",
    "RED": "#9F3D31",
    "RED_BG": "#FCECEA",
    "RED_HOVER": "#F7DCD8",
    "RED_BORDER": "#E8B9B3",
    "WHITE": "#FFFEFA",
    "CONSOLE_BG": "#1E1D1A",
    "CONSOLE_FG": "#F5EFE6",
}


def _rounded_pts(x1: float, y1: float, x2: float, y2: float, r: float) -> list[float]:
    r = min(r, max(1.0, (x2 - x1) / 2.0), max(1.0, (y2 - y1) / 2.0))
    return [
        x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
        x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
    ]


class _RasterDraw:
    """Minimal RGBA rasterizer fallback when frozen PIL builds lack PIL.ImageDraw."""

    def __init__(self, w: int, h: int) -> None:
        self.w = int(w)
        self.h = int(h)
        self.buf = bytearray(self.w * self.h * 4)

    @staticmethod
    def _rgba(c: str | tuple | None) -> tuple[int, int, int, int] | None:
        if not c:
            return None
        if isinstance(c, tuple):
            return (c[0], c[1], c[2], c[3] if len(c) > 3 else 255)
        s = str(c).lstrip("#")
        if len(s) == 6:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16), 255)
        if len(s) == 8:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16), int(s[6:8], 16))
        return (0, 0, 0, 255)

    def _put(self, x: int, y: int, col: tuple[int, int, int, int]) -> None:
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 4
            self.buf[i], self.buf[i + 1], self.buf[i + 2], self.buf[i + 3] = col

    def _disk(self, cx: float, cy: float, r: float, col: tuple[int, int, int, int]) -> None:
        r2 = r * r
        x0, x1 = max(0, int(cx - r - 1)), min(self.w - 1, int(cx + r + 1))
        y0, y1 = max(0, int(cy - r - 1)), min(self.h - 1, int(cy + r + 1))
        for y in range(y0, y1 + 1):
            dy = (y + 0.5) - cy
            for x in range(x0, x1 + 1):
                dx = (x + 0.5) - cx
                if dx * dx + dy * dy <= r2:
                    self._put(x, y, col)

    def _seg(self, x0: float, y0: float, x1: float, y1: float, width: float, col: tuple[int, int, int, int]) -> None:
        r = max(0.75, width / 2.0)
        r2 = r * r
        vx, vy = x1 - x0, y1 - y0
        l2 = vx * vx + vy * vy
        bx0, bx1 = max(0, int(min(x0, x1) - r - 1)), min(self.w - 1, int(max(x0, x1) + r + 1))
        by0, by1 = max(0, int(min(y0, y1) - r - 1)), min(self.h - 1, int(max(y0, y1) + r + 1))
        for y in range(by0, by1 + 1):
            py = y + 0.5
            for x in range(bx0, bx1 + 1):
                px = x + 0.5
                t = 0.0 if l2 <= 1e-6 else max(0.0, min(1.0, ((px - x0) * vx + (py - y0) * vy) / l2))
                dx, dy = px - (x0 + t * vx), py - (y0 + t * vy)
                if dx * dx + dy * dy <= r2:
                    self._put(x, y, col)

    @staticmethod
    def _norm_pts(pts) -> list[tuple[float, float]]:
        if pts and isinstance(pts[0], (int, float)):
            return [(float(pts[i]), float(pts[i + 1])) for i in range(0, len(pts) - 1, 2)]
        return [(float(p[0]), float(p[1])) for p in pts]

    def line(self, pts, fill=None, width: float = 1, joint=None) -> None:
        col = self._rgba(fill)
        p = self._norm_pts(pts)
        if not col or len(p) < 2:
            return
        for i in range(len(p) - 1):
            self._seg(p[i][0], p[i][1], p[i + 1][0], p[i + 1][1], width, col)

    def polygon(self, pts, fill=None, outline=None, width: float = 1) -> None:
        p = self._norm_pts(pts)
        if len(p) < 3:
            return
        fc = self._rgba(fill)
        if fc:
            xs = [pt[0] for pt in p]
            ys = [pt[1] for pt in p]
            bx0, bx1 = max(0, int(min(xs))), min(self.w - 1, int(max(xs)) + 1)
            by0, by1 = max(0, int(min(ys))), min(self.h - 1, int(max(ys)) + 1)
            n = len(p)
            for y in range(by0, by1 + 1):
                py = y + 0.5
                inter: list[float] = []
                for i in range(n):
                    ax, ay = p[i]
                    bx, by = p[(i + 1) % n]
                    if (ay <= py < by) or (by <= py < ay):
                        inter.append(ax + (py - ay) * (bx - ax) / (by - ay))
                inter.sort()
                for k in range(0, len(inter) - 1, 2):
                    x_s = max(bx0, int(math.ceil(inter[k] - 0.5)))
                    x_e = min(bx1, int(math.floor(inter[k + 1] - 0.5)))
                    for x in range(x_s, x_e + 1):
                        self._put(x, y, fc)
        oc = self._rgba(outline)
        if oc:
            for i in range(len(p)):
                a, b = p[i], p[(i + 1) % len(p)]
                self._seg(a[0], a[1], b[0], b[1], width, oc)

    def ellipse(self, box, fill=None, outline=None, width: float = 1) -> None:
        x0, y0, x1, y1 = [float(v) for v in box]
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        rx, ry = max(0.5, (x1 - x0) / 2.0), max(0.5, (y1 - y0) / 2.0)
        fc, oc = self._rgba(fill), self._rgba(outline)
        w = max(1.0, float(width))
        irx, iry = max(0.1, rx - w), max(0.1, ry - w)
        bx0, bx1 = max(0, int(x0 - 1)), min(self.w - 1, int(x1 + 1))
        by0, by1 = max(0, int(y0 - 1)), min(self.h - 1, int(y1 + 1))
        for y in range(by0, by1 + 1):
            dy = (y + 0.5) - cy
            for x in range(bx0, bx1 + 1):
                dx = (x + 0.5) - cx
                d_out = (dx * dx) / (rx * rx) + (dy * dy) / (ry * ry)
                if d_out <= 1.0:
                    in_hole = (dx * dx) / (irx * irx) + (dy * dy) / (iry * iry) < 1.0
                    if oc and not in_hole:
                        self._put(x, y, oc)
                    elif fc:
                        self._put(x, y, fc)

    def rectangle(self, box, fill=None, outline=None, width: float = 1) -> None:
        self.rounded_rectangle(box, radius=0, fill=fill, outline=outline, width=width)

    def rounded_rectangle(self, box, radius: float = 0, fill=None, outline=None, width: float = 1) -> None:
        x0, y0, x1, y1 = [float(v) for v in box]
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        hw, hh = max(0.5, (x1 - x0) / 2.0), max(0.5, (y1 - y0) / 2.0)
        r = max(0.0, min(float(radius), hw, hh))
        fc, oc = self._rgba(fill), self._rgba(outline)
        w = max(1.0, float(width))
        bx0, bx1 = max(0, int(x0 - 1)), min(self.w - 1, int(x1 + 1))
        by0, by1 = max(0, int(y0 - 1)), min(self.h - 1, int(y1 + 1))
        for y in range(by0, by1 + 1):
            ay = abs((y + 0.5) - cy)
            for x in range(bx0, bx1 + 1):
                ax = abs((x + 0.5) - cx)
                qx, qy = ax - (hw - r), ay - (hh - r)
                sd = math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - r
                if sd <= 0.0:
                    if oc and sd > -w:
                        self._put(x, y, oc)
                    elif fc:
                        self._put(x, y, fc)

    def arc(self, box, start: float = 0, end: float = 360, fill=None, width: float = 1) -> None:
        col = self._rgba(fill)
        if not col:
            return
        x0, y0, x1, y1 = [float(v) for v in box]
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        rx, ry = max(1.0, (x1 - x0) / 2.0 - width / 2.0), max(1.0, (y1 - y0) / 2.0 - width / 2.0)
        a, b = float(start), float(end)
        if b < a:
            b += 360.0
        steps = max(24, int((b - a) / 5.0))
        pts = []
        for i in range(steps + 1):
            ang = math.radians(a + (b - a) * i / steps)
            pts.append((cx + math.cos(ang) * rx, cy + math.sin(ang) * ry))
        self.line(pts, fill=col, width=width)


def _make_icons() -> dict[str, ImageTk.PhotoImage]:
    """Render 4x supersampled Sunshine & vector UI icons matching LumiNoxe Direct."""
    out: dict[str, ImageTk.PhotoImage] = {}
    lanczos = getattr(getattr(Image, "Resampling", Image), "LANCZOS", 1)

    def build(size: int, fn) -> ImageTk.PhotoImage:
        scale = 4
        side = size * scale
        if ImageDraw is not None:
            img = Image.new("RGBA", (side, side), (0, 0, 0, 0))
            fn(ImageDraw.Draw(img), side)
        else:
            rd = _RasterDraw(side, side)
            fn(rd, side)
            img = Image.frombytes("RGBA", (side, side), bytes(rd.buf))
        return ImageTk.PhotoImage(img.resize((size, size), lanczos))

    def draw_sunshine(d, s: int) -> None:
        cx = cy = s / 2
        for i in range(8):
            ang = math.radians(i * 45)
            dx, dy = math.cos(ang), math.sin(ang)
            px, py = -dy, dx
            r0, r1, w = s * 0.31, s * 0.47, s * 0.065
            d.polygon(
                [
                    (cx + dx * r1, cy + dy * r1),
                    (cx + dx * r0 - px * w, cy + dy * r0 - py * w),
                    (cx + dx * r0 + px * w, cy + dy * r0 + py * w),
                ],
                fill=PALETTE["CLAY"],
            )
        d.ellipse([s * 0.24, s * 0.24, s * 0.76, s * 0.76], fill="#F09A3E")
        d.ellipse([s * 0.33, s * 0.33, s * 0.67, s * 0.67], fill="#FFD88A")

    def draw_pc(d: ImageDraw.ImageDraw, s: int) -> None:
        lw = max(4, s // 14)
        d.rounded_rectangle(
            [s * 0.10, s * 0.16, s * 0.90, s * 0.70],
            radius=s * 0.10,
            fill=PALETTE["PEACH"],
            outline=PALETTE["INK"],
            width=lw,
        )
        d.rounded_rectangle([s * 0.22, s * 0.28, s * 0.78, s * 0.58], radius=s * 0.05, fill=PALETTE["CARD"])
        d.ellipse([s * 0.43, s * 0.36, s * 0.57, s * 0.50], fill=PALETTE["CLAY"])
        d.line([s * 0.50, s * 0.70, s * 0.50, s * 0.84], fill=PALETTE["INK"], width=lw)
        d.line([s * 0.30, s * 0.84, s * 0.70, s * 0.84], fill=PALETTE["INK"], width=lw)

    def draw_bolt(color: str):
        def _fn(d: ImageDraw.ImageDraw, s: int) -> None:
            d.polygon(
                [
                    (s * 0.56, s * 0.10),
                    (s * 0.24, s * 0.54),
                    (s * 0.48, s * 0.54),
                    (s * 0.42, s * 0.90),
                    (s * 0.76, s * 0.44),
                    (s * 0.52, s * 0.44),
                ],
                fill=color,
            )

        return _fn

    def draw_refresh(color: str):
        def _fn(d: ImageDraw.ImageDraw, s: int) -> None:
            lw = max(3, s // 14)
            d.arc([s * 0.16, s * 0.16, s * 0.84, s * 0.84], start=35, end=310, fill=color, width=lw)
            d.polygon([(s * 0.84, s * 0.16), (s * 0.84, s * 0.44), (s * 0.58, s * 0.36)], fill=color)

        return _fn

    def draw_stop(color: str):
        def _fn(d: ImageDraw.ImageDraw, s: int) -> None:
            d.rounded_rectangle([s * 0.22, s * 0.22, s * 0.78, s * 0.78], radius=s * 0.14, fill=color)

        return _fn

    def draw_play(color: str):
        def _fn(d: ImageDraw.ImageDraw, s: int) -> None:
            d.polygon([(s * 0.26, s * 0.18), (s * 0.82, s * 0.50), (s * 0.26, s * 0.82)], fill=color)

        return _fn

    def draw_copy(color: str):
        def _fn(d: ImageDraw.ImageDraw, s: int) -> None:
            lw = max(3, s // 14)
            d.rounded_rectangle([s * 0.16, s * 0.14, s * 0.64, s * 0.66], radius=s * 0.08, outline=color, width=lw)
            d.rounded_rectangle(
                [s * 0.36, s * 0.34, s * 0.84, s * 0.86],
                radius=s * 0.08,
                fill=PALETTE["CARD"],
                outline=color,
                width=lw,
            )

        return _fn

    def draw_check(color: str):
        def _fn(d: ImageDraw.ImageDraw, s: int) -> None:
            lw = max(4, s // 12)
            d.line([(s * 0.18, s * 0.54), (s * 0.42, s * 0.76), (s * 0.82, s * 0.24)], fill=color, width=lw, joint="curve")

        return _fn

    def draw_pulse(color: str):
        def _fn(d: ImageDraw.ImageDraw, s: int) -> None:
            lw = max(3, s // 14)
            d.rounded_rectangle([s * 0.10, s * 0.14, s * 0.90, s * 0.86], radius=s * 0.14, outline=color, width=lw)
            d.line(
                [(s * 0.20, s * 0.52), (s * 0.36, s * 0.52), (s * 0.46, s * 0.28), (s * 0.56, s * 0.72), (s * 0.66, s * 0.52), (s * 0.80, s * 0.52)],
                fill=PALETTE["CLAY"],
                width=lw,
                joint="curve",
            )

        return _fn

    def draw_globe(color: str):
        def _fn(d: ImageDraw.ImageDraw, s: int) -> None:
            lw = max(3, s // 15)
            d.ellipse([s * 0.14, s * 0.14, s * 0.86, s * 0.86], outline=color, width=lw)
            d.ellipse([s * 0.34, s * 0.14, s * 0.66, s * 0.86], outline=color, width=max(2, lw - 1))
            d.line([(s * 0.15, s * 0.50), (s * 0.85, s * 0.50)], fill=color, width=max(2, lw - 1))

        return _fn

    def draw_exit(color: str):
        def _fn(d: ImageDraw.ImageDraw, s: int) -> None:
            lw = max(3, s // 14)
            d.line([(s * 0.52, s * 0.18), (s * 0.20, s * 0.18), (s * 0.20, s * 0.82), (s * 0.52, s * 0.82)], fill=color, width=lw)
            d.line([(s * 0.40, s * 0.50), (s * 0.82, s * 0.50)], fill=color, width=lw)
            d.polygon([(s * 0.86, s * 0.50), (s * 0.66, s * 0.33), (s * 0.66, s * 0.67)], fill=color)

        return _fn

    def draw_shield(color: str):
        def _fn(d: ImageDraw.ImageDraw, s: int) -> None:
            lw = max(3, s // 14)
            d.polygon(
                [(s * 0.50, s * 0.12), (s * 0.84, s * 0.26), (s * 0.78, s * 0.64), (s * 0.50, s * 0.88), (s * 0.22, s * 0.64), (s * 0.16, s * 0.26)],
                fill=PALETTE["PEACH"],
                outline=color,
                width=lw,
            )

        return _fn

    def draw_trash(color: str):
        def _fn(d: ImageDraw.ImageDraw, s: int) -> None:
            lw = max(3, s // 14)
            d.line([(s * 0.18, s * 0.26), (s * 0.82, s * 0.26)], fill=color, width=lw)
            d.rectangle([s * 0.38, s * 0.14, s * 0.62, s * 0.26], outline=color, width=max(2, lw - 1))
            d.rounded_rectangle([s * 0.26, s * 0.26, s * 0.74, s * 0.86], radius=s * 0.08, outline=color, width=lw)
            d.line([(s * 0.42, s * 0.40), (s * 0.42, s * 0.72)], fill=color, width=max(2, lw - 1))
            d.line([(s * 0.58, s * 0.40), (s * 0.58, s * 0.72)], fill=color, width=max(2, lw - 1))

        return _fn

    def draw_android(d, s: int) -> None:
        lw = max(4, s // 14)
        d.rounded_rectangle([s * 0.24, s * 0.10, s * 0.76, s * 0.90], radius=s * 0.14, fill=PALETTE["SAGE"], outline=PALETTE["GREEN"], width=lw)
        d.rounded_rectangle([s * 0.32, s * 0.20, s * 0.68, s * 0.74], radius=s * 0.06, fill=PALETTE["CARD"])
        d.ellipse([s * 0.46, s * 0.78, s * 0.54, s * 0.86], fill=PALETTE["GREEN"])

    def draw_qr(color: str):
        def _fn(d, s: int) -> None:
            lw = max(2, s // 18)
            for rx, ry in ((0.14, 0.14), (0.56, 0.14), (0.14, 0.56)):
                d.rounded_rectangle([s * rx, s * ry, s * (rx + 0.30), s * (ry + 0.30)], radius=s * 0.04, outline=color, width=lw)
                d.rectangle([s * (rx + 0.09), s * (ry + 0.09), s * (rx + 0.21), s * (ry + 0.21)], fill=color)
            for fx, fy in ((0.58, 0.58), (0.74, 0.58), (0.58, 0.74), (0.74, 0.74)):
                d.rectangle([s * fx, s * fy, s * (fx + 0.11), s * (fy + 0.11)], fill=color)
        return _fn

    def draw_nodes(color: str):
        def _fn(d, s: int) -> None:
            lw = max(2, s // 18)
            d.line([(s * 0.24, s * 0.30), (s * 0.76, s * 0.30)], fill=color, width=lw)
            d.line([(s * 0.24, s * 0.30), (s * 0.50, s * 0.74)], fill=color, width=lw)
            d.line([(s * 0.76, s * 0.30), (s * 0.50, s * 0.74)], fill=color, width=lw)
            for cx, cy in ((0.24, 0.30), (0.76, 0.30), (0.50, 0.74)):
                d.ellipse([s * (cx - 0.13), s * (cy - 0.13), s * (cx + 0.13), s * (cy + 0.13)], fill=PALETTE["PEACH"], outline=color, width=lw)
        return _fn

    out["sunshine"] = build(34, draw_sunshine)
    out["pc"] = build(16, draw_pc)
    out["pc_lg"] = build(32, draw_pc)
    out["android_lg"] = build(32, draw_android)
    out["pc_ink"] = build(14, draw_pc)
    out["qr_ink"] = build(14, draw_qr(PALETTE["INK"]))
    out["nodes_ink"] = build(14, draw_nodes(PALETTE["INK"]))
    out["bolt_white"] = build(15, draw_bolt(PALETTE["WHITE"]))
    out["bolt_clay"] = build(15, draw_bolt(PALETTE["CLAY"]))
    out["refresh_ink"] = build(14, draw_refresh(PALETTE["INK"]))
    out["play_green"] = build(13, draw_play(PALETTE["GREEN"]))
    out["stop_red"] = build(13, draw_stop(PALETTE["RED"]))
    out["copy_ink"] = build(14, draw_copy(PALETTE["INK"]))
    out["check_ink"] = build(14, draw_check(PALETTE["INK"]))
    out["diag_ink"] = build(15, draw_pulse(PALETTE["INK"]))
    out["globe_white"] = build(14, draw_globe(PALETTE["WHITE"]))
    out["globe_ink"] = build(14, draw_globe(PALETTE["INK"]))
    out["exit_red"] = build(14, draw_exit(PALETTE["RED"]))
    out["shield_white"] = build(14, draw_shield(PALETTE["WHITE"]))
    out["trash_ink"] = build(14, draw_trash(PALETTE["INK"]))
    return out


def _measure_text_px(widget: tk.Misc, font_spec: tuple, text: str, fallback_char_px: int = 10) -> int:
    """Measure pixel width safely even when tkinter.font was omitted by frozen PyInstaller builds."""
    if tkfont is not None:
        try:
            return int(tkfont.Font(font=font_spec).measure(text))
        except Exception:
            pass
    try:
        return int(widget.tk.call("font", "measure", font_spec, text))
    except Exception:
        return len(text) * fallback_char_px


class PillBadge(tk.Canvas):
    """Smooth rounded status capsule matching the Android companion pills."""

    def __init__(
        self,
        parent: tk.Widget,
        text: str = "",
        bg: str = PALETTE["OAT"],
        fg: str = PALETTE["INK"],
        border: str | None = None,
        height: int = 26,
        font: tuple = ("Microsoft YaHei UI", 8, "bold"),
        min_width: int = 72,
    ) -> None:
        super().__init__(parent, height=height, width=max(min_width, 96), bg=parent.cget("bg"), highlightthickness=0, bd=0)
        self._text = text
        self._bg = bg
        self._fg = fg
        self._border = border
        self._font = font
        self._height = height
        self._min_width = min_width
        self.bind("<Configure>", lambda _e: self._draw())
        self.set_badge(text, bg, fg, border)

    def set_badge(self, text: str, bg: str, fg: str, border: str | None = None) -> None:
        self._text = text
        self._bg = bg
        self._fg = fg
        self._border = border
        text_w = _measure_text_px(self, self._font, text, fallback_char_px=9)
        self.configure(width=max(self._min_width, text_w + 22))
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        w = max(int(self.winfo_width() or self["width"]), 40)
        h = max(int(self.winfo_height() or self._height), 20)
        outline = self._border or self._bg
        self.create_polygon(_rounded_pts(1, 1, w - 2, h - 2, h / 2), smooth=True, fill=self._bg, outline=outline, width=1.1)
        self.create_text(w / 2, h / 2, text=self._text, fill=self._fg, font=self._font)


class PillButton(tk.Canvas):
    """Tactile rounded capsule button matching APK UI buttons."""

    def __init__(
        self,
        parent: tk.Widget,
        text: str,
        command,
        *,
        bg: str = PALETTE["CARD"],
        hover_bg: str = PALETTE["CARD_HOVER"],
        fg: str = PALETTE["INK"],
        border: str | None = PALETTE["LINE"],
        icon: ImageTk.PhotoImage | None = None,
        height: int = 36,
        radius: int = 11,
        font: tuple = ("Microsoft YaHei UI", 9, "bold"),
        width: int | None = None,
        pad_x: int = 16,
    ) -> None:
        text_w = _measure_text_px(parent, font, text, fallback_char_px=10)
        auto_w = max(56, text_w + pad_x * 2 + (22 if icon is not None else 0))
        super().__init__(
            parent,
            height=height,
            width=width or auto_w,
            bg=parent.cget("bg"),
            highlightthickness=0,
            bd=0,
            cursor="hand2",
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
        self._pad_x = pad_x
        self._fixed_width = width
        self._hover = False
        self._enabled = True
        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonRelease-1>", self._on_release)

    def configure(self, cnf=None, **kw):  # type: ignore[override]
        # Keep tk.Button-compatible .configure(state=..., text=...) API for existing callers
        if "state" in kw:
            st = kw.pop("state")
            self.set_enabled(str(st).lower() != "disabled")
        if "text" in kw:
            self._text = kw.pop("text")
            if self._fixed_width is None:
                tw = _measure_text_px(self, self._font, self._text, fallback_char_px=10)
                super().configure(width=max(56, tw + self._pad_x * 2 + (22 if self._icon is not None else 0)))
        if kw or cnf:
            return super().configure(cnf, **kw)
        self._draw()
        return None

    def configure_style(self, *, text=None, bg=None, hover_bg=None, fg=None, border=..., icon=...) -> None:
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

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        super().configure(cursor="hand2" if self._enabled else "arrow")
        self._draw()

    def _on_enter(self, _e) -> None:
        if self._enabled:
            self._hover = True
            self._draw()

    def _on_leave(self, _e) -> None:
        if self._hover:
            self._hover = False
            self._draw()

    def _on_release(self, e) -> None:
        if not self._enabled or not self._cmd:
            return
        if 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height():
            self._cmd()

    def _draw(self) -> None:
        self.delete("all")
        w = max(int(self.winfo_width() or self["width"]), 24)
        h = max(int(self.winfo_height() or self["height"]), 22)
        fill = PALETTE["OAT"] if not self._enabled else (self._hover_bg if self._hover else self._bg)
        outline = PALETTE["LINE"] if not self._enabled else (self._border or fill)
        fg = PALETTE["MUTED"] if not self._enabled else self._fg
        self.create_polygon(_rounded_pts(1, 1, w - 2, h - 2, self._radius), smooth=True, fill=fill, outline=outline, width=1.15)
        if self._icon is not None and self._enabled:
            text_px = _measure_text_px(self, self._font, self._text, fallback_char_px=10)
            gap = 7 if self._text else 0
            icon_w = 16
            total = icon_w + gap + text_px
            ix = max(14.0, (w - total) / 2.0 + icon_w / 2.0)
            self.create_image(ix, h / 2, image=self._icon, anchor="center")
            if self._text:
                self.create_text(ix + icon_w / 2.0 + gap, h / 2, text=self._text, fill=fg, font=self._font, anchor="w")
        else:
            self.create_text(w / 2, h / 2, text=self._text, fill=fg, font=self._font, anchor="center")


# Shared Dual-Mode UI dimensions (single source of truth for Hub & Direct)
HEADER_HEIGHT = 68
HEADER_CTRL_H = 26
STATUS_PILL_H = 23
STATUS_PILL_MIN_W = 104
MODE_BTN_W = 92
MODE_BTN_H = 22
ADMIN_BADGE_W = 96
USER_BADGE_W = 88
ADMIN_ELEVATE_W = 124
SEG_TAB_H = 33
SEG_TAB_RADIUS = 9
BOTTOM_BAR_H = 52
BOTTOM_BTN_H = 34
BOTTOM_BTN_RADIUS = 9
BOTTOM_SLOT1_W = 148
BOTTOM_SLOT2_W = 122
BOTTOM_SLOT3_W = 100
BOTTOM_SLOT4_W = 114
BOTTOM_QUIT_W = 98
LOG_BTN_H = 28
LOG_BTN_W = 88
LOG_BTN_RADIUS = 8


class _SegmentedTabHost(tk.Frame):
    """Warm segmented capsule tab bar providing ttk.Notebook-compatible .select()/.index()."""

    def __init__(self, parent: tk.Widget, on_change=None) -> None:
        super().__init__(parent, bg=PALETTE["PAPER"])
        self._bar = tk.Frame(self, bg=PALETTE["OAT"], highlightbackground=PALETTE["LINE"], highlightthickness=1, padx=2, pady=4)
        self._bar.pack(fill="x", padx=14, pady=(0, 8))
        self._bar.rowconfigure(0, weight=1)
        self._slot = tk.Frame(self, bg=PALETTE["PAPER"])
        self._slot.pack(fill="both", expand=True)
        self._tabs: list[tk.Widget] = []
        self._btns: list[PillButton] = []
        self._current: int = 0
        self._on_change = on_change

    def add(self, child: tk.Widget, *, text: str) -> None:
        idx = len(self._tabs)
        self._tabs.append(child)
        self._bar.columnconfigure(idx, weight=1, uniform="seg_tab")
        btn = PillButton(
            self._bar,
            text,
            lambda i=idx: self.select(i),
            bg=PALETTE["CARD"] if idx == 0 else PALETTE["OAT"],
            hover_bg=PALETTE["CARD"] if idx == 0 else PALETTE["OAT_HOVER"],
            fg=PALETTE["INK"] if idx == 0 else PALETTE["MUTED"],
            border=PALETTE["LINE"] if idx == 0 else None,
            height=SEG_TAB_H,
            radius=SEG_TAB_RADIUS,
            width=1,
            font=("Microsoft YaHei UI", 9, "bold"),
        )
        btn.grid(row=0, column=idx, sticky="nsew", padx=2)
        self._btns.append(btn)
        if idx == 0:
            child.pack(fill="both", expand=True)

    def select(self, tab_or_index=None):
        if tab_or_index is None:
            return self._current
        idx = self._tabs.index(tab_or_index) if tab_or_index in self._tabs else int(tab_or_index)
        for i, tab in enumerate(self._tabs):
            if i == idx:
                tab.pack(fill="both", expand=True)
                self._btns[i].configure_style(
                    bg=PALETTE["CARD"],
                    hover_bg=PALETTE["CARD"],
                    fg=PALETTE["INK"],
                    border=PALETTE["LINE"],
                )
            else:
                tab.pack_forget()
                self._btns[i].configure_style(
                    bg=PALETTE["OAT"],
                    hover_bg=PALETTE["OAT_HOVER"],
                    fg=PALETTE["MUTED"],
                    border=None,
                )
        self._current = idx
        if self._on_change is not None:
            self._on_change(idx)
        return idx

    def index(self, item) -> int:
        if item == "current" or item is None:
            return self._current
        return self._tabs.index(item)


class ModeSwitchBar(tk.Frame):
    """Unified header capsule toggle for Hub <-> Direct in-place mode switching."""

    def __init__(self, parent: tk.Widget, current_mode: str, on_select) -> None:
        super().__init__(parent, bg=PALETTE["OAT"], highlightbackground=PALETTE["LINE"], highlightthickness=1, padx=3, pady=2)
        self._btns: dict[str, PillButton] = {}
        for idx, (key, label) in enumerate((("hub", "Hub 云网关"), ("direct", "Direct 直连"))):
            active = (key == current_mode)
            btn = PillButton(
                self,
                label,
                lambda k=key: on_select(k),
                bg=PALETTE["CARD"] if active else PALETTE["OAT"],
                hover_bg=PALETTE["CARD"] if active else PALETTE["OAT_HOVER"],
                fg=PALETTE["INK"] if active else PALETTE["MUTED"],
                border=PALETTE["LINE"] if active else None,
                height=MODE_BTN_H,
                radius=7,
                pad_x=6,
                width=MODE_BTN_W,
                font=("Microsoft YaHei UI", 8, "bold"),
            )
            btn.pack(side="left", padx=(0 if idx == 0 else 2, 0))
            self._btns[key] = btn

    def set_mode(self, mode: str) -> None:
        for key, btn in self._btns.items():
            active = (key == mode)
            btn.configure_style(
                bg=PALETTE["CARD"] if active else PALETTE["OAT"],
                hover_bg=PALETTE["CARD"] if active else PALETTE["OAT_HOVER"],
                fg=PALETTE["INK"] if active else PALETTE["MUTED"],
                border=PALETTE["LINE"] if active else None,
            )


def build_admin_controls(
    parent: tk.Widget,
    icons: dict[str, ImageTk.PhotoImage],
    on_elevate,
    *,
    admin_text: str = "● 管理员权限",
    user_text: str = "● 普通权限",
    elevate_text: str = "管理员模式重启",
) -> None:
    """Render top-hierarchy admin status / UAC elevate restart button on the far right."""
    if is_admin():
        PillBadge(
            parent,
            admin_text,
            PALETTE["SAGE"],
            PALETTE["GREEN"],
            height=HEADER_CTRL_H,
            min_width=ADMIN_BADGE_W,
            font=("Microsoft YaHei UI", 8, "bold"),
        ).pack(side="right")
    else:
        PillButton(
            parent,
            elevate_text,
            on_elevate,
            bg=PALETTE["CLAY"],
            hover_bg=PALETTE["CLAY_HOVER"],
            fg=PALETTE["WHITE"],
            border=None,
            icon=icons.get("shield_white"),
            height=HEADER_CTRL_H,
            radius=9,
            pad_x=8,
            width=ADMIN_ELEVATE_W,
            font=("Microsoft YaHei UI", 8, "bold"),
        ).pack(side="right")
        PillBadge(
            parent,
            user_text,
            PALETTE["PEACH"],
            PALETTE["RUST"],
            height=HEADER_CTRL_H,
            min_width=USER_BADGE_W,
            font=("Microsoft YaHei UI", 8, "bold"),
        ).pack(side="right", padx=(0, 6))


def compute_responsive_geometry(win: tk.Misc) -> tuple[str, int, int]:
    """Compute a landscape-first geometry fitting 360p (640x360) up to 4K cleanly."""
    sw = max(640, int(win.winfo_screenwidth() or 1280))
    sh = max(360, int(win.winfo_screenheight() or 720))
    if sh <= 500:
        w = min(sw - 12, 628)
        h = min(sh - 20, 344)
        min_w, min_h = min(500, w), min(310, h)
    else:
        w = min(max(960, int(sw * 0.62)), 1140)
        h = min(max(560, int(sh * 0.72)), 680)
        w = min(w, sw - 24)
        h = min(h, sh - 48)
        min_w, min_h = min(520, w), min(330, h)
    return f"{w}x{h}", min_w, min_h


def bind_responsive_grid(
    container: tk.Widget,
    spans: list[tk.Widget],
    pairs: list[tuple[tk.Widget, tk.Widget]],
    break_w: int = 660,
) -> None:
    """Arrange cards in 2 horizontal columns when wide, stacking cleanly to 1 column <= break_w."""
    state = {"cols": -1}

    def _relayout(width: int) -> None:
        if width <= 80:
            return
        cols = 2 if width >= break_w else 1
        if cols == state["cols"]:
            return
        state["cols"] = cols
        if cols == 2:
            container.columnconfigure(0, weight=1, uniform="col")
            container.columnconfigure(1, weight=1, uniform="col")
            r = 0
            for w in spans:
                w.grid(row=r, column=0, columnspan=2, sticky="nsew", padx=0, pady=(0, 8))
                r += 1
            for a, b in pairs:
                a.grid(row=r, column=0, columnspan=1, sticky="nsew", padx=(0, 5), pady=(0, 8))
                b.grid(row=r, column=1, columnspan=1, sticky="nsew", padx=(5, 0), pady=(0, 8))
                r += 1
        else:
            container.columnconfigure(0, weight=1, uniform="")
            container.columnconfigure(1, weight=0, uniform="")
            r = 0
            for w in spans:
                w.grid(row=r, column=0, columnspan=1, sticky="nsew", padx=0, pady=(0, 8))
                r += 1
            for a, b in pairs:
                a.grid(row=r, column=0, columnspan=1, sticky="nsew", padx=0, pady=(0, 8))
                r += 1
                b.grid(row=r, column=0, columnspan=1, sticky="nsew", padx=0, pady=(0, 8))
                r += 1

    container.bind("<Configure>", lambda e: _relayout(e.width))
    container.after_idle(lambda: _relayout(container.winfo_width() or 960))


class LumiNoxeClientApp(tk.Tk):
    def __init__(self, start_in_background: bool = False, initial_mode: str = "hub") -> None:
        super().__init__()
        self._busy = False
        self._adv_open = False
        self._quitting = False
        self._tray_notified = False
        self._cfg = load_config()
        self._lang = active_lang(self._cfg.language)
        self._vars: dict[str, tk.Variable] = {}
        self._lines: list[str] = []
        self._sun_mgr = ManagedSunshine()
        self._web_mgr = ManagedMoonlightWeb()
        self._tunnel: EmbeddedTunnelClient | None = None
        self._tray_icon: pystray.Icon | None = None
        self.switch_to_mode: str | None = None
        self._active_mode: str = "direct" if str(initial_mode).lower() == "direct" else "hub"
        self._hub_container = tk.Frame(self, bg=PALETTE["PAPER"])
        self._direct_container = tk.Frame(self, bg=PALETTE["PAPER"])
        self._direct_ctrl = None
        self._hub_built = False
        self._start_in_background = bool(start_in_background)
        self._hdr: tk.Frame | None = None
        self._nb: _SegmentedTabHost | None = None
        self._last_status: dict | None = None
        self._main_canvas: tk.Canvas | None = None

        geom, min_w, min_h = compute_responsive_geometry(self)
        self.geometry(geom)
        self.minsize(min_w, min_h)
        self.configure(bg=PALETTE["PAPER"])
        try:
            ico = resource_path("assets/app.ico")
            if ico.exists():
                self.iconbitmap(default=str(ico))
        except Exception:
            pass

        self._icons = _make_icons()
        self._configure_styles()

        if self._active_mode == "direct":
            self._ensure_direct_built()
            self._direct_container.pack(fill="both", expand=True)
            self.title(f"LumiNoxe Direct v{__version__}")
        else:
            self._build_all_ui(self._cfg, active_tab=0)
            self._hub_container.pack(fill="both", expand=True)
            self._log_startup()

        self.protocol("WM_DELETE_WINDOW", self._on_close_to_tray)
        self._start_tray()

        if start_in_background:
            self.withdraw()

        if self._active_mode == "hub":
            self.after(500, self._startup_housekeeping)
            self.after(400, self._schedule_poll)
        else:
            self.after(300, lambda: threading.Thread(
                target=lambda: kill_other_client_instances(lambda _m: None, cfg=self._cfg),
                daemon=True,
            ).start())
        self.after(6 * 3600 * 1000, self._periodic_cache_cleanup)

    def _ensure_direct_built(self) -> None:
        if self._direct_ctrl is not None:
            return
        from .direct.desktop import Desktop

        self._direct_ctrl = Desktop(
            master=self,
            container=self._direct_container,
            on_switch_hub=self._switch_to_hub_mode,
            on_quit_app=self._quit_app,
            on_elevate=self._on_elevate,
            shared_icons=self._icons,
            start_in_background=self._start_in_background,
        )

    def _t(self, key: str, **kwargs) -> str:
        return tr(self._lang, key, **kwargs)

    def _configure_styles(self) -> None:
        s = ttk.Style(self)
        try:
            s.theme_use("vista")
        except Exception:
            pass
        self.option_add("*Font", ("Microsoft YaHei UI", 9))
        s.configure("TFrame", background=PALETTE["PAPER"])
        s.configure("Inner.TFrame", background=PALETTE["CARD"])
        s.configure("Card.TLabel", background=PALETTE["CARD"], foreground=PALETTE["INK"])
        s.configure("Hint.TLabel", background=PALETTE["CARD"], foreground=PALETTE["MUTED"], font=("Microsoft YaHei UI", 8))
        s.configure("Card.TCheckbutton", background=PALETTE["CARD"], foreground=PALETTE["INK"])
        s.map("Card.TCheckbutton", foreground=[("disabled", PALETTE["MUTED"])])
        s.configure("Log.TRadiobutton", background=PALETTE["PAPER"], foreground=PALETTE["INK"], font=("Microsoft YaHei UI", 9, "bold"))

    def _build_all_ui(self, cfg: ClientConfig, active_tab: int = 0) -> None:
        self._hub_built = True
        self.title(f"{self._t('app_name')} v{__version__}")
        if self._hdr is not None:
            self._hdr.destroy()
        if self._nb is not None:
            self._nb.destroy()
        self._vars = {}

        self._build_header()
        self._build_tabs()
        self._load_to_ui(cfg)
        if self._adv_open:
            self._adv_btn.configure(text=self._t("adv_open"))
            self._adv_card.pack(fill="x", padx=14, pady=(2, 12))
        self._refresh_assigned_banner()
        self._switch_log()
        if self._last_status:
            self._apply_status(self._last_status)
        if self._nb is not None:
            try:
                self._nb.select(active_tab)
            except Exception:
                pass

    def _open_lang_menu(self) -> None:
        menu = tk.Menu(
            self,
            tearoff=0,
            bg=PALETTE["CARD"],
            fg=PALETTE["INK"],
            activebackground=PALETTE["PEACH"],
            activeforeground=PALETTE["RUST"],
        )
        for code in SUPPORTED_LANGS:
            short_txt, full_name = LANG_META[code]
            prefix = "✓ " if code == self._lang else "   "
            menu.add_command(
                label=f"{prefix}[{short_txt}]  {full_name}",
                command=lambda c=code: self._switch_language(c),
            )
        x = self._lang_btn.winfo_rootx()
        y = self._lang_btn.winfo_rooty() + self._lang_btn.winfo_height() + 4
        menu.tk_popup(x, y)

    def _switch_to_direct_mode(self) -> None:
        if self._quitting or self._active_mode == "direct":
            return
        cur_cfg = self._read_from_ui() if self._hub_built and self._vars else load_config()
        cur_cfg.client_mode = "direct"
        self._cfg = cur_cfg
        save_config(cur_cfg)
        try:
            if self._tunnel:
                self._tunnel.stop()
                self._tunnel = None
        except Exception:
            pass
        try:
            if not is_system_daemon_alive(cur_cfg):
                self._web_mgr.stop(cur_cfg, lambda _m: None)
        except Exception:
            pass
        self._active_mode = "direct"
        self._hub_container.pack_forget()
        self._ensure_direct_built()
        if self._direct_ctrl is not None and hasattr(self._direct_ctrl, "resume_in_shell"):
            self._direct_ctrl.resume_in_shell()
        self._direct_container.pack(fill="both", expand=True)
        self.title(f"LumiNoxe Direct v{__version__}")
        self._refresh_tray_menu()

    def _switch_to_hub_mode(self) -> None:
        if self._quitting or self._active_mode == "hub":
            return
        cfg = load_config()
        cfg.client_mode = "hub"
        self._cfg = cfg
        save_config(cfg)
        if self._direct_ctrl is not None:
            try:
                self._direct_ctrl.suspend_for_switch(stop_sunshine=False)
            except Exception:
                pass
        self._direct_container.pack_forget()
        self._active_mode = "hub"
        if not self._hub_built:
            self._build_all_ui(cfg, active_tab=0)
            self._log_startup()
            self.after(300, self._startup_housekeeping)
        elif "register_autostart" in self._vars:
            self._vars["register_autostart"].set(bool(cfg.register_autostart or is_hkcu_autostart_enabled()))
        self._hub_container.pack(fill="both", expand=True)
        self.title(f"{self._t('app_name')} v{__version__}")
        self._refresh_tray_menu()
        self.after(150, self._schedule_poll)

    def _switch_language(self, code: str) -> None:
        if code == self._lang:
            return
        cur_cfg = self._read_from_ui()
        cur_cfg.language = code
        self._cfg.language = code
        save_config(cur_cfg)
        self._lang = code

        active_tab = 0
        if self._nb is not None:
            try:
                active_tab = self._nb.index(self._nb.select())
            except Exception:
                active_tab = 0
        self._build_all_ui(cur_cfg, active_tab=active_tab)
        self._refresh_tray_menu()

    # -------------------- System Tray --------------------
    def _build_tray_menu(self) -> pystray.Menu:
        title_mode = "LumiNoxe Direct" if self._active_mode == "direct" else self._t("app_name")
        if self._tray_icon is not None:
            self._tray_icon.title = title_mode
        if self._active_mode == "direct":
            return pystray.Menu(
                pystray.MenuItem(self._t("tray_show"), lambda icon, item: self.after(0, self._show_window), default=True),
                pystray.MenuItem("切换至 Hub 云网关模式", lambda icon, item: self.after(0, self._switch_to_hub_mode)),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem(self._t("tray_quit"), lambda icon, item: self.after(0, self._quit_app)),
            )
        return pystray.Menu(
            pystray.MenuItem(self._t("tray_show"), lambda icon, item: self.after(0, self._show_window), default=True),
            pystray.MenuItem(self._t("tray_portal"), lambda icon, item: self.after(0, self._open_portal)),
            pystray.MenuItem(self._t("tray_restart_tun"), lambda icon, item: self.after(0, self._restart_tunnel_btn)),
            pystray.MenuItem(self._t("tray_clean_restart"), lambda icon, item: self.after(0, self._on_clean_and_restart_all)),
            pystray.MenuItem("切换至 Direct 直连模式", lambda icon, item: self.after(0, self._switch_to_direct_mode)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(self._t("tray_quit"), lambda icon, item: self.after(0, self._quit_app)),
        )

    def _start_tray(self) -> None:
        try:
            ico_path = resource_path("assets/app.ico")
            img = Image.open(ico_path) if ico_path.exists() else Image.new("RGB", (64, 64), PALETTE["CLAY"])
            self._tray_icon = pystray.Icon("LumiNoxeClient", img, self._t("app_name"), self._build_tray_menu())
            threading.Thread(target=self._tray_icon.run, name="lp-tray", daemon=True).start()
        except Exception as exc:
            self._log(f"[提示] 系统托盘初始化失败: {exc}")

    def _refresh_tray_menu(self) -> None:
        if self._tray_icon is not None:
            try:
                self._tray_icon.title = self._t("app_name")
                self._tray_icon.menu = self._build_tray_menu()
                self._tray_icon.update_menu()
            except Exception:
                pass

    def _show_window(self) -> None:
        self.deiconify()
        self.lift()
        self.focus_force()

    def _on_close_to_tray(self) -> None:
        if self._tray_icon is not None:
            self.withdraw()
            if not self._tray_notified:
                self._tray_notified = True
                try:
                    self._tray_icon.notify(self._t("tray_notify"), self._t("app_name"))
                except Exception:
                    pass
        else:
            self._quit_app()

    def _quit_app(self) -> None:
        if self._quitting:
            return
        if self._active_mode == "direct" and self._direct_ctrl is not None:
            self._quitting = True
            try:
                self._direct_ctrl.suspend_for_switch(stop_sunshine=True)
            except Exception:
                pass
            try:
                if self._tray_icon:
                    self._tray_icon.stop()
            except Exception:
                pass
            self.destroy()
            return
        cfg = self._read_from_ui() if (self._hub_built and self._vars) else self._cfg
        if is_system_daemon_alive(cfg):
            ans = messagebox.askyesnocancel(self._t("dlg_quit_sys_t"), self._t("dlg_quit_sys_m"))
            if ans is None:
                return
            if ans is False:
                if is_admin():
                    stop_system_boot_service_runtime(cfg, lambda _m: None)
                else:
                    run_elevated_action("--stop-system-service", timeout=30)
            self._quitting = True
            try:
                if self._tunnel:
                    self._tunnel.stop()
            except Exception:
                pass
            try:
                if self._direct_ctrl is not None:
                    self._direct_ctrl.suspend_for_switch(stop_sunshine=True)
            except Exception:
                pass
            try:
                if self._tray_icon:
                    self._tray_icon.stop()
            except Exception:
                pass
            self.destroy()
            return

        self._quitting = True
        try:
            if self._tunnel:
                self._tunnel.stop()
        except Exception:
            pass
        try:
            if self._direct_ctrl is not None:
                self._direct_ctrl.suspend_for_switch(stop_sunshine=True)
        except Exception:
            pass
        try:
            self._web_mgr.stop(cfg, lambda _m: None)
        except Exception:
            pass
        try:
            self._sun_mgr.stop(cfg, lambda _m: None)
        except Exception:
            pass
        try:
            if self._tray_icon:
                self._tray_icon.stop()
        except Exception:
            pass
        self.destroy()

    # -------------------- Header (Warm Paper + Sunshine Sun + Pill Badges) --------------------
    def _build_header(self) -> None:
        hdr = tk.Frame(self._hub_container, bg=PALETTE["PAPER"], height=HEADER_HEIGHT)
        hdr.pack(fill="x", side="top", padx=12, pady=(6, 2))
        hdr.pack_propagate(False)
        self._hdr = hdr

        left = tk.Frame(hdr, bg=PALETTE["PAPER"])
        left.pack(side="left", pady=2)
        tk.Label(left, image=self._icons["sunshine"], bg=PALETTE["PAPER"]).pack(side="left", padx=(0, 8))
        title_col = tk.Frame(left, bg=PALETTE["PAPER"])
        title_col.pack(side="left")
        tk.Label(
            title_col,
            text=self._t("app_name"),
            bg=PALETTE["PAPER"],
            fg=PALETTE["INK"],
            font=("Georgia", 14, "bold"),
        ).pack(anchor="w")
        tk.Label(
            title_col,
            text=self._t("header_sub"),
            bg=PALETTE["PAPER"],
            fg=PALETTE["MUTED"],
            font=("Microsoft YaHei UI", 8),
        ).pack(anchor="w")

        right = tk.Frame(hdr, bg=PALETTE["PAPER"])
        right.pack(side="right", pady=2)

        top_row = tk.Frame(right, bg=PALETTE["PAPER"])
        top_row.pack(anchor="e")

        build_admin_controls(
            top_row,
            self._icons,
            self._on_elevate,
            admin_text=self._t("perm_admin"),
            user_text=self._t("perm_user"),
            elevate_text=self._t("btn_elevate"),
        )
        tk.Frame(top_row, width=1, bg=PALETTE["LINE"]).pack(side="right", fill="y", padx=7, pady=3)

        self._mode_switch = ModeSwitchBar(
            top_row,
            current_mode="hub",
            on_select=lambda m: self._switch_to_direct_mode() if m == "direct" else None,
        )
        self._mode_switch.pack(side="right")

        short_lang, _ = LANG_META.get(self._lang, ("EN", "English"))
        self._lang_btn = PillButton(
            top_row,
            short_lang,
            self._open_lang_menu,
            bg=PALETTE["OAT"],
            hover_bg=PALETTE["OAT_HOVER"],
            fg=PALETTE["INK"],
            border=PALETTE["LINE"],
            height=HEADER_CTRL_H,
            radius=9,
            width=46,
            font=("Microsoft YaHei UI", 8, "bold"),
        )
        self._lang_btn.pack(side="right", padx=(0, 6))

        self._busy_lbl = tk.Label(top_row, text="", bg=PALETTE["PAPER"], fg=PALETTE["RUST"], font=("Microsoft YaHei UI", 8, "bold"))
        self._busy_lbl.pack(side="right", padx=(0, 8))

        pills = tk.Frame(right, bg=PALETTE["PAPER"])
        pills.pack(anchor="e", pady=(6, 0))
        self._p_sun = self._pill(pills, f"{self._t('pill_sun')}: ...")
        self._p_web = self._pill(pills, f"{self._t('pill_web')}: ...")
        self._p_tun = self._pill(pills, f"{self._t('pill_tun')}: {self._t('st_not_started')}")

    def _pill(self, parent: tk.Widget, text: str) -> PillBadge:
        b = PillBadge(
            parent,
            text,
            PALETTE["OAT"],
            PALETTE["MUTED"],
            PALETTE["LINE"],
            height=STATUS_PILL_H,
            min_width=STATUS_PILL_MIN_W,
        )
        b.pack(side="left", padx=(6, 0))
        return b

    # -------------------- Segmented Tabs --------------------
    def _build_tabs(self) -> None:
        self._nb = _SegmentedTabHost(self._hub_container)
        self._nb.pack(fill="both", expand=True)

        self._t_main = tk.Frame(self._nb._slot, bg=PALETTE["PAPER"])
        self._t_svc = tk.Frame(self._nb._slot, bg=PALETTE["PAPER"])
        self._t_log = tk.Frame(self._nb._slot, bg=PALETTE["PAPER"])
        self._nb.add(self._t_main, text=self._t("tab_setup"))
        self._nb.add(self._t_svc, text=self._t("tab_svc"))
        self._nb.add(self._t_log, text=self._t("tab_log"))

        self._build_main_tab()
        self._build_service_tab()
        self._build_log_tab()

    # -------------------- Tab 1: Minimal Setup (Responsive Horizontal 2-Col Grid) --------------------
    def _build_main_tab(self) -> None:
        bar_outer = tk.Frame(self._t_main, bg=PALETTE["LINE"], height=BOTTOM_BAR_H)
        bar_outer.pack(fill="x", side="bottom")
        bar_outer.pack_propagate(False)
        bar = tk.Frame(bar_outer, bg=PALETTE["OAT"], height=BOTTOM_BAR_H - 1)
        bar.pack(fill="both", expand=True, pady=(1, 0))
        bar.pack_propagate(False)

        self._btn_go = PillButton(
            bar,
            self._t("btn_go"),
            lambda: self._start_deploy(extract=True),
            bg=PALETTE["CLAY"],
            hover_bg=PALETTE["CLAY_HOVER"],
            fg=PALETTE["WHITE"],
            border=None,
            icon=self._icons["bolt_white"],
            height=BOTTOM_BTN_H,
            radius=BOTTOM_BTN_RADIUS,
            width=BOTTOM_SLOT1_W,
            font=("Microsoft YaHei UI", 9, "bold"),
        )
        self._btn_go.pack(side="left", padx=(12, 5), pady=8)

        self._btn_upd = PillButton(
            bar,
            self._t("btn_upd"),
            lambda: self._start_deploy(extract=False),
            bg=PALETTE["CARD"],
            hover_bg=PALETTE["CARD_HOVER"],
            fg=PALETTE["INK"],
            border=PALETTE["LINE"],
            icon=self._icons["refresh_ink"],
            height=BOTTOM_BTN_H,
            radius=BOTTOM_BTN_RADIUS,
            width=BOTTOM_SLOT2_W,
            font=("Microsoft YaHei UI", 8, "bold"),
        )
        self._btn_upd.pack(side="left", padx=3, pady=8)

        PillButton(
            bar,
            self._t("btn_save"),
            self._on_save,
            bg=PALETTE["CARD"],
            hover_bg=PALETTE["CARD_HOVER"],
            fg=PALETTE["INK"],
            border=PALETTE["LINE"],
            icon=self._icons["check_ink"],
            height=BOTTOM_BTN_H,
            radius=BOTTOM_BTN_RADIUS,
            width=BOTTOM_SLOT3_W,
            font=("Microsoft YaHei UI", 8, "bold"),
        ).pack(side="left", padx=3, pady=8)

        PillButton(
            bar,
            self._t("btn_diag"),
            self._open_net_diag_dialog,
            bg=PALETTE["CARD"],
            hover_bg=PALETTE["CARD_HOVER"],
            fg=PALETTE["INK"],
            border=PALETTE["LINE"],
            icon=self._icons["diag_ink"],
            height=BOTTOM_BTN_H,
            radius=BOTTOM_BTN_RADIUS,
            width=BOTTOM_SLOT4_W,
            font=("Microsoft YaHei UI", 8, "bold"),
        ).pack(side="left", padx=3, pady=8)

        PillButton(
            bar,
            self._t("btn_quit"),
            self._quit_app,
            bg=PALETTE["RED_BG"],
            hover_bg=PALETTE["RED_HOVER"],
            fg=PALETTE["RED"],
            border=PALETTE["RED_BORDER"],
            icon=self._icons["exit_red"],
            height=BOTTOM_BTN_H,
            radius=BOTTOM_BTN_RADIUS,
            width=BOTTOM_QUIT_W,
            font=("Microsoft YaHei UI", 8, "bold"),
        ).pack(side="right", padx=(4, 12), pady=8)

        canvas = tk.Canvas(self._t_main, bg=PALETTE["PAPER"], highlightthickness=0)
        self._main_canvas = canvas
        vsb = ttk.Scrollbar(self._t_main, orient="vertical", command=canvas.yview)
        body = tk.Frame(canvas, bg=PALETTE["PAPER"])
        body.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        wid = canvas.create_window((0, 0), window=body, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(wid, width=e.width))
        canvas.configure(yscrollcommand=vsb.set)

        def _on_wheel(e) -> None:
            try:
                if canvas.winfo_exists():
                    canvas.yview_scroll(int(-1 * (e.delta / 120)), "units")
            except tk.TclError:
                pass

        canvas.bind("<MouseWheel>", _on_wheel)
        body.bind("<MouseWheel>", _on_wheel)
        canvas.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        grid_area = tk.Frame(body, bg=PALETTE["PAPER"])
        grid_area.pack(fill="x", padx=12, pady=(4, 0))

        c1 = self._card(grid_area, self._t("card_server"), pack_now=False)
        self._field(c1, 0, self._t("lbl_server_url"), "server_url", self._t("hint_server_url"), width=12, wrap=260)
        self._field(c1, 1, self._t("lbl_token"), "join_token", self._t("hint_token"), is_pw=True, width=12, wrap=260)
        self._field(c1, 2, self._t("lbl_disp"), "display_name", self._t("hint_disp"), width=12, wrap=260)

        sun_stream, sun_web = get_sunshine_ports(self._cfg)
        c2 = self._card(grid_area, self._t("card_creds"), pack_now=False)
        self._field(c2, 0, self._t("lbl_sun_user"), "sunshine_user", "", width=14, wrap=260)
        self._field(c2, 1, self._t("lbl_sun_pass"), "sunshine_pass", self._t("hint_sun", sun_web=sun_web), is_pw=True, width=14, wrap=260)
        self._build_pw_strength_row(c2, row=5)

        c3 = self._card(grid_area, self._t("card_boot"), pack_now=False)
        boot_box = tk.Frame(c3, bg=PALETTE["CARD"])
        boot_box.grid(row=1, column=0, columnspan=2, sticky="ew", padx=10, pady=(2, 6))
        boot_box.columnconfigure(0, weight=1)

        r_auto = tk.Frame(boot_box, bg=PALETTE["CARD"])
        r_auto.grid(row=0, column=0, sticky="ew", pady=(0, 3))
        v_auto = tk.BooleanVar()
        self._vars["register_autostart"] = v_auto
        ttk.Checkbutton(
            r_auto,
            text=self._t("chk_autostart"),
            variable=v_auto,
            command=self._on_toggle_autostart,
            style="Card.TCheckbutton",
        ).pack(side="left", anchor="w")

        r_sys = tk.Frame(boot_box, bg=PALETTE["CARD"])
        r_sys.grid(row=1, column=0, sticky="ew", pady=(0, 2))
        v_sys = tk.BooleanVar()
        self._vars["system_boot_service"] = v_sys
        self._chk_sys_btn = ttk.Checkbutton(
            r_sys,
            text=self._t("chk_sys_boot"),
            variable=v_sys,
            command=self._on_toggle_system_boot,
            style="Card.TCheckbutton",
            state=("normal" if is_admin() else "disabled"),
        )
        self._chk_sys_btn.pack(side="left", anchor="w")
        self._sys_badge = PillBadge(
            r_sys,
            self._t("sys_badge_off"),
            PALETTE["OAT"],
            PALETTE["MUTED"],
            PALETTE["LINE"],
            height=22,
            min_width=78,
        )
        self._sys_badge.pack(side="right", padx=(6, 0))

        ttk.Label(
            boot_box,
            text=self._t("hint_sys_boot"),
            style="Hint.TLabel",
            wraplength=360,
            justify="left",
        ).grid(row=2, column=0, sticky="w", padx=(20, 0), pady=(0, 2))

        self._banner_frame = tk.Frame(
            grid_area,
            bg=PALETTE["PEACH"],
            highlightbackground="#E6CFC2",
            highlightthickness=1,
        )
        self._banner_lbl = tk.Label(
            self._banner_frame,
            text="",
            bg=PALETTE["PEACH"],
            fg=PALETTE["INK"],
            justify="left",
            anchor="w",
            wraplength=280,
            padx=10,
            pady=6,
            font=("Microsoft YaHei UI", 8),
        )
        self._banner_lbl.pack(side="left", fill="both", expand=True)
        banner_btns = tk.Frame(self._banner_frame, bg=PALETTE["PEACH"])
        banner_btns.pack(side="right", padx=8, pady=6)
        self._btn_open_remote = PillButton(
            banner_btns,
            self._t("btn_open_portal"),
            self._open_portal,
            bg=PALETTE["CLAY"],
            hover_bg=PALETTE["CLAY_HOVER"],
            fg=PALETTE["WHITE"],
            border=None,
            icon=self._icons["globe_white"],
            height=28,
            radius=9,
            pad_x=10,
            font=("Microsoft YaHei UI", 8, "bold"),
        )
        self._btn_open_remote.pack(fill="x", pady=(0, 4))
        PillButton(
            banner_btns,
            self._t("btn_copy_sun"),
            self._copy_sunshine_url,
            bg=PALETTE["CARD"],
            hover_bg=PALETTE["CARD_HOVER"],
            fg=PALETTE["INK"],
            border=PALETTE["LINE"],
            icon=self._icons["copy_ink"],
            height=28,
            radius=9,
            pad_x=10,
            font=("Microsoft YaHei UI", 8, "bold"),
        ).pack(fill="x")

        bind_responsive_grid(grid_area, [], [(c1, c2), (c3, self._banner_frame)], break_w=640)

        adv_hdr = tk.Frame(body, bg=PALETTE["PAPER"])
        adv_hdr.pack(fill="x", padx=12, pady=(2, 4))
        self._adv_btn = PillButton(
            adv_hdr,
            self._t("adv_closed"),
            self._toggle_advanced,
            bg=PALETTE["OAT"],
            hover_bg=PALETTE["OAT_HOVER"],
            fg=PALETTE["INK"],
            border=PALETTE["LINE"],
            height=30,
            radius=9,
            pad_x=14,
            font=("Microsoft YaHei UI", 8, "bold"),
        )
        self._adv_btn.pack(side="left")

        self._adv_card = self._card(body, self._t("adv_card"), pack_now=False)
        self._adv_card.columnconfigure(1, weight=1)

        r_dir = tk.Frame(self._adv_card, bg=PALETTE["CARD"])
        r_dir.grid(row=1, column=0, columnspan=3, sticky="ew", padx=12, pady=(4, 4))
        ttk.Label(r_dir, text=self._t("lbl_install_dir"), style="Card.TLabel", width=16, anchor="e").pack(side="left", padx=(0, 6))
        v_dir = tk.StringVar()
        self._vars["install_dir"] = v_dir
        self._warm_entry(r_dir, textvariable=v_dir).pack(side="left", fill="x", expand=True, padx=(0, 6), ipady=3)
        PillButton(
            r_dir,
            self._t("btn_browse"),
            self._browse_dir,
            bg=PALETTE["OAT"],
            hover_bg=PALETTE["OAT_HOVER"],
            fg=PALETTE["INK"],
            border=PALETTE["LINE"],
            height=28,
            radius=8,
            pad_x=10,
            font=("Microsoft YaHei UI", 8, "bold"),
        ).pack(side="left")

        r_port = tk.Frame(self._adv_card, bg=PALETTE["CARD"])
        r_port.grid(row=2, column=0, columnspan=3, sticky="ew", padx=12, pady=4)
        ttk.Label(r_port, text=self._t("lbl_web_port"), style="Card.TLabel", width=16, anchor="e").pack(side="left", padx=(0, 6))
        v_port = tk.StringVar()
        self._vars["web_port"] = v_port
        self._warm_entry(r_port, textvariable=v_port, width=12).pack(side="left", ipady=3)
        ttk.Label(r_port, text=self._t("hint_web_port"), style="Hint.TLabel").pack(side="left", padx=8)

        chks = tk.Frame(self._adv_card, bg=PALETTE["CARD"])
        chks.grid(row=3, column=0, columnspan=3, sticky="w", padx=14, pady=(4, 10))
        self._chk(chks, self._t("chk_noproxy"), "disable_system_proxy").pack(anchor="w", pady=2)
        self._chk(chks, self._t("chk_autopair"), "auto_pair").pack(anchor="w", pady=2)
        self._chk(chks, self._t("chk_suncreds"), "update_sunshine_creds").pack(anchor="w", pady=2)
        self._chk(chks, self._t("chk_resetmw"), "reset_mw_data").pack(anchor="w", pady=2)
        self._chk(chks, self._t("chk_tls"), "insecure_tls").pack(anchor="w", pady=2)

    def _warm_entry(self, parent: tk.Widget, **kw) -> tk.Entry:
        return tk.Entry(
            parent,
            bg=PALETTE["PAPER"],
            fg=PALETTE["INK"],
            insertbackground=PALETTE["INK"],
            relief="flat",
            highlightbackground=PALETTE["LINE"],
            highlightcolor=PALETTE["CLAY"],
            highlightthickness=1,
            font=("Microsoft YaHei UI", 9),
            **kw,
        )

    def _card(self, parent: tk.Widget, title: str, *, pack_now: bool = True) -> tk.Frame:
        card = tk.Frame(
            parent,
            bg=PALETTE["CARD"],
            highlightbackground=PALETTE["LINE"],
            highlightthickness=1,
            padx=4,
            pady=6,
        )
        if pack_now:
            card.pack(fill="x", padx=14, pady=(6, 4))
        card.columnconfigure(1, weight=1)
        hdr = tk.Frame(card, bg=PALETTE["CARD"])
        hdr.grid(row=0, column=0, columnspan=3, sticky="ew", padx=10, pady=(4, 4))
        tk.Label(
            hdr,
            text=title,
            bg=PALETTE["CARD"],
            fg=PALETTE["INK"],
            font=("Microsoft YaHei UI", 10, "bold"),
        ).pack(side="left")
        return card

    def _field(self, parent: tk.Frame, row: int, label: str, key: str, hint: str, is_pw: bool = False, *, width: int = 21, wrap: int = 520) -> None:
        r = row * 2 + 1
        ttk.Label(parent, text=f"{label}:", style="Card.TLabel", width=width, anchor="e").grid(row=r, column=0, sticky="e", padx=(8, 6), pady=(4, 0))
        v = tk.StringVar()
        self._vars[key] = v
        box = tk.Frame(parent, bg=PALETTE["CARD"])
        box.grid(row=r, column=1, sticky="ew", padx=(0, 10), pady=(4, 0))
        e = self._warm_entry(box, textvariable=v, show="●" if is_pw else "")
        e.pack(side="left", fill="x", expand=True, ipady=3)
        if is_pw:
            sh = tk.BooleanVar(value=False)
            PillButton(
                box,
                self._t("btn_show"),
                lambda ent=e, fl=sh: (fl.set(not fl.get()), ent.configure(show="" if fl.get() else "●")),
                bg=PALETTE["OAT"],
                hover_bg=PALETTE["OAT_HOVER"],
                fg=PALETTE["INK"],
                border=PALETTE["LINE"],
                height=24,
                radius=7,
                width=40,
                font=("Microsoft YaHei UI", 8, "bold"),
            ).pack(side="left", padx=(4, 0))
        if hint:
            ttk.Label(parent, text=hint, style="Hint.TLabel", wraplength=wrap, justify="left").grid(row=r + 1, column=1, sticky="w", padx=(0, 10), pady=(1, 2))

    def _field_pair(self, parent: tk.Frame, row: int, lbl1: str, k1: str, lbl2: str, k2: str, hint: str) -> None:
        r = row * 2 + 1
        wrap = tk.Frame(parent, bg=PALETTE["CARD"])
        wrap.grid(row=r, column=0, columnspan=2, sticky="ew", padx=10, pady=(6, 0))
        wrap.columnconfigure(1, weight=1)
        wrap.columnconfigure(3, weight=1)

        ttk.Label(wrap, text=f"{lbl1}:", style="Card.TLabel", width=18, anchor="e").grid(row=0, column=0, sticky="e", padx=(0, 6))
        v1 = tk.StringVar()
        self._vars[k1] = v1
        self._warm_entry(wrap, textvariable=v1).grid(row=0, column=1, sticky="ew", padx=(0, 12), ipady=4)

        ttk.Label(wrap, text=f"{lbl2}:", style="Card.TLabel", width=16, anchor="e").grid(row=0, column=2, sticky="e", padx=(0, 6))
        v2 = tk.StringVar()
        self._vars[k2] = v2
        pw_box = tk.Frame(wrap, bg=PALETTE["CARD"])
        pw_box.grid(row=0, column=3, sticky="ew")
        e2 = self._warm_entry(pw_box, textvariable=v2, show="●")
        e2.pack(side="left", fill="x", expand=True, ipady=4)
        sh = tk.BooleanVar(value=False)
        PillButton(
            pw_box,
            self._t("btn_show"),
            lambda ent=e2, fl=sh: (fl.set(not fl.get()), ent.configure(show="" if fl.get() else "●")),
            bg=PALETTE["OAT"],
            hover_bg=PALETTE["OAT_HOVER"],
            fg=PALETTE["INK"],
            border=PALETTE["LINE"],
            height=26,
            radius=7,
            width=42,
            font=("Microsoft YaHei UI", 8, "bold"),
        ).pack(side="left", padx=(6, 0))

        ttk.Label(parent, text=hint, style="Hint.TLabel", wraplength=640, justify="left").grid(row=r + 1, column=0, columnspan=2, sticky="w", padx=12, pady=(2, 4))

    def _build_pw_strength_row(self, parent: tk.Frame, row: int) -> None:
        box = tk.Frame(parent, bg=PALETTE["PAPER"], highlightbackground=PALETTE["LINE"], highlightthickness=1, padx=10, pady=6)
        box.grid(row=row, column=0, columnspan=2, sticky="ew", padx=12, pady=(4, 6))

        top = tk.Frame(box, bg=PALETTE["PAPER"])
        top.pack(fill="x")
        tk.Label(top, text=self._t("pw_str_label"), bg=PALETTE["PAPER"], fg=PALETTE["MUTED"], font=("Microsoft YaHei UI", 8)).pack(side="left")
        self._pw_lvl_lbl = tk.Label(top, text=self._t("pw_str_empty"), bg=PALETTE["PAPER"], fg=PALETTE["MUTED"], font=("Microsoft YaHei UI", 8, "bold"))
        self._pw_lvl_lbl.pack(side="left")

        bars_wrap = tk.Frame(top, bg=PALETTE["PAPER"])
        bars_wrap.pack(side="right")
        self._pw_bars: list[tk.Frame] = []
        for _ in range(4):
            seg = tk.Frame(bars_wrap, bg=PALETTE["LINE"], width=34, height=6)
            seg.pack(side="left", padx=2)
            seg.pack_propagate(False)
            self._pw_bars.append(seg)

        rules = tk.Frame(box, bg=PALETTE["PAPER"])
        rules.pack(fill="x", pady=(4, 0))
        self._pw_r_len = tk.Label(rules, text="", bg=PALETTE["PAPER"], fg=PALETTE["MUTED"], font=("Microsoft YaHei UI", 8))
        self._pw_r_len.pack(side="left", padx=(0, 12))
        self._pw_r_up = tk.Label(rules, text="", bg=PALETTE["PAPER"], fg=PALETTE["MUTED"], font=("Microsoft YaHei UI", 8))
        self._pw_r_up.pack(side="left", padx=(0, 12))
        self._pw_r_lo = tk.Label(rules, text="", bg=PALETTE["PAPER"], fg=PALETTE["MUTED"], font=("Microsoft YaHei UI", 8))
        self._pw_r_lo.pack(side="left")

        warn_box = tk.Frame(parent, bg=PALETTE["PEACH"], highlightbackground="#E6C5B5", highlightthickness=1, padx=10, pady=6)
        warn_box.grid(row=row + 1, column=0, columnspan=2, sticky="ew", padx=12, pady=(0, 8))
        tk.Label(
            warn_box,
            text=self._t("pw_sync_warn"),
            bg=PALETTE["PEACH"],
            fg=PALETTE["RUST"],
            justify="left",
            anchor="w",
            wraplength=360,
            font=("Microsoft YaHei UI", 8, "bold"),
        ).pack(fill="x")

        pw_var = self._vars.get("sunshine_pass")
        if pw_var is not None:
            pw_var.trace_add("write", lambda *_a: self._update_pw_strength_ui())
        self._update_pw_strength_ui()

    def _update_pw_strength_ui(self) -> None:
        if not hasattr(self, "_pw_lvl_lbl") or not self._pw_lvl_lbl.winfo_exists():
            return
        pw_var = self._vars.get("sunshine_pass")
        pw = pw_var.get() if pw_var is not None else ""
        _ok, score, lvl_key, has_len, has_up, has_lo = evaluate_password_strength(pw)
        colors = {0: PALETTE["MUTED"], 1: PALETTE["RED"], 2: PALETTE["CLAY"], 3: PALETTE["GREEN"], 4: PALETTE["GREEN"]}
        c = colors.get(score, PALETTE["MUTED"])
        self._pw_lvl_lbl.configure(text=self._t(lvl_key), fg=c)
        for idx, bar in enumerate(self._pw_bars):
            bar.configure(bg=c if idx < score else PALETTE["LINE"])

        typed = len(pw) > 0

        def _set_rule(lbl: tk.Label, passed: bool, key: str) -> None:
            prefix = "✓ " if passed else "○ "
            fg = PALETTE["GREEN"] if passed else (PALETTE["RED"] if typed else PALETTE["MUTED"])
            lbl.configure(text=prefix + self._t(key), fg=fg)

        _set_rule(self._pw_r_len, has_len, "pw_rule_len")
        _set_rule(self._pw_r_up, has_up, "pw_rule_upper")
        _set_rule(self._pw_r_lo, has_lo, "pw_rule_lower")

    def _chk(self, parent: tk.Widget, text: str, key: str) -> ttk.Checkbutton:
        v = tk.BooleanVar()
        self._vars[key] = v
        return ttk.Checkbutton(parent, text=text, variable=v, style="Card.TCheckbutton")

    def _toggle_advanced(self) -> None:
        self._adv_open = not self._adv_open
        if self._adv_open:
            self._adv_btn.configure(text=self._t("adv_open"))
            self._adv_card.pack(fill="x", padx=14, pady=(2, 12))
        else:
            self._adv_btn.configure(text=self._t("adv_closed"))
            self._adv_card.pack_forget()

    # -------------------- Tab 2: Services & Tunnel --------------------
    def _build_service_tab(self) -> None:
        wrap = tk.Frame(self._t_svc, bg=PALETTE["PAPER"])
        wrap.pack(fill="both", expand=True, padx=14, pady=6)

        sc = tk.Frame(wrap, bg=PALETTE["CARD"], highlightbackground=PALETTE["LINE"], highlightthickness=1, padx=14, pady=12)
        sc.pack(fill="x", pady=(0, 10))
        tk.Label(sc, text=self._t("svc_card"), bg=PALETTE["CARD"], fg=PALETTE["INK"], font=("Microsoft YaHei UI", 10, "bold")).pack(anchor="w", pady=(0, 6))

        self._svc_lbls: dict[str, PillBadge] = {}
        rows = [
            (self._t("svc_sun"), "sunshine",
             lambda: self._run_bg("Start Sunshine", lambda: self._sun_mgr.start(self._read_from_ui(), self._log)),
             lambda: self._run_bg("Stop Sunshine", lambda: self._sun_mgr.stop(self._read_from_ui(), self._log)),
             lambda: self._run_bg("Restart Sunshine", lambda: self._sun_mgr.restart(self._read_from_ui(), self._log))),
            (self._t("svc_web"), "web",
             lambda: self._run_bg("Start moonlight-web", lambda: self._web_mgr.start(self._read_from_ui(), self._log)),
             lambda: self._run_bg("Stop moonlight-web", lambda: self._web_mgr.stop(self._read_from_ui(), self._log)),
             lambda: self._run_bg("Restart moonlight-web", lambda: (self._web_mgr.stop(self._read_from_ui(), self._log), self._web_mgr.start(self._read_from_ui(), self._log)))),
            (self._t("svc_tun"), "tunnel",
             self._start_tunnel_btn,
             self._stop_tunnel_btn,
             self._restart_tunnel_btn),
        ]
        for title, key, fs, fstop, fr in rows:
            r = tk.Frame(sc, bg=PALETTE["CARD"])
            r.pack(fill="x", pady=5)
            ttk.Label(r, text=title, style="Card.TLabel", width=26).pack(side="left")
            st = PillBadge(r, self._t("st_checking"), PALETTE["OAT"], PALETTE["MUTED"], PALETTE["LINE"], height=25, min_width=155)
            st.pack(side="left", padx=(6, 10))
            self._svc_lbls[key] = st
            PillButton(
                r, self._t("btn_start"), fs,
                bg=PALETTE["SAGE"], hover_bg="#D6E6D8", fg=PALETTE["GREEN"], border="#B9D2BE",
                icon=self._icons["play_green"], height=28, radius=8, pad_x=10, font=("Microsoft YaHei UI", 8, "bold"),
            ).pack(side="left", padx=3)
            PillButton(
                r, self._t("btn_stop"), fstop,
                bg=PALETTE["RED_BG"], hover_bg=PALETTE["RED_HOVER"], fg=PALETTE["RED"], border=PALETTE["RED_BORDER"],
                icon=self._icons["stop_red"], height=28, radius=8, pad_x=10, font=("Microsoft YaHei UI", 8, "bold"),
            ).pack(side="left", padx=3)
            PillButton(
                r, self._t("btn_restart"), fr,
                bg=PALETTE["OAT"], hover_bg=PALETTE["OAT_HOVER"], fg=PALETTE["INK"], border=PALETTE["LINE"],
                icon=self._icons["refresh_ink"], height=28, radius=8, pad_x=10, font=("Microsoft YaHei UI", 8, "bold"),
            ).pack(side="left", padx=3)

        sun_stream, sun_web = get_sunshine_ports(self._cfg)
        sun_bar = tk.Frame(sc, bg=PALETTE["PAPER"], highlightbackground=PALETTE["LINE"], highlightthickness=1)
        sun_bar.pack(fill="x", pady=(8, 2))
        self._sun_port_lbl = tk.Label(
            sun_bar,
            text=self._t("sun_port_line", sun_web=sun_web, sun_stream=sun_stream),
            bg=PALETTE["PAPER"],
            fg=PALETTE["INK"],
            anchor="w",
            padx=10,
            pady=6,
            font=("Consolas", 9),
        )
        self._sun_port_lbl.pack(side="left", fill="x", expand=True)
        PillButton(
            sun_bar,
            self._t("btn_copy_sun"),
            self._copy_sunshine_url,
            bg=PALETTE["OAT"],
            hover_bg=PALETTE["OAT_HOVER"],
            fg=PALETTE["INK"],
            border=PALETTE["LINE"],
            icon=self._icons["copy_ink"],
            height=28,
            radius=8,
            pad_x=10,
            font=("Microsoft YaHei UI", 8, "bold"),
        ).pack(side="right", padx=8, pady=4)

        qa = tk.Frame(wrap, bg=PALETTE["CARD"], highlightbackground=PALETTE["LINE"], highlightthickness=1, padx=14, pady=12)
        qa.pack(fill="x")
        tk.Label(qa, text=self._t("qa_card"), bg=PALETTE["CARD"], fg=PALETTE["INK"], font=("Microsoft YaHei UI", 10, "bold")).pack(anchor="w", pady=(0, 8))
        qr = tk.Frame(qa, bg=PALETTE["CARD"])
        qr.pack(fill="x")
        PillButton(
            qr, self._t("btn_pair"), self._on_pair,
            bg=PALETTE["CLAY"], hover_bg=PALETTE["CLAY_HOVER"], fg=PALETTE["WHITE"], border=None,
            icon=self._icons["bolt_white"], height=32, radius=9, pad_x=12, font=("Microsoft YaHei UI", 8, "bold"),
        ).pack(side="left", padx=(0, 6))
        PillButton(
            qr, self._t("btn_local_web"), lambda: webbrowser.open(self._read_from_ui().local_web_url()),
            bg=PALETTE["OAT"], hover_bg=PALETTE["OAT_HOVER"], fg=PALETTE["INK"], border=PALETTE["LINE"],
            icon=self._icons["globe_ink"], height=32, radius=9, pad_x=10, font=("Microsoft YaHei UI", 8, "bold"),
        ).pack(side="left", padx=4)
        PillButton(
            qr, self._t("btn_sun_ui"), lambda: webbrowser.open(f"https://localhost:{get_sunshine_ports(self._read_from_ui())[1]}"),
            bg=PALETTE["OAT"], hover_bg=PALETTE["OAT_HOVER"], fg=PALETTE["INK"], border=PALETTE["LINE"],
            icon=self._icons["pc"], height=32, radius=9, pad_x=10, font=("Microsoft YaHei UI", 8, "bold"),
        ).pack(side="left", padx=4)
        PillButton(
            qr, self._t("btn_clean_restart"), self._on_clean_and_restart_all,
            bg=PALETTE["PAPER"], hover_bg=PALETTE["OAT"], fg=PALETTE["INK"], border=PALETTE["LINE"],
            icon=self._icons["refresh_ink"], height=32, radius=9, pad_x=10, font=("Microsoft YaHei UI", 8, "bold"),
        ).pack(side="left", padx=4)
        PillButton(
            qr, self._t("btn_rm_autostart"), lambda: unregister_autostart(self._log),
            bg=PALETTE["RED_BG"], hover_bg=PALETTE["RED_HOVER"], fg=PALETTE["RED"], border=PALETTE["RED_BORDER"],
            height=32, radius=9, pad_x=10, font=("Microsoft YaHei UI", 8, "bold"),
        ).pack(side="right")

    # -------------------- Tab 3: Logs --------------------
    def _build_log_tab(self) -> None:
        top = tk.Frame(self._t_log, bg=PALETTE["PAPER"])
        top.pack(fill="x", padx=14, pady=(6, 6))
        self._log_src = tk.StringVar(value="app")
        ttk.Radiobutton(top, text=self._t("log_app"), variable=self._log_src, value="app", command=self._switch_log, style="Log.TRadiobutton").pack(side="left", padx=(0, 12))
        ttk.Radiobutton(top, text=self._t("log_sun"), variable=self._log_src, value="sun", command=self._switch_log, style="Log.TRadiobutton").pack(side="left", padx=(0, 12))
        ttk.Radiobutton(top, text=self._t("log_web"), variable=self._log_src, value="web", command=self._switch_log, style="Log.TRadiobutton").pack(side="left", padx=(0, 12))
        ttk.Radiobutton(top, text=self._t("log_sys"), variable=self._log_src, value="sys", command=self._switch_log, style="Log.TRadiobutton").pack(side="left", padx=(0, 12))

        PillButton(
            top, self._t("btn_clear"), self._clear_log,
            bg=PALETTE["RED_BG"], hover_bg=PALETTE["RED_HOVER"], fg=PALETTE["RED"], border=PALETTE["RED_BORDER"],
            icon=self._icons["trash_ink"], height=LOG_BTN_H, radius=LOG_BTN_RADIUS, width=LOG_BTN_W, font=("Microsoft YaHei UI", 8, "bold"),
        ).pack(side="right", padx=(6, 0))
        PillButton(
            top, self._t("btn_copy"), self._copy_log,
            bg=PALETTE["OAT"], hover_bg=PALETTE["OAT_HOVER"], fg=PALETTE["INK"], border=PALETTE["LINE"],
            icon=self._icons["copy_ink"], height=LOG_BTN_H, radius=LOG_BTN_RADIUS, width=LOG_BTN_W, font=("Microsoft YaHei UI", 8, "bold"),
        ).pack(side="right", padx=(6, 0))
        PillButton(
            top, self._t("btn_refresh"), self._switch_log,
            bg=PALETTE["CARD"], hover_bg=PALETTE["CARD_HOVER"], fg=PALETTE["INK"], border=PALETTE["LINE"],
            icon=self._icons["refresh_ink"], height=LOG_BTN_H, radius=LOG_BTN_RADIUS, width=LOG_BTN_W, font=("Microsoft YaHei UI", 8, "bold"),
        ).pack(side="right")

        console_wrap = tk.Frame(self._t_log, bg=PALETTE["CONSOLE_BG"], highlightbackground=PALETTE["LINE"], highlightthickness=1)
        console_wrap.pack(fill="both", expand=True, padx=14, pady=(2, 12))
        self._log_box = scrolledtext.ScrolledText(
            console_wrap,
            font=("Consolas", 9),
            bg=PALETTE["CONSOLE_BG"],
            fg=PALETTE["CONSOLE_FG"],
            insertbackground=PALETTE["CONSOLE_FG"],
            relief="flat",
            padx=8,
            pady=8,
        )
        self._log_box.pack(fill="both", expand=True)

    # -------------------- Tunnel Lifecycle --------------------
    def _start_tunnel_with_cfg(self, cfg: ClientConfig) -> None:
        if self._tunnel:
            self._tunnel.stop()
        _, sun_web_port = get_sunshine_ports(cfg)
        self._tunnel = EmbeddedTunnelClient(
            server_url=cfg.normalized_server_url(),
            join_token=cfg.join_token.strip(),
            client_id=cfg.client_id,
            display_name=cfg.display_name.strip(),
            local_port=int(cfg.web_port),
            local_sunshine_port=int(sun_web_port),
            sunshine_user=cfg.sunshine_user.strip(),
            sunshine_pass=cfg.sunshine_pass,
            insecure_tls=cfg.insecure_tls,
            disable_system_proxy=cfg.disable_system_proxy,
            node_id=cfg.assigned.node_id,
            log=self._log,
            on_status=lambda ok, detail: self.after(0, self._on_tunnel_status, ok, detail),
        )
        self._tunnel.start()

    def _on_tunnel_status(self, ok: bool, detail: str) -> None:
        if self._quitting:
            return
        self._p_tun.set_badge(
            f"{self._t('pill_tun')}: {self._t('st_online' if ok else 'st_offline')}",
            PALETTE["SAGE"] if ok else PALETTE["RED_BG"],
            PALETTE["GREEN"] if ok else PALETTE["RED"],
            None if ok else PALETTE["RED_BORDER"],
        )
        self._svc_lbls["tunnel"].set_badge(
            detail,
            PALETTE["SAGE"] if ok else PALETTE["RED_BG"],
            PALETTE["GREEN"] if ok else PALETTE["RED"],
            None if ok else PALETTE["RED_BORDER"],
        )

    def _start_tunnel_btn(self) -> None:
        cfg = self._read_from_ui()
        if not cfg.normalized_server_url() or not cfg.join_token:
            messagebox.showwarning(self._t("dlg_missing_t"), self._t("dlg_missing_m"))
            return
        self._start_tunnel_with_cfg(cfg)

    def _stop_tunnel_btn(self) -> None:
        if self._tunnel:
            self._tunnel.stop()
            self._log("内置 WSS 隧道已停止。")

    def _restart_tunnel_btn(self) -> None:
        self._stop_tunnel_btn()
        self._start_tunnel_btn()

    def _update_sys_badge(self, enabled: bool, busy: bool = False) -> None:
        if hasattr(self, "_chk_sys_btn") and self._chk_sys_btn.winfo_exists():
            self._chk_sys_btn.configure(state=("disabled" if (busy or not is_admin()) else "normal"))
        if not hasattr(self, "_sys_badge") or not self._sys_badge.winfo_exists():
            return
        if busy:
            self._sys_badge.set_badge(self._t("sys_badge_busy"), PALETTE["PEACH"], PALETTE["RUST"])
        elif enabled:
            self._sys_badge.set_badge(self._t("sys_badge_on"), PALETTE["SAGE"], PALETTE["GREEN"])
        else:
            self._sys_badge.set_badge(self._t("sys_badge_off"), PALETTE["OAT"], PALETTE["MUTED"], PALETTE["LINE"])

    def _on_toggle_autostart(self) -> None:
        want = bool(self._vars["register_autostart"].get())
        self._cfg = self._read_from_ui()
        self._cfg.register_autostart = want
        save_config(self._cfg)
        if want:
            register_autostart(self._log)
        else:
            unregister_autostart(self._log)

    def _on_toggle_system_boot(self) -> None:
        want = bool(self._vars["system_boot_service"].get())
        if self._busy:
            self._vars["system_boot_service"].set(not want)
            messagebox.showwarning(self._t("dlg_busy_t"), self._t("dlg_busy_m"))
            return
        cfg = self._read_from_ui()
        if want:
            svc_bin = cfg.sunshine_dir() / "tools" / "sunshinesvc.exe"
            if not svc_bin.exists():
                self._vars["system_boot_service"].set(False)
                messagebox.showwarning(self._t("dlg_sys_need_pkg_t"), self._t("dlg_sys_need_pkg_m"))
                return

        self._cfg = cfg
        save_config(cfg)
        self._update_sys_badge(want, busy=True)
        if hasattr(self, "_chk_sys_btn") and self._chk_sys_btn.winfo_exists():
            self._chk_sys_btn.configure(state="disabled")

        def _work():
            if want:
                if self._tunnel:
                    try:
                        self._tunnel.stop()
                    except Exception:
                        pass
                self._web_mgr.stop(cfg, self._log)
                self._sun_mgr.stop(cfg, lambda _m: None)

                if is_admin():
                    ok = install_system_boot_service(cfg, self._log)
                    err_code = ""
                else:
                    ok, out = run_elevated_action("--install-system-service", timeout=60)
                    err_code = out
                    if out and out not in ("UAC_CANCELED", "TIMEOUT"):
                        for ln in out.splitlines():
                            self._log(ln)
            else:
                if is_admin():
                    ok = uninstall_system_boot_service(cfg, self._log)
                    err_code = ""
                else:
                    ok, out = run_elevated_action("--uninstall-system-service", timeout=60)
                    err_code = out
                    if out and out not in ("UAC_CANCELED", "TIMEOUT"):
                        for ln in out.splitlines():
                            self._log(ln)
                if ok and cfg.server_url and cfg.join_token:
                    self._sun_mgr.start(cfg, self._log)
                    if self._web_mgr.start(cfg, self._log):
                        self._start_tunnel_with_cfg(cfg)

            actual_on = is_system_boot_service_enabled()
            cfg.system_boot_service = actual_on
            self._cfg = cfg
            save_config(cfg)

            def _done():
                if hasattr(self, "_chk_sys_btn") and self._chk_sys_btn.winfo_exists():
                    self._chk_sys_btn.configure(state="normal")
                if "system_boot_service" in self._vars:
                    self._vars["system_boot_service"].set(actual_on)
                self._update_sys_badge(actual_on, busy=False)
                if err_code == "UAC_CANCELED":
                    messagebox.showinfo(self._t("dlg_sys_uac_cancel_t"), self._t("dlg_sys_uac_cancel_m"))
                elif ok and want:
                    messagebox.showinfo(self._t("dlg_sys_ok_on_t"), self._t("dlg_sys_ok_on_m"))
                elif ok and not want:
                    messagebox.showinfo(self._t("dlg_sys_ok_off_t"), self._t("dlg_sys_ok_off_m"))
                else:
                    messagebox.showwarning(self._t("dlg_sys_fail_t"), self._t("dlg_sys_fail_m"))

            if not self._quitting:
                self.after(0, _done)

        self._run_bg("SYSTEM Service", _work)

    def _startup_housekeeping(self) -> None:
        cfg = self._cfg

        def _work():
            kill_other_client_instances(self._log, cfg=cfg)
            cleanup_client_caches(cfg, self._log)
            ensure_web_firewall_rule(cfg, self._log, prompt_uac=True)

            sys_enabled = is_system_boot_service_enabled()
            hkcu_enabled = is_hkcu_autostart_enabled()
            if cfg.system_boot_service != sys_enabled:
                cfg.system_boot_service = sys_enabled
                save_config(cfg)
            if not self._quitting:
                def _sync_chk():
                    if "system_boot_service" in self._vars:
                        self._vars["system_boot_service"].set(sys_enabled)
                    if "register_autostart" in self._vars and hkcu_enabled:
                        self._vars["register_autostart"].set(True)
                    self._update_sys_badge(sys_enabled, busy=False)
                self.after(0, _sync_chk)

            if is_system_daemon_alive(cfg):
                self._log("[SYSTEM 服务模式] 检测到后台 SYSTEM 开机服务正在运行（支持锁屏/重启免登录与 UAC 远控），当前界面已自动接管状态监控。")
                return

            if cfg.server_url and cfg.join_token:
                self._log("[快速自启] 正在并行拉起 moonlight-web、内置隧道与便携版 Sunshine...")
                full_connect_and_deploy(
                    cfg,
                    self._sun_mgr,
                    self._web_mgr,
                    self._start_tunnel_with_cfg,
                    self._log,
                    extract=False,
                )

        self._run_bg(self._t("busy_clean_restart"), _work)

    def _periodic_cache_cleanup(self) -> None:
        if self._quitting:
            return
        cfg = self._cfg
        threading.Thread(target=lambda: cleanup_client_caches(cfg, self._log), daemon=True).start()
        self.after(6 * 3600 * 1000, self._periodic_cache_cleanup)

    def _on_clean_and_restart_all(self) -> None:
        cfg = self._read_from_ui()
        self._nb.select(self._t_log)

        def _work():
            self._log("=== 正在执行清理缓存并重启全部服务 ===")
            if is_system_daemon_alive(cfg):
                cleanup_client_caches(cfg, self._log)
                request_system_daemon_reload(cfg)
                self._log("已向后台 SYSTEM 服务发送重载信号，隧道与 moonlight-web 将在 2 秒内完成重启。")
                return
            if self._tunnel:
                self._tunnel.stop()
            self._web_mgr.stop(cfg, self._log)
            self._sun_mgr.stop(cfg, self._log)
            kill_other_client_instances(self._log, cfg=cfg)
            cleanup_client_caches(cfg, self._log)
            if cfg.server_url and cfg.join_token:
                full_connect_and_deploy(
                    cfg,
                    self._sun_mgr,
                    self._web_mgr,
                    self._start_tunnel_with_cfg,
                    self._log,
                    extract=False,
                )
            else:
                self._log("缓存与旧进程已清理完毕（尚未填写服务端地址与接入密钥，请在“1. 一键接入配置”填写后启动）。")

        self._run_bg(self._t("busy_clean_restart"), _work)

    # -------------------- Helpers --------------------
    def _load_to_ui(self, cfg: ClientConfig) -> None:
        for k, val in {
            "server_url": cfg.server_url,
            "join_token": cfg.join_token,
            "display_name": cfg.display_name,
            "mw_user": cfg.mw_user,
            "mw_pass": cfg.mw_pass,
            "sunshine_user": cfg.sunshine_user,
            "sunshine_pass": cfg.sunshine_pass,
            "install_dir": cfg.install_dir,
            "web_port": str(cfg.web_port),
            "register_autostart": cfg.register_autostart,
            "system_boot_service": cfg.system_boot_service,
            "disable_system_proxy": cfg.disable_system_proxy,
            "auto_pair": cfg.auto_pair,
            "update_sunshine_creds": cfg.update_sunshine_creds,
            "reset_mw_data": cfg.reset_mw_data,
            "insecure_tls": cfg.insecure_tls,
        }.items():
            if k in self._vars:
                self._vars[k].set(val)

    def _read_from_ui(self) -> ClientConfig:
        try:
            wp = int(str(self._vars["web_port"].get()).strip())
        except Exception:
            wp = 8090
        return ClientConfig(
            client_id=self._cfg.client_id,
            server_url=str(self._vars["server_url"].get()).strip(),
            join_token=str(self._vars["join_token"].get()).strip(),
            display_name=str(self._vars["display_name"].get()).strip(),
            mw_user=self._cfg.mw_user,
            mw_pass=self._cfg.mw_pass,
            sunshine_user=str(self._vars["sunshine_user"].get()).strip(),
            sunshine_pass=str(self._vars["sunshine_pass"].get()),
            install_dir=str(self._vars["install_dir"].get()).strip() or str(app_base_dir()),
            web_port=wp,
            register_autostart=bool(self._vars["register_autostart"].get()),
            system_boot_service=bool(self._vars.get("system_boot_service").get()) if "system_boot_service" in self._vars else self._cfg.system_boot_service,
            disable_system_proxy=bool(self._vars["disable_system_proxy"].get()),
            auto_pair=bool(self._vars["auto_pair"].get()),
            update_sunshine_creds=bool(self._vars["update_sunshine_creds"].get()),
            reset_mw_data=bool(self._vars["reset_mw_data"].get()),
            insecure_tls=bool(self._vars["insecure_tls"].get()),
            language=self._lang,
            assigned=self._cfg.assigned,
        )

    def _refresh_assigned_banner(self) -> None:
        b = self._cfg.assigned
        sun_stream, sun_web = get_sunshine_ports(self._cfg)
        lan_ip = detect_lan_ipv4() or "127.0.0.1"
        if b.node_id:
            self._banner_lbl.configure(
                text=self._t(
                    "banner_connected",
                    nid=b.node_id,
                    lan_ip=lan_ip,
                    port=self._cfg.web_port,
                    url=self._cfg.remote_web_url() or "-",
                    sun_web=sun_web,
                    sun_stream=sun_stream,
                )
            )
            self._btn_open_remote.configure(state="normal")
        else:
            self._banner_lbl.configure(
                text=self._t(
                    "banner_disconnected",
                    lan_ip=lan_ip,
                    port=self._cfg.web_port,
                    sun_web=sun_web,
                    sun_stream=sun_stream,
                )
            )
            self._btn_open_remote.configure(state="disabled")

    def _copy_sunshine_url(self) -> None:
        _, sun_web = get_sunshine_ports(self._read_from_ui())
        url = f"https://localhost:{sun_web}"
        self.clipboard_clear()
        self.clipboard_append(url)
        messagebox.showinfo(self._t("dlg_copied_t"), self._t("sun_copied_m", url=url))

    def _log(self, msg: str) -> None:
        line = f"[{time.strftime('%H:%M:%S')}] {msg}"
        self._lines.append(line)
        if not self._quitting:
            self.after(0, lambda: (self._log_box.insert("end", line + "\n"), self._log_box.see("end")) if self._log_src.get() == "app" else None)

    def _switch_log(self) -> None:
        src = self._log_src.get()
        cfg = self._read_from_ui()
        self._log_box.delete("1.0", "end")
        if src == "app":
            self._log_box.insert("1.0", "\n".join(self._lines) + ("\n" if self._lines else ""))
        elif src == "sun":
            sun_log = cfg.sunshine_dir() / "config" / "sunshine.log"
            if not sun_log.exists():
                sun_log = cfg.logs_dir() / "sunshine-stdout.log"
            self._log_box.insert("1.0", read_log_tail(sun_log))
        elif src == "sys":
            self._log_box.insert("1.0", read_log_tail(cfg.logs_dir() / "service-daemon.log"))
        else:
            self._log_box.insert("1.0", read_log_tail(cfg.logs_dir() / "web-server.log"))
        self._log_box.see("end")

    def _clear_log(self) -> None:
        self._lines.clear()
        if self._log_src.get() == "app":
            self._log_box.delete("1.0", "end")

    def _copy_log(self) -> None:
        self.clipboard_clear()
        self.clipboard_append(self._log_box.get("1.0", "end"))
        messagebox.showinfo(self._t("dlg_copied_t"), self._t("dlg_copied_m"))

    def _log_startup(self) -> None:
        pkgs = check_bundled_packages()
        ok = sum(1 for v, _ in pkgs.values() if v)
        self._log(f"{self._t('app_name')} v{__version__} ({self._lang})")
        self._log(f"Config: {config_file_path()}")
        self._log(f"Bundled packages: {ok}/{len(pkgs)} ready.")

    def _schedule_poll(self) -> None:
        if self._quitting or self._active_mode != "hub":
            return
        cfg = self._read_from_ui()
        t_ok = bool(self._tunnel and self._tunnel.is_connected)
        t_det = self._tunnel.status_detail if self._tunnel else self._t("st_not_started")
        threading.Thread(target=self._poll, args=(cfg, t_ok, t_det), daemon=True).start()

    def _poll(self, cfg: ClientConfig, t_ok: bool, t_det: str) -> None:
        try:
            st = get_service_statuses(cfg, t_ok, t_det)
            if not self._quitting and self._active_mode == "hub":
                self.after(0, self._apply_status, st)
        except Exception:
            pass
        if not self._quitting and self._active_mode == "hub":
            self.after(4000, self._schedule_poll)

    def _apply_status(self, st: dict) -> None:
        if self._quitting or self._active_mode != "hub":
            return
        self._last_status = st

        def _u(p: PillBadge, s: PillBadge, name: str, ok: bool, detail: str):
            p.set_badge(
                f"{name}: {self._t('st_online' if ok else 'st_offline')}",
                PALETTE["SAGE"] if ok else PALETTE["RED_BG"],
                PALETTE["GREEN"] if ok else PALETTE["RED"],
                None if ok else PALETTE["RED_BORDER"],
            )
            s.set_badge(
                detail,
                PALETTE["SAGE"] if ok else PALETTE["RED_BG"],
                PALETTE["GREEN"] if ok else PALETTE["RED"],
                None if ok else PALETTE["RED_BORDER"],
            )

        _u(self._p_sun, self._svc_lbls["sunshine"], self._t("pill_sun"), st["sunshine_running"], st["sunshine_detail"])
        _u(self._p_web, self._svc_lbls["web"], self._t("pill_web"), st["web_running"], st["web_detail"])
        _u(self._p_tun, self._svc_lbls["tunnel"], self._t("pill_tun"), st["tunnel_running"], st["tunnel_detail"])
        if not self._busy and "system_boot_enabled" in st:
            self._update_sys_badge(bool(st["system_boot_enabled"]), busy=False)
        if hasattr(self, "_sun_port_lbl"):
            self._sun_port_lbl.configure(
                text=self._t(
                    "sun_port_line",
                    sun_web=st.get("sunshine_web_port", 47990),
                    sun_stream=st.get("sunshine_stream_port", 47989),
                )
            )

    def _run_bg(self, desc: str, fn) -> None:
        if self._busy:
            messagebox.showwarning(self._t("dlg_busy_t"), self._t("dlg_busy_m"))
            return
        self._busy = True
        self._btn_go.configure(state="disabled")
        self._btn_upd.configure(state="disabled")
        self._busy_lbl.configure(text=f"{desc}...")

        def _w():
            try:
                fn()
            except Exception as exc:
                self._log(f"[Error] {exc}")
            finally:
                if not self._quitting:
                    self.after(0, self._end_bg)

        threading.Thread(target=_w, daemon=True).start()

    def _end_bg(self) -> None:
        self._busy = False
        self._btn_go.configure(state="normal")
        self._btn_upd.configure(state="normal")
        self._busy_lbl.configure(text="")
        self._refresh_assigned_banner()

    def _on_elevate(self) -> None:
        mode = "direct" if self._active_mode == "direct" else "hub"
        cfg = self._read_from_ui() if (mode == "hub" and self._hub_built and self._vars) else load_config()
        cfg.client_mode = mode
        self._cfg = cfg
        save_config(cfg)
        if mode == "direct" and self._direct_ctrl is not None:
            try:
                self._direct_ctrl.suspend_for_switch(stop_sunshine=True)
            except Exception:
                pass
        if relaunch_as_admin(f"--{mode}"):
            self._quit_app()

    def _browse_dir(self) -> None:
        d = filedialog.askdirectory(initialdir=self._vars["install_dir"].get() or "C:\\")
        if d:
            self._vars["install_dir"].set(d)

    def _on_save(self) -> None:
        self._cfg = self._read_from_ui()
        p = save_config(self._cfg)
        self._log(f"Saved config -> {p}")
        messagebox.showinfo(self._t("dlg_saved_t"), self._t("dlg_saved_m", path=p))

    def _open_portal(self) -> None:
        u = self._read_from_ui().normalized_server_url()
        if u:
            webbrowser.open(u + "/")

    def _start_deploy(self, extract: bool) -> None:
        cfg = self._read_from_ui()
        err = cfg.validate()
        if err:
            messagebox.showerror(self._t("dlg_val_t"), err)
            return

        self._nb.select(self._t_log)
        self._log_src.set("app")
        self._switch_log()

        alerted = {"flag": False}

        def _on_alert(title: str, msg: str) -> None:
            alerted["flag"] = True
            if not self._quitting:
                self.after(0, lambda: messagebox.showwarning(title, msg))

        def _work():
            ok = full_connect_and_deploy(
                cfg,
                self._sun_mgr,
                self._web_mgr,
                self._start_tunnel_with_cfg,
                self._log,
                extract=extract,
                on_alert=_on_alert,
            )
            if ok:
                self._cfg = cfg
            if not self._quitting:
                if ok:
                    def _apply_success_ui():
                        self._vars["web_port"].set(str(cfg.web_port))
                        self._vars["join_token"].set(cfg.join_token)
                        self._vars["reset_mw_data"].set(False)
                        self._refresh_assigned_banner()
                        messagebox.showinfo(
                            self._t("dlg_ok_t"),
                            self._t("dlg_ok_m", nid=cfg.assigned.node_id, url=cfg.normalized_server_url()),
                        )

                    self.after(0, _apply_success_ui)
                elif not alerted["flag"]:
                    self.after(0, lambda: messagebox.showwarning(self._t("dlg_fail_t"), self._t("dlg_fail_m")))

        self._run_bg(self._t("busy_deploy" if extract else "busy_upd"), _work)

    def _on_pair(self) -> None:
        cfg = self._read_from_ui()
        self._nb.select(self._t_log)
        self._run_bg(self._t("busy_pair"), lambda: auto_pair(cfg, self._log, web_mgr=self._web_mgr))

    def _open_net_diag_dialog(self) -> None:
        """Windows Desktop NAT 0-7 Penetration Diagnostics Panel in warm paper & pill style."""
        from .net_traversal import probe_network_profile

        win = tk.Toplevel(self)
        win.title("LumiNoxe · 网络穿透诊断 (NAT 0~7)")
        win.geometry("470x500")
        win.resizable(False, False)
        win.configure(bg=PALETTE["PAPER"])
        win.transient(self)
        try:
            ico = resource_path("assets/app.ico")
            if ico.exists():
                win.iconbitmap(str(ico))
        except Exception:
            pass

        hdr = tk.Frame(win, bg=PALETTE["PAPER"])
        hdr.pack(fill="x", padx=16, pady=(14, 8))
        tk.Label(hdr, image=self._icons["sunshine"], bg=PALETTE["PAPER"]).pack(side="left", padx=(0, 8))
        tk.Label(
            hdr,
            text="网络穿透诊断",
            bg=PALETTE["PAPER"],
            fg=PALETTE["INK"],
            font=("Georgia", 13, "bold"),
        ).pack(side="left")

        frame = tk.Frame(win, bg=PALETTE["CARD"], highlightbackground=PALETTE["LINE"], highlightthickness=1, pady=8)
        frame.pack(fill="both", expand=True, padx=16, pady=4)

        row_specs = [
            ("ipv4_addr_type", "IPv4 地址类型"),
            ("ipv6_status", "IPv6 公网地址"),
            ("nat_label", "UDP NAT 等级"),
            ("mapping_behavior", "UDP 映射行为"),
            ("filtering_behavior", "UDP 过滤行为"),
            ("port_alloc", "端口分配 / 步长"),
            ("upnp", "UPnP IGD"),
            ("natpmp", "NAT-PMP"),
            ("pcp", "PCP (RFC 6887)"),
            ("map_verify", "公网映射验证"),
            ("v6_verify", "IPv6 UDP/STUN 验证"),
            ("recommendation", "推荐连接方式"),
        ]
        val_vars: dict[str, tk.StringVar] = {}
        val_lbls: dict[str, tk.Label] = {}
        for k, label_txt in row_specs:
            row_f = tk.Frame(frame, bg=PALETTE["CARD"])
            row_f.pack(fill="x", padx=12, pady=3)
            tk.Label(
                row_f,
                text=label_txt,
                bg=PALETTE["CARD"],
                fg=PALETTE["MUTED"],
                font=("Microsoft YaHei UI", 9),
                width=18,
                anchor="w",
            ).pack(side="left")
            v = tk.StringVar(value="检测中…")
            lbl = tk.Label(
                row_f,
                textvariable=v,
                bg=PALETTE["CARD"],
                fg=PALETTE["INK"],
                font=("Microsoft YaHei UI", 9, "bold"),
                anchor="e",
            )
            lbl.pack(side="right", fill="x", expand=True)
            val_vars[k] = v
            val_lbls[k] = lbl

        status_var = tk.StringVar(value="")
        tk.Label(
            win,
            textvariable=status_var,
            bg=PALETTE["PAPER"],
            fg=PALETTE["RUST"],
            font=("Microsoft YaHei UI", 8, "bold"),
        ).pack(fill="x", padx=16, pady=(6, 4))

        btn_bar = tk.Frame(win, bg=PALETTE["PAPER"])
        btn_bar.pack(fill="x", padx=16, pady=(2, 14))

        def _render(prof: dict) -> None:
            if not win.winfo_exists():
                return
            addr_map = {"public": "公网 IPv4", "cgnat": "CGNAT (共享公网)", "private_double_nat": "双层 NAT", "private_nat": "私网 NAT", "unknown": "未知"}
            mb_map = {"direct_public": "无 NAT 直通", "endpoint_independent": "端点无关 (稳定)", "address_or_port_dependent": "目标相关 (变化)", "udp_blocked": "UDP 受阻", "unknown": "未知"}
            fb_map = {"endpoint_independent": "全放行 (EIF)", "address_dependent": "地址受限 (ADF)", "address_and_port_dependent": "端口受限 (APDF)", "blocked": "阻断", "unknown": "未知"}
            al_map = {"preserving": "保端口", "stable_mapped": "固定映射", "sequential": f"顺序步长 ({prof.get('port_stride', 0):+d})", "pba_block": f"PBA 端口块 (Δ{prof.get('port_stride', 0)})", "random": "随机端口", "multi_egress": "多出口 IP", "unknown": "--"}
            rec_map = {"prefer_ipv6": "IPv6 P2P 直连", "direct_ipv4": "公网 IPv4 直连", "port_mapped_ipv4": "映射端口 IPv4 直连", "standard_ice": "标准 ICE 直连", "helper_punch_or_ipv6": "同局域网协同穿透 / IPv6", "turn_likely": "TURN / WSS 回退链路"}
            pm = prof.get("port_mapping") if isinstance(prof.get("port_mapping"), dict) else {}
            proto = str(pm.get("protocol") or "none").lower()

            val_vars["ipv4_addr_type"].set(addr_map.get(str(prof.get("ipv4_addr_type") or "unknown"), "--") + (" (多出口)" if prof.get("multi_egress") else ""))
            val_vars["ipv6_status"].set("可用" if prof.get("has_ipv6") else "不可用")
            val_vars["nat_label"].set(str(prof.get("nat_label") or prof.get("nat_type") or "未知"))
            val_vars["mapping_behavior"].set(mb_map.get(str(prof.get("mapping_behavior") or "unknown"), "--"))
            val_vars["filtering_behavior"].set(fb_map.get(str(prof.get("filtering_behavior") or "unknown"), "未知"))
            val_vars["port_alloc"].set(al_map.get(str(prof.get("port_allocation") or "unknown"), "--"))
            val_vars["upnp"].set("支持 (已激活)" if (pm.get("upnp_supported") or proto == "upnp") else "不支持 / 未开启")
            val_vars["natpmp"].set("支持 (已激活)" if (pm.get("natpmp_supported") or proto == "nat-pmp") else "不支持")
            val_vars["pcp"].set("支持 (已激活)" if (pm.get("pcp_supported") or proto == "pcp") else "不支持")
            val_vars["map_verify"].set("成功" if pm.get("mapping_verified") else ("内网映射 (双层NAT)" if pm.get("active") else "未映射"))
            val_vars["v6_verify"].set("成功 (STUN 双向验证)" if prof.get("ipv6_stun_ok") else ("路由可达" if prof.get("ipv6_udp_ok") else "失败 / 无 IPv6"))
            val_vars["recommendation"].set(rec_map.get(str(prof.get("recommendation") or ""), "--"))

            val_lbls["ipv6_status"].configure(fg=PALETTE["GREEN"] if prof.get("has_ipv6") else PALETTE["RED"])
            val_lbls["map_verify"].configure(fg=PALETTE["GREEN"] if pm.get("mapping_verified") else PALETTE["RUST"])
            val_lbls["v6_verify"].configure(fg=PALETTE["GREEN"] if prof.get("ipv6_udp_ok") else PALETTE["RED"])
            val_lbls["recommendation"].configure(fg=PALETTE["CLAY"])

        def _reprobe() -> None:
            btn_re.configure(state="disabled")
            status_var.set("正在执行多 STUN NAT 0~7 行为检测与端口映射验证…")

            def _bg() -> None:
                try:
                    tun = getattr(self, "_tunnel", None)
                    pm_info = tun._port_mapper.map_ports() if (tun and getattr(tun, "_port_mapper", None)) else None
                    t_host = str((getattr(tun, "last_welcome", None) or {}).get("turn_host") or "")
                    t_port = int((getattr(tun, "last_welcome", None) or {}).get("turn_port") or 43478)
                    prof = probe_network_profile(t_host, t_port, pm_info)
                    if tun is not None:
                        tun.last_net_profile = prof
                    if self._quitting:
                        return
                    try:
                        if win.winfo_exists():
                            self.after(0, lambda p=prof: (_render(p), status_var.set("检测完成"), btn_re.configure(state="normal") if win.winfo_exists() else None))
                    except tk.TclError:
                        pass
                except Exception as exc:
                    if not self._quitting:
                        try:
                            if win.winfo_exists():
                                self.after(0, lambda e=str(exc): (status_var.set(f"检测失败: {e}"), btn_re.configure(state="normal") if win.winfo_exists() else None))
                        except tk.TclError:
                            pass

            threading.Thread(target=_bg, daemon=True).start()

        btn_re = PillButton(
            btn_bar,
            "重新检测",
            _reprobe,
            bg=PALETTE["CLAY"],
            hover_bg=PALETTE["CLAY_HOVER"],
            fg=PALETTE["WHITE"],
            border=None,
            icon=self._icons["bolt_white"],
            height=34,
            radius=10,
            font=("Microsoft YaHei UI", 9, "bold"),
        )
        btn_re.pack(side="left")
        PillButton(
            btn_bar,
            "关闭",
            win.destroy,
            bg=PALETTE["OAT"],
            hover_bg=PALETTE["OAT_HOVER"],
            fg=PALETTE["INK"],
            border=PALETTE["LINE"],
            icon=self._icons["stop_red"],
            height=34,
            radius=10,
            font=("Microsoft YaHei UI", 9, "bold"),
        ).pack(side="right")

        tun_now = getattr(self, "_tunnel", None)
        cached = getattr(tun_now, "last_net_profile", None) if tun_now else None
        if isinstance(cached, dict) and cached.get("nat_label"):
            _render(cached)
            status_var.set("已展示最近一次 NetCheck 诊断结果，可点击「重新检测」刷新")
        else:
            _reprobe()


def launch_gui(start_in_background: bool = False, initial_mode: str = "hub") -> str | None:
    app = LumiNoxeClientApp(start_in_background=start_in_background, initial_mode=initial_mode)
    app.mainloop()
    return app.switch_to_mode
