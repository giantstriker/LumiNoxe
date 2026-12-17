> **[English](./NOTICE) | 简体中文**

# LumiNoxe 版权与上游组件声明（NOTICE）

**LumiNoxe**（部署封装与整合脚本）
Copyright (C) 2026 LumiNoxe Contributors

LumiNoxe 仅是围绕 **Foundation Sunshine**、**Moonlight Web Stream（`moonlight-web`）** 与 **coturn** 编写的轻量级打包部署与整合封装层。所有核心画面采集、编码、串流协议、网页播放与中继能力均由上述上游开源项目提供。

本封装层代码遵循自由软件基金会发布的 GNU 通用公共许可证第 3 版或更高版本（GPL-3.0-or-later），完整条款见 [LICENSE](./LICENSE)（中文参考说明见 [LICENSE_cn.md](./LICENSE_cn.md)）。

---

## 上游开源软件、资源与归属声明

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
- **封装方式**：仅写入 `config.json` 并向 `stream.html` 注入 `stats_hud.js` 与 `touch_controls.js`，未改动上游编译产物。

### 3. coturn（STUN/TURN 中继，随服务端单容器内置安装）
- **上游仓库**：<https://github.com/coturn/coturn>
- **协议**：BSD-3-Clause
- **位置**：`server/Dockerfile`、`server/entrypoint.py`、`server/docker-compose.yml`

### 4. 应用图标（`client/assets/app.ico`）
- **来源**：直接复制自 **LizardByte/Sunshine**（<https://github.com/LizardByte/Sunshine>）的 `assets/web/images/sunshine.ico`。
- **协议**：GPL-3.0（上游 Sunshine 项目图标）。
- **提示**：如对外以独立品牌发布，建议替换为其他图标以避免与 Sunshine 商标混淆。

### 5. 中国大陆 IPv4 网段离线表（`server/hub/cn_cidrs.bin`）
- **来源**：整理自 **APNIC** 公开的 RIR 地址分配统计文件 <https://ftp.apnic.net/apnic/stats/apnic/delegated-apnic-latest>。
- **位置**：`server/hub/cn_cidrs.bin`（供 `server/hub/captcha.py` 使用）。

### 6. 网页端虚拟按键交互参考
- `client/assets/web_overlay/touch_controls.js` 的移动端虚拟按键与布局交互参考自：
  - `moonlight-stream/moonlight-android`（GPL-3.0）
  - `ClassicOldSong/moonlight-android` / Artemis（GPL-3.0）
  - `qiin2333/moonlight-vplus`（GPL-3.0）

### 7. EasyTier（Direct 纯直连模式 P2P 发现与信令）
- **上游仓库**：<https://github.com/EasyTier/EasyTier>
- **协议**：Apache-2.0
- **位置**：`.runtime/easytier/`（Windows 运行时）与 `android/app/src/directLicenses/EasyTier-LICENSE.txt`

完整清单见 **[THIRD_PARTY_LICENSES_cn.md](./THIRD_PARTY_LICENSES_cn.md)**（英文版：[THIRD_PARTY_LICENSES.md](./THIRD_PARTY_LICENSES.md)）。
