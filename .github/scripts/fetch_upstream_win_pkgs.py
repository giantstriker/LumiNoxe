"""Fetch upstream Windows portable ZIP bundles into client/packages/ for CI builds."""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PKG_DIR = ROOT / "client" / "packages"

SUNSHINE_NAME = "Sunshine-Windows-AMD64-portable.zip"
MOONLIGHT_LOCAL_NAME = "moonlight-web-local-windows.zip"
MOONLIGHT_NAME = "moonlight-web-x86_64-pc-windows-gnu.zip"


def _headers(accept: str) -> dict[str, str]:
    hdrs = {"Accept": accept, "User-Agent": "LumiNoxe-CI/1.0"}
    tok = os.environ.get("GITHUB_TOKEN", "").strip()
    if tok:
        hdrs["Authorization"] = f"Bearer {tok}"
    return hdrs


def _get_json(url: str) -> object:
    req = urllib.request.Request(url, headers=_headers("application/vnd.github+json"))
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _download_file(url: str, dest: Path, expected_member: str) -> None:
    tmp = dest.with_suffix(".zip.part")
    req = urllib.request.Request(url, headers=_headers("application/octet-stream"))
    with urllib.request.urlopen(req, timeout=300) as resp, tmp.open("wb") as out:
        while True:
            chunk = resp.read(256 * 1024)
            if not chunk:
                break
            out.write(chunk)
    with zipfile.ZipFile(tmp, "r") as zf:
        names = [n.lower() for n in zf.namelist()]
        if not any(n.endswith(expected_member.lower()) for n in names):
            raise RuntimeError(f"{dest.name} missing expected entry: {expected_member}")
    os.replace(tmp, dest)


def _find_sunshine_url() -> str:
    override = os.environ.get("SUNSHINE_PORTABLE_URL", "").strip()
    if override:
        return override
    releases = _get_json("https://api.github.com/repos/AlkaidLab/foundation-sunshine/releases?per_page=15")
    if not isinstance(releases, list):
        raise RuntimeError("Unexpected GitHub API response for AlkaidLab/foundation-sunshine")
    preferred = sorted(
        releases,
        key=lambda r: (0 if str(r.get("tag_name", "")).startswith("v2026.1202.61647") else 1),
    )
    for rel in preferred:
        for asset in rel.get("assets") or []:
            name = str(asset.get("name", ""))
            low = name.lower()
            if name == SUNSHINE_NAME or ("sunshine" in low and "windows" in low and "portable" in low and low.endswith(".zip")):
                return str(asset["browser_download_url"])
    raise RuntimeError(f"Could not locate {SUNSHINE_NAME} in AlkaidLab/foundation-sunshine releases")


def _find_moonlight_url() -> str:
    override = os.environ.get("MOONLIGHT_WEB_URL", "").strip()
    if override:
        return override
    try:
        rel = _get_json("https://api.github.com/repos/MrCreativ3001/moonlight-web-stream/releases/tags/v3.1.0")
        if isinstance(rel, dict):
            for asset in rel.get("assets") or []:
                name = str(asset.get("name", ""))
                if name == MOONLIGHT_NAME or ("windows" in name.lower() and name.lower().endswith(".zip")):
                    return str(asset["browser_download_url"])
    except urllib.error.URLError:
        pass
    return f"https://github.com/MrCreativ3001/moonlight-web-stream/releases/download/v3.1.0/{MOONLIGHT_NAME}"


def main() -> int:
    PKG_DIR.mkdir(parents=True, exist_ok=True)
    local_mw = PKG_DIR / MOONLIGHT_LOCAL_NAME
    targets: list[tuple[Path, object, str]] = []
    if local_mw.is_file() and local_mw.stat().st_size > 1_000_000:
        print(f"[build hit] {local_mw.name} ({local_mw.stat().st_size} bytes)")
    else:
        targets.append((PKG_DIR / MOONLIGHT_NAME, _find_moonlight_url, "web-server.exe"))
    targets.append((PKG_DIR / SUNSHINE_NAME, _find_sunshine_url, "sunshine.exe"))
    for dest, url_fn, member in targets:
        if dest.is_file() and dest.stat().st_size > 1_000_000:
            print(f"[cache hit] {dest.name} ({dest.stat().st_size} bytes)")
            continue
        url = url_fn()
        print(f"[download] {dest.name} <- {url}")
        _download_file(url, dest, member)
        print(f"[ok] {dest.name} ({dest.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
