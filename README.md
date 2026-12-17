> **English | [简体中文](./README_cn.md)** · **Docker Hub: [`giantsriker/luminoxe`](https://hub.docker.com/r/giantsriker/luminoxe)** · **Downloads: [GitHub Releases](https://github.com/giantstriker/LumiNoxe/releases)**

# LumiNoxe

A dual-mode remote desktop and game-streaming orchestration suite combining **Cloud Hub mode** (HTTPS-proxied access with NAT traversal and TURN/WSS fallback) and **Decentralized Direct P2P mode** (server-less end-to-end encrypted peer links). Built around **[Foundation Sunshine](https://github.com/AlkaidLab/foundation-sunshine)**, **[Moonlight Web Stream (`moonlight-web`)](https://github.com/MrCreativ3001/moonlight-web-stream)**, **[coturn](https://github.com/coturn/coturn)**, and **[EasyTier](https://github.com/EasyTier/EasyTier)**.

> **Upstream Credit**: All core screen capture, hardware GPU encoding, virtual display/input drivers, Moonlight streaming protocol, WebRTC/WSS browser playback, STUN/TURN media relay, and mesh discovery are provided by the upstream open-source projects above. LumiNoxe adds dual-mode orchestration, NAT traversal helpers, browser overlay enhancements, and cross-platform packaging.

---

## Key Capabilities

### 1. Dual-Mode Windows Host & Client (`client/`)
Unified responsive GUI (`360p`–`4K`, 4 languages: `zh-CN` / `zh-TW` / `en` / `ja`) with in-place **Hub ↔ Direct** switching, optional `SYSTEM` boot service, and Windows DPAPI credential protection:
- **Hub Cloud Gateway Mode**:
  - Built-in multiplexed WebSocket reverse tunnel (`/lp-tunnel` over HTTPS 443, requiring no standalone `frpc` binary).
  - Optional `SYSTEM` boot service supporting Windows lock-screen login and UAC interaction.
  - Zero-modification IPv6 ↔ IPv4 UDP forwarding bridge (`RFC 8445` STUN address & integrity rewriting), `PCP` (`RFC 6887`) / `NAT-PMP` (`RFC 6886`) / `UPnP IGD` port mapping, virtual TUN adapter bypass (`IP_UNICAST_IF`), and collaborative NAT 3↔4 traversal.
  - Verified A/B dual-slot incremental updates with automatic rollback.
- **Direct Decentralized P2P Mode**:
  - Operates without a central server using **Ed25519** identity keys, **X25519** ephemeral key exchange, and **ChaCha20-Poly1305** AEAD obfuscated transport.
  - Strong initial pairing (authorization ticket / QR code + 8-digit dynamic TOTP) followed by optional trusted-public-key auto-reconnection.
  - Peer discovery via **EasyTier** mesh + private **mDNS**, local gateway & `.localhost` endpoints, and peer-to-peer overlay synchronization.
- **Controller & Motion Telemetry**:
  - Shared Windows HID acquisition for Sony DualShock 4, DualSense, and Nintendo Switch Pro / Joy-Con controllers plus **Cemuhook DSU** (`UDP :26760` compatible with DS4Windows, BetterJoy, Handheld Companion, reWASD), forwarded to desktop browsers with WebHID fallback.

### 2. Browser Stream Enhancements (`client/assets/web_overlay/`)
Client-hosted modular browser scripts covering:
- **Dual/Direct Profile Isolation**: Separate bitrate/FPS/resolution profiles for Safe Mode (`WSS 1–12M`), FPS Relay (`1–25M`), and FPS/Direct P2P (`up to 40M / 90 FPS`), with streamlined WebUI settings in Direct mode.
- **Two-Way Sunshine Sync**: Synchronizes codec, HDR, audio device, microphone backend, and emulated gamepad options directly from the pre-stream UI.
- **Live Telemetry & Adaptive Bitrate**: Compact WebRTC stats HUD, NAT 0–7 diagnostics modal, and circuit-broken ABR tuning.
- **Mobile & Desktop Ergonomics**: Edge-to-edge mobile viewport (`viewport-fit=cover`), anti-black-bar screen fit modes (`Stretch Fill` / `Aspect Cover` / `Original`), customizable virtual touch controls & 104-key keyboard, pinch-zoom/pan, 3D Game Mode Pointer Lock with dual-end IME suppression, and gyro forwarding.

### 3. Single-Container Cloud Hub Server (`server/`)
- Combines `luminoxe-hub` (`127.0.0.1:18000`, `aiohttp`) and `coturn` in one multi-arch container (`linux/amd64`, `linux/arm64`).
- Includes first-run `/setup` initialization, `/admin` invite management, `scrypt` password hashing, offline region-aware SVG CAPTCHA, automatic same-LAN stream routing, and configurable per-user stream concurrency limits.

### 4. Android Companion App (`android/`)
- Dual `arm64-v8a` builds sharing a unified UI: **`LumiNoxe-Full`** (Hub + Direct dual mode) and **`LumiNoxe-Direct`** (Direct-only standalone edition).
- Integrates Android Keystore credential storage, embedded Chaquopy Python `3.11`, ZXing QR pairing, native EasyTier FFI, Android 12+ USB/Bluetooth 6-axis controller gyro passthrough, display-cutout full-bleed support, and anti-black-bar display modes.

---

## Repository Structure

```text
LumiNoxe/
├── .github/workflows/  Automated Nightly, Release, Android APK & Docker Hub builds
├── server/             Single-container Docker gateway (luminoxe-hub + coturn)
├── client/             Windows dual-mode client, Web Overlay scripts & Setup packager
├── android/            Android companion app (full & lite flavors)
├── docs/               Deployment guide (GUIDE_cn.md), Docker Hub READMEs & Release notes
├── install-server.sh   One-line Linux server installer
├── CHANGELOG.md        Changelog (EN / _cn)
├── SECURITY.md         Security policy (EN / _cn)
├── LICENSE             GPL-3.0-or-later (EN / _cn)
├── NOTICE              Upstream copyright & attribution notices (EN / _cn)
└── THIRD_PARTY_LICENSES.md
```

---

## Quick Start

### 1. Deploy Cloud Hub Server (Hub Mode Only)
```bash
curl -fsSL https://raw.githubusercontent.com/giantstriker/LumiNoxe/main/install-server.sh | sudo bash
```
Or pull the multi-arch Docker image:
```bash
docker pull giantsriker/luminoxe:latest
```
Reverse-proxy HTTPS traffic to `127.0.0.1:18000` (see [server/nginx-existing-example.conf](./server/nginx-existing-example.conf)), open `443/tcp` (plus `43478/tcp+udp` and `49160-49200/udp` for WebRTC TURN relay), and initialize the admin account at `https://<your-domain>/setup`. See [docs/GUIDE_cn.md](./docs/GUIDE_cn.md) for detailed setups including restricted-port / NAT VPS environments.

### 2. Build Windows Installer (`client/`)
Place upstream `Sunshine-Windows-AMD64-portable.zip` and `moonlight-web-v3.0.2-windows.zip` into `client/packages/`, then run:
```bat
cd client
build.bat
```
Output: `client/dist/LumiNoxe-Setup.exe` (supports `--silent --dir "<path>"`). Prebuilt installers and APKs are published on [GitHub Releases](https://github.com/giantstriker/LumiNoxe/releases).

### 3. Build Android APKs & Run Verification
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

Licensed under **[GPL-3.0-or-later](./LICENSE)** ([中文参考](./LICENSE_cn.md)). Full attributions and bundled component terms are documented in **[NOTICE](./NOTICE)** and **[THIRD_PARTY_LICENSES.md](./THIRD_PARTY_LICENSES.md)**:

- **Core Streaming & Networking Upstreams**:
  - [AlkaidLab/foundation-sunshine](https://github.com/AlkaidLab/foundation-sunshine) (**GPL-3.0**, host streaming engine & virtual drivers; forks of [SunshineStream/Sunshine](https://github.com/SunshineStream/Sunshine) & [LizardByte/Sunshine](https://github.com/LizardByte/Sunshine))
  - [MrCreativ3001/moonlight-web-stream](https://github.com/MrCreativ3001/moonlight-web-stream) (**GPL-3.0-or-later**, WebRTC/WSS web server & frontend)
  - [coturn/coturn](https://github.com/coturn/coturn) (**BSD-3-Clause**, STUN/TURN relay)
  - [EasyTier/EasyTier](https://github.com/EasyTier/EasyTier) (**Apache-2.0**, Direct P2P discovery & signaling; Windows runtime includes [Wintun](https://www.wintun.net/) `wintun.dll` **GPL-2.0** & `Packet.dll`)
- **Python Client & Server Libraries**:
  - [aiohttp](https://github.com/aio-libs/aiohttp) (**Apache-2.0**), [requests](https://github.com/psf/requests) (**Apache-2.0**), [cryptography](https://github.com/pyca/cryptography) (**Apache-2.0 OR BSD-3-Clause**), [dnslib](https://github.com/paulc/dnslib) (**BSD-2-Clause**), [segno](https://github.com/heuer/segno) (**BSD-3-Clause**), [pystray](https://github.com/moses-palmer/pystray) (**LGPL-3.0-or-later**), [Pillow](https://github.com/python-pillow/Pillow) (**MIT-CMU / HPND**), [PyInstaller](https://github.com/pyinstaller/pyinstaller) (**GPL-2.0-or-later with Bootloader Exception**)
- **Android Companion Dependencies**:
  - [Chaquopy](https://github.com/chaquo/chaquopy) (**MIT**), [ZXing Android Embedded](https://github.com/journeyapps/zxing-android-embedded) & [ZXing](https://github.com/zxing/zxing) (**Apache-2.0**), [AndroidX Core](https://developer.android.com/jetpack/androidx/releases/core) (**Apache-2.0**), [Kotlin](https://github.com/JetBrains/kotlin) (**Apache-2.0**), EasyTier Android FFI (`libeasytier_ffi.so`, **Apache-2.0**)
- **Assets, Datasets & Ecosystem UX/Protocol References**:
  - [LizardByte/Sunshine](https://github.com/LizardByte/Sunshine) (`sunshine.ico`, **GPL-3.0**)
  - [APNIC](https://ftp.apnic.net/apnic/stats/apnic/delegated-apnic-latest) (public IPv4 CIDR table for offline CAPTCHA region selection)
  - Touch UX inspired by [moonlight-stream/moonlight-android](https://github.com/moonlight-stream/moonlight-android), [ClassicOldSong/moonlight-android (Artemis)](https://github.com/ClassicOldSong/moonlight-android), and [qiin2333/moonlight-vplus](https://github.com/qiin2333/moonlight-vplus) (**GPL-3.0**)
  - Motion telemetry compatible with **Cemuhook DSU** (`UDP :26760` for DS4Windows, BetterJoy, Handheld Companion, reWASD) and native Sony/Nintendo HID descriptors
