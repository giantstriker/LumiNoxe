from __future__ import annotations

import bisect
import hmac
import html
import ipaddress
import secrets
import struct
import time
import zlib
from pathlib import Path
from typing import Any, Mapping

CAPTCHA_TTL_SECS = 300
MAX_ACTIVE_CAPTCHAS = 5000

_CN_NUM = {
    0: "零",
    1: "一",
    2: "二",
    3: "三",
    4: "四",
    5: "五",
    6: "六",
    7: "七",
    8: "八",
    9: "九",
    10: "十",
}
_INTL_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_PALETTE = ("#93c5fd", "#fcd34d", "#86efac", "#f9a8d4", "#c4b5fd", "#67e8f9", "#fdba74")


def _load_cn_ranges() -> tuple[list[int], list[int]]:
    p = Path(__file__).resolve().parent / "cn_cidrs.bin"
    if not p.exists():
        return [], []
    raw = zlib.decompress(p.read_bytes())
    starts: list[int] = []
    ends: list[int] = []
    for s, e in struct.iter_unpack(">II", raw):
        starts.append(s)
        ends.append(e)
    return starts, ends


_CN_STARTS, _CN_ENDS = _load_cn_ranges()


def is_cn_ipv4(ip_str: str) -> bool | None:
    """
    Check if ip_str is a public Mainland China IPv4 address using the offline CIDR table.
    Returns True (Mainland China), False (outside Mainland China), or None (private/loopback/IPv6).
    """
    if not ip_str:
        return None
    try:
        addr = ipaddress.ip_address(ip_str.strip())
    except ValueError:
        return None
    if isinstance(addr, ipaddress.IPv6Address):
        if addr.ipv4_mapped is not None:
            addr = addr.ipv4_mapped
        else:
            return None
    if addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved or addr.is_multicast:
        return None
    if not _CN_STARTS:
        return None
    val = int(addr)
    idx = bisect.bisect_right(_CN_STARTS, val) - 1
    if idx >= 0 and val <= _CN_ENDS[idx]:
        return True
    return False


def detect_captcha_mode(ip: str, headers: Mapping[str, str], lang: str) -> str:
    """
    Determine CAPTCHA region mode:
      - 'cn'   : Mainland China (Chinese arithmetic SVG CAPTCHA)
      - 'intl' : Outside Mainland China (Alphanumeric English SVG CAPTCHA)
    Priority: CDN country header -> offline CN IPv4 CIDR table -> UI language fallback.
    """
    for h in ("CF-IPCountry", "X-Country-Code", "X-Geo-Country"):
        val = (headers.get(h) or "").strip().upper()
        if len(val) == 2 and val.isalpha() and val not in ("XX", "T1"):
            return "cn" if val == "CN" else "intl"

    ip_cn = is_cn_ipv4(ip)
    if ip_cn is not None:
        return "cn" if ip_cn else "intl"

    return "cn" if lang == "zh-CN" else "intl"


def _int_to_cn_words(n: int) -> list[str]:
    """Return acceptable Chinese representations of small integers (0..99) in addition to Arabic digits."""
    out = [str(n)]
    if 0 <= n <= 10:
        out.append(_CN_NUM[n])
    elif 11 <= n <= 19:
        out.append("十" + _CN_NUM[n - 10])
        out.append("一十" + _CN_NUM[n - 10])
    elif 20 <= n <= 99:
        tens, ones = divmod(n, 10)
        out.append(_CN_NUM[tens] + "十" + (_CN_NUM[ones] if ones else ""))
    return out


def _rand_int(lo: int, hi: int) -> int:
    return lo + secrets.randbelow(hi - lo + 1)


