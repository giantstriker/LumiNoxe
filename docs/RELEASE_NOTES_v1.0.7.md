# LumiNoxe v1.0.7 Release Notes

> **发布日期**：2026-12-16  
> **内置前端插件版本**：`r105`（`schema=2`，8 个独立插件）  
> **客户端 OTA 引擎版本**：`ota_r21`（`schema=1`，A/B 双槽自动回滚基座）

---

## 核心亮点

### 1. 帧速模式「中继 / P2P」独立双子模式（最高 40 Mbps / 90 FPS）
- 串流前「视频 → ⚡ 帧速模式」新增 **☁️ 中继**（`1000–25000 Kbps`，`10–480 帧`）与 **🔗 P2P**（最高 **40000 Kbps / 90 帧**）两个完全独立的子面板，码率、帧率、分辨率与自定义宽高均独立持久化。
- 串流启动与动态链路切换时，自动按当前真实链路（P2P 直连/协同 vs 云端 TURN 中继）同步对齐运行期码率上限。

### 2. 非对称 NAT 3 ↔ NAT 4 协同暴力打洞 + Windows 内核级 TUN 代理绕过
- **非对称生日悖论协同打洞**：当控制端局域网（或本机）存在在线 LumiNoxe 客户端时，自动编排 Helper ↔ Host 三阶段协同打洞（IPv6/直连 → 端口步长预测 → 对称 NAT 4 `opener` 256 口齐射 vs 锥形 NAT 1~3 `scanner` 单口扫描碰撞），实测可穿透严格端口受限 NAT 3 ↔ 对称 NAT 4 实现 **0 云端中转**。
- **Windows 内核级虚拟 TUN 绕过（`IP_UNICAST_IF`）**：自动识别本机代理虚拟网卡（Clash / Mihomo `Meta`、Sing-box、VPN TUN 等）对公网 IPv4 UDP 的分流劫持，通过纯 `iphlpapi.GetIpAddrTable` + Winsock `IP_UNICAST_IF` 将 NAT 探测与 P2P UDP 套接字直出物理网卡（0 子进程开销），无需关闭代理即可消除用户态 TUN 引起的假对称 NAT、高抖动与丢包。

### 3. 零拷贝高优先级 UDP 转发与原生 IPv6 桥接性能打磨
- `_AggressivePunchSession` 与 `_IPv6UdpBridgeSession` 转发热路径全面升级为预分配 `bytearray` + `memoryview` + `recvfrom_into` **零拷贝收发**，减少长时高码率串流期间的 Python GC 停顿。
- Windows 转发线程自动提权至 `ABOVE_NORMAL_PRIORITY_CLASS` + `THREAD_PRIORITY_HIGHEST`，下行视频每轮限 32 包并优先服务反向鼠标/键盘/RTCP 控制包，屏蔽 `SIO_UDP_CONNRESET (10054)`，并在 Helper 侧启用 RFC 7983 媒体端口锁与 STUN `txid` 精准回路由，杜绝备用 ICE 探测劫持视频 RTP。

### 4. WebRTC 播放稳帧、ABR 熔断保护与首页秒开加速
- **防跳帧与防 ABR 死循环**：视频接收端设置 `playoutDelayHint`（公网 `16ms` 吸收 1 帧跨网抖动、局域网 `0ms`）；实验性 ABR 迁移至 `lp_abr_enabled_v2`（默认关闭），内置 25 秒冷却、10 秒稳定期、编码器顿卡自动熔断与串流内诊断弹窗一键开关。
- **首页极速载入与主机卡片重绘**：云端 Hub 内存直出 `/lp-overlay/*.js`（0 次 WSS 隧道回源 + Gzip + `immutable` 缓存）并缓存压缩 `index.js`、`common.js`、`stream.js`、`478.js` 及图标资源；主机卡片重绘为深暖炭棕显示器视窗，彻底解决浅色纸感主题下白色图标隐身问题。

---

## 升级说明

- **已安装 v1.0.5+ 客户端**：云端升级后将通过 A/B 双槽增量 OTA（~317 KB）在空闲时自动无感更新至 `ota_r21`，也可下载 `LumiNoxe-Setup-v1.0.7-win-x64.exe` 直接覆盖升级基座（自动保留管理员/SYSTEM 开机服务与配置）。
- **Linux 云端服务端**：拉取新版 Docker 镜像或解压 `LumiNoxe-Server-v1.0.7.tar.gz` 执行 `docker compose up -d --build` 即可无缝升级。
- **完整性校验**：发布附件附带 `SHA256SUMS.txt` 供校验。
