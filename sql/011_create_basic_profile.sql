-- ============================================================
-- BASIC 最小模板主体档案（仅 master 分支存在）
-- 主体 ID 统一使用 UUID subject_key；手机号只存 customer_contact，本表不存号码
-- ============================================================

USE `agent_calling`;

CREATE TABLE IF NOT EXISTS `basic_profile` (
  `id`               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `subject_key`      VARCHAR(36)     NOT NULL                COMMENT '内部主体 ID（UUID v4），唯一',
  `subject_type`     VARCHAR(16)     NOT NULL DEFAULT 'BASIC' COMMENT '主体类型，固定 BASIC',
  `subject_name`     VARCHAR(128)    NOT NULL                COMMENT '主体名称；为空时用号码后四位兜底',
  `call_times`       INT UNSIGNED    NOT NULL DEFAULT 0      COMMENT '累计通话次数，由适配器回写',
  `last_call_at`     DATETIME        DEFAULT NULL            COMMENT '最近通话时间，由适配器回写',
  `best_intent_level` VARCHAR(16)    DEFAULT NULL            COMMENT '历史最高意向，可空',
  `last_intent_level` VARCHAR(16)    DEFAULT NULL            COMMENT '最近一次意向，可空',
  `is_blacklist`     TINYINT         NOT NULL DEFAULT 0      COMMENT '行业档案黑名单标记；公共黑名单另见 subject_blocklist',
  `created_at`       DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`       DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',

  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_basic_subject` (`subject_key`),
  KEY `idx_basic_name` (`subject_name`),
  KEY `idx_basic_last_call` (`last_call_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='BASIC 最小模板主体档案';
