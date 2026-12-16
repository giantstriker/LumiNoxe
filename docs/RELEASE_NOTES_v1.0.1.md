# LumiNoxe v1.0.1

> **[English](#english) | [简体中文](#简体中文)**

---

## English

> **Release Date:** 2026-12-14 · **Docker Image:** `docker.io/giantsriker/luminoxe:v1.0.1` (`linux/amd64`, `linux/arm64`)

### Highlights

- **Dual-End NAT Type Detection**: Automatically probes both the controlling browser NAT and the Windows host NAT (`Open` / `Cone` / `Symmetric NAT4` / `Blocked`) and displays both in the Stats HUD.
- **Compact Top 2-Line Stats HUD**: Redesigned into a slim top-center 2-line bar showing `Latency · FPS · Bitrate · Format · Route` on line 1 and `NAT & Health` on line 2.
- **Mobile 2-Finger Pinch-Zoom & 3-Finger Pan**: Smooth `1.0×–4.0×` zoom and pan with pixel-accurate direct touch coordinates and a one-tap reset pill.
- **Stricter LAN Verification & Local Stream Mode**:
  - Triple-gate LAN detection (same router public IP + `/24` subnet + active reachability ping) eliminates false matches across different `192.168.x.x` LANs.
  - Sidebar locks to read-only `Local Stream` on LAN origins without WAN WSS 8 Mbps throttling.
- **One-Line Server Installer & Multi-Arch Docker Hub Images**: Added `install-server.sh` and automated `linux/amd64` + `linux/arm64` images on Docker Hub.

### Release Assets

| File | Description |
| --- | --- |
| `LumiNoxe-Setup-v1.0.1-win-x64.exe` | Windows 10/11 (x64) all-in-one GUI installer bundling portable Foundation Sunshine & `moonlight-web` (`v3.0.2`). |
| `LumiNoxe-Server-v1.0.1.tar.gz` | Clean single-container Docker server deployment package (zero credentials). |
| `SHA256SUMS.txt` | SHA-256 checksums for verifying download integrity. |

---

## 简体中文

> **发布日期**：2026-12-14 · **Docker 镜像**：`docker.io/giantsriker/luminoxe:v1.0.1`（`linux/amd64`、`linux/arm64`）

### 核心亮点

- **双端 NAT 类型自动探测**：同步探测控制端浏览器与被控端 Windows 的 NAT 类型（`Open` / `Cone` / `对称 NAT4` / `Blocked`）并在性能浮窗实时展示。
- **顶部两行精简性能浮窗**：重构为顶部居中两行紧凑条（第一行展示延迟、帧率、码率、编码与链路，第二行展示双端 NAT 与健康度）。
- **手机端双指缩放与三指拖动画面**：支持 `1.0×–4.0×` 平滑缩放与三指拖拽，保持精准触控坐标映射并提供一键复位按钮。
- **跨局域网防误判三重校验与本地直连模式**：
  - 通过“同路由器公网 IP + 同 `/24` 网段 + 实测连通性 Ping”三重校验，彻底消除不同 `192.168.x.x` 局域网之间的误判。
  - 局域网访问时侧边栏锁定显示「本地直连」，不受公网 WSS 8 Mbps 限流影响。
- **一键服务端部署脚本与多架构 Docker Hub 镜像**：新增 `install-server.sh` 与 `amd64` / `arm64` 双架构镜像自动发布。

### 发布文件说明

| 文件 | 用途 |
| --- | --- |
| `LumiNoxe-Setup-v1.0.1-win-x64.exe` | Windows 10/11 (x64) 一键图形安装程序，内置便携版基地 Sunshine 与 `moonlight-web` (`v3.0.2`)。 |
| `LumiNoxe-Server-v1.0.1.tar.gz` | 已脱敏的服务端单容器 Docker 部署包。 |
| `SHA256SUMS.txt` | 发布产物 SHA-256 完整性校验清单。 |
