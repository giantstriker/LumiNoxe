> **English | [简体中文](./CHANGELOG_cn.md)**

# Changelog

All notable changes to LumiNoxe are documented in this file.

## [v1.0.7] - 2026-12-16

### Added
- **Independent Relay & P2P Sub-Modes under FPS Mode (`r100`–`r105`, `ota_r14`–`ota_r21`)**:
  - Split pre-stream `⚡ FPS Mode` Video Settings into two isolated sub-mode panels: **☁️ Relay** (`1000–25000 Kbps`, `10–480 FPS`) and **🔗 P2P** (up to **40000 Kbps** / **90 FPS**), each storing bitrate, FPS, resolution, and custom dimensions independently and aligning live runtime bitrate automatically across Hub and LAN APIs.
- **Role-Aware Asymmetric NAT 3 ↔ NAT 4 Birthday-Paradox Collaborative Punching (`ota_r13`)**:
  - Upgraded Helper ↔ Host aggressive UDP punching so Symmetric NAT 4 acts as a 256-socket `opener` targeting the Cone NAT 3 peer's fixed mapped port while Cone NAT 1–3 acts as a fixed-socket `scanner`, plus explicit sender-role framing, `X-LP-Local-Helper` fallback matching, and verified real-packet IPv6 UDP probing.
- **Automatic Windows Kernel-Level Virtual TUN Bypass (`IP_UNICAST_IF`, `ota_r18`)**:
  - Detects when local proxy TUN adapters (Clash / Mihomo Meta, Sing-box, VPN TUNs) hijack public IPv4 UDP routes and binds WAN NAT probes and P2P UDP sockets directly to the physical NIC via Winsock `IP_UNICAST_IF` (pure `iphlpapi.GetIpAddrTable`, zero subprocess overhead) without requiring users to disable their proxy.
- **Hub Direct-Serve, Gzip & Immutable Caching for Pre-Stream Assets**:
  - Cloud Hub now serves `/lp-overlay/*.js` directly from RAM cache (0 WSS tunnel round-trips + gzip + immutable caching) and caches/gzips `index.js`, `common.js`, `stream.js`, `478.js`, `*.svg`, and `*.png`, drastically cutting pre-stream page load times.

### Performance & Fixes
- **Zero-Copy High-Priority UDP Relay & IPv6 Bridge (`ota_r20`–`ota_r21`)**:
  - Switched both `_AggressivePunchSession` and `_IPv6UdpBridgeSession` hot paths to pre-allocated `bytearray` + `memoryview` + `recvfrom_into` zero-copy forwarding, elevated Windows relay thread priority (`ABOVE_NORMAL_PRIORITY_CLASS` + `THREAD_PRIORITY_HIGHEST`), prioritized reverse mouse/keyboard/RTCP control packets with 32-packet video batch fairness, disabled Windows `SIO_UDP_CONNRESET (10054)`, and added RFC 7983 media-peer locking + STUN `txid` routing to block backup ICE probes from hijacking video RTP.
- **WebRTC Playout Pacing, ABR Circuit Breaker & Warm Paper UI Polish (`r101`–`r105`)**:
  - Set `playoutDelayHint` to `16ms` on remote WAN links (`0ms` on LAN) to absorb natural internet jitter without VSync frame skips; migrated experimental ABR to `lp_abr_enabled_v2` (default OFF) with a 25s cooldown, freeze circuit-breaker, and in-stream toggle button; trimmed redundant 200ms/400ms stream DOM timers; and redesigned host list cards with high-contrast dark-espresso display wells so white monitor icons are crisp on light paper cards.

## [v1.0.6] - 2026-12-16

### Added & Changed
- **Independent Per-Mode Video Profiles (`r89`–`r90`)**: Added a native dual-mode video profile switcher (`⚡ FPS Mode` vs `🛡️ Safe Mode`) at the top of pre-stream Video Settings so Bitrate, FPS, Resolution, and Custom Width/Height are saved independently per mode and applied automatically when switching modes or launching streams.
  - Default bitrates tuned to **5 Mbps** (`5000 Kbps`) for Safe Mode and **15 Mbps** (`15000 Kbps`) for FPS Mode; Smart ABR now defaults to **OFF** (opt-in inside Diagnostics) so jitter never silently throttles configured stream bitrates.
