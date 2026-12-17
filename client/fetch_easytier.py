"""Fetch and verify the pinned, portable Windows no-TUN runtime."""
from pathlib import Path

from src.direct.bootstrap import (
    EASYTIER_WIN_SHA256 as SHA256,
    EASYTIER_WIN_URL as URL,
    ensure_windows_tier,
)


def main():
    ensure_windows_tier(Path(__file__).resolve().parent / '.runtime' / 'easytier', log=print)


if __name__ == '__main__':
    main()
