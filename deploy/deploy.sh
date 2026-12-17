#!/usr/bin/env bash
# 一键部署脚本：导入离线镜像 → 启动全部容器（含 init-db 初始化）→ 等待 API 健康检查
# 用法：bash deploy.sh
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

ENV_FILE="env/.env"
if [ ! -f "$ENV_FILE" ]; then
  echo "[错误] 未找到 $DIR/$ENV_FILE"
  echo "请先执行：cp env/.env.example env/.env，并填写真实生产配置后再运行。"
  exit 1
fi

command -v docker >/dev/null 2>&1 || { echo "[错误] 未安装 docker"; exit 1; }
docker info >/dev/null 2>&1 || { echo "[错误] Docker daemon 未运行或当前用户无权限（需加入 docker 组）"; exit 1; }
docker compose version >/dev/null 2>&1 || { echo "[错误] docker compose 不可用"; exit 1; }

shopt -s nullglob
IMAGES=(images/*.tar.gz images/*.tar)
if [ ${#IMAGES[@]} -eq 0 ]; then
  echo "[错误] images/ 下未找到离线镜像包"
  exit 1
fi

echo "[1/4] 导入离线镜像..."
for f in "${IMAGES[@]}"; do
  echo "  loading $f ..."
  docker load -i "$f" >/dev/null
done

echo "[2/4] 校验 compose 配置..."
docker compose --env-file "$ENV_FILE" config >/dev/null

echo "[3/4] 启动容器（init-db 会自动建表，不插入测试数据）..."
docker compose --env-file "$ENV_FILE" up -d --remove-orphans

PORT="${PUBLIC_PORT:-80}"
if [ -f "$ENV_FILE" ]; then
  ENV_PORT="$(grep -E '^PUBLIC_PORT=' "$ENV_FILE" | tail -n 1 | cut -d= -f2- | tr -d '[:space:]' || true)"
  if [ -n "${ENV_PORT}" ]; then PORT="$ENV_PORT"; fi
fi

echo "[4/4] 等待 API 健康检查（http://127.0.0.1:${PORT}/api/health）..."
OK=0
for _ in $(seq 1 60); do
  if curl -fsS --max-time 3 "http://127.0.0.1:${PORT}/api/health" >/dev/null 2>&1; then
    OK=1
    break
  fi
  sleep 2
done

if [ "$OK" != "1" ]; then
  echo "[失败] API 健康检查超时，请排查："
  echo "  docker compose --env-file env/.env ps"
  echo "  docker compose --env-file env/.env logs --tail=120 api init-db"
  exit 1
fi

echo "[完成] 服务已启动，访问：http://<服务器IP>:${PORT}/"
docker compose --env-file "$ENV_FILE" ps
