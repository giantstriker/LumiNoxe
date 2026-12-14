> **English | [简体中文](./THIRD_PARTY_LICENSES_cn.md)**

# Third-Party Licenses & Upstream Attributions

LumiNoxe is a lightweight packaging and deployment wrapper built on top of **Foundation Sunshine**, **Moonlight Web Stream (`moonlight-web`)**, and **coturn**. All core streaming, capture, encoding, playback, and relay functionality is implemented by those upstream open-source projects.

This document records every upstream binary, borrowed asset, public dataset, UX reference, and dependency included or referenced by this repository.

---

## 1. License Scope

- **Wrapper License**: **GNU General Public License v3.0 or later (`GPL-3.0-or-later`)**
- **Full Legal Text**: [LICENSE](./LICENSE) (Chinese summary: [LICENSE_cn.md](./LICENSE_cn.md))
- Because this packaging bundles and integrates **Foundation Sunshine (`GPL-3.0`)** and **moonlight-web-stream (`GPL-3.0-or-later`)**, and uses **pystray (`LGPL-3.0-or-later`)**, the wrapper scripts are distributed under `GPL-3.0-or-later` to stay fully compatible with all upstream licenses.

---

## 2. Core Upstream Software (Bundled / Referenced)

### 2.1 Foundation Sunshine (Core Streaming Host)
- **Upstream**: <https://github.com/AlkaidLab/foundation-sunshine>
- **Further Upstream**: <https://github.com/SunshineStream/Sunshine> / <https://github.com/LizardByte/Sunshine>
- **Bundled Version**: `v2026.1202.61647.杂鱼` (Windows AMD64 Portable)
- **License**: **GNU General Public License v3.0 (`GPL-3.0`)**
- **Location**: `client/packages/Sunshine-Windows-AMD64-portable.zip` (extracted to `.runtime/sunshine/` during installation)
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
- **Location**: `client/packages/moonlight-web-v3.0.2-windows.zip` (extracted to `.runtime/moonlight-web/`)
- **Integration**: Wrapper writes `config.json` and injects `stats_hud.js` & `touch_controls.js` into `stream.html` without modifying upstream binaries.

### 2.3 coturn (STUN/TURN Relay)
- **Upstream**: <https://github.com/coturn/coturn>
- **Packaging**: Installed via Debian `apt` (`coturn`) inside the unified `luminoxe` server container
- **License**: **BSD-3-Clause**
- **Location**: `server/Dockerfile`, `server/entrypoint.py`, `server/docker-compose.yml`

---

## 3. Borrowed Assets, Public Data & UX References

