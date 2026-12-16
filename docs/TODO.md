# LumiNoxe TODO & Roadmap

## 移动端 / Android 极简 Chromium (WebView) 客户端 APK

- [x] **极简 Android System WebView 壳 APK（`android/`）**
  - 已实现极简单 Activity 壳（复用系统 Chromium WebView、Android 12+ `InputDevice.getSensorManager()` 原生蓝牙/有线手柄 6 轴陀螺仪直通、iframe 透明转发至 `window.__LP_NATIVE_GYRO_PUSH__`、沉浸式全屏与返回键防误触菜单、GitHub Actions 云端自动构建 APK）。
- [ ] **Android 11 及以下 USB-C 有线 HID 兜底（按需补充）**
  - 如需支持 Android 11 及以下老系统，可后续在 `android/` 内补充原生 `UsbManager` HID 解析。

---

## PC 端官方 Chrome 真实手柄陀螺仪透传（已完成）

- [x] **LumiNoxeClient 本地原生 Windows HID + DSU 陀螺仪桥（`127.0.0.1:47999`）**
  - 原生 Windows 共享模式 HID 直读（DS4 / DualSense / DualSense Edge / Switch Pro / Joy-Con，USB & 蓝牙，自动唤醒完整 IMU 报告，不与 Chrome Gamepad API / Steam 冲突）。
  - 标准 Cemuhook DSU 客户端（UDP `26760` + 70ms 空闲主动探测），兼容 DS4Windows / BetterJoy / 飞智空间站 / reWASD / Handheld Companion 等第三方手柄软件。
  - 仅限本机回环访问的 WebSocket (`ws://127.0.0.1:47999/lp-api/gyro/ws`) + 状态诊断 API (`GET /lp-api/gyro/status`)。
- [x] **官方 Chrome 纯网页 WebHID 极限修复与诊断增强**
  - 调用 `navigator.hid.requestDevice()` 前自动退出全屏与指针锁定，防止 Chrome 弹窗被遮挡或静默失败。
  - 补全 Switch Pro USB 握手（`0x80 0x02`/`0x04`）与动态长度适配的 DS4/DualSense 蓝牙唤醒。
  - 修复 `stream.js` 槽位抢占，防止第三方/通用手柄先注册为 Xbox 360 导致 Sunshine 丢弃 `ControllerMotion`。
  - 面板新增输入源切换（自动本地桥优先 / 仅本地桥 / 仅 WebHID）与实时 6 轴诊断读数，并接入 `window.__LP_NATIVE_GYRO_PUSH__` 与 `window.LumiNoxeAndroid` 原生桥。
