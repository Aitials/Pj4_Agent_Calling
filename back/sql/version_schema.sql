-- ============================================================
-- version 分支统一档案核心：干净数据库初始化结构
-- 由当前最终库结构导出，仅包含 version 分支需要的 24 张表。
-- 不包含 master 的 basic_profile，也不包含企查查 customer_profile。
-- 可重复执行：CREATE TABLE IF NOT EXISTS。
-- 尾部 DEMO_V1 字段定义为种子语句，init_version_db.py 默认跳过（--seed 才执行）。
-- ============================================================

SET NAMES utf8mb4;

-- ---------- feishu_user ----------
CREATE TABLE IF NOT EXISTS `feishu_user` (
  `open_id` varchar(64) NOT NULL COMMENT '用户在本应用内的 open_id，主键',
  `person_id` bigint unsigned DEFAULT NULL COMMENT '人员主表 person.id',
  `union_id` varchar(64) DEFAULT NULL COMMENT '跨应用用户标识',
  `name` varchar(64) DEFAULT NULL COMMENT '姓名',
  `en_name` varchar(64) DEFAULT NULL COMMENT '英文名',
  `mobile_visible` tinyint NOT NULL DEFAULT '0' COMMENT '手机号是否可见：0否 1是',
  `department_ids` json DEFAULT NULL COMMENT '【预留】所属部门 ID 列表',
  `department_names` varchar(255) DEFAULT NULL COMMENT '【预留】部门名称，冗余便于展示',
  `status` tinyint NOT NULL DEFAULT '0' COMMENT '飞书用户状态原始值',
  `is_agent` tinyint NOT NULL DEFAULT '0' COMMENT '是否机器人：0否 1是',
  `is_deleted` tinyint NOT NULL DEFAULT '0' COMMENT '软删除：0正常 1已离职或不在可见范围',
  `synced_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '最近一次同步时间',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '本地创建时间',
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '本地更新时间',
  `raw_json` json DEFAULT NULL COMMENT '飞书接口原始单条报文',
  PRIMARY KEY (`open_id`),
  KEY `idx_name` (`name`),
  KEY `idx_union_id` (`union_id`),
  KEY `idx_is_deleted` (`is_deleted`),
  KEY `idx_synced_at` (`synced_at`),
  KEY `idx_person_id` (`person_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='飞书成员通讯录本地缓存';

-- ---------- customer_contact ----------
CREATE TABLE IF NOT EXISTS `customer_contact` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `subject_key` varchar(36) NOT NULL COMMENT '主体业务键（UUID v4）',
  `phone` varchar(32) NOT NULL COMMENT '规范化电话号码，唯一',
  `phone_type` varchar(16) NOT NULL DEFAULT 'MOBILE' COMMENT '号码类型：MOBILE手机 / LANDLINE固话',
  `phone_source` varchar(32) DEFAULT NULL COMMENT '号码来源：VALID_CELL_PHONES有效手机号/MORE_PHONE更多电话/MANUAL人工补录/UNKNOWN来源不明',
  `contact_name` varchar(64) DEFAULT NULL COMMENT '联系人姓名，企查查数据可能为空',
  `is_primary` tinyint NOT NULL DEFAULT '0' COMMENT '是否主号码：0否 1是',
  `is_blacklist` tinyint NOT NULL DEFAULT '0' COMMENT '号码级黑名单：0否 1是',
  `block_reason` varchar(64) DEFAULT NULL COMMENT '阻断原因：EMPTY_NUMBER/REJECTED/NOT_OWNER/DO_NOT_DISTURB',
  `call_times` int unsigned NOT NULL DEFAULT '0' COMMENT '该号码累计拨打次数',
  `last_call_at` datetime DEFAULT NULL COMMENT '最近一次拨打时间',
  `last_call_status` varchar(24) DEFAULT NULL COMMENT '最近一次通话结果',
  `ai_intent_level` varchar(16) DEFAULT NULL COMMENT '该号码最近一次 AI 意向',
  `source_channel` varchar(32) NOT NULL DEFAULT 'QICHACHA' COMMENT '数据来源',
  `import_batch_no` varchar(32) DEFAULT NULL COMMENT '导入批次号',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_subject_phone` (`subject_key`,`phone`),
  KEY `idx_phone` (`phone`),
  KEY `idx_subject_key` (`subject_key`),
  KEY `idx_blacklist` (`is_blacklist`),
  KEY `idx_intent` (`ai_intent_level`),
  KEY `idx_last_call` (`last_call_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='企业联系人/号码从表';

-- ---------- import_batch ----------
CREATE TABLE IF NOT EXISTS `import_batch` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `batch_no` varchar(32) NOT NULL COMMENT '批次号，唯一，如 IMP20261116-01',
  `source_channel` varchar(32) NOT NULL DEFAULT 'QICHACHA' COMMENT '来源：QICHACHA/MANUAL',
  `file_name` varchar(255) NOT NULL COMMENT '原始文件名',
  `total_rows` int unsigned NOT NULL DEFAULT '0' COMMENT '文件总行数',
  `subject_count` int unsigned NOT NULL DEFAULT '0' COMMENT '归并后主体数',
  `version` varchar(32) NOT NULL COMMENT '档案版本：DEMO_V1/QICHACHA_V1/VEHICLE_V1',
  `contact_count` int unsigned NOT NULL DEFAULT '0' COMMENT '实际入库号码数',
  `duplicated_count` int unsigned NOT NULL DEFAULT '0' COMMENT '重复行数（文件内 + 库内）',
  `invalid_count` int unsigned NOT NULL DEFAULT '0' COMMENT '无效行数，如信用代码缺失、号码非法',
  `conflict_count` int unsigned NOT NULL DEFAULT '0' COMMENT '号码归属冲突数',
  `blacklist_count` int unsigned NOT NULL DEFAULT '0' COMMENT '命中黑名单并过滤的数量',
  `error_file` varchar(255) DEFAULT NULL COMMENT '错误明细文件路径',
  `operator` varchar(64) DEFAULT NULL COMMENT '导入操作人',
  `status` varchar(16) NOT NULL DEFAULT 'RUNNING' COMMENT '导入状态：RUNNING/SUCCESS/PARTIAL/FAILED',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '导入时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_batch_no` (`batch_no`),
  KEY `idx_created_at` (`created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='名单导入批次表';

-- ---------- import_mapping ----------
CREATE TABLE IF NOT EXISTS `import_mapping` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `version` varchar(32) NOT NULL COMMENT '所属档案版本，一个版本一份映射',
  `mapping` json NOT NULL COMMENT '列映射配置：表头行、外部标识列、主体名称列、号码列、扩展字段列',
  `operator` varchar(64) DEFAULT NULL COMMENT '最后保存人',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_version` (`version`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='导入列映射配置表';

-- ---------- outbound_job ----------
CREATE TABLE IF NOT EXISTS `outbound_job` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `local_job_no` varchar(32) NOT NULL COMMENT '我方任务编号，唯一',
  `job_name` varchar(128) NOT NULL COMMENT '任务名称',
  `provider` varchar(32) NOT NULL DEFAULT 'YIZHI' COMMENT '外呼供应商，本期固定 YIZHI',
  `provider_job_id` varchar(64) DEFAULT NULL COMMENT '一知任务 ID，创建成功后回填',
  `line_id` varchar(64) DEFAULT NULL COMMENT '一知线路 ID（tenantPhoneNumberId）',
  `line_number` varchar(64) DEFAULT NULL COMMENT '线路显示号码，冗余展示',
  `concurrency` int unsigned NOT NULL DEFAULT '1' COMMENT '线路并发数，本期默认 1',
  `robot_count` int unsigned NOT NULL DEFAULT '1' COMMENT 'BOT 数量',
  `dialog_flow_id` varchar(64) DEFAULT NULL COMMENT '一知 BOT/话术 ID',
  `batch_no` varchar(32) DEFAULT NULL COMMENT '关联名单导入批次',
  `target_count` int unsigned NOT NULL DEFAULT '0' COMMENT '计划外呼号码数',
  `status` varchar(24) NOT NULL DEFAULT 'CREATED' COMMENT 'CREATED/RUNNING/PAUSED/COMPLETED/FAILED',
  `status_raw` varchar(64) DEFAULT NULL COMMENT '一知原始状态值',
  `plan_start_at` datetime DEFAULT NULL COMMENT '计划开始时间',
  `plan_end_at` datetime DEFAULT NULL COMMENT '计划结束时间',
  `started_at` datetime DEFAULT NULL COMMENT '实际启动时间',
  `finished_at` datetime DEFAULT NULL COMMENT '实际结束时间',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `raw_json` json DEFAULT NULL COMMENT '一知任务创建/查询接口原始响应',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_local_job_no` (`local_job_no`),
  UNIQUE KEY `uk_provider_job` (`provider`,`provider_job_id`),
  KEY `idx_status` (`status`),
  KEY `idx_batch` (`batch_no`),
  KEY `idx_created_at` (`created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='外呼任务表';

-- ---------- call_record ----------
CREATE TABLE IF NOT EXISTS `call_record` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `record_id` varchar(64) NOT NULL COMMENT '一知通话记录 ID（callRecordId），唯一幂等键',
  `subject_key` varchar(36) DEFAULT NULL COMMENT '主体业务键（UUID v4）；未匹配时为空',
  `subject_link_status` varchar(16) NOT NULL DEFAULT 'UNLINKED' COMMENT '主体关联状态：LINKED/PENDING/UNLINKED',
  `subject_link_note` varchar(255) DEFAULT NULL COMMENT '主体关联说明：多主体待关联、有信用代码无档案等',
  `subject_link_source` varchar(16) NOT NULL DEFAULT 'UNINITIALIZED' COMMENT '状态来源：UNINITIALIZED/MIGRATION/SYSTEM/MANUAL',
  `customer_name` varchar(128) DEFAULT NULL COMMENT '一知回调里的客户名称',
  `customer_phone` varchar(32) NOT NULL COMMENT '被叫客户号码',
  `local_job_no` varchar(32) DEFAULT NULL COMMENT '关联我方任务编号',
  `provider_job_id` varchar(64) DEFAULT NULL COMMENT '一知任务 ID（robotCallJobId）',
  `bot_id` bigint unsigned DEFAULT NULL COMMENT '一知话术 BOT ID（dialogFlowId）',
  `bot_name` varchar(128) DEFAULT NULL COMMENT '一知话术 BOT 名称快照',
  `call_time` datetime NOT NULL COMMENT '通话开始时间',
  `duration` int unsigned NOT NULL DEFAULT '0' COMMENT '通话时长，单位秒',
  `call_status` varchar(24) NOT NULL COMMENT '归一状态：ANSWERED/NO_ANSWER/INVALID/REJECTED/FAILED/UNKNOWN',
  `status_raw` varchar(64) DEFAULT NULL COMMENT '一知原始 resultStatus，保留原值便于回溯',
  `supplier_level` varchar(64) DEFAULT NULL COMMENT '一知意向标签名称快照，仅供展示',
  `intent_level_tag_id` bigint unsigned DEFAULT NULL COMMENT '一知意向标签组 ID',
  `intent_level_code` int DEFAULT NULL COMMENT '一知意向标签 code，与标签组 ID 唯一确定标签',
  `hangup_by` varchar(24) DEFAULT NULL COMMENT '挂断方：REMOTE_HANGUP/INITIAL_HANGUP/CS_HANGUP/OTHER_HANGUP',
  `chat_round` int unsigned DEFAULT NULL COMMENT '通话轮次',
  `ring_duration` int unsigned DEFAULT NULL COMMENT '振铃时长，单位秒',
  `analysis_basis` varchar(512) DEFAULT NULL COMMENT '一知意向判定依据',
  `customer_concern` varchar(512) DEFAULT NULL COMMENT '客户关注点，逗号分隔',
  `record_url` varchar(512) DEFAULT NULL COMMENT '录音地址，一知默认保留 90 天',
  `record_expire_at` date DEFAULT NULL COMMENT '录音预计过期日期，用于提醒转存',
  `local_record_path` varchar(512) DEFAULT NULL COMMENT '本地留存路径，可选',
  `asr_transcript` mediumtext COMMENT '完整转写，格式 [机器人] xxx\\n[客户] yyy',
  `first_message` varchar(256) DEFAULT NULL COMMENT '机器人开场白，用于列表预览',
  `last_message` varchar(256) DEFAULT NULL COMMENT '客户最后一句，用于列表预览',
  `properties` json DEFAULT NULL COMMENT '导入时回传的自定义变量，建议含 subject_key/local_job_no',
  `dynamic_properties` json DEFAULT NULL COMMENT '通话过程中收集的动态变量',
  `callback_data_type` varchar(64) DEFAULT NULL COMMENT '回调 dataType，区分新旧版',
  `synced_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '本地同步入库时间',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '本地创建时间',
  `raw_json` json DEFAULT NULL COMMENT '一知通话记录原始报文',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_record_id` (`record_id`),
  KEY `idx_phone_time` (`customer_phone`,`call_time`),
  KEY `idx_subject_time` (`subject_key`,`call_time`),
  KEY `idx_subject_link` (`subject_link_status`,`call_time`),
  KEY `idx_call_time` (`call_time`),
  KEY `idx_job` (`local_job_no`),
  KEY `idx_provider_job_time` (`provider_job_id`,`call_time`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='通话记录表';

-- ---------- agent_analysis ----------
CREATE TABLE IF NOT EXISTS `agent_analysis` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `lead_brief_id` bigint unsigned DEFAULT NULL COMMENT '关联 lead_brief.id',
  `version` int unsigned NOT NULL DEFAULT '1' COMMENT '同一条通话的分析版本号',
  `record_id` varchar(64) NOT NULL COMMENT '关联 call_record.record_id',
  `subject_key` varchar(36) DEFAULT NULL COMMENT '主体业务键（UUID v4）；未匹配时为空',
  `customer_phone` varchar(32) NOT NULL COMMENT '被叫号码',
  `intent_level` varchar(16) NOT NULL COMMENT '意向等级：HIGH/MEDIUM/LOW/INVALID',
  `reason` varchar(512) DEFAULT NULL COMMENT '意向等级判定理由',
  `quote` varchar(512) DEFAULT NULL COMMENT '支撑判断的通话原文引用',
  `demand` varchar(512) DEFAULT NULL COMMENT '客户需求（摘要）',
  `budget` varchar(128) DEFAULT NULL COMMENT '预算信息',
  `objection` varchar(512) DEFAULT NULL COMMENT '客户异议（摘要）',
  `blocked` tinyint NOT NULL DEFAULT '0' COMMENT '是否应阻断后续触达：0否 1是',
  `block_reason` varchar(64) DEFAULT NULL COMMENT '阻断原因：空号/明确拒绝/勿扰等',
  `suggestion` varchar(512) DEFAULT NULL COMMENT '销售跟进建议（摘要）',
  `best_follow_at` varchar(64) DEFAULT NULL COMMENT '建议联系时间，保留模型输出原文',
  `supplier_level` varchar(16) DEFAULT NULL COMMENT '一知意向标签快照，用于对比',
  `level_consistent` tinyint DEFAULT NULL COMMENT '与一知标签是否一致：0否 1是',
  `customer_needs` json DEFAULT NULL COMMENT '客户需求列表',
  `concerns` json DEFAULT NULL COMMENT '客户关注点列表',
  `objections` json DEFAULT NULL COMMENT '客户异议列表',
  `intent_evidence` json DEFAULT NULL COMMENT '意向判断依据列表',
  `opening` text COMMENT '销售开场话术',
  `value_points` json DEFAULT NULL COMMENT '产品价值切入点列表',
  `objection_handling` json DEFAULT NULL COMMENT '异议处理话术列表',
  `next_action` text COMMENT '下一步跟进建议',
  `model` varchar(64) DEFAULT NULL COMMENT '使用的模型名称',
  `analyzed_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '分析时间',
  `raw_json` json DEFAULT NULL COMMENT '模型结构化原始输出',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_record_version` (`record_id`,`version`),
  KEY `idx_lead_brief_id` (`lead_brief_id`),
  KEY `idx_intent` (`intent_level`),
  KEY `idx_subject` (`subject_key`),
  KEY `idx_analyzed_at` (`analyzed_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='AI 分析结果表';

-- ---------- dispatch_notice ----------
CREATE TABLE IF NOT EXISTS `dispatch_notice` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `subject_key` varchar(36) DEFAULT NULL COMMENT '主体业务键（UUID v4）；未匹配时为空',
  `subject_name` varchar(200) DEFAULT NULL COMMENT '主体名称，冗余用于卡片展示',
  `trigger_record_id` varchar(64) NOT NULL COMMENT '触发本次通知的通话记录 ID，唯一',
  `trigger_phone` varchar(32) DEFAULT NULL COMMENT '触发通知的号码',
  `assignee_open_id` varchar(64) NOT NULL COMMENT '被指派销售的飞书 open_id',
  `assignee_name` varchar(64) DEFAULT NULL COMMENT '销售姓名，冗余展示',
  `feishu_task_guid` varchar(64) DEFAULT NULL COMMENT '飞书任务 GUID',
  `card_message_id` varchar(64) DEFAULT NULL COMMENT '飞书卡片消息 ID',
  `trigger_source` varchar(16) NOT NULL DEFAULT 'SUPPLIER' COMMENT '触发来源：SUPPLIER一知标签 / AI我方判定 / MANUAL人工',
  `status` varchar(16) NOT NULL DEFAULT 'PENDING' COMMENT 'PENDING/SENDING/SENT/FAILED',
  `error_msg` varchar(512) DEFAULT NULL COMMENT '最近错误信息',
  `retry_count` tinyint unsigned NOT NULL DEFAULT '0' COMMENT '基础通知已重试次数',
  `next_retry_at` datetime DEFAULT NULL COMMENT '基础通知下次重试时间',
  `analysis_status` varchar(16) DEFAULT NULL COMMENT '分析通知状态：PENDING/SENDING/SENT/FAILED',
  `analysis_retry_count` tinyint unsigned NOT NULL DEFAULT '0' COMMENT '分析通知已重试次数',
  `notice_date` date DEFAULT NULL COMMENT '通知日期，便于按天统计',
  `sent_at` datetime DEFAULT NULL COMMENT '基础通知发送成功时间',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `attachment_guid` varchar(64) DEFAULT NULL COMMENT '飞书任务附件 GUID',
  `attachment_url` varchar(1024) DEFAULT NULL COMMENT '附件访问地址',
  `attachment_local_path` varchar(512) DEFAULT NULL COMMENT '本地简报存档路径',
  `attachment_status` varchar(16) DEFAULT NULL COMMENT 'NULL/PENDING/UPLOADING/DONE/FAILED/SKIPPED',
  `attachment_retry_count` tinyint unsigned NOT NULL DEFAULT '0' COMMENT '附件上传重试次数',
  `attachment_error` varchar(512) DEFAULT NULL COMMENT '附件处理失败原因',
  `attachment_updated_at` datetime DEFAULT NULL COMMENT '附件最后一次处理时间',
  `sending_at` datetime DEFAULT NULL COMMENT '被抢占为 SENDING 的时间',
  `channel` varchar(16) NOT NULL DEFAULT 'feishu' COMMENT '派单渠道：feishu / dingtalk',
  `todo_id` varchar(64) DEFAULT NULL COMMENT '钉钉待办 ID',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_record` (`trigger_record_id`),
  UNIQUE KEY `uk_record_assignee` (`trigger_record_id`,`assignee_open_id`),
  KEY `idx_assignee` (`assignee_open_id`),
  KEY `idx_status` (`status`),
  KEY `idx_status_retry` (`status`,`next_retry_at`),
  KEY `idx_analysis_status` (`analysis_status`),
  KEY `idx_sent_at` (`sent_at`),
  KEY `idx_attachment_status` (`attachment_status`,`attachment_retry_count`),
  KEY `idx_status_sending` (`status`,`sending_at`),
  KEY `idx_status_channel` (`status`,`channel`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='销售通知记录表';

-- ---------- sync_log ----------
CREATE TABLE IF NOT EXISTS `sync_log` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `provider` varchar(32) NOT NULL DEFAULT 'YIZHI' COMMENT '数据供应商，本期固定 YIZHI',
  `interface_name` varchar(64) NOT NULL COMMENT '同步对象：call_record/job_status/call_detail',
  `sync_start_time` datetime NOT NULL COMMENT '本次同步开始时间',
  `sync_end_time` datetime DEFAULT NULL COMMENT '本次同步结束时间',
  `records_fetched` int unsigned NOT NULL DEFAULT '0' COMMENT '接口拉取记录数',
  `records_saved` int unsigned NOT NULL DEFAULT '0' COMMENT '实际写入/更新记录数',
  `status` varchar(16) NOT NULL DEFAULT 'RUNNING' COMMENT 'SUCCESS/PARTIAL/FAILED',
  `error_msg` varchar(512) DEFAULT NULL COMMENT '错误原因',
  `cursor_time` datetime DEFAULT NULL COMMENT '本批最大业务时间，下次增量同步起点',
  PRIMARY KEY (`id`),
  KEY `idx_interface_time` (`provider`,`interface_name`,`sync_start_time`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='数据同步日志表';

-- ---------- intent_level_rule ----------
CREATE TABLE IF NOT EXISTS `intent_level_rule` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `intent_level_tag_id` bigint NOT NULL COMMENT '一知意向标签组 ID，如 1823',
  `intent_level_code` int NOT NULL COMMENT '组内 code，如 0',
  `code_name` varchar(64) NOT NULL COMMENT '一知侧名称，同步覆盖',
  `local_level` varchar(8) NOT NULL DEFAULT 'NONE' COMMENT '本地分级：HIGH/MEDIUM/LOW/NONE',
  `notify` tinyint(1) NOT NULL DEFAULT '0' COMMENT '是否触发高意向通知',
  `enabled` tinyint(1) NOT NULL DEFAULT '1' COMMENT '是否启用',
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_tag_code` (`intent_level_tag_id`,`intent_level_code`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='意向等级本地分级映射';

-- ---------- bot_analysis_rule ----------
CREATE TABLE IF NOT EXISTS `bot_analysis_rule` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `bot_id` bigint NOT NULL COMMENT '一知话术 BOT ID（dialogFlowId）',
  `bot_name` varchar(128) NOT NULL DEFAULT '' COMMENT '一知话术 BOT 名称快照',
  `intent_level_tag_id` bigint DEFAULT NULL COMMENT '该 BOT 对应的一知意向标签组 ID',
  `allowed_intent_codes` json NOT NULL COMMENT '允许进入 AI 分析的意向 code 数组，空数组表示不限等级',
  `min_duration_seconds` int unsigned NOT NULL DEFAULT '0' COMMENT '进入 AI 分析的最小时长（秒），0 表示不限',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_bot_id` (`bot_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='BOT 维度 AI 分析准入配置';

-- ---------- person ----------
CREATE TABLE IF NOT EXISTS `person` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT COMMENT '人员主键（跨渠道唯一）',
  `open_id` varchar(64) DEFAULT NULL COMMENT '飞书 open_id（本应用维度，可空：可能只有企微/钉钉）',
  `name` varchar(64) DEFAULT NULL COMMENT '姓名',
  `enabled` tinyint(1) NOT NULL DEFAULT '1' COMMENT '是否参与派单轮转：1销售 0仅人员',
  `sort_order` int NOT NULL DEFAULT '0' COMMENT '轮转顺序，越小越靠前',
  `dingtalk_userid` varchar(64) DEFAULT NULL COMMENT '钉钉明文 userId，仅派单用',
  `wecom_userid` varchar(64) DEFAULT NULL COMMENT '企微明文工号，仅派单用',
  `wecom_open_id` varchar(128) DEFAULT NULL COMMENT '企微机器人维度 ID（wot...），派单轮转用',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_open_id` (`open_id`),
  KEY `idx_enabled_sort` (`enabled`,`sort_order`),
  KEY `idx_dingtalk_userid` (`dingtalk_userid`),
  KEY `idx_wecom_userid` (`wecom_userid`),
  KEY `idx_wecom_open_id` (`wecom_open_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='人员主表（销售是 enabled=1 的子集）';

-- ---------- dispatch_assignee_cursor ----------
CREATE TABLE IF NOT EXISTS `dispatch_assignee_cursor` (
  `last_open_id` varchar(64) DEFAULT NULL COMMENT '上次分配到的销售 open_id',
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `channel` varchar(16) NOT NULL DEFAULT 'feishu' COMMENT '派单渠道：feishu / dingtalk',
  PRIMARY KEY (`channel`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='轮流分配游标';

-- ---------- lead_brief ----------
CREATE TABLE IF NOT EXISTS `lead_brief` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `record_id` varchar(64) NOT NULL COMMENT '关联 call_record.record_id，唯一',
  `subject_key` varchar(36) DEFAULT NULL COMMENT '主体业务键（UUID v4）；未匹配时为空',
  `intent_code` int DEFAULT NULL COMMENT '触发时的意向 code 快照',
  `analysis_id` bigint unsigned DEFAULT NULL COMMENT '当前有效分析结果 agent_analysis.id',
  `status` varchar(16) NOT NULL DEFAULT 'PENDING' COMMENT 'PENDING/PROCESSING/RETRY/DONE/FAILED/TIMEOUT/SKIPPED',
  `retry_count` int unsigned NOT NULL DEFAULT '0' COMMENT '已重试次数',
  `next_retry_at` datetime DEFAULT NULL COMMENT '下次可执行时间',
  `locked_at` datetime DEFAULT NULL COMMENT '任务锁定时间',
  `worker_id` varchar(100) DEFAULT NULL COMMENT '当前执行的 Worker 标识',
  `last_error` text COMMENT '最近错误信息',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_record_id` (`record_id`),
  KEY `idx_status_retry` (`status`,`next_retry_at`),
  KEY `idx_subject_key` (`subject_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='AI 客户分析任务表';

-- ---------- schema_migration_log ----------
CREATE TABLE IF NOT EXISTS `schema_migration_log` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `version` varchar(16) NOT NULL COMMENT '迁移版本，如 038/039',
  `step` varchar(64) NOT NULL COMMENT '步骤标识',
  `status` varchar(16) NOT NULL COMMENT 'STARTED/DONE/FAILED/SKIPPED',
  `started_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '开始时间',
  `finished_at` datetime DEFAULT NULL COMMENT '结束时间',
  `error` text COMMENT '失败原因',
  `details` json DEFAULT NULL COMMENT '补充信息',
  PRIMARY KEY (`id`),
  KEY `idx_version_step` (`version`,`step`),
  KEY `idx_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='迁移审计日志（技术表）';

-- ---------- subject_blocklist ----------
CREATE TABLE IF NOT EXISTS `subject_blocklist` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `subject_key` varchar(36) NOT NULL COMMENT '主体业务键（UUID v4）',
  `reason` varchar(255) DEFAULT NULL COMMENT '拉黑原因',
  `is_active` tinyint NOT NULL DEFAULT '1' COMMENT '是否生效：0否 1是',
  `source` varchar(32) NOT NULL DEFAULT 'MANUAL' COMMENT '来源：MANUAL/MIGRATION/ANALYSIS',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `active_subject_key` varchar(36) GENERATED ALWAYS AS (if((`is_active` = 1),`subject_key`,NULL)) STORED COMMENT '仅生效行参与唯一约束',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_active_subject` (`active_subject_key`),
  KEY `idx_subject_active` (`subject_key`,`is_active`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='主体级黑名单';

-- ---------- phone_blocklist ----------
CREATE TABLE IF NOT EXISTS `phone_blocklist` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `phone_normalized` varchar(32) NOT NULL COMMENT '标准化号码',
  `reason` varchar(255) DEFAULT NULL COMMENT '拉黑原因',
  `is_active` tinyint NOT NULL DEFAULT '1' COMMENT '是否生效：0否 1是',
  `source` varchar(32) NOT NULL DEFAULT 'MANUAL' COMMENT '来源：MANUAL/MIGRATION/ANALYSIS',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `active_phone` varchar(32) GENERATED ALWAYS AS (if((`is_active` = 1),`phone_normalized`,NULL)) STORED COMMENT '仅生效行参与唯一约束',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_active_phone` (`active_phone`),
  KEY `idx_phone_active` (`phone_normalized`,`is_active`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='号码级黑名单';

-- ---------- job_subject_map ----------
CREATE TABLE IF NOT EXISTS `job_subject_map` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `provider_job_id` varchar(64) NOT NULL COMMENT '一知任务 ID（robotCallJobId）',
  `phone` varchar(32) NOT NULL COMMENT '导入名单中的号码',
  `subject_key` varchar(36) NOT NULL COMMENT '公共主体业务键（UUID v4）',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_job_phone` (`provider_job_id`,`phone`),
  KEY `idx_subject` (`subject_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='一知任务主体映射';

-- ---------- llm_usage_log ----------
CREATE TABLE IF NOT EXISTS `llm_usage_log` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `scene` varchar(16) NOT NULL COMMENT '场景：feishu/wecom/dingtalk/cli/analyzer',
  `thread_id` varchar(128) DEFAULT NULL COMMENT '会话/员工标识，分析任务为空',
  `model` varchar(64) NOT NULL COMMENT '使用的模型名称',
  `prompt_preview` varchar(100) DEFAULT NULL COMMENT '用户输入前 50 字摘要（手机号已打码）',
  `prompt_tokens` int unsigned NOT NULL DEFAULT '0' COMMENT '输入 token',
  `completion_tokens` int unsigned NOT NULL DEFAULT '0' COMMENT '输出 token',
  `total_tokens` int unsigned NOT NULL DEFAULT '0' COMMENT '输入 + 输出 token',
  `created_at` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) COMMENT '记录时间',
  PRIMARY KEY (`id`),
  KEY `idx_created_at` (`created_at`),
  KEY `idx_scene_created` (`scene`,`created_at`),
  KEY `idx_thread_created` (`thread_id`,`created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='LLM 调用用量记录表';

-- ---------- subject ----------
CREATE TABLE IF NOT EXISTS `subject` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `subject_key` varchar(36) NOT NULL COMMENT '主体唯一业务标识（UUID v4）',
  `version` varchar(32) NOT NULL COMMENT '档案版本：DEMO_V1/QICHACHA_V1/VEHICLE_V1',
  `subject_name` varchar(255) NOT NULL COMMENT '主体名称',
  `external_id` varchar(128) DEFAULT NULL COMMENT '外部数据源唯一标识，例如统一社会信用代码',
  `note` text COMMENT '备注',
  `call_times` int unsigned NOT NULL DEFAULT '0' COMMENT '累计通话次数',
  `last_call_at` datetime DEFAULT NULL COMMENT '最近通话时间',
  `best_intent_level` varchar(16) DEFAULT NULL COMMENT '历史最高意向：HIGH/MEDIUM/LOW/INVALID',
  `last_intent_level` varchar(16) DEFAULT NULL COMMENT '最近意向：HIGH/MEDIUM/LOW/INVALID',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_subject_key` (`subject_key`),
  UNIQUE KEY `uk_version_external` (`version`,`external_id`),
  KEY `idx_subject_name` (`subject_name`),
  KEY `idx_version` (`version`),
  KEY `idx_last_call` (`last_call_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='统一主体基本信息表';

-- ---------- subject_profile_data ----------
CREATE TABLE IF NOT EXISTS `subject_profile_data` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `subject_key` varchar(36) NOT NULL COMMENT '关联主体业务键（UUID v4）',
  `custom_fields` json NOT NULL COMMENT '动态扩展属性，按 version 的字段定义解释',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_profile_subject` (`subject_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='统一主体扩展档案表';

-- ---------- profile_field_definition ----------
CREATE TABLE IF NOT EXISTS `profile_field_definition` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
  `version` varchar(32) NOT NULL COMMENT '所属档案版本',
  `field_key` varchar(32) NOT NULL COMMENT '稳定字段键，例如 field_01',
  `field_name` varchar(100) NOT NULL COMMENT '字段中文名称',
  `data_type` varchar(20) NOT NULL COMMENT 'STRING/TEXT/INTEGER/DECIMAL/DATE/BOOLEAN/ENUM',
  `description` text COMMENT '字段业务含义，提供给 Agent 理解',
  `agent_visible` tinyint NOT NULL DEFAULT '1' COMMENT '是否提供给 Agent：0否 1是',
  `is_searchable` tinyint NOT NULL DEFAULT '0' COMMENT '是否允许检索：本期全部为 0',
  `is_enabled` tinyint NOT NULL DEFAULT '1' COMMENT '是否启用：0否 1是',
  `sort_order` int NOT NULL DEFAULT '0' COMMENT '展示顺序',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_version_field` (`version`,`field_key`),
  KEY `idx_version_sort` (`version`,`sort_order`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='档案字段定义表';

-- ---------- dingtalk_user ----------
CREATE TABLE IF NOT EXISTS `dingtalk_user` (
  `user_id` varchar(64) NOT NULL COMMENT '钉钉明文 userId，主键',
  `person_id` bigint unsigned DEFAULT NULL COMMENT '人员主表 person.id',
  `union_id` varchar(64) DEFAULT NULL COMMENT '钉钉 unionId，创建待办用',
  `name` varchar(64) DEFAULT NULL COMMENT '姓名',
  `mobile` varchar(32) DEFAULT NULL COMMENT '手机号（权限允许时同步）',
  `title` varchar(128) DEFAULT NULL COMMENT '职位',
  `department_ids` json DEFAULT NULL COMMENT '所属部门 ID 列表',
  `department_names` varchar(255) DEFAULT NULL COMMENT '部门名称，冗余便于展示',
  `status` tinyint NOT NULL DEFAULT '0' COMMENT '钉钉用户状态原始值',
  `is_deleted` tinyint NOT NULL DEFAULT '0' COMMENT '软删除：0正常 1已离职或不在授权范围',
  `synced_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '最近一次同步时间',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '本地创建时间',
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '本地更新时间',
  `raw_json` json DEFAULT NULL COMMENT '钉钉接口原始单条报文',
  PRIMARY KEY (`user_id`),
  KEY `idx_union_id` (`union_id`),
  KEY `idx_name` (`name`),
  KEY `idx_is_deleted` (`is_deleted`),
  KEY `idx_synced_at` (`synced_at`),
  KEY `idx_person_id` (`person_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='钉钉成员通讯录本地缓存';

-- ---------- wecom_user ----------
CREATE TABLE IF NOT EXISTS `wecom_user` (
  `open_user_id` varchar(128) NOT NULL COMMENT '机器人维度用户 ID（wot...），收发消息都用它',
  `person_id` bigint unsigned DEFAULT NULL COMMENT '人员主表 person.id',
  `userid` varchar(64) DEFAULT NULL COMMENT '明文工号，未配置自建应用时为空',
  `name` varchar(64) DEFAULT NULL COMMENT '姓名（有则记录）',
  `source` varchar(16) NOT NULL DEFAULT 'callback' COMMENT '来源：callback 首次对话 / manual 手工维护',
  `first_seen_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '首次采集时间',
  `last_seen_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '最近一次对话时间',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`open_user_id`),
  KEY `idx_userid` (`userid`),
  KEY `idx_name` (`name`),
  KEY `idx_person_id` (`person_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='企业微信成员本地缓存（机器人维度 ID）';

-- ---------- wecom_notify_outbox ----------
CREATE TABLE IF NOT EXISTS `wecom_notify_outbox` (
  `id` bigint NOT NULL AUTO_INCREMENT,
  `open_user_id` varchar(128) NOT NULL COMMENT '接收人 wot ID',
  `content` text NOT NULL COMMENT 'Markdown 正文',
  `status` varchar(16) NOT NULL DEFAULT 'PENDING' COMMENT 'PENDING/SENDING/SENT/FAILED',
  `retry_count` int NOT NULL DEFAULT '0',
  `error_msg` varchar(512) DEFAULT NULL,
  `sending_at` datetime DEFAULT NULL COMMENT '抢占时间，用于超时回收',
  `sent_at` datetime DEFAULT NULL,
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_status` (`status`),
  KEY `idx_open_user` (`open_user_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='企微零散通知出站队列（撤回提醒等）';

-- ---------- DEMO_V1 字段定义 ----------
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

