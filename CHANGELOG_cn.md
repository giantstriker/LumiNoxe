> **[English](./CHANGELOG.md) | 简体中文**

# 更新日志

## [v1.1.0] - 2026-12-17

### 新增与变更
- **双模式融合客户端（`Hub 云私服` ↔ `Direct 直连`）**：
  - 将去中心化 Direct P2P 模式（`client/src/direct/`）合入 Windows 与 Android（`full` 双模式版与 `lite` 纯直连版），支持界面内无损切换、记忆 `client_mode` / `last_mode` 开机自启与 `SYSTEM` 锁屏重连。
  - 实现 Ed25519 + X25519 + ChaCha20-Poly1305 混淆 Wire v2 直连通道、Windows DPAPI 与 Android Keystore 本地密钥存储（`SecureVault`）、EasyTier 运行时自动校验拉取、纯 Python 二维码生成（`qrgen.py`）与 P2P 对端增量更新。
- **双模式 Warm Paper 界面一致化**：
  - 统一 Windows 双模式顶栏、置顶管理员重启控制、等宽三标签胶囊栏（`uniform="seg_tab"`）、同槽位固定尺寸按钮与命名（`一键启动服务` / `停止并断开` / `彻底退出`）、日志栏按钮尺寸及 360p–4K 双列自适应网格；统一 Android 三标签底层导航与设置页（`WarmUiKit`）。
- **稳定性与打包修复**：
  - 修复 Android WebView 横屏视口缩放与退出浮窗点击穿透；修复 PyInstaller 精简环境缺失隐藏导入（`tkinter.font`、`PIL.ImageDraw`、`dnslib`、`segno`、`cryptography`）并确保安装包预置 `src/direct/*.py` 与 `.runtime/easytier/`。

## [v1.0.7] - 2026-12-16
- 帧速模式拆分为**中继**（`1–25 Mbps`）与 **P2P**（最高 `40 Mbps / 90 FPS`）独立子配置；新增非对称 NAT 3↔4 生日悖论协同打洞（`ota_r13`）及 Windows 虚拟 TUN 代理自动绕过（`IP_UNICAST_IF`，`ota_r18`）。
- 静态资源改为 Hub 内存直出 + Gzip + 强缓存；UDP 转发路径升级零拷贝与高线程优先级（`ota_r20`–`r21`），增加公网 `16ms` 播放缓冲与默认关闭的 ABR 熔断开关（`lp_abr_enabled_v2`）。

## [v1.0.6] - 2026-12-16
- 拆分为**安全模式**（`5 Mbps` / WSS）与**帧数模式**（`15 Mbps` / P2P 优先）独立画质档位；通过双栈 IPv6 STUN 与建链前 SPI 出站预打洞实现首连无感自动 P2P。

## [v1.0.5] - 2026-12-16
- 新增约 265 KB A/B 双槽增量客户 OTA 自动更新器（路径白名单、SHA-256 校验、隔离自检与连续 2 次失败自动回滚）。
- 补全 Trickle IPv6 双向 STUN 地址重写，修复覆盖重装时丢失管理员与 `SYSTEM` 开机服务的问题。

## [v1.0.4] - 2026-12-16
- 新增零改包双栈 IPv6 UDP 转发桥、`PCP/NAT-PMP/UPnP` 自动映射、`NetCheck` 网络画像、中继期间自动探测升 P2P、单侧 TURN 去重、交互式网络诊断弹窗与 1 小时无操作断开保护。

## [v1.0.3] - 2026-12-16
- 重构网页脚本为客户端托管模块化插件（`schema=2`）并支持同账号自动同步；新增 Game Mode 360° 无限视角锁定、双端输入法屏蔽、Sunshine 串流参数同步、长按 `Esc` 侧边栏与手机/外接手柄陀螺仪透传。

## [v1.0.1] - 2026-12-14
- 新增一行服务端部署脚本（`install-server.sh`）、多架构 Docker Hub 自动发布、移动端双指缩放与三指平移、双端 NAT 检测及精简两行状态 HUD。

## [v1.0.0] - 2026-12-14
- 初始版本：单容器服务端网关与 `coturn`、Windows 安装器封装、`SYSTEM` 级开机服务、复用 443 `/lp-tunnel` 隧道及网页端增强脚本。
