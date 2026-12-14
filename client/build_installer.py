"""
Zero-external-compiler installer builder for LumiNoxe Client.
Requires ONLY Python stdlib + PyInstaller (no Inno Setup, NSIS, WiX, or 7-Zip).

Pipeline:
  1. Build LumiNoxeClient (--onedir) into build/onedir/LumiNoxeClient/
  2. Pre-extract portable Sunshine & moonlight-web into .runtime/ inside the onedir folder
  3. Pack the entire onedir folder into build/payload.zip
  4. Build single-file GUI installer dist/LumiNoxe-Setup.exe (preserving any existing user config in dist/)
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

CLIENT_DIR = Path(__file__).resolve().parent
BUILD_DIR = CLIENT_DIR / "build"
ONEDIR_DIST = BUILD_DIR / "onedir"
APP_STAGE = ONEDIR_DIST / "LumiNoxeClient"
PAYLOAD_ZIP = BUILD_DIR / "payload.zip"
DIST_DIR = CLIENT_DIR / "dist"
PKG_SUNSHINE = CLIENT_DIR / "packages" / "Sunshine-Windows-AMD64-portable.zip"
PKG_MOONLIGHT = CLIENT_DIR / "packages" / "moonlight-web-v3.0.2-windows.zip"


def run_step(cmd: list[str], label: str) -> None:
    print(f"\n==> {label}")
    print("    " + " ".join(cmd))
    t0 = time.perf_counter()
    res = subprocess.run(cmd, cwd=str(CLIENT_DIR))
    if res.returncode != 0:
        raise RuntimeError(f"{label} failed with exit code {res.returncode}")
    print(f"    OK ({time.perf_counter() - t0:.1f}s)")


def main() -> int:
    t_total = time.perf_counter()

    for pkg in (PKG_SUNSHINE, PKG_MOONLIGHT):
        if not pkg.exists():
            print(f"[ERROR] Missing package: {pkg}")
            return 1

    # Step 1: Build --onedir LumiNoxeClient
    if ONEDIR_DIST.exists():
        shutil.rmtree(ONEDIR_DIST, ignore_errors=True)
    run_step(
        [
            sys.executable, "-m", "PyInstaller",
            "--noconfirm",
            "--distpath", str(ONEDIR_DIST),
            "--workpath", str(BUILD_DIR / "work_client"),
            str(CLIENT_DIR / "LumiNoxeClient.spec"),
        ],
        "Step 1/4: Building --onedir LumiNoxeClient",
    )

    # Step 2: Pre-extract Sunshine & moonlight-web into .runtime/ so installed client launches instantly
    print("\n==> Step 2/4: Pre-extracting portable Sunshine & moonlight-web into .runtime/")
    t0 = time.perf_counter()
    rt = APP_STAGE / ".runtime"
    sun_dir = rt / "sunshine"
    mw_dir = rt / "moonlight-web"
    sun_dir.mkdir(parents=True, exist_ok=True)
    mw_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(PKG_SUNSHINE, "r") as zf:
        zf.extractall(sun_dir)
    with zipfile.ZipFile(PKG_MOONLIGHT, "r") as zf:
        zf.extractall(mw_dir)
    assert (sun_dir / "sunshine.exe").exists(), "sunshine.exe missing after extract"
    assert (mw_dir / "package" / "web-server.exe").exists(), "web-server.exe missing after extract"

    # Copy LumiNoxe LICENSE/NOTICE/THIRD_PARTY_LICENSES (EN + _cn) into installed root for GPL-3.0 compliance
    repo_root = CLIENT_DIR.parent
    for doc_name in (
        "LICENSE",
        "LICENSE_cn.md",
        "NOTICE",
        "NOTICE_cn.md",
        "THIRD_PARTY_LICENSES.md",
        "THIRD_PARTY_LICENSES_cn.md",
    ):
        doc_src = repo_root / doc_name
        if doc_src.exists():
            shutil.copy2(doc_src, APP_STAGE / doc_name)

    # Pre-embed LumiNoxe Anti-QoS Defaults, Stats HUD & Mobile Touch Controls directly into moonlight-web/package/static
    overlay_src = CLIENT_DIR / "assets" / "web_overlay"
    static_dir = mw_dir / "package" / "static"
    stream_html = static_dir / "stream.html"
    index_html = static_dir / "index.html"
    if overlay_src.is_dir() and stream_html.exists():
        out_dir = static_dir / "lp-overlay"
        out_dir.mkdir(parents=True, exist_ok=True)
        for fname in ("qos_defaults.js", "stats_hud.js", "touch_controls.js"):
            if (overlay_src / fname).exists():
                shutil.copy2(overlay_src / fname, out_dir / fname)
        import re
        tag_re = r'<script\s+src="\./lp-overlay/(?:qos_defaults|stats_hud|touch_controls)\.js(?:\?[^"]*)?"\s*></script>'
        from src.installer import patch_moonlight_js_checked

        if index_html.exists():
            itxt = index_html.read_text(encoding="utf-8", errors="ignore")
            itxt = re.sub(tag_re, "", itxt)
            itag = '<script src="./lp-overlay/qos_defaults.js?v=29"></script>'
            itxt = itxt.replace("</head>", itag + "</head>", 1) if "</head>" in itxt else (itag + itxt)
            index_html.write_text(itxt, encoding="utf-8")
        htxt = stream_html.read_text(encoding="utf-8", errors="ignore")
        htxt = re.sub(tag_re, "", htxt)
        tags = (
            '<script src="./lp-overlay/qos_defaults.js?v=29"></script>'
            '<script src="./lp-overlay/stats_hud.js?v=29"></script>'
            '<script src="./lp-overlay/touch_controls.js?v=29"></script>'
        )
        htxt = htxt.replace("</head>", tags + "</head>", 1) if "</head>" in htxt else (tags + htxt)
        stream_html.write_text(htxt, encoding="utf-8")
        for js_name in ("stream.js", "478.js"):
            jp = static_dir / js_name
            if not jp.exists():
                raise RuntimeError(f"Expected upstream JS file missing during build: {jp}")
            jt = jp.read_text(encoding="utf-8", errors="ignore")
            patched_jt, _ = patch_moonlight_js_checked(jt, js_name, strict=True)
            if patched_jt != jt:
                jp.write_text(patched_jt, encoding="utf-8")
    print(f"    OK ({time.perf_counter() - t0:.1f}s)")

    # Step 3: Zip entire pre-extracted app folder into build/payload.zip
    print("\n==> Step 3/4: Compressing payload.zip")
    t0 = time.perf_counter()
    if PAYLOAD_ZIP.exists():
        PAYLOAD_ZIP.unlink()
    file_count = 0
    with zipfile.ZipFile(PAYLOAD_ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for root, _dirs, files in os.walk(APP_STAGE):
            for fname in files:
                fpath = Path(root) / fname
                arcname = fpath.relative_to(APP_STAGE).as_posix()
                zf.write(fpath, arcname)
                file_count += 1
    mb = PAYLOAD_ZIP.stat().st_size / (1024 * 1024)
    print(f"    OK: {file_count} files -> {PAYLOAD_ZIP.name} ({mb:.2f} MB) in {time.perf_counter() - t0:.1f}s")

    # Step 4: Build single-file LumiNoxe-Setup.exe via temp dist dir to avoid transient Explorer/AV WinError 32
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    tmp_dist = BUILD_DIR / "dist_setup_tmp"
    if tmp_dist.exists():
        shutil.rmtree(tmp_dist, ignore_errors=True)
    run_step(
        [
            sys.executable, "-m", "PyInstaller",
            "--noconfirm",
            "--distpath", str(tmp_dist),
            "--workpath", str(BUILD_DIR / "work_setup"),
            str(CLIENT_DIR / "LumiNoxeSetup.spec"),
        ],
        "Step 4/4: Building LumiNoxe-Setup.exe",
    )

    built_exe = tmp_dist / "LumiNoxe-Setup.exe"
    out_exe = DIST_DIR / "LumiNoxe-Setup.exe"
    for stale in DIST_DIR.glob("LumiNoxe-Setup.exe.old*"):
        try:
            stale.unlink()
        except Exception:
            pass
    try:
        os.replace(built_exe, out_exe)
    except PermissionError:
        # If an old LumiNoxe-Setup.exe window is still open, rename it aside (Windows allows renaming running EXEs)
        aside = DIST_DIR / f"LumiNoxe-Setup.exe.old.{int(time.time())}"
        if out_exe.exists():
            out_exe.rename(aside)
        os.replace(built_exe, out_exe)
    shutil.rmtree(tmp_dist, ignore_errors=True)
    out_mb = out_exe.stat().st_size / (1024 * 1024)
    print(f"\n[DONE] Built {out_exe} ({out_mb:.2f} MB) in {time.perf_counter() - t_total:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
