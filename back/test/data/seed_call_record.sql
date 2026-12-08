-- 测试通话与分析任务造数（幂等，可重复执行）
-- 占位符顺序：record_id, subject_key, customer_name, customer_phone, asr_transcript, first_message, last_message
INSERT INTO `call_record`
  (`record_id`, `subject_key`, `subject_link_status`, `customer_name`, `customer_phone`, `call_time`,
   `duration`, `call_status`, `asr_transcript`, `first_message`, `last_message`, `synced_at`)
VALUES
  (%s, %s, 'LINKED', %s, %s, NOW(), 60, 'ANSWERED', %s, %s, %s, NOW())
ON DUPLICATE KEY UPDATE
  `subject_key` = VALUES(`subject_key`),
  `customer_name` = VALUES(`customer_name`),
  `customer_phone` = VALUES(`customer_phone`),
  `asr_transcript` = VALUES(`asr_transcript`),
  `first_message` = VALUES(`first_message`),
  `last_message` = VALUES(`last_message`),
  `synced_at` = NOW();

-- 占位符顺序：record_id, subject_key
INSERT INTO `lead_brief` (`record_id`, `subject_key`, `status`, `retry_count`, `created_at`, `updated_at`)
VALUES (%s, %s, 'PENDING', 0, NOW(), NOW())
ON DUPLICATE KEY UPDATE
  `status` = 'PENDING',
  `retry_count` = 0,
  `analysis_id` = NULL,
  `last_error` = NULL,
  `next_retry_at` = NULL,
  `locked_at` = NULL,
  `worker_id` = NULL,
  `updated_at` = NOW();
