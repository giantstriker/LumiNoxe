> **English | [简体中文](./THIRD_PARTY_LICENSES_cn.md)**

# Third-Party Licenses & Upstream Attributions

LumiNoxe is a lightweight packaging, NAT-traversal, and integration suite built on top of **Foundation Sunshine**, **Moonlight Web Stream (`moonlight-web`)**, **coturn**, and **EasyTier**. All core streaming, capture, encoding, playback, relay, and mesh discovery functionality is implemented by those upstream open-source projects.

This document records every upstream binary, library, Android dependency, borrowed asset, public dataset, and protocol/UX reference included or referenced by this repository.

---

## 1. License Scope

- **Wrapper License**: **GNU General Public License v3.0 or later (`GPL-3.0-or-later`)**
- **Full Legal Text**: [LICENSE](./LICENSE) (Chinese summary: [LICENSE_cn.md](./LICENSE_cn.md))
- Because this packaging bundles and integrates **Foundation Sunshine (`GPL-3.0`)** and **moonlight-web-stream (`GPL-3.0-or-later`)**, and uses **pystray (`LGPL-3.0-or-later`)**, the wrapper scripts and companion code are distributed under `GPL-3.0-or-later` to stay fully compatible with all upstream licenses.

---

## 2. Core Upstream Software (Bundled / Fetched)

### 2.1 Foundation Sunshine (Core Streaming Host)
- **Upstream**: <https://github.com/AlkaidLab/foundation-sunshine>
- **Further Upstream**: <https://github.com/SunshineStream/Sunshine> / <https://github.com/LizardByte/Sunshine>
- **Bundled Version**: `v2026.1202.61647.杂鱼` (Windows AMD64 Portable)
- **License**: **GNU General Public License v3.0 (`GPL-3.0`)**
- **Location**: `client/packages/Sunshine-Windows-AMD64-portable.zip` (gitignored upstream archive; fetched dynamically in CI and extracted to `.runtime/sunshine/` during install)
- **Branding Notice (per upstream `NOTICE`)**:
  > "Foundation Sunshine", its logo, and related branding are not covered by GPL-3.0 and belong to AlkaidLab. LumiNoxe is an unofficial packaging wrapper and is neither affiliated with nor endorsed by AlkaidLab.
- **Bundled Sub-components Inside Foundation Sunshine** (verbatim license files preserved under `.runtime/sunshine/licenses/` and `.runtime/sunshine/tools/`):
  | Sub-component | Version | License | Upstream |
  | --- | --- | --- | --- |
  | ViGEmBus | 1.22.0 | BSD-3-Clause | <https://github.com/nefarius/ViGEmBus> |
  | usbip-win2 | 0.9.8.1 | BSD-2-Clause | <https://github.com/vadimgrn/usbip-win2> |
  | nefcon | 1.18.74 | MIT | <https://github.com/nefarius/nefcon> |
  | ZakoVDD | 0.18.2 / 0.15.10 | MIT | <https://github.com/qiin2333/zako-vdd> |
  | Zako Virtual Mouse driver | 1.3.2 | Proprietary (binary redistribution with a host package permitted) | <https://github.com/AlkaidLab/ZakoVirtualMouse> |
  | zlib (`zlib1.dll`) | - | Zlib License | <https://github.com/madler/zlib> |
  | libwebp | - | BSD-3-Clause (+ PATENTS) | <https://chromium.googlesource.com/webm/libwebp> |
  | MinHook (`tools/mat-capture/`) | - | BSD-2-Clause | <https://github.com/TsudaKageyu/minhook> |
  | PyroWave (`tools/pyrowave/`) | - | MIT AND GPL-3.0-only (upstream MIT by Hans-Kristian Arntzen; AlkaidLab changes GPL-3.0-only) | <https://github.com/Themaister/pyrowave> / AlkaidLab fork |
  | Granite / Volk / Vulkan-Headers (`tools/pyrowave/`) | - | MIT / Apache-2.0 OR MIT | Khronos Group / Arseny Kapoulkine / Themaister |
  | Collapse Launcher game-settings & ZZZ key metadata (`assets/sparxie/`) | - | MIT (Copyright (c) neon-nyan / Collapse Launcher) | <https://github.com/CollapseLauncher/Collapse> |
  | NVIDIA DLSS / Optical Flow / RTX Video notices (`tools/hdr_enhanced/`) | - | NVIDIA SDK License / Notices | See `.runtime/sunshine/tools/hdr_enhanced/` |

