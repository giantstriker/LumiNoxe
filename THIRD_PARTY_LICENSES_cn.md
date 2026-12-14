> **[English](./THIRD_PARTY_LICENSES.md) | 简体中文**

# 开源协议与上游组件归属声明（Third-Party Licenses & Attributions）

LumiNoxe 仅是围绕 **Foundation Sunshine**、**Moonlight Web Stream（`moonlight-web`）** 与 **coturn** 编写的轻量级打包与部署封装层。所有核心画面采集、编码、串流协议、网页播放与中继能力均由上述上游开源项目实现。

本文档列出本仓库中包含或引用的每一项上游二进制包、借用资源、公开数据、交互参考及第三方依赖，标明精确来源与协议。

---

## 一、协议范围说明

- **封装层协议**：**GNU General Public License v3.0 or later（GPL-3.0-or-later）**
- **协议正文**：见根目录 [LICENSE](./LICENSE)（中文参考说明：[LICENSE_cn.md](./LICENSE_cn.md)）
- **原因**：本封装层内置并集成了 **Foundation Sunshine（GPL-3.0）** 与 **moonlight-web-stream（GPL-3.0-or-later）**，同时客户端托盘依赖 **pystray（LGPL-3.0-or-later）**，因此外围封装脚本采用 `GPL-3.0-or-later` 以完全满足所有上游协议要求。

---

## 二、核心上游开源软件（内置 / 引用）

### 1. Foundation Sunshine（核心被控端引擎）
- **上游仓库**：<https://github.com/AlkaidLab/foundation-sunshine>
- **更上游来源**：<https://github.com/SunshineStream/Sunshine> / <https://github.com/LizardByte/Sunshine>
- **内置版本**：`v2026.1202.61647.杂鱼`（Windows AMD64 Portable）
- **协议**：**GNU General Public License v3.0（GPL-3.0）**
- **位置**：`client/packages/Sunshine-Windows-AMD64-portable.zip`（安装时解压至 `.runtime/sunshine/`）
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
- **位置**：`client/packages/moonlight-web-v3.0.2-windows.zip`（安装时解压至 `.runtime/moonlight-web/`）
- **封装方式**：仅生成 `config.json` 并向 `stream.html` 注入 `stats_hud.js` 与 `touch_controls.js`，未修改上游二进制文件。

### 3. coturn（STUN/TURN 中继服务）
- **上游仓库**：<https://github.com/coturn/coturn>
- **集成方式**：在服务端单容器镜像内通过 Debian `apt` 安装 `coturn`
- **协议**：**BSD-3-Clause**
- **位置**：`server/Dockerfile`、`server/entrypoint.py`、`server/docker-compose.yml`

---

## 三、借用的资源、公开数据与交互参考

### 1. 应用图标（`client/assets/app.ico`）
- **来源**：直接复制自 **LizardByte/Sunshine**（<https://github.com/LizardByte/Sunshine>）的 `assets/web/images/sunshine.ico`。
- **协议**：**GPL-3.0**（上游 Sunshine 项目图标）。
- **提示**：如对外以独立品牌发布，建议替换为其他图标以避免与 Sunshine 商标混淆。

### 2. 中国大陆 IPv4 网段离线表（`server/hub/cn_cidrs.bin`）
- **来源**：整理自 **APNIC** 公开的 RIR 地址分配统计文件 <https://ftp.apnic.net/apnic/stats/apnic/delegated-apnic-latest>（筛选 `apnic|CN|ipv4` 记录并压缩）。
- **用途**：供 `server/hub/captcha.py` 离线区分验证码语言区域。

### 3. 移动端虚拟按键交互参考
网页适配脚本 `client/assets/web_overlay/touch_controls.js` 的移动端悬浮按键布局与交互形式参考自安卓 Moonlight 生态（使用浏览器端 JavaScript 编写，未拷贝上游 Java/Kotlin 源码）：
- **moonlight-stream/moonlight-android**（<https://github.com/moonlight-stream/moonlight-android>，**GPL-3.0**）
- **ClassicOldSong/moonlight-android / Artemis**（<https://github.com/ClassicOldSong/moonlight-android>，**GPL-3.0**）
- **qiin2333/moonlight-vplus**（<https://github.com/qiin2333/moonlight-vplus>，**GPL-3.0**）

