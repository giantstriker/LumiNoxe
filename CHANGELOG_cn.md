> **[English](./CHANGELOG.md) | 简体中文**

# 更新日志

## [v1.0.7] - 2026-12-16

### 新增
- **帧速模式双子模式独立配置（中继 / P2P，`r100`–`r105`，`ota_r14`–`ota_r21`）**：
  - 在串流前「视频 → ⚡ 帧速模式」内拆分为 **☁️ 中继**（`1000–25000 Kbps`，`10–480 帧`）与 **🔗 P2P**（最高 **40000 Kbps / 90 帧**）两个完全独立的子面板，分别持久化码率、帧率、分辨率与自定义宽高，并统一云端与局域网接口的 P2P 上限校验与实时码率对齐。
- **非对称 NAT 3 ↔ NAT 4 生日悖论协同暴力打洞（`ota_r13`）**：
  - 升级 Helper ↔ Host 协同打洞策略：对称 NAT 4 侧作为 `opener` 开启 256 端口齐射对端固定公网映射口，锥形 NAT 1~3 侧作为 `scanner` 用固定单口扫描碰撞；新增角色位防自反包、`X-LP-Local-Helper` 跨网匹配与真实发包 IPv6 UDP 可达校验。
- **Windows 内核级虚拟 TUN 代理自动绕过（`IP_UNICAST_IF`，`ota_r18`）**：
  - 自动检测本机代理虚拟网卡（Clash / Mihomo `Meta`、Sing-box 等 TUN 模式）对公网 IPv4 UDP 路由的劫持，通过纯 `iphlpapi.GetIpAddrTable` + Winsock `IP_UNICAST_IF` 将 NAT 探测与 P2P 公网 UDP 套接字内核级直出物理网卡（0 子进程开销），无需关闭代理即可避免用户态软路由引起的伪对称 NAT 与高抖动。
- **首页与串流静态资源云端直出 + Gzip + 强缓存加速**：
  - 云端 Hub 内存直出 `/lp-overlay/*.js`（0 次 WSS 隧道回源 + Gzip 压缩 + 版本 `immutable` 缓存），并将缓存与 Gzip 扩展覆盖至 `index.js`、`common.js`、`stream.js`、`478.js`、`*.svg`、`*.png`，显著缩短首页载入耗时。

### 性能优化与修复
- **零拷贝高优先级 UDP 转发与原生 IPv6 桥接优化（`ota_r20`–`ota_r21`）**：
  - `_AggressivePunchSession` 与 `_IPv6UdpBridgeSession` 热路径全面升级为预分配 `bytearray` + `memoryview` + `recvfrom_into` 零拷贝转发，在 Windows 上提升转发线程调度优先级（`ABOVE_NORMAL_PRIORITY_CLASS` + `THREAD_PRIORITY_HIGHEST`），按 32 包轮转优先服务反向键鼠/RTCP 控制包，屏蔽 `SIO_UDP_CONNRESET (10054)`，并在 Helper 侧实现 RFC 7983 媒体端口锁与 STUN `txid` 精准回路由，彻底杜绝备用 ICE 探测劫持视频流。
- **WebRTC 播放缓冲、ABR 熔断保护与主机卡片视觉修复（`r101`–`r105`）**：
  - 视频接收端设置 `playoutDelayHint`（公网 `16ms` 吸收 1 帧抖动防 VSync 跳帧、局域网 `0ms`）；将实验性 ABR 迁移至 `lp_abr_enabled_v2`（默认关闭）并增加 25 秒冷却、卡顿自动熔断保护与诊断面板一键开关；精简串流期 200ms/400ms 高频 DOM 定时器；重绘主机卡片深暖炭棕显示器视窗，彻底解决浅色纸感主题下白色图标隐身问题。

## [v1.0.6] - 2026-12-16

### 新增与优化
- **安全模式 / 帧数模式独立码率与分辨率配置（`r89`–`r90`）**：
  - 在串流前「视频」设置顶部新增原生双模式切换条（`⚡ 帧数模式` / `🛡️ 安全模式`），各自独立保存码率、帧率、分辨率与自定义宽高，切换模式或启动串流时自动应用。
  - 默认码率调整为：**安全模式 `5 Mbps`（5000 Kbps）**、**帧数模式 `15 Mbps`（15000 Kbps）**；并将公网智能动态码率（ABR）改为**默认关闭**（可在「诊断」面板按需开启），防止网络抖动导致静默降码、带宽跑不满。