### 3.1 Application Icon (`client/assets/app.ico`)
- **Source**: Copied directly from **LizardByte/Sunshine** (<https://github.com/LizardByte/Sunshine>), `assets/web/images/sunshine.ico`.
- **License**: **GPL-3.0** (upstream Sunshine project artwork).
- **Note**: Replace with separate artwork if publishing under an independent brand.

### 3.2 Mainland China IPv4 CIDR Table (`server/hub/cn_cidrs.bin`)
- **Source**: Generated from **APNIC** public RIR delegation statistics (<https://ftp.apnic.net/apnic/stats/apnic/delegated-apnic-latest>, `apnic|CN|ipv4` records).
- **Usage**: Used by `server/hub/captcha.py` for offline CAPTCHA region selection.

### 3.3 Mobile Touch-Controls UX References
The browser overlay script `client/assets/web_overlay/touch_controls.js` takes mobile layout and on-screen control UX inspiration from the Moonlight Android ecosystem (re-implemented in browser JavaScript without copying Java/Kotlin source):
- **moonlight-stream/moonlight-android** (<https://github.com/moonlight-stream/moonlight-android>, **GPL-3.0**)
- **ClassicOldSong/moonlight-android / Artemis** (<https://github.com/ClassicOldSong/moonlight-android>, **GPL-3.0**)
- **qiin2333/moonlight-vplus** (<https://github.com/qiin2333/moonlight-vplus>, **GPL-3.0**)

> Note: No code or binaries from [fatedier/frp](https://github.com/fatedier/frp) are included in this repository.

---

## 4. File-by-File Inventory

| Repository Path | Role | Source / Upstream | License |
| --- | --- | --- | --- |
| `client/packages/Sunshine-Windows-AMD64-portable.zip` | Core host engine (bundled unmodified) | [AlkaidLab/foundation-sunshine](https://github.com/AlkaidLab/foundation-sunshine) | **GPL-3.0** (+ bundled driver/library licenses) |
| `client/packages/moonlight-web-v3.0.2-windows.zip` | Core web streaming server/UI (bundled unmodified) | [MrCreativ3001/moonlight-web-stream](https://github.com/MrCreativ3001/moonlight-web-stream) | **GPL-3.0-or-later** |
| `client/assets/app.ico` | Borrowed icon | [LizardByte/Sunshine](https://github.com/LizardByte/Sunshine) (`sunshine.ico`) | **GPL-3.0** |
| `coturn` in `server/Dockerfile` | STUN/TURN relay (bundled in single server container) | [coturn/coturn](https://github.com/coturn/coturn) (Debian `coturn` package) | **BSD-3-Clause** |
| `server/hub/cn_cidrs.bin` | Compiled public IPv4 table | [APNIC](https://ftp.apnic.net/apnic/stats/apnic/delegated-apnic-latest) | Public RIR data |
| `client/assets/web_overlay/touch_controls.js`<br>`server/hub/touch_controls.js` | Browser overlay script (touch controls, 104-key board, gamepad mode switch, reconnect) | UX inspired by Moonlight Android / Artemis / moonlight-vplus; interfaces with `moonlight-web` & `foundation-sunshine` | **GPL-3.0-or-later** |
| `client/assets/web_overlay/stats_hud.js`<br>`server/hub/stats_hud.js` | Browser overlay script (compact WebRTC stats HUD) | Uses W3C WebRTC `getStats()` on `moonlight-web` | **GPL-3.0-or-later** |
| `server/Dockerfile`, `server/entrypoint.py`, `server/hub/*.py`, `server/init.sh`, `server/*.example*` | Server gateway & single-container deployment wrapper | Wrapper code (depends on `aiohttp`, `python:3.12-slim`) | **GPL-3.0-or-later** |
| `client/run.py`, `setup_wizard.py`, `build_installer.py`, `build.bat`, `*.spec`, `client/src/*.py` | Windows installer & launcher wrapper scripts | Wrapper code (depends on `requests`, `aiohttp`, `pystray`, `Pillow`, `PyInstaller`) | **GPL-3.0-or-later** |

---

## 5. Runtime, Base Images & Python Dependencies

### 5.1 Runtime & Infrastructure
| Component | License | Usage | Upstream |
| --- | --- | --- | --- |
| Python (CPython 3.9+ / `python:3.12-slim`) | **PSF License Version 2** (Debian base packages under their respective licenses) | Server container & client runtime | <https://www.python.org/> |
| OpenResty / Nginx (example config only; not bundled) | **BSD-2-Clause** | `server/nginx-existing-example.conf` | <https://nginx.org/> |

### 5.2 Direct Python Dependencies (`requirements.txt`)
| Package | License | Usage | Upstream |
| --- | --- | --- | --- |
| `aiohttp` | **Apache-2.0** | `server/hub/app.py`, `client/src/tunnel.py` | <https://github.com/aio-libs/aiohttp> |
| `requests` | **Apache-2.0** | `client/src/hub_api.py`, `client/src/installer.py` | <https://github.com/psf/requests> |
| `pystray` | **LGPL-3.0-or-later** | `client/src/ui.py` | <https://github.com/moses-palmer/pystray> |
| `Pillow` | **MIT-CMU (HPND)** | `client/src/ui.py` | <https://github.com/python-pillow/Pillow> |
| `PyInstaller` | **GPL-2.0-or-later with Bootloader Exception** | `client/build_installer.py` | <https://github.com/pyinstaller/pyinstaller> |

### 5.3 Notable Transitive Dependencies Bundled into `LumiNoxeClient`
| Package | License | Pulled In By |
| --- | --- | --- |
| `multidict`, `yarl`, `frozenlist`, `aiosignal`, `async-timeout` | **Apache-2.0** | `aiohttp` |
| `attrs` | **MIT** | `aiohttp` |
| `urllib3` | **MIT** | `requests` |
| `certifi` | **MPL-2.0** | `requests` |
| `charset-normalizer` | **MIT** | `requests` / `aiohttp` |
| `idna` | **BSD-3-Clause** | `requests` / `aiohttp` |
| `cryptography` (when installed in build environment) | **Apache-2.0 OR BSD-3-Clause** | TLS/SSL toolchain |

---

## 6. Redistribution Notes

1. `client/build_installer.py` automatically bundles `LICENSE`, `LICENSE_cn.md`, `NOTICE`, `NOTICE_cn.md`, `THIRD_PARTY_LICENSES.md`, and `THIRD_PARTY_LICENSES_cn.md` into the installed root directory, while preserving `.runtime/sunshine/LICENSE`, `NOTICE`, `licenses/`, and `tools/` verbatim.
2. Any redistribution of `LumiNoxe-Setup.exe` or server containers must comply with GPL-3.0 source availability requirements and preserve upstream copyright notices.
3. Do not use the "Foundation Sunshine" name/logo as branding; replace `client/assets/app.ico` if distributing publicly as an independent brand.
