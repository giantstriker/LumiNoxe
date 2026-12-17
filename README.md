> **English | [简体中文](./README_cn.md)** · **Docker Hub: [`giantsriker/luminoxe`](https://hub.docker.com/r/giantsriker/luminoxe)** · **Nightly & Releases: [GitHub Releases](https://github.com/giantstriker/LumiNoxe/releases)**

# LumiNoxe

A lightweight, dual-mode remote desktop and game-streaming orchestration suite combining **Cloud Hub mode** (relay-backed & NAT-punched access behind HTTPS 443) and **Decentralized Direct P2P mode** (server-less end-to-end encrypted direct links). Built around **[Foundation Sunshine](https://github.com/AlkaidLab/foundation-sunshine)**, **[Moonlight Web Stream (`moonlight-web`)](https://github.com/MrCreativ3001/moonlight-web-stream)**, **[coturn](https://github.com/coturn/coturn)**, and **[EasyTier](https://github.com/EasyTier/EasyTier)**.

> **Upstream Credit**: All core screen capture, GPU hardware encoding, virtual display/gamepad/mouse drivers, Moonlight streaming, WebRTC/WSS browser playback, STUN/TURN relay, and EasyTier mesh discovery are implemented by the upstream open-source projects above. LumiNoxe provides dual-mode orchestration, NAT traversal helpers, client-side Web Overlay plugins, and cross-platform packaging.

---

## Core Architecture & Features

### 1. Dual-Mode Windows Client (`client/`)
Runs both a unified Warm Paper GUI (`360p`–`4K` responsive, 4 languages: `zh-CN` / `zh-TW` / `en` / `ja`) and an optional `SYSTEM` boot service with in-place **Hub ↔ Direct** switching and DPAPI secret storage (`luminoxe_secrets.dpapi`):
- **Hub Cloud Gateway Mode**:
  - Built-in multiplexed WebSocket reverse tunnel (`/lp-tunnel` over HTTPS 443, zero external `frpc` required).
  - Optional `SYSTEM` boot service for remote lock-screen login and UAC prompt interaction.
  - Zero-modification IPv6 ↔ IPv4 UDP bridge (`RFC 8445` STUN address/integrity rewrite), `PCP` (`RFC 6887`) / `NAT-PMP` (`RFC 6886`) / `UPnP IGD` gateway port mapping, Windows virtual TUN bypass (`IP_UNICAST_IF` for Clash/mihomo), and asymmetric NAT 3↔4 birthday-paradox collaborative punching.
  - A/B dual-slot incremental Python client OTA (`ota_updater.py`) with isolated `--self-test` verification and 2-boot automatic rollback.
- **Direct Decentralized P2P Mode (`client/src/direct/`)**:
  - Zero central hub dependency: identity-verified **Wire v2** links using **Ed25519** signatures, **X25519** ephemeral key exchange, and **ChaCha20-Poly1305** AEAD obfuscation.
  - **First-bind strong MFA + reusable reconnect**: initial pairing verifies a QR/token ticket + 8-digit TOTP dynamic code; subsequent reconnects authenticate automatically via trusted peer Ed25519 public key (configurable).
  - Peer discovery & signaling via **EasyTier** mesh + private **mDNS** (`dnslib`), local loopback & LAN gateway endpoints (`direct.luminoxe.localhost`), QR pairing (`qrgen.py` + `segno`), and Direct P2P overlay OTA sync.
- **Controller & Motion Telemetry (`client/src/gyro_bridge.py`)**:
  - Shared non-exclusive Windows HID reader for Sony DualShock 4, DualSense / DualSense Edge, and Nintendo Switch Pro / Joy-Con controllers plus **Cemuhook DSU** (`UDP 127.0.0.1:26760` compatible with DS4Windows, BetterJoy, Handheld Companion, reWASD, etc.), forwarded locally to official desktop Chrome with WebHID fallback.

### 2. Modular Browser Overlay Plugins (`client/assets/web_overlay/`, `schema=2`)
Served directly from the client and synced across same-account/paired peers (`manifest.json`, signed & SHA-256 verified):
- `direct_shim.js`: Local Direct P2P WebRTC candidate/signaling adapter, `#settings` auto-open, and 4:4:4 mobile codec guard.
- `plugin_core.js`: Unified Warm Paper theme, plugin toggle center, isolated sidebar anchoring, and `viewport-fit=cover` mobile edge-to-edge viewport fix.
- `qos_defaults.js`: Independent profile isolation — Safe Mode (`WSS 1–12M`), FPS Relay (`1–25M`), FPS/Direct P2P (`≤40M / ≤90 FPS`), plus local anti-leak guards.
- `sunshine_sync.js`: Live two-way Web ↔ Foundation Sunshine encoder/HDR/audio/mic/gamepad sync, single-card Direct P2P WebUI settings (hiding Relay/Safe Mode controls in Direct), one-click phone aspect ratio fill, and anti-black-bar selector.
- `stats_hud.js`: Compact 2-line live telemetry bar + interactive NAT 0–7 & STUN/TURN/Bufferbloat diagnostics modal + ABR circuit-breaker (`lp_abr_enabled_v2`).
- `touch_controls.js`: Mobile anti-black-bar screen fill switcher (`fill` Stretch Full / `cover` Aspect Crop / `contain` Original), customizable virtual keys/sticks, 104-key virtual keyboard, AFK low-bitrate saver, pinch-zoom & 3-finger pan.
- `game_mode.js`, `cursor_hide.js`, `gyro_motion.js`: 3D Pointer Lock + raw mouse curve + dual-end IME suppression, auto cursor hiding, and WebHID / DSU / mobile 6-axis IMU gyro forwarding.

### 3. Single-Container Cloud Hub Server (`server/`)
- Single container (`luminoxe`: `aiohttp` hub on `127.0.0.1:18000` + `coturn` STUN/TURN relay), multi-arch (`linux/amd64`, `linux/arm64`).
- First-run `/setup` admin wizard, `/admin` invite management, `scrypt` password storage, offline region-aware SVG CAPTCHA (via APNIC IPv4 CIDR table), automatic same-LAN stream detection, and `MAX_STREAMS_PER_USER=1` preemption.

### 4. Android Companion App (`android/`)
- Dual `arm64-v8a` flavors sharing a unified Warm Paper 3-tab UI (`WarmUiKit`):
  - **`full`** (`LumiNoxe-Full`): Supports both Hub Cloud Gateway and Direct P2P modes with seamless in-app mode switching.
  - **`lite`** (`LumiNoxe-Direct`): Lightweight Direct-only standalone APK (`applicationIdSuffix=".direct"`).
- Features Android Keystore secret vault (`SecureVault`), embedded **Chaquopy** Python `3.11` crypto/mDNS engine, **ZXing** QR pairing scanner, native **EasyTier FFI** (`libeasytier_ffi.so`), Android 12+ USB/Bluetooth 6-axis controller gyro passthrough (`InputDevice.getSensorManager()`), edge-to-edge notch display (`LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES`), anti-black-bar screen fit (`fill` / `cover` / `contain`), and direct WebUI quality settings launcher.

---

## Repository Structure

```text
LumiNoxe/
├── .github/
│   ├── scripts/     CI upstream package fetcher (fetch_upstream_win_pkgs.py)
│   └── workflows/   Nightly Pre-release & v* Release CI, Android APK, Docker Hub
├── server/          Single-container Docker gateway (luminoxe-hub + coturn)
├── client/          Windows dual-mode client, Web Overlay bundle & Setup packager
├── android/         Android companion app (full dual-mode & lite direct flavors)
├── docs/            Usage guide (GUIDE_cn.md), Handover docs, Docker Hub READMEs & Release notes
├── AGENTS.md        Repository branching & CI rulebook (nightly dev / main release)
├── install-server.sh
├── CHANGELOG.md     Changelog (EN / _cn)
├── SECURITY.md      Security policy (EN / _cn)
├── LICENSE          GPL-3.0-or-later (EN / _cn)
├── NOTICE           Complete upstream copyright & attribution notices (EN / _cn)
└── THIRD_PARTY_LICENSES.md
```

---

## Branching & Automated Builds (`nightly` vs `main`)

LumiNoxe follows a two-branch release workflow (see [AGENTS.md](./AGENTS.md)):
- **`nightly`** *(active development branch)*: All features, fixes, and tests land on `nightly`. Every push to `nightly` automatically triggers [`.github/workflows/build-and-release.yml`](./.github/workflows/build-and-release.yml) to run checks and update the rolling **`nightly` Pre-release** (Windows installer, `Full` + `Direct` APKs, Server bundle, `SHA256SUMS.txt`).
- **`main` + `v*` tags** *(release-only)*: Fast-forward merged from `nightly` only when publishing a stable version; pushing a `v*` tag creates a **GitHub Release** and updates multi-arch **Docker Hub** images (`giantsriker/luminoxe:latest` + semver tags).

---

## Quick Start

### 1. Deploy Cloud Hub Server (Optional for Hub Mode)
```bash
curl -fsSL https://raw.githubusercontent.com/giantstriker/LumiNoxe/main/install-server.sh | sudo bash
```
Or pull the multi-arch (`amd64` / `arm64`) Docker image:
```bash
docker pull giantsriker/luminoxe:latest
```
Proxy HTTPS traffic on your domain to `127.0.0.1:18000` (see [server/nginx-existing-example.conf](./server/nginx-existing-example.conf)), open `443/tcp`, `43478/tcp+udp`, and `49160-49200/udp`, then visit `https://<your-domain>/setup`. Full walkthrough: [docs/GUIDE_cn.md](./docs/GUIDE_cn.md).

### 2. Build Windows Installer (`client/`)
Place upstream `Sunshine-Windows-AMD64-portable.zip` and `moonlight-web-v3.0.2-windows.zip` into `client/packages/` (or run `.github/scripts/fetch_upstream_win_pkgs.py`), then run:
```bat
cd client
build.bat
```
Output: `client/dist/LumiNoxe-Setup.exe` (supports `--silent --dir "<path>"`).

### 3. Build Android APKs & Run Self-Tests
```bash
cd android
gradle assembleFullRelease assembleLiteRelease
```
```bash
python server/hub/test_hub.py
python client/run.py --self-test
```

---

## Referenced Projects, Libraries & Licenses

Licensed under **[GPL-3.0-or-later](./LICENSE)** ([中文参考](./LICENSE_cn.md)). See **[NOTICE](./NOTICE)** and **[THIRD_PARTY_LICENSES.md](./THIRD_PARTY_LICENSES.md)** for full license terms and bundled sub-components:

- **Core Streaming & Networking Upstreams**:
  - [AlkaidLab/foundation-sunshine](https://github.com/AlkaidLab/foundation-sunshine) (**GPL-3.0**, host encoding & virtual drivers; forks of [SunshineStream/Sunshine](https://github.com/SunshineStream/Sunshine) & [LizardByte/Sunshine](https://github.com/LizardByte/Sunshine))
  - [MrCreativ3001/moonlight-web-stream](https://github.com/MrCreativ3001/moonlight-web-stream) (**GPL-3.0-or-later**, WebRTC/WSS web server & frontend)
  - [coturn/coturn](https://github.com/coturn/coturn) (**BSD-3-Clause**, STUN/TURN relay)
  - [EasyTier/EasyTier](https://github.com/EasyTier/EasyTier) (**Apache-2.0**, Direct P2P signaling/discovery; Windows bundle includes [Wintun](https://www.wintun.net/) `wintun.dll` **GPL-2.0** & `Packet.dll`)
- **Python Client & Server Dependencies**:
  - [aiohttp](https://github.com/aio-libs/aiohttp) (**Apache-2.0**), [requests](https://github.com/psf/requests) (**Apache-2.0**), [cryptography](https://github.com/pyca/cryptography) (**Apache-2.0 OR BSD-3-Clause**), [dnslib](https://github.com/paulc/dnslib) (**BSD-2-Clause**), [segno](https://github.com/heuer/segno) (**BSD-3-Clause**), [pystray](https://github.com/moses-palmer/pystray) (**LGPL-3.0-or-later**), [Pillow](https://github.com/python-pillow/Pillow) (**MIT-CMU / HPND**), [PyInstaller](https://github.com/pyinstaller/pyinstaller) (**GPL-2.0-or-later with Bootloader Exception**)
- **Android Companion Dependencies**:
  - [Chaquopy](https://github.com/chaquo/chaquopy) (**MIT**, embedded Python 3.11 runtime), [ZXing Android Embedded](https://github.com/journeyapps/zxing-android-embedded) & [ZXing](https://github.com/zxing/zxing) (**Apache-2.0**, QR scanner), [AndroidX Core](https://developer.android.com/jetpack/androidx/releases/core) (**Apache-2.0**), [Kotlin](https://github.com/JetBrains/kotlin) (**Apache-2.0**), EasyTier Android FFI (`libeasytier_ffi.so`, **Apache-2.0**)
- **Assets, Datasets & Ecosystem UX/Protocol References**:
  - [LizardByte/Sunshine](https://github.com/LizardByte/Sunshine) (`sunshine.ico` icon, **GPL-3.0**)
  - [APNIC](https://ftp.apnic.net/apnic/stats/apnic/delegated-apnic-latest) (public IPv4 CIDR delegation table for offline CAPTCHA region detection)
  - Touch control UX inspired by [moonlight-stream/moonlight-android](https://github.com/moonlight-stream/moonlight-android), [ClassicOldSong/moonlight-android (Artemis)](https://github.com/ClassicOldSong/moonlight-android), and [qiin2333/moonlight-vplus](https://github.com/qiin2333/moonlight-vplus) (**GPL-3.0**)
  - Gyro telemetry compatibility with **Cemuhook DSU** (`UDP :26760` used by DS4Windows, BetterJoy, Handheld Companion, reWASD) and native Sony/Nintendo HID descriptors