def _build_svg(tokens: list[str], is_cn: bool) -> str:
    w, h = 172, 46
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'role="img" aria-label="captcha">',
        "<defs>"
        '<linearGradient id="cbg" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0%" stop-color="#0b1529"/>'
        '<stop offset="100%" stop-color="#162847"/>'
        "</linearGradient>"
        "</defs>",
        f'<rect width="{w}" height="{h}" rx="8" fill="url(#cbg)"/>',
    ]

    # Curved interference lines
    for _ in range(5):
        x1, y1 = _rand_int(0, 35), _rand_int(4, h - 4)
        cx, cy = _rand_int(45, w - 45), _rand_int(0, h)
        x2, y2 = _rand_int(w - 35, w), _rand_int(4, h - 4)
        col = secrets.choice(_PALETTE)
        parts.append(
            f'<path d="M {x1} {y1} Q {cx} {cy} {x2} {y2}" fill="none" '
            f'stroke="{col}" stroke-width="1.3" stroke-opacity="0.34"/>'
        )

    # Subtle noise dots
    for _ in range(24):
        dx, dy = _rand_int(4, w - 4), _rand_int(4, h - 4)
        dr = "1.2" if secrets.randbelow(2) else "1.7"
        col = secrets.choice(_PALETTE)
        parts.append(f'<circle cx="{dx}" cy="{dy}" r="{dr}" fill="{col}" fill-opacity="0.32"/>')

    # Characters / tokens
    n = len(tokens)
    pad = 16
    step = (w - 2 * pad) / max(1, n)
    font_family = (
        '"Microsoft YaHei","PingFang SC","Noto Sans SC",sans-serif'
        if is_cn
        else 'Consolas,"Courier New",ui-monospace,monospace'
    )
    for i, tok in enumerate(tokens):
        x = int(pad + step * i + step * 0.5 + _rand_int(-2, 2))
        y = int(h * 0.68 + _rand_int(-4, 4))
        angle = _rand_int(-14, 14) if is_cn else _rand_int(-22, 22)
        fsize = _rand_int(20, 23) if is_cn else _rand_int(23, 27)
        col = secrets.choice(_PALETTE)
        parts.append(
            f'<text x="{x}" y="{y}" text-anchor="middle" font-family=\'{font_family}\' '
            f'font-size="{fsize}" font-weight="700" fill="{col}" '
            f'transform="rotate({angle} {x} {y})">{html.escape(tok)}</text>'
        )

    parts.append("</svg>")
    return "".join(parts)


class CaptchaStore:
    """In-memory one-time SVG CAPTCHA store with Mainland CN (Chinese math) and Intl (alphanumeric) modes."""

    def __init__(self, ttl_secs: int = CAPTCHA_TTL_SECS) -> None:
        self._ttl = ttl_secs
        self._items: dict[str, dict[str, Any]] = {}

    def cleanup(self) -> int:
        now = time.time()
        expired = [k for k, v in self._items.items() if v["exp"] <= now]
        for k in expired:
            self._items.pop(k, None)
        if len(self._items) > MAX_ACTIVE_CAPTCHAS:
            oldest = sorted(self._items.items(), key=lambda kv: kv[1]["exp"])
            for k, _ in oldest[: len(self._items) - MAX_ACTIVE_CAPTCHAS]:
                self._items.pop(k, None)
                expired.append(k)
        return len(expired)

    def create(self, mode: str) -> dict[str, str]:
        if len(self._items) >= 200:
            self.cleanup()
        mode = "cn" if mode == "cn" else "intl"
        cid = secrets.token_urlsafe(16)
        if mode == "cn":
            op = secrets.choice(("加", "减", "乘"))
            if op == "加":
                a, b = _rand_int(1, 9), _rand_int(1, 9)
                ans = a + b
            elif op == "减":
                a = _rand_int(2, 9)
                b = _rand_int(1, a - 1)
                ans = a - b
            else:
                a, b = _rand_int(2, 9), _rand_int(2, 5)
                ans = a * b
            tokens = [_CN_NUM[a], op, _CN_NUM[b], "＝", "？"]
            answers = [x.upper() for x in _int_to_cn_words(ans)]
            svg = _build_svg(tokens, is_cn=True)
        else:
            code = "".join(secrets.choice(_INTL_ALPHABET) for _ in range(5))
            answers = [code.upper()]
            svg = _build_svg(list(code), is_cn=False)

        self._items[cid] = {
            "answers": answers,
            "mode": mode,
            "exp": time.time() + self._ttl,
        }
        return {"id": cid, "mode": mode, "svg": svg}

    def verify(self, captcha_id: str, user_input: str) -> bool:
        """One-time verification (always consumes captcha_id to prevent replay)."""
        cid = (captcha_id or "").strip()
        ans = (user_input or "").strip().upper()
        if not cid or not ans:
            if cid:
                self._items.pop(cid, None)
            return False
        rec = self._items.pop(cid, None)
        if not rec or rec["exp"] <= time.time():
            return False
        ans_b = ans.encode("utf-8")
        for expected in rec["answers"]:
            if hmac.compare_digest(ans_b, expected.encode("utf-8")):
                return True
        return False
