"""Modular Web Overlay bundle manager for LumiNoxe client & same-account peer sync."""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any, Callable

OVERLAY_REV = 118
PLUGIN_SCHEMA = 2

_SAFE_PLUGIN_FILE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}\.js$")
_VALID_SCOPES = frozenset(("all", "index", "stream"))
_MAX_PLUGIN_COUNT = 32
_MAX_BUNDLE_BYTES = 3 * 1024 * 1024

# Default built-in frontend plugins (ordered by <script> load sequence inside HTML <head>).
# Future plugins only need to be added here / manifest.json — no Python server allowlist changes needed!
MODULE_SPECS: tuple[dict[str, Any], ...] = (
    {"id": "mw_wrapper", "file": "mw_wrapper.js", "scope": "all", "core": True, "order": 3},
    {"id": "direct_shim", "file": "direct_shim.js", "scope": "all", "core": True, "order": 5},
    {"id": "plugin_core", "file": "plugin_core.js", "scope": "all", "core": True, "order": 10},
    {"id": "qos_defaults", "file": "qos_defaults.js", "scope": "all", "core": True, "order": 20},
    {"id": "sunshine_sync", "file": "sunshine_sync.js", "scope": "index", "core": False, "order": 30},
    {"id": "stats_hud", "file": "stats_hud.js", "scope": "stream", "core": False, "order": 40},
    {"id": "cursor_hide", "file": "cursor_hide.js", "scope": "stream", "core": False, "order": 50},
    {"id": "game_mode", "file": "game_mode.js", "scope": "stream", "core": False, "order": 60},
    {"id": "gyro_motion", "file": "gyro_motion.js", "scope": "stream", "core": False, "order": 70},
    {"id": "touch_controls", "file": "touch_controls.js", "scope": "stream", "core": False, "order": 80},
)

ALLOWED_MODULE_FILES: frozenset[str] = frozenset(m["file"] for m in MODULE_SPECS)

_TAG_RE = re.compile(
    r'<script\s+data-lp-meta="1">.*?</script>'
    r'|<script\s+src="\./lp-overlay/[a-z0-9][a-z0-9_-]{0,47}\.js(?:\?[^"]*)?"\s*></script>',
    re.DOTALL,
)


def is_safe_plugin_filename(fname: str) -> bool:
    return bool(isinstance(fname, str) and _SAFE_PLUGIN_FILE_RE.match(fname))


def resolve_moonlight_static_dir(base_dir: Path) -> Path:
    """Locate moonlight-web's active static/ directory (supports both package/static and static layouts)."""
    mw_root = base_dir / ".runtime" / "moonlight-web"
    for cand in (mw_root / "package" / "static", mw_root / "static"):
        if (cand / "stream.html").is_file():
            return cand
    if mw_root.is_dir():
        for hit in mw_root.rglob("stream.html"):
            if hit.is_file():
                return hit.parent
    return mw_root / "package" / "static"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_manifest_dict(
    overlay_dir: Path,
    *,
    overlay_rev: int = OVERLAY_REV,
    client_version: str = "",
) -> dict[str, Any]:
    modules: list[dict[str, Any]] = []
    for spec in MODULE_SPECS:
        p = overlay_dir / spec["file"]
        if not p.is_file():
            continue
        raw = p.read_bytes()
        modules.append(
            {
                "id": spec["id"],
                "file": spec["file"],
                "scope": spec["scope"],
                "core": bool(spec.get("core", False)),
                "order": int(spec.get("order", 100)),
                "size": len(raw),
                "sha256": sha256_bytes(raw),
            }
        )
    return {
        "schema": PLUGIN_SCHEMA,
        "overlay_rev": int(overlay_rev),
        "client_version": str(client_version or ""),
        "modules": modules,
    }


