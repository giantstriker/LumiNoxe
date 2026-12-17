# LumiNoxe Single-Container Server Image (Python 3.12 + aiohttp hub + coturn STUN/TURN)
# LumiNoxe 服务端单容器镜像（Python 3.12 + aiohttp 网关 + coturn STUN/TURN 中继）
# Most users do NOT need to edit this file; adjust runtime settings in `server/.env` or `docker-compose.yml`.
# 一般用户无需修改本文件；运行期参数请通过 server/.env 或 docker-compose.yml 调整。
FROM python:3.12-slim

# [DO NOT EDIT / 不要改] Fixed application directory inside the container. / 容器内固定工作目录。
WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# Install upstream `coturn` (BSD-3-Clause) as the built-in WebRTC STUN/TURN relay.
# Override mirror via `--build-arg APT_MIRROR=deb.debian.org` if desired (auto-falls back to official Debian mirror).
# 安装上游 coturn（BSD-3-Clause）作为内置 WebRTC STUN/TURN 中继；支持 --build-arg APT_MIRROR 切换源并自动回退官方源。
ARG APT_MIRROR=mirrors.tuna.tsinghua.edu.cn
RUN (sed -i "s|deb.debian.org|${APT_MIRROR}|g" /etc/apt/sources.list.d/debian.sources 2>/dev/null || true) \
    && (apt-get update && apt-get install -y --no-install-recommends coturn \
        || (sed -i "s|${APT_MIRROR}|deb.debian.org|g" /etc/apt/sources.list.d/debian.sources 2>/dev/null || true; \
            apt-get update && apt-get install -y --no-install-recommends coturn)) \
    && rm -rf /var/lib/apt/lists/*

# Install server Python dependencies (aiohttp). / 安装服务端 Python 依赖（aiohttp）。
COPY hub/requirements.txt ./
RUN pip install --no-cache-dir -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt \
    || pip install --no-cache-dir -r requirements.txt

# Copy server code and offline CIDR table (web overlays are modular and client-hosted; persistent state lives in mounted `/data`).
# 拷贝服务端代码与离线网段表（前端模块包已完全下沉至客户端并支持同账号互传；持久化数据存放在运行期挂载的 /data 目录）。
COPY hub/app.py hub/storage.py hub/templates.py hub/i18n.py hub/captcha.py hub/cn_cidrs.bin ./
COPY entrypoint.py ./

# Supervise both `coturn` and `hub` with [coturn] / [hub] log prefixes.
# 由 entrypoint.py 同时托管 coturn 与 hub，日志分别带 [coturn] / [hub] 前缀。
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"HUB_LISTEN_PORT\", \"18000\")}/lp-api/health', timeout=3)" || exit 1

CMD ["python", "entrypoint.py"]
