# LumiNoxe v1.0.3

> **[English](#english) | [简体中文](#简体中文)**

---

## English

> **Release Date:** 2026-12-16 · **Frontend Plugin Bundle:** `r78` (`schema=2`, 8 modular plugins) · **Docker Image:** `docker.io/giantsriker/luminoxe:1.0.3`

### Highlights

1. **Modular Frontend Plugin Runtime & Lossless Peer Sync (`r78`)**
   - Modularized all web enhancements into 8 client-hosted plugins (`plugin_core`, `qos_defaults`, `sunshine_sync`, `stats_hud`, `cursor_hide`, `game_mode`, `gyro_motion`, `touch_controls`) with an in-app **Plugin Manager**, per-button micro-serial badges (`#xxxx` / `↑xxxx`), and client version badges.
   - Nodes under the same account automatically sync the newest plugin bundle through the Hub with zero downtime.
2. **Unified Game Mode — 3D Infinite Turning + Dual-End IME Lock + Local-First Mouse Feel**
   - **3D 360° Infinite Turning**: Merged into the single **🎮 Game Mode** button (`Ctrl+Alt+L` hotkey; also available via `Mouse Mode → Relative`) with verified Pointer Lock, fullscreen `keyboard.lock()` (short `Esc` reaches in-game menus without dropping lock), cooldown detection, and `mousedown` + `click` re-lock fallback.
   - **Local-First Mouse Feel**: Preserves your local OS/touchpad mouse curve by default (`Local OS` / `Raw Input` toggle + `0.20×–3.00×` fine slider), removes window-size scaling distortion via 1:1 sub-pixel accumulation, and neutralizes remote host Windows mouse acceleration in-memory via Win32 `SystemParametersInfoW` (auto-restored on exit).
   - **Dual-End IME Suppression**: Locks browser focus to non-editable `#input` (`TEXT_INPUT_TYPE_NONE`) and engages Win32 `_WinImeLocker` so keypresses arrive as raw hardware key signals.
3. **Refactored Sidebar, Long-Press `Esc` & Zero Click Pass-Through**
   - Added a stream-edge floating trigger (`#lp-sidebar-handle`), 550ms long-press `Esc` to open the sidebar cleanly, a priority-grouped 2-column button layout, non-overlapping top notifications (10s fade-out), and full `#sidebar-root` pointer isolation.
4. **Deep Foundation Sunshine Integration & LAN Bridge**
   - Integrated deduplicated Sunshine encoder, bitrate, audio, microphone, and gamepad controls directly into the native pre-stream Settings UI, working identically over WAN and LAN (`:8092` local bridge with automatic Windows Firewall rule) while keeping Sunshine binaries 100% unmodified.
5. **Additional Upgrades & Fixes**
   - Click-only stream takeover with P2P relay-limit exemption, one-shot fullscreen launch, phone & WebHID PS4/PS5/Switch gyro passthrough, default-hidden local cursor on canvas, self-stream guard, immediate Trickle ICE flushing, W3C `selectedCandidatePairId` transport detection, and single-interface `coturn` `relay-ip` binding.

### Release Assets

| File | Description |
| --- | --- |
| `LumiNoxe-Setup-v1.0.3-win-x64.exe` | Standalone Windows x64 installer (Foundation Sunshine + `moonlight-web` v3.0.2 + `r78` modular plugins). |
| `LumiNoxe-Server-v1.0.3.tar.gz` | Sanitized Docker server deployment bundle (`luminoxe-hub` + `coturn`). |
| `SHA256SUMS.txt` | SHA-256 checksums for verifying download integrity. |

---

## 简体中文

> **发布日期**：2026-12-16 · **内置前端插件**：`r78`（`schema=2`，8 个独立插件） · **Docker 镜像**：`docker.io/giantsriker/luminoxe:1.0.3`

### 核心亮点

1. **前端能力全面插件化与同账号多机无损热同步（`r78`）**
   - 将全部网页增强功能拆分为 8 个客户端托管插件（`plugin_core`、`qos_defaults`、`sunshine_sync`、`stats_hud`、`cursor_hide`、`game_mode`、`gyro_motion`、`touch_controls`），提供应用内 **插件管理面板**、按钮微小序列号标识（`#xxxx` / `↑xxxx`）与客户端版本号展示。
   - 同账号下多台被控端可通过 Hub 自动同步最新前端插件包，零停机、免重装。
2. **一体化游戏模式（3D 无限转向 + 双端禁输入法 + 本地优先鼠标手感）**
   - **3D 360° 无限转向**：合并为单一 **🎮 游戏模式** 按钮（快捷键 `Ctrl+Alt+L`，也支持 `鼠标模式 → 相对模式`），支持真 Pointer Lock、全屏 `keyboard.lock()`（短按 `Esc` 进游戏菜单不丢锁）、冷却期提示与 `mousedown` + `click` 双阶段重锁。
   - **本地优先鼠标手感**：默认保留控制端本地系统/触控板灵敏度曲线（支持切换「本地手感 / 硬件原始」与 `0.20×–3.00×` 倍率微调），1:1 亚像素累加消除窗口比例失真，并通过 Win32 `SystemParametersInfoW` 在被控端内存态临时中和鼠标加速（退出自动还原）。
   - **双端输入法禁用**：控制端锁定非编辑焦点（`TEXT_INPUT_TYPE_NONE`）+ Win32 `_WinImeLocker` 键盘信号直出。
3. **侧边栏重构、长按 `Esc` 呼出与零点击穿透**
   - 新增贴边浮动呼出把手（`#lp-sidebar-handle`）、长按 `Esc` 550ms 无泄露打开侧边栏、按优先级分组的双列按钮布局、不遮挡性能浮窗的 10 秒渐隐提示，以及 `#sidebar-root` 全指针事件隔离。
4. **基地版 Sunshine 深度一体化耦合与局域网桥**
   - 将 Sunshine 编码器、码率、音频、麦克风与手柄设置去重融入原生串流前设置页，公网与局域网（内置 `:8092` 本地桥与自动防火墙放行）体验一致，且便携版 Sunshine 本体保持 100% 零魔改。
5. **其他增强与修复**
   - 点击触发顶号 + P2P 直连豁免云端中转配额、一次点击无缝全屏、手机与 WebHID PS4/PS5/Switch 陀螺仪映射、画面默认隐藏本地光标、防自串流保护、即时 Trickle ICE 刷新、W3C `selectedCandidatePairId` 链路识别与 `coturn` 单网卡 `relay-ip` 绑定。

### 发布文件说明

| 文件 | 用途 |
| --- | --- |
| `LumiNoxe-Setup-v1.0.3-win-x64.exe` | Windows x64 一键安装程序（内置基地版 Sunshine + `moonlight-web` v3.0.2 + `r78` 模块化插件）。 |
| `LumiNoxe-Server-v1.0.3.tar.gz` | 已脱敏的服务端单容器 Docker 部署包（`luminoxe-hub` + `coturn`）。 |
| `SHA256SUMS.txt` | 发布产物 SHA-256 完整性校验清单。 |
