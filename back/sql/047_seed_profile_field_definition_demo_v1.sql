-- ============================================================
-- DEMO_V1 公共档案字段定义（阶段 1 测试版本）
-- 仅用于验证公共表结构与动态字段解析，不是企查查数据源。
-- 可重复执行。
-- ============================================================

INSERT INTO `profile_field_definition`
  (`version`, `field_key`, `field_name`, `data_type`, `description`, `agent_visible`, `is_searchable`, `is_enabled`, `sort_order`)
VALUES
  ('DEMO_V1', 'field_01', '示例名称', 'STRING', '测试字段：主体名称示例', 1, 0, 1, 1),
  ('DEMO_V1', 'field_02', '注册资本', 'STRING', '测试字段：注册资本原始展示文本', 1, 0, 1, 2),
  ('DEMO_V1', 'field_03', '经营范围', 'TEXT', '测试字段：经营范围描述', 1, 0, 1, 3),
  ('DEMO_V1', 'field_04', '成立日期', 'DATE', '测试字段：成立日期，ISO 日期字符串', 1, 0, 1, 4),
  ('DEMO_V1', 'field_05', '员工人数', 'INTEGER', '测试字段：员工人数', 1, 0, 1, 5)
ON DUPLICATE KEY UPDATE
  `field_name` = VALUES(`field_name`),
  `data_type` = VALUES(`data_type`),
  `description` = VALUES(`description`),
  `agent_visible` = VALUES(`agent_visible`),
  `is_searchable` = VALUES(`is_searchable`),
  `is_enabled` = VALUES(`is_enabled`),
  `sort_order` = VALUES(`sort_order`);
