# LumiNoxe v1.0.7

> **[English](#english) | [简体中文](#简体中文)**

---

## English

> **Release Date:** 2026-12-16 · **Frontend Plugin Bundle:** `r105` (`schema=2`, 8 modular plugins) · **Client OTA Engine:** `ota_r21` (`schema=1`, A/B dual-slot auto-rollback)

### Highlights

1. **Independent Relay & P2P Sub-Modes under FPS Mode (Up to 40 Mbps / 90 FPS)**
   - Split pre-stream **Video → ⚡ FPS Mode** into two independent sub-mode panels: **☁️ Relay** (`1000–25000 Kbps`, `10–480 FPS`) and **🔗 P2P** (up to **40000 Kbps / 90 FPS**), each persisting its own bitrate, FPS, resolution, and custom dimensions.
   - Automatically aligns live Sunshine runtime bitrate with the active transport (P2P direct/collaborative vs. cloud TURN relay) across both Hub and LAN APIs.
2. **Asymmetric NAT 3 ↔ NAT 4 Collaborative Punching & Kernel-Level TUN Bypass**
   - **Role-Aware Birthday-Paradox Punching (`Helper ↔ Host`)**: When another online LumiNoxe client exists on the controller's LAN (or locally), Hub orchestrates a 3-stage native UDP punch (IPv6/direct → port-stride prediction → asymmetric birthday collision: Symmetric NAT 4 `opener` fires 256 sockets at Cone NAT 3's fixed mapped port while Cone NAT 1–3 `scanner` scans random ports), achieving **0% cloud relay** even across strict NAT 3 ↔ NAT 4 pairs.
   - **Automatic Windows Virtual TUN Bypass (`IP_UNICAST_IF`)**: Detects when local proxy TUN adapters (Clash / Mihomo `Meta`, Sing-box, VPN TUNs) hijack public IPv4 UDP routes and binds WAN NAT probes and P2P UDP sockets directly to the physical NIC via `iphlpapi.GetIpAddrTable` + Winsock `IP_UNICAST_IF` (zero subprocess overhead) — no need to disable your proxy.
3. **Zero-Copy High-Priority UDP Relay & Native IPv6 Bridge Optimization**
   - Upgraded both `_AggressivePunchSession` and `_IPv6UdpBridgeSession` hot paths to pre-allocated `bytearray` + `memoryview` + `recvfrom_into` **zero-copy forwarding**, eliminating per-packet allocations and reducing Python GC micro-stutters during long high-bitrate sessions.
   - Elevated Windows relay threads (`ABOVE_NORMAL_PRIORITY_CLASS` + `THREAD_PRIORITY_HIGHEST`), prioritized reverse mouse/keyboard/RTCP control packets with 32-packet video batch fairness, disabled `SIO_UDP_CONNRESET (10054)`, and added RFC 7983 media-peer locking + STUN `txid` routing to stop backup ICE probes from hijacking video RTP.
4. **Smoother WebRTC Playout, ABR Circuit Breaker & Faster Pre-Stream Page Loads**
   - Applied a `16ms` `playoutDelayHint` on remote WAN links (`0ms` on LAN) to absorb natural internet jitter without VSync frame skips; moved experimental ABR to `lp_abr_enabled_v2` (default OFF) with a 25s cooldown, encoder-freeze circuit breaker, and an in-stream toggle button inside Diagnostics.
   - Hub now serves `/lp-overlay/*.js` directly from RAM cache (0 WSS tunnel round-trips + gzip + immutable caching) and caches/gzips `index.js`, `common.js`, `stream.js`, `478.js`, and SVG/PNG icons.
   - Redesigned host cards with dark-espresso display wells so white monitor icons stand out clearly on the light warm-paper theme.

### Release Assets

| File | Description |
| --- | --- |
| `LumiNoxe-Setup-v1.0.7-win-x64.exe` | Windows 10/11 (x64) all-in-one GUI installer bundling portable Foundation Sunshine, `moonlight-web` (`v3.0.2`), frontend plugins (`r105`), and OTA base (`ota_r21`). |
| `LumiNoxe-Server-v1.0.7.tar.gz` | Sanitized single-container Docker server deployment package (`luminoxe-hub` + `coturn`). |
| `SHA256SUMS.txt` | SHA-256 checksums for verifying download integrity. |

### Upgrade Notes
- **Existing `v1.0.5+` Windows Clients**: Automatically update in the background via incremental A/B OTA (~317 KB) when idle, or run `LumiNoxe-Setup-v1.0.7-win-x64.exe` directly to upgrade the base binary (preserves Admin/`SYSTEM` service and config).
- **Linux Server**: Pull the latest multi-arch Docker image or extract `LumiNoxe-Server-v1.0.7.tar.gz` and run `docker compose up -d --build`.

---

## 简体中文

