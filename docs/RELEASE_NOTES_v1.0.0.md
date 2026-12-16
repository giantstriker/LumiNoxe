# LumiNoxe v1.0.0

> **[English](#english) | [简体中文](#简体中文)**

---

## English

> **Release Date:** 2026-12-14 · Initial public release  
> Lightweight self-hosted deployment wrapper and integration layer around **[Foundation Sunshine](https://github.com/AlkaidLab/foundation-sunshine)**, **[Moonlight Web Stream (`v3.0.2`)](https://github.com/MrCreativ3001/moonlight-web-stream)**, and **[coturn](https://github.com/coturn/coturn)**.

### Highlights

- **Single-Container Server (`luminoxe`)**: Combines `luminoxe-hub` (reverse-proxy WSS tunnel + multi-user portal) and `coturn` in one Docker container behind a single HTTPS Nginx reverse proxy.
- **Safe Mode (WSS 443) + High-FPS Mode (WebRTC)**: Default anti-QoS WSS 443 transport with patched `moonlight-web` canvas/decoder stability fixes, one-click mode switch, fullscreen auto-restore, and smart AFK/background bitrate saver.
- **LAN Auto-Switch & Local Stream**: Host reports its real private LAN IPv4 (`192.168.x.x`), listens on `0.0.0.0`, auto-registers Windows Firewall allow rules for `web-server.exe`, and supports automatic LAN redirection & right-click `Local Stream`.
- **Single-Stream Per Account (`MAX_STREAMS_PER_USER=1`)**: New stream sessions cleanly preempt older sessions across both WSS and WebRTC while keeping single-window reload and mode switching seamless.
- **Windows `SYSTEM` Boot Service**: Optional Session 0 boot service for lock-screen login and UAC remote control.

### Release Assets

| File | Description |
| --- | --- |
| `LumiNoxe-Setup-v1.0.0-win-x64.exe` | Windows 10/11 (x64) all-in-one GUI installer bundling portable Foundation Sunshine & `moonlight-web` (`v3.0.2`). |
| `LumiNoxe-Server-v1.0.0.tar.gz` | Clean single-container Docker server deployment package (copy `.env.example` to `.env` and run `docker compose up -d`). |
| `SHA256SUMS.txt` | SHA-256 checksums for verifying download integrity. |

### Quick Verification & License

```powershell
Get-FileHash .\LumiNoxe-Setup-v1.0.0-win-x64.exe -Algorithm SHA256
```

Licensed under **GPL-3.0-or-later**. Full upstream attributions are included in `LICENSE`, `NOTICE`, and `THIRD_PARTY_LICENSES.md`.

---

## 简体中文

> **发布日期**：2026-12-14 · 首个公开正式版  
> 围绕 **[Foundation Sunshine](https://github.com/AlkaidLab/foundation-sunshine)**、**[Moonlight Web Stream (`v3.0.2`)](https://github.com/MrCreativ3001/moonlight-web-stream)** 与 **[coturn](https://github.com/coturn/coturn)** 整理的轻量级自建远程串流封装。

### 核心亮点

- **单容器服务端（`luminoxe`）**：将 `luminoxe-hub`（反向代理 WSS 隧道 + 多用户门户）与 `coturn` 整合进单个 Docker 容器，只需一个 HTTPS Nginx 反代即可对外提供服务。
- **安全模式（WSS 443）+ 高帧速模式（WebRTC）**：默认提供抗运营商 QoS 的 WSS 443 隧道并修补 `moonlight-web` 画布/解码黑屏问题，支持一键切换模式、全屏自动恢复与挂机/后台省流降码。
- **局域网自动切换与本地直连**：被控端上报真实局域网 IPv4（`192.168.x.x`）、监听 `0.0.0.0`、自动写入 `web-server.exe` Windows 防火墙放行规则，支持局域网自动跳转与右键「本地直连」。
- **单账号单流保护（`MAX_STREAMS_PER_USER=1`）**：新发起的串流会优雅接管旧会话（同时覆盖 WSS 与 WebRTC），并保障单窗口刷新与模式切换无感衔接。
- **Windows `SYSTEM` 开机服务**：可选 Session 0 系统服务，支持锁屏界面远程登录与 UAC 提权弹窗操控。

### 发布文件说明

| 文件 | 用途 |
| --- | --- |
| `LumiNoxe-Setup-v1.0.0-win-x64.exe` | Windows 10/11 (x64) 一键图形安装程序，内置便携版基地 Sunshine 与 `moonlight-web` (`v3.0.2`)。 |
| `LumiNoxe-Server-v1.0.0.tar.gz` | 已脱敏的服务端单容器 Docker 部署包（复制 `.env.example` 为 `.env` 后执行 `docker compose up -d` 启动）。 |
| `SHA256SUMS.txt` | 发布产物 SHA-256 完整性校验清单。 |

### 校验命令与开源协议

```powershell
Get-FileHash .\LumiNoxe-Setup-v1.0.0-win-x64.exe -Algorithm SHA256
```

采用 **GPL-3.0-or-later** 开源协议，完整上游致谢与许可声明见 `LICENSE`、`NOTICE` 与 `THIRD_PARTY_LICENSES.md`。
