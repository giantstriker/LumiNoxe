> **[English](./CHANGELOG.md) | 简体中文**

# 更新日志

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
