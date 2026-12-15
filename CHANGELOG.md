> **English | [简体中文](./CHANGELOG_cn.md)**

# Changelog

All notable changes to LumiNoxe are documented in this file.

## [v1.0.3] - 2026-12-16

### Added
- **Modular Frontend Plugin Runtime & Same-Account Lossless Peer Sync (`schema=2`, `r78`)**: Decoupled all frontend enhancements (`plugin_core`, `qos_defaults`, `sunshine_sync`, `stats_hud`, `cursor_hide`, `game_mode`, `gyro_motion`, `touch_controls`) into a client-hosted modular bundle with an in-app Plugin Manager, per-button micro-serial badges (`#xxxx` / `↑xxxx`), client version badges, and automatic lossless distribution across all nodes under the same account.
- **Unified Game Mode (3D Infinite Turning + Dual-End IME Lock + Local-First Mouse Feel)**:
  - Reliable Pointer Lock + `MouseMoveRelative` 360° infinite turning via the single **Game Mode** button (`Ctrl+Alt+L` hotkey, or `Relative` mouse mode), with fullscreen `keyboard.lock()`, Promise/cooldown verification, and `mousedown` + `click` re-lock fallback.
  - Local-first mouse feel (Plan A): preserves local OS/touchpad curve (`Local OS` vs `Raw Input`), removes browser window-size distortion with 1:1 sub-pixel scaling (`0.20×–3.00×`), and neutralizes remote host Windows mouse acceleration (`SystemParametersInfoW` in-memory only, auto-restored).
  - Dual-end IME suppression (local browser `TEXT_INPUT_TYPE_NONE` + local/remote Win32 `_WinImeLocker`).
- **Deep Foundation Sunshine Integration (`sunshine_sync`)**: Seamlessly merges deduplicated Sunshine encoder, bitrate, audio, microphone, and gamepad settings into Moonlight Web's native pre-stream panel (2-column desktop layout with `?` tooltips) over both WAN and LAN (`:8092` local bridge with automatic firewall rule).
- **Refactored Sidebar Shell & Long-Press `Esc` Trigger**: Independent stream-edge-anchored floating trigger handle (`#lp-sidebar-handle`), 550ms long-press `Esc` to open sidebar cleanly without leaking `Esc`, priority-grouped 2-column button ordering with a full-width bottom `Exit Stream` button, non-overlapping top HUD / 10-second fade-out Game Mode notifications, full sidebar mouse/wheel event isolation (zero click pass-through in fullscreen Game Mode), and permanent hiding of obsolete legacy buttons.
- **Motion & Gyro Passthrough (`gyro_motion`)**: Phone gyroscope + WebHID PS4/PS5/Switch controller gyro passthrough with player/world/local space modes, calibration, and mouse/stick mapping.
- **Hide Local Cursor (`cursor_hide`) & Self-Stream Guard**: Default-hidden local cursor on stream canvas (auto-restored on sidebar/popups/outside window) and low-level local + remote self-stream prevention.
- **Click-Only Stream Takeover & P2P Exemption**: Requires explicit click to request/take over a stream (F5 refresh never hijacks), newer request preempts older stream, P2P direct streams across different hosts are exempt from cloud relay caps, and hidden-HUD real-time ICE monitoring detects P2P→TURN fallback in <100ms.
- **One-Shot Zero-Extra-Tap Fullscreen**: Enters fullscreen once synchronously on stream launch (same-document host iframe) without re-forcing fullscreen after exit.

### Fixed
- WebRTC P2P / IPv6 / Trickle ICE immediate candidate flush (`setAnswer` 0ms + 30ms batching + retry), accurate W3C `transport.selectedCandidatePairId` HUD reporting (`P2P(v6)` / `P2P(srflx)` / `TURN(relay)`), and single-interface `coturn` `relay-ip` binding.
- Fixed client startup `app_base_dir` import bug, Sunshine API `403` (`Origin`/`Referer` headers), Windows touchscreen false-positive `IS_TOUCH` gating desktop Pointer Lock, and non-admin disabling of the `SYSTEM` boot service checkbox.
- Unmodified upstream Foundation Sunshine binaries preserved 100% intact for lossless future Sunshine upgrades.

## [v1.0.1] - 2026-12-14

### Added
- One-line Linux server installer (`install-server.sh`) with CLI flags for custom `--host`, `--hub-port`, `--turn-port`, `--relay-range`, `--max-streams`, `--mirror`, and `--upgrade`.
- Automated multi-arch (`linux/amd64` + `linux/arm64`) Docker Hub publishing (`giantsriker/luminoxe`).
- Mobile 2-finger pinch-zoom (`1.0x–4.0x`) and 3-finger pan with pixel-accurate direct touch and 1-tap reset pill.
- Dual-end NAT type detection (browser dual-STUN + Windows host RFC 5389 STUN probe) shown in the Stats HUD.

### Changed & Fixed
- Redesigned Stats HUD into a compact top-center 2-line horizontal bar.
- Locked sidebar mode indicator to read-only `Local Stream` when streaming over LAN (`192.168.x.x` / `10.x.x.x`), without applying WAN WSS 8 Mbps throttling on LAN.
- Fixed false LAN detection across two different LANs sharing the same `192.168.x.x` subnet by requiring same router public IP + `/24` match + active reachability ping probe.

## [v1.0.0] - 2026-12-14

### Server (`server/`)
- Unified single-container Docker deployment (`luminoxe`: `luminoxe-hub` + `coturn`, with `[hub]` / `[coturn]` prefixed logs and bilingual `.env.example` / `docker-compose.yml` comments).
- Multi-user isolated portal with first-run `/setup`, `/admin` invite-code management, salted `scrypt` (off-thread async) + `SHA-256` hashed persistence with `.bak` corruption protection, and offline region-aware SVG CAPTCHA.
- Multiplexed WSS reverse-proxy tunnel (`/lp-tunnel`) with `TCP_NODELAY`, disabled double compression (`compress=False`), bounded video queues (`maxsize=256`), keyframe-safe backpressure flushing, and content-addressed `ETag / 304` patched JS caching.
- Per-account single-stream preemption (`MAX_STREAMS_PER_USER=1`) across both WSS and WebRTC, plus same-browser `BroadcastChannel` single-window enforcement.
- Same-LAN `/24` & router IP verification with automatic local LAN stream switching and host context-menu `"Local Stream"` shortcut.

### Client (`client/`)
- Standalone Windows installer (`LumiNoxe-Setup-v1.0.0-win-x64.exe`) bundling portable Foundation Sunshine and `moonlight-web` (`v3.0.2`), with upgrade lock resilience and silent install/uninstall support.
- Optional Windows `SYSTEM` boot service (`LumiNoxeBootService` + `SunshineService`) for lock-screen / UAC remote control, fine-grained config reload (`plan_reload`), and exponential restart backoff.
- Automatic Windows Firewall inbound allow rule registration for `web-server.exe` and `0.0.0.0` LAN listening.
- Browser overlay scripts (`qos_defaults.js`, `stats_hud.js`, `touch_controls.js`): Safe Mode (WSS 443) vs High-FPS (WebRTC) toggle with fullscreen auto-restore, compact Stats HUD (real-time WSS bitrate & RTT + diagnostics ring buffer), smart AFK / background bitrate saver, 104-key virtual keyboard, Xbox/PS4/NS gamepad mode switcher, direct touch default, auto-language detection, and mobile fullscreen default.