- **Seamless Single-Pass Auto-P2P in FPS Mode + Dual-Stack IPv6 STUN (`ota_r3`, `r90`)**:
  - Browser pre-gathers global IPv6 candidates before `POST /api/host/stream/webrtc` (with Hub `OPTIONS Link` injecting dual-stack `stun:stun.cloudflare.com:3478` so Chrome/Edge reveals real IPv6 `srflx` even behind `.local` mDNS privacy) and sends them via `X-LP-Browser-Cands`.
  - Host `IPv6UdpBridge` fires 3 outbound IPv6 SPI pinhole waves **before** returning Answer SDP, filters synthetic punch ACKs (`_punch_txids`), and binds cleanly to the primary LAN host candidate.
  - Eliminated mid-stream disconnect-to-upgrade reload loops and banners; Safe Mode stays pure undisturbed WSS fallback.

## [v1.0.5] - 2026-12-16

### Added
- **A/B Dual-Slot Safe Incremental Client OTA Auto-Updater (`client/src/ota_updater.py`, `ota_r1`, ~265 KB)**:
  - Minor client updates (all Python modules in `client/src/*.py` + all frontend plugins in `client/assets/web_overlay/*`) now push automatically across same-account remote Windows hosts over the existing WSS reverse tunnel (plus owner-authenticated `GET /lp-api/ota/status` and `POST /lp-api/ota/upload` endpoints) — **360× smaller** than a 95 MB full installer, with zero manual reinstalls.
  - **Zero-Brick Safeguards**: strict path whitelist & gzip/per-file SHA-256 validation, isolated `.staging` pre-activation verification (`LumiNoxeClient.exe --self-test --ota-probe-dir`), A/B dual-slot switching (`slot_a` / `slot_b`) via a high-priority `sys.meta_path` bootloader ahead of PyInstaller's `PyiFrozenImporter`, idle-only silent background restart (waits until active streams & Sunshine sessions finish; never stops `SunshineService`), and automatic rollback to the previous stable slot or built-in binary if a newly staged version fails to confirm Hub health within 2 boot attempts.
- **Bidirectional IPv6 UDP Bridge Outbound SPI Punching & STUN Reverse Rewrite (`r88`)**:
  - Added outbound IPv6 SPI firewall pinhole punching from Offer SDP and Trickle `PATCH` candidates plus reverse (`IPv6 → IPv4`) STUN `XOR-MAPPED-ADDRESS` rewrite with RFC 5389/8445 re-signing so IPv6 P2P upgrades connect cleanly behind stateful home router firewalls.
  - Added a 5-second Stage-1 P2P upgrade watchdog and 5-minute failed-upgrade cooldown to prevent repetitive "P2P Ready" notifications when direct upgrade fails.

### Fixed
- **Reinstall Administrator / `NT AUTHORITY\SYSTEM` Privilege Loss (`client/setup_wizard.py`)**:
  - Fixed a bug where running the setup wizard to upgrade an existing installation left behind `.runtime/logs/service_stop.flag`, failed to restart `SunshineService` and `LumiNoxeBootService`, and relaunched `LumiNoxeClient.exe` without Administrator elevation.
  - The setup wizard now detects prior elevated / SYSTEM service installations, cleans stale `.ota/` and `service_stop.flag`, restores `SunshineService` and `LumiNoxeBootService`, and relaunches `LumiNoxeClient.exe` with elevation preserved.
- **Strict-Mode `ReferenceError` in `qos_defaults.js` (`r87`)**: Fixed block-scoped `ensureDcutrCoordinated` / `startStage1Watchdog` declarations under `"use strict"` that could block `OPTIONS /host/stream/webrtc` on WAN.

## [v1.0.4] - 2026-12-16

