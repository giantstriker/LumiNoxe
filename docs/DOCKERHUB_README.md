> **English | [简体中文](https://github.com/giantstriker/LumiNoxe/blob/main/docs/DOCKERHUB_README_cn.md)** · **GitHub**: [giantstriker/LumiNoxe](https://github.com/giantstriker/LumiNoxe)

# LumiNoxe Server (`giantsriker/luminoxe`)

Single-container self-hosted Cloud Hub gateway (`luminoxe-hub` + `coturn`) for **[LumiNoxe](https://github.com/giantstriker/LumiNoxe)** — a lightweight wrapper around [Foundation Sunshine](https://github.com/AlkaidLab/foundation-sunshine), [Moonlight Web Stream](https://github.com/MrCreativ3001/moonlight-web-stream), and [coturn](https://github.com/coturn/coturn).

- **Architectures**: `linux/amd64`, `linux/arm64`
- **Clients & Releases**: [GitHub Releases](https://github.com/giantstriker/LumiNoxe/releases) (`LumiNoxe-Setup.exe`, `LumiNoxe-Full`, `LumiNoxe-Direct` APKs)

## 1. One-Line Deployment (`install-server.sh`)

```bash
# Minimal (auto-detects public IPv4 & generates random TURN_PASS)
curl -fsSL https://raw.githubusercontent.com/giantstriker/LumiNoxe/main/install-server.sh | sudo bash

# Custom ports, UDP relay range & concurrency limit
curl -fsSL https://raw.githubusercontent.com/giantstriker/LumiNoxe/main/install-server.sh \
  | sudo bash -s -- --host 1.2.3.4 --hub-port 18000 --turn-port 43478 --relay-range 49160-49200 --max-streams 1
```

| Flag | Default | Description |
| --- | --- | --- |
| `--host <IP>` | Auto-detected | Server public IPv4 (`PUBLIC_HOST`) |
| `--hub-port <PORT>` | `18000` | Local Nginx reverse-proxy upstream port |
| `--hub-bind <IP>` | `127.0.0.1` | Hub listen IP (keep loopback behind Nginx) |
| `--turn-port <PORT>` | `43478` | `coturn` port (`TCP + UDP`) |
| `--relay-range <MIN-MAX>` | `49160-49200` | WebRTC UDP relay range |
| `--turn-pass <PASS>` | Random 24-char | Internal `coturn` secret (preserved on re-run) |
| `--max-streams <N>` | `1` | Max concurrent streams per user (`0` = unlimited) |
| `--no-coturn` | Enabled | Disable built-in `coturn` (use with `--turn-host`) |
| `--dir <PATH>` | `/opt/luminoxe-server` | Server install directory |
| `--mirror <PREFIX>` | None | Optional GitHub download mirror prefix |
| `--upgrade` | Off | Update code & rebuild while keeping `.env` |

## 2. Direct `docker run`

```bash
docker run -d --name luminoxe --restart unless-stopped --network host \
  -v luminoxe-data:/data \
  -e PUBLIC_HOST=1.2.3.4 \
  -e TURN_PASS=ChangeMeStrongPass123 \
  -e HUB_LISTEN_HOST=127.0.0.1 \
  -e HUB_LISTEN_PORT=18000 \
  -e TURN_PORT=43478 \
  -e TURN_MIN_PORT=49160 \
  -e TURN_MAX_PORT=49200 \
  -e MAX_STREAMS_PER_USER=1 \
  giantsriker/luminoxe:latest
```

- **Required env**: `PUBLIC_HOST` (public IPv4 only), `TURN_PASS` (strong secret). Optional: `ENABLE_COTURN=false`.
- **Network & Volume**: `--network host` is required for `coturn` UDP relay ports; `-v luminoxe-data:/data` persists accounts, invites, and hosts.

## 3. Finish Setup in 3 Steps

1. **Open firewall ports**: `443/tcp` (Nginx HTTPS), `43478/tcp+udp`, and `49160-49200/udp`.
2. **Proxy with Nginx**: Route HTTPS WebSocket traffic to `http://127.0.0.1:18000` (see [`server/nginx-existing-example.conf`](https://github.com/giantstriker/LumiNoxe/blob/main/server/nginx-existing-example.conf)).
3. **Initialize & connect**: Open `https://<your-domain>/setup` to create the admin account, then connect with `LumiNoxe-Setup.exe` in **Hub mode**.

Licensed under **GPL-3.0-or-later**. See the [GitHub Repository](https://github.com/giantstriker/LumiNoxe) for `LICENSE`, `NOTICE`, and `THIRD_PARTY_LICENSES.md`.
