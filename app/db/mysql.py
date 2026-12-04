"""公共数据库连接：所有 Repository 共用的 MySQL 连接工厂。

不包含任何行业档案逻辑，避免公共层依赖企业适配器。
"""

from __future__ import annotations

from typing import Any

import pymysql
from pymysql.cursors import DictCursor

from app.core.config import get_env


class DatabaseError(RuntimeError):
    """数据库不可用（连接失败 / 表不存在 / 配置缺失）。"""


def connection_config(database: str | None = None) -> dict[str, Any]:
    password = get_env("MYSQL_PASSWORD")
    if not password:
        raise DatabaseError("缺少 MYSQL_PASSWORD，请在 .env 中配置 MySQL 连接信息")
    return {
        "host": get_env("MYSQL_HOST", "127.0.0.1").strip(),
        "port": int(get_env("MYSQL_PORT", "3306").strip() or 3306),
        "user": get_env("MYSQL_USER", "root").strip(),
        "password": password,
        "database": database or get_env("MYSQL_DATABASE").strip(),
        "charset": "utf8mb4",
        "connect_timeout": 8,
        "cursorclass": DictCursor,
    }


def connect(database: str | None = None):
    """建立数据库连接，配置缺失或连接失败时抛 DatabaseError。"""
    try:
        return pymysql.connect(**connection_config(database))
    except pymysql.MySQLError as exc:
        raise DatabaseError(f"数据库连接失败：{exc}") from exc
