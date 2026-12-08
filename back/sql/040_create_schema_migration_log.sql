-- ============================================================
-- 迁移审计日志（内部技术表，不计入公共业务表）
-- 每条 DDL/DML 迁移步骤记录 STARTED / DONE / FAILED，便于中途失败定位
-- ============================================================

USE `agent_calling`;

CREATE TABLE IF NOT EXISTS `schema_migration_log` (
  `id`          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `version`     VARCHAR(16)     NOT NULL                COMMENT '迁移版本，如 038/039',
  `step`        VARCHAR(64)     NOT NULL                COMMENT '步骤标识',
  `status`      VARCHAR(16)     NOT NULL                COMMENT 'STARTED/DONE/FAILED/SKIPPED',
  `started_at`  DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '开始时间',
  `finished_at` DATETIME        DEFAULT NULL            COMMENT '结束时间',
  `error`       TEXT            DEFAULT NULL            COMMENT '失败原因',
  `details`     JSON            DEFAULT NULL            COMMENT '补充信息',

  PRIMARY KEY (`id`),
  KEY `idx_version_step` (`version`, `step`),
  KEY `idx_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='迁移审计日志（技术表）';