def read_installed_manifest(static_dir: Path) -> dict[str, Any]:
    mf = static_dir / "lp-overlay" / "manifest.json"
    if not mf.is_file():
        return {}
    try:
        data = json.loads(mf.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def get_installed_overlay_rev(static_dir: Path) -> int:
    mf = read_installed_manifest(static_dir)
    try:
        return int(mf.get("overlay_rev") or 0)
    except Exception:
        return 0


def export_overlay_bundle(static_dir: Path, client_version: str = "") -> dict[str, Any] | None:
    """Export current installed lp-overlay/ directory as a verified JSON-serializable plugin bundle."""
    ov_dir = static_dir / "lp-overlay"
    if not ov_dir.is_dir():
        return None
    mf = read_installed_manifest(static_dir)
    rev = int(mf.get("overlay_rev") or 0)
    if rev <= 0:
        return None
    mf_mods = mf.get("modules") if isinstance(mf.get("modules"), list) and mf.get("modules") else list(MODULE_SPECS)
    files: dict[str, str] = {}
    modules: list[dict[str, Any]] = []
    for idx, spec in enumerate(mf_mods):
        if not isinstance(spec, dict):
            return None
        fname = str(spec.get("file") or "")
        scope = str(spec.get("scope") or "stream")
        if not is_safe_plugin_filename(fname) or scope not in _VALID_SCOPES:
            return None
        p = ov_dir / fname
        if not p.is_file():
            return None
        raw = p.read_bytes()
        files[fname] = raw.decode("utf-8")
        modules.append(
            {
                "id": str(spec.get("id") or fname[:-3]),
                "file": fname,
                "scope": scope,
                "core": bool(spec.get("core", False)),
                "order": int(spec.get("order", (idx + 1) * 10)),
                "size": len(raw),
                "sha256": sha256_bytes(raw),
            }
        )
    if not modules:
        return None
    return {
        "schema": PLUGIN_SCHEMA,
        "overlay_rev": rev,
        "client_version": str(client_version or mf.get("client_version") or ""),
        "modules": modules,
        "files": files,
    }


def validate_overlay_bundle(bundle: Any) -> tuple[bool, str]:
    if not isinstance(bundle, dict):
        return False, "bundle must be dict"
    try:
        rev = int(bundle.get("overlay_rev") or 0)
    except Exception:
        return False, "invalid overlay_rev"
    if rev <= 0 or rev > 1_000_000:
        return False, "overlay_rev out of range"
    files = bundle.get("files")
    modules = bundle.get("modules")
    if not isinstance(files, dict) or not isinstance(modules, list) or not modules:
        return False, "missing files/modules"
    if len(modules) > _MAX_PLUGIN_COUNT:
        return False, "too many plugin modules"
    seen: set[str] = set()
    total_bytes = 0
    for m in modules:
        if not isinstance(m, dict):
            return False, "invalid module entry"
        fname = str(m.get("file") or "")
        scope = str(m.get("scope") or "")
        if not is_safe_plugin_filename(fname) or fname in seen:
            return False, f"disallowed module file: {fname}"
        if scope not in _VALID_SCOPES:
            return False, f"invalid scope for {fname}: {scope}"
        content = files.get(fname)
        if not isinstance(content, str) or not content.strip():
            return False, f"missing module content: {fname}"
        raw = content.encode("utf-8")
        total_bytes += len(raw)
        if total_bytes > _MAX_BUNDLE_BYTES:
            return False, "bundle exceeds 3MB limit"
        expected_sha = str(m.get("sha256") or "").lower()
        actual_sha = sha256_bytes(raw)
        if not expected_sha or expected_sha != actual_sha:
            return False, f"sha256 mismatch for {fname}"
        seen.add(fname)
    if "qos_defaults.js" not in seen:
        return False, "incomplete bundle, missing core qos_defaults.js"
    return True, "ok"


def _atomic_write_text(target: Path, text: str) -> None:
    import time
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_bytes(text.encode("utf-8"))
    for attempt in range(5):
        try:
            os.replace(tmp, target)
            return
        except PermissionError:
            if attempt >= 4:
                raise
            time.sleep(0.05 * (attempt + 1))


def patch_html_overlay_tags(
    static_dir: Path,
    *,
    overlay_rev: int,
    client_version: str = "",
    modules: list[dict[str, Any]] | None = None,
) -> None:
    ver_json = json.dumps(str(client_version or ""), ensure_ascii=False)
    mod_list = list(modules) if modules else list(MODULE_SPECS)
    mod_list.sort(key=lambda m: int(m.get("order", 100)))
    meta_mods = [
        {
            "id": str(m.get("id") or m["file"][:-3]),
            "file": str(m["file"]),
            "scope": str(m["scope"]),
            "core": bool(m.get("core", False)),
            "sig": str(m.get("sha256") or "")[:4],
            "size": int(m.get("size") or 0),
        }
        for m in mod_list
    ]
    meta_tag = (
        f'<script data-lp-meta="1">'
        f'window.__LP_CLIENT_VERSION__={ver_json};'
        f'window.__LP_OVERLAY_REV__={int(overlay_rev)};'
        f'window.__LP_PLUGIN_MANIFEST__={json.dumps(meta_mods, ensure_ascii=False)};'
        f'</script>'
    )

    index_html = static_dir / "index.html"
    if index_html.is_file():
        idx_txt = _TAG_RE.sub("", index_html.read_text(encoding="utf-8", errors="ignore"))
        idx_tags = meta_tag + "".join(
            f'<script src="./lp-overlay/{m["file"]}?v={int(overlay_rev)}"></script>'
            for m in mod_list
            if m["scope"] in ("all", "index")
        )
        idx_txt = idx_txt.replace("</head>", idx_tags + "</head>", 1) if "</head>" in idx_txt else (idx_tags + idx_txt)
        _atomic_write_text(index_html, idx_txt)

    stream_html = static_dir / "stream.html"
    if stream_html.is_file():
        st_txt = _TAG_RE.sub("", stream_html.read_text(encoding="utf-8", errors="ignore"))
        st_tags = meta_tag + "".join(
            f'<script src="./lp-overlay/{m["file"]}?v={int(overlay_rev)}"></script>'
            for m in mod_list
            if m["scope"] in ("all", "stream")
        )
        st_txt = st_txt.replace("</head>", st_tags + "</head>", 1) if "</head>" in st_txt else (st_tags + st_txt)
        _atomic_write_text(stream_html, st_txt)


def apply_overlay_bundle(
    static_dir: Path,
    bundle: dict[str, Any],
    *,
    local_client_version: str = "",
    upgrade_only: bool = True,
    log: Callable[[str], None] | None = None,
) -> tuple[bool, str, int]:
    """Validate and atomically apply a manifest-driven plugin bundle to static_dir/lp-overlay."""
    ok, err = validate_overlay_bundle(bundle)
    if not ok:
        return False, err, get_installed_overlay_rev(static_dir)

    incoming_rev = int(bundle["overlay_rev"])
    cur_rev = get_installed_overlay_rev(static_dir)
    if upgrade_only and incoming_rev <= cur_rev:
        return False, f"already at r{cur_rev} (>= r{incoming_rev})", cur_rev

    out_dir = static_dir / "lp-overlay"
    out_dir.mkdir(parents=True, exist_ok=True)
    files: dict[str, str] = bundle["files"]
    mod_list: list[dict[str, Any]] = list(bundle["modules"])
    keep_names: set[str] = set()
    for m in mod_list:
        fname = str(m["file"])
        _atomic_write_text(out_dir / fname, files[fname])
        keep_names.add(fname)
    # Remove any retired plugin JS files no longer in the manifest
    for old_js in out_dir.glob("*.js"):
        if old_js.name not in keep_names:
            try:
                old_js.unlink()
            except Exception:
                pass

    mf_out = {
        "schema": PLUGIN_SCHEMA,
        "overlay_rev": incoming_rev,
        "client_version": str(local_client_version or bundle.get("client_version") or ""),
        "source_version": str(bundle.get("client_version") or ""),
        "modules": mod_list,
    }
    _atomic_write_text(out_dir / "manifest.json", json.dumps(mf_out, ensure_ascii=False, indent=2))
    patch_html_overlay_tags(
        static_dir,
        overlay_rev=incoming_rev,
        client_version=str(local_client_version or bundle.get("client_version") or ""),
        modules=mod_list,
    )
    if log:
        log(f"已同步前端插件包 r{incoming_rev}（共 {len(mod_list)} 个插件模块）。")
    return True, "ok", incoming_rev


def seed_overlay_from_assets(
    static_dir: Path,
    assets_dir: Path,
    *,
    client_version: str = "",
    log: Callable[[str], None] | None = None,
) -> int:
    """Install bundled overlay plugins unless disk already has a newer peer-synced revision."""
    mf_path = assets_dir / "manifest.json"
    bundled_rev = OVERLAY_REV
    if mf_path.is_file():
        try:
            bundled_rev = int(json.loads(mf_path.read_text(encoding="utf-8")).get("overlay_rev") or OVERLAY_REV)
        except Exception:
            bundled_rev = OVERLAY_REV

    cur_rev = get_installed_overlay_rev(static_dir)
    cur_mf = read_installed_manifest(static_dir)
    out_dir = static_dir / "lp-overlay"
    all_present = all((out_dir / m["file"]).is_file() for m in MODULE_SPECS)

    if all_present and cur_rev > bundled_rev:
        # Preserve newer peer-synced plugins, only ensure client_version metadata in HTML is up to date
        patch_html_overlay_tags(
            static_dir,
            overlay_rev=cur_rev,
            client_version=client_version,
            modules=cur_mf.get("modules") if isinstance(cur_mf.get("modules"), list) else None,
        )
        return cur_rev

    files: dict[str, str] = {}
    for spec in MODULE_SPECS:
        src = assets_dir / spec["file"]
        if src.is_file():
            files[spec["file"]] = src.read_bytes().replace(b"\r", b"").decode("utf-8")
    mf = build_manifest_dict(assets_dir, overlay_rev=bundled_rev, client_version=client_version)
    bundle = dict(mf)
    bundle["files"] = files
    ok, _msg, rev = apply_overlay_bundle(
        static_dir,
        bundle,
        local_client_version=client_version,
        upgrade_only=False,
        log=log,
    )
    return rev if ok else cur_rev
