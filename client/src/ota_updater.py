"""LumiNoxe A/B Dual-Slot Safe Incremental Client OTA Auto-Updater (~150 KB).

Enables unattended remote Windows clients to upgrade minor versions (all Python
business logic in `src/*.py` + frontend plugins in `assets/web_overlay/*`) over
the existing WSS reverse tunnel with ZERO full 90MB reinstall, ZERO Sunshine
interruption, and zero-brick guarantees:

1. Path whitelist regex + per-file & payload SHA-256 verification.
2. Unpack into the inactive A/B slot (`<install_dir>/.ota/slot_a` or `slot_b`).
3. Pre-activation subprocess verification (`LumiNoxeClient.exe --self-test --ota-probe-dir <slot>`).
4. Atomic `state.json` switch to `pending_slot` -> idle seamless process restart
   (preserves Admin/SYSTEM token; NEVER stops SunshineService).
5. Startup auto-rollback: if a `pending_slot` fails to confirm health via Hub WSS
   within 2 boot attempts, `run.py` automatically rolls back to `prev_slot` or
   the built-in frozen binary.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable, Optional

OTA_SCHEMA = 1
OTA_PATCH_REV = 36
BUILD_DATE = "2026.12.17"

_MAX_BUNDLE_B64_BYTES = 2 * 1024 * 1024  # 2 MB compressed ceiling (typical ~150 KB)
_MAX_SINGLE_FILE_BYTES = 512 * 1024
_MAX_FILES = 96

_ALLOWED_PATH_RE = re.compile(
    r"^(?:src/(?:direct/)?[a-z_][a-z0-9_]{0,47}\.py|assets/web_overlay/[a-z0-9][a-z0-9_-]{0,47}\.(?:js|json))$"
)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _atomic_write_json(path: Path, obj: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(str(tmp), str(path))


def _read_state(ota_root: Path) -> dict[str, Any]:
    sp = ota_root / "state.json"
    if not sp.is_file():
        return {}
    try:
        d = json.loads(sp.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def get_effective_ota_rev(base_dir: Path, builtin_rev: int = OTA_PATCH_REV) -> int:
    """Return the highest active/confirmed OTA revision on this host."""
    env_dir = os.environ.get("LUMINOXE_OTA_DIR", "").strip()
    if env_dir:
        meta_p = Path(env_dir) / "ota_meta.json"
        if meta_p.is_file():
            try:
                r = int(json.loads(meta_p.read_text(encoding="utf-8")).get("ota_rev") or 0)
                if r > builtin_rev:
                    return r
            except Exception:
                pass
    st = _read_state(base_dir / ".ota")
    act = int(st.get("active_rev") or 0)
    pend = int(st.get("pending_rev") or 0) if st.get("pending_slot") else 0
    return max(int(builtin_rev), act, pend)


def select_boot_slot(base_dir: Path, builtin_rev: int = OTA_PATCH_REV) -> Optional[Path]:
    """Called at very start of `run.py` BEFORE importing `src.main`.

    Handles pending-slot boot trial counting and automatic rollback to `prev_slot`
    (or built-in frozen code) if a pending OTA update fails to confirm health twice.
    """
    ota_root = base_dir / ".ota"
    st = _read_state(ota_root)
    if not st:
        return None

    pending_slot = str(st.get("pending_slot") or "").strip()
    pending_rev = int(st.get("pending_rev") or 0)
    active_slot = str(st.get("active_slot") or "").strip()
    active_rev = int(st.get("active_rev") or 0)

    # 1. If a pending OTA slot is under trial, check boot-attempt counter
    if pending_slot in ("slot_a", "slot_b"):
        if pending_rev <= int(builtin_rev):
            # Full installer upgraded built-in binary past this OTA -> retire OTA cleanly
            st.update({"pending_slot": "", "pending_rev": 0, "pending_tries": 0})
            if active_rev <= int(builtin_rev):
                st.update({"active_slot": "", "active_rev": 0})
            try:
                _atomic_write_json(ota_root / "state.json", st)
            except Exception:
                pass
            return None

        tries = int(st.get("pending_tries") or 0) + 1
        cand_dir = ota_root / pending_slot
        if tries > 2 or not (cand_dir / "src" / "__init__.py").is_file():
            # AUTO-ROLLBACK: pending OTA failed twice or is corrupted -> revert to previous stable slot!
            prev_slot = str(st.get("prev_slot") or "").strip()
            prev_rev = int(st.get("prev_rev") or 0)
            st["last_rollback_rev"] = pending_rev
            st["last_rollback_at"] = int(time.time())
            st["pending_slot"] = ""
            st["pending_rev"] = 0
            st["pending_tries"] = 0
            if prev_slot in ("slot_a", "slot_b") and prev_rev > int(builtin_rev) and (ota_root / prev_slot / "src" / "__init__.py").is_file():
                st["active_slot"] = prev_slot
                st["active_rev"] = prev_rev
                try:
                    _atomic_write_json(ota_root / "state.json", st)
                except Exception:
                    pass
                return ota_root / prev_slot
            st["active_slot"] = ""
            st["active_rev"] = 0
            try:
                _atomic_write_json(ota_root / "state.json", st)
            except Exception:
                pass
            return None

        st["pending_tries"] = tries
        try:
            _atomic_write_json(ota_root / "state.json", st)
        except Exception:
            pass
        return cand_dir

    # 2. Normal confirmed active OTA slot
    if active_slot in ("slot_a", "slot_b") and active_rev > int(builtin_rev):
        slot_dir = ota_root / active_slot
        if (slot_dir / "src" / "__init__.py").is_file():
            return slot_dir

    return None


def confirm_ota_healthy(base_dir: Path, log: Optional[Callable[[str], None]] = None) -> bool:
    """Promote `pending_slot` -> `active_slot` once the client boots and connects to Hub cleanly."""
    ota_root = base_dir / ".ota"
    st = _read_state(ota_root)
    pending_slot = str(st.get("pending_slot") or "").strip()
    if pending_slot not in ("slot_a", "slot_b"):
        return False
    pending_rev = int(st.get("pending_rev") or 0)
    st["active_slot"] = pending_slot
    st["active_rev"] = pending_rev
    st["active_version"] = str(st.get("pending_version") or "")
    st["pending_slot"] = ""
    st["pending_rev"] = 0
    st["pending_tries"] = 0
    st["confirmed_at"] = int(time.time())
    try:
        _atomic_write_json(ota_root / "state.json", st)
        if log:
            log(f"[OTA升级] 新版本热更槽 {pending_slot} (ota_r{pending_rev}) 已通过联机健康校验并锁定生效")
        return True
    except Exception:
        return False


def _resolve_export_roots(base_dir: Path) -> tuple[Optional[Path], Optional[Path]]:
    """Find `(src_dir, web_overlay_dir)` to export a client OTA bundle from."""
    # 1. If currently running from an active OTA slot, export from it!
    env_dir = os.environ.get("LUMINOXE_OTA_DIR", "").strip()
    if env_dir:
        ed = Path(env_dir)
        if (ed / "src" / "__init__.py").is_file():
            ov = ed / "assets" / "web_overlay"
            return ed / "src", (ov if ov.is_dir() else None)

    # 2. Dev source tree (`client/src` + `client/assets/web_overlay`)
    here_src = Path(__file__).resolve().parent
    here_root = here_src.parent
    if (here_src / "__init__.py").is_file() and (here_src / "tunnel.py").is_file():
        ov = here_root / "assets" / "web_overlay"
        return here_src, (ov if ov.is_dir() else None)

    # 3. Frozen PyInstaller bundle (`_internal/assets/ota_seed/src` + `_internal/assets/web_overlay`)
    candidates = [
        base_dir / "_internal" / "assets",
        base_dir / "assets",
    ]
    meipass = getattr(sys, "_MEIPASS", "")
    if meipass:
        candidates.insert(0, Path(meipass) / "assets")
    for assets_root in candidates:
        seed_src = assets_root / "ota_seed" / "src"
        ov = assets_root / "web_overlay"
        if (seed_src / "__init__.py").is_file():
            return seed_src, (ov if ov.is_dir() else None)

    return None, None


def export_client_ota_bundle(
    base_dir: Path,
    client_version: str,
    ota_rev: Optional[int] = None,
    static_dir: Optional[Path] = None,
) -> Optional[dict[str, Any]]:
    """Build a compact (~150 KB) gzip+SHA-256 verified OTA patch bundle for same-account peer sync."""
    src_dir, ov_dir = _resolve_export_roots(base_dir)
    if src_dir is None:
        return None

    files_map: dict[str, str] = {}
    manifest_files: list[dict[str, Any]] = []

    for py_file in sorted(src_dir.glob("*.py")):
        rel = f"src/{py_file.name}"
        if not _ALLOWED_PATH_RE.match(rel):
            continue
        raw = py_file.read_bytes()
        if len(raw) > _MAX_SINGLE_FILE_BYTES:
            continue
        txt = raw.decode("utf-8").replace("\r\n", "\n")
        norm = txt.encode("utf-8")
        files_map[rel] = txt
        manifest_files.append({"path": rel, "size": len(norm), "sha256": _sha256_bytes(norm)})

    direct_src_dir = src_dir / "direct"
    if direct_src_dir.is_dir():
        for py_file in sorted(direct_src_dir.glob("*.py")):
            rel = f"src/direct/{py_file.name}"
            if not _ALLOWED_PATH_RE.match(rel):
                continue
            raw = py_file.read_bytes()
            if len(raw) > _MAX_SINGLE_FILE_BYTES:
                continue
            txt = raw.decode("utf-8").replace("\r\n", "\n")
            norm = txt.encode("utf-8")
            files_map[rel] = txt
            manifest_files.append({"path": rel, "size": len(norm), "sha256": _sha256_bytes(norm)})

    def _is_valid_lf_overlay_dir(cand: Path) -> bool:
        mf_path = cand / "manifest.json"
        if not mf_path.is_file():
            return False
        try:
            mf = json.loads(mf_path.read_bytes())
            mods = mf.get("modules")
            if not isinstance(mods, list) or not mods:
                return False
            for spec in mods:
                fname = str(spec.get("file") or "")
                fsha = str(spec.get("sha256") or "")
                fp = cand / fname
                if not fname or not fp.is_file():
                    return False
                if _sha256_bytes(fp.read_bytes().replace(b"\r", b"")) != fsha:
                    return False
            return True
        except Exception:
            return False

    # Prefer live static lp-overlay if valid LF-normalized hashes match, else bundled assets/web_overlay
    ov_source = ov_dir
    if static_dir is not None:
        live_ov = static_dir / "lp-overlay"
        if _is_valid_lf_overlay_dir(live_ov):
            ov_source = live_ov
    if ov_source is not None and ov_source.is_dir():
        for ov_file in sorted(ov_source.iterdir()):
            if not ov_file.is_file():
                continue
            rel = f"assets/web_overlay/{ov_file.name}"
            if not _ALLOWED_PATH_RE.match(rel):
                continue
            raw = ov_file.read_bytes()
            if len(raw) > _MAX_SINGLE_FILE_BYTES:
                continue
            txt = raw.decode("utf-8").replace("\r", "")
            norm = txt.encode("utf-8")
            files_map[rel] = txt
            manifest_files.append({"path": rel, "size": len(norm), "sha256": _sha256_bytes(norm)})

    if not any(m["path"] == "src/__init__.py" for m in manifest_files):
        return None

    eff_rev = int(ota_rev) if ota_rev is not None else get_effective_ota_rev(base_dir)
    raw_json = json.dumps(files_map, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    gz_bytes = gzip.compress(raw_json, compresslevel=6)
    payload_b64 = base64.b64encode(gz_bytes).decode("ascii")
    if len(payload_b64) > _MAX_BUNDLE_B64_BYTES:
        return None

    return {
        "schema": OTA_SCHEMA,
        "ota_rev": eff_rev,
        "client_version": str(client_version or ""),
        "compressed_size": len(gz_bytes),
        "payload_sha256": _sha256_bytes(gz_bytes),
        "files_manifest": manifest_files,
        "payload_gz_b64": payload_b64,
    }


def validate_client_ota_bundle(bundle: Any) -> tuple[bool, str, Optional[dict[str, str]]]:
    """Validate schema, path whitelist, gzip integrity, and per-file SHA-256 of an OTA bundle."""
    if not isinstance(bundle, dict):
        return False, "invalid_bundle_type", None
    try:
        schema = int(bundle.get("schema") or 0)
        rev = int(bundle.get("ota_rev") or 0)
    except Exception:
        return False, "invalid_meta", None
    if schema != OTA_SCHEMA:
        return False, f"unsupported_ota_schema_{schema}", None
    if rev <= 0 or rev > 1000000:
        return False, "ota_rev_out_of_range", None

    b64 = bundle.get("payload_gz_b64")
    expected_gz_sha = str(bundle.get("payload_sha256") or "").strip().lower()
    manifest = bundle.get("files_manifest")
    if not isinstance(b64, str) or not b64 or len(b64) > _MAX_BUNDLE_B64_BYTES:
        return False, "invalid_payload_size", None
    if not isinstance(manifest, list) or not manifest or len(manifest) > _MAX_FILES:
        return False, "invalid_manifest", None

    try:
        gz_bytes = base64.b64decode(b64.encode("ascii"), validate=True)
    except Exception:
        return False, "invalid_base64", None
    if expected_gz_sha and _sha256_bytes(gz_bytes) != expected_gz_sha:
        return False, "payload_sha256_mismatch", None

    try:
        files_map = json.loads(gzip.decompress(gz_bytes).decode("utf-8"))
    except Exception:
        return False, "payload_decompress_failed", None
    if not isinstance(files_map, dict):
        return False, "invalid_files_map", None

    seen_paths: set[str] = set()
    verified: dict[str, str] = {}
    for entry in manifest:
        if not isinstance(entry, dict):
            return False, "invalid_manifest_entry", None
        rel = str(entry.get("path") or "").strip()
        if not _ALLOWED_PATH_RE.match(rel) or rel in seen_paths:
            return False, f"disallowed_or_dup_path:{rel}", None
        seen_paths.add(rel)
        txt = files_map.get(rel)
        if not isinstance(txt, str):
            return False, f"missing_file:{rel}", None
        raw = txt.encode("utf-8")
        if len(raw) > _MAX_SINGLE_FILE_BYTES:
            return False, f"file_too_large:{rel}", None
        if _sha256_bytes(raw) != str(entry.get("sha256") or "").strip().lower():
            return False, f"sha256_mismatch:{rel}", None
        verified[rel] = txt

    if "src/__init__.py" not in verified or "src/tunnel.py" not in verified:
        return False, "missing_core_modules", None

    return True, "ok", verified


def _verify_slot_selftest(slot_dir: Path, base_dir: Path) -> tuple[bool, str]:
    """Run subprocess `--self-test --ota-probe-dir <slot_dir>` before allowing slot activation."""
    if os.name != "nt":
        import py_compile
        for pyf in list((slot_dir / "src").glob("*.py")) + list((slot_dir / "src" / "direct").glob("*.py")):
            try:
                py_compile.compile(str(pyf), doraise=True)
            except Exception as exc:
                return False, f"compile_failed:{pyf.name}:{exc}"
        return True, "py_compile_ok"

    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "--self-test", "--ota-probe-dir", str(slot_dir)]
    else:
        run_py = base_dir / "run.py"
        if not run_py.is_file():
            run_py = Path(__file__).resolve().parents[1] / "run.py"
        if not run_py.is_file():
            # Fallback compile check when running inside unit test temp dir without run.py
            import py_compile
            for pyf in list((slot_dir / "src").glob("*.py")) + list((slot_dir / "src" / "direct").glob("*.py")):
                try:
                    py_compile.compile(str(pyf), doraise=True)
                except Exception as exc:
                    return False, f"compile_failed:{pyf.name}:{exc}"
            return True, "py_compile_ok"
        cmd = [sys.executable, "-B", str(run_py), "--self-test", "--ota-probe-dir", str(slot_dir)]

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    try:
        cp = subprocess.run(
            cmd,
            cwd=str(base_dir),
            capture_output=True,
            timeout=20,
            creationflags=flags,
        )
        if cp.returncode == 0:
            return True, "selftest_ok"
        out_s = (cp.stdout or b"").decode("utf-8", errors="replace")
        err_s = (cp.stderr or b"").decode("utf-8", errors="replace")
        err = (err_s + " " + out_s).strip()[:200]
        return False, f"selftest_rc_{cp.returncode}:{err}"
    except Exception as exc:
        return False, f"selftest_exc:{exc}"


def stage_and_activate_ota_bundle(
    base_dir: Path,
    bundle: dict[str, Any],
    static_dir: Optional[Path] = None,
    builtin_rev: int = OTA_PATCH_REV,
    upgrade_only: bool = True,
    run_selftest: bool = True,
    log: Optional[Callable[[str], None]] = None,
) -> tuple[bool, str, int]:
    """Validate, unpack into the inactive A/B slot, verify via `--self-test`, and mark `pending_slot`.

    Returns `(applied, detail, resulting_rev)`.
    """
    ok, err, files_map = validate_client_ota_bundle(bundle)
    if not ok or files_map is None:
        return False, err, get_effective_ota_rev(base_dir, builtin_rev)

    incoming_rev = int(bundle["ota_rev"])
    cur_rev = get_effective_ota_rev(base_dir, builtin_rev)
    if upgrade_only and incoming_rev <= cur_rev:
        return False, "already_up_to_date", cur_rev

    ota_root = base_dir / ".ota"
    st = _read_state(ota_root)
    cur_slot = str(st.get("active_slot") or "").strip()
    target_slot = "slot_b" if cur_slot == "slot_a" else "slot_a"
    slot_dir = ota_root / target_slot
    staging_dir = ota_root / ".staging"

    # Unpack & pre-verify inside isolated `.staging` so a failed bundle NEVER clobbers slot_a / slot_b
    try:
        if staging_dir.exists():
            shutil.rmtree(staging_dir)
        for rel, content in files_map.items():
            dest = staging_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(content.encode("utf-8"))
        _atomic_write_json(
            staging_dir / "ota_meta.json",
            {
                "schema": OTA_SCHEMA,
                "ota_rev": incoming_rev,
                "client_version": str(bundle.get("client_version") or ""),
                "staged_at": int(time.time()),
            },
        )
    except Exception as exc:
        shutil.rmtree(staging_dir, ignore_errors=True)
        return False, f"unpack_failed:{exc}", cur_rev

    # Pre-activation self-test verification BEFORE touching target_slot!
    if run_selftest:
        st_ok, st_detail = _verify_slot_selftest(staging_dir, base_dir)
        if not st_ok:
            shutil.rmtree(staging_dir, ignore_errors=True)
            if log:
                log(f"[OTA升级] 新版本 ota_r{incoming_rev} 自检失败，已自动放弃切换: {st_detail}")
            return False, st_detail, cur_rev

    # Move verified staging directory into inactive slot
    try:
        if slot_dir.exists():
            shutil.rmtree(slot_dir)
        os.replace(str(staging_dir), str(slot_dir))
    except Exception as exc:
        shutil.rmtree(staging_dir, ignore_errors=True)
        return False, f"activate_move_failed:{exc}", cur_rev

    # Also apply bundled frontend web_overlay immediately if static_dir exists
    ov_dir = slot_dir / "assets" / "web_overlay"
    if static_dir is not None and ov_dir.is_dir() and (ov_dir / "manifest.json").is_file():
        try:
            from .overlay_bundle import seed_overlay_from_assets
            seed_overlay_from_assets(
                static_dir,
                ov_dir,
                client_version=str(bundle.get("client_version") or ""),
            )
        except Exception:
            pass

    # Atomically mark target_slot as pending_slot (retaining prev_slot for auto-rollback)
    new_state = dict(st)
    new_state.update(
        {
            "prev_slot": cur_slot,
            "prev_rev": int(st.get("active_rev") or 0),
            "pending_slot": target_slot,
            "pending_rev": incoming_rev,
            "pending_version": str(bundle.get("client_version") or ""),
            "pending_tries": 0,
            "staged_at": int(time.time()),
        }
    )
    _atomic_write_json(ota_root / "state.json", new_state)
    if log:
        log(
            f"[OTA升级] 增量更新包 ota_r{incoming_rev} (v{bundle.get('client_version', '')}, "
            f"{round(int(bundle.get('compressed_size') or 0) / 1024, 1)} KB) 已通过自检并写入 {target_slot}，等待空闲重启生效"
        )
    return True, "staged", incoming_rev


def restart_client_preserving_elevation(
    base_dir: Path,
    log: Optional[Callable[[str], None]] = None,
    direct: bool = False,
    extra_args: Optional[list[str]] = None,
) -> None:
    """Seamlessly respawn LumiNoxeClient with the newly staged OTA slot without stopping SunshineService.

    Preserves the current process token (Admin stays Admin; SYSTEM boot daemon respawns as SYSTEM).
    """
    if log:
        log("[OTA升级] 当前无活跃串流，正在平滑重启客户端以应用增量更新（Sunshine 服务不受影响）...")
    is_service_daemon = ("--service" in sys.argv) or ("--service-daemon" in sys.argv)
    if is_service_daemon:
        # LumiNoxeBootService / scheduled task daemon: spawn a fresh detached daemon copy & exit
        cmd = [sys.executable] + [a for a in sys.argv[1:] if a != "--ota-restarted"] + ["--ota-restarted"]
    elif getattr(sys, "frozen", False):
        drop = ("--ota-restarted", "--self-test", "--background", "--ota-reconnect-host", "--ota-reconnect-remote")
        keep_args = [a for a in sys.argv[1:] if a not in drop]
        if direct:
            cmd = [sys.executable] + keep_args + list(extra_args or []) + ["--ota-restarted"]
        else:
            cmd = [sys.executable] + keep_args + ["--background"] + list(extra_args or []) + ["--ota-restarted"]
    else:
        return  # Do not kill dev/test processes during unit tests

    try:
        DETACHED_PROCESS = 0x00000008
        CREATE_NEW_PROCESS_GROUP = 0x00000200
        subprocess.Popen(
            cmd,
            cwd=str(base_dir),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
        )
        time.sleep(0.4)
        os._exit(0)
    except Exception as exc:
        if log:
            log(f"[OTA升级] 平滑重启失败（将在下次手动重启时自动生效）: {exc}")