### 2.2 Moonlight Web Stream (`moonlight-web`, Core Web Client/Server)
- **Upstream**: <https://github.com/MrCreativ3001/moonlight-web-stream>
- **Bundled Version**: `v3.0.2` (Windows x64 `web-server.exe` + `static/` frontend + WASM)
- **License**: **GNU General Public License v3.0 or later (`GPL-3.0-or-later`)**
- **Location**: `client/packages/moonlight-web-v3.0.2-windows.zip` (gitignored upstream archive; fetched dynamically in CI and extracted to `.runtime/moonlight-web/`)
- **Integration**: Wrapper generates `config.json`, serves/injects the 9 modular `schema=2` Web Overlay scripts (`direct_shim.js`, `plugin_core.js`, `qos_defaults.js`, `sunshine_sync.js`, `stats_hud.js`, `cursor_hide.js`, `game_mode.js`, `gyro_motion.js`, `touch_controls.js`) into HTML entrypoints, and applies checked runtime JS hooks (`patch_moonlight_js_checked`) without altering compiled `web-server.exe`.

### 2.3 coturn (STUN/TURN Relay)
- **Upstream**: <https://github.com/coturn/coturn>
- **Packaging**: Installed via Debian `apt` (`coturn`) inside the unified `luminoxe` server container
- **License**: **BSD-3-Clause**
- **Location**: `server/Dockerfile`, `server/entrypoint.py`, `server/docker-compose.yml`

### 2.4 EasyTier & Bundled Windows Drivers (Direct P2P Discovery & Signaling)
- **Upstream**: <https://github.com/EasyTier/EasyTier>
- **License**: **Apache-2.0**
- **Location**:
  - Windows runtime (`.runtime/easytier/easytier-core.exe`, downloaded & SHA-256 verified by `client/src/direct/bootstrap.py` and bundled by `client/build_installer.py`)
  - Android FFI native library (`android/app/src/main/jniLibs/arm64-v8a/libeasytier_ffi.so`) + full upstream license notice (`android/app/src/directLicenses/EasyTier-LICENSE.txt`)
- **Sub-components inside EasyTier Windows archive**:
  | Component | License | Role | Upstream |
  | --- | --- | --- | --- |
  | `wintun.dll` | **GPL-2.0** (precompiled signed driver) | Virtual Layer-3 TUN adapter | <https://www.wintun.net/> |
  | `Packet.dll` | Npcap / WinPcap redistribution terms | Packet capture helper bundled in EasyTier | <https://npcap.com/> |

---

## 3. Borrowed Assets, Public Data & Protocol/UX References

