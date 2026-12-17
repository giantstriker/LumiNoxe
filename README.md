> **English | [简体中文](./README_cn.md)** · **Docker Hub: [`giantsriker/luminoxe`](https://hub.docker.com/r/giantsriker/luminoxe)**

# LumiNoxe

A lightweight remote game-streaming wrapper combining **Cloud Hub mode** and **Decentralized Direct P2P mode**, built on top of **[Foundation Sunshine](https://github.com/AlkaidLab/foundation-sunshine)**, **[Moonlight Web Stream (`moonlight-web`)](https://github.com/MrCreativ3001/moonlight-web-stream)**, **[coturn](https://github.com/coturn/coturn)**, and **[EasyTier](https://github.com/EasyTier/EasyTier)**.

> **Upstream Credit**: All core capture, GPU encoding, virtual drivers, Moonlight protocol, WebRTC/WSS browser playback, STUN/TURN relay, and EasyTier mesh discovery are provided by the upstream open-source projects above. LumiNoxe adds dual-mode orchestration, NAT traversal helpers, automated Windows/Android packaging, and browser overlay plugins.

## Repository Structure

```text
LumiNoxe/
├── server/          Single-container Docker gateway (luminoxe-hub + coturn)
├── client/          Windows dual-mode client & setup packager (Hub + Direct)
├── android/         Android companion app (Full dual-mode & Direct Lite APKs)
├── docs/            Usage guide (GUIDE_cn.md), Docker Hub README, Release notes
├── CHANGELOG.md     Changelog (EN / _cn)
├── SECURITY.md      Security policy (EN / _cn)
├── LICENSE          GPL-3.0-or-later (EN / _cn)
├── NOTICE           Upstream attribution notices (EN / _cn)
└── THIRD_PARTY_LICENSES.md
```

*(Compiled installers and APKs are staged in gitignored `release/` and distributed via GitHub Releases. Detailed deployment walkthrough: [docs/GUIDE_cn.md](./docs/GUIDE_cn.md).)*

## Core Architecture

1. **Dual-Mode Windows Client (`client/`)**:
   - **Hub Mode**: Built-in multiplexed WSS reverse tunnel (`/lp-tunnel` over HTTPS 443, zero `frpc`), `SYSTEM` boot service for lock-screen/UAC remote control, dual-stack IPv6 UDP bridge, `PCP`/`NAT-PMP`/`UPnP` auto-mapping, asymmetric NAT 3↔4 birthday-paradox punching, and Windows virtual TUN bypass (`IP_UNICAST_IF`).
   - **Direct Mode**: Server-less E2EE P2P streaming using Ed25519 identity keys, X25519 + ChaCha20-Poly1305 obfuscated wire protocol, EasyTier + mDNS discovery, DPAPI secret storage, and QR/token device pairing.
   - **Unified UI & Browser Overlay**: Warm Paper UI (360p–4K responsive, in-place Hub ↔ Direct toggle, 4 languages) and injected stream plugins (`qos_defaults.js`, `stats_hud.js`, `sunshine_sync.js`, `game_mode.js`, `gyro_motion.js`, `touch_controls.js`).

2. **Cloud Hub Server (`server/`)**:
   - Single container (`luminoxe`: `luminoxe-hub` on `127.0.0.1:18000` + `coturn`), first-run `/setup` admin setup, `/admin` invites, `scrypt` persistence, offline SVG CAPTCHA, automatic same-LAN stream switching, and `MAX_STREAMS_PER_USER=1` preemption.

3. **Android Companion (`android/`)**:
   - Built in two `arm64-v8a` flavors: **`full`** (`LumiNoxe-Full`: Hub + Direct dual-mode) and **`lite`** (`LumiNoxe-Direct`: Direct-only). Includes Android Keystore secrets, background EasyTier P2P helper, QR scanner, and Android 12+ USB/Bluetooth 6-axis controller gyro passthrough.

## Quick Start

### 1. Deploy Cloud Hub Server (Optional for Hub Mode)
```bash
curl -fsSL https://raw.githubusercontent.com/giantstriker/LumiNoxe/main/install-server.sh | sudo bash
```
Or pull the multi-arch (`amd64` / `arm64`) Docker image:
```bash
docker pull giantsriker/luminoxe:latest
```
Proxy HTTPS traffic on your domain to `127.0.0.1:18000` (see `server/nginx-existing-example.conf`), open `443/tcp`, `43478/tcp+udp`, and `49160-49200/udp`, then visit `https://<your-domain>/setup`.

### 2. Build Windows Installer (`client/`)
Place upstream `Sunshine-Windows-AMD64-portable.zip` and `moonlight-web-v3.0.2-windows.zip` into `client/packages/`, then run:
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

## License & Upstream Notices

Licensed under **[GPL-3.0-or-later](./LICENSE)** ([中文参考](./LICENSE_cn.md)). Full attributions in **[NOTICE](./NOTICE)** and **[THIRD_PARTY_LICENSES.md](./THIRD_PARTY_LICENSES.md)**:
- **[Foundation Sunshine](https://github.com/AlkaidLab/foundation-sunshine)** (GPL-3.0) · **[Moonlight Web Stream](https://github.com/MrCreativ3001/moonlight-web-stream)** (GPL-3.0-or-later) · **[coturn](https://github.com/coturn/coturn)** (BSD-3-Clause) · **[EasyTier](https://github.com/EasyTier/EasyTier)** (Apache-2.0) · **[LizardByte/Sunshine](https://github.com/LizardByte/Sunshine)** (icon, GPL-3.0) · **[APNIC](https://ftp.apnic.net/apnic/stats/apnic/delegated-apnic-latest)** (CIDR table) · **[moonlight-android](https://github.com/moonlight-stream/moonlight-android)** / **[Artemis](https://github.com/ClassicOldSong/moonlight-android)** / **[moonlight-vplus](https://github.com/qiin2333/moonlight-vplus)** (touch UX, GPL-3.0).
