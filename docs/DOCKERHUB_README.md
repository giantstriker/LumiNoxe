> **English | [简体中文](https://github.com/giantstriker/LumiNoxe/blob/main/docs/DOCKERHUB_README_cn.md)** · **GitHub**: [giantstriker/LumiNoxe](https://github.com/giantstriker/LumiNoxe)

# LumiNoxe Server (`giantsriker/luminoxe`)

Single-container self-hosted streaming gateway (`luminoxe-hub` + `coturn`) for **[LumiNoxe](https://github.com/giantstriker/LumiNoxe)** — a lightweight deployment wrapper around [Foundation Sunshine](https://github.com/AlkaidLab/foundation-sunshine), [Moonlight Web Stream](https://github.com/MrCreativ3001/moonlight-web-stream), and [coturn](https://github.com/coturn/coturn).

- **Supported Architectures**: `linux/amd64`, `linux/arm64`
- **Source & Windows Installer**: https://github.com/giantstriker/LumiNoxe

---

## 1. Recommended: One-Line Deployment (`install-server.sh`)

Automatically detects your server's public IPv4, generates a random `TURN_PASS`, starts the single container, and verifies `/lp-api/health`:

```bash
# Minimal (default ports & auto-detected public IPv4)
curl -fsSL https://raw.githubusercontent.com/giantstriker/LumiNoxe/main/install-server.sh | sudo bash

# Custom ports, WebRTC UDP relay range & concurrency limit
curl -fsSL https://raw.githubusercontent.com/giantstriker/LumiNoxe/main/install-server.sh \
  | sudo bash -s -- \
    --host 1.2.3.4 \
    --hub-port 18000 \
    --turn-port 43478 \
    --relay-range 49160-49200 \
    --max-streams 1
```

### Script Options

| Flag | Default | Description |
| --- | --- | --- |
| `--host <IP>` | Auto-detected | Public IPv4 of this server (`PUBLIC_HOST`) for `coturn` |
| `--hub-port <PORT>` | `18000` | Local upstream port for host Nginx `proxy_pass` |
| `--hub-bind <IP>` | `127.0.0.1` | Hub bind IP (keep loopback behind HTTPS Nginx) |
| `--turn-port <PORT>` | `43478` | `coturn` listening port (open `TCP + UDP` in firewall) |
| `--relay-range <MIN-MAX>` | `49160-49200` | WebRTC UDP relay port range (e.g. `50000-50060`, open `UDP`) |
| `--turn-pass <PASS>` | Random 24-char | Internal `coturn` password (auto-synced to clients) |
| `--max-streams <N>` | `1` | Max concurrent streams per account (new stream preempts old; `0` = unlimited) |
| `--no-coturn` | Enabled | Disable built-in `coturn` (pair with `--turn-host` for external TURN) |
| `--dir <PATH>` | `/opt/luminoxe-server` | Server installation directory |
| `--mirror <PREFIX>` | None | Optional GitHub download mirror prefix |
| `--upgrade` | Off | Update code & rebuild container while preserving existing `.env` & data |

---

## 2. Direct Image Run (`docker run`)

Pull and run the prebuilt multi-arch image directly without building locally:

```bash
docker run -d \
  --name luminoxe \
  --restart unless-stopped \
  --network host \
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

### Key Environment Variables

- `PUBLIC_HOST` (**required**): Server public IPv4 (no `http://`, no port, not private LAN IP).
- `TURN_PASS` (**required**): Internal `coturn` password (use a random strong secret).
- `HUB_LISTEN_HOST` / `HUB_LISTEN_PORT`: Gateway listen address & port (default `127.0.0.1:18000` for host Nginx).
- `TURN_PORT` / `TURN_MIN_PORT` / `TURN_MAX_PORT`: `coturn` listening port and UDP relay range (must match cloud firewall rules).
- `MAX_STREAMS_PER_USER`: Max concurrent streams per account (default `1`; newer streams automatically close older sessions).
- `ENABLE_COTURN`: Default `true`; set `false` to disable built-in `coturn`.
- `--network host` is required for `coturn` UDP relay ports; `-v luminoxe-data:/data` persists users, invites, and nodes.

---

## 3. Finish Setup in 3 Steps

1. **Open cloud firewall ports**: `443/tcp` (Nginx HTTPS), `43478/tcp+udp` (`TURN_PORT`), and `49160-49200/udp` (`relay-range`).
2. **Configure host Nginx**: Reverse-proxy your HTTPS domain to `http://127.0.0.1:18000` with WebSocket pass-through (see [`server/nginx-existing-example.conf`](https://github.com/giantstriker/LumiNoxe/blob/main/server/nginx-existing-example.conf)).
3. **Initialize admin & connect PC**: Visit `https://<your-domain>/setup` to create the admin account, then install `LumiNoxe-Setup.exe` from [GitHub Releases](https://github.com/giantstriker/LumiNoxe/releases).

---

## License

Licensed under **GPL-3.0-or-later**. See the [GitHub Repository](https://github.com/giantstriker/LumiNoxe) for full source code, Windows installer releases, and third-party attributions (`LICENSE`, `NOTICE`, `THIRD_PARTY_LICENSES.md`).
