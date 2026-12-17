> **English | [简体中文](./CHANGELOG_cn.md)**

# Changelog

All notable changes to LumiNoxe are documented below.

## [v1.1.0] - 2026-12-17

### Added & Changed
- **Merged Dual-Mode Client (`Hub 云网关` ↔ `Direct 直连`)**:
  - Integrated decentralized Direct P2P mode (`client/src/direct/`) into Windows and Android (`full` dual-mode & `lite` direct-only flavors) with in-place mode switching and preserved `client_mode` / `last_mode` autostart & `SYSTEM` boot reconnection.
  - Added Ed25519 + X25519 + ChaCha20-Poly1305 obfuscated Wire v2 direct links, Windows DPAPI & Android Keystore secret storage (`SecureVault`), auto-fetched EasyTier runtime, pure-Python QR pairing (`qrgen.py`), and desktop/mobile P2P incremental overlay OTA sync.
- **Unified Warm Paper UI & Responsive Layout**:
  - Unified Hub and Direct headers, top-level admin elevate controls, equal-width 3-tab capsule bar (`uniform="seg_tab"`), fixed-size bottom action slots, shared log toolbar dimensions, 360p–4K responsive 2-column card grids, and unified Android 3-tab UI (`WarmUiKit`).
- **Fixes & Hardening**:
  - Fixed Android `WebView` desktop UA/viewport scaling, exit-stream modal touch pass-through, legacy PyInstaller hidden imports (`tkinter.font`, `PIL.ImageDraw`, `dnslib`, `segno`, `cryptography`), and Windows installer bundling of `src/direct/*.py` + `.runtime/easytier/`.

## [v1.0.7] - 2026-12-16
- Split ⚡ FPS Mode into **Relay** (`1–25 Mbps`) and **P2P** (`up to 40 Mbps / 90 FPS`) sub-profiles; added NAT 3↔4 birthday-paradox collaborative punching (`ota_r13`) and Windows virtual TUN bypass via `IP_UNICAST_IF` (`ota_r18`).
- Added Hub RAM direct-serving + gzip + immutable caching for pre-stream JS assets, zero-copy high-priority UDP forwarding (`ota_r20`–`r21`), `16ms` WAN playout delay hint, and default-off ABR (`lp_abr_enabled_v2`) with freeze circuit-breaker.

## [v1.0.6] - 2026-12-16
- Added separate Safe Mode (`5 Mbps`, WSS) and FPS Mode (`15 Mbps`, P2P-first) video profiles (`r89`–`r90`).
- Enabled single-pass P2P setup in FPS Mode via dual-stack IPv6 STUN (`stun.cloudflare.com:3478`) and pre-answer outbound IPv6 SPI pinholing.

## [v1.0.5] - 2026-12-16
- Added ~265 KB A/B dual-slot incremental client OTA updater (`ota_updater.py`) with path whitelist, SHA-256 verification, isolated `--self-test --ota-probe-dir` check, and automatic 2-boot rollback.
- Fixed Trickle IPv6 bidirectional STUN rewrite and preserved admin/`SYSTEM` boot services on installer upgrades.

## [v1.0.4] - 2026-12-16
- Added dual-stack IPv6 UDP bridge (`net_traversal.py`), `PCP/NAT-PMP/UPnP` port mapping, Tailscale-style `NetCheck`, post-relay `/p2p-probe` upgrade prompts, single-sided TURN deduplication, interactive network diagnostics modal, and 1-hour idle auto-disconnect.

## [v1.0.3] - 2026-12-16
- Refactored browser enhancements into modular client-hosted overlay plugins (`schema=2`) with same-account peer sync.
- Added Game Mode (3D infinite Pointer Lock + local mouse curve + dual-end IME suppression), Sunshine pre-stream settings sync, long-press `Esc` sidebar, phone/WebHID controller gyro passthrough (`gyro_motion.js`), and default cursor hiding.

## [v1.0.1] - 2026-12-14
- Added one-line server installer (`install-server.sh`), multi-arch Docker Hub builds (`giantsriker/luminoxe`), mobile pinch-zoom, dual-end NAT detection, and compact 2-line Stats HUD with subnet-verified LAN auto-switching.

## [v1.0.0] - 2026-12-14
- Initial release: single-container Gateway + `coturn` (`server/`), standalone Windows GUI installer (`client/`), optional `SYSTEM` boot service, multiplexed `/lp-tunnel`, and core browser overlay scripts.
