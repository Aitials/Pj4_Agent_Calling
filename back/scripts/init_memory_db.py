"""创建 Agent 记忆库（PostgreSQL），只建库不建表。

checkpoint 表与 schema 由程序启动时自动创建（见 app/repositories/memory.py）。
本脚本用于根级初始化：确保 PG_DATABASE 指向的库存在，避免首次启动时报库不存在。

用法：
    python scripts/init_memory_db.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import psycopg  # noqa: E402

from app.core.config import get_env  # noqa: E402

DEFAULT_DB = "agent_calling_memory"


def main() -> int:
    host = get_env("PG_HOST", "127.0.0.1").strip() or "127.0.0.1"
    port = int(get_env("PG_PORT", "5432").strip() or 5432)
    user = get_env("PG_USER", "postgres").strip() or "postgres"
    password = get_env("PG_PASSWORD")
    target = get_env("PG_DATABASE", DEFAULT_DB).strip() or DEFAULT_DB

    if not password:
        print("缺少 PG_PASSWORD，请在 .env 中配置后再执行")
        return 1
    if not re.fullmatch(r"[A-Za-z0-9_]+", target):
        print(f"库名不合法：{target!r}，只允许字母、数字和下划线")
        return 1

    print(f"=== 初始化记忆库 {target}（PostgreSQL {host}:{port}） ===")
    try:
        # 连维护库 postgres，目标库不存在时创建
        with psycopg.connect(
            host=host,
            port=port,
            user=user,
            password=password,
            dbname="postgres",
            autocommit=True,
            connect_timeout=8,
        ) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (target,))
                if cur.fetchone():
                    print(f"[跳过] 记忆库 {target} 已存在")
                else:
                    cur.execute(f'CREATE DATABASE "{target}"')
                    print(f"  + 已创建记忆库 {target}")
        print("[完成] checkpoint 表与 schema 由程序首次启动时自动创建")
        return 0
    except psycopg.Error as exc:
        print(f"[失败] {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
