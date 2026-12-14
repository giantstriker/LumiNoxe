#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

rand_hex() {
  if command -v openssl >/dev/null 2>&1; then
    openssl rand -hex "$1"
  else
    head -c "$1" /dev/urandom | od -An -tx1 | tr -d ' \n'
  fi
}

if [ ! -f .env ]; then
  echo "=== LumiNoxe-Server 首次安装向导 ==="
  PUBLIC_HOST=""
  while [ -z "${PUBLIC_HOST}" ]; do
    read -rp "请输入云服务器公网 IP (PUBLIC_HOST): " PUBLIC_HOST
  done

  TURN_PASS="$(rand_hex 12)"
  SESSION_SECRET="$(rand_hex 32)"

  cp .env.example .env
  sed -i "s|^PUBLIC_HOST=.*|PUBLIC_HOST=${PUBLIC_HOST}|" .env
  sed -i "s|^TURN_PASS=.*|TURN_PASS=${TURN_PASS}|" .env
  sed -i "s|^SESSION_SECRET=.*|SESSION_SECRET=${SESSION_SECRET}|" .env

  echo ""
  echo "已生成 .env（不含管理员密码与接入密钥，零明文存储）。"
  echo ""
fi

echo "清理旧容器并启动单容器版 LumiNoxe-Server（luminoxe = hub + coturn，网关监听 127.0.0.1:18000）..."
docker compose down --remove-orphans || true
DOCKER_BUILDKIT=0 docker compose up -d --build --force-recreate

echo ""
echo "部署完成！请完成以下步骤："
echo "  1. 宿主机 Nginx 将域名反代到 http://127.0.0.1:18000（参考 nginx-existing-example.conf）"
echo "  2. 防火墙/安全组已放行: TCP 80/443 + TCP/UDP 43478（若 .env 改了 TURN_PORT 则放行对应端口）+ UDP 49160-49200"
echo "  3. 首次安装请立即用浏览器打开 https://你的域名/setup 手动设置管理员账号与密码！"
echo "     （创建完成后 /setup 自动永久关闭，管理员后台入口为 https://你的域名/admin）"
