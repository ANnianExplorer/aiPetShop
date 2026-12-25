-- ============================================================
-- PetLumina 数据库初始化脚本（全量 schema，对齐 v2.24）
-- 用法: mysql -u root -p < backend/sql/init.sql
--
-- 约定：
--   1. 本文件 = 全新环境的完整 schema，跑完即得当前版本（30 张表）。
--   2. 已有库不要用本文件做升级：CREATE TABLE IF NOT EXISTS 不会补列。
--      升级请按版本顺序执行 backend/sql/v2.*.sql。
--   3. v2.10–v2.24 迁移脚本保留，用于已有环境升级与历史追溯。
--   4. 种子敏感词随表写入（INSERT IGNORE），重复执行不会重复插入。
-- ============================================================

CREATE DATABASE IF NOT EXISTS `petlumina` DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE `petlumina`;

-- 用户表
CREATE TABLE IF NOT EXISTS `user` (
    `id` BIGINT NOT NULL COMMENT '主键ID',
    `phone` VARCHAR(20) DEFAULT NULL COMMENT '手机号',
    `email` VARCHAR(100) DEFAULT NULL COMMENT '邮箱',
    `password` VARCHAR(100) NOT NULL COMMENT '密码(BCrypt)',
    `nickname` VARCHAR(50) DEFAULT NULL COMMENT '昵称',
    `avatar` VARCHAR(500) DEFAULT NULL COMMENT '头像URL',
    `bio` VARCHAR(500) DEFAULT NULL COMMENT '个人简介',
    `location` VARCHAR(100) DEFAULT NULL COMMENT '所在地',
    `role` VARCHAR(20) NOT NULL DEFAULT 'user' COMMENT '角色: user/admin',
    `status` TINYINT NOT NULL DEFAULT 1 COMMENT '状态: 0=禁用 1=正常',
    `create_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `update_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    `is_delete` TINYINT NOT NULL DEFAULT 0 COMMENT '逻辑删除: 0=未删除 1=已删除',
    PRIMARY KEY (`id`),
    UNIQUE KEY `uk_phone` (`phone`),
    UNIQUE KEY `uk_email` (`email`),
    KEY `idx_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='用户表';

-- 宠物表
CREATE TABLE IF NOT EXISTS `pet` (
    `id` BIGINT NOT NULL COMMENT '主键ID',
    `user_id` BIGINT NOT NULL COMMENT '所属用户ID',
    `name` VARCHAR(50) NOT NULL COMMENT '宠物名称',
    `avatar` VARCHAR(500) DEFAULT NULL COMMENT '头像URL',
    `type` VARCHAR(10) NOT NULL COMMENT '类型: dog/cat/other',
    `breed` VARCHAR(50) DEFAULT NULL COMMENT '品种',
    `age` VARCHAR(20) DEFAULT NULL COMMENT '年龄',
    `health_score` INT DEFAULT 100 COMMENT '健康评分',
    `today_steps` INT DEFAULT 0 COMMENT '今日步数',
    `feeding_count` INT DEFAULT 0 COMMENT '已喂食次数',
    `feeding_total` INT DEFAULT 0 COMMENT '计划喂食次数',
    `notes` VARCHAR(500) DEFAULT NULL COMMENT '备注',
    `create_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `update_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    `is_delete` TINYINT NOT NULL DEFAULT 0 COMMENT '逻辑删除',
    PRIMARY KEY (`id`),
    KEY `idx_user_id` (`user_id`),
    KEY `idx_type` (`type`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='宠物表';

-- 健康记录表
CREATE TABLE IF NOT EXISTS `health_record` (
    `id` BIGINT NOT NULL COMMENT '主键ID',
    `pet_id` BIGINT NOT NULL COMMENT '关联宠物ID',
    `date` DATE NOT NULL COMMENT '记录日期',
    `heart_rate` INT DEFAULT NULL COMMENT '心率(bpm)',
    `sleep_hours` DECIMAL(4,1) DEFAULT NULL COMMENT '睡眠时长(小时)',
    `steps` INT DEFAULT NULL COMMENT '步数',
    `calories` INT DEFAULT NULL COMMENT '卡路里消耗',
    `exercise` INT DEFAULT NULL COMMENT '运动时长(分钟)',
    `weight` DECIMAL(5,2) DEFAULT NULL COMMENT '体重(kg)',
    `water_intake` INT DEFAULT NULL COMMENT '饮水量(ml)',
    `mood` VARCHAR(10) DEFAULT NULL COMMENT '心情: happy/normal/tired/active',
    `create_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    PRIMARY KEY (`id`),
    KEY `idx_pet_id` (`pet_id`),
    KEY `idx_date` (`date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='健康记录表';

-- 健康计划表
CREATE TABLE IF NOT EXISTS `health_plan` (
    `id` BIGINT NOT NULL COMMENT '主键ID',
    `pet_id` BIGINT NOT NULL COMMENT '关联宠物ID',
    `type` VARCHAR(20) NOT NULL COMMENT '计划类型: feeding/exercise/medical/grooming/training',
    `title` VARCHAR(100) NOT NULL COMMENT '计划标题',
    `time` VARCHAR(10) DEFAULT NULL COMMENT '执行时间',
    `frequency` VARCHAR(10) NOT NULL DEFAULT 'daily' COMMENT '频率: daily/weekly/monthly',
    `standard` VARCHAR(20) DEFAULT NULL COMMENT '完成标准类型',
    `standard_value` INT DEFAULT NULL COMMENT '目标值',
    `notes` VARCHAR(500) DEFAULT NULL COMMENT '备注',
    `is_active` TINYINT NOT NULL DEFAULT 1 COMMENT '是否启用: 0=停用 1=启用',
    `create_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `is_delete` TINYINT NOT NULL DEFAULT 0 COMMENT '逻辑删除',
    PRIMARY KEY (`id`),
    KEY `idx_pet_id` (`pet_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='健康计划表';

-- 生活记录表
CREATE TABLE IF NOT EXISTS `log_entry` (
    `id` BIGINT NOT NULL COMMENT '主键ID',
    `user_id` BIGINT NOT NULL COMMENT '发布者ID',
    `pet_id` BIGINT DEFAULT NULL COMMENT '关联宠物ID',
    `type` VARCHAR(20) NOT NULL COMMENT '记录类型: feeding/walking/grooming/medical/other',
    `title` VARCHAR(100) NOT NULL COMMENT '标题',
    `content` TEXT COMMENT '内容描述',
    `images` JSON COMMENT '图片URL列表',
    `tags` JSON COMMENT '标签列表',
    `likes` INT NOT NULL DEFAULT 0 COMMENT '点赞数',
    `create_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `update_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    `is_delete` TINYINT NOT NULL DEFAULT 0 COMMENT '逻辑删除',
    PRIMARY KEY (`id`),
    KEY `idx_user_id` (`user_id`),
    KEY `idx_pet_id` (`pet_id`),
    KEY `idx_type` (`type`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='生活记录表';

-- 社区帖子表
CREATE TABLE IF NOT EXISTS `post` (
    `id` BIGINT NOT NULL COMMENT '主键ID',
    `author_id` BIGINT NOT NULL COMMENT '作者ID',
    `content` TEXT NOT NULL COMMENT '帖子内容',
    `images` JSON COMMENT '图片列表',
    `tags` JSON COMMENT '标签',
    `category` VARCHAR(20) DEFAULT NULL COMMENT '分类: 猫咪/狗狗/异宠/医疗健康',
    `topic_id` BIGINT DEFAULT NULL COMMENT '所属话题ID',
    `likes` INT NOT NULL DEFAULT 0 COMMENT '点赞数',
    `comments` INT NOT NULL DEFAULT 0 COMMENT '评论数',
    `create_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `update_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    `is_delete` TINYINT NOT NULL DEFAULT 0 COMMENT '逻辑删除',
    PRIMARY KEY (`id`),
    KEY `idx_author_id` (`author_id`),
    KEY `idx_category` (`category`),
    KEY `idx_topic_id` (`topic_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='社区帖子表';

-- 话题表
CREATE TABLE IF NOT EXISTS `topic` (
    `id` BIGINT NOT NULL COMMENT '主键ID',
    `title` VARCHAR(100) NOT NULL COMMENT '话题标题',
    `description` TEXT COMMENT '话题描述',
    `image` VARCHAR(500) DEFAULT NULL COMMENT '封面图',
    `category` VARCHAR(20) DEFAULT NULL COMMENT '分类',
    `post_count` INT NOT NULL DEFAULT 0 COMMENT '帖子数量',
    `follower_count` INT NOT NULL DEFAULT 0 COMMENT '关注数',
    `create_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `is_delete` TINYINT NOT NULL DEFAULT 0 COMMENT '逻辑删除',
    PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='话题表';

-- 评论表
CREATE TABLE IF NOT EXISTS `comment` (
    `id` BIGINT NOT NULL COMMENT '主键ID',
    `post_id` BIGINT NOT NULL COMMENT '所属帖子ID',
    `user_id` BIGINT NOT NULL COMMENT '评论者ID',
    `content` TEXT NOT NULL COMMENT '评论内容',
    `parent_id` BIGINT DEFAULT NULL COMMENT '父评论ID(NULL=顶级评论)',
    `likes` INT NOT NULL DEFAULT 0 COMMENT '点赞数',
    `create_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `is_delete` TINYINT NOT NULL DEFAULT 0 COMMENT '逻辑删除',
    PRIMARY KEY (`id`),
    KEY `idx_post_id` (`post_id`),
    KEY `idx_user_id` (`user_id`),
    KEY `idx_parent_id` (`parent_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='评论表';

-- 提醒表
CREATE TABLE IF NOT EXISTS `reminder` (
    `id` BIGINT NOT NULL COMMENT '主键ID',
    `user_id` BIGINT NOT NULL COMMENT '所属用户ID',
    `pet_id` BIGINT DEFAULT NULL COMMENT '关联宠物ID',
    `title` VARCHAR(100) NOT NULL COMMENT '提醒标题',
    `type` VARCHAR(20) NOT NULL COMMENT '类型: medical/daily/activity',
    `remind_time` DATETIME DEFAULT NULL COMMENT '提醒时间',
    `location` VARCHAR(100) DEFAULT NULL COMMENT '地点',
    `repeat_type` VARCHAR(10) NOT NULL DEFAULT 'none' COMMENT '重复类型: none/daily/weekly/monthly',
    `notes` VARCHAR(500) DEFAULT NULL COMMENT '备注',
    `is_completed` TINYINT NOT NULL DEFAULT 0 COMMENT '是否完成: 0=未完成 1=已完成',
    `create_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `update_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    `is_delete` TINYINT NOT NULL DEFAULT 0 COMMENT '逻辑删除',
    PRIMARY KEY (`id`),
    KEY `idx_user_id` (`user_id`),
    KEY `idx_pet_id` (`pet_id`),
    KEY `idx_remind_time` (`remind_time`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='提醒表';

-- 通知表
CREATE TABLE IF NOT EXISTS `notification` (
    `id` BIGINT NOT NULL COMMENT '主键ID',
    `user_id` BIGINT NOT NULL COMMENT '接收用户ID (0=系统广播)',
    `type` VARCHAR(20) NOT NULL COMMENT '通知类型: reminder/social/health/system',
    `title` VARCHAR(100) NOT NULL COMMENT '通知标题',
    `content` TEXT COMMENT '通知内容',
    `is_read` TINYINT NOT NULL DEFAULT 0 COMMENT '是否已读: 0=未读 1=已读',
    `status` TINYINT NOT NULL DEFAULT 1 COMMENT '状态: 0=草稿/未发布 1=已发布',
    `is_delete` TINYINT NOT NULL DEFAULT 0 COMMENT '逻辑删除: 0=未删除 1=已删除',
    `related_id` BIGINT DEFAULT NULL COMMENT '关联业务ID',
    `create_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    PRIMARY KEY (`id`),
    KEY `idx_user_id` (`user_id`),
    KEY `idx_is_read` (`is_read`),
    KEY `idx_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='通知表';

-- 关注关系表
CREATE TABLE IF NOT EXISTS `user_follow` (
    `id` BIGINT NOT NULL COMMENT '主键ID',
    `user_id` BIGINT NOT NULL COMMENT '关注者ID',
    `follow_user_id` BIGINT NOT NULL COMMENT '被关注者ID',
    `create_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '关注时间',
    PRIMARY KEY (`id`),
    UNIQUE KEY `uk_user_follow` (`user_id`, `follow_user_id`),
    KEY `idx_follow_user_id` (`follow_user_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='关注关系表';

-- 点赞记录表
CREATE TABLE IF NOT EXISTS `like_record` (
    `id` BIGINT NOT NULL COMMENT '主键ID',
    `user_id` BIGINT NOT NULL COMMENT '用户ID',
    `target_id` BIGINT NOT NULL COMMENT '目标ID',
    `target_type` VARCHAR(10) NOT NULL COMMENT '目标类型: post/log',
    `create_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    PRIMARY KEY (`id`),
    UNIQUE KEY `uk_user_target` (`user_id`, `target_id`, `target_type`),
    KEY `idx_target` (`target_id`, `target_type`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='点赞记录表';

-- 收藏记录表
CREATE TABLE IF NOT EXISTS `favorite_record` (
    `id` BIGINT NOT NULL COMMENT '主键ID',
    `user_id` BIGINT NOT NULL COMMENT '用户ID',
    `target_id` BIGINT NOT NULL COMMENT '目标ID',
    `target_type` VARCHAR(10) NOT NULL COMMENT '目标类型: post/log',
    `create_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    PRIMARY KEY (`id`),
    UNIQUE KEY `uk_user_target` (`user_id`, `target_id`, `target_type`),
    KEY `idx_target` (`target_id`, `target_type`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='收藏记录表';

-- 话题关注表
CREATE TABLE IF NOT EXISTS `topic_follow` (
    `id` BIGINT NOT NULL COMMENT '主键ID',
    `user_id` BIGINT NOT NULL COMMENT '用户ID',
    `topic_id` BIGINT NOT NULL COMMENT '话题ID',
    `create_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    PRIMARY KEY (`id`),
    UNIQUE KEY `uk_user_topic` (`user_id`, `topic_id`),
    KEY `idx_topic_id` (`topic_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='话题关注表';

-- ============================================================
-- Pet-Agent 会话与运行轨迹（v2.10 + v2.12 幂等键合并）
-- ============================================================

-- 1. 会话：一个用户在一个通道上与 Agent 的一段连续对话
CREATE TABLE IF NOT EXISTS `agent_session` (
    `id` BIGINT NOT NULL COMMENT '会话ID(雪花)',
    `user_id` BIGINT NOT NULL COMMENT '所属用户ID',
    `pet_id` BIGINT DEFAULT NULL COMMENT '对话聚焦的宠物ID(可空=未指定)',
    `title` VARCHAR(128) NOT NULL DEFAULT '新对话' COMMENT '会话标题',
    `channel` VARCHAR(16) NOT NULL DEFAULT 'app' COMMENT '通道: app/admin/desktop',
    `status` TINYINT NOT NULL DEFAULT 1 COMMENT '状态: 1=活跃 0=归档',
    `message_count` INT NOT NULL DEFAULT 0 COMMENT '消息条数(冗余,便于列表排序)',
    `total_tokens` BIGINT NOT NULL DEFAULT 0 COMMENT '累计token(计费口径)',
    `last_message_time` DATETIME DEFAULT NULL COMMENT '最后一条消息时间',
    `is_delete` TINYINT NOT NULL DEFAULT 0 COMMENT '逻辑删除: 0=未删除 1=已删除',
    `create_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `update_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    PRIMARY KEY (`id`),
    KEY `idx_user_last` (`user_id`, `last_message_time`),
    KEY `idx_pet` (`pet_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Agent会话表';

-- 2. 消息：用户/助手/工具结果，业务真源
CREATE TABLE IF NOT EXISTS `agent_message` (
    `id` BIGINT NOT NULL COMMENT '消息ID(雪花)',
    `session_id` BIGINT NOT NULL COMMENT '会话ID',
    `run_id` BIGINT DEFAULT NULL COMMENT '所属运行ID(用户消息为空)',
    `role` VARCHAR(16) NOT NULL COMMENT '角色: user/assistant/system/tool',
    `content` MEDIUMTEXT NOT NULL COMMENT '消息正文(markdown)',
    `content_type` VARCHAR(16) NOT NULL DEFAULT 'text' COMMENT '类型: text/markdown/card',
    `tokens` INT NOT NULL DEFAULT 0 COMMENT '该消息消耗token',
    `citations` JSON DEFAULT NULL COMMENT '引用: [{"kind":"doc|record","id":"...","label":"...","locator":"page=3|t=93s"}]',
    `meta` JSON DEFAULT NULL COMMENT '扩展: route/tool_name/latency_ms 等',
    `is_delete` TINYINT NOT NULL DEFAULT 0 COMMENT '逻辑删除',
    `create_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    PRIMARY KEY (`id`),
    KEY `idx_session_time` (`session_id`, `create_time`),
    KEY `idx_run` (`run_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Agent消息表';

-- 3. 运行：一次用户提问触发的完整执行（可回放、可计费）
--    user_id + idempotency_key 是 v2.12 的客户端重试幂等键
CREATE TABLE IF NOT EXISTS `agent_run` (
    `id` BIGINT NOT NULL COMMENT '运行ID(雪花)',
    `session_id` BIGINT NOT NULL COMMENT '会话ID',
    `user_id` BIGINT NOT NULL DEFAULT 0 COMMENT '会话所属用户(冗余,用于幂等键)',
    `user_message_id` BIGINT DEFAULT NULL COMMENT '触发该运行的用户消息ID',
    `intent` VARCHAR(64) DEFAULT NULL COMMENT '识别到的意图(health/log/reminder/chat...)',
    `route` VARCHAR(8) NOT NULL DEFAULT 'L1' COMMENT '调度层级: L1直答/L2 ReAct/L3 Plan',
    `status` VARCHAR(16) NOT NULL DEFAULT 'running' COMMENT '状态: running/succeeded/failed/interrupted',
    `model` VARCHAR(64) DEFAULT NULL COMMENT '使用的模型',
    `idempotency_key` VARCHAR(64) DEFAULT NULL COMMENT '幂等键(客户端生成,同一用户内唯一)',
    `prompt_tokens` INT NOT NULL DEFAULT 0 COMMENT '输入token',
    `completion_tokens` INT NOT NULL DEFAULT 0 COMMENT '输出token',
    `latency_ms` INT NOT NULL DEFAULT 0 COMMENT '端到端耗时',
    `error` VARCHAR(512) DEFAULT NULL COMMENT '失败原因',
    `error_code` VARCHAR(64) DEFAULT NULL COMMENT '终态错误码(失败/取消,事件日志过期后回放用)',
    `create_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `update_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    PRIMARY KEY (`id`),
    KEY `idx_session_time` (`session_id`, `create_time`),
    UNIQUE KEY `uk_idem` (`user_id`, `idempotency_key`),
    KEY `idx_user_time` (`user_id`, `create_time`),
    KEY `idx_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Agent运行表';

-- 4. 步骤：运行内部的每一次 LLM 调用 / 工具调用 / 检索
CREATE TABLE IF NOT EXISTS `agent_step` (
    `id` BIGINT NOT NULL COMMENT '步骤ID(雪花)',
    `run_id` BIGINT NOT NULL COMMENT '运行ID',
    `seq` INT NOT NULL COMMENT '步骤序号(从1开始)',
    `kind` VARCHAR(16) NOT NULL COMMENT '类型: llm/tool/retrieve/reflect',
    `name` VARCHAR(64) DEFAULT NULL COMMENT '名称(工具名/节点名)',
    `input` JSON DEFAULT NULL COMMENT '入参(已脱敏)',
    `output_digest` VARCHAR(512) DEFAULT NULL COMMENT '出参摘要(前512字符,避免大字段)',
    `status` VARCHAR(16) NOT NULL DEFAULT 'ok' COMMENT '状态: ok/error/skipped',
    `latency_ms` INT NOT NULL DEFAULT 0 COMMENT '耗时',
    `error` VARCHAR(512) DEFAULT NULL COMMENT '错误信息',
    `create_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    PRIMARY KEY (`id`),
    UNIQUE KEY `uk_run_seq` (`run_id`, `seq`),
    KEY `idx_kind` (`kind`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Agent步骤表';

-- 5. 工具审计：谁在什么运行里调了什么工具、成没成功（只存入参摘要，不留原文）
CREATE TABLE IF NOT EXISTS `tool_call_log` (
    `id` BIGINT NOT NULL COMMENT '审计记录ID(雪花)',
    `run_id` BIGINT NOT NULL COMMENT '运行ID',
    `tool_name` VARCHAR(64) NOT NULL COMMENT '工具名',
    `args_digest` VARCHAR(64) NOT NULL COMMENT '入参摘要(sha256 前16位,不存原文,防敏感信息落库)',
    `ok` TINYINT NOT NULL DEFAULT 1 COMMENT '是否成功: 1=成功 0=失败',
    `error_code` VARCHAR(64) DEFAULT NULL COMMENT '失败错误码(如 invalid_arguments/backend_error)',
    `latency_ms` INT NOT NULL DEFAULT 0 COMMENT '工具耗时',
    `create_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    PRIMARY KEY (`id`),
    KEY `idx_run` (`run_id`),
    KEY `idx_tool_time` (`tool_name`, `create_time`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Agent工具调用审计表';

-- ============================================================
-- Pet-Agent 长期记忆（v2.11 + v2.19 情景记忆列合并）
-- ============================================================

-- 事实记忆：一条 (user_id, pet_id, fact_key) 只允许一行
CREATE TABLE IF NOT EXISTS `memory_fact` (
    `id` BIGINT NOT NULL COMMENT '记忆ID(雪花)',
    `user_id` BIGINT NOT NULL COMMENT '所属用户ID',
    `pet_id` BIGINT NOT NULL DEFAULT 0 COMMENT '宠物ID；0=未指定宠物(唯一键里不能用 NULL)',
    `fact_key` VARCHAR(64) NOT NULL COMMENT '事实类型: pet_name/pet_age/pet_weight/allergy/food_avoid/food_like/vaccine',
    `fact_value` VARCHAR(255) NOT NULL COMMENT '事实值(已归一化的短文本)',
    `confidence` DECIMAL(3,2) NOT NULL DEFAULT 0.80 COMMENT '置信度 0~1，低于阈值不参与召回',
    `source` VARCHAR(32) NOT NULL DEFAULT 'conversation' COMMENT '来源: conversation/manual/import',
    `is_delete` TINYINT NOT NULL DEFAULT 0 COMMENT '逻辑删除: 0=有效 1=已删除',
    `create_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `update_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    PRIMARY KEY (`id`),
    UNIQUE KEY `uk_user_pet_key` (`user_id`, `pet_id`, `fact_key`),
    KEY `idx_user_update` (`user_id`, `pet_id`, `update_time`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Agent长期事实记忆';

-- 情景记忆：一次值得记住的事件（不参与精确问答，用于"上次那件事"类回忆）
-- kind / source_message_id 是 v2.19 补的事件类型与来源消息
-- v2.23 起幂等键升级为 (user_id, source_message_id, kind)：同一条消息可记多个不同类型的情景
-- v2.24 起幂等键再补 source_index：同一条消息、同 kind 的多次发生按出现顺序各记一行
CREATE TABLE IF NOT EXISTS `memory_episode` (
    `id` BIGINT NOT NULL COMMENT '情景ID(雪花)',
    `user_id` BIGINT NOT NULL COMMENT '所属用户ID',
    `pet_id` BIGINT NOT NULL DEFAULT 0 COMMENT '宠物ID；0=未指定',
    `session_id` BIGINT DEFAULT NULL COMMENT '来源会话ID',
    `kind` VARCHAR(32) NOT NULL DEFAULT '' COMMENT '事件类型：bath/deworm/vaccine/...',
    `source_message_id` BIGINT NULL COMMENT '写入这条往事的用户消息 id',
    `source_index` INT NOT NULL DEFAULT 0 COMMENT '同消息内同 kind 的出现序号(0起)',
    `summary` VARCHAR(512) NOT NULL COMMENT '一句话摘要(给模型读)',
    `detail` JSON DEFAULT NULL COMMENT '结构化细节: {key: value}',
    `occurred_at` DATETIME NOT NULL COMMENT '事件发生时间(不是入库时间)',
    `embedding_id` VARCHAR(64) DEFAULT NULL COMMENT '向量库中的ID(doc_id 或 pgvector 主键)',
    `is_delete` TINYINT NOT NULL DEFAULT 0 COMMENT '逻辑删除',
    `create_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '入库时间',
    PRIMARY KEY (`id`),
    UNIQUE KEY `uk_source_message_kind_index` (`user_id`, `source_message_id`, `kind`, `source_index`),
    KEY `idx_user_occurred` (`user_id`, `pet_id`, `occurred_at`),
    KEY `idx_session` (`session_id`),
    KEY `idx_user_kind` (`user_id`, `pet_id`, `kind`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Agent长期情景记忆';

-- ============================================================
-- 通知已读（v2.13）
-- 广播（user_id = 0）不再复制，已读状态记在独立表
-- ============================================================

CREATE TABLE IF NOT EXISTS notification_read (
    id BIGINT NOT NULL COMMENT '主键',
    user_id BIGINT NOT NULL COMMENT '用户 id',
    notification_id BIGINT NOT NULL COMMENT '被读的通知/广播 id',
    create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '首次已读时间',
    PRIMARY KEY (id),
    UNIQUE KEY uk_user_notification (user_id, notification_id),
    KEY idx_user (user_id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci COMMENT = '通知已读记录';

-- ============================================================
-- 违规管理（v2.15）
-- ============================================================

CREATE TABLE IF NOT EXISTS sensitive_word (
    id BIGINT NOT NULL COMMENT '主键',
    word VARCHAR(64) NOT NULL COMMENT '敏感词',
    category VARCHAR(20) DEFAULT NULL COMMENT '分类：spam/fraud/violent/other',
    level VARCHAR(20) DEFAULT NULL COMMENT '风险等级：critical/high/medium/low',
    hit_count INT DEFAULT 0 COMMENT '命中次数',
    status TINYINT DEFAULT 1 COMMENT '状态：1 启用，0 禁用',
    create_time DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    update_time DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    is_delete TINYINT DEFAULT 0 COMMENT '逻辑删除：0 正常，1 已删除',
    PRIMARY KEY (id),
    UNIQUE KEY uk_word (word)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci COMMENT = '敏感词库';

CREATE TABLE IF NOT EXISTS violation_record (
    id BIGINT NOT NULL COMMENT '主键',
    target_type VARCHAR(20) DEFAULT NULL COMMENT '目标类型：post/comment',
    target_id BIGINT DEFAULT NULL COMMENT '目标 id（创建时被拦截则为空）',
    content_snapshot VARCHAR(500) DEFAULT NULL COMMENT '违规内容快照（截断 500）',
    author_id BIGINT DEFAULT NULL COMMENT '发布者用户 id',
    reason VARCHAR(100) DEFAULT NULL COMMENT '违规原因',
    word VARCHAR(64) DEFAULT NULL COMMENT '命中的敏感词',
    status TINYINT DEFAULT 0 COMMENT '状态：0 待处理，1 已处理',
    create_time DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    update_time DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    is_delete TINYINT DEFAULT 0 COMMENT '逻辑删除：0 正常，1 已删除',
    PRIMARY KEY (id),
    KEY idx_status_time (status, create_time),
    KEY idx_author (author_id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci COMMENT = '违规记录';

-- 种子敏感词（INSERT IGNORE：重复执行不会报错，也不会重复插入）
INSERT IGNORE INTO sensitive_word (id, word, category, level, hit_count, status) VALUES
    (1, '广告引流', 'spam', 'high', 0, 1),
    (2, '加微信', 'spam', 'high', 0, 1),
    (3, '免费领养', 'fraud', 'medium', 0, 1),
    (4, '低价转让', 'fraud', 'medium', 0, 1),
    (5, '虐待', 'violent', 'critical', 0, 1),
    (6, '毒杀', 'violent', 'critical', 0, 1);

-- ============================================================
-- 文档问答（v2.16）
-- embedding 存 JSON 浮点数组；dim 用于识别换模型后的旧向量
-- ============================================================

CREATE TABLE IF NOT EXISTS `doc_file`
(
    `id`          BIGINT       NOT NULL COMMENT '雪花 ID',
    `user_id`     BIGINT       NOT NULL COMMENT '归属用户',
    `pet_id`      BIGINT       NULL COMMENT '归属宠物（可空）',
    `name`        VARCHAR(255) NOT NULL COMMENT '原始文件名',
    `mime`        VARCHAR(128) NOT NULL DEFAULT '' COMMENT 'MIME',
    `size_bytes`  INT          NOT NULL DEFAULT 0 COMMENT '字节数',
    `sha256`      CHAR(64)     NOT NULL COMMENT '内容摘要，用于去重',
    `storage_key` VARCHAR(512) NOT NULL DEFAULT '' COMMENT '对象存储键',
    `status`      TINYINT      NOT NULL DEFAULT 0 COMMENT '0 queued 1 parsing 2 ready 3 failed 4 unsupported',
    `error`       VARCHAR(512) NULL COMMENT '失败原因',
    `chunk_count` INT          NOT NULL DEFAULT 0 COMMENT '切片数',
    `create_time` DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `update_time` DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    `is_delete`   TINYINT      NOT NULL DEFAULT 0,
    PRIMARY KEY (`id`),
    UNIQUE KEY `uk_user_sha` (`user_id`, `sha256`),
    KEY `idx_user_time` (`user_id`, `create_time`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci COMMENT ='用户上传的文档';

CREATE TABLE IF NOT EXISTS `doc_chunk`
(
    `id`          BIGINT      NOT NULL COMMENT '雪花 ID',
    `file_id`     BIGINT      NOT NULL COMMENT '所属文档',
    `user_id`     BIGINT      NOT NULL COMMENT '冗余用户，检索强制按它过滤',
    `pet_id`      BIGINT      NULL COMMENT '冗余宠物',
    `chunk_index` INT         NOT NULL DEFAULT 0 COMMENT '块序号',
    `locator`     VARCHAR(64) NOT NULL DEFAULT '' COMMENT '页码/时间戳/偏移，供引用回跳',
    `content`     TEXT        NOT NULL COMMENT '块正文',
    `token_hint`  INT         NOT NULL DEFAULT 0 COMMENT '字符数，粗略 token 估算',
    `embedding`   MEDIUMTEXT  NULL COMMENT 'JSON 浮点数组',
    `dim`         INT         NOT NULL DEFAULT 0 COMMENT '向量维度',
    `create_time` DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (`id`),
    KEY `idx_file` (`file_id`),
    KEY `idx_user` (`user_id`, `pet_id`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci COMMENT ='文档切片与向量';

-- ============================================================
-- 宠物画像（v2.17）
-- 追加式快照：不覆盖历史，保留最近 N 版
-- ============================================================

CREATE TABLE IF NOT EXISTS `profile_snapshot` (
  `id` BIGINT NOT NULL COMMENT '雪花 ID',
  `user_id` BIGINT NOT NULL COMMENT '用户 ID',
  `pet_id` BIGINT NOT NULL DEFAULT 0 COMMENT '宠物 ID，0 表示不区分宠物',
  `version` INT NOT NULL COMMENT '同一 (user, pet) 内自增，从 1 开始',
  `data` MEDIUMTEXT NOT NULL COMMENT '画像 JSON（basics/traits/preferences/riskFlags/careGaps/evidence）',
  `fact_count` INT NOT NULL DEFAULT 0 COMMENT '生成本版时用到的事实条数',
  `confidence` DECIMAL(3,2) NOT NULL DEFAULT 0.00 COMMENT '所用事实的加权均值',
  `create_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '生成时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_user_pet_version` (`user_id`, `pet_id`, `version`),
  KEY `idx_latest` (`user_id`, `pet_id`, `version` DESC)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='宠物画像快照（追加式）';

-- ============================================================
-- 管理员统一模型配置（v2.18）
-- 单行配置：id 固定为 1；api_key_cipher 只存密文
-- ============================================================

CREATE TABLE IF NOT EXISTS `agent_model_config` (
  `id` TINYINT NOT NULL COMMENT '固定为 1，单例配置',
  `provider` VARCHAR(32) NOT NULL COMMENT '提供方标识，如 deepseek/openai',
  `base_url` VARCHAR(255) NOT NULL COMMENT 'OpenAI 兼容接口根路径',
  `model` VARCHAR(128) NOT NULL COMMENT '模型 ID',
  `api_key_cipher` TEXT NOT NULL COMMENT 'API Key 密文（v1:...）',
  `enabled` TINYINT(1) NOT NULL DEFAULT 1 COMMENT '是否启用数据库配置',
  `updated_by` VARCHAR(64) NULL COMMENT '最后修改的管理员 ID',
  `update_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '最后修改时间',
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='管理员统一模型配置（单例）';

-- ============================================================
-- 提示词灰度单行配置（v2.20）
-- 无行 = 回退环境变量；有行即生效（percent=0 表示显式关闭）
-- ============================================================

CREATE TABLE IF NOT EXISTS agent_prompt_canary (
    id TINYINT NOT NULL COMMENT '固定 1：全局单行配置',
    canary_version VARCHAR(64) NOT NULL DEFAULT '' COMMENT '金丝雀提示词版本；空 = 未选择',
    percent TINYINT UNSIGNED NOT NULL DEFAULT 0 COMMENT '金丝雀流量百分比 0–100',
    updated_by VARCHAR(64) NULL COMMENT '最后修改人 user_id',
    update_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    CONSTRAINT chk_agent_prompt_canary_single_row CHECK (id = 1),
    CONSTRAINT chk_agent_prompt_canary_percent CHECK (percent <= 100)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='提示词金丝雀单行配置（管理端热改）';

-- ============================================================
-- 通用功能开关（v2.22）
-- 一 key 一行；无行 = 未定义（失败关闭）；空清单 = 该维度不限
-- ============================================================

CREATE TABLE IF NOT EXISTS `agent_feature_flag` (
  `flag_key` VARCHAR(64) NOT NULL COMMENT '开关 key，小写字母开头，可含 ._-',
  `enabled` TINYINT(1) NOT NULL DEFAULT 0 COMMENT '总开关：0=关闭 1=放行',
  `percent` TINYINT UNSIGNED NOT NULL DEFAULT 0 COMMENT '命中百分比 0–100',
  `channels` VARCHAR(255) NOT NULL DEFAULT '' COMMENT '渠道白名单 CSV，空=不限',
  `regions` VARCHAR(255) NOT NULL DEFAULT '' COMMENT '地域白名单 CSV，空=不限',
  `devices` VARCHAR(255) NOT NULL DEFAULT '' COMMENT '设备白名单 CSV，空=不限',
  `description` VARCHAR(200) NOT NULL DEFAULT '' COMMENT '用途说明',
  `updated_by` VARCHAR(64) NULL COMMENT '最后修改的管理员 user_id',
  `update_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '最后修改时间',
  PRIMARY KEY (`flag_key`),
  CONSTRAINT `chk_agent_feature_flag_percent` CHECK (`percent` <= 100)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='通用功能开关（渠道/地域/设备 + 确定性百分比）';