> **发布日期**：2026-12-16 · **内置前端插件**：`r105`（`schema=2`，8 个独立插件） · **客户端 OTA 引擎**：`ota_r21`（`schema=1`，A/B 双槽自动回滚基座）

### 核心亮点

1. **帧速模式「中继 / P2P」独立双子模式（最高 40 Mbps / 90 FPS）**
   - 串流前「视频 → ⚡ 帧速模式」拆分为 **☁️ 中继**（`1000–25000 Kbps`，`10–480 帧`）与 **🔗 P2P**（最高 **40000 Kbps / 90 帧**）两个完全独立的子面板，分别保存码率、帧率、分辨率与自定义宽高。
   - 串流启动及网络链路切换时，云端与局域网接口自动按真实传输方式（P2P 直连/协同 vs 云端 TURN 中继）对齐运行期码率上限。
2. **非对称 NAT 3 ↔ NAT 4 协同暴力打洞 + Windows 内核级 TUN 代理绕过**
   - **非对称生日悖论协同打洞（`Helper ↔ Host`）**：当控制端局域网（或本机）存在在线 LumiNoxe 客户端时，Hub 自动编排三阶段原生 UDP 协同打洞（IPv6/直连 → 端口步长预测 → 对称 NAT 4 `opener` 256 口齐射 vs 锥形 NAT 1~3 `scanner` 单口扫描碰撞），实测可穿透严格端口受限 NAT 3 ↔ 对称 NAT 4，实现 **0 云端中转**。
   - **Windows 内核级虚拟 TUN 绕过（`IP_UNICAST_IF`）**：自动检测本机代理虚拟网卡（Clash / Mihomo `Meta`、Sing-box、VPN TUN 等）对公网 IPv4 UDP 路由的劫持，通过纯 `iphlpapi.GetIpAddrTable` + Winsock `IP_UNICAST_IF` 将 NAT 探测与 P2P 公网 UDP 套接字内核级直出物理网卡（0 子进程开销），无需关闭代理即可消除伪对称 NAT、高抖动与丢包。
3. **零拷贝高优先级 UDP 转发与原生 IPv6 桥接优化**
   - `_AggressivePunchSession` 与 `_IPv6UdpBridgeSession` 热路径全面升级为预分配 `bytearray` + `memoryview` + `recvfrom_into` **零拷贝收发**，减少长时高码率串流期间的 Python GC 微顿。
   - Windows 转发线程自动提权至 `ABOVE_NORMAL_PRIORITY_CLASS` + `THREAD_PRIORITY_HIGHEST`，下行视频每轮限 32 包并优先服务反向鼠标/键盘/RTCP 控制包，屏蔽 `SIO_UDP_CONNRESET (10054)`，并在 Helper 侧启用 RFC 7983 媒体端口锁与 STUN `txid` 精准回路由，杜绝备用 ICE 探测劫持视频 RTP。
4. **WebRTC 播放稳帧、ABR 熔断保护与首页秒开加速**
   - 视频接收端设置 `playoutDelayHint`（公网 `16ms` 吸收 1 帧跨网抖动防跳帧、局域网 `0ms`）；实验性 ABR 迁移至 `lp_abr_enabled_v2`（默认关闭），内置 25 秒冷却、编码器卡顿自动熔断与诊断弹窗一键开关。
   - 云端 Hub 内存直出 `/lp-overlay/*.js`（0 次 WSS 隧道回源 + Gzip + `immutable` 缓存）并缓存压缩 `index.js`、`common.js`、`stream.js`、`478.js` 及图标资源；主机卡片重绘为深暖炭棕显示器视窗，彻底解决浅色纸感主题下白色图标隐身问题。

### 发布文件说明

| 文件 | 用途 |
| --- | --- |
| `LumiNoxe-Setup-v1.0.7-win-x64.exe` | Windows 10/11 (x64) 一键图形安装程序，内置便携版基地 Sunshine、`moonlight-web` (`v3.0.2`)、前端插件（`r105`）与 OTA 基座（`ota_r21`）。 |
| `LumiNoxe-Server-v1.0.7.tar.gz` | 已脱敏的服务端单容器 Docker 部署包（内置 `luminoxe-hub` + `coturn`）。 |
| `SHA256SUMS.txt` | 发布产物 SHA-256 完整性校验清单。 |

### 升级说明
- **已安装 `v1.0.5+` 被控端**：云端更新后可在空闲时通过增量 A/B OTA（约 317 KB）自动静默升级至 `ota_r21`，也可运行 `LumiNoxe-Setup-v1.0.7-win-x64.exe` 直接覆盖升级基座（自动保留管理员/SYSTEM 开机服务与配置）。
- **Linux 云端服务端**：拉取新版 Docker 镜像或解压 `LumiNoxe-Server-v1.0.7.tar.gz` 执行 `docker compose up -d --build` 即可无缝升级。
