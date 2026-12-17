> **[English](./SECURITY.md) | 简体中文**

# 安全策略

## 支持的版本

| 版本    | 是否维护 |
| ------- | -------- |
| v1.1.x  | 是       |
| v1.0.x  | 安全修复 |

## 报告安全漏洞

如发现安全漏洞，请**不要**直接提交公开 Issue，建议通过 GitHub 仓库的 **Security -> Report a vulnerability**（私密安全公告）提交，并附上：

1. 受影响的模块（`server/hub`、`client/` 或 `android/`）。
2. 复现步骤或最小复现说明。
3. 修复建议（如有）。

## 自建部署安全提醒

- 严禁将 `server/.env`、`server/data/`、`*.pem`、`*.key`、`*.jks`、`keystore.properties`、`profile.dpapi` 或 `luminoxe_client.json` 提交到公开仓库。
- `luminoxe-hub` 默认仅监听 `127.0.0.1:18000`，请始终通过宿主机 Nginx 等反代启用 HTTPS。
- 密码请遵守 8 位以上含大小写规则；若个人接入密钥泄露，可在门户首页一键重置。
