> **[English](./README.md) | 简体中文** · **Docker Hub 官方镜像：[`giantsriker/luminoxe`](https://hub.docker.com/r/giantsriker/luminoxe)** · **夜间版与正式版下载：[GitHub Releases](https://github.com/giantstriker/LumiNoxe/releases)**

# LumiNoxe

支持 **Hub 云网关模式**（HTTPS 443 反代接入 + 多阶 NAT 穿透/中继兜底）与 **Direct 去中心化纯直连模式**（无中心服务器、端到端加密直连）双模无缝切换的远程桌面与游戏串流整合方案。核心能力围绕 **[Foundation Sunshine](https://github.com/AlkaidLab/foundation-sunshine)**、**[Moonlight Web Stream (`moonlight-web`)](https://github.com/MrCreativ3001/moonlight-web-stream)**、**[coturn](https://github.com/coturn/coturn)** 与 **[EasyTier](https://github.com/EasyTier/EasyTier)** 构建。

> **上游声明**：所有底层画面采集、GPU 硬件编码、虚拟显示/键鼠/手柄驱动、Moonlight 串流协议、WebRTC/WSS 网页播放、STUN/TURN 中继与 EasyTier 组网均由上述上游开源项目提供；LumiNoxe 负责双模式编排、NAT 穿透辅助、跨端自动化打包与网页增强插件体系。

---

## 核心架构与功能介绍

### 1. Windows 双模式客户端（`client/`）
采用 Warm Paper 统一界面（支持 `360p`–`4K` 自适应缩放与简/繁/英/日四语），支持界面内无损切换 **Hub ↔ Direct**、记忆自启模式与 `SYSTEM` 级开机服务，并通过 Windows DPAPI 本地加密保存凭据（`luminoxe_secrets.dpapi`）：
- **Hub 云网关模式**：
  - 内置多路复用 WSS 反向隧道（`/lp-tunnel` 复用 HTTPS 443 端口，彻底摆脱外部 `frpc`）。
  - 可选 `SYSTEM` 级开机驻留服务，支持锁屏界面远程解锁与 UAC 提权弹窗控制。
  - 零改包双栈 IPv6 ↔ IPv4 UDP 桥（按 RFC 8445 重写 STUN XOR-MAPPED-ADDRESS 与完整性校验）、`PCP`（RFC 6887）/ `NAT-PMP`（RFC 6886）/ `UPnP IGD` 自动端口映射、Windows 代理虚拟 TUN 绕过（`IP_UNICAST_IF`，避免 Clash/mihomo 劫持 UDP）及非对称 NAT 3↔4 生日悖论多端口协同打洞。
  - 支持 A/B 双槽增量 Python OTA 自动更新（`ota_updater.py`，含 `--self-test` 隔离预检与连续 2 次失败自动回滚）。
- **Direct 去中心化直连模式（`client/src/direct/`）**：
  - 无需自建或依赖中心服务器：使用 **Ed25519** 身份私钥、**X25519** 临时密钥协商与 **ChaCha20-Poly1305** AEAD 混淆协议（Wire v2）直连互通。
  - **首连强校验 + 重连默认信任已绑定公钥**：首次绑定校验一次性授权令牌与 8 位动态口令，后续重连默认自动验证已绑定设备 Ed25519 公钥无感重连（可开关）。
  - 通过 **EasyTier** + 私有 **mDNS**（`dnslib`）发现与握手，暴露本地网关端点与 `.localhost` 虚拟别名（`direct.luminoxe.localhost`），内置纯 Python 二维码生成（`qrgen.py` + `segno`）及 Direct 对端覆盖层 OTA 同步。
- **真实手柄与陀螺仪桥接（`client/src/gyro_bridge.py`）**：
  - 以非独占共享 HID 模式读取 Sony DualShock 4、DualSense / DualSense Edge、Nintendo Switch Pro / Joy-Con 原生六轴 IMU，同时兼容 **Cemuhook DSU**（`UDP 127.0.0.1:26760`，支持 DS4Windows、BetterJoy、Handheld Companion、reWASD 等），免弹窗透传给 PC 官方 Chrome（无本地客户端时自动回退浏览器 WebHID）。

### 2. 客户端托管网页增强插件（`client/assets/web_overlay/`，`schema=2`）
由客户端托管并通过 SHA-256 清单验签向同账号/配对端自动同步（9 个独立插件模块）：
- `direct_shim.js`：Direct 本地 WebRTC 信令/候选改写、`#settings` 快捷直达及移动端 4:4:4 编码防错屏蔽。
- `plugin_core.js`：Warm Paper 主题风格、插件开关中心、流区域动态锚定侧边栏手柄，以及移动端 `viewport-fit=cover` 全面屏视口注入。
- `qos_defaults.js`：隔离 **🛡️ 安全模式**（WSS `1–12M`）、**⚡ 帧速中继**（`1–25M`）与 **🔗 P2P/Direct 直连**（最高 `40M / 90 FPS`）三套画质参数，防止 Web 设置页相互覆盖。
- `sunshine_sync.js`：WebUI 与 Foundation Sunshine 编码器/HDR/音频/麦克风/虚拟手柄双向同步；Direct 模式下精简为单卡直连配置（自动隐藏中继与安全模式选项），内置 **📱 一键填入本机屏幕比例** 与 **🖼️ 防黑边画面填充**。
- `stats_hud.js`：两行紧凑实时性能条、NAT 0–7 链路诊断浮窗、缓冲膨胀与丢包检测，以及熔断式动态码率（`lp_abr_enabled_v2`）。
- `touch_controls.js`：手机端防黑边画面显示模式实时切换（`铺满无黑边 fill` / `等比裁切 cover` / `原始比例 contain`，触屏默认铺满）、自定义悬浮键位与摇杆、104 键虚拟键盘、挂机降码率、双指缩放与三指平移。
- `game_mode.js` / `cursor_hide.js` / `gyro_motion.js`：3D 游戏无限视角锁定 + 鼠标响应曲线 + 双端输入法屏蔽、默认隐藏本地光标、手机/手柄陀螺仪透传。

### 3. 单容器云端服务端（`server/`）
- 单容器同时运行 `luminoxe-hub`（`127.0.0.1:18000`，基于 `aiohttp`）与 `coturn`（STUN/TURN 中继），支持 `linux/amd64` 与 `linux/arm64` 多架构。
- 提供 `/setup` 初始化向导、`/admin` 邀请码管理、`scrypt` 异步密码存储、基于 APNIC 网段表的离线区域 SVG 验证码、同局域网自动本地串流与账号单并发抢占（`MAX_STREAMS_PER_USER=1`）。

### 4. Android 伴侣客户端（`android/`）
- 基于 `arm64-v8a` 提供双风味产物，共享统一 Warm Paper 三标签界面（`WarmUiKit`）：
  - **`full`**（`LumiNoxe-Full`）：同时内置 Hub 云网关与 Direct 纯直连双模式，支持应用内一键切换。
  - **`lite`**（`LumiNoxe-Direct`）：独立纯直连精简版（`applicationIdSuffix=".direct"`）。
- 集成 Android Keystore 密钥库（`SecureVault`）、**Chaquopy** 内嵌 Python `3.11` 加解密与 mDNS 引擎、**ZXing** 扫码绑定、原生 **EasyTier FFI**（`libeasytier_ffi.so`）、Android 12+ USB/蓝牙手柄原生六轴陀螺仪透传、挖孔全面屏沉浸适配（`SHORT_EDGES`）及「设置与诊断」内「防黑边画面适配」+ Direct WebUI 参数快捷入口。

---

## 仓库目录结构

```text
LumiNoxe/
├── .github/
│   ├── scripts/     CI 上游便携包自动拉取脚本（fetch_upstream_win_pkgs.py）
│   └── workflows/   Nightly 夜间版 / v* 正式版流水线、Android APK 与 Docker Hub 构建
├── server/          单容器 Docker 服务端网关（luminoxe-hub + coturn）
├── client/          Windows 双模式客户端、网页增强插件包与安装器打包脚本
├── android/         Android 伴侣客户端（full 双模式版与 lite 纯直连版）
├── docs/            详细部署指南（GUIDE_cn.md）、架构交接文档、Docker Hub 说明与发行日志
├── AGENTS.md        分支与发版规则（仅在 nightly 开发，main 仅合并发版）
├── install-server.sh
├── CHANGELOG_cn.md  更新日志（中文 / English）
├── SECURITY_cn.md   安全策略（中文 / English）
├── LICENSE_cn.md    GPL-3.0-or-later 开源协议（中文参考 / 原版 LICENSE）
├── NOTICE_cn.md     完整上游版权与组件归属声明（中文 / English）
└── THIRD_PARTY_LICENSES_cn.md
```

---

## 开发分支与自动发布（`nightly` vs `main`）

仓库采用双分支发版流（详见 [AGENTS.md](./AGENTS.md)）：
- **`nightly`（日常开发分支）**：所有新功能、修复、CI 维护与自测均在 `nightly` 提交；每次推送至 `nightly` 会自动触发 [`.github/workflows/build-and-release.yml`](./.github/workflows/build-and-release.yml)，打包并滚动更新 **`nightly` Pre-release**（含 Windows 安装包、Full/Direct 双 APK、服务端压缩包与 `SHA256SUMS.txt`）。
- **`main` + `v*` 标签（正式发版）**：仅在发正式版时由 `nightly` 合并到 `main` 并打上 `v*` 标签，触发 **GitHub Releases 正式版**与多架构 **Docker Hub 镜像**（`giantsriker/luminoxe:latest`）构建，完成后立即切回 `nightly`。

---

## 快速开始

### 1. 一键部署云端网关（仅 Hub 模式需要）
```bash
curl -fsSL https://raw.githubusercontent.com/giantstriker/LumiNoxe/main/install-server.sh | sudo bash
```
或直接拉取多架构镜像（`amd64` / `arm64`）：
```bash
docker pull giantsriker/luminoxe:latest
```
将宿主机 Nginx HTTPS 反代至 `127.0.0.1:18000`（参考 [server/nginx-existing-example.conf](./server/nginx-existing-example.conf)），放行 `443/tcp`、`43478/tcp+udp` 与 `49160-49200/udp`，访问 `https://你的域名/setup` 初始化管理员。完整部署教程见 [docs/GUIDE_cn.md](./docs/GUIDE_cn.md)。

### 2. 构建 Windows 安装包（`client/`）
将上游 `Sunshine-Windows-AMD64-portable.zip` 与 `moonlight-web-v3.0.2-windows.zip` 放入 `client/packages/`（或运行 `.github/scripts/fetch_upstream_win_pkgs.py` 自动拉取），随后执行：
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

---

## 引用项目、第三方库与开源协议

本项目遵循 **[GPL-3.0-or-later](./LICENSE)**（[中文参考](./LICENSE_cn.md)），完整协议与包内子组件清单见 **[NOTICE_cn.md](./NOTICE_cn.md)** 与 **[THIRD_PARTY_LICENSES_cn.md](./THIRD_PARTY_LICENSES_cn.md)**：

- **核心串流、中继与组网上游**：
  - [AlkaidLab/foundation-sunshine](https://github.com/AlkaidLab/foundation-sunshine)（**GPL-3.0**，核心被控端与虚拟驱动；基于 [SunshineStream/Sunshine](https://github.com/SunshineStream/Sunshine) 与 [LizardByte/Sunshine](https://github.com/LizardByte/Sunshine)）
  - [MrCreativ3001/moonlight-web-stream](https://github.com/MrCreativ3001/moonlight-web-stream)（**GPL-3.0-or-later**，WebRTC/WSS 网页串流引擎）
  - [coturn/coturn](https://github.com/coturn/coturn)（**BSD-3-Clause**，STUN/TURN 中继服务）
  - [EasyTier/EasyTier](https://github.com/EasyTier/EasyTier)（**Apache-2.0**，Direct 直连发现与信令；Windows 运行时随包附带 [Wintun](https://www.wintun.net/) `wintun.dll` **GPL-2.0** 与 `Packet.dll`）
- **Python 客户端与服务端依赖**：
  - [aiohttp](https://github.com/aio-libs/aiohttp)（**Apache-2.0**）、[requests](https://github.com/psf/requests)（**Apache-2.0**）、[cryptography](https://github.com/pyca/cryptography)（**Apache-2.0 OR BSD-3-Clause**）、[dnslib](https://github.com/paulc/dnslib)（**BSD-2-Clause**）、[segno](https://github.com/heuer/segno)（**BSD-3-Clause**）、[pystray](https://github.com/moses-palmer/pystray)（**LGPL-3.0-or-later**）、[Pillow](https://github.com/python-pillow/Pillow)（**MIT-CMU / HPND**）、[PyInstaller](https://github.com/pyinstaller/pyinstaller)（**GPL-2.0-or-later with Bootloader Exception**）
- **Android 端依赖**：
  - [Chaquopy](https://github.com/chaquo/chaquopy)（**MIT**，内嵌 Python 3.11 运行时）、[ZXing Android Embedded](https://github.com/journeyapps/zxing-android-embedded) 与 [ZXing](https://github.com/zxing/zxing)（**Apache-2.0**，扫码绑定）、[AndroidX Core](https://developer.android.com/jetpack/androidx/releases/core)（**Apache-2.0**）、[Kotlin](https://github.com/JetBrains/kotlin)（**Apache-2.0**）、EasyTier Android FFI（`libeasytier_ffi.so`，**Apache-2.0**）
- **资源、数据集与交互/协议参考**：
  - [LizardByte/Sunshine](https://github.com/LizardByte/Sunshine)（应用图标 `sunshine.ico`，**GPL-3.0**）
  - [APNIC](https://ftp.apnic.net/apnic/stats/apnic/delegated-apnic-latest)（公开 IPv4 地址分配表，用于离线验证码区域判断）
  - 移动端虚拟按键交互参考自 [moonlight-stream/moonlight-android](https://github.com/moonlight-stream/moonlight-android)、[ClassicOldSong/moonlight-android（Artemis）](https://github.com/ClassicOldSong/moonlight-android) 与 [qiin2333/moonlight-vplus](https://github.com/qiin2333/moonlight-vplus)（**GPL-3.0**）
  - PC 端手柄陀螺仪支持标准 **Cemuhook DSU**（`UDP :26760`，兼容 DS4Windows / BetterJoy / Handheld Companion / reWASD）及 Sony / Nintendo 原生 HID 传感器描述符