- **帧数模式首连无感自动 P2P 与双栈 IPv6 STUN 增强（`ota_r3`、`r90`）**：
  - 云端 `OPTIONS Link` 头为浏览器补充双栈 IPv6 STUN（`stun:stun.cloudflare.com:3478`，不影响后端速度），解决 Windows Edge/Chrome 开启 mDNS 隐私后隐藏本地 IPv6 候选导致无法预打洞的问题。
  - 浏览器在 `POST /api/host/stream/webrtc` 前快速预收集公网 IPv6 候选并通过 `X-LP-Browser-Cands` 下发，被控端 `IPv6UdpBridge` 在返回 Answer **之前**完成 3 波出站 IPv6 SPI 防火墙预打洞，自动吞掉自有打洞回包并精准匹配主网卡 LAN 候选。
  - 帧数模式改为单次握手无重载 P2P 优先（900ms 浏览器侧 `relay` 暂缓 + 单侧 TURN 去重，零断连、零重载、零打扰弹窗）；安全模式继续保持保底纯 WSS 不变。

## [v1.0.5] - 2026-12-16

### 新增
- **A/B 双槽安全增量客户端 OTA 自动更新（`client/src/ota_updater.py`，`ota_r1`，约 265 KB）**：
  - 后续小版本客户端更新（全部 `client/src/*.py` 业务逻辑 + 全部 `client/assets/web_overlay/*` 前端插件）可通过已有 WSS 反向隧道在同账号多台远程电脑之间自动推送生效（并新增同账号鉴权接口 `GET /lp-api/ota/status` 与 `POST /lp-api/ota/upload`），体积极致精简（较 95 MB 全量安装包缩小 **360 倍**），无需反复远程覆盖重装。
  - **无人值守零变砖保障**：严格路径白名单 + Gzip 与逐文件 SHA-256 双重校验、隔离目录 `.staging` 预激活自检（`LumiNoxeClient.exe --self-test --ota-probe-dir`）、通过优先于 PyInstaller `PyiFrozenImporter` 的高优先级 `sys.meta_path` 引导器实现 `slot_a`/`slot_b` 双槽切换、仅在无活跃串流与无 Sunshine 会话时静默平滑重启（保留管理员/SYSTEM 令牌，绝不中断 `SunshineService`），且若新槽连续 2 次启动未能通过 Hub 联机健康确认将**自动回滚**至上一稳定槽位或内置基座。
- **IPv6 UDP 转发桥双向 SPI 穿透与 STUN 反向重写（`r88`）**：
  - 转发桥解析 Offer SDP 与 Trickle `PATCH` 中的浏览器公网 IPv6 候选并主动双向打洞穿透路由器 IPv6 SPI 防火墙，同时补齐反向（`IPv6 → IPv4`）STUN `0x0101` `XOR-MAPPED-ADDRESS` 重写与重签名。
  - 新增 Stage-1 切直连 5 秒看门狗与失败后 5 分钟冷却静默机制，避免无法直连时反复弹出“一键切直连”提示。

### 修复
- **修复部分电脑覆盖重装后丢失管理员权限与 SYSTEM 开机服务（`client/setup_wizard.py`）**：
  - 根治覆盖安装停止旧进程提前返回时残留 `.runtime/logs/service_stop.flag`、未自动拉起 `SunshineService` / `LumiNoxeBootService`、以及安装结束以普通权限 `Popen` 启动客户端导致降权的问题。
  - 安装向导现自动检测原安装是否处于管理员提权态或已启用 SYSTEM 服务，全量覆盖后自动清理旧 `.ota/` 与残留停止标志、恢复拉起系统服务，并以提权态（`runas`）重新启动 `LumiNoxeClient.exe`。
- **修复 `qos_defaults.js` 严格模式 `ReferenceError`（`r87`）**：修复公网串流时块级函数作用域导致 `ensureDcutrCoordinated` / `startStage1Watchdog` 未定义报错的问题。

## [v1.0.4] - 2026-12-16

