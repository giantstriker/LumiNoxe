> **[English](./THIRD_PARTY_LICENSES.md) | 简体中文**

# 开源协议与上游组件归属声明（Third-Party Licenses & Attributions）

LumiNoxe 是围绕 **Foundation Sunshine**、**Moonlight Web Stream（`moonlight-web`）**、**coturn** 与 **EasyTier** 编写的轻量级双模式打包部署、NAT 穿透与整合套件。所有核心画面采集、GPU 编码、串流协议、网页播放、中继转发及虚拟组网能力均由上述上游开源项目实现。

本文档列出本仓库中包含、编译集成或引用的每一项上游二进制包、Python/Android 第三方依赖、借用资源、公开数据及协议/交互参考，标明精确来源与授权协议。

---

## 一、协议范围说明

- **封装层协议**：**GNU General Public License v3.0 or later（GPL-3.0-or-later）**
- **协议正文**：见根目录 [LICENSE](./LICENSE)（中文参考说明：[LICENSE_cn.md](./LICENSE_cn.md)）
- **原因**：本封装层内置并集成了 **Foundation Sunshine（GPL-3.0）** 与 **moonlight-web-stream（GPL-3.0-or-later）**，同时客户端托盘依赖 **pystray（LGPL-3.0-or-later）**，因此外围封装脚本与伴侣客户端代码采用 `GPL-3.0-or-later` 以完全满足所有上游协议兼容要求。

---

## 二、核心上游开源软件（内置 / 拉取）

### 1. Foundation Sunshine（核心被控端引擎）
- **上游仓库**：<https://github.com/AlkaidLab/foundation-sunshine>
- **更上游来源**：<https://github.com/SunshineStream/Sunshine> / <https://github.com/LizardByte/Sunshine>
- **内置版本**：`v2026.1202.61647.杂鱼`（Windows AMD64 Portable）
- **协议**：**GNU General Public License v3.0（GPL-3.0）**
- **位置**：`client/packages/Sunshine-Windows-AMD64-portable.zip`（已在 `.gitignore` 中忽略大文件归档；CI 构建时动态拉取，安装时解压至 `.runtime/sunshine/`）
- **品牌声明（遵照上游 `NOTICE`）**：
  > “Foundation Sunshine” 名称、Logo 及相关品牌标识不属于 GPL-3.0 授权范围，归 AlkaidLab 所有。LumiNoxe 仅为第三方打包封装，与 AlkaidLab 无隶属或背书关系。
- **包内附带的子组件与驱动协议**（原声明均完整保留于 `.runtime/sunshine/licenses/` 与 `.runtime/sunshine/tools/`）：
  | 子组件 | 版本 | 协议 | 上游地址 |
  | --- | --- | --- | --- |
  | ViGEmBus | 1.22.0 | BSD-3-Clause | <https://github.com/nefarius/ViGEmBus> |
  | usbip-win2 | 0.9.8.1 | BSD-2-Clause | <https://github.com/vadimgrn/usbip-win2> |
  | nefcon | 1.18.74 | MIT | <https://github.com/nefarius/nefcon> |
  | ZakoVDD | 0.18.2 / 0.15.10 | MIT | <https://github.com/qiin2333/zako-vdd> |
  | Zako Virtual Mouse driver | 1.3.2 | Proprietary（允许随主机软件包二进制再分发） | <https://github.com/AlkaidLab/ZakoVirtualMouse> |
  | zlib (`zlib1.dll`) | - | Zlib License | <https://github.com/madler/zlib> |
  | libwebp | - | BSD-3-Clause (+ PATENTS) | <https://chromium.googlesource.com/webm/libwebp> |
  | MinHook (`tools/mat-capture/`) | - | BSD-2-Clause | <https://github.com/TsudaKageyu/minhook> |
  | PyroWave (`tools/pyrowave/`) | - | MIT AND GPL-3.0-only（上游 Hans-Kristian Arntzen 为 MIT，AlkaidLab 修改为 GPL-3.0-only） | <https://github.com/Themaister/pyrowave> / AlkaidLab fork |
  | Granite / Volk / Vulkan-Headers (`tools/pyrowave/`) | - | MIT / Apache-2.0 OR MIT | Khronos Group / Arseny Kapoulkine / Themaister |
  | Collapse Launcher 配置与解码元数据（`assets/sparxie/`） | - | MIT（Copyright (c) neon-nyan / Collapse Launcher） | <https://github.com/CollapseLauncher/Collapse> |
  | NVIDIA DLSS / Optical Flow / RTX Video 声明（`tools/hdr_enhanced/`） | - | NVIDIA SDK License / Notices | 见 `.runtime/sunshine/tools/hdr_enhanced/` |