> 注：本仓库及安装包中不含任何 [fatedier/frp](https://github.com/fatedier/frp) 的代码或二进制文件。

---

## 四、仓库文件级归属总表

| 仓库路径 | 角色 | 来源 / 上游 | 协议 |
| --- | --- | --- | --- |
| `client/packages/Sunshine-Windows-AMD64-portable.zip` | 核心被控端引擎（原样内置） | [AlkaidLab/foundation-sunshine](https://github.com/AlkaidLab/foundation-sunshine) | **GPL-3.0**（及包内附带子组件协议） |
| `client/packages/moonlight-web-v3.0.2-windows.zip` | 核心网页串流服务与前端（原样内置） | [MrCreativ3001/moonlight-web-stream](https://github.com/MrCreativ3001/moonlight-web-stream) | **GPL-3.0-or-later** |
| `client/assets/app.ico` | 借用图标 | [LizardByte/Sunshine](https://github.com/LizardByte/Sunshine) (`sunshine.ico`) | **GPL-3.0** |
| `server/Dockerfile` 中的 `coturn` | STUN/TURN 中继（内置于单容器） | [coturn/coturn](https://github.com/coturn/coturn)（Debian `coturn` 包） | **BSD-3-Clause** |
| `server/hub/cn_cidrs.bin` | 公开 IPv4 离线表 | [APNIC](https://ftp.apnic.net/apnic/stats/apnic/delegated-apnic-latest) | 公开 RIR 数据 |
| `client/assets/web_overlay/touch_controls.js`<br>`server/hub/touch_controls.js` | 网页端交互适配脚本（虚拟按键、104 键键盘、手柄模式切换、断线重连） | 交互参考自 Moonlight Android / Artemis / moonlight-vplus，对接 `moonlight-web` 与 `foundation-sunshine` | **GPL-3.0-or-later** |
| `client/assets/web_overlay/stats_hud.js`<br>`server/hub/stats_hud.js` | 网页端性能显示适配脚本 | 基于标准 W3C WebRTC `getStats()` 挂载于 `moonlight-web` | **GPL-3.0-or-later** |
| `server/Dockerfile`、`server/entrypoint.py`、`server/hub/*.py`、`server/init.sh`、`server/*.example*` | 服务端转发与单容器部署封装脚本 | 封装层胶水代码（依赖 `aiohttp`、`python:3.12-slim`） | **GPL-3.0-or-later** |
| `client/run.py`、`setup_wizard.py`、`build_installer.py`、`build.bat`、`*.spec`、`client/src/*.py` | Windows 安装与启动封装脚本 | 封装层胶水代码（依赖 `requests`、`aiohttp`、`pystray`、`Pillow`、`PyInstaller`） | **GPL-3.0-or-later** |

---

## 五、运行时、基础镜像与 Python 第三方依赖

### 1. 运行时与基础镜像
| 组件 | 协议 | 使用位置 | 上游 |
| --- | --- | --- | --- |
| Python (CPython 3.9+ / `python:3.12-slim`) | **PSF License Version 2**（Debian 基础包遵循各自开源协议） | 服务端容器与客户端运行时 | <https://www.python.org/> |
| OpenResty / Nginx（仅配置示例，未内置） | **BSD-2-Clause** | `server/nginx-existing-example.conf` | <https://nginx.org/> |

### 2. 直接 Python 依赖（`requirements.txt`）
| 包名 | 协议 | 使用位置 | 上游 |
| --- | --- | --- | --- |
| `aiohttp` | **Apache-2.0** | `server/hub/app.py`、`client/src/tunnel.py` | <https://github.com/aio-libs/aiohttp> |
| `requests` | **Apache-2.0** | `client/src/hub_api.py`、`client/src/installer.py` | <https://github.com/psf/requests> |
| `pystray` | **LGPL-3.0-or-later** | `client/src/ui.py` | <https://github.com/moses-palmer/pystray> |
| `Pillow` | **MIT-CMU (HPND)** | `client/src/ui.py` | <https://github.com/python-pillow/Pillow> |
| `PyInstaller` | **GPL-2.0-or-later with Bootloader Exception** | `client/build_installer.py` | <https://github.com/pyinstaller/pyinstaller> |

### 3. 随客户端打包的主要传递依赖
| 包名 | 协议 | 来源依赖 |
| --- | --- | --- |
| `multidict`, `yarl`, `frozenlist`, `aiosignal`, `async-timeout` | **Apache-2.0** | `aiohttp` |
| `attrs` | **MIT** | `aiohttp` |
| `urllib3` | **MIT** | `requests` |
| `certifi` | **MPL-2.0** | `requests` |
| `charset-normalizer` | **MIT** | `requests` / `aiohttp` |
| `idna` | **BSD-3-Clause** | `requests` / `aiohttp` |
| `cryptography`（若构建环境安装） | **Apache-2.0 OR BSD-3-Clause** | TLS/SSL 工具链 |

---

## 六、分发合规提示

1. `client/build_installer.py` 会自动将 `LICENSE`、`LICENSE_cn.md`、`NOTICE`、`NOTICE_cn.md`、`THIRD_PARTY_LICENSES.md`、`THIRD_PARTY_LICENSES_cn.md` 一并打包至安装根目录，并原样保留 `.runtime/sunshine/LICENSE`、`NOTICE`、`licenses/` 与 `tools/` 下的声明文件。
2. 对外分发 `LumiNoxe-Setup.exe` 或服务端镜像时，需遵循 GPL-3.0 对应源码提供义务并完整保留所有上游声明。
3. 不得使用 “Foundation Sunshine” 名称或 Logo 进行宣传；对外独立品牌发布时建议替换借用自 Sunshine 的 `client/assets/app.ico`。
