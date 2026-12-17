#!/usr/bin/env bash
# 一键启动（Docker Compose）
# 用法：bash start.sh
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

ENV_FILE="env/.env"
if [ ! -f "$ENV_FILE" ]; then
  echo "[错误] 未找到 $DIR/$ENV_FILE，请先准备配置文件"
  exit 1
fi

command -v docker >/dev/null 2>&1 || { echo "[错误] 未安装 docker"; exit 1; }
docker info >/dev/null 2>&1 || { echo "[错误] Docker daemon 未运行或当前用户无权限（需加入 docker 组）"; exit 1; }
docker compose version >/dev/null 2>&1 || { echo "[错误] docker compose 不可用"; exit 1; }

APP_TAG="${APP_TAG:-v1.0.0}"
if ! docker image inspect "aicc-app:${APP_TAG}" >/dev/null 2>&1; then
  shopt -s nullglob
  IMAGES=(images/*.tar.gz images/*.tar)
  if [ ${#IMAGES[@]} -gt 0 ]; then
    echo "[提示] 未检测到业务镜像，先导入 images/ 下的离线镜像..."
    for f in "${IMAGES[@]}"; do
      echo "  loading $f ..."
      docker load -i "$f" >/dev/null
    done
  fi
fi

echo "[1/2] 启动容器（init-db 会自动建表，不插入测试数据）..."
docker compose --env-file "$ENV_FILE" up -d --remove-orphans

# 重建 api 后 nginx 可能缓存旧 upstream IP，主动重启一次避免 502
docker compose --env-file "$ENV_FILE" restart nginx >/dev/null 2>&1 || true

echo "[2/2] 等待 API 健康检查..."
PORT="${PUBLIC_PORT:-80}"
ENV_PORT="$(grep -E '^PUBLIC_PORT=' "$ENV_FILE" | tail -n 1 | cut -d= -f2- | tr -d '[:space:]' || true)"
if [ -n "${ENV_PORT}" ]; then PORT="$ENV_PORT"; fi

OK=0
for _ in $(seq 1 60); do
  if curl -fsS --max-time 3 "http://127.0.0.1:${PORT}/api/health" >/dev/null 2>&1; then
    OK=1
    break
  fi
  sleep 2
done

if [ "$OK" != "1" ]; then
  echo "[警告] API 健康检查未通过，请排查："
  echo "  docker compose --env-file env/.env ps"
  echo "  docker compose --env-file env/.env logs --tail=100 api"
  exit 1
fi

echo "[完成] 系统已启动：http://<服务器IP>:${PORT}/"
docker compose --env-file "$ENV_FILE" ps
