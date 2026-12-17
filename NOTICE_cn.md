> **[English](./NOTICE) | 简体中文**

# LumiNoxe 版权与上游组件声明（NOTICE）

**LumiNoxe**（双模式部署封装、网页插件与伴侣客户端）
Copyright (C) 2026 LumiNoxe Contributors

LumiNoxe 是围绕 **Foundation Sunshine**、**Moonlight Web Stream（`moonlight-web`）**、**coturn** 与 **EasyTier** 编写的轻量级双模式编排、NAT 穿透与打包整合套件。所有核心画面采集、GPU 编码、串流协议、网页播放、中继转发及虚拟组网能力均由上述上游开源项目提供。

本封装层代码遵循自由软件基金会发布的 GNU 通用公共许可证第 3 版或更高版本（GPL-3.0-or-later），完整条款见 [LICENSE](./LICENSE)（中文参考说明见 [LICENSE_cn.md](./LICENSE_cn.md)）。

---

## 上游开源软件、第三方库、资源与协议归属声明

### 1. Foundation Sunshine（核心被控端引擎，未修改便携版压缩包）
- **上游仓库**：<https://github.com/AlkaidLab/foundation-sunshine>
- **更上游来源**：<https://github.com/SunshineStream/Sunshine>、<https://github.com/LizardByte/Sunshine>
- **协议**：GNU General Public License v3.0（GPL-3.0）
- **位置**：`client/packages/Sunshine-Windows-AMD64-portable.zip`（安装后解压至 `.runtime/sunshine/`）
- **品牌声明**：依据上游 `NOTICE`，“Foundation Sunshine” 名称、Logo 及相关品牌标识不属于 GPL-3.0 授权范围，归 AlkaidLab 所有。LumiNoxe 仅为第三方打包封装，与 AlkaidLab 无隶属或背书关系。
- 原包内 `.runtime/sunshine/LICENSE`、`NOTICE`、`licenses/` 及 `tools/` 声明文件均原样完整保留。

### 2. Moonlight Web Stream（核心网页串流服务，`moonlight-web` v3.0.2）
- **上游仓库**：<https://github.com/MrCreativ3001/moonlight-web-stream>
- **协议**：GNU General Public License v3.0 or later（GPL-3.0-or-later）
- **位置**：`client/packages/moonlight-web-v3.0.2-windows.zip`（安装后解压至 `.runtime/moonlight-web/`）
- **封装方式**：写入 `config.json`，向前端 HTML 注入由 9 个模块化脚本组成的 Web Overlay（`direct_shim.js`、`plugin_core.js`、`qos_defaults.js`、`sunshine_sync.js`、`stats_hud.js`、`cursor_hide.js`、`game_mode.js`、`gyro_motion.js`、`touch_controls.js`），并在构建/启动期对前端脚本执行最小化挂钩，未改动上游编译后的可执行文件。

### 3. coturn（STUN/TURN 中继，随服务端单容器内置安装）
- **上游仓库**：<https://github.com/coturn/coturn>
- **协议**：BSD-3-Clause
- **位置**：`server/Dockerfile`、`server/entrypoint.py`、`server/docker-compose.yml`

### 4. EasyTier 及随附 Windows 驱动（Direct 直连模式信令与发现）
- **上游仓库**：<https://github.com/EasyTier/EasyTier>
- **协议**：Apache-2.0
- **位置**：`.runtime/easytier/`（Windows 运行时，由 `client/src/direct/bootstrap.py` 自动下载并进行 SHA-256 校验）与 Android 端 `android/app/src/main/jniLibs/arm64-v8a/libeasytier_ffi.so`（随 APK 附带 `android/app/src/directLicenses/EasyTier-LICENSE.txt`）
- **Windows EasyTier 包内随附组件**：
  - `wintun.dll`（[Wintun](https://www.wintun.net/)，GPL-2.0 签名 TUN 驱动）
  - `Packet.dll`（Npcap / WinPcap 数据包辅助库）

### 5. 应用图标（`client/assets/app.ico`）
- **来源**：直接复制自 **LizardByte/Sunshine**（<https://github.com/LizardByte/Sunshine>）的 `assets/web/images/sunshine.ico`。
- **协议**：GPL-3.0（上游 Sunshine 项目图标）。
- **提示**：如对外以独立品牌发布，建议替换为其他图标以避免与 Sunshine 商标混淆。

### 6. 中国大陆 IPv4 网段离线表（`server/hub/cn_cidrs.bin`）
- **来源**：整理自 **APNIC** 公开的 RIR 地址分配统计文件 <https://ftp.apnic.net/apnic/stats/apnic/delegated-apnic-latest>。
- **位置**：`server/hub/cn_cidrs.bin`（供 `server/hub/captcha.py` 使用）。

### 7. Python 客户端与服务端第三方依赖库（`requirements.txt`）
- `aiohttp`（<https://github.com/aio-libs/aiohttp>，Apache-2.0）
- `requests`（<https://github.com/psf/requests>，Apache-2.0）
- `cryptography`（<https://github.com/pyca/cryptography>，Apache-2.0 OR BSD-3-Clause）
- `dnslib`（<https://github.com/paulc/dnslib>，BSD-2-Clause）
- `segno`（<https://github.com/heuer/segno>，BSD-3-Clause）
- `pystray`（<https://github.com/moses-palmer/pystray>，LGPL-3.0-or-later）
- `Pillow`（<https://github.com/python-pillow/Pillow>，MIT-CMU / HPND）
- `PyInstaller`（<https://github.com/pyinstaller/pyinstaller>，GPL-2.0-or-later with Bootloader Exception）

### 8. Android 端第三方依赖与构建工具（`android/`）
- **Chaquopy**（<https://github.com/chaquo/chaquopy>，MIT）：APK 内嵌 Python 3.11 运行时
- **ZXing Android Embedded**（<https://github.com/journeyapps/zxing-android-embedded>，Apache-2.0）与 **ZXing Core**（<https://github.com/zxing/zxing>，Apache-2.0）：Direct 模式扫码配对
- **AndroidX Core**（<https://developer.android.com/jetpack/androidx/releases/core>，Apache-2.0）
- **Kotlin** 与 **Android Gradle Plugin**（<https://github.com/JetBrains/kotlin>，Apache-2.0）

### 9. 移动端触控参考与硬件/协议兼容说明
- `client/assets/web_overlay/touch_controls.js` 的移动端虚拟按键与布局交互参考自：
  - `moonlight-stream/moonlight-android`（GPL-3.0）
  - `ClassicOldSong/moonlight-android` / Artemis（GPL-3.0）
  - `qiin2333/moonlight-vplus`（GPL-3.0）
- `client/src/gyro_bridge.py` 兼容 Sony DualShock 4 / DualSense 与 Nintendo Switch Pro / Joy-Con 原生共享 HID IMU 描述符，以及标准 **Cemuhook DSU**（`UDP 26760`）协议（兼容 DS4Windows、BetterJoy、Handheld Companion、reWASD 等工具）。

完整详细清单与子组件授权见 **[THIRD_PARTY_LICENSES_cn.md](./THIRD_PARTY_LICENSES_cn.md)**（英文版：[THIRD_PARTY_LICENSES.md](./THIRD_PARTY_LICENSES.md)）。
