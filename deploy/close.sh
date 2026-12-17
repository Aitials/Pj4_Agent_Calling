#!/usr/bin/env bash
# 一键停止（Docker Compose）：移除容器和网络，保留数据卷，不删除数据
# 用法：bash close.sh
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

ENV_FILE="env/.env"
if [ ! -f "$ENV_FILE" ]; then
  echo "[错误] 未找到 $DIR/$ENV_FILE"
  exit 1
fi

command -v docker >/dev/null 2>&1 || { echo "[错误] 未安装 docker"; exit 1; }

echo "[1/1] 停止并移除容器（保留数据卷）..."
docker compose --env-file "$ENV_FILE" down --remove-orphans

echo "[完成] 服务已停止。数据卷已保留，下次执行 bash start.sh 即可恢复。"
echo "      注意：不要手动执行 docker compose down -v（-v 会删除数据库数据）"
