> **[项目主页](../README_cn.md) | [服务端 Docker Hub 说明](./DOCKERHUB_README_cn.md)**

# LumiNoxe 部署与使用指南

LumiNoxe 支持 **Hub 云网关模式** 与 **Direct 去中心化直连模式**：
- 如仅在家庭/个人多设备之间进行点对点直连，可直接使用客户端与 Android APK 的 **Direct 模式**，无需部署服务端。
- 如需多用户公网 Web 访问、内置 WSS 443 回退隧道与云端中继兜底，请按本文完成 **Hub 服务端**部署。

---

## 一、部署 Hub 服务端容器（仅 Hub 模式需要）

服务端单容器集成 `luminoxe-hub`（默认监听 `127.0.0.1:18000`，仅接受本机反代）与 `coturn` STUN/TURN 中继，不影响宿主机现有 80/443 服务。

### 1. 一键部署（推荐）
在已安装 Docker（`docker compose`）的 Linux 主机上执行：

```bash
curl -fsSL https://raw.githubusercontent.com/giantstriker/LumiNoxe/main/install-server.sh | sudo bash
```

如需自定义公网 IP 或端口，可附加参数，例如：

```bash
curl -fsSL https://raw.githubusercontent.com/giantstriker/LumiNoxe/main/install-server.sh \
  | sudo bash -s -- --host <服务器公网IP> --hub-port 18000 --turn-port 43478 --relay-range 49160-49200
```

### 2. 手动通过 `server/` 目录部署
将仓库中的 `server/` 目录上传至服务端（如 `/opt/luminoxe-server`）：

```bash
cd /opt/luminoxe-server
cp .env.example .env
```

编辑 `.env` 中的核心参数：
- `PUBLIC_HOST`：填写服务器公网 IPv4 地址（纯 IP，不含协议与端口）。
- `TURN_PASS`：设置高强度随机中继密钥（客户端接入后将自动同步）。
- 若仅使用 WSS（TCP）隧道且无需 WebRTC 中继，可设置 `ENABLE_COTURN=false` 以降低端口与内存占用。

启动容器并校验健康状态：

```bash
docker compose up -d --build
curl -fsS http://127.0.0.1:18000/lp-api/health
```

---

## 二、配置 HTTPS 反向代理

根据服务器端口条件选择一种方案：

### 方案 A：标准云服务器（具备公网 IP 及 `80/443` 端口）
1. **域名解析与防火墙**：将域名 `A` 记录解析至服务器公网 IP；在云安全组放行 `TCP 80`（证书签发）、`TCP 443`（HTTPS/WSS 主入口），如需 WebRTC 直连与 TURN 中继则同时放行 `TCP+UDP 43478` 与 `UDP 49160-49200`。
2. **反代与证书配置**：
   - 使用宿主机 Nginx 时，可参考 [server/nginx-existing-example.conf](../server/nginx-existing-example.conf) 配置域名与 Let's Encrypt 证书。
   - 若使用 1Panel / 宝塔等控制面板，创建指向 `http://127.0.0.1:18000` 的 HTTPS 反向代理，并确保在 `location /` 中启用以下关键指令（避免隧道断连或画面缓冲卡顿）：
     ```nginx
     proxy_http_version 1.1;
     proxy_set_header Upgrade $http_upgrade;
     proxy_set_header Connection "upgrade";
     proxy_set_header Host $host;
     proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
     proxy_set_header X-Forwarded-Proto $scheme;
     proxy_buffering off;
     proxy_read_timeout 3600s;
     proxy_send_timeout 3600s;
     ```
3. 完成后入口地址为：`https://<你的域名>`。

