"""v3.6：企微本地成员表 + 派单寻址列 + 通知出站队列（可重复执行）。

背景（2026-12-01 实测）：
    机器人收发的 ID 都是 `wot...` 形态（回调的 from.userid、WS send_message 的
    chatid、CLI 待办的参与人，三者同一个 ID 空间）。明文工号只在自建应用/后台
    通讯录出现，而当前既没有自建应用凭证，也没有机器人通讯录权限。
    因此改为「首次对话采集 wot ID 落库」，与飞书 `feishu_user` 同构。

本迁移做三件事：
    1. 新建 `wecom_user`：wot ID 为主键，可选明文工号，首次对话 upsert；
    2. `person`（原 sales_assignee）增加 `wecom_open_id`：派单轮转按它取人；
    3. 新建 `wecom_notify_outbox`：分析进程（无长连接）投递撤回提醒等
       零散消息，由 run_wecom 的通知 worker 代发。

用法：
    .venv\\Scripts\\python.exe sql\\035_create_wecom_user.py
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import pymysql  # noqa: E402

from app.core.config import get_env  # noqa: E402

USER_TABLE = "wecom_user"
OUTBOX_TABLE = "wecom_notify_outbox"
SALES_TABLE = "person"

USER_DDL = f"""
CREATE TABLE IF NOT EXISTS `{USER_TABLE}` (
  `open_user_id` VARCHAR(128) NOT NULL                COMMENT '机器人维度用户 ID（wot...），收发消息都用它',
  `person_id`    BIGINT UNSIGNED DEFAULT NULL         COMMENT '人员主表 person.id',
  `userid`       VARCHAR(64)  DEFAULT NULL            COMMENT '明文工号，未配置自建应用时为空',
  `name`         VARCHAR(64)  DEFAULT NULL            COMMENT '姓名（有则记录）',
  `source`       VARCHAR(16)  NOT NULL DEFAULT 'callback' COMMENT '来源：callback 首次对话 / manual 手工维护',
  `first_seen_at` DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '首次采集时间',
  `last_seen_at`  DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '最近一次对话时间',
  `created_at`   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at`   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
                              ON UPDATE CURRENT_TIMESTAMP,

  PRIMARY KEY (`open_user_id`),
  KEY `idx_userid` (`userid`),
  KEY `idx_name` (`name`),
  KEY `idx_person_id` (`person_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='企业微信成员本地缓存（机器人维度 ID）'
"""

OUTBOX_DDL = f"""
CREATE TABLE IF NOT EXISTS `{OUTBOX_TABLE}` (
  `id`           BIGINT       NOT NULL AUTO_INCREMENT,
  `open_user_id` VARCHAR(128) NOT NULL                COMMENT '接收人 wot ID',
  `content`      TEXT         NOT NULL                COMMENT 'Markdown 正文',
  `status`       VARCHAR(16)  NOT NULL DEFAULT 'PENDING' COMMENT 'PENDING/SENDING/SENT/FAILED',
  `retry_count`  INT          NOT NULL DEFAULT 0,
  `error_msg`    VARCHAR(512) DEFAULT NULL,
  `sending_at`   DATETIME     DEFAULT NULL            COMMENT '抢占时间，用于超时回收',
  `sent_at`      DATETIME     DEFAULT NULL,
  `created_at`   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at`   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
                              ON UPDATE CURRENT_TIMESTAMP,

  PRIMARY KEY (`id`),
  KEY `idx_status` (`status`),
  KEY `idx_open_user` (`open_user_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='企微零散通知出站队列（撤回提醒等）'
"""

NEW_SALES_COLUMNS: dict[str, str] = {
    "wecom_open_id": (
        "VARCHAR(128) DEFAULT NULL COMMENT '企微机器人维度 ID（wot...），派单轮转用'"
    ),
}

NEW_INDEXES: list[tuple[str, str, str]] = [
    (SALES_TABLE, "idx_wecom_open_id", "(`wecom_open_id`)"),
]


def build_config(database: str) -> dict:
    return {
        "host": get_env("MYSQL_HOST", "127.0.0.1").strip() or "127.0.0.1",
        "port": int(get_env("MYSQL_PORT", "3306").strip() or 3306),
        "user": get_env("MYSQL_USER", "root").strip() or "root",
        "password": get_env("MYSQL_PASSWORD"),
        "database": database,
        "charset": "utf8mb4",
        "connect_timeout": 8,
    }


def _columns(cur, database: str, table: str) -> set[str]:
    cur.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = %s AND table_name = %s",
        (database, table),
    )
    return {row[0] for row in cur.fetchall()}


def _table_exists(cur, database: str, table: str) -> bool:
    cur.execute(
        "SELECT COUNT(*) FROM information_schema.tables "
        "WHERE table_schema = %s AND table_name = %s",
        (database, table),
    )
    return bool(cur.fetchone()[0])


def _add_columns(cur, database: str, table: str, columns: dict[str, str]) -> int:
    existing = _columns(cur, database, table)
    added = 0
    for name, ddl in columns.items():
        if name in existing:
            continue
        cur.execute(f"ALTER TABLE `{table}` ADD COLUMN `{name}` {ddl}")
        print(f"  + {table}.{name}")
        added += 1
    return added


def _add_indexes(cur) -> int:
    indexed = 0
    for table, name, columns in NEW_INDEXES:
        cur.execute(f"SHOW INDEX FROM `{table}` WHERE Key_name = %s", (name,))
        if cur.fetchone():
            continue
        cur.execute(f"ALTER TABLE `{table}` ADD INDEX `{name}` {columns}")
        print(f"  + {table}.{name}")
        indexed += 1
    return indexed


def main() -> int:
    database = get_env("MYSQL_DATABASE").strip() or "agent_calling"
    password = get_env("MYSQL_PASSWORD")
    if not password:
        print("缺少 MYSQL_PASSWORD，请在 .env 中配置后重试")
        return 1

    try:
        conn = pymysql.connect(**build_config(database))
    except pymysql.MySQLError as exc:
        print(f"[连接失败] {exc}")
        return 1

    try:
        with conn.cursor() as cur:
            cur.execute(USER_DDL)
            cur.execute(OUTBOX_DDL)
            print(f"  + {database}.{USER_TABLE}")
            print(f"  + {database}.{OUTBOX_TABLE}")

            if not _table_exists(cur, database, SALES_TABLE):
                print(f"[跳过] {database}.{SALES_TABLE} 不存在，请先执行 021 建表")
                added, indexed = 0, 0
            else:
                added = _add_columns(cur, database, SALES_TABLE, NEW_SALES_COLUMNS)
                indexed = _add_indexes(cur)
        conn.commit()
        print(f"\n=== 完成：新增 2 张表、{added} 个字段、{indexed} 个索引 ===")
        return 0
    except pymysql.MySQLError as exc:
        conn.rollback()
        print(f"\n[执行失败] {exc}")
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
