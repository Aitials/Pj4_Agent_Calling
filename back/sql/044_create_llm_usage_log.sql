-- ============================================================
-- LLM 调用用量记录表
-- 一次用户请求 / 一条分析任务一行，只记录 token 与请求摘要，不记录调用内容
-- ============================================================

USE `agent_calling`;

CREATE TABLE IF NOT EXISTS `llm_usage_log` (
  `id`                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `scene`             VARCHAR(16)     NOT NULL                COMMENT '场景：feishu/wecom/dingtalk/cli/analyzer',
  `thread_id`         VARCHAR(128)    DEFAULT NULL            COMMENT '会话/员工标识，分析任务为空',
  `model`             VARCHAR(64)     NOT NULL                COMMENT '使用的模型名称',
  `prompt_preview`    VARCHAR(100)    DEFAULT NULL            COMMENT '用户输入前 50 字摘要（手机号已打码）',
  `prompt_tokens`     INT UNSIGNED    NOT NULL DEFAULT 0      COMMENT '输入 token',
  `completion_tokens` INT UNSIGNED    NOT NULL DEFAULT 0      COMMENT '输出 token',
  `total_tokens`      INT UNSIGNED    NOT NULL DEFAULT 0      COMMENT '输入 + 输出 token',
  `created_at`        DATETIME(3)     NOT NULL DEFAULT CURRENT_TIMESTAMP(3) COMMENT '记录时间',

  PRIMARY KEY (`id`),
  KEY `idx_created_at` (`created_at`),
  KEY `idx_scene_created` (`scene`, `created_at`),
  KEY `idx_thread_created` (`thread_id`, `created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='LLM 调用用量记录表';
