-- v2.24 情景记忆「同一条消息、同 kind 多次发生」（S1.68 A 刀 / BACKLOG C1 残留）。
--
-- 背景：v2.23 把幂等键升级为 (user_id, source_message_id, kind)，同消息多类型已能
-- 各记一行，但同 kind 只留第一条——「昨天吐了，今天又吐了」会丢第二条。本轮为
-- memory_episode 增加 source_index（同消息内同 kind 的出现序号，0 起），幂等键
-- 升级为 (user_id, source_message_id, kind, source_index)：
--   - 同一 (user, 消息, kind, index) 重复消费 → 命中唯一键，返回已有行；
--   - 同消息、同 kind、不同 index → 各记一行（不同日期也能分开）；
--   - 同消息、不同 kind → 各自从 0 起编号；
--   - 旧数据 source_index 默认 0，正好对应原来留下的首条，无需回填。
--
-- 只执行一次：MySQL 8.0 的 DROP INDEX / ADD UNIQUE KEY 没有 IF [NOT] EXISTS，
-- 重复执行会因索引不存在/已存在而报错。已有库按版本顺序执行（v2.23 之后）；
-- 全新环境直接跑 init.sql（已合并本变更）即可，无需再跑本脚本。
--
-- 执行前建议备份 memory_episode；若历史数据里同一 (user, source_message, kind)
-- 只有一行，新四列唯一键不会产生冲突，可直接执行。
--
-- 回滚（仅在回退到旧代码时；必须先处理 source_index > 0 的行，否则加回三列
-- 唯一键会与 index=0 的行冲突。可先备份并删除这些行，或将其 source_message_id
-- 置 NULL，再执行）：
--   DELETE FROM memory_episode WHERE source_index > 0;
--   ALTER TABLE memory_episode
--       DROP INDEX uk_source_message_kind_index,
--       ADD UNIQUE KEY uk_source_message_kind (user_id, source_message_id, kind),
--       DROP COLUMN source_index;

ALTER TABLE memory_episode
    ADD COLUMN source_index INT NOT NULL DEFAULT 0 COMMENT '同消息内同 kind 的出现序号(0起)' AFTER source_message_id,
    DROP INDEX uk_source_message_kind,
    ADD UNIQUE KEY uk_source_message_kind_index (user_id, source_message_id, kind, source_index);