### Added
- **Zero-Modification Dual-Stack IPv6 UDP Bridge & NAT Traversal Engine (`client/src/net_traversal.py`)**:
  - Overcomes upstream `moonlight-web v3.0.2`'s IPv4-only UDP binding by creating per-session IPv6 UDP bridges with per-peer isolated LAN IPv4 sockets, injecting high-priority IPv6 `host` candidates into Answer SDP, and rewriting STUN `0x0101` `XOR-MAPPED-ADDRESS` (IPv4→IPv6) with RFC 5389/8445 `MESSAGE-INTEGRITY` + `FINGERPRINT` re-signing; automatically registers an inbound Windows Firewall rule for the IPv6 UDP bridge.
  - Automatic gateway port mapping (`PCP → NAT-PMP → UPnP IGD`) for a fixed WebRTC UDP range (`48550–48565`) with lease renewal and teardown, plus Tailscale-style `NetCheck` (NAT mapping behavior, CGNAT `100.64.0.0/10`, double-NAT, IPv6 UDP outbound) and 20s network-change monitoring.
- **ZeroTier-Style Post-Relay P2P Probing & Upgrade (`P2PProbeResponder` + `/p2p-probe`)**: Periodically probes direct dual-stack IPv4/IPv6 reachability & RTT (`+3s/+10s/+30s/+60s` and on network change) via a pure-stdlib ICE-Lite STUN responder while streaming over TURN/WSS, offering a 1-click (or optional auto) upgrade pill without dropping the Sunshine session.
- **libp2p DCUtR Pre-Stream Coordination & Single-Sided TURN (`/p2p-coordinate`)**: Exchanges host/browser capabilities with WSS `p2p_prepare` warmup and adaptive strategy selection; strips redundant host `typ relay` candidates when host UDP outbound is open to eliminate double-TURN hops (with automatic Stage-2 fallback safety).
- **Layer 2/3 Network Quality Diagnostics & Adaptive Streaming (`r86`)**:
  - **Smart Adaptive Bitrate (ABR)**: Smoothly adjusts Foundation Sunshine's live encoder bitrate (`/api/runtime/bitrate`) on sustained packet loss or Bufferbloat and recovers gently when clean (cooperating with AFK mode).
  - **UDP Burst Telemetry & Bounded Micro-Pacing**: Tracks 1ms burst peaks on the IPv6 UDP forwarding path and smooths extreme keyframe bursts within a strict `≤1.5ms` cap.
  - **Interactive Network Quality Diagnostics Modal**: Accessible from the top Stats HUD (`诊断`), featuring real-time jitter buffer (`jitterBufferMs`), 6-class bottleneck analysis (including UDP throttling & Bufferbloat detection), 1-click HTTPS/TCP vs WebRTC UDP & Bufferbloat benchmark, **2→5→10→15→20 Mbps Sunshine stepped bitrate test**, and 3 connection preferences (`p2p_prefer` / `quality_first` / `p2p_only`).
- **Server Relay & 3-KPI Telemetry Upgrade**: Expanded default `coturn` relay range to `49160–49359` (200 ports, `total-quota=100`); automatic `TURN TCP` (+ optional `TURNS 443` & `TURN_AUTH_SECRET` ephemeral HMAC credentials) injection on `OPTIONS Link` headers; `/ice-diag` tracks **first P2P rate**, **final P2P rate**, and **P2P duration ratio**.
- **Session Lifecycle Guards**: Automatic `/api/host/cancel` on tab close/exit (skipping mode-switch reloads & preempted tabs) and 1-hour idle auto-disconnect with 59-minute countdown and gamepad activity tracking.

### Changed & Fixed
- **Trimmed STUN List**: Replaced slow/blocked third-party STUN servers (such as `stun.l.google.com`) with self-hosted STUN + fast regional STUN to eliminate 4-second backend ICE gathering stalls.
- **Absolute Tap-to-Move `localCursor` Touch Mode**: Converted `localCursor` touch mode from relative trackpad deltas to direct absolute tap/drag cursor positioning.
- **Core & UX Fixes (`r79`–`r86`)**: Fixed upstream Moonlight Web `sendBatchedInputs()` 120Hz `MouseMoveAbsolute` spam that pinned the remote cursor during gyro mouse-aim; fixed AFK button `undefined` sidebar overflow, removed sidebar button index badges, enforced `minmax(0, 1fr)` grid stability, fixed Game Mode focus/click drift, and added compact phone-landscape scrollable sidebar layout.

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
