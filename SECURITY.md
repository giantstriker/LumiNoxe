> **English | [简体中文](./SECURITY_cn.md)**

# Security Policy

## Supported Versions

| Version | Supported |
| ------- | --------- |
| v1.1.x  | Yes       |
| v1.0.x  | Security fixes |

## Reporting a Vulnerability

Please do **not** open a public GitHub Issue for security vulnerabilities.
Instead, use GitHub Security Advisories (**Security -> Report a vulnerability**) or contact the maintainer privately with:

1. Affected component (`server/hub`, `client/`, or `android/`).
2. Reproduction steps or proof of concept.
3. Suggested fix (if any).

## Security Notes for Self-Hosters

- Never commit `server/.env`, `server/data/`, `*.pem`, `*.key`, `*.jks`, `keystore.properties`, `profile.dpapi`, or `luminoxe_client.json`.
- Always front `luminoxe-hub` (`127.0.0.1:18000`) with HTTPS (TLS) via Nginx or another reverse proxy.
- Use strong passwords (8+ chars, mixed case) and rotate your personal join token in the portal if leaked.
