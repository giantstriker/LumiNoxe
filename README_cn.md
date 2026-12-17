> **[English](./README.md) | 简体中文** · **Docker Hub 官方镜像：[`giantsriker/luminoxe`](https://hub.docker.com/r/giantsriker/luminoxe)**

# LumiNoxe

支持 **Hub 云网关模式** 与 **Direct 去中心化直连模式** 双模切换的轻量级远程串流整合方案，围绕 **[Foundation Sunshine](https://github.com/AlkaidLab/foundation-sunshine)**、**[Moonlight Web Stream (`moonlight-web`)](https://github.com/MrCreativ3001/moonlight-web-stream)**、**[coturn](https://github.com/coturn/coturn)** 与 **[EasyTier](https://github.com/EasyTier/EasyTier)** 构建。

> **上游声明**：所有底层画面采集、GPU 硬件编码、虚拟显示/键鼠/手柄驱动、Moonlight 协议、WebRTC/WSS 网页播放、STUN/TURN 中继与 EasyTier 组网均由上述上游开源项目提供；LumiNoxe 仅负责双模式编排、P2P 穿透辅助、跨端自动化打包及网页增强插件。

## 仓库目录

```text
LumiNoxe/
├── server/          单容器 Docker 云端网关（luminoxe-hub + coturn）
├── client/          Windows 双模式客户端与安装器打包脚本（Hub + Direct）
├── android/         Android 伴侣客户端（Full 双模版与 Direct Lite 纯直连版）
├── docs/            详细使用指南（GUIDE_cn.md）、Docker Hub 说明与发行说明
├── CHANGELOG_cn.md  更新日志（中文 / English）
├── SECURITY_cn.md   安全策略（中文 / English）
├── LICENSE_cn.md    GPL-3.0-or-later 开源协议（中文参考 / 原版 LICENSE）
├── NOTICE_cn.md     上游版权与归属声明（中文 / English）
└── THIRD_PARTY_LICENSES_cn.md
```

*(构建出的安装包与 APK 归档于已忽略的 `release/` 目录并通过 GitHub Releases 分发，详细部署见 [docs/GUIDE_cn.md](./docs/GUIDE_cn.md)。)*

## 核心能力

1. **Windows 双模式被控/控制端（`client/`）**：
   - **Hub 云网关模式**：内置多路复用 WSS 反向隧道（复用 HTTPS 443，无需独立 `frpc`）、可选 `SYSTEM` 级开机服务（支持锁屏解锁与 UAC 远控）、双栈 IPv6 UDP 桥、`PCP`/`NAT-PMP`/`UPnP` 自动端口映射、非对称 NAT 3↔4 多端口协同穿透及代理虚拟网卡绕过（`IP_UNICAST_IF`）。
   - **Direct 纯直连模式**：无需中心服务器，基于 Ed25519 身份私钥、X25519 + ChaCha20-Poly1305 混淆传输、EasyTier + mDNS 发现、Windows DPAPI 本地加密存储与二维码/口令配对。
   - **统一界面与网页插件**：Warm Paper 界面适配 360p–4K、支持界面内无损切换双模式与四语言；网页注入插件提供安全/帧数双模式、实时性能诊断、Sunshine 参数同步、Game Mode 无限视角锁定、手机/手柄陀螺仪透传与虚拟按键。

2. **单容器服务端网关（`server/`）**：
   - 单容器集成 `luminoxe-hub`（`127.0.0.1:18000`）与 `coturn`，支持首次 `/setup` 初始化管理员、`/admin` 邀请码管理、`scrypt` 异步哈希存储、离线区域感知 SVG 验证码、同局域网自动本地串流及单账号会话抢占限制（`MAX_STREAMS_PER_USER=1`）。

3. **Android 伴侣客户端（`android/`）**：
   - 提供 `arm64-v8a` 双风味打包：**`full`**（`LumiNoxe-Full` 双模式）与 **`lite`**（`LumiNoxe-Direct` 纯直连精简版），集成 Keystore 密钥库、后台 EasyTier P2P 协同穿透、扫码配对及 Android 12+ 外接 USB/蓝牙手柄原生六轴陀螺仪透传。

## 快速开始

### 1. 一键部署云端网关（仅 Hub 模式需要）
```bash
curl -fsSL https://raw.githubusercontent.com/giantstriker/LumiNoxe/main/install-server.sh | sudo bash
```
或直接拉取多架构镜像（`amd64` / `arm64`）：
```bash
docker pull giantsriker/luminoxe:latest
```
将宿主机 Nginx HTTPS 反代至 `127.0.0.1:18000`（参考 `server/nginx-existing-example.conf`），放行 `443/tcp`、`43478/tcp+udp` 与 `49160-49200/udp`，浏览器访问 `https://你的域名/setup` 初始化管理员。

### 2. 构建 Windows 安装包（`client/`）
将上游 `Sunshine-Windows-AMD64-portable.zip` 与 `moonlight-web-v3.0.2-windows.zip` 放入 `client/packages/`，运行：
```bat
cd client
build.bat
```
产物：`client/dist/LumiNoxe-Setup.exe`（支持静默安装 `--silent --dir "<目录>"`）。

### 3. 构建 Android APK 与运行自检
```bash
cd android
gradle assembleFullRelease assembleLiteRelease
```
```bash
python server/hub/test_hub.py
python client/run.py --self-test
```

## 协议与上游归属

遵循 **[GPL-3.0-or-later](./LICENSE)**（[中文参考](./LICENSE_cn.md)），完整清单见 **[NOTICE_cn.md](./NOTICE_cn.md)** 与 **[THIRD_PARTY_LICENSES_cn.md](./THIRD_PARTY_LICENSES_cn.md)**：
- **[Foundation Sunshine](https://github.com/AlkaidLab/foundation-sunshine)**（GPL-3.0）· **[Moonlight Web Stream](https://github.com/MrCreativ3001/moonlight-web-stream)**（GPL-3.0-or-later）· **[coturn](https://github.com/coturn/coturn)**（BSD-3-Clause）· **[EasyTier](https://github.com/EasyTier/EasyTier)**（Apache-2.0）· **[LizardByte/Sunshine](https://github.com/LizardByte/Sunshine)**（客户端图标，GPL-3.0）· **[APNIC](https://ftp.apnic.net/apnic/stats/apnic/delegated-apnic-latest)**（IPv4 分配表）· **[moonlight-android](https://github.com/moonlight-stream/moonlight-android)** / **[Artemis](https://github.com/ClassicOldSong/moonlight-android)** / **[moonlight-vplus](https://github.com/qiin2333/moonlight-vplus)**（触控布局参考，GPL-3.0）。