### 新增
- **零魔改双栈 IPv6 UDP 转发桥与 NAT 穿透引擎（`client/src/net_traversal.py`）**：
  - 突破上游 `moonlight-web v3.0.2` 仅绑 IPv4 UDP 的限制：动态创建每会话独立 IPv6 UDP 转发桥与每对端隔离本地 LAN IPv4 Socket，向 Answer SDP 注入高优先级 IPv6 `host` 候选，并对 STUN `0x0101` 响应执行 IPv4→IPv6 `XOR-MAPPED-ADDRESS` 重写及 `MESSAGE-INTEGRITY` / `FINGERPRINT` 重签名；同步自动放行 Windows 防火墙 IPv6 UDP 入站规则。
  - 新增 **PCP (RFC 6887) → NAT-PMP (RFC 6886) → UPnP IGD** 自动网关端口映射（固定 WebRTC 端口段 `48550–48565`）、定时续租与退出清理，以及 Tailscale 风格 `NetCheck`（多 STUN NAT 映射行为、CGNAT `100.64.0.0/10`、双层 NAT、IPv6 UDP 出站）与 20s 网络变更感知。
- **ZeroTier 风格中继后持续 P2P 探测与升级（`P2PProbeResponder` + `/p2p-probe`）**：处于 TURN/WSS 时按 `+3s/+10s/+30s/+60s` 及网络切换自动通过纯标准库双栈 ICE-Lite 双向打洞探测真实直连可达性与双栈 IPv4/IPv6 RTT，就绪后提供「⚡ 一键切直连」浮条（支持可选自动升级，保留 Sunshine 会话且免门禁）。
- **libp2p DCUtR 云端协同预热与单侧 TURN 去重（`/p2p-coordinate`）**：建连前交换双端网络能力并下发 `p2p_prepare` 预热端口映射，自适应返回直连/中继策略；被控端 UDP 正常时自动裁剪冗余被控端 `typ relay` 候选避免双重中继（Stage-2 兜底自动放开）。
- **第二/三层网络质量诊断与自适应串流（`r86`）**：
  - **智能动态码率（ABR）**：基于基地版 Sunshine 原生 `/api/runtime/bitrate` 在持续丢包或 Bufferbloat 时平滑降码、网络恢复后自动回升，与挂机模式互斥。
  - **UDP 突发监测与微平滑发包**：在 IPv6 UDP 转发路径记录 1ms 突发峰值并以 `≤1.5ms` 有界微切片平滑大关键帧突发。
  - **交互式「LumiNoxe · 网络质量诊断」面板**：点击顶部性能浮窗右侧「诊断」按钮打开，展示实时抖动缓冲（`jitterBufferMs`）、6 类网络瓶颈分析（含 UDP 限速与 Bufferbloat 识别）、一键 HTTPS/TCP vs WebRTC UDP 吞吐与缓冲膨胀对比测试、**2→5→10→15→20 Mbps Sunshine 阶梯码率压测**，以及三档连接质量偏好（`直连优先 / 体验优先 / 仅限直连`）。
- **服务端中继与 3-KPI 指标升级**：`coturn` 默认中继端口段扩容至 `49160–49359`（200 端口，`total-quota=100`）；`OPTIONS` `Link` 头自动补齐 `TURN TCP` 并支持可选 `TURNS 443` 与 `TURN_AUTH_SECRET` 时效凭证；`/ice-diag` 升级统计**首次 P2P 率 / 最终 P2P 率 / P2P 实际串流时长占比**。
- **会话收尾与防挂死**：关闭浏览器/退出串流自动调用 `/api/host/cancel` 结束 Sunshine 会话（模式切换与被顶号旧页防误杀），新增 1 小时无键鼠/触控/手柄操作自动警告与断开。

### 优化与修复
- **精简默认 STUN 列表**：移除国内常超时的 `stun.l.google.com` 等节点，改为自建 STUN + 低延迟国内节点，消除后端 4 秒收集卡顿。
- **本地光标（`localCursor`）触控模式改造**：由相对触控板位移改为“点击/滑动到哪儿、光标绝对移动到哪儿”。
- **底层与交互修复（`r79`–`r86`）**：根治上游 Moonlight Web `sendBatchedInputs()` 120Hz 重复发送 `MouseMoveAbsolute` 锁死陀螺仪模拟鼠标的 BUG；修复挂机按钮 `undefined` 撑爆侧边栏、移除侧边栏按钮编号、`minmax(0, 1fr)` 防溢出、游戏模式防点击丢焦与手机横屏侧边栏自适应滚动。

