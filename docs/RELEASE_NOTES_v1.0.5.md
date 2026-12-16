# LumiNoxe v1.0.5 Release Notes

> **发布日期**：2026-12-16  
> **内置前端插件版本**：`r88`（`schema=2`，8 个独立插件）  
> **客户端 OTA 引擎版本**：`ota_r1`（`schema=1`，A/B 双槽自动回滚基座）

---

## 核心亮点

### 1. A/B 双槽安全增量客户端 OTA 自动更新（~265 KB）
从 **`v1.0.5`** 基座开始，后续所有小版本客户端功能升级与 Bug 修复（涵盖全部 `src/*.py` 核心模块及 `assets/web_overlay/*` 前端插件）不再需要远程下载约 95 MB 安装包逐台覆盖重装：
- **同账号自动无感推送**：任意一台安装或热更到更高 `ota_rev` 的同账号被控端连上云端 Hub 后，自动上传约 265 KB 的压缩增量包并持久化缓存于云端 `/data/client_ota/`，在线及后续上线的同账号电脑自动拉取更新；也支持通过同账号登录态调用 `GET /lp-api/ota/status` 与 `POST /lp-api/ota/upload` 查询或手动推送。
- **无人值守防变砖五重保险**：
  1. 路径白名单正则 + Gzip 载荷与逐文件 SHA-256 校验；
  2. 独立 `.staging` 目录解压后先执行真实子进程 `LumiNoxeClient.exe --self-test --ota-probe-dir` 预检，不通过直接丢弃，绝不破坏现有槽位；
  3. 仅等待当前无活跃串流且 Sunshine 无 `RUNNING` 会话后静默平滑重启（保留原管理员或 `NT AUTHORITY\SYSTEM` 权限，绝不停止 `SunshineService`）；
  4. 启动引导器（`run.py`）通过优先于 PyInstaller `PyiFrozenImporter` 的高优先级 `MetaPathFinder` 加载新槽位；
  5. 若新槽位连续 2 次启动未能完成 Hub WSS 联机健康确认，自动回滚至上一稳定槽位或内置基座。

### 2. 修复重装/覆盖升级后丢失管理员与 SYSTEM 开机服务权限
- 修复 `setup_wizard.py` 在覆盖安装停止旧进程提前返回时可能残留 `.runtime/logs/service_stop.flag` 导致 `LumiNoxeBootService` 启动即退出的缺陷。
- 覆盖安装自动记录原有管理员运行态与 `LumiNoxeBootService` / `SunshineService` 启用状态，全量覆盖完成后自动清理旧 `.ota/` 缓存、恢复拉起系统服务，并通过 `ShellExecuteW(..., "runas")` 保持管理员权限拉起客户端。

### 3. IPv6 直连穿透增强与切直连防抖（`r87`–`r88`）
- IPv6 UDP 转发桥支持从 Offer SDP 与 Trickle ICE `PATCH` 自动解析浏览器公网 IPv6 候选并主动出站打洞穿透路由器 IPv6 SPI 防火墙，同时补齐反向（`IPv6 → IPv4`）STUN `XOR-MAPPED-ADDRESS` 重写与重签名。
- 修复 `qos_defaults.js` 严格模式函数作用域 `ReferenceError`，并为“一键切直连”新增 5 秒 Stage-1 看门狗与失败后 5 分钟冷却静默，避免反复弹窗并无缝回退中继。

---

## 升级说明

- **Windows 被控端**：运行 `LumiNoxe-Setup-v1.0.5-win-x64.exe` 直接覆盖安装（**本次为最后一次必需的全量基座升级**，升级后即可享受后续小版本 265 KB 级别自动 OTA 静默推送，且原管理员与 SYSTEM 开机服务权限将自动保留）。
- **Linux 云端服务端**：拉取更新镜像或解压 `LumiNoxe-Server-v1.0.5.tar.gz` 执行 `docker compose up -d --build`（保留既有 `.env` 与 `/data/` 数据卷即可无缝升级）。
