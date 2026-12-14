#!/usr/bin/env bash
# 全局初始化：虚拟环境 + 依赖 + MySQL 建表校验（不插测试数据）+ PostgreSQL 建库
set -euo pipefail
cd "$(dirname "$0")"

echo "=========================================="
echo "  Agent Calling 全局初始化"
echo "=========================================="

# ===== 0. .env 检查 =====
if [ ! -f .env ]; then
  if [ -f .env.example ]; then
    cp .env.example .env
    echo "[提示] 未找到 .env，已从 .env.example 生成。"
    echo "       请先填写 MYSQL_PASSWORD / PG_PASSWORD / LLM_API_KEY 等必填项，再重新运行本脚本。"
    exit 1
  fi
  echo "[错误] 缺少 .env 与 .env.example，无法初始化。"
  exit 1
fi

# ===== 1. 虚拟环境 =====
if [ ! -x ".venv/bin/python" ]; then
  echo "[1/5] 创建虚拟环境 .venv ..."
  "${PYTHON_BIN:-python3}" -m venv .venv
else
  echo "[1/5] 虚拟环境已存在，跳过创建。"
fi
PY=".venv/bin/python"

# ===== 2. 安装依赖 =====
echo "[2/5] 安装依赖 requirements.txt ..."
"$PY" -m pip install --upgrade pip -q
"$PY" -m pip install -r requirements.txt

# ===== 3. MySQL 业务库：仅建表 + 校验，不插测试数据 =====
echo
echo "[3/5] 初始化 MySQL 业务库（仅建表校验，不插入测试数据）..."
"$PY" back/sql/000_init_db.py

# ===== 4. PostgreSQL 记忆库 =====
echo
echo "[4/5] 初始化 PostgreSQL 记忆库 ..."
"$PY" back/scripts/init_memory_db.py

# ===== 5. 完成 =====
echo
echo "[5/5] 初始化完成。"
echo "  启动全部进程：./start.sh（渠道由 .env 的 CHANNEL 决定）"
echo "  停止全部进程：./close.sh"
