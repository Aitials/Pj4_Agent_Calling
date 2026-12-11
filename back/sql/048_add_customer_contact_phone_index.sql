-- ============================================================
-- 任务名单导入：按号码反查档案需要走 phone 索引
-- customer_contact 现有唯一键为 (subject_key, phone)，
-- 单独按 phone 查询会全表扫描，50 万行名单导入无法接受。
-- ============================================================

USE `agent_calling`;

ALTER TABLE `customer_contact`
  ADD KEY `idx_phone` (`phone`);
