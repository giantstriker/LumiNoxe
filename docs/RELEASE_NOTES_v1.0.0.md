# LumiNoxe v1.0.0

> Lightweight self-hosted deployment wrapper and integration layer around **[Foundation Sunshine](https://github.com/AlkaidLab/foundation-sunshine)**, **[Moonlight Web Stream (`v3.0.2`)](https://github.com/MrCreativ3001/moonlight-web-stream)**, and **[coturn](https://github.com/coturn/coturn)**.
>
> 围绕 Foundation Sunshine、Moonlight Web Stream (`v3.0.2`) 与 coturn 整理的轻量级自建远程串流封装（第一阶段正式发布版）。

## Release Assets / 发布文件说明

| File / 文件 | Purpose / 用途 |
| --- | --- |
| `LumiNoxe-Setup-v1.0.0-win-x64.exe` | Windows 10/11 (x64) all-in-one GUI installer bundling portable Foundation Sunshine & `moonlight-web` (`v3.0.2`). / Windows 被控端一键安装程序。 |
| `LumiNoxe-Server-v1.0.0.tar.gz` | Clean single-container Docker server deployment package (zero credentials; copy `.env.example` to `.env` and run `docker compose up -d`). / 服务端单容器部署包（已脱敏，复制 `.env.example` 为 `.env` 后即可启动）。 |
| `SHA256SUMS.txt` | SHA-256 checksums for verifying download integrity. / 发布产物 SHA-256 校验清单。 |

## Highlights / 主要特性

- **Single-Container Server (`luminoxe`)**: Combines `luminoxe-hub` (reverse-proxy WSS tunnel + multi-user portal) and `coturn` in one Docker container behind a single HTTPS Nginx reverse proxy.
- **Safe Mode (WSS 443) + High-FPS Mode (WebRTC)**: Default anti-QoS WSS 443 transport with patched `moonlight-web` canvas/decoder stability fixes, one-click mode switch, fullscreen auto-restore, and smart AFK/background bitrate saver.
- **LAN Auto-Switch & Local Stream**: Host reports its real private LAN IPv4 (`192.168.x.x`), listens on `0.0.0.0`, auto-registers Windows Firewall allow rules for `web-server.exe`, and supports automatic LAN redirection & right-click `Local Stream`.
- **Single-Stream Per Account (`MAX_STREAMS_PER_USER=1`)**: New stream sessions cleanly preempt older sessions across both WSS and WebRTC while keeping single-window reload/mode-switch seamless.
- **Windows SYSTEM Boot Service**: Optional Session 0 boot service for lock-screen login and UAC remote control.

## Quick Verification / 校验命令

```powershell
Get-FileHash .\LumiNoxe-Setup-v1.0.0-win-x64.exe -Algorithm SHA256
```

## License / 开源协议

Licensed under **GPL-3.0-or-later**. Full upstream attributions are included in `LICENSE`, `NOTICE`, and `THIRD_PARTY_LICENSES.md`.
