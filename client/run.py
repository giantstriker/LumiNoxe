"""LumiNoxe Client entry point with A/B Dual-Slot OTA MetaPathFinder bootloader."""
from __future__ import annotations

import importlib.abc
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

_BUILTIN_OTA_REV = 35


class _OtaSrcFinder(importlib.abc.MetaPathFinder):
    """High-priority MetaPathFinder inserted ahead of PyInstaller's PyiFrozenImporter
    so verified `.ota/slot_x/src/*.py` modules cleanly override frozen bytecode."""

    def __init__(self, ota_root: Path) -> None:
        self._root = ota_root

    def find_spec(self, fullname: str, path=None, target=None):  # type: ignore[override]
        if fullname == "src":
            init_py = self._root / "src" / "__init__.py"
            if init_py.is_file():
                return importlib.util.spec_from_file_location(
                    "src",
                    str(init_py),
                    submodule_search_locations=[str(self._root / "src")],
                )
        elif fullname.startswith("src."):
            parts = fullname.split(".")
            if len(parts) == 2:
                mod_py = self._root / "src" / f"{parts[1]}.py"
                if mod_py.is_file():
                    return importlib.util.spec_from_file_location(fullname, str(mod_py))
                pkg_init = self._root / "src" / parts[1] / "__init__.py"
                if pkg_init.is_file():
                    return importlib.util.spec_from_file_location(
                        fullname,
                        str(pkg_init),
                        submodule_search_locations=[str(pkg_init.parent)],
                    )
            elif len(parts) == 3:
                mod_py = self._root / "src" / parts[1] / f"{parts[2]}.py"
                if mod_py.is_file():
                    return importlib.util.spec_from_file_location(fullname, str(mod_py))
        return None


def _bootstrap_ota_slot() -> None:
    try:
        base_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
        # Explicit probe mode used by pre-activation `--self-test --ota-probe-dir <dir>`
        if "--ota-probe-dir" in sys.argv:
            idx = sys.argv.index("--ota-probe-dir")
            if idx + 1 < len(sys.argv):
                probe_dir = Path(sys.argv[idx + 1]).resolve()
                if (probe_dir / "src" / "__init__.py").is_file():
                    sys.meta_path.insert(0, _OtaSrcFinder(probe_dir))
                    sys.path.insert(0, str(probe_dir))
                    os.environ["LUMINOXE_OTA_DIR"] = str(probe_dir)
                return

        ota_root = base_dir / ".ota"
        state_path = ota_root / "state.json"
        if not state_path.is_file():
            return
        st = json.loads(state_path.read_text(encoding="utf-8"))
        if not isinstance(st, dict):
            return

        def _save(obj: dict) -> None:
            tmp = state_path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            os.replace(str(tmp), str(state_path))

        chosen: Path | None = None
        pending_slot = str(st.get("pending_slot") or "").strip()
        pending_rev = int(st.get("pending_rev") or 0)
        active_slot = str(st.get("active_slot") or "").strip()
        active_rev = int(st.get("active_rev") or 0)

        if pending_slot in ("slot_a", "slot_b"):
            if pending_rev <= _BUILTIN_OTA_REV:
                st.update({"pending_slot": "", "pending_rev": 0, "pending_tries": 0})
                if active_rev <= _BUILTIN_OTA_REV:
                    st.update({"active_slot": "", "active_rev": 0})
                _save(st)
                return
            tries = int(st.get("pending_tries") or 0) + 1
            cand = ota_root / pending_slot
            if tries > 2 or not (cand / "src" / "__init__.py").is_file():
                # Auto-rollback to previous stable slot or built-in frozen binary
                prev_slot = str(st.get("prev_slot") or "").strip()
                prev_rev = int(st.get("prev_rev") or 0)
                st.update(
                    {
                        "last_rollback_rev": pending_rev,
                        "last_rollback_at": int(time.time()),
                        "pending_slot": "",
                        "pending_rev": 0,
                        "pending_tries": 0,
                    }
                )
                if prev_slot in ("slot_a", "slot_b") and prev_rev > _BUILTIN_OTA_REV and (ota_root / prev_slot / "src" / "__init__.py").is_file():
                    st["active_slot"] = prev_slot
                    st["active_rev"] = prev_rev
                    chosen = ota_root / prev_slot
                else:
                    st["active_slot"] = ""
                    st["active_rev"] = 0
                _save(st)
            else:
                st["pending_tries"] = tries
                _save(st)
                chosen = cand
        elif active_slot in ("slot_a", "slot_b") and active_rev > _BUILTIN_OTA_REV:
            cand = ota_root / active_slot
            if (cand / "src" / "__init__.py").is_file():
                chosen = cand

        if chosen is not None:
            sys.meta_path.insert(0, _OtaSrcFinder(chosen))
            sys.path.insert(0, str(chosen))
            os.environ["LUMINOXE_OTA_DIR"] = str(chosen)
    except Exception:
        # Never block client startup if OTA metadata is unreadable
        pass


_bootstrap_ota_slot()

from src.main import main  # noqa: E402

if __name__ == "__main__":
    main()
