#!/usr/bin/env bash
# ==============================================================================
# LumiNoxe Server One-Line Installer & Upgrader
# LumiNoxe 服务端一键部署与升级脚本
#
# Example / 用法示例:
#   curl -fsSL https://raw.githubusercontent.com/giantstriker/LumiNoxe/main/install-server.sh \
#     | sudo bash -s -- --host 1.2.3.4 --hub-port 18000 --turn-port 43478 --relay-range 49160-49200
# ==============================================================================
set -euo pipefail

REPO="giantstriker/LumiNoxe"
VERSION="latest"
MIRROR=""
INSTALL_DIR="/opt/luminoxe-server"
PUBLIC_HOST=""
TURN_HOST=""
HUB_PORT="18000"
HUB_BIND_IP="127.0.0.1"
ENABLE_COTURN="true"
TURN_PORT="43478"
TURN_MIN_PORT="49160"
TURN_MAX_PORT="49200"
TURN_USER="luminoxe"
TURN_PASS=""
MAX_STREAMS="1"
PORTAL_TITLE="LumiNoxe 私有云串流中心"
UPGRADE_MODE="false"

# Track explicitly passed flags so --upgrade preserves untouched .env values
SET_HOST=0; SET_HUB_PORT=0; SET_HUB_BIND=0; SET_TURN_PORT=0; SET_RELAY=0
SET_TURN_USER=0; SET_TURN_PASS=0; SET_TURN_HOST=0; SET_COTURN=0
SET_MAX_STREAMS=0; SET_TITLE=0

usage() {
  cat <<'EOF'
LumiNoxe Server One-Line Installer / 服务端一键部署脚本

Usage / 用法:
  curl -fsSL https://raw.githubusercontent.com/giantstriker/LumiNoxe/main/install-server.sh | sudo bash -s -- [OPTIONS]

Options / 参数说明:
  --host <IP>              Public IPv4 of this server (auto-detected if omitted)
                           云服务器公网 IPv4（留空则自动探测）
  --hub-port <PORT>        Local reverse-proxy port (default: 18000)
                           宿主机反代端口（默认: 18000）
  --hub-bind <IP>          Hub listen IP (default: 127.0.0.1)
                           Hub 监听地址（默认: 127.0.0.1）
  --turn-port <PORT>       coturn listening port TCP+UDP (default: 43478)
                           coturn 监听端口（默认: 43478）
  --relay-range <MIN-MAX>  coturn UDP relay port range (default: 49160-49200)
                           WebRTC 中继 UDP 端口段（默认: 49160-49200）
  --turn-pass <PASS>       coturn password (auto-generated if omitted)
                           coturn 密码（留空则自动随机生成）
  --turn-user <USER>       coturn username (default: luminoxe)
                           coturn 用户名（默认: luminoxe）
  --turn-host <HOST>       External TURN host override (optional)
                           外部独立 TURN 地址（可选）
  --no-coturn              Disable built-in coturn container process
                           关闭内置 coturn
  --max-streams <N>        Max concurrent streams per account (default: 1, 0=unlimited)
                           单账号最大并发串流数（默认: 1，0 表示不限）
  --title <TEXT>           Web portal display title / 门户网页标题
  --dir <PATH>             Install directory (default: /opt/luminoxe-server)
                           安装目录（默认: /opt/luminoxe-server）
  --version <TAG>          Release tag (e.g. v1.0.0) or "latest" / "main"
                           指定版本标签（默认: latest）
  --mirror <URL_PREFIX>    Optional GitHub download mirror prefix (e.g. https://gh-proxy.com/)
                           可选 GitHub 加速前缀
  --repo <OWNER/REPO>      GitHub repository (default: giantstriker/LumiNoxe)
  --upgrade                Keep existing .env settings and only update code & container
                           升级模式：保留现有 .env 配置，仅更新代码并重建容器
  -h, --help               Show this help / 显示帮助
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --host)         PUBLIC_HOST="$2"; SET_HOST=1; shift 2 ;;
    --hub-port)     HUB_PORT="$2"; SET_HUB_PORT=1; shift 2 ;;
    --hub-bind)     HUB_BIND_IP="$2"; SET_HUB_BIND=1; shift 2 ;;
    --turn-port)    TURN_PORT="$2"; SET_TURN_PORT=1; shift 2 ;;
    --relay-range)
      if [[ ! "$2" =~ ^([0-9]+)-([0-9]+)$ ]]; then
        echo "[ERROR] Invalid --relay-range '$2'. Expected format: MIN-MAX (e.g. 49160-49200)" >&2
        exit 1
      fi
      TURN_MIN_PORT="${BASH_REMATCH[1]}"
      TURN_MAX_PORT="${BASH_REMATCH[2]}"
      SET_RELAY=1
      shift 2
      ;;
    --turn-pass)    TURN_PASS="$2"; SET_TURN_PASS=1; shift 2 ;;
    --turn-user)    TURN_USER="$2"; SET_TURN_USER=1; shift 2 ;;
    --turn-host)    TURN_HOST="$2"; SET_TURN_HOST=1; shift 2 ;;
    --no-coturn)    ENABLE_COTURN="false"; SET_COTURN=1; shift ;;
    --max-streams)  MAX_STREAMS="$2"; SET_MAX_STREAMS=1; shift 2 ;;
    --title)        PORTAL_TITLE="$2"; SET_TITLE=1; shift 2 ;;
    --dir)          INSTALL_DIR="$2"; shift 2 ;;
    --version)      VERSION="$2"; shift 2 ;;
    --mirror)       MIRROR="${2%/}/"; shift 2 ;;
    --repo)         REPO="$2"; shift 2 ;;
    --upgrade)      UPGRADE_MODE="true"; shift ;;
    -h|--help)      usage; exit 0 ;;
    *)
      echo "[ERROR] Unknown option: $1 (use --help for usage)" >&2
      exit 1
      ;;
  esac
