> **[English](https://github.com/giantstriker/LumiNoxe/blob/main/docs/DOCKERHUB_README.md) | 简体中文** · **GitHub**: [giantstriker/LumiNoxe](https://github.com/giantstriker/LumiNoxe)

# LumiNoxe 服务端 (`giantsriker/luminoxe`)

**[LumiNoxe](https://github.com/giantstriker/LumiNoxe)** 的单容器自建串流网关（内置 `luminoxe-hub` + `coturn`）——围绕 [Foundation Sunshine](https://github.com/AlkaidLab/foundation-sunshine)、[Moonlight Web Stream](https://github.com/MrCreativ3001/moonlight-web-stream) 与 [coturn](https://github.com/coturn/coturn) 编写的轻量级部署封装。

- **支持架构**：`linux/amd64`、`linux/arm64`
- **源码与 Windows 安装包**：https://github.com/giantstriker/LumiNoxe

---

## 一、推荐：一行命令快速部署（`install-server.sh`）

直接复制运行，默认自动探测服务器公网 IP、生成随机 `TURN_PASS`、拉起单容器并做健康检查：

```bash
# 极简部署（全自动默认端口）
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

### 一键脚本参数说明

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `--host <IP>` | 自动探测公网 IPv4 | 云服务器公网 IP（`PUBLIC_HOST`），用于 `coturn` 外网宣告 |
| `--hub-port <端口>` | `18000` | 宿主机本机反代端口（配合 Nginx `proxy_pass`） |
| `--hub-bind <IP>` | `127.0.0.1` | Hub 监听地址（保持本机避免明文暴露公网） |
| `--turn-port <端口>` | `43478` | `coturn` 监听端口（需在防火墙放行 `TCP + UDP`） |
| `--relay-range <起-止>` | `49160-49200` | WebRTC 中继 UDP 端口段（如 `50000-50060`，需放行 `UDP`） |
| `--turn-pass <密码>` | 自动随机 24 位 | `coturn` 内部密码（由服务端自动下发给客户端，无需手填） |
| `--max-streams <数字>` | `1` | 单账号最大并发串流数（新串流顶掉旧串流；`0` 表示不限） |
| `--no-coturn` | 默认开启 | 禁用内置 `coturn`（可配合 `--turn-host` 使用外部中继） |
| `--dir <目录>` | `/opt/luminoxe-server` | 服务端部署目录 |
| `--mirror <前缀>` | 无 | 可选 GitHub 加速前缀（如 `https://gh-proxy.com/`） |
| `--upgrade` | 关闭 | 仅升级代码与容器，保留原有 `.env` 与用户数据 |

---

## 二、直接拉取官方镜像运行（`docker run`）

如果只需要直接跑容器（无需下载源码编译），执行以下命令即可：

```bash
docker run -d \
  --name luminoxe \
  --restart unless-stopped \
  --network host \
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

### 关键环境变量解释

- `PUBLIC_HOST`（**必填**）：服务器公网 IPv4（不要填内网 IP，也不要带 `http://`）。
- `TURN_PASS`（**必填**）：内部 `coturn` 中继密码，建议设随机强密码。
- `HUB_LISTEN_HOST` / `HUB_LISTEN_PORT`：网关监听地址与端口，默认 `127.0.0.1:18000` 供宿主机 Nginx HTTPS 反代。
- `TURN_PORT` / `TURN_MIN_PORT` / `TURN_MAX_PORT`：`coturn` 监听端口与 UDP 中继端口段（必须与云服务器安全组放行范围一致）。
- `MAX_STREAMS_PER_USER`：同一账号最多允许同时运行的串流数（默认 `1`，新串流自动结束旧串流）。
- `ENABLE_COTURN`：默认 `true`；设为 `false` 可关闭内置 `coturn`。
- 必须使用 `--network host`（`coturn` 需要直接绑定宿主机 UDP 中继端口段），数据卷 `-v luminoxe-data:/data` 持久化账号、邀请码与节点信息。

---

## 三、部署后 3 步完成接入

1. **放行云防火墙端口**：`443/tcp`（Nginx HTTPS）、`43478/tcp+udp`（`TURN_PORT`）、`49160-49200/udp`（`relay-range`）。
2. **配置宿主机 Nginx 反代**：将域名反代到 `http://127.0.0.1:18000` 并开启 WebSocket 透传（完整示例见 [`server/nginx-existing-example.conf`](https://github.com/giantstriker/LumiNoxe/blob/main/server/nginx-existing-example.conf)）。
3. **初始化管理员**：浏览器访问 `https://<你的域名>/setup` 创建管理员账号，下载 [GitHub Releases](https://github.com/giantstriker/LumiNoxe/releases) 里的 Windows 客户端 `LumiNoxe-Setup.exe` 填入域名与个人密钥即可一键接入。

---

## 开源协议

本项目遵循 **GPL-3.0-or-later**，完整源码、客户端安装包与第三方开源归属见 [GitHub 仓库](https://github.com/giantstriker/LumiNoxe)（`LICENSE`、`NOTICE`、`THIRD_PARTY_LICENSES_cn.md`）。
