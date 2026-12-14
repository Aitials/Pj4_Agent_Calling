-- ============================================================
-- 导入列映射配置表
-- 一个档案版本一份映射，供导入模块保存与复用列映射规则
-- 结构取自 version_schema.sql，保证与线上库一致
-- 可重复执行：CREATE TABLE IF NOT EXISTS
-- ============================================================

USE `agent_calling`;

CREATE TABLE IF NOT EXISTS `import_mapping` (
  `id`         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `version`    VARCHAR(32)     NOT NULL                COMMENT '所属档案版本，一个版本一份映射',
  `mapping`    JSON            NOT NULL                COMMENT '列映射配置：表头行、外部标识列、主体名称列、号码列、扩展字段列',
  `operator`   VARCHAR(64)     DEFAULT NULL            COMMENT '最后保存人',
  `created_at` DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at` DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',

  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_version` (`version`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='导入列映射配置表';