### 方案 B：受限网络环境（无 `80/443`、NAT VPS 或家庭宽带公网 IP）
可通过 **Lucky** 结合域名商 DNS API（DNS-01 验证）自动申请正规 TLS 证书并反代至可用高位端口（例如 `20443`）：
1. **域名与端口准备**：准备支持 DNS API 修改 `TXT` 记录的域名（如 Cloudflare / 阿里云 / 腾讯云 DNSPod / DuckDNS），并在服务商防火墙或路由器中放行 1 个可用高位 TCP 端口映射至宿主机端口。
2. **部署并初始化 Lucky**：使用 `host` 网络运行 `gdy666/lucky`（持久化挂载 `/goodluck`），临时放行管理端口 `16601`，登录后第一时间修改默认管理员密码（配置完成后建议关闭 `16601` 对外访问）。
3. **动态域名与 ACME 证书**：
   - 若为动态公网 IP，在 Lucky「动态域名」配置服务商 API 凭证以保持 `A` 记录实时更新；固定 IP 可直接在 DNS 控制台添加 `A` 记录。
   - 在 Lucky「安全管理 -> SSL/TLS 证书」中选择 ACME 与对应 DNS 验证方式，自动签发并续期 Let's Encrypt / ZeroSSL 证书。
4. **HTTPS 反向代理**：在 Lucky「Web 服务」中监听选定的内网高位 TCP 端口并开启 TLS；添加反向代理子规则，前端填你的域名，后端填 `http://127.0.0.1:18000`，保持 WebSocket 透传并开启 `X-Forwarded-For` / `X-Forwarded-Proto`。
5. 完成后入口地址为：`https://<你的域名>:<外网可用端口>`。

---

## 三、初始化管理员与客户端接入

### 1. 初始化 Hub 管理员（仅首次执行）
1. 浏览器访问 `<入口地址>/setup`（确认显示有效 HTTPS 证书锁标志）。
2. 创建管理员账号与高强度密码（8 位以上且包含大小写字母）并提交，页面将一次性显示**个人接入密钥（Agent Key）**，请妥善复制保存。
3. 提交后 `/setup` 会自动关闭；后续用户与一次性邀请码可通过 `<入口地址>/admin` 管理。

### 2. 被控端安装（Windows PC）
1. 运行 `LumiNoxe-Setup.exe` 完成安装（安装包内置便携版 Foundation Sunshine、Moonlight Web 与 EasyTier 组件，无需额外预装依赖）。
2. **使用 Hub 模式**：填写服务端入口地址、个人接入密钥与节点名称，按需勾选「开启 SYSTEM 级开机服务」（支持锁屏与 UAC 弹窗控制），点击「一键启动服务」。
3. **使用 Direct 直连模式**：切换至 Direct 模式，点击显示桌面端授权令牌或手机绑定二维码，由控制端扫码或输入令牌及 8 位动态验证码完成首次绑定；绑定成功后支持通过已信任公钥无感重连。

### 3. 控制端接入（网页端 / Android 客户端）
- **浏览器访问**：在 PC Chrome / Edge 等浏览器直接打开 `<入口地址>` 登录即可进入串流；在同局域网环境会自动优先切换本地直连通道。
- **Android 客户端**：
  - 安装 `LumiNoxe-Full`（Hub + Direct 双模式）或 `LumiNoxe-Direct`（纯直连版）。
  - 可在应用内切换传输模式与防黑边画面填充模式（铺满全屏 / 等比裁切 / 原始比例），并支持 Android 12+ 外接 USB/蓝牙手柄原生六轴陀螺仪透传。

---

## 四、端口规划速查

| 端口 / 协议 | 用途 | 是否必需 |
| --- | --- | --- |
| `TCP 443`（或方案 B 高位 TCP 端口） | HTTPS 门户、WebSocket 反向隧道、WSS 串流通道 | 必需 |
| `TCP+UDP 43478` | `coturn` STUN/TURN 信令与中继端口 | 启用 WebRTC 中继时必需 |
| `UDP 49160–49200` | `coturn` TURN 媒体转发端口段 | 启用 WebRTC 中继时必需 |