### 3.1 Application Icon (`client/assets/app.ico`)
- **Source**: Copied directly from **LizardByte/Sunshine** (<https://github.com/LizardByte/Sunshine>), `assets/web/images/sunshine.ico`.
- **License**: **GPL-3.0** (upstream Sunshine project artwork).
- **Note**: Replace with separate artwork if publishing under an independent brand.

### 3.2 Mainland China IPv4 CIDR Table (`server/hub/cn_cidrs.bin`)
- **Source**: Generated from **APNIC** public RIR delegation statistics (<https://ftp.apnic.net/apnic/stats/apnic/delegated-apnic-latest>, `apnic|CN|ipv4` records).
- **Usage**: Used by `server/hub/captcha.py` for offline CAPTCHA region selection.

### 3.3 Mobile Touch-Controls UX References
The browser overlay script `client/assets/web_overlay/touch_controls.js` draws mobile layout and on-screen control UX inspiration from the Moonlight Android ecosystem (implemented from scratch in browser JavaScript without copying Java/Kotlin source):
- **moonlight-stream/moonlight-android** (<https://github.com/moonlight-stream/moonlight-android>, **GPL-3.0**)
- **ClassicOldSong/moonlight-android / Artemis** (<https://github.com/ClassicOldSong/moonlight-android>, **GPL-3.0**)
- **qiin2333/moonlight-vplus** (<https://github.com/qiin2333/moonlight-vplus>, **GPL-3.0**)

### 3.4 Hardware Motion & Network Protocol Compatibility
- **Cemuhook DSU (`UDP :26760`) & Shared Controller HID** (`client/src/gyro_bridge.py`): Reads standard Cemuhook DSU telemetry (interoperable with **DS4Windows**, **BetterJoy**, **Handheld Companion**, **Flydigi Space Station**, **reWASD**) as well as shared HID IMU reports for **Sony DualShock 4**, **DualSense / DualSense Edge**, and **Nintendo Switch Pro / Joy-Con**.
- **Standard IETF & LAN Traversal Protocols** (`client/src/net_traversal.py`, `client/src/direct/`): Pure-Python implementations of **RFC 8445** (ICE / STUN `XOR-MAPPED-ADDRESS` + `MESSAGE-INTEGRITY` + `FINGERPRINT`), **RFC 6887** (`PCP`), **RFC 6886** (`NAT-PMP`), **UPnP IGD** (`SSDP + SOAP`), **mDNS** (`RFC 6762`), and public STUN probes (`stun.cloudflare.com:3478`).
- **W3C Browser Platform APIs** (`client/assets/web_overlay/`): Standard **WebRTC `getStats()`**, **WebHID**, **Gamepad API**, **Pointer Lock**, and **`DeviceMotionEvent`**.

> Note: No code or binaries from [fatedier/frp](https://github.com/fatedier/frp) are included in this repository.

---

## 4. File-by-File Inventory

| Repository Path | Role | Source / Upstream | License |
| --- | --- | --- | --- |
| `client/packages/Sunshine-Windows-AMD64-portable.zip` | Core host engine (unmodified, gitignored) | [AlkaidLab/foundation-sunshine](https://github.com/AlkaidLab/foundation-sunshine) | **GPL-3.0** (+ bundled sub-components) |
| `client/packages/moonlight-web-v3.0.2-windows.zip` | Core web streaming server/UI (unmodified, gitignored) | [MrCreativ3001/moonlight-web-stream](https://github.com/MrCreativ3001/moonlight-web-stream) | **GPL-3.0-or-later** |
| `.runtime/easytier/*`, `android/app/src/main/jniLibs/arm64-v8a/libeasytier_ffi.so` | Direct mode P2P signaling & mesh library | [EasyTier/EasyTier](https://github.com/EasyTier/EasyTier) | **Apache-2.0** (`wintun.dll`: **GPL-2.0**) |
| `client/assets/app.ico` | Application icon | [LizardByte/Sunshine](https://github.com/LizardByte/Sunshine) (`sunshine.ico`) | **GPL-3.0** |
| `coturn` in `server/Dockerfile` | STUN/TURN relay (bundled in single container) | [coturn/coturn](https://github.com/coturn/coturn) (Debian `coturn` package) | **BSD-3-Clause** |
| `server/hub/cn_cidrs.bin` | Compiled public IPv4 table | [APNIC](https://ftp.apnic.net/apnic/stats/apnic/delegated-apnic-latest) | Public RIR data |
| `client/assets/web_overlay/*.js`, `manifest.json` | 9 modular Web Overlay plugins (`schema=2`) | LumiNoxe overlay scripts (UX inspired by Moonlight Android / Artemis / moonlight-vplus; interfaces with `moonlight-web` & `foundation-sunshine`) | **GPL-3.0-or-later** |
| `server/Dockerfile`, `server/entrypoint.py`, `server/hub/*.py`, `install-server.sh` | Server gateway & single-container deployment wrapper | Wrapper code (depends on `aiohttp`, `python:3.12-slim`) | **GPL-3.0-or-later** |
| `client/run.py`, `setup_wizard.py`, `build_installer.py`, `client/src/**/*.py` | Windows dual-mode client, Direct E2EE, NAT traversal, OTA & installer builder | Wrapper code (`requests`, `aiohttp`, `cryptography`, `dnslib`, `segno`, `pystray`, `Pillow`, `PyInstaller`) | **GPL-3.0-or-later** |
| `android/app/src/main/**` | Android companion app (`full` & `lite` flavors) | LumiNoxe Kotlin/Chaquopy app (`Chaquopy`, `ZXing`, `AndroidX Core`, `EasyTier`) | **GPL-3.0-or-later** |

---

## 5. Runtime, Base Images & Python Dependencies

### 5.1 Runtime & Infrastructure
| Component | License | Usage | Upstream |
| --- | --- | --- | --- |
| Python (CPython 3.9+ / `python:3.12-slim` / Chaquopy `3.11`) | **PSF License Version 2** | Server container, Windows client & Android embedded Python | <https://www.python.org/> |
| OpenResty / Nginx (example config only; not bundled) | **BSD-2-Clause** | `server/nginx-existing-example.conf` | <https://nginx.org/> |

### 5.2 Direct Python Dependencies (`client/requirements.txt`, `server/hub/requirements.txt`, `android/app/build.gradle.kts`)
| Package | License | Usage | Upstream |
| --- | --- | --- | --- |
| `aiohttp` | **Apache-2.0** | `server/hub/app.py`, `client/src/tunnel.py` | <https://github.com/aio-libs/aiohttp> |
| `requests` | **Apache-2.0** | `client/src/hub_api.py`, `client/src/installer.py` | <https://github.com/psf/requests> |
| `cryptography` | **Apache-2.0 OR BSD-3-Clause** | `client/src/direct/` (`Ed25519`, `X25519`, `ChaCha20-Poly1305`), signed overlays, Android Chaquopy | <https://github.com/pyca/cryptography> |
| `dnslib` | **BSD-2-Clause** | `client/src/direct/bootstrap.py` & Android Chaquopy private mDNS (`224.0.0.251:47823`) | <https://github.com/paulc/dnslib> |
| `segno` | **BSD-3-Clause** | Optional QR pairing helper bundled in `LumiNoxeClient` | <https://github.com/heuer/segno> |
| `pystray` | **LGPL-3.0-or-later** | `client/src/ui.py` Windows system tray | <https://github.com/moses-palmer/pystray> |
| `Pillow` | **MIT-CMU (HPND)** | `client/src/ui.py`, `client/src/direct/desktop.py`, `qrgen.py` | <https://github.com/python-pillow/Pillow> |
| `PyInstaller` | **GPL-2.0-or-later with Bootloader Exception** | `client/build_installer.py` | <https://github.com/pyinstaller/pyinstaller> |

### 5.3 Notable Transitive Dependencies Bundled into `LumiNoxeClient`
| Package | License | Pulled In By |
| --- | --- | --- |
| `multidict`, `yarl`, `frozenlist`, `aiosignal`, `async-timeout`, `propcache` | **Apache-2.0** | `aiohttp` |
| `attrs` | **MIT** | `aiohttp` |
| `cffi`, `pycparser` | **MIT** / **BSD-3-Clause** | `cryptography` |
| `urllib3` | **MIT** | `requests` |
| `certifi` | **MPL-2.0** | `requests` |
| `charset-normalizer` | **MIT** | `requests` / `aiohttp` |
| `idna` | **BSD-3-Clause** | `requests` / `aiohttp` |

---

## 6. Android Companion Dependencies & Tooling (`android/`)

| Dependency / Plugin | Version | License | Role | Upstream |
| --- | --- | --- | --- | --- |
| `com.chaquo.python` (**Chaquopy**) | `16.1.0` | **MIT** | Embedded Python 3.11 bridge (`cryptography==42.0.8`, `dnslib==0.9.26`) | <https://github.com/chaquo/chaquopy> |
| `com.journeyapps:zxing-android-embedded` (**ZXing Android Embedded**) | `4.3.0` | **Apache-2.0** | Camera QR scanner for Direct host pairing | <https://github.com/journeyapps/zxing-android-embedded> |
| `com.google.zxing:core` (**ZXing**) | Transitive | **Apache-2.0** | QR decoding engine | <https://github.com/zxing/zxing> |
| `androidx.core:core` (**AndroidX Core**) | `1.13.1` | **Apache-2.0** | Edge-to-edge system window & compat helpers | <https://developer.android.com/jetpack/androidx/releases/core> |
| EasyTier Android FFI (`libeasytier_ffi.so`) | `arm64-v8a` | **Apache-2.0** | Decentralized P2P discovery (`android/app/src/directLicenses/EasyTier-LICENSE.txt`) | <https://github.com/EasyTier/EasyTier> |
| `org.jetbrains.kotlin.android` (**Kotlin**) | `2.0.21` | **Apache-2.0** | Android app language toolchain | <https://github.com/JetBrains/kotlin> |
| `com.android.application` (Android Gradle Plugin) & Gradle | `8.7.3` / `8.10.2` | **Apache-2.0** | Android APK build system | <https://developer.android.com/studio/releases/gradle-plugin> |

---

## 7. Redistribution & CI Notes

1. `client/build_installer.py` automatically bundles `LICENSE`, `LICENSE_cn.md`, `NOTICE`, `NOTICE_cn.md`, `THIRD_PARTY_LICENSES.md`, and `THIRD_PARTY_LICENSES_cn.md` into the installed root directory, while preserving `.runtime/sunshine/LICENSE`, `NOTICE`, `licenses/`, and `tools/` verbatim.
2. Android APK builds embed `android/app/src/directLicenses/EasyTier-LICENSE.txt` inside app assets.
3. GitHub Actions CI ([`.github/workflows/build-and-release.yml`](./.github/workflows/build-and-release.yml)) fetches upstream Windows binaries dynamically via `.github/scripts/fetch_upstream_win_pkgs.py` rather than storing large binary ZIPs in Git history.
4. Any redistribution of `LumiNoxe-Setup.exe`, Android APKs, or server containers must comply with `GPL-3.0-or-later` source availability requirements and preserve all upstream copyright notices.
5. Do not use the "Foundation Sunshine" name/logo as branding; replace `client/assets/app.ico` if distributing publicly as an independent brand.