## [v1.0.3] - 2026-12-16

### 新增
- **前端能力全面插件化与同账号多机无损热同步（`schema=2`、`r78`）**：将所有网页增强功能拆分为 8 个独立客户端插件模块，提供侧边栏与选单页「插件管理」面板、按钮微小序列号标识（`#xxxx` / `↑xxxx`）、客户端版本展示，并支持同账号下多台被控端电脑自动同步最新版本前端资源。
- **一体化游戏模式（3D 无限转向 + 双端禁输入法 + 本地优先鼠标手感）**：
  - 统一合并进单一 **「🎮 游戏模式」** 按钮（支持 `Ctrl+Alt+L` 快捷键，或在「鼠标模式」切至「相对模式」）：真 Pointer Lock 指针锁定实现 3D 游戏无限单向转向，支持全屏顶层 `keyboard.lock()` 防短按 `Esc` 误解锁、真实 Promise 校验、冷却期提示与 `mousedown` + `click` 双阶段重锁。
  - 本地优先鼠标手感（方案 A）：默认沿用控制端本地系统/触控板灵敏度曲线（支持切换「本地手感 / 硬件原始」与 `0.20×–3.00×` 倍率微调），消除浏览器窗口尺寸比例失真（1:1 亚像素累加），并在被控端通过 Win32 `SystemParametersInfoW` 内存态临时中和鼠标加速（退出自动还原，绝不修改控制端自身设置）。
  - 双端输入法禁用：控制端浏览器锁定非编辑焦点（`TEXT_INPUT_TYPE_NONE`）+ 双端 Win32 `_WinImeLocker` 键盘信号直出。
- **基地版 Sunshine 深度一体化耦合（`sunshine_sync`）**：将编码器、码率、音频、麦克风与手柄设置去重后无缝融入原生串流前界面的对应分区（桌面双栏等宽排版 + 全项 `?` 悬停/触控中文说明），公网与局域网（客户端内置 `:8092` 局域网联动桥 + 防火墙自动放行）体验完全一致。
- **侧边栏重构与长按 `Esc` 唤出**：独立贴边悬浮唤起按钮（`#lp-sidebar-handle`）、长按 `Esc`（550ms）无泄漏呼出侧边栏、按功能类型与重要程度重排的双列按钮与通栏置底「退出串流」、顶部性能浮窗与游戏模式提示浮窗自动避让防重叠及 10 秒渐隐消失、彻底隐藏老旧无用按钮，并隔离侧边栏全部鼠标/滚轮事件，根治全屏游戏模式下点击侧边栏按钮穿透到画面的问题。
- **体感陀螺仪透传（`gyro_motion`）**：支持手机陀螺仪及外接 PS4/PS5/NS 手柄陀螺仪透传、多空间模式、校准与鼠标/摇杆映射。
- **默认隐藏本地鼠标（`cursor_hide`）与底层防自串流保护**：画布默认隐藏控制端光标（打开侧边栏/二级菜单或移出浏览器自动恢复），底层同时阻断本机局域网与公网自串流防死循环卡屏。
- **显式点击顶号与 P2P 跨机豁免**：仅显式点击开始串流才申请槽位（F5 刷新绝不误顶号），新请求顶掉旧连接；不同被控端间的 P2P 直连完全豁免云端中转上限，且隐藏 HUD 时后台实时监测 ICE 切换（P2P→TURN `<100ms` 响应）。
- **单次零额外点击自动全屏**：点击应用图标即同步进入全屏（同文档宿主 iframe），退出全屏后不再强制拉回。

### 优化与修复
- 修复 WebRTC Trickle ICE 候选发送延迟与丢包、`stats_hud` 改用 W3C `transport.selectedCandidatePairId` 精准识别 `P2P(v6)` / `P2P(srflx)` / `TURN(relay)`，以及云服务器 `coturn` 单一主网卡 `relay-ip` 自动绑定。
- 修复客户端启动 `app_base_dir` 导入错误、Sunshine API `403`（补齐 `Origin`/`Referer`）、Windows 触屏本被误判为纯触屏导致屏蔽 3D 锁指针、以及非管理员运行时禁用「开启 SYSTEM 级开机服务」复选框。
- 全程未修改便携版 Sunshine 任何源码或二进制文件，可 100% 无损跟进上游新版 Sunshine。