### 2. Moonlight Web Stream（`moonlight-web`，核心网页串流服务与前端）
- **上游仓库**：<https://github.com/MrCreativ3001/moonlight-web-stream>
- **内置版本**：`v3.0.2`（Windows x64 `web-server.exe` + `static/` 前端 + WASM）
- **协议**：**GNU General Public License v3.0 or later（GPL-3.0-or-later）**
- **位置**：`client/packages/moonlight-web-v3.0.2-windows.zip`（已在 `.gitignore` 忽略；CI 自动拉取，安装时解压至 `.runtime/moonlight-web/`）
- **封装方式**：写入 `config.json`，向前端 HTML 注入由 9 个模块化脚本组成的 `schema=2` Web Overlay（`direct_shim.js`、`plugin_core.js`、`qos_defaults.js`、`sunshine_sync.js`、`stats_hud.js`、`cursor_hide.js`、`game_mode.js`、`gyro_motion.js`、`touch_controls.js`），并通过 `patch_moonlight_js_checked` 注入最小化前端挂钩，未改动上游二进制可执行文件。

### 3. coturn（STUN/TURN 中继服务）
- **上游仓库**：<https://github.com/coturn/coturn>
- **集成方式**：在服务端单容器镜像内通过 Debian `apt` 安装 `coturn`
- **协议**：**BSD-3-Clause**
- **位置**：`server/Dockerfile`、`server/entrypoint.py`、`server/docker-compose.yml`

### 4. EasyTier 及随附 Windows 驱动（Direct 直连模式信令与发现）
- **上游仓库**：<https://github.com/EasyTier/EasyTier>
- **协议**：**Apache-2.0**
- **位置**：
  - Windows 运行时（`.runtime/easytier/easytier-core.exe`，由 `client/src/direct/bootstrap.py` 自动拉取并校验 SHA-256，由 `client/build_installer.py` 打入安装包）
  - Android 原生库（`android/app/src/main/jniLibs/arm64-v8a/libeasytier_ffi.so`）与完整许可证文本（`android/app/src/directLicenses/EasyTier-LICENSE.txt`）
- **Windows EasyTier 压缩包内随附组件**：
  | 组件 | 协议 | 用途 | 上游地址 |
  | --- | --- | --- | --- |
  | `wintun.dll` | **GPL-2.0**（已签名预编译驱动） | Windows 三层虚拟 TUN 网卡 | <https://www.wintun.net/> |
  | `Packet.dll` | Npcap / WinPcap 再分发条款 | EasyTier 随包数据链路辅助库 | <https://npcap.com/> |

---

## 三、借用的资源、公开数据与交互/协议参考

### 1. 应用图标（`client/assets/app.ico`）
- **来源**：直接复制自 **LizardByte/Sunshine**（<https://github.com/LizardByte/Sunshine>）的 `assets/web/images/sunshine.ico`。
- **协议**：**GPL-3.0**（上游 Sunshine 项目图标）。
- **提示**：如对外以独立品牌发布，建议替换为其他图标以避免与 Sunshine 商标混淆。

