# LumiNoxe 项目全景架构与代码审查交接文档

> **文档用途**：供接手工程师、安全审计员及代码审查（Code Review）人员从全局架构到单文件实现，系统性审查 LumiNoxe 全部核心逻辑、网络协议、安全边界、构建测试与发布流程。  
> **基线快照**：`main @ 4d5e9a5` ｜ Windows 客户端 `v1.0.7` ｜ `OVERLAY_REV = 111` ｜ `OTA_PATCH_REV = 27` ｜ Android APK `v1.0.2 (versionCode=3)`  
> **代码规模**：85 个 Git 追踪文件，总计约 **48,116 行**代码与文档（Python / JavaScript / Kotlin / Shell / YAML / Markdown）。

---

## 目录

1. [项目定位与全局架构](#1-项目定位与全局架构)
2. [代码仓库总览与体量分布](#2-代码仓库总览与体量分布)
3. [核心链路与数据流设计](#3-核心链路与数据流设计)
   - [3.1 串流双模式与解码策略](#31-串流双模式与解码策略)
   - [3.2 多层级 P2P 打洞与零中转兜底体系](#32-多层级-p2p-打洞与零中转兜底体系)
   - [3.3 真实手柄六轴陀螺仪全平台透传](#33-真实手柄六轴陀螺仪全平台透传)
4. [分项模块详细拆解](#4-分项模块详细拆解)
   - [4.1 云端中枢服务 `server/`](#41-云端中枢服务-server)
   - [4.2 Windows 客户端与本地协同引擎 `client/`](#42-windows-客户端与本地协同引擎-client)
   - [4.3 浏览器前端插件体系 `client/assets/web_overlay/`](#43-浏览器前端插件体系-clientassetsweb_overlay)
   - [4.4 极简 Android Chromium 客户端 `android/`](#44-极简-android-chromium-客户端-android)
5. [跨端二进制与信令协议规范](#5-跨端二进制与信令协议规范)
6. [安全模型与代码审查重点清单](#6-安全模型与代码审查重点清单)
7. [本地测试、打包构建与 CI/CD 发布流程](#7-本地测试打包构建与-cicd-发布流程)
8. [已知边界与后续待办](#8-已知边界与后续待办)

---

## 1. 项目定位与全局架构

**LumiNoxe** 是一套面向自建用户的**零配置多用户网页远程桌面/游戏串流系统**。它在开源串流内核 **Foundation Sunshine**（编码/输入虚拟化）与 **moonlight-web v3.0.2**（浏览器端 WebRTC/WebCodecs 串流）之上，补齐了以下生产级能力：

- **公网零端口映射接入**：被控端通过内置 WSS 反向隧道主动连入云端 Hub，按账号隔离多台被控主机。
- **高成功率原生级 P2P 打洞**：支持 IPv6 直连、UPnP/NAT-PMP/PCP 端口映射、Windows 内核级虚拟 TUN 代理绕过（Clash/mihomo）、以及同账号辅助节点（Windows Helper 或 Android APK 内置 Helper）的三阶协同暴力打洞（含 256 端口生日碰撞穿透 NAT 3 ↔ NAT 4 对称网络）。
- **低延迟与抗抖动链路**：支持 `⚡ 帧速模式`（WebRTC 中继/P2P 独立档位，P2P 最高 `40 Mbps / 90 FPS`）与 `🛡️ 安全模式`（WSS 保底 `1~12 Mbps`）；自动屏蔽导致移动端硬解崩溃的 HEVC/AV1 4:4:4 误报档位。
- **全平台真实手柄陀螺仪透传**：
  - PC 端官方 Chrome：优先经本机 `LumiNoxeClient` 原生 Windows 共享 HID + Cemuhook DSU（UDP `26760`）零弹窗直通，无本地客户端时自动回落修复后的浏览器 WebHID。
  - Android 端：极简 ~646 KB 系统 Chromium(WebView) 壳 APK，原生调用 Android 12+ `InputDevice.getSensorManager()` 透传蓝牙/有线真实手柄六轴 IMU，并自带原生 Kotlin P2P 打洞助手。
- **安全可回滚热更新**：支持 A/B 双槽增量 Python OTA（`ota_r27`，预自检 + 失败自动回滚 + 不中断 Sunshine）与模块化前端插件同账号自动同步（`overlay r111`）。

### 全局系统拓扑

```mermaid
flowchart TB
    subgraph ControlSide["控制端 (浏览器 / Android APK)"]
        Browser["PC Chrome / Edge\n(moonlight-web + 8 插件)"]
        LocalPC["控制端本机 LumiNoxeClient\n127.0.0.1:47999 / :8092\n• Windows 共享 HID + DSU 陀螺仪桥\n• 局域网 P2P 协同 Helper"]
        APK["Android 极简 APK (~646 KB)\n• 系统 Chromium WebView\n• InputDevice.getSensorManager() IMU\n• MobileP2PHelper (IPv6+256口打洞)"]
    end

    subgraph Cloud["云端服务端 (Docker Compose)"]
        Proxy["Nginx / Caddy\nHTTPS + WSS 入口"]
        Hub["LumiNoxe Hub (aiohttp)\n• 多用户鉴权 / 邀请码 / 验证码\n• 反向隧道复用 (/lp-tunnel)\n• 移动辅助通道 (/lp-api/mobile-helper/ws)\n• SDP 候选注入 & 协同打洞编排"]
        Coturn["Coturn\nSTUN + TURN UDP/TCP 兜底"]
    end

    subgraph HostSide["被控端 Windows PC"]
        Client["LumiNoxeClient.exe\n• WSS 反向隧道 & A/B OTA\n• net_traversal.py (TUN绕过 + 三阶打洞)\n• 局域网联动桥 (:8092 / :47999)"]
        MLWeb["moonlight-web\n(web-server.exe :8091)"]
        Sunshine["Foundation Sunshine\n(NVENC/AMF/QSV + ViGEm DS4/x360)"]
    end

    Browser -- "HTTPS / WSS 信令 & 兜底" --> Proxy
    Browser <-- "ws://127.0.0.1:47999/lp-api/gyro/ws\n(本机原生 HID/DSU 陀螺仪)" --> LocalPC
    APK -- "HTTPS + Cookie Auth WS" --> Proxy
    Proxy --> Hub
    Hub <-- "WSS /lp-tunnel" --> Client
    Hub <-- "WSS /lp-tunnel" --> LocalPC
    Hub <-- "WSS /lp-api/mobile-helper/ws" --> APK
    Client <--> MLWeb <--> Sunshine

    LocalPC <-. "LNXP/LNXD 原生 UDP 直连\n(IPv6 / STUN / 生日碰撞)\n0% 云端中转" .-> Client
    APK <-. "LNXP/LNXD 原生 UDP 直连\n(4G/5G IPv6 / 256口碰撞)\n127.0.0.1 回环给 WebView" .-> Client
    Browser <-. "TURN UDP 兜底" .-> Coturn <-. "TURN" .-> MLWeb
```

---

## 2. 代码仓库总览与体量分布

| 目录 | 文件数 | 代码/文档行数 | 核心职责 |
| :--- | ---: | ---: | :--- |
| `server/` | 14 | 9,571 | 云端 Hub（`aiohttp`）、SQLite WAL 存储、验证码、4 语模板、Docker/Coturn 编排、端到端测试套 |
| `client/src/` | 13 | 11,796 | Windows 被控端/Helper 主逻辑：WSS 隧道、NAT 穿透与暴力打洞、Windows 原生 HID/DSU 桥、OTA、安装与服务管理 |
| `client/assets/web_overlay/` | 9 | 19,405 | 注入到 `moonlight-web` 的 8 个前端插件模块 + `manifest.json` 校验清单 |
| `client/`（构建与引导） | 9 | 2,000 | PyInstaller `run.py` 槽位引导、一键图形安装向导 `setup_wizard.py`、`build_installer.py` 与 `.spec` |
| `android/` | 11 | 2,346 | 极简零三方库 Kotlin Android APK（WebView 壳 + 原生手柄陀螺仪 + 原生 P2P 协同打洞） |
| `.github/` | 5 | 164 | GitHub Actions（Docker 多架构镜像发布、Android APK 自动编译签名）及 Issue/PR 模板 |
| `docs/` & 根目录 | 24 | 2,834 | 运维指南、TODO、历史 Release Notes、一键部署脚本 `install-server.sh`、许可证与变更日志 |
| **合计** | **85** | **48,116** | — |

---

## 3. 核心链路与数据流设计

### 3.1 串流双模式与解码策略

LumiNoxe 将上游 `moonlight-web` 单一配置拆分为两套独立持久化配置（位于 `qos_defaults.js` 的 `lp_mode_video_profiles_v1`），并在切换模式时原子同步至 `mlSettings`：

1. **⚡ 帧速模式（WebRTC，含中继与 P2P 两个独立子配置）**：
   - **中继子档位**：码率上限 `25,000 Kbps`，帧率 `10–480 FPS`。
   - **P2P 直连子档位**：一旦命中原生直连或 Helper 协同直连，自动启用独立 P2P 参数，最高 **`40,000 Kbps / 90 FPS`**。
   - **解码路径**：WebRTC 轨道默认走浏览器原生 `<video>`（`VideoElementRenderer`）硬件零拷贝解码（Windows DXVA/D3D11VA、Android MediaCodec Surface），`playoutDelayHint` 设为 WAN `16 ms` / LAN `0 ms`。
   - **移动端 Canvas 防断连保护**：在 Android / WebView / 不支持 `MediaStreamTrackProcessor` 的环境中，`qos_defaults.js` 会自动在 WebRTC 模式下将 `canvasRenderer` 置为 `false`，避免上游剔除 `<video>` 硬件管线导致无法建链。
   - **实验性 ABR（默认关闭）**：通过 `lp_abr_enabled_v2` 独立迁移默认关闭（25s 冷却 + 冻结熔断保护），可在性能浮窗诊断面板手动开启。
2. **🛡️ 安全模式（WSS 保底，TCP/TLS over `/lp-tunnel`）**：
   - 码率 `1,000–12,000 Kbps`，在 UDP 完全封禁的企业/校园网中提供稳定保底。
   - **解码路径**：WebCodecs `VideoDecoder`（`prefer-hardware` + `optimizeForLatency: true`）→ `VideoElementRenderer` / `CanvasRenderer`。
   - **关键修复（`overlay r109`）**：上游 `moonlight-web` 的 `VideoDecoder.isConfigSupported()` 会导致 Android WebView 误报支持 `hev1.6.6`（HEVC 4:4:4）和 `av01.0.08M`，进而被 NVIDIA NVENC 协商出 `video_codec: 1024` 导致手机 MediaCodec 报 `EncodingError: Decoding error.`。目前在 `qos_defaults.js`（拦截 `VideoDecoder.isConfigSupported`）与 `stream.js` 补丁（`webcodecs_disable_444_rext`）双层屏蔽 4:4:4 档位，确保稳定协商 4:2:0（`hev1.1.6` / `hev1.2.4`）。

### 3.2 多层级 P2P 打洞与零中转兜底体系

```mermaid
sequenceDiagram
    participant WV as 浏览器 / Android WebView
    participant HLP as 辅助节点 Helper\n(本机 PC Client 或 APK MobileP2PHelper)
    participant HUB as 云端 Hub (app.py)
    participant HST as 被控端 Host (net_traversal.py)
    participant MLW as Host moonlight-web

    WV->>HUB: POST /p2p-coordinate (携带 X-LP-Local-Helper: <helper_nid>)
    HUB-->>WV: 返回 Host NAT0~7画像 + Helper 可用状态
    WV->>HUB: POST /n/{host}/api/stream (WebRTC Offer SDP + X-LP-Local-Helper)
    par 并发发起原生三阶协同打洞
        HUB->>HST: p2p_punch_prepare (role=host, secret)
        HUB->>HLP: p2p_punch_prepare (role=helper, secret)
        HST-->>HUB: p2p_punch_ready (pub_v4, v6_addrs, mapped_ext, lan_ip)
        HLP-->>HUB: p2p_punch_ready (pub_v4, v6_addrs, helper_lan_ip, helper_lan_port)
        HUB->>HST: p2p_punch_go (peer=HLP + NAT步长画像)
        HUB->>HLP: p2p_punch_go (peer=HST + NAT步长画像)
        Note over HLP,HST: Stage 1 (0ms): IPv6直连 / LAN / UPnP / STUN<br/>Stage 2 (150ms): 步长/PBA窗口预测<br/>Stage 3 (240ms): 非对称256口生日碰撞 (NAT3↔NAT4)
        HLP<<-->>HST: LNXP 36B HMAC-SHA256 SYN / SYN_ACK / ACK 命中!
        HST-->>HUB: p2p_punch_result (ok=true, method, elapsed_ms)
        HLP-->>HUB: p2p_punch_result (ok=true, method, elapsed_ms)
    and 同步获取 Answer SDP
        HUB->>HST: 转发 Offer SDP -> MLW
        MLW-->>HUB: 返回 Answer SDP (含 Host 本地 UDP 端口 + ice-pwd)
    end
    HUB->>HST: p2p_punch_bind (target_ipv4/port, answer_ice_pwd, offer_ice_pwd)
    HUB->>HLP: p2p_punch_bind (answer_ice_pwd, offer_ice_pwd)
    HUB-->>WV: 注入最高优先级候选 a=candidate:lnxhlp0 ... helper_lan_ip helper_lan_port typ host
    WV<-->HLP: 本机/局域网 UDP (<0.3ms)
    HLP<-->HST: 封装 LNXD+tag 裸 UDP 直连 (0% 云端流量)
    HST<-->MLW: 解包直通 WebRTC RTP/DTLS/SCTP
```

**关键工程优化点（审查重点）**：
1. **Windows 代理 TUN 强制绕过**：`detect_tun_bypass_ifindex()` 通过 `iphlpapi.dll` 的 `GetIpAddrTable` 定位真实物理网卡 `IfIndex`，在所有 IPv4 打洞 Socket 上应用 `IP_UNICAST_IF`，彻底绕过 Clash Verge / `mihomo` `Meta` 虚拟 TUN 路由劫持（实测 10 分钟 97.7 万包 0 泄露）。
2. **RFC 7983 媒体锁 + STUN `txid` 精确路由**：避免 WebRTC 后台次级 ICE STUN 探针抢占正在传输视频的 `_browser_peer`（此前曾导致视频突发丢包/断流）。
3. **零拷贝与反向控制优先**：Python 端使用预分配 `bytearray`/`memoryview` + `recvfrom_into`，出站视频每次 `select()` 轮次上限 32 包，保障反向键鼠/手柄/RTCP NACK 延迟 `<0.1 ms`；屏蔽 Windows `SIO_UDP_CONNRESET (10054)` 并提升中继线程优先级。
4. **三级无感兜底**：协同打洞未命中时，WebRTC 自动无缝退回云端 Coturn TURN UDP/TCP；若 UDP 被完全阻断，可切安全模式 WSS 保底。

### 3.3 真实手柄六轴陀螺仪全平台透传

| 控制端场景 | 采集通道 | 协议与唤醒要点 | 下游注入路径 |
| :--- | :--- | :--- | :--- |
| **PC 官方 Chrome（本机有 `LumiNoxeClient`）** | `gyro_bridge.py` → `ws://127.0.0.1:47999/lp-api/gyro/ws` | Windows 共享模式 HID（`FILE_SHARE_READ \| FILE_SHARE_WRITE`）直读 PS4/PS5/Switch Pro，不与 Chrome Gamepad API / Steam 冲突；同时支持 Cemuhook DSU UDP `26760`（兼容 DS4Windows / 飞智空间站 / BetterJoy / reWASD） | `gyro_motion.js` → `ControllerArrival(PlayStation/Nintendo, gyro:true)` + `ControllerMotion` |
| **PC 官方 Chrome（无本地客户端）** | 浏览器原生 `navigator.hid`（WebHID） | 调用 `requestDevice()` 前自动退出全屏和指针锁定；Switch Pro USB `0x80` 握手；按 HID 描述符动态计算 DS4(`0x11`)/DualSense(`0x31`) 蓝牙唤醒包长 + Feature Report `0x02`/`0x05` | 同上 |
| **Android 极简 APK（Android 12+）** | `ControllerGyroManager.kt` → `window.__LP_NATIVE_GYRO_PUSH__` | 系统官方 `InputDevice.getSensorManager()` 直接订阅外接蓝牙/有线手柄 `TYPE_GYROSCOPE`（`rad/s → deg/s`）与 `TYPE_ACCELEROMETER`（`m/s²`），不拆内核驱动、不抢按键，穿透转发到 `#lp-stream-host-frame` iframe | 同上 |
| **手机浏览器（拉伸手柄/无外设）** | `RelativeOrientationSensor`（硬件四元数） / `DeviceMotionEvent` | 自动横竖屏轴向重映射、互补滤波重力融合、玩家空间/世界空间/原生六轴 | 同上 |

> **防 Sunshine x360 锁死补丁**：`installer.py` 与 `app.py` 同步对 `stream.js` 的 `sendControllerAdd` 打了 `gamepad_auto_type` 补丁；当手柄陀螺仪开启（`__LP_GYRO_FORCE_DS4__` 或 `lp_gyro_active_mode_v1 === "gamepad"`）时，即使非原厂/XInput 手柄接入也优先以 `PlayStation (gyro:true, accel:true)` 上报，避免 Sunshine（`gamepad = auto, motion_as_ds4 = true`）在 0 号槽建出无陀螺仪的 x360 虚拟手柄而丢弃 `ControllerMotion`。

---

## 4. 分项模块详细拆解

### 4.1 云端中枢服务 `server/`

| 文件 | 行数 | 职责与核心逻辑 |
| :--- | ---: | :--- |
| [server/hub/app.py](../server/hub/app.py) | 4,832 | Hub 主程序（`aiohttp.web`），包含全部 52 个 HTTP/WS 路由、反向隧道复用、SDP 重写、协同打洞编排、OTA/插件缓存与分发、远程 Sunshine Web UI 反向代理 |
| [server/hub/storage.py](../server/hub/storage.py) | 678 | SQLite WAL 持久化（用户、PBKDF2 密码哈希、设备节点、邀请码、流量/在线时长统计）；含**非空数据库损坏拒绝清空保护**（防意外丢库） |
| [server/hub/captcha.py](../server/hub/captcha.py) | 237 | 纯本地滑块/图形验证码（零外部 API 依赖），用于登录与邀请码注册防爆破 |
| [server/hub/templates.py](../server/hub/templates.py) | 1,215 | 门户首页、登录/注册/初始化页、管理员后台 HTML 渲染（温润纸感主题） |
| [server/hub/i18n.py](../server/hub/i18n.py) | 829 | 简体中文 / 繁体中文 / English / 日本語 四语词典 |
| [server/hub/test_hub.py](../server/hub/test_hub.py) | 1,305 | 自动化回归测试套（25+ 端到端场景：注册/登录/隔离、反向隧道代理、WSS 视频帧丢弃保护、OTA & Overlay 签名与篡改拦截、真实双客户端 NAT3↔NAT4 生日打洞、防 STUN 劫持与 RTP 突发 0 丢包） |
| [server/entrypoint.py](../server/entrypoint.py) | 203 | 容器统一入口：按环境变量渲染 Coturn 配置、自动生成密钥、并行拉起 Coturn 与 Hub |
| [server/docker-compose.yml](../server/docker-compose.yml) | 139 | Docker Compose 部署模板（`luminoxe` + 可选反向代理 + 持久化卷 `/data`） |
| [server/Dockerfile](../server/Dockerfile) | 34 | 轻量 Python + Coturn 镜像构建定义 |

#### Hub 路由分组清单（共 52 条路由）
- **认证与账号管理**：`/setup`、`/lp-auth/login`、`/lp-auth/logout`、`/lp-auth/register`、`/lp-auth/captcha/new`、`/lp-api/register`、`/lp-api/sync-password`、`/lp-api/me/reset-token`
- **管理后台**：`/admin`、`/lp-api/admin/invites`、`/lp-api/admin/invites/{code}/revoke`、`/lp-api/admin/users/{username}/{action}`
- **反向隧道与移动打洞辅助**：
  - `GET /lp-tunnel`：Windows 客户端 `Bearer join_token` 鉴权长连接
  - `GET /lp-api/mobile-helper/ws`：Android APK 登录 Cookie（`lp_portal_session`）鉴权长连接，创建 `helper_only=True` 隐藏辅助会话（不计入 `online_nodes`、不向泛局域网泄露，仅响应携带精确 `X-LP-Local-Helper` 的同一台手机请求）
- **节点代理与远程 Sunshine 管理**：`/`、`/n/{node_id}/{tail:.*}`（含 RAM 缓存静态资源直供 + `stream.js` 补丁注入 + WebRTC Answer Helper 候选注入）、`/s/{node_id}/{tail:.*}`
- **P2P 编排与网络诊断**：`/lp-api/nodes/{node_id}/p2p-coordinate`、`/p2p-probe`、`/ice-diag`、`/net-diag`、`/helper-punch-test`、`/net-diag/ping`、`/net-diag/download`、`/net-diag/report`、`/lan-info`
- **串流租约与主机联动**：`/stream-claim`、`/stream-lease`、`/stream-release`、`/gamepad`、`/game-mode`、`/sunshine/coupled`、`/sunshine/stop-session`、`/bitrate`、`/lp-api/self-guard/bind`
- **热更新与静态资源**：`/lp-api/health`、`/lp-api/ota/status`、`/lp-api/ota/upload`、`/lp-assets/{fname}`

---

### 4.2 Windows 客户端与本地协同引擎 `client/`

| 文件 | 行数 | 职责与审查要点 |
| :--- | ---: | :--- |
| [client/run.py](../client/run.py) | 126 | PyInstaller 入口：读取 `.ota/state.json`，优先将 `pending_slot`/`active_slot` 插入 `sys.path[0]` 实现增量 Python 热加载；若 `pending_slot` 连续启动失败 ≥2 次自动回滚至 `prev_slot` 或内置代码；支持 `--self-test --ota-probe-dir <slot>` 激活前冒烟校验 |
| [client/src/net_traversal.py](../client/src/net_traversal.py) | 3,514 | 网络穿透核心引擎：NAT 0–7 分级探测、UPnP/NAT-PMP/PCP 映射、`detect_tun_bypass_ifindex`（绕过虚拟 TUN 网卡）、`IPv6UdpBridgeManager`、`P2PProbeResponder`、`AggressiveP2PManager`（三阶打洞 + 零拷贝 `recvfrom_into` + RFC 7983 媒体锁 + STUN `0x0101` 签名重写） |
| [client/src/tunnel.py](../client/src/tunnel.py) | 1,884 | `EmbeddedTunnelClient`：WSS 反向隧道复用、Sunshine 白名单 API 代理（严格限制 12 个路径）、局域网联动桥（`0.0.0.0:8092` + `127.0.0.1:47999`，含 CORS + PNA 响应头）、`_WinImeLocker` 游戏输入法锁、本机回环独占的 `/lp-api/gyro/status` 与 `/lp-api/gyro/ws` |
| [client/src/gyro_bridge.py](../client/src/gyro_bridge.py) | 1,055 | 纯 `ctypes` 64 位 Windows 共享 HID 直读（`setupapi.dll`/`hid.dll`/`kernel32.dll`，`OVERLAPPED` 异步读防卸载死锁）+ Cemuhook DSU UDP 客户端 + 70ms 空闲探测 + 按需订阅启停 |
| [client/src/service_manager.py](../client/src/service_manager.py) | 1,254 | 本机 Sunshine（Windows 服务 `SunshineService`）与 `moonlight-web`（`web-server.exe`）进程托管、凭据同步、端口探测与防火墙放行 |
| [client/src/ui.py](../client/src/ui.py) | 1,297 | Tkinter 图形管理主界面 + `pystray` 系统托盘、实时日志与连接状态展示 |
| [client/src/installer.py](../client/src/installer.py) | 815 | 解压/修复内嵌便携版 Sunshine 与 `moonlight-web`，并对 `stream.js` 应用 5 组受检补丁（WSS 黑屏修复、Trickle ICE、`__LP_STREAM_BRIDGE__`、`gamepad_auto_type`、`webcodecs_disable_444_rext`） |
| [client/src/ota_updater.py](../client/src/ota_updater.py) | 512 | A/B 双槽安全热更引擎（`OTA_PATCH_REV=27`）：正则路径白名单（仅允许 `src/*.py` 与 `assets/web_overlay/*.{js,json}`）、单文件/总包大小上限、逐文件 + 整包 SHA-256 校验、自检子进程验证、空闲保权重启（永不停止 `SunshineService`） |
| [client/src/overlay_bundle.py](../client/src/overlay_bundle.py) | 367 | 模块化前端插件包打包、校验与热植入（`OVERLAY_REV=111`, `PLUGIN_SCHEMA=2`） |
| [client/src/service_runner.py](../client/src/service_runner.py) | 300 | 无界面后台守护运行模式 |
| [client/src/config_store.py](../client/src/config_store.py) | 210 | `luminoxe_client.json` 原子读写与默认目录解析 |
| [client/src/main.py](../client/src/main.py) / [hub_api.py](../client/src/hub_api.py) / [i18n.py](../client/src/i18n.py) | 1,100 | 单实例互斥、Hub 注册 API、四语文案 |
| [client/setup_wizard.py](../client/setup_wizard.py) / [build_installer.py](../client/build_installer.py) | 1,250 | 独立图形安装器（自动提权、注册开机自启与卸载项）与全量 90 MB 单文件安装包构建脚本 |

---

### 4.3 浏览器前端插件体系 `client/assets/web_overlay/`

所有插件通过 [manifest.json](../client/assets/web_overlay/manifest.json)（`schema=2, overlay_rev=111`）按 `order` 顺序注入 `index.html` / `stream.html`，每个文件均记录字节数与 SHA-256：

| Order | 模块 ID / 文件 | 作用域 | 行数 | 核心职责 |
| ---: | :--- | :---: | ---: | :--- |
| 10 | [plugin_core.js](../client/assets/web_overlay/plugin_core.js) | `all` | 2,209 | 插件注册/开关持久化中心、全站温润纸感视觉系统、弹窗互斥与光标管理、主机卡片深色图标底座修复 |
| 20 | [qos_defaults.js](../client/assets/web_overlay/qos_defaults.js) | `all` | 2,905 | 双模式视频参数隔离、防自串流探针、本机 Helper ID 读取（含 `LumiNoxeAndroid` 桥）、WebRTC ICE 策略与 DCUtR 预协调、移动端 WebRTC Canvas 自动回落、WebCodecs 4:4:4 屏蔽、画布防闪烁、`playoutDelayHint` 调优 |
| 30 | [sunshine_sync.js](../client/assets/web_overlay/sunshine_sync.js) | `index` | 2,320 | 网页端「设置」双向同步被控端 Sunshine 编码器、HDR、音频输出、麦克风重定向、虚拟显示器与手柄模式 |
| 40 | [stats_hud.js](../client/assets/web_overlay/stats_hud.js) | `stream` | 3,006 | 串流顶部低开销性能浮窗、云端中转 vs 本地直连流量实时拆解、安卓可滑动诊断弹窗、协同打洞实测、HTTPS/UDP 对比、阶梯码率压测、实验性 ABR（默认关闭） |
| 50 | [touch_controls.js](../client/assets/web_overlay/touch_controls.js) | `stream` | 4,473 | 移动端触控虚拟手柄、自定义键位布局、侧边栏菜单容器与快捷操作 |
| 60 | [game_mode.js](../client/assets/web_overlay/game_mode.js) | `stream` | 1,133 | 游戏模式：联动被控端及控制端本机 `:47999` 锁定英文输入法，防止 WASD 触发中文候选框 |
| 70 | [gyro_motion.js](../client/assets/web_overlay/gyro_motion.js) | `stream` | 3,084 | 全平台体感陀螺仪：手机四元数/DeviceMotion + PC 本地桥优先 + 浏览器 WebHID 修复 + Android APK 原生桥 + 5 种体感空间 + 自动静置去漂移 + Sunshine 虚拟手柄槽位升级 |
| 80 | [cursor_hide.js](../client/assets/web_overlay/cursor_hide.js) | `stream` | 196 | 串流画面内自动隐藏本地指针，展开菜单/移出画布自动恢复 |

---

### 4.4 极简 Android Chromium 客户端 `android/`

采用**零 AndroidX / 零第三方依赖**纯系统 Framework 设计，直接复用手机系统内置 **Android System WebView（Chromium 内核 + MediaCodec 硬解）**，最终签名 APK 仅 **646 KB**：

| 文件 | 行数 | 职责与审查要点 |
| :--- | ---: | :--- |
| [android/app/src/main/java/com/luminoxe/mobile/MainActivity.kt](../android/app/src/main/java/com/luminoxe/mobile/MainActivity.kt) | 628 | 单 Activity 沉浸式全屏 WebView 容器；自动横屏全屏垫片（拦截 `screen.orientation.lock`、`requestFullscreen`、`#lp-stream-host-frame` 及 `onShowCustomView`，无视系统竖屏锁切 `SCREEN_ORIENTATION_SENSOR_LANDSCAPE`）；`LumiNoxeAndroid` JS 桥；防误触返回菜单（方向/本机打洞状态/切网址/刷新/手柄诊断/退出）；仅对 RFC1918 私有局域网允许自签 TLS 证书，公网域名严格校验证书 |
| [android/app/src/main/java/com/luminoxe/mobile/ControllerGyroManager.kt](../android/app/src/main/java/com/luminoxe/mobile/ControllerGyroManager.kt) | 273 | 基于 Android 12+（API 31+）`InputManager.InputDeviceListener` + `InputDevice.getSensorManager()` 订阅物理手柄的 `TYPE_GYROSCOPE`（`rad/s → deg/s`）与 `TYPE_ACCELEROMETER`（`m/s²`），160Hz 节流转发至顶层及 `#lp-stream-host-frame` iframe 的 `window.__LP_NATIVE_GYRO_PUSH__` |
| [android/app/src/main/java/com/luminoxe/mobile/MobileP2PHelper.kt](../android/app/src/main/java/com/luminoxe/mobile/MobileP2PHelper.kt) | 1,323 | 纯标准库 RFC 6455 WSS 客户端（自动提取 `lp_portal_session` Cookie）+ STUN/IPv6 NAT 探测 + `DatagramChannel`/`Selector` 三阶协同打洞（IPv6 直连 / 步长 PBA / 256 端口生日碰撞）+ `LNXP`/`LNXD` 加解密校验 + RFC 7983 媒体锁 + STUN `0x0101` `XOR-MAPPED-ADDRESS` 回写 + `127.0.0.1` 回环中继 |
| [android/app/build.gradle.kts](../android/app/build.gradle.kts) | 40 | `compileSdk=35, targetSdk=35, minSdk=26`，Kotlin 2.0.21 + AGP 8.7.3，零外部依赖 |
| [android/app/src/main/AndroidManifest.xml](../android/app/src/main/AndroidManifest.xml) | 33 | 仅申请最小必需权限：`INTERNET`、`ACCESS_NETWORK_STATE`、`HIGH_SAMPLING_RATE_SENSORS`、`RECORD_AUDIO`、`MODIFY_AUDIO_SETTINGS`、`WAKE_LOCK` |

---

## 5. 跨端二进制与信令协议规范

审查人员在核对跨语言实现（Python `net_traversal.py` ↔ Kotlin `MobileP2PHelper.kt` ↔ Hub `app.py`）时，请重点核验以下协议不变量：

### 5.1 反向隧道二进制帧（`tunnel.py` ↔ `app.py`）
- 帧头：`[kind: 1B][sid_len: 1B][sid: ASCII][payload: N B]`
- `kind` 定义：`0x01 = KIND_HTTP_CHUNK`、`0x02 = KIND_WS_BIN`、`0x03 = KIND_WS_TEXT`。

### 5.2 原生 P2P 协同打洞控制包 `LNXP`（固定 36 字节，网络字节序）
```text
Offset  Len  Field
0       4    Magic = "LNXP"
4       1    stg_byte = (role == "helper" ? 0x80 : 0x00) | (stage & 0x7F)
5       1    kind (0=SYN, 1=SYN_ACK, 2=ACK, 3=KEEPALIVE)
6       4    tag = SHA256(secret || ":tag")[0..4]
10      2    seq (uint16 big-endian)
12      8    nonce (8 bytes CSPRNG)
20      16   mac = HMAC-SHA256(secret, bytes[0..20])[0..16]
```
- **防反射机制**：收到 `LNXP` 后校验 `role_bit`，`host` 拒绝 `role_bit == 0x00`，`helper` 拒绝 `role_bit == 0x80`。

### 5.3 原生 P2P 数据封装包 `LNXD`（8 字节头 + 原始 WebRTC UDP 载荷）
```text
Offset  Len  Field
0       4    Magic = "LNXD"
4       4    tag = SHA256(secret || ":tag")[0..4]
8       N    Raw WebRTC Datagram (STUN / DTLS / SRTP / SRTCP)
```
- **载荷安全与路由**：STUN 请求/响应（首字节 `0..3` 且偏移 `+4` 为 `0x2112A442`）按 12 字节 `txid` 精确回传并重写 `XOR-MAPPED-ADDRESS` + `MESSAGE-INTEGRITY (HMAC-SHA1)` + `FINGERPRINT (CRC32 ^ 0x5354554E)`；首字节 `≥ 20`（RFC 7983 DTLS/RTP/RTCP）锁定活跃媒体对端 `_browser_peer`。

### 5.4 PC 本地陀螺仪桥协议（`tunnel.py` + `gyro_bridge.py` ↔ `gyro_motion.js`）
- 监听端点：`127.0.0.1:47999` / `:8092`（**严格校验仅限回环 IP 访问**，拒绝局域网其他机器）。
- `GET /lp-api/gyro/status?dsu_port=26760`：返回已枚举的 Windows HID 手柄列表与 DSU 70ms 探测状态。
- `WS /lp-api/gyro/ws?source=auto|hid|dsu&dsu_port=26760`：按需推送 `{"t":"status",...}` 与 250Hz `{"t":"imu","src":...,"kind":...,"gx":...,"gy":...,"gz":...,"ax":...,"ay":...,"az":...}`（统一转换至 SDL/Moonlight 右手坐标系：`+X 右, +Y 上, +Z 朝向玩家`，单位 `deg/s` 与 `m/s²`）。

---

## 6. 安全模型与代码审查重点清单

建议代码审查人员按以下 **10 项高优先级检查点** 逐项复核：

1. **多用户节点与代理隔离（`server/hub/app.py`）**
   - 核查 `_resolve_owned_session()`、`handle_node_proxy()`、`handle_sunshine_proxy()` 是否对所有 `/n/{node_id}/*`、`/s/{node_id}/*`、`/lp-api/nodes/{node_id}/*` 路由强制校验 `session.owner == user["username"]`。
   - 核查 `helper_only=True` 的手机辅助会话（`handle_mobile_helper_ws`）是否**绝不**被 `_find_lan_helper_session` 的泛局域网扫描选中，仅在 `preferred_helper_nid` 精确命中且同属一用户时使用。
2. **Sunshine 受限白名单代理（`client/src/tunnel.py`）**
   - 核查 `target == "sunshine_auth"` 的 12 个允许路径白名单与 `_lan_cors_mw` 的局域网 IP 限制，确认不存在路径穿越（`..`）或未授权 Sunshine API 暴露。
3. **本机回环敏感接口保护（`client/src/tunnel.py`）**
   - 核查 `/lp-api/gyro/status` 与 `/lp-api/gyro/ws` 的 `_is_loopback_peer()` 鉴权（仅允许 `127.0.0.1` / `::1`），防止同局域网其他主机窃取本机手柄数据。
   - 核查 `_lan_cors_mw` 中 `if not getattr(resp, "prepared", False)` 保护，防止 WebSocket 响应触发头修改异常。
4. **OTA 增量热更新与插件分发安全性（`client/src/ota_updater.py`, `overlay_bundle.py`, `run.py`）**
   - 核查 `_ALLOWED_PATH_RE` 路径白名单、单文件/总包体积限制、SHA-256 完整性校验、A/B 槽位切换原子性及 `pending_tries >= 2` 自动回滚逻辑。
   - 核查 `restart_client_preserving_elevation()` 是否在确认无活跃串流会话时才重启，且绝不触发 `SunshineService` 停止。
5. **Android WebView 安全边界（`android/.../MainActivity.kt`）**
   - 核查 `onReceivedSslError`：**仅**对私有局域网 IP（`127.0.0.1`/`10.*`/`192.168.*`/`172.16-31.*`）放行自签证书，公网域名一律 `handler.cancel()`。
   - 核查 `ws.allowFileAccess = false`、`@JavascriptInterface` 暴露的 7 个方法（`getStatusJson`, `startGamepadGyro`, `stopGamepadGyro`, `setLandscape`, `setPortrait`, `getLocalHelperNodeId`, `getP2PStatusJson`, `openSettings`）是否存在任意命令执行或隐私泄露风险。
   - 核查 `evaluateJavascript` 注入参数是否全部经过 `JSONObject.quote()` 或固定浮点格式化，杜绝 JS 注入。
6. **原生 UDP 打洞内存与句柄生命周期（`net_traversal.py`, `MobileP2PHelper.kt`）**
   - 核查 256 个生日碰撞 Socket 在命中或超时后是否 100% 关闭（`_close_non_winning()` / `closeAllSockets()`），防止文件描述符泄漏（Android 默认 `ulimit -n = 1024`）。
   - 核查中继循环 120s 空闲超时退出与 `p2p_punch_close` 清理。
7. **Windows 64 位 `ctypes` 内存安全（`gyro_bridge.py`, `net_traversal.py`）**
   - 核查所有 `WinDLL` 函数是否显式声明 `argtypes` 与 `restype`（尤其是 `HANDLE`/`c_void_p` 指针，避免 64 位截断）。
   - 核查 `OVERLAPPED` + `CancelIo` + `CloseHandle` 在手柄拔出或线程退出时无句柄泄漏与阻塞死锁。
8. **防自串流机制（`qos_defaults.js`, `app.py`, `tunnel.py`）**
   - 核查本机 `127.0.0.1:47999/lp-api/self-identity` HMAC 证明与 `/lp-api/self-guard/bind` 校验，确保“控制端 A 串流被控端 B”不被误拦，同时“本机串流本机”被可靠阻断。
9. **WebCodecs / WebRTC 兼容性补丁（`qos_defaults.js`, `installer.py`, `app.py`）**
   - 核查 `MOONLIGHT_STREAM_ICE_PATCH_GROUPS` 在 `installer.py` 与 `app.py` 中保持**完全一致**，避免两端补丁漂移。
10. **敏感信息零入库检查**
    - 确认仓库内零个人域名、公网 IP、密码、`join_token`、TURN 凭据、PAT 或私钥文件。

---

## 7. 本地测试、打包构建与 CI/CD 发布流程

### 7.1 自动化测试命令（Windows PowerShell）

```powershell
# 1. 云端 Hub + 协同打洞 + OTA + 插件同步 端到端回归测试（25+ 场景）
python -B server\hub\test_hub.py

# 2. PC 本地 HID 枚举与 DSU 协议单元测试
python -B -c "import sys; sys.path.insert(0, 'client'); from src import gyro_bridge as gb; print(len(gb.enumerate_hid_controllers()))"

# 3. 清理 __pycache__（提交/打包前建议执行）
Get-ChildItem -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force
```

### 7.2 产物打包与 CI/CD

| 产物 | 构建方式 | 输出路径 / 触发条件 |
| :--- | :--- | :--- |
| **Windows 客户端安装包**（~90 MB，含便携 Sunshine + moonlight-web） | 本机执行 `python client\build_installer.py`（依赖 PyInstaller） | `release/LumiNoxe-Setup-v<ver>-win-x64.exe` |
| **云端 Hub Docker 镜像**（`linux/amd64`, `linux/arm64`） | [docker-publish.yml](../.github/workflows/docker-publish.yml) | 推送 `v*` tag 或手动触发 |
| **Android 极简 APK**（~646 KB，v2/v3 签名） | [build-android-apk.yml](../.github/workflows/build-android-apk.yml) | 修改 `android/**` 推送 `main` 或手动触发，产物归档为 `LumiNoxe-Android-APK` |
| **增量客户端 OTA 热更**（~335 KB） | 客户端启动自动导出或在管理接口上传至 Hub `/data/client_ota/` | 同账号在线客户端自动静默验证、写入非活跃槽并空闲重启生效（不中断 Sunshine） |

---

## 8. 已知边界与后续待办

- **Android 11 及以下外接手柄陀螺仪**：当前 APK 使用 Android 12+（API 31+）官方 `InputDevice.getSensorManager()`（蓝牙与 USB 均支持且不拆驱动）；Android 11 及以下如需外接手柄陀螺仪，可在 `android/` 内补充可选的 `UsbManager` 有线 HID 读取器（已记入 [TODO.md](TODO.md)）。
- **Android APK 正式发布签名**：当前 CI 为便于零密钥快速测试使用 debug 签名密钥对 `release` 包进行 v2/v3 签名；若面向公开发行升级链路，建议在 GitHub Secrets 中配置固定发布 Keystore（保持签名指纹一致以便长期覆盖升级）。
- **XInput 模式手柄陀螺仪**：Xbox/XInput 协议硬件层本身不输出陀螺仪数据，PC 端需切至 PS4/PS5/Switch 模式或通过 DS4Windows / 飞智空间站输出 Cemuhook DSU（`26760`），Android 端需将手柄切换至 PS4 / DualSense / Switch Pro 模式。
- **双端极端对称 NAT 4 + 无 IPv6**：当被控端与手机/控制端同时处于无公网 IPv6 的随机端口 NAT 4 对称网络下，三阶打洞可能无法命中，系统将自动无缝回落至云端 Coturn TURN UDP 或 WSS 安全模式保底。
