-- ============================================================
-- 一知任务 + 号码 → 主体映射
-- 用于回调无法携带 subject_key 时的本地兜底解析
-- 约束：同一 (provider_job_id, phone) 只允许一个主体；
--      不同主体写入必须由应用层拒绝，禁止覆盖已有映射。
-- ============================================================

USE `agent_calling`;

CREATE TABLE IF NOT EXISTS `job_subject_map` (
  `id`               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `provider_job_id`  VARCHAR(64)     NOT NULL                COMMENT '一知任务 ID（robotCallJobId）',
  `phone`            VARCHAR(32)     NOT NULL                COMMENT '导入名单中的号码',
  `subject_key`      VARCHAR(36)     NOT NULL                COMMENT '公共主体业务键（UUID v4）',
  `created_at`       DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`       DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',

  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_job_phone` (`provider_job_id`, `phone`),
  KEY `idx_subject` (`subject_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='一知任务主体映射';
