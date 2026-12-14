# LumiNoxe v1.0.1

> Patch release adding dual-end NAT type display, compact top 2-line Stats HUD, mobile 2-finger pinch-zoom / 3-finger pan, stricter LAN verification, one-line Linux server installer, and multi-arch Docker Hub images (`giantsriker/luminoxe:v1.0.1`).
>
> `v1.0.1` 迭代版本：新增双端 NAT 类型探测、顶部两行精简性能浮窗、手机双指缩放/三指拖动画面、跨局域网防误判三重校验、一行部署脚本与 Docker Hub 双架构官方镜像。

## Release Assets / 发布文件说明

| File / 文件 | Purpose / 用途 |
| --- | --- |
| `LumiNoxe-Setup-v1.0.1-win-x64.exe` | Windows 10/11 (x64) all-in-one GUI installer bundling portable Foundation Sunshine & `moonlight-web` (`v3.0.2`). / Windows 被控端一键安装程序。 |
| `LumiNoxe-Server-v1.0.1.tar.gz` | Clean single-container Docker server deployment package (zero credentials). / 服务端单容器部署包（已脱敏）。 |
| `SHA256SUMS.txt` | SHA-256 checksums for verifying download integrity. / 发布产物 SHA-256 校验清单。 |

## What's New in v1.0.1 / 本次更新内容

- **Dual-End NAT Type Detection**: Automatically probes both controlling browser NAT and Windows host NAT (`Open` / `Cone` / `Symmetric NAT4` / `Blocked`) and displays them in the Stats HUD.
- **Compact Top 2-Line Stats HUD**: Redesigned into a slim top-center 2-line bar (`Latency · FPS · Bitrate · Format · Route` + `NAT & Health`).
- **Mobile 2-Finger Pinch-Zoom & 3-Finger Pan**: Smooth `1.0x–4.0x` zoom & pan with pixel-accurate direct touch and a 1-tap reset pill.
- **LAN Streaming Polish**:
  - Triple-gate LAN verification (same router public IP + `/24` subnet + active reachability ping) fixes false matches between different `192.168.x.x` LANs.
  - Sidebar locks to read-only `Local Stream` on LAN origins without WAN WSS 8 Mbps throttling.
- **One-Line Server Deployment & Docker Hub**: Added `install-server.sh` and multi-arch (`amd64` + `arm64`) `giantsriker/luminoxe:v1.0.1` images on Docker Hub.
