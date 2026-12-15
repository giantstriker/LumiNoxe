# LumiNoxe v1.0.3 Release Notes

> **Release Date:** 2026-12-16 | **Overlay Bundle:** `r78` (`schema=2`, 8 modular plugins)

## Highlights

### 1. Modular Frontend Plugin Runtime & Lossless Peer Sync (`r78`)
- All web enhancements are now modularized into 8 client-hosted plugins (`plugin_core`, `qos_defaults`, `sunshine_sync`, `stats_hud`, `cursor_hide`, `game_mode`, `gyro_motion`, `touch_controls`) with an in-app **Plugin Manager**, subtle per-button micro-serial badges (`#xxxx` / `↑xxxx`), and client version indicators.
- Nodes signed in under the same account automatically sync the newest frontend plugin bundle through the Hub with zero downtime and no manual reinstallation.

### 2. Unified Game Mode — 3D Infinite Turning + Dual-End IME Lock + Local-First Mouse Feel
- **3D 360° Infinite Turning**: Merged into the single **🎮 Game Mode** sidebar button (and `Ctrl+Alt+L` hotkey; also supported via `Mouse Mode → Relative`). Engages verified Pointer Lock + `MouseMoveRelative` with zero screen-edge clamping, fullscreen `keyboard.lock()` (so short `Esc` opens in-game menus without dropping lock), cooldown detection, and `mousedown` + `click` re-lock fallback.
- **Local-First Mouse Feel (Plan A)**: Preserves your local Windows/touchpad mouse sensitivity & acceleration curve by default (`Local OS` / `Raw Input` toggle + `0.20×–3.00×` fine slider), eliminates browser window-size scaling distortion via 1:1 sub-pixel accumulation, and temporarily neutralizes remote host Windows mouse acceleration in-memory via Win32 `SystemParametersInfoW` (auto-restored on exit; never modifies the controlling PC).
- **Dual-End IME Suppression**: Locks local browser focus to non-editable `#input` (`TEXT_INPUT_TYPE_NONE`) and engages Win32 `_WinImeLocker` so every keypress arrives as a raw hardware key signal.

### 3. Refactored Sidebar, Long-Press `Esc` & Zero Click Pass-Through
- Independent stream-edge-anchored floating trigger button (`#lp-sidebar-handle`) and 550ms long-press `Esc` to open the sidebar cleanly without leaking `Esc` to the remote game.
- Priority-grouped 2-column sidebar button layout (`Game Mode / Fullscreen` → `Stats HUD / Mode Switch` → `Hide Cursor / Virtual Keyboard` → `Touch Keys / Gyro` → `AFK / Plugin Manager` → full-width bottom `Exit Stream`).
- Top notifications dynamically position below the performance Stats HUD (zero overlap) and Game Mode notices fade out cleanly after 10 seconds.
- Full `#sidebar-root` mouse/pointer/wheel event isolation + Pointer Lock race guards completely eliminate sidebar click pass-through in fullscreen Game Mode.
- Permanently hides legacy upstream buttons (`Send Keycode`, `Keyboard`, `Lock Mouse`) for a clean 2-column layout.

### 4. Deep Foundation Sunshine Integration & LAN Bridge
- Deduplicated Sunshine encoder, bitrate, audio, microphone, and gamepad settings integrated directly into Moonlight Web's native pre-stream panel (2-column layout with `?` tooltips), working identically over WAN and LAN (`:8092` local bridge with automatic Windows Firewall rule).
- Portable Foundation Sunshine binaries remain **100% unmodified** for lossless upstream upgrades.

### 5. Additional Upgrades & Fixes
- **Click-Only Stream Takeover & P2P Exemption**: F5 refresh never hijacks an active stream; newer explicit requests preempt older ones; cross-host P2P streams are completely exempt from cloud relay limits with real-time background ICE monitoring.
- **One-Shot Zero-Extra-Tap Fullscreen**: Launching an app enters fullscreen once synchronously inside a same-document host iframe and never re-forces fullscreen after exit.
- **Motion & Gyro Passthrough**: Phone & WebHID PS4/PS5/Switch gyro passthrough with space modes, calibration, and stick/mouse mapping.
- **Hide Local Cursor & Self-Stream Guard**: Default-hidden local cursor on stream canvas (auto-visible on sidebar/popups/outside window) and low-level local + remote self-streaming prevention.
- **WebRTC / NAT / Startup Fixes**: Immediate Trickle ICE flushing, W3C `selectedCandidatePairId` transport detection (`P2P(v6)` / `P2P(srflx)` / `TURN(relay)`), single-interface `coturn` `relay-ip` binding, Windows touchscreen `any-pointer: fine` detection, and non-admin disabling of the `SYSTEM` boot service checkbox.

## Release Artifacts
- `LumiNoxe-Setup-v1.0.3-win-x64.exe` — Standalone Windows x64 installer (bundles portable Foundation Sunshine + `moonlight-web` v3.0.2 + `r78` modular plugins).
- `LumiNoxe-Server-v1.0.3.tar.gz` — Sanitized Docker server deployment bundle (`luminoxe-hub` + `coturn`).
- `SHA256SUMS.txt` — SHA-256 verification checksums.
- Docker Hub multi-arch image (`linux/amd64` + `linux/arm64`): `docker.io/giantsriker/luminoxe:1.0.3` / `latest`.
