-- ============================================================
-- 测试人员种子（原测试销售种子，文件名保留以兼容既有迁移引用）
-- 仅用于联调；正式人员/销售名单通过 person 表维护
-- ============================================================

USE `agent_calling`;

INSERT INTO `person` (`open_id`, `name`, `enabled`, `sort_order`)
VALUES ('ou_661f720af150e164ba96d74e59ea80e8', '壕z', 1, 1)
ON DUPLICATE KEY UPDATE
  `name` = VALUES(`name`),
  `enabled` = 1;
