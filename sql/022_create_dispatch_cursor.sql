-- ============================================================
-- 轮流分配游标（单行）
-- 记录上次分配到的销售，下一次从名单里取下一位
-- ============================================================

USE `agent_calling`;

CREATE TABLE IF NOT EXISTS `dispatch_assignee_cursor` (
  `id`           TINYINT UNSIGNED NOT NULL DEFAULT 1 COMMENT '固定为 1，单行游标',
  `last_open_id` VARCHAR(64) DEFAULT NULL           COMMENT '上次分配到的销售 open_id',
  `updated_at`   DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',

  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='轮流分配游标';

-- 游标种子行由 032_alter_dispatch_channel.py 统一写入（INSERT IGNORE feishu 行）。
-- 此处不再按旧单行结构 INSERT (id, ...)：032 之后主键为 channel，旧 INSERT 会报
-- Unknown column 'id'，导致 000_init_db.py 在已迁移库上无法重复执行。
