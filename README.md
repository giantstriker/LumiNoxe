> **English | [简体中文](./README_cn.md)**

# LumiNoxe

A lightweight self-hosted deployment wrapper and integration layer built around **[Foundation Sunshine](https://github.com/AlkaidLab/foundation-sunshine)**, **[Moonlight Web Stream (`moonlight-web`)](https://github.com/MrCreativ3001/moonlight-web-stream)**, and **[coturn](https://github.com/coturn/coturn)**.

> **Upstream Credit**: All core streaming functionality — screen capture, GPU hardware encoding, virtual display/input/controller drivers, the Moonlight protocol, browser WebRTC/WSS playback, and STUN/TURN relaying — is provided by the upstream open-source projects above. LumiNoxe only supplies lightweight glue scripts for multi-user reverse proxying, automated Windows host setup, and browser-side UI adjustments.

## Repository Structure

```text
LumiNoxe/
├── .github/                  GitHub Issue & PR templates
├── server/                   Single-container Docker gateway (luminoxe-hub + coturn)
├── client/                   Windows installer & launcher wrapper (portable Sunshine + moonlight-web)
├── docs/                     Usage guide (GUIDE_cn.md) & GitHub Release notes
├── CHANGELOG.md              Changelog (EN / _cn)
├── SECURITY.md               Security policy (EN / _cn)
├── LICENSE                   GPL-3.0-or-later (EN / _cn)
├── NOTICE                    Upstream notices (EN / _cn)
└── THIRD_PARTY_LICENSES.md   Full third-party license attribution (EN / _cn)
```

*(Compiled binaries and `.tar.gz` release bundles are generated into `release/` — gitignored and distributed via GitHub Releases.)*

## What This Wrapper Adds

1. **Single-Container Server Gateway (`server/`)**:
   - Runs a single Docker container (`luminoxe`, bundling `luminoxe-hub` on `127.0.0.1:18000` + `coturn` STUN/TURN relay with `[hub]` / `[coturn]` prefixed logs).
   - Multi-user portal isolation, first-run `/setup` admin creation, `/admin` invite-code management, off-thread `scrypt` + `SHA-256` hashed persistence with `.bak` corruption protection, and offline region-aware SVG CAPTCHA.
   - Multiplexed WSS reverse-proxy tunnel (`/lp-tunnel`) behind a single HTTPS Nginx reverse proxy (`server/nginx-existing-example.conf`), with bounded video queues, keyframe-safe backpressure flushing, `ETag / 304` patched JS caching, and configurable per-account single-stream preemption (`MAX_STREAMS_PER_USER=1`).

2. **Windows Host Installer & Overlay (`client/`)**:
   - Packages portable Foundation Sunshine and `moonlight-web` (`v3.0.2`) into a single Windows GUI installer (`LumiNoxe-Setup.exe`) using Python stdlib + PyInstaller.
   - Automates local config generation, Sunshine ↔ `moonlight-web` pairing, Windows Firewall allow-rule registration for `web-server.exe`, optional `SYSTEM` boot service (for lock-screen & UAC remote control), and LAN IP reporting for automatic LAN switching.
   - Injects lightweight browser scripts (`qos_defaults.js`, `stats_hud.js`, `touch_controls.js`) for Safe Mode (WSS 443) vs High-FPS (WebRTC) switching, compact real-time Stats HUD, smart AFK/background bitrate saver, 104-key virtual keyboard, Xbox/PS4/NS gamepad switching, direct touch & mobile fullscreen defaults, and 4 UI languages (`zh-CN`, `zh-TW`, `en`, `ja`).

## Quick Start

### 1. Deploy Server (`server/`)
```bash
cd server
cp .env.example .env
# Edit PUBLIC_HOST and TURN_PASS in .env
docker compose up -d --build
```
Configure your host Nginx with `server/nginx-existing-example.conf`, then visit `https://your-domain/setup` to create the admin account.

### 2. Build Windows Installer (`client/`)
Place upstream `Sunshine-Windows-AMD64-portable.zip` and `moonlight-web-v3.0.2-windows.zip` into `client/packages/`, then run:
```bat
cd client
build.bat
```
Output: `client/dist/LumiNoxe-Setup.exe` (supports `--silent --dir "<path>"` and `LumiNoxeClient.exe --uninstall --silent`).

### 3. Run Automated Tests
```bash
python server/hub/test_hub.py
python client/run.py --self-test
```

## License & Upstream Attributions

Licensed under **[GNU General Public License v3.0 or later (GPL-3.0-or-later)](./LICENSE)** ([中文参考](./LICENSE_cn.md)).

See **[THIRD_PARTY_LICENSES.md](./THIRD_PARTY_LICENSES.md)** ([中文版](./THIRD_PARTY_LICENSES_cn.md)) and **[NOTICE](./NOTICE)** ([中文版](./NOTICE_cn.md)) for the complete attribution list:

- **[AlkaidLab/foundation-sunshine](https://github.com/AlkaidLab/foundation-sunshine)** (GPL-3.0; fork of [SunshineStream/Sunshine](https://github.com/SunshineStream/Sunshine) / [LizardByte/Sunshine](https://github.com/LizardByte/Sunshine)) — core host streaming engine and companion drivers.
- **[MrCreativ3001/moonlight-web-stream](https://github.com/MrCreativ3001/moonlight-web-stream)** (GPL-3.0-or-later) — core browser streaming server and frontend (`v3.0.2`).
- **[coturn/coturn](https://github.com/coturn/coturn)** (BSD-3-Clause) — WebRTC STUN/TURN relay.
- **[LizardByte/Sunshine](https://github.com/LizardByte/Sunshine)** (GPL-3.0) — client icon `client/assets/app.ico` (`sunshine.ico`).
- **[APNIC](https://ftp.apnic.net/apnic/stats/apnic/delegated-apnic-latest)** — public IPv4 allocation data compiled into `server/hub/cn_cidrs.bin`.
- **[moonlight-android](https://github.com/moonlight-stream/moonlight-android)** / **[Artemis](https://github.com/ClassicOldSong/moonlight-android)** / **[moonlight-vplus](https://github.com/qiin2333/moonlight-vplus)** (GPL-3.0) — mobile touch-control UX inspiration.
