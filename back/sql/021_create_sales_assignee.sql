-- ============================================================
-- 人员主表（原销售名单，语义已升格为人员主表；文件名保留以兼容既有迁移引用）
-- 销售是 enabled=1 的子集；open_id 可空，支持仅有企微/钉钉的人员
-- ============================================================

USE `agent_calling`;

CREATE TABLE IF NOT EXISTS `person` (
  `id`              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '人员主键（跨渠道唯一）',
  `open_id`         VARCHAR(64)  DEFAULT NULL            COMMENT '飞书 open_id（本应用维度，可空：可能只有企微/钉钉）',
  `name`            VARCHAR(64)  DEFAULT NULL            COMMENT '姓名',
  `enabled`         TINYINT(1)   NOT NULL DEFAULT 1      COMMENT '是否参与派单轮转：1销售 0仅人员',
  `sort_order`      INT          NOT NULL DEFAULT 0      COMMENT '轮转顺序，越小越靠前',
  `dingtalk_userid` VARCHAR(64)  DEFAULT NULL            COMMENT '钉钉明文 userId，仅派单用',
  `wecom_userid`    VARCHAR(64)  DEFAULT NULL            COMMENT '企微明文工号，仅派单用',
  `wecom_open_id`   VARCHAR(128) DEFAULT NULL            COMMENT '企微机器人维度 wot ID，收发消息与建待办用',
  `created_at`      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
                                 ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',

  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_open_id` (`open_id`),
  KEY `idx_enabled_sort` (`enabled`, `sort_order`),
  KEY `idx_dingtalk_userid` (`dingtalk_userid`),
  KEY `idx_wecom_userid` (`wecom_userid`),
  KEY `idx_wecom_open_id` (`wecom_open_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='人员主表（销售是 enabled=1 的子集）';
