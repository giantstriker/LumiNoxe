> **[English](./README.md) | 简体中文** · **Docker Hub 官方镜像：[`giantsriker/luminoxe`](https://hub.docker.com/r/giantsriker/luminoxe)** · **安装包下载：[GitHub Releases](https://github.com/giantstriker/LumiNoxe/releases)**

# LumiNoxe

支持 **Hub 云网关模式**（HTTPS 443 反代接入、NAT 穿透与 TURN/WSS 回退）与 **Direct 去中心化直连模式**（无需中心服务器、端到端加密点对点直连）的双模式远程桌面与游戏串流整合方案。核心能力基于 **[Foundation Sunshine](https://github.com/AlkaidLab/foundation-sunshine)**、**[Moonlight Web Stream (`moonlight-web`)](https://github.com/MrCreativ3001/moonlight-web-stream)**、**[coturn](https://github.com/coturn/coturn)** 与 **[EasyTier](https://github.com/EasyTier/EasyTier)** 构建。

> **上游声明**：所有底层画面采集、GPU 硬件编码、虚拟显示与输入驱动、Moonlight 串流协议、WebRTC/WSS 网页播放、STUN/TURN 媒体中继与虚拟组网发现能力均由上述上游开源项目提供；LumiNoxe 负责双模式编排、NAT 穿透辅助、网页增强脚本与跨平台自动化打包。

---

## 核心特性

### 1. Windows 双模式客户端（`client/`）
采用统一响应式界面（支持 `360p`–`4K` 自适应缩放与简/繁/英/日四语言），支持界面内切换 **Hub ↔ Direct** 模式、可选 `SYSTEM` 级开机服务与 Windows DPAPI 本地凭据加密存储：
- **Hub 云网关模式**：
  - 内置多路复用 WebSocket 反向隧道（通过 HTTPS 443 `/lp-tunnel` 接入，无需额外部署 `frpc`）。
  - 支持 `SYSTEM` 级开机驻留服务，可在 Windows 锁屏界面与 UAC 弹窗下保持远程控制。
  - 提供无源码改动的双栈 IPv6 ↔ IPv4 UDP 转发桥（按 RFC 8445 重写 STUN 地址与校验）、`PCP`/`NAT-PMP`/`UPnP IGD` 自动端口映射、代理虚拟 TUN 网卡绕过（`IP_UNICAST_IF`）及协同 NAT 穿透。
  - 支持 A/B 双槽增量更新，并在预检失败时自动回滚。
- **Direct 去中心化直连模式**：
  - 无需自建中心服务器，基于 **Ed25519** 身份密钥、**X25519** 密钥协商与 **ChaCha20-Poly1305** AEAD 混淆传输构建端到端加密通道。
  - **首次绑定强校验 + 公钥无感重连**：首次配对校验授权令牌/二维码及 8 位动态口令，绑定后重连默认校验已信任主机公钥自动建立连接（可在客户端开关）。
  - 基于 **EasyTier** 与私有 **mDNS** 发现并握手，提供本机回环及 `.localhost` 虚拟入口，支持多对端直连及覆盖层同步。
- **手柄与六轴陀螺仪桥接**：
  - 非独占共享 HID 读取 Sony DualShock 4、DualSense 与 Nintendo Switch Pro / Joy-Con 原生六轴 IMU，同时兼容 **Cemuhook DSU**（`UDP :26760`，支持 DS4Windows、BetterJoy、Handheld Companion、reWASD 等），转发至桌面浏览器（无本地客户端时自动回退浏览器 WebHID）。

### 2. 网页端增强插件（`client/assets/web_overlay/`）
由客户端托管并向同账号/配对端同步：
- **双模式与 Direct 画质档案隔离**：独立管理安全模式（`WSS 1–12M`）、帧速中继（`1–25M`）与 P2P/Direct 直连（最高 `40M / 90 FPS`）参数；Direct 模式下自动精简为单卡直连配置并隐藏中继与安全模式选项。
- **Sunshine 双向同步**：在串流前设置页同步编码器、HDR、音频设备、麦克风后端与模拟手柄类型。
- **实时性能监控与自适应码率**：提供紧凑型两行实时性能条、NAT 0–7 链路诊断弹窗以及带熔断保护的动态码率调节。
- **移动端与触控适配**：注入 `viewport-fit=cover` 全面屏视口，支持铺满无黑边 / 等比裁切 / 原始比例切换、一键填入本机屏幕比例、自定义虚拟按键与 104 键虚拟键盘、双指缩放与三指平移、3D 游戏无限视角锁定及双端输入法屏蔽。

### 3. 单容器云端网关服务端（`server/`）
- 单容器整合 `luminoxe-hub`（`127.0.0.1:18000`，基于 `aiohttp`）与 `coturn` 中继，提供 `linux/amd64` 与 `linux/arm64` 多架构镜像。
- 内置 `/setup` 首次初始化向导、`/admin` 邀请码管理、`scrypt` 密码存储、基于 APNIC 网段表的离线区域 SVG 验证码、同局域网自动本地串流切换及单账号并发串流限制。

### 4. Android 伴侣客户端（`android/`）
- 提供双风味 `arm64-v8a` 安装包：**`LumiNoxe-Full`**（支持 Hub + Direct 双模式）与 **`LumiNoxe-Direct`**（纯直连精简版）。
- 集成 Android Keystore 凭据库、内嵌 Chaquopy Python `3.11`、ZXing 扫码配对、原生 EasyTier FFI（`libeasytier_ffi.so`）、Android 12+ USB/蓝牙手柄原生六轴陀螺仪透传、全面屏挖孔适配与防黑边画面显示模式调节。

---

## 仓库目录结构

```text
LumiNoxe/
├── .github/workflows/  Nightly、正式版发布、Android APK 与 Docker Hub 自动构建
├── server/             单容器 Docker 服务端网关（luminoxe-hub + coturn）
├── client/             Windows 双模式客户端、网页增强插件与安装器打包脚本
├── android/            Android 伴侣客户端（full 双模式版与 lite 纯直连版）
├── docs/               部署指南（GUIDE_cn.md）、Docker Hub 说明与发行说明
├── install-server.sh   Linux 服务端一键部署脚本
├── CHANGELOG_cn.md     更新日志（中文 / English）
├── SECURITY_cn.md      安全策略（中文 / English）
├── LICENSE_cn.md       GPL-3.0-or-later 开源协议（中文参考 / 原版 LICENSE）
├── NOTICE_cn.md        上游版权与组件归属声明（中文 / English）
└── THIRD_PARTY_LICENSES_cn.md
```

---

## 快速开始

### 1. 部署云端 Hub 服务端（仅 Hub 模式需要）
```bash
curl -fsSL https://raw.githubusercontent.com/giantstriker/LumiNoxe/main/install-server.sh | sudo bash
```
或直接拉取多架构 Docker 镜像：
```bash
docker pull giantsriker/luminoxe:latest
```
通过 Nginx 将域名 HTTPS 流量反代至 `127.0.0.1:18000`（参考 [server/nginx-existing-example.conf](./server/nginx-existing-example.conf)），放行 `443/tcp`（如需 WebRTC 中继则额外放行 `43478/tcp+udp` 与 `49160-49200/udp`），访问 `https://<域名>/setup` 完成管理员初始化。完整部署说明（含无 `80/443` 与 NAT VPS 方案）请参阅 [docs/GUIDE_cn.md](./docs/GUIDE_cn.md)。

### 2. 构建 Windows 安装包（`client/`）
将上游 `Sunshine-Windows-AMD64-portable.zip` 与 `moonlight-web-v3.0.2-windows.zip` 放入 `client/packages/` 后执行：
```bat
cd client
build.bat
```
产物路径：`client/dist/LumiNoxe-Setup.exe`（支持 `--silent --dir "<目录>"` 静默安装）。预构建安装包与 APK 可直接前往 [GitHub Releases](https://github.com/giantstriker/LumiNoxe/releases) 获取（包含正式版与 Nightly 预览版）。

### 3. 构建 Android APK 与运行自检
```bash
cd android
gradle assembleFullRelease assembleLiteRelease
```
```bash
python server/hub/test_hub.py
python client/run.py --self-test
```

---

## 引用项目、第三方库与开源协议

本项目遵循 **[GPL-3.0-or-later](./LICENSE)**（[中文参考](./LICENSE_cn.md)），完整协议文本与包内子组件清单见 **[NOTICE_cn.md](./NOTICE_cn.md)** 与 **[THIRD_PARTY_LICENSES_cn.md](./THIRD_PARTY_LICENSES_cn.md)**：

- **核心串流、中继与组网上游**：
  - [AlkaidLab/foundation-sunshine](https://github.com/AlkaidLab/foundation-sunshine)（**GPL-3.0**，核心被控端与虚拟驱动；基于 [SunshineStream/Sunshine](https://github.com/SunshineStream/Sunshine) 与 [LizardByte/Sunshine](https://github.com/LizardByte/Sunshine)）
  - [MrCreativ3001/moonlight-web-stream](https://github.com/MrCreativ3001/moonlight-web-stream)（**GPL-3.0-or-later**，WebRTC/WSS 网页串流引擎）
  - [coturn/coturn](https://github.com/coturn/coturn)（**BSD-3-Clause**，STUN/TURN 中继服务）
  - [EasyTier/EasyTier](https://github.com/EasyTier/EasyTier)（**Apache-2.0**，Direct 直连发现与信令；Windows 运行时随包附带 [Wintun](https://www.wintun.net/) `wintun.dll` **GPL-2.0** 与 `Packet.dll`）
- **Python 客户端与服务端依赖**：
  - [aiohttp](https://github.com/aio-libs/aiohttp)（**Apache-2.0**）、[requests](https://github.com/psf/requests)（**Apache-2.0**）、[cryptography](https://github.com/pyca/cryptography)（**Apache-2.0 OR BSD-3-Clause**）、[dnslib](https://github.com/paulc/dnslib)（**BSD-2-Clause**）、[segno](https://github.com/heuer/segno)（**BSD-3-Clause**）、[pystray](https://github.com/moses-palmer/pystray)（**LGPL-3.0-or-later**）、[Pillow](https://github.com/python-pillow/Pillow)（**MIT-CMU / HPND**）、[PyInstaller](https://github.com/pyinstaller/pyinstaller)（**GPL-2.0-or-later with Bootloader Exception**）
- **Android 伴侣端依赖**：
  - [Chaquopy](https://github.com/chaquo/chaquopy)（**MIT**，内嵌 Python 3.11 运行时）、[ZXing Android Embedded](https://github.com/journeyapps/zxing-android-embedded) 与 [ZXing](https://github.com/zxing/zxing)（**Apache-2.0**，扫码绑定）、[AndroidX Core](https://developer.android.com/jetpack/androidx/releases/core)（**Apache-2.0**）、[Kotlin](https://github.com/JetBrains/kotlin)（**Apache-2.0**）、EasyTier Android FFI（`libeasytier_ffi.so`，**Apache-2.0**）
- **资源、数据集与交互/协议参考**：
  - [LizardByte/Sunshine](https://github.com/LizardByte/Sunshine)（应用图标 `sunshine.ico`，**GPL-3.0**）
  - [APNIC](https://ftp.apnic.net/apnic/stats/apnic/delegated-apnic-latest)（公开 IPv4 地址分配表，用于离线验证码区域识别）
  - 移动端虚拟按键交互参考自 [moonlight-stream/moonlight-android](https://github.com/moonlight-stream/moonlight-android)、[ClassicOldSong/moonlight-android（Artemis）](https://github.com/ClassicOldSong/moonlight-android) 与 [qiin2333/moonlight-vplus](https://github.com/qiin2333/moonlight-vplus)（**GPL-3.0**）
  - PC 端手柄陀螺仪支持标准 **Cemuhook DSU**（`UDP :26760`，兼容 DS4Windows / BetterJoy / Handheld Companion / reWASD）及 Sony / Nintendo 原生 HID 描述符
