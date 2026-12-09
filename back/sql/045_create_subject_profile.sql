-- ============================================================
-- 统一客户档案公共表（version 单轨）
-- 1. subject：主体基本信息与高频统计
-- 2. subject_profile_data：主体 JSON 扩展档案
-- 3. profile_field_definition：字段定义与说明
-- 可重复执行；不写 USE，目标库由连接选择。
-- ============================================================

CREATE TABLE IF NOT EXISTS `subject` (
  `id`                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `subject_key`       VARCHAR(36)     NOT NULL                COMMENT '主体唯一业务标识（UUID v4）',
  `version`           VARCHAR(32)     NOT NULL                COMMENT '档案版本：DEMO_V1/QICHACHA_V1/VEHICLE_V1',
  `subject_name`      VARCHAR(255)    NOT NULL                COMMENT '主体名称',
  `external_id`       VARCHAR(128)    DEFAULT NULL            COMMENT '外部数据源唯一标识，例如统一社会信用代码',
  `note`              TEXT            DEFAULT NULL            COMMENT '备注',
  `call_times`        INT UNSIGNED    NOT NULL DEFAULT 0      COMMENT '累计通话次数',
  `last_call_at`      DATETIME        DEFAULT NULL            COMMENT '最近通话时间',
  `best_intent_level` VARCHAR(16)     DEFAULT NULL            COMMENT '历史最高意向：HIGH/MEDIUM/LOW/INVALID',
  `last_intent_level` VARCHAR(16)     DEFAULT NULL            COMMENT '最近意向：HIGH/MEDIUM/LOW/INVALID',
  `created_at`        DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`        DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',

  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_subject_key` (`subject_key`),
  UNIQUE KEY `uk_version_external` (`version`, `external_id`),
  KEY `idx_subject_name` (`subject_name`),
  KEY `idx_version` (`version`),
  KEY `idx_last_call` (`last_call_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='统一主体基本信息表';

CREATE TABLE IF NOT EXISTS `subject_profile_data` (
  `id`            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `subject_key`   VARCHAR(36)     NOT NULL                COMMENT '关联主体业务键（UUID v4）',
  `custom_fields` JSON            NOT NULL                COMMENT '动态扩展属性，按 version 的字段定义解释',
  `created_at`    DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`    DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',

  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_profile_subject` (`subject_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='统一主体扩展档案表';

CREATE TABLE IF NOT EXISTS `profile_field_definition` (
  `id`            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `version`       VARCHAR(32)     NOT NULL                COMMENT '所属档案版本',
  `field_key`     VARCHAR(32)     NOT NULL                COMMENT '稳定字段键，例如 field_01',
  `field_name`    VARCHAR(100)    NOT NULL                COMMENT '字段中文名称',
  `data_type`     VARCHAR(20)     NOT NULL                COMMENT 'STRING/TEXT/INTEGER/DECIMAL/DATE/BOOLEAN/ENUM',
  `description`   TEXT            DEFAULT NULL            COMMENT '字段业务含义，提供给 Agent 理解',
  `agent_visible` TINYINT         NOT NULL DEFAULT 1      COMMENT '是否提供给 Agent：0否 1是',
  `is_searchable` TINYINT         NOT NULL DEFAULT 0      COMMENT '是否允许检索：本期全部为 0',
  `is_enabled`    TINYINT         NOT NULL DEFAULT 1      COMMENT '是否启用：0否 1是',
  `sort_order`    INT             NOT NULL DEFAULT 0      COMMENT '展示顺序',
  `created_at`    DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`    DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',

  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_version_field` (`version`, `field_key`),
  KEY `idx_version_sort` (`version`, `sort_order`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='档案字段定义表';