done

validate_port() {
  local name="$1" val="$2"
  if [[ ! "$val" =~ ^[0-9]+$ ]] || (( val < 1 || val > 65535 )); then
    echo "[ERROR] Invalid port for $name: $val" >&2
    exit 1
  fi
}

validate_port "--hub-port" "$HUB_PORT"
validate_port "--turn-port" "$TURN_PORT"
validate_port "--relay-range min" "$TURN_MIN_PORT"
validate_port "--relay-range max" "$TURN_MAX_PORT"
if (( TURN_MIN_PORT >= TURN_MAX_PORT )); then
  echo "[ERROR] --relay-range min ($TURN_MIN_PORT) must be less than max ($TURN_MAX_PORT)" >&2
  exit 1
fi
if [[ ! "$MAX_STREAMS" =~ ^[0-9]+$ ]]; then
  echo "[ERROR] Invalid --max-streams: $MAX_STREAMS" >&2
  exit 1
fi

# 1. Check Docker & Docker Compose
if ! command -v docker >/dev/null 2>&1; then
  echo "[ERROR] Docker is not installed. Install Docker first: https://docs.docker.com/engine/install/" >&2
  exit 1
fi
if ! docker compose version >/dev/null 2>&1; then
  echo "[ERROR] 'docker compose' plugin is required (Docker Compose v2)." >&2
  exit 1
fi

# 2. Download clean server package (Release tarball first, fallback to main branch archive)
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

download_url() {
  local url="$1" dest="$2"
  local full="${MIRROR}${url}"
  curl -fsSL --retry 2 --connect-timeout 15 -o "$dest" "$full"
}

echo "==> [1/4] Downloading LumiNoxe Server ($REPO @ $VERSION)..."
mkdir -p "$INSTALL_DIR"
FETCHED=0

