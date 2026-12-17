"""Standalone uninstall.exe entry point installed inside the LumiNoxe Direct directory."""
import sys

from direct_setup import run_uninstall_app


if __name__ == "__main__":
    sys.exit(run_uninstall_app(silent=("--silent" in sys.argv)))
