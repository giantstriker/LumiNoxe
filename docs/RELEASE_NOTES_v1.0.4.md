# LumiNoxe v1.0.4 Release Notes

> **Release Date:** 2026-12-16 | **Overlay Bundle:** `r86` (`schema=2`, 8 modular plugins)

## Highlights

### 1. Zero-Modification Dual-Stack IPv6 P2P & NAT Traversal Engine
- **IPv6 ↔ IPv4 UDP Forwarding Bridge (`net_traversal.py`)**: Unlocks native IPv6 P2P without modifying upstream `moonlight-web v3.0.2` (which binds IPv4 UDP only) by launching per-session IPv6 UDP bridges with per-peer isolated LAN IPv4 sockets, injecting high-priority IPv6 `host` candidates into Answer SDP, and rewriting STUN Binding Success Response `XOR-MAPPED-ADDRESS` (IPv4 → IPv6) with RFC 5389/8445 `MESSAGE-INTEGRITY` + `FINGERPRINT` re-signing.
- **Automatic Gateway Port Mapping & Tailscale-Style `NetCheck`**: Establishes UDP mappings for a fixed WebRTC port range (`48550–48565`) via `PCP (RFC 6887) → NAT-PMP (RFC 6886) → UPnP IGD` with automatic lease renewal, CGNAT (`100.64.0.0/10`) / double-NAT detection, IPv6 UDP outbound probe, and 20s network-change monitoring.
- **Fast STUN & Single-Sided TURN**: Removes slow/blocked third-party STUN servers to eliminate 4-second backend ICE gathering stalls, and strips redundant host `typ relay` candidates when host UDP outbound is open to avoid double-TURN hops (with Stage-2 fallback safety).

### 2. ZeroTier Post-Relay P2P Upgrade & libp2p DCUtR Coordination
- **Background P2P Probing & 1-Click Upgrade (`/p2p-probe`)**: While streaming on TURN/WSS, periodically runs a lightweight dual-stack ICE-Lite STUN probe (`+3s / +10s / +30s / +60s` and on network change) comparing IPv4 vs IPv6 RTT; offers a non-intrusive **1-Click Upgrade to P2P** pill (or optional auto-upgrade) without interrupting the Sunshine session.
- **DCUtR Pre-Stream Coordination (`/p2p-coordinate`)**: Exchanges host/browser network capabilities before WebRTC handshake, warms up host port mappings over WSS (`p2p_prepare`), and selects optimal `smart` / `p2p_first` / `standard` strategies.

### 3. Layer 2/3 Network Quality Diagnostics, Smart ABR & Connection Preferences
- **Smart Dynamic Bitrate (ABR)**: Dynamically steps down Foundation Sunshine's live encoder bitrate (`/api/runtime/bitrate`) during sustained packet loss or Bufferbloat and recovers smoothly when clean, cooperating seamlessly with AFK mode.
- **Interactive Network Quality Diagnostics Modal**: Click `诊断` on the top Stats HUD to inspect real-time jitter buffer (`jitterBufferMs`), 6-class bottleneck classification (`excellent`, `good`, `udp_throttled`, `bufferbloat`, `congestion`, `decoder_slow`, `relay_limited`), run an **HTTPS/TCP vs WebRTC UDP + Bufferbloat benchmark**, run a **2→5→10→15→20 Mbps Sunshine stepped bitrate test**, and choose between **`p2p_prefer` / `quality_first` / `p2p_only`** connection preferences.
- **UDP Burst Telemetry & Bounded Micro-Pacing**: Tracks 1ms burst rates on the IPv6 UDP bridge and smoothly paces extreme keyframe spikes within a strict `≤1.5ms` cap.

### 4. Server Relay Hardening & 3-KPI Telemetry
- Expanded default `coturn` UDP relay range from 41 ports to **200 ports (`49160–49359`)** (`total-quota=100`).
- Automatically appends `TURN TCP` (plus optional `TURNS 443` & `TURN_AUTH_SECRET` time-limited HMAC-SHA1 credentials) on WHEP `OPTIONS Link` headers.
- `/lp-api/nodes/{nid}/ice-diag` tracks **first P2P rate**, **final P2P rate**, and **P2P actual duration ratio** across seamless upgrade reloads.

### 5. Core & UX Fixes (`r79` → `r86`)
- Fixed upstream Moonlight Web `sendBatchedInputs()` 120Hz `MouseMoveAbsolute` spam that pinned the remote cursor during gyro mouse-aim.
- Converted `localCursor` touch mode from relative trackpad movement to direct absolute tap/drag cursor positioning.
- Automatic `/api/host/cancel` session cleanup on tab close/exit (with mode-switch & preemption guards) and 1-hour idle auto-disconnect.
- Compact phone-landscape scrollable sidebar layout, `minmax(0, 1fr)` grid stability, and AFK button overflow fixes.

## Release Artifacts
- `LumiNoxe-Setup-v1.0.4-win-x64.exe` — Standalone Windows x64 installer (bundles portable Foundation Sunshine + `moonlight-web` v3.0.2 + `r86` modular plugins).
- `LumiNoxe-Server-v1.0.4.tar.gz` — Sanitized Docker server deployment bundle (`luminoxe-hub` + `coturn`).
- `SHA256SUMS.txt` — SHA-256 verification checksums.
- Docker Hub multi-arch image (`linux/amd64` + `linux/arm64`): `docker.io/giantsriker/luminoxe:1.0.4` / `latest`.