## [v1.0.1] - 2026-12-14

### 新增
- 服务端一行快速部署脚本（`install-server.sh`），支持通过参数自定义 `--host`、`--hub-port`、`--turn-port`、`--relay-range`、`--max-streams`、`--mirror` 与 `--upgrade`。
- GitHub Actions 自动构建并推送双架构（`linux/amd64` + `linux/arm64`）Docker Hub 官方镜像（`giantsriker/luminoxe`）。
- 移动端串流支持**双指放大/缩小画面（`1.0× ~ 4.0×`）**与**三指拖动画面**（保持单指直接触控像素对齐，附带底部一键重置浮标）。
- 性能浮窗新增**双端 NAT 类型自动探测**（控制端双 STUN + 被控端 RFC 5389 双 STUN 探测，区分公网 / 圆锥 / 对称 NAT4 / 受限）。

### 优化与修复
- 性能浮窗改为顶部居中**最多两行**超紧凑横条显示。
- 本地局域网串流时，侧边栏模式锁定显示为不可更改的 `🏠 本地串流`，且不再套用外网 WSS 8 Mbps 限流。
- 修复两个不同局域网使用相同 `192.168.x.x` 网段时误判为同局域网的 BUG，改为「同公网出口 + `/24` 网段一致 + 主动连通性 Ping 探测」三重校验。

## [v1.0.0] - 2026-12-14

### 服务端（`server/`）
- 单容器 Docker 部署（`luminoxe` 内置 `luminoxe-hub` 与 `coturn`，日志带 `[hub]` / `[coturn]` 前缀，`.env.example` 与 `docker-compose.yml` 附带完整中英文配置注释）。
- 多用户隔离门户：支持首次 `/setup` 初始化管理员、`/admin` 一次性邀请码管理、异步线程 `scrypt` 密码哈希与 `SHA-256` 密钥存储、原子写入及 `.bak` 损坏恢复、离线地区自适应 SVG 验证码。
- 多路复用 WSS 反向隧道（`/lp-tunnel`）：开启 `TCP_NODELAY`、关闭二次压缩、有界视频队列（`maxsize=256`）与关键帧安全清积压、修补后 `stream.js` / `478.js` 内存缓存及 `ETag / 304` 零隧道重传。
- 单账号并发串流管控（`MAX_STREAMS_PER_USER=1`）：新串流自动顶掉旧串流（兼容 WSS 与 WebRTC），结合同浏览器 `BroadcastChannel` 防止单设备多窗口同时串流，同时不影响单窗口刷新与模式切换。
- 局域网同网段校验：客户端自动上报真实私网 IPv4（排除 `127.0.0.x`），同局域网点击串流自动跳转本地地址，主机右键菜单支持一键「本地串流」。

### 客户端（`client/`）
- 独立 Windows 安装包（`LumiNoxe-Setup-v1.0.0-win-x64.exe`），内置便携版 Foundation Sunshine 与 `moonlight-web`（`v3.0.2`），支持覆盖安装自动释放进程锁与静默安装/卸载。
- 支持可选 Windows `SYSTEM` 级开机服务（`LumiNoxeBootService` + `SunshineService`），支持重启锁屏输密码与 UAC 弹窗远控；配置变更分级热重载与异常指数退避守护。
- 启动时自动检测并请求添加 `web-server.exe` 的 Windows 防火墙入站放行规则，默认监听 `0.0.0.0` 支持局域网直连。
- 内嵌网页增强脚本（`qos_defaults.js`、`stats_hud.js`、`touch_controls.js`）：安全模式（WSS 443）/ 帧数模式（WebRTC）一键切换与全屏自动回弹、精简性能浮窗（含 WSS 实时码率/延迟与轻量诊断缓冲）、智能挂机/切后台省流、104 键虚拟键盘、Xbox/PS4/NS 手柄切换、默认直接触控、自动跟随系统语言与移动端默认全屏。
