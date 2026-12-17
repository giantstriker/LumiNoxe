> **[English](https://github.com/giantstriker/LumiNoxe/blob/main/docs/DOCKERHUB_README.md) | 简体中文** · **GitHub**: [giantstriker/LumiNoxe](https://github.com/giantstriker/LumiNoxe)

# LumiNoxe 服务端 (`giantsriker/luminoxe`)

**[LumiNoxe](https://github.com/giantstriker/LumiNoxe)** 的单容器自建云端网关（内置 `luminoxe-hub` + `coturn`）——基于 [Foundation Sunshine](https://github.com/AlkaidLab/foundation-sunshine)、[Moonlight Web Stream](https://github.com/MrCreativ3001/moonlight-web-stream) 与 [coturn](https://github.com/coturn/coturn)。

- **支持架构**：`linux/amd64`、`linux/arm64`
- **客户端与安装包**：[GitHub Releases](https://github.com/giantstriker/LumiNoxe/releases)（Windows `LumiNoxe-Setup.exe`、Android `Full` / `Direct` APK）

## 一、一行命令部署（`install-server.sh`）

```bash
# 极简部署（自动探测公网 IPv4 并生成随机 TURN_PASS）
curl -fsSL https://raw.githubusercontent.com/giantstriker/LumiNoxe/main/install-server.sh | sudo bash

# 自定义端口、WebRTC UDP 中继端口段与单账号并发上限
curl -fsSL https://raw.githubusercontent.com/giantstriker/LumiNoxe/main/install-server.sh \
  | sudo bash -s -- --host 1.2.3.4 --hub-port 18000 --turn-port 43478 --relay-range 49160-49200 --max-streams 1
```

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `--host <IP>` | 自动探测 | 云服务器公网 IPv4（`PUBLIC_HOST`） |
| `--hub-port <端口>` | `18000` | 宿主机 Nginx 反代端口 |
| `--hub-bind <IP>` | `127.0.0.1` | Hub 监听地址（保持本机避免明文暴露） |
| `--turn-port <端口>` | `43478` | `coturn` 监听端口（需放行 `TCP + UDP`） |
| `--relay-range <起-止>` | `49160-49200` | WebRTC 中继 UDP 端口段 |
| `--turn-pass <密码>` | 随机 24 位 | 内部 `coturn` 密码（重跑脚本自动保留） |
| `--max-streams <数字>` | `1` | 单账号最大并发串流数（`0` 为不限） |
| `--no-coturn` | 默认开启 | 禁用内置 `coturn`（可配合 `--turn-host`） |
| `--dir <目录>` | `/opt/luminoxe-server` | 服务端部署目录 |
| `--mirror <前缀>` | 无 | 可选 GitHub 加速前缀 |
| `--upgrade` | 关闭 | 升级代码与容器并保留 `.env` 与数据 |

## 二、直接运行官方镜像（`docker run`）

```bash
docker run -d --name luminoxe --restart unless-stopped --network host \
  -v luminoxe-data:/data \
  -e PUBLIC_HOST=1.2.3.4 \
  -e TURN_PASS=ChangeMeStrongPass123 \
  -e HUB_LISTEN_HOST=127.0.0.1 \
  -e HUB_LISTEN_PORT=18000 \
  -e TURN_PORT=43478 \
  -e TURN_MIN_PORT=49160 \
  -e TURN_MAX_PORT=49200 \
  -e MAX_STREAMS_PER_USER=1 \
  giantsriker/luminoxe:latest
```

- **核心变量**：`PUBLIC_HOST`（公网 IPv4）、`TURN_PASS`（随机强密码）；可选 `ENABLE_COTURN=false`。
- **网络与持久化**：需 `--network host` 以直接绑定 UDP 端口段；`-v luminoxe-data:/data` 保存账号、邀请码与设备状态。

## 三、3 步完成接入

1. **放行云防火墙**：`443/tcp`（Nginx HTTPS）、`43478/tcp+udp`、`49160-49200/udp`。
2. **配置宿主机 Nginx**：HTTPS 反代并透传 WebSocket 至 `http://127.0.0.1:18000`（参考 [`server/nginx-existing-example.conf`](https://github.com/giantstriker/LumiNoxe/blob/main/server/nginx-existing-example.conf)）。
3. **初始化接入**：访问 `https://<域名>/setup` 创建管理员账号后，在客户端切换至 **Hub 云网关模式** 一键接入。

遵循 **GPL-3.0-or-later** 协议，完整条款与上游声明见 [GitHub 仓库](https://github.com/giantstriker/LumiNoxe)（`LICENSE`、`NOTICE_cn.md`、`THIRD_PARTY_LICENSES_cn.md`）。