### 2. 中国大陆 IPv4 网段离线表（`server/hub/cn_cidrs.bin`）
- **来源**：整理自 **APNIC** 公开的 RIR 地址分配统计文件 <https://ftp.apnic.net/apnic/stats/apnic/delegated-apnic-latest>（筛选 `apnic|CN|ipv4` 记录并压缩）。
- **用途**：供 `server/hub/captcha.py` 离线区分验证码语言区域。

### 3. 移动端虚拟按键交互参考
网页适配脚本 `client/assets/web_overlay/touch_controls.js` 的移动端悬浮按键布局与交互形式参考自安卓 Moonlight 生态（使用浏览器端 JavaScript 独立编写，未拷贝上游 Java/Kotlin 源码）：
- **moonlight-stream/moonlight-android**（<https://github.com/moonlight-stream/moonlight-android>，**GPL-3.0**）
- **ClassicOldSong/moonlight-android / Artemis**（<https://github.com/ClassicOldSong/moonlight-android>，**GPL-3.0**）
- **qiin2333/moonlight-vplus**（<https://github.com/qiin2333/moonlight-vplus>，**GPL-3.0**）

### 4. 硬件体感与网络协议生态兼容参考
- **Cemuhook DSU（`UDP :26760`）与原生手柄 HID 描述符**（`client/src/gyro_bridge.py`）：兼容标准 Cemuhook DSU UDP 协议（可与 **DS4Windows**、**BetterJoy**、**Handheld Companion**、**飞智空间站**、**reWASD** 等工具联动），并以共享 HID 模式直接读取 **Sony DualShock 4**、**DualSense / DualSense Edge** 与 **Nintendo Switch Pro / Joy-Con** 传感器输入。
- **标准 IETF 与内网穿透协议**（`client/src/net_traversal.py`、`client/src/direct/`）：纯 Python 标准库实现 **RFC 8445**（ICE / STUN `XOR-MAPPED-ADDRESS` + `MESSAGE-INTEGRITY` + `FINGERPRINT`）、**RFC 6887**（`PCP`）、**RFC 6886**（`NAT-PMP`）、**UPnP IGD**（`SSDP + SOAP`）、**mDNS**（`RFC 6762`）与公共 STUN 探测（`stun.cloudflare.com:3478`）。
- **W3C 浏览器原生标准接口**（`client/assets/web_overlay/`）：基于 **WebRTC `getStats()`**、**WebHID**、**Gamepad API**、**Pointer Lock** 与 **`DeviceMotionEvent`**。

