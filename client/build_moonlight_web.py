"""Build and package unmodified upstream MrCreativ3001/moonlight-web-stream for LumiNoxe.

This script clones upstream `moonlight-web-stream` cleanly without applying source-tree
patches, verifies `git status --porcelain` is clean, compiles the web frontend + Rust
server when the local toolchain (`git`, `node`/`npm`, `cargo`/`rustc`, `wasm32-unknown-unknown`,
`wasm-bindgen`) is available, and outputs `client/packages/moonlight-web-local-windows.zip`
using the `package/web-server.exe` + `package/static/` layout expected by LumiNoxe.

All LumiNoxe runtime enhancements (WebCodecs recovery, canvas anti-flicker, 4:4:4 guard,
AudioContext auto-resume, Trickle ICE acceleration, gamepad auto-type, and control bridge)
are applied dynamically via the external `client/assets/web_overlay/mw_wrapper.js` wrapper
without mutating upstream JS/Rust sources.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import zipfile

UPSTREAM_REPO = "https://github.com/MrCreativ3001/moonlight-web-stream.git"
DEFAULT_REF = "v3.1.0"

CLIENT_DIR = Path(__file__).resolve().parent
BUILD_SRC_DIR = CLIENT_DIR / "build" / "mw-upstream-src"
OUT_ZIP = CLIENT_DIR / "packages" / "moonlight-web-local-windows.zip"


def _resolve_tool(name: str, extra_paths: tuple[str, ...] = ()) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    for raw in extra_paths:
        p = Path(os.path.expandvars(raw))
        if p.is_file():
            return str(p)
    return None


def check_toolchain() -> dict[str, str | None]:
    node = _resolve_tool(
        "node",
        (
            r"%ProgramFiles%\nodejs\node.exe",
            r"%USERPROFILE%\.workbuddy\binaries\node\versions\22.23.4-6\node.exe",
        ),
    )
    npm = None
    if node:
        cand_npm = Path(node).with_name("npm.cmd" if os.name == "nt" else "npm")
        if cand_npm.is_file():
            npm = str(cand_npm)
    npm = npm or _resolve_tool("npm")
    cargo = _resolve_tool("cargo", (r"%USERPROFILE%\.cargo\bin\cargo.exe",))
    rustc = _resolve_tool("rustc", (r"%USERPROFILE%\.cargo\bin\rustc.exe",))
    rustup = _resolve_tool("rustup", (r"%USERPROFILE%\.cargo\bin\rustup.exe",))
    wasm_bindgen = _resolve_tool("wasm-bindgen", (r"%USERPROFILE%\.cargo\bin\wasm-bindgen.exe",))
    git = _resolve_tool("git", (r"%ProgramFiles%\Git\cmd\git.exe",))

    has_wasm32 = False
    if rustup:
        try:
            r = subprocess.run(
                [rustup, "target", "list", "--installed"],
                capture_output=True,
                text=True,
                timeout=15,
            )
            has_wasm32 = "wasm32-unknown-unknown" in (r.stdout or "")
        except Exception:
            has_wasm32 = False

    return {
        "git": git,
        "node": node,
        "npm": npm,
        "cargo": cargo,
        "rustc": rustc,
        "rustup": rustup,
        "wasm_bindgen": wasm_bindgen,
        "wasm32_target": "installed" if has_wasm32 else None,
    }


def _detect_proxy(cli_proxy: str | None) -> str:
    if cli_proxy is not None:
        return cli_proxy.strip()
    env_p = os.environ.get("LUMINOXE_GIT_PROXY", "").strip()
    if env_p:
        return env_p
    try:
        with socket.create_connection(("127.0.0.1", 7687), timeout=0.4):
            return "http://127.0.0.1:7687"
    except OSError:
        return ""


def _git_cmd(git_exe: str, proxy: str, *args: str) -> list[str]:
    cmd = [git_exe]
    if proxy:
        cmd.extend(["-c", f"http.proxy={proxy}", "-c", f"https.proxy={proxy}"])
    cmd.extend(args)
    return cmd


def _run(cmd: list[str], cwd: Path | None = None, env: dict[str, str] | None = None) -> None:
    print(f"+ {' '.join(cmd)}", flush=True)
    proc = subprocess.run(cmd, cwd=str(cwd) if cwd else None, env=env)
    if proc.returncode != 0:
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd)}")


def sync_unmodified_upstream(git_exe: str, ref: str, src_dir: Path, proxy: str) -> None:
    if src_dir.exists() and (src_dir / ".git").is_dir():
        _run(_git_cmd(git_exe, proxy, "fetch", "--depth", "1", "origin", ref), cwd=src_dir)
        _run([git_exe, "checkout", "--force", "FETCH_HEAD"], cwd=src_dir)
        _run(_git_cmd(git_exe, proxy, "submodule", "update", "--init", "--recursive", "--depth", "1"), cwd=src_dir)
        _run([git_exe, "clean", "-fdx"], cwd=src_dir)
    else:
        if src_dir.exists():
            shutil.rmtree(src_dir)
        src_dir.parent.mkdir(parents=True, exist_ok=True)
        _run(
            _git_cmd(
                git_exe,
                proxy,
                "clone",
                "--depth",
                "1",
                "--recursive",
                "--shallow-submodules",
                "--branch",
                ref,
                UPSTREAM_REPO,
                str(src_dir),
            )
        )
    st = subprocess.run(
        [git_exe, "status", "--porcelain"],
        cwd=str(src_dir),
        capture_output=True,
        text=True,
        check=True,
    )
    if (st.stdout or "").strip():
        raise RuntimeError(f"Upstream checkout {src_dir} is dirty:\n{st.stdout}")
    print(f"[ok] Unmodified upstream ready at {src_dir} ({ref})", flush=True)


def package_build_output(src_dir: Path, out_zip: Path, target_triple: str = "") -> Path:
    exe_cands = []
    if target_triple:
        exe_cands.append(src_dir / "target" / target_triple / "release" / "web-server.exe")
    exe_cands.append(src_dir / "target" / "release" / "web-server.exe")
    exe_path = next((p for p in exe_cands if p.is_file()), None)
    dist_dir = src_dir / "dist"
    if exe_path is None:
        raise FileNotFoundError(f"web-server.exe not found in {[str(p) for p in exe_cands]}")
    if not (dist_dir / "stream.html").is_file() or not (dist_dir / "index.html").is_file():
        raise FileNotFoundError(f"Frontend build output missing in {dist_dir}")

    out_zip.parent.mkdir(parents=True, exist_ok=True)
    tmp_zip = out_zip.with_suffix(".zip.part")
    if tmp_zip.exists():
        tmp_zip.unlink()
    count = 0
    with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.write(exe_path, "package/web-server.exe")
        count += 1
        for p in sorted(dist_dir.rglob("*")):
            if p.is_file():
                rel = p.relative_to(dist_dir).as_posix()
                zf.write(p, f"package/static/{rel}")
                count += 1
    os.replace(tmp_zip, out_zip)
    print(f"[ok] Packaged clean upstream -> {out_zip} ({count} files)", flush=True)
    return out_zip


def build_upstream(ref: str, src_dir: Path, out_zip: Path, proxy: str, target_triple: str = "") -> Path:
    tools = check_toolchain()
    missing = [k for k in ("git", "node", "npm", "cargo", "rustc", "wasm32_target") if not tools.get(k)]
    if missing:
        raise RuntimeError(
            "Missing native build prerequisites for MrCreativ3001/moonlight-web-stream: "
            + ", ".join(missing)
            + ". Install Rust (with wasm32-unknown-unknown + wasm-bindgen-cli) and Node.js 22+, "
            + "or build via GitHub Actions CI."
        )
    sync_unmodified_upstream(str(tools["git"]), ref, src_dir, proxy)

    env = os.environ.copy()
    path_parts = [p for p in (str(Path(str(tools["node"])).parent), str(Path(str(tools["cargo"])).parent)) if p]
    if path_parts:
        env["PATH"] = os.pathsep.join(path_parts) + os.pathsep + env.get("PATH", "")

    _run([str(tools["npm"]), "ci"], cwd=src_dir, env=env)
    _run([str(tools["npm"]), "run", "build"], cwd=src_dir, env=env)

    cargo_cmd = [str(tools["cargo"]), "build", "--locked", "--release"]
    if target_triple:
        cargo_cmd.extend(["--target", target_triple])
    _run(cargo_cmd, cwd=src_dir, env=env)

    return package_build_output(src_dir, out_zip, target_triple=target_triple)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build unmodified upstream moonlight-web-stream package.")
    parser.add_argument("--ref", default=DEFAULT_REF, help=f"Upstream git tag/branch/commit (default: {DEFAULT_REF})")
    parser.add_argument("--src-dir", type=Path, default=BUILD_SRC_DIR, help="Staging clone directory")
    parser.add_argument("--out", type=Path, default=OUT_ZIP, help="Output Windows package ZIP path")
    parser.add_argument("--proxy", default=None, help="HTTP/HTTPS proxy URL (auto-detects 127.0.0.1:7687 if empty)")
    parser.add_argument("--target", default="", help="Optional Rust target triple (e.g. x86_64-pc-windows-gnu)")
    parser.add_argument("--check", action="store_true", help="Inspect toolchain availability and exit")
    parser.add_argument("--sync-only", action="store_true", help="Clone/verify clean upstream without compiling")
    args = parser.parse_args(argv)

    proxy = _detect_proxy(args.proxy)
    tools = check_toolchain()
    if args.check:
        for k, v in tools.items():
            print(f"  {k:14s}: {v or 'MISSING'}")
        return 0 if all(tools.get(k) for k in ("git", "node", "npm", "cargo", "rustc")) else 2

    if args.sync_only:
        if not tools.get("git"):
            print("[error] git not found", file=sys.stderr)
            return 2
        sync_unmodified_upstream(str(tools["git"]), args.ref, args.src_dir, proxy)
        return 0

    try:
        build_upstream(args.ref, args.src_dir, args.out, proxy, target_triple=args.target)
        return 0
    except Exception as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
