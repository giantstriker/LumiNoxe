> **[English](./README.md) | 简体中文** · **Docker Hub 官方镜像：[`giantsriker/luminoxe`](https://hub.docker.com/r/giantsriker/luminoxe)**

# LumiNoxe

围绕 **[Foundation Sunshine](https://github.com/AlkaidLab/foundation-sunshine)**、**[Moonlight Web Stream (`moonlight-web`)](https://github.com/MrCreativ3001/moonlight-web-stream)** 与 **[coturn](https://github.com/coturn/coturn)** 编写的轻量级自建远程串流部署封装与整合脚本。

> **上游声明**：所有核心串流能力——包括画面采集、GPU 硬件编码、虚拟显示/键鼠/手柄驱动、Moonlight 协议、浏览器 WebRTC/WSS 播放以及 STUN/TURN 中继——均完全由上述上游开源项目提供。LumiNoxe 仅作为外围胶水层，负责多用户反代转发、Windows 端自动化配置打包以及少量网页端交互适配。

## 仓库目录结构

```text
LumiNoxe/
├── .github/                  GitHub Issue 与 PR 模板
├── server/                   单容器 Docker 服务端（luminoxe-hub + coturn）
├── client/                   Windows 被控端安装与启动封装（内置 Sunshine + moonlight-web）
├── docs/                     详细使用说明（GUIDE_cn.md）与 GitHub Release 发布说明
├── CHANGELOG_cn.md           更新日志（中文 / English）
├── SECURITY_cn.md            安全策略（中文 / English）
├── LICENSE_cn.md             GPL-3.0-or-later 开源协议（中文参考 / 原版 LICENSE）
├── NOTICE_cn.md              上游声明（中文 / English）
└── THIRD_PARTY_LICENSES_cn.md 第三方依赖与借用清单（中文 / English）
```

*(构建出的安装包与服务端发布压缩包统一归档在 `release/` 目录中，已列入 `.gitignore`，请通过 GitHub Releases 分发。详细部署步骤见 [docs/GUIDE_cn.md](./docs/GUIDE_cn.md)。)*

## 封装层提供的功能

1. **单容器服务端网关（`server/`）**：
   - 仅运行 1 个容器（`luminoxe`，单容器内置 `127.0.0.1:18000` 转发网关与 `coturn` 中继，日志带 `[hub]` / `[coturn]` 前缀）。
   - 提供多用户门户隔离、首次启动 `/setup` 创建管理员、`/admin` 一次性邀请码管理、异步线程 `scrypt` + `SHA-256` 哈希存储与 `.bak` 损坏保护、本地离线 SVG 验证码。
   - 基于 WebSocket 的多路复用反向代理隧道（`/lp-tunnel`），配合宿主机单个 HTTPS 反代（参考 `server/nginx-existing-example.conf`）无需额外 `frps`/`frpc`；内置有界视频队列、关键帧安全清积压、修补后 JS 内存 `ETag / 304` 缓存以及单账号并发串流顶号限制（`MAX_STREAMS_PER_USER=1`）。

2. **Windows 被控端安装与网页增强（`client/`）**：
   - 仅使用 Python 标准库与 PyInstaller 将便携版 Foundation Sunshine 和 `moonlight-web`（`v3.0.2`）打包为单个安装程序（`LumiNoxe-Setup.exe`）。
   - 自动完成本地配置写入、Sunshine 与 `moonlight-web` 配对、Windows 防火墙 `web-server.exe` 入站放行、可选 `SYSTEM` 级开机服务（支持重启锁屏与 UAC 远控）、以及局域网 IP 上报与同网段自动本地串流切换。
   - 注入轻量化网页脚本（`qos_defaults.js`、`stats_hud.js`、`touch_controls.js`），提供安全模式（WSS 443）/ 帧数模式（WebRTC）一键切换、精简实时性能浮窗、智能挂机/切后台省流、104 键虚拟键盘、Xbox/PS4/NS 手柄切换、默认直接触控、自动跟随系统语言、移动端默认全屏以及四语言（简/繁/EN/日）界面。

## 快速开始

### 1. 一行命令快速部署服务端（`install-server.sh`）
```bash
# 极简部署（自动探测公网 IPv4 并生成随机 TURN 密码）
curl -fsSL https://raw.githubusercontent.com/giantstriker/LumiNoxe/main/install-server.sh | sudo bash

# 自定义端口、WebRTC 中继端口段与单账号并发数
curl -fsSL https://raw.githubusercontent.com/giantstriker/LumiNoxe/main/install-server.sh \
  | sudo bash -s -- \
    --host 1.2.3.4 \
    --hub-port 18000 \
    --turn-port 43478 \
    --relay-range 49160-49200 \
    --max-streams 1
```

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `--host <IP>` | 自动探测公网 IPv4 | 云服务器公网 IP（`PUBLIC_HOST`） |
| `--hub-port <端口>` | `18000` | 宿主机 Nginx 反代端口 |
| `--hub-bind <IP>` | `127.0.0.1` | Hub 监听地址（保持本机供 Nginx 反代） |
| `--turn-port <端口>` | `43478` | `coturn` 监听端口（需放行 `TCP + UDP`） |
| `--relay-range <起-止>` | `49160-49200` | WebRTC 中继 UDP 端口段（如 `50000-50060`） |
| `--turn-pass <密码>` | 自动随机 24 位 | `coturn` 密码（重复运行自动保留原有密码） |
| `--max-streams <数字>` | `1` | 单账号最大并发串流数（`0` 表示不限制） |
| `--no-coturn` | 默认开启 | 禁用内置 `coturn`（可配合 `--turn-host` 用外部中继） |
| `--dir <目录>` | `/opt/luminoxe-server` | 服务端部署目录 |
| `--mirror <前缀>` | 无 | 可选 GitHub 下载加速前缀（如 `https://gh-proxy.com/`） |
| `--upgrade` | 关闭 | 仅升级代码与容器，保留现有 `.env` 配置 |

也可以直接从 **[Docker Hub (`giantsriker/luminoxe`)](https://hub.docker.com/r/giantsriker/luminoxe)** 拉取预构建的双架构（`amd64` + `arm64`）官方镜像：
```bash
docker pull giantsriker/luminoxe:latest
```

也可手动部署 `server/`：
```bash
cd server
cp .env.example .env
# 编辑 .env 中的 PUBLIC_HOST 与 TURN_PASS
docker compose up -d --build
```
在宿主机 Nginx 中配置 `server/nginx-existing-example.conf` 并重载后，用浏览器访问 `https://你的域名/setup` 创建管理员账号。

### 2. 构建 Windows 客户端安装包（`client/`）
将上游 `Sunshine-Windows-AMD64-portable.zip` 与 `moonlight-web-v3.0.2-windows.zip` 放入 `client/packages/`，然后运行：
```bat
cd client
build.bat
```
构建产物：`client/dist/LumiNoxe-Setup.exe`（支持静默参数 `LumiNoxe-Setup.exe --silent --dir "<目录>"` 与 `LumiNoxeClient.exe --uninstall --silent`）。

### 3. 运行自动化测试
```bash
python server/hub/test_hub.py
python client/run.py --self-test
```

## 开源协议与上游致谢

本项目遵循 **[GNU General Public License v3.0 or later (GPL-3.0-or-later)](./LICENSE)**（[中文参考说明](./LICENSE_cn.md)）。

所有上游组件、借用资源、交互参考与第三方依赖的完整归属清单见 **[THIRD_PARTY_LICENSES_cn.md](./THIRD_PARTY_LICENSES_cn.md)**（[English](./THIRD_PARTY_LICENSES.md)）与 **[NOTICE_cn.md](./NOTICE_cn.md)**（[English](./NOTICE)）：

- **[AlkaidLab/foundation-sunshine](https://github.com/AlkaidLab/foundation-sunshine)**（GPL-3.0，源自 [SunshineStream/Sunshine](https://github.com/SunshineStream/Sunshine) / [LizardByte/Sunshine](https://github.com/LizardByte/Sunshine)）：核心串流主机引擎与配套驱动。
- **[MrCreativ3001/moonlight-web-stream](https://github.com/MrCreativ3001/moonlight-web-stream)**（GPL-3.0-or-later）：核心网页串流服务与前端（`v3.0.2`）。
- **[coturn/coturn](https://github.com/coturn/coturn)**（BSD-3-Clause）：WebRTC STUN/TURN 中继服务。
- **[LizardByte/Sunshine](https://github.com/LizardByte/Sunshine)**（GPL-3.0）：客户端图标 `client/assets/app.ico` 直接沿用自上游 `sunshine.ico`。
- **[APNIC](https://ftp.apnic.net/apnic/stats/apnic/delegated-apnic-latest)**：公开 IPv4 分配统计数据，用于生成 `server/hub/cn_cidrs.bin`。
- **[moonlight-android](https://github.com/moonlight-stream/moonlight-android)** / **[Artemis](https://github.com/ClassicOldSong/moonlight-android)** / **[moonlight-vplus](https://github.com/qiin2333/moonlight-vplus)**（GPL-3.0）：网页端悬浮按键的移动端交互参考来源。