if [[ "$VERSION" != "main" ]]; then
  REL_TAR_URL=""
  if [[ "$VERSION" == "latest" ]]; then
    API_JSON="$(curl -fsSL --connect-timeout 10 "https://api.github.com/repos/${REPO}/releases/latest" 2>/dev/null || true)"
    REL_TAR_URL="$(printf '%s' "$API_JSON" | grep -oE 'https://github\.com/[^"]+LumiNoxe-Server-[^"]+\.tar\.gz' | head -n1 || true)"
  else
    REL_TAR_URL="https://github.com/${REPO}/releases/download/${VERSION}/LumiNoxe-Server-${VERSION}.tar.gz"
  fi
  if [[ -n "$REL_TAR_URL" ]] && download_url "$REL_TAR_URL" "$TMP_DIR/server.tar.gz" 2>/dev/null; then
    tar -xzf "$TMP_DIR/server.tar.gz" -C "$TMP_DIR"
    if [[ -d "$TMP_DIR/luminoxe-server" ]]; then
      cp -a "$TMP_DIR/luminoxe-server/." "$INSTALL_DIR/"
      FETCHED=1
      echo "    Downloaded release bundle: $(basename "$REL_TAR_URL")"
    fi
  fi
fi

if [[ "$FETCHED" -eq 0 ]]; then
  REF_BRANCH="main"
  [[ "$VERSION" != "latest" && "$VERSION" != "main" ]] && REF_BRANCH="$VERSION"
  SRC_URL="https://github.com/${REPO}/archive/refs/heads/${REF_BRANCH}.tar.gz"
  if ! download_url "$SRC_URL" "$TMP_DIR/repo.tar.gz" 2>/dev/null; then
    SRC_URL="https://github.com/${REPO}/archive/refs/tags/${REF_BRANCH}.tar.gz"
    download_url "$SRC_URL" "$TMP_DIR/repo.tar.gz"
  fi
  tar -xzf "$TMP_DIR/repo.tar.gz" -C "$TMP_DIR"
  EXTRACTED_SRV="$(find "$TMP_DIR" -maxdepth 2 -type d -name server | head -n1)"
  if [[ -z "$EXTRACTED_SRV" ]]; then
    echo "[ERROR] Could not locate server/ directory inside downloaded archive." >&2
    exit 1
  fi
  cp -a "$EXTRACTED_SRV/." "$INSTALL_DIR/"
  echo "    Extracted server/ from repository archive ($REF_BRANCH)"
fi

chmod +x "$INSTALL_DIR/init.sh" 2>/dev/null || true

# 3. Load existing .env (if present) and apply CLI overrides
ENV_FILE="$INSTALL_DIR/.env"
get_env_val() {
  local key="$1"
  [[ -f "$ENV_FILE" ]] || return 0
  grep -E "^${key}=" "$ENV_FILE" | tail -n1 | cut -d'=' -f2- || true
}

OLD_HOST="$(get_env_val PUBLIC_HOST)"
OLD_TURN_PASS="$(get_env_val TURN_PASS)"
OLD_SESSION_SECRET="$(get_env_val SESSION_SECRET)"

if [[ "$UPGRADE_MODE" == "true" && -f "$ENV_FILE" ]]; then
  [[ "$SET_HOST" -eq 0 && -n "$OLD_HOST" ]] && PUBLIC_HOST="$OLD_HOST"
  [[ "$SET_HUB_PORT" -eq 0 ]] && v="$(get_env_val HUB_PORT)" && [[ -n "$v" ]] && HUB_PORT="$v"
  [[ "$SET_HUB_BIND" -eq 0 ]] && v="$(get_env_val HUB_BIND_IP)" && [[ -n "$v" ]] && HUB_BIND_IP="$v"
  [[ "$SET_TURN_PORT" -eq 0 ]] && v="$(get_env_val TURN_PORT)" && [[ -n "$v" ]] && TURN_PORT="$v"
  if [[ "$SET_RELAY" -eq 0 ]]; then
    v1="$(get_env_val TURN_MIN_PORT)"; v2="$(get_env_val TURN_MAX_PORT)"
    [[ -n "$v1" ]] && TURN_MIN_PORT="$v1"
    [[ -n "$v2" ]] && TURN_MAX_PORT="$v2"
  fi
  [[ "$SET_TURN_USER" -eq 0 ]] && v="$(get_env_val TURN_USER)" && [[ -n "$v" ]] && TURN_USER="$v"
  [[ "$SET_TURN_HOST" -eq 0 ]] && v="$(get_env_val TURN_HOST)" && [[ -n "$v" ]] && TURN_HOST="$v"
  [[ "$SET_COTURN" -eq 0 ]] && v="$(get_env_val ENABLE_COTURN)" && [[ -n "$v" ]] && ENABLE_COTURN="$v"
  [[ "$SET_MAX_STREAMS" -eq 0 ]] && v="$(get_env_val MAX_STREAMS_PER_USER)" && [[ -n "$v" ]] && MAX_STREAMS="$v"
  [[ "$SET_TITLE" -eq 0 ]] && v="$(get_env_val PORTAL_TITLE)" && [[ -n "$v" ]] && PORTAL_TITLE="$v"
fi

if [[ -z "$PUBLIC_HOST" ]]; then
  if [[ -n "$OLD_HOST" && "$OLD_HOST" != "1.2.3.4" ]]; then
    PUBLIC_HOST="$OLD_HOST"
  else
    echo "==> [2/4] Auto-detecting server public IPv4..."
    for probe in "https://api.ipify.org" "https://ifconfig.me/ip" "https://ip.sb"; do
      cand="$(curl -4fsSL --connect-timeout 4 "$probe" 2>/dev/null | tr -d '[:space:]' || true)"
      if [[ "$cand" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
        PUBLIC_HOST="$cand"
        break
      fi
    done
  fi
fi

if [[ -z "$PUBLIC_HOST" ]]; then
  echo "[ERROR] Failed to auto-detect public IPv4. Please pass --host <YOUR_PUBLIC_IP>." >&2
  exit 1
fi

if [[ -z "$TURN_PASS" ]]; then
  if [[ -n "$OLD_TURN_PASS" && "$OLD_TURN_PASS" != "CHANGE_ME_TURN_PASS" ]]; then
    TURN_PASS="$OLD_TURN_PASS"
  else
    TURN_PASS="$(tr -dc 'A-Za-z0-9' </dev/urandom | head -c 24 || openssl rand -hex 12)"
  fi
fi

echo "==> [3/4] Writing $ENV_FILE..."
cat > "$ENV_FILE" <<EOF
# Generated by LumiNoxe install-server.sh
PUBLIC_HOST=${PUBLIC_HOST}
TURN_PASS=${TURN_PASS}
PORTAL_TITLE=${PORTAL_TITLE}
MAX_STREAMS_PER_USER=${MAX_STREAMS}
SESSION_SECRET=${OLD_SESSION_SECRET}
HUB_PORT=${HUB_PORT}
HUB_BIND_IP=${HUB_BIND_IP}
ENABLE_COTURN=${ENABLE_COTURN}
$( [[ -n "$TURN_HOST" ]] && echo "TURN_HOST=${TURN_HOST}" || echo "# TURN_HOST=" )
TURN_PORT=${TURN_PORT}
TURN_USER=${TURN_USER}
TURN_REALM=luminoxe
TURN_MIN_PORT=${TURN_MIN_PORT}
TURN_MAX_PORT=${TURN_MAX_PORT}
EOF
chmod 600 "$ENV_FILE"

# 4. Build & start single container `luminoxe`
echo "==> [4/4] Building & starting single Docker container (luminoxe)..."
cd "$INSTALL_DIR"
docker compose up -d --build

HEALTH_URL="http://${HUB_BIND_IP}:${HUB_PORT}/lp-api/health"
[[ "$HUB_BIND_IP" == "0.0.0.0" ]] && HEALTH_URL="http://127.0.0.1:${HUB_PORT}/lp-api/health"

READY=0
for _ in $(seq 1 15); do
  if curl -fsS "$HEALTH_URL" >/dev/null 2>&1; then
    READY=1
    break
  fi
  sleep 1
done

echo ""
echo "======================================================================"
if [[ "$READY" -eq 1 ]]; then
  echo "  LumiNoxe Server is UP and healthy!"
  echo "  Health: $(curl -fsS "$HEALTH_URL")"
else
  echo "  Container started, health check still warming up. Check logs:"
  echo "  docker logs -f luminoxe"
fi
echo "----------------------------------------------------------------------"
echo "  Install Dir  : ${INSTALL_DIR}"
echo "  Public IP    : ${PUBLIC_HOST}"
echo "  Hub Upstream : http://${HUB_BIND_IP}:${HUB_PORT}  (for Nginx proxy_pass)"
if [[ "$ENABLE_COTURN" == "true" ]]; then
  echo "  coturn Port  : ${TURN_PORT}/tcp + ${TURN_PORT}/udp"
  echo "  Relay Range  : ${TURN_MIN_PORT}-${TURN_MAX_PORT}/udp"
fi
echo "  Max Streams  : ${MAX_STREAMS} per account (0 = unlimited)"
echo "----------------------------------------------------------------------"
echo "  Next Steps / 下一步:"
echo "  1. Open cloud firewall: 443/tcp (Nginx HTTPS), ${TURN_PORT}/tcp+udp, ${TURN_MIN_PORT}-${TURN_MAX_PORT}/udp"
echo "  2. Point your Nginx site to http://${HUB_BIND_IP}:${HUB_PORT} (see ${INSTALL_DIR}/nginx-existing-example.conf)"
echo "  3. Visit https://<your-domain>/setup to create the admin account."
echo "======================================================================"
