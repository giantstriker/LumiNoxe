> **English | [简体中文](./CHANGELOG_cn.md)**

# Changelog

All notable changes to LumiNoxe are documented in this file.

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
