"""Fetch and verify the pinned, portable Windows no-TUN runtime."""
import hashlib
import io
from pathlib import Path
import zipfile

import requests

SHA256 = '27af91e270e554709b048bd32327fefd2dfce5062ae1e8701af7550c6f525f84'
URL = 'https://api.github.com/repos/EasyTier/EasyTier/releases/assets/418406680'


def main():
    response = requests.get(URL, headers={'Accept': 'application/octet-stream'}, timeout=120)
    response.raise_for_status()
    if hashlib.sha256(response.content).hexdigest() != SHA256:
        raise ValueError('EasyTier package digest mismatch')
    target = Path(__file__).resolve().parent / '.runtime' / 'easytier'
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        for name in ('easytier-core.exe', 'Packet.dll', 'wintun.dll'):
            (target / name).write_bytes(archive.read('easytier-windows-x86_64/' + name))


if __name__ == '__main__':
    main()
