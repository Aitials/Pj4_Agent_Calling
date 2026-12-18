"""051：BOT 维度 AI 分析准入配置 + call_record 记录 BOT 信息。

用法：
    .venv\\Scripts\\python.exe sql\\051_add_bot_analysis_rule.py
"""

from __future__ import annotations

import pathlib
import sys

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.db.mysql import connect  # noqa: E402

CREATE_SQL = """
CREATE TABLE IF NOT EXISTS `bot_analysis_rule` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `bot_id` bigint NOT NULL COMMENT '一知话术 BOT ID（dialogFlowId）',
  `bot_name` varchar(128) NOT NULL DEFAULT '' COMMENT '一知话术 BOT 名称快照',
  `intent_level_tag_id` bigint DEFAULT NULL COMMENT '该 BOT 对应的一知意向标签组 ID',
  `allowed_intent_codes` json NOT NULL COMMENT '允许进入 AI 分析的意向 code 数组，空数组表示不限等级',
  `min_duration_seconds` int unsigned NOT NULL DEFAULT '0' COMMENT '进入 AI 分析的最小时长（秒），0 表示不限',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_bot_id` (`bot_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='BOT 维度 AI 分析准入配置'
"""


def main() -> int:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(CREATE_SQL)
            print("  + bot_analysis_rule 表就绪")
            cur.execute(
                "SELECT COLUMN_NAME FROM information_schema.COLUMNS "
                "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'call_record'"
            )
            cols = {str(row["COLUMN_NAME"] if isinstance(row, dict) else row[0]) for row in cur.fetchall()}
            if "bot_id" not in cols:
                cur.execute(
                    "ALTER TABLE `call_record` ADD COLUMN `bot_id` BIGINT UNSIGNED DEFAULT NULL "
                    "COMMENT '一知话术 BOT ID（dialogFlowId）' AFTER `provider_job_id`"
                )
                print("  + call_record 新增 bot_id")
            if "bot_name" not in cols:
                cur.execute(
                    "ALTER TABLE `call_record` ADD COLUMN `bot_name` VARCHAR(128) DEFAULT NULL "
                    "COMMENT '一知话术 BOT 名称快照' AFTER `bot_id`"
                )
                print("  + call_record 新增 bot_name")
        conn.commit()
        print("051 迁移完成")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