> 注：本仓库及安装包中不含任何 [fatedier/frp](https://github.com/fatedier/frp) 的代码或二进制文件。

---

## 四、仓库文件级归属总表

| 仓库路径 | 角色 | 来源 / 上游 | 协议 |
| --- | --- | --- | --- |
| `client/packages/Sunshine-Windows-AMD64-portable.zip` | 核心被控端引擎（原样集成，`.gitignore` 忽略） | [AlkaidLab/foundation-sunshine](https://github.com/AlkaidLab/foundation-sunshine) | **GPL-3.0**（及包内附带子组件协议） |
| `client/packages/moonlight-web-v3.0.2-windows.zip` | 核心网页串流服务与前端（原样集成，`.gitignore` 忽略） | [MrCreativ3001/moonlight-web-stream](https://github.com/MrCreativ3001/moonlight-web-stream) | **GPL-3.0-or-later** |
| `.runtime/easytier/*`、`android/app/src/main/jniLibs/arm64-v8a/libeasytier_ffi.so` | Direct 直连模式信令与发现引擎 | [EasyTier/EasyTier](https://github.com/EasyTier/EasyTier) | **Apache-2.0**（`wintun.dll` 为 **GPL-2.0**） |
| `client/assets/app.ico` | 借用图标 | [LizardByte/Sunshine](https://github.com/LizardByte/Sunshine) (`sunshine.ico`) | **GPL-3.0** |
| `server/Dockerfile` 中的 `coturn` | STUN/TURN 中继（内置于单容器） | [coturn/coturn](https://github.com/coturn/coturn)（Debian `coturn` 包） | **BSD-3-Clause** |
| `server/hub/cn_cidrs.bin` | 公开 IPv4 离线表 | [APNIC](https://ftp.apnic.net/apnic/stats/apnic/delegated-apnic-latest) | 公开 RIR 数据 |
| `client/assets/web_overlay/*.js`、`manifest.json` | 9 个模块化 Web Overlay 插件（`schema=2`） | LumiNoxe 浏览器增强脚本（触控参考 Moonlight Android / Artemis / moonlight-vplus，对接 `moonlight-web` 与 `foundation-sunshine`） | **GPL-3.0-or-later** |
| `server/Dockerfile`、`server/entrypoint.py`、`server/hub/*.py`、`install-server.sh` | 服务端转发与单容器部署封装脚本 | 封装层胶水代码（依赖 `aiohttp`、`python:3.12-slim`） | **GPL-3.0-or-later** |
| `client/run.py`、`setup_wizard.py`、`build_installer.py`、`client/src/**/*.py` | Windows 双模式客户端、Direct 加密通道、NAT 穿透、OTA 与打包器 | 封装层源码（依赖 `requests`、`aiohttp`、`cryptography`、`dnslib`、`segno`、`pystray`、`Pillow`、`PyInstaller`） | **GPL-3.0-or-later** |
| `android/app/src/main/**` | Android 伴侣客户端（`full` 与 `lite` 双风味） | LumiNoxe Kotlin / Chaquopy 代码（集成 `Chaquopy`、`ZXing`、`AndroidX Core`、`EasyTier`） | **GPL-3.0-or-later** |

---

## 五、运行时、基础镜像与 Python 第三方依赖

### 1. 运行时与基础镜像
| 组件 | 协议 | 使用位置 | 上游 |
| --- | --- | --- | --- |
| Python (CPython 3.9+ / `python:3.12-slim` / Chaquopy `3.11`) | **PSF License Version 2**（Debian 基础包遵循各自开源协议） | 服务端容器、Windows 客户端与 Android 内嵌 Python | <https://www.python.org/> |
| OpenResty / Nginx（仅配置示例，未内置） | **BSD-2-Clause** | `server/nginx-existing-example.conf` | <https://nginx.org/> |

### 2. 直接 Python 依赖（`client/requirements.txt`、`server/hub/requirements.txt`、`android/app/build.gradle.kts`）
| 包名 | 协议 | 使用位置 | 上游 |
| --- | --- | --- | --- |
| `aiohttp` | **Apache-2.0** | `server/hub/app.py`、`client/src/tunnel.py` | <https://github.com/aio-libs/aiohttp> |
| `requests` | **Apache-2.0** | `client/src/hub_api.py`、`client/src/installer.py` | <https://github.com/psf/requests> |
| `cryptography` | **Apache-2.0 OR BSD-3-Clause** | `client/src/direct/`（`Ed25519`、`X25519`、`ChaCha20-Poly1305`）、插件包验签与 Android Chaquopy | <https://github.com/pyca/cryptography> |
| `dnslib` | **BSD-2-Clause** | `client/src/direct/bootstrap.py` 与 Android 私有 mDNS 发现（`224.0.0.251:47823`） | <https://github.com/paulc/dnslib> |
| `segno` | **BSD-3-Clause** | `LumiNoxeClient` 可选打包的纯 Python 二维码辅助依赖 | <https://github.com/heuer/segno> |
| `pystray` | **LGPL-3.0-or-later** | `client/src/ui.py`（Windows 托盘图标） | <https://github.com/moses-palmer/pystray> |
| `Pillow` | **MIT-CMU (HPND)** | `client/src/ui.py`、`client/src/direct/desktop.py`、`qrgen.py` | <https://github.com/python-pillow/Pillow> |
| `PyInstaller` | **GPL-2.0-or-later with Bootloader Exception** | `client/build_installer.py` | <https://github.com/pyinstaller/pyinstaller> |

### 3. 随客户端打包的主要传递依赖
| 包名 | 协议 | 来源依赖 |
| --- | --- | --- |
| `multidict`、`yarl`、`frozenlist`、`aiosignal`、`async-timeout`、`propcache` | **Apache-2.0** | `aiohttp` |
| `attrs` | **MIT** | `aiohttp` |
| `cffi`、`pycparser` | **MIT** / **BSD-3-Clause** | `cryptography` |
| `urllib3` | **MIT** | `requests` |
| `certifi` | **MPL-2.0** | `requests` |
| `charset-normalizer` | **MIT** | `requests` / `aiohttp` |
| `idna` | **BSD-3-Clause** | `requests` / `aiohttp` |

---

## 六、Android 伴侣端依赖与构建工具（`android/`）

| 依赖 / 插件 | 版本 | 协议 | 用途 | 上游地址 |
| --- | --- | --- | --- | --- |
| `com.chaquo.python`（**Chaquopy**） | `16.1.0` | **MIT** | APK 内嵌 Python 3.11 桥接（内置 `cryptography==42.0.8`、`dnslib==0.9.26`） | <https://github.com/chaquo/chaquopy> |
| `com.journeyapps:zxing-android-embedded`（**ZXing Android Embedded**） | `4.3.0` | **Apache-2.0** | Direct 主机二维码扫描绑定 | <https://github.com/journeyapps/zxing-android-embedded> |
| `com.google.zxing:core`（**ZXing**） | 传递依赖 | **Apache-2.0** | 二维码解码核心库 | <https://github.com/zxing/zxing> |
| `androidx.core:core`（**AndroidX Core**） | `1.13.1` | **Apache-2.0** | 全面屏系统栏适配与兼容接口 | <https://developer.android.com/jetpack/androidx/releases/core> |
| EasyTier Android FFI（`libeasytier_ffi.so`） | `arm64-v8a` | **Apache-2.0** | 移动端 P2P 发现引擎（随附 `android/app/src/directLicenses/EasyTier-LICENSE.txt`） | <https://github.com/EasyTier/EasyTier> |
| `org.jetbrains.kotlin.android`（**Kotlin**） | `2.0.21` | **Apache-2.0** | Android 应用开发语言工具链 | <https://github.com/JetBrains/kotlin> |
| `com.android.application`（AGP）与 Gradle | `8.7.3` / `8.10.2` | **Apache-2.0** | Android APK 构建系统 | <https://developer.android.com/studio/releases/gradle-plugin> |

---

## 七、分发与 CI 合规提示

1. `client/build_installer.py` 会自动将 `LICENSE`、`LICENSE_cn.md`、`NOTICE`、`NOTICE_cn.md`、`THIRD_PARTY_LICENSES.md`、`THIRD_PARTY_LICENSES_cn.md` 一并打包至安装根目录，并原样保留 `.runtime/sunshine/LICENSE`、`NOTICE`、`licenses/` 与 `tools/` 下的声明文件。
2. Android APK 构建时会将 `android/app/src/directLicenses/EasyTier-LICENSE.txt` 一并写入 APK 资产目录。
3. GitHub Actions（[`.github/workflows/build-and-release.yml`](./.github/workflows/build-and-release.yml)）在构建期间通过 `.github/scripts/fetch_upstream_win_pkgs.py` 动态拉取上游便携压缩包，不在 Git 历史中长期存放大体积第三方二进制包。
4. 对外分发 `LumiNoxe-Setup.exe`、Android APK 或服务端镜像时，需遵循 `GPL-3.0-or-later` 对应源码提供义务并完整保留所有上游声明。
5. 不得使用 “Foundation Sunshine” 名称或 Logo 进行宣传；对外独立品牌发布时建议替换借用自 Sunshine 的 `client/assets/app.ico`。
