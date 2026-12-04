-- ============================================================
-- 公共黑名单表（主体级 + 号码级）
-- 主体级：禁止某主体参与外呼
-- 号码级：禁止某号码外呼，不自动扩大为主体级
-- 生成列 active_* 保证同一主体/号码只有一条生效记录，历史失效记录可保留
-- ============================================================

USE `agent_calling`;

CREATE TABLE IF NOT EXISTS `subject_blocklist` (
  `id`                 BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `subject_key`        VARCHAR(36)     NOT NULL                COMMENT '主体业务键（UUID v4）',
  `reason`             VARCHAR(255)    DEFAULT NULL            COMMENT '拉黑原因',
  `is_active`          TINYINT         NOT NULL DEFAULT 1      COMMENT '是否生效：0否 1是',
  `source`             VARCHAR(32)     NOT NULL DEFAULT 'MANUAL' COMMENT '来源：MANUAL/MIGRATION/ANALYSIS',
  `created_at`         DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`         DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `active_subject_key` VARCHAR(36)     GENERATED ALWAYS AS (IF(`is_active` = 1, `subject_key`, NULL)) STORED COMMENT '仅生效行参与唯一约束',

  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_active_subject` (`active_subject_key`),
  KEY `idx_subject_active` (`subject_key`, `is_active`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='主体级黑名单';

CREATE TABLE IF NOT EXISTS `phone_blocklist` (
  `id`               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `phone_normalized` VARCHAR(32)     NOT NULL                COMMENT '标准化号码',
  `reason`           VARCHAR(255)    DEFAULT NULL            COMMENT '拉黑原因',
  `is_active`        TINYINT         NOT NULL DEFAULT 1      COMMENT '是否生效：0否 1是',
  `source`           VARCHAR(32)     NOT NULL DEFAULT 'MANUAL' COMMENT '来源：MANUAL/MIGRATION/ANALYSIS',
  `created_at`       DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`       DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `active_phone`     VARCHAR(32)     GENERATED ALWAYS AS (IF(`is_active` = 1, `phone_normalized`, NULL)) STORED COMMENT '仅生效行参与唯一约束',

  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_active_phone` (`active_phone`),
  KEY `idx_phone_active` (`phone_normalized`, `is_active`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='号码级黑名单';
