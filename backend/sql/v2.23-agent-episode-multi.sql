-- v2.23 情景记忆「同一条消息多事件」（S1.67 B 刀 / BACKLOG C1）。
--
-- 背景：v2.19 的 memory_episode 以 (user_id, source_message_id) 为唯一键，
-- 一条消息只能写一条情景（extract_episode 只取 EPISODE_KINDS 第一个命中类型）。
-- 本轮起一条消息可抽出多个不同类型的情景（最多 5 条，同 kind 只留第一条），
-- 幂等键必须升级为 (user_id, source_message_id, kind)：
--   - 同一条消息、同一个 kind 重复写入 → 命中唯一键，返回已有行；
--   - 同一条消息、不同 kind → 各自一行；
--   - 不同用户之间仍互不影响。
--
-- 只执行一次：MySQL 8.0 的 DROP INDEX / ADD UNIQUE KEY 没有 IF [NOT] EXISTS，
-- 重复执行会因索引不存在/已存在而报错。已有库按版本顺序执行（v2.22 之后）；
-- 全新环境直接跑 init.sql（已合并本变更）即可，无需再跑本脚本。
--
-- 执行前建议备份 memory_episode；若历史数据里同一 source_message_id 只有一行，
-- 新唯一键 (user_id, source_message_id, kind) 不会产生冲突，可直接执行。
--
-- 回滚（仅在回退到旧代码、且库中同一条消息还没有多个 kind 的行时才能成功；
-- 若已有同消息多 kind 的行，需先备份、按 (user_id, source_message_id) 去重或
-- 将多余行 source_message_id 置 NULL，再执行下面的语句）：
--   ALTER TABLE memory_episode
--       DROP INDEX uk_source_message_kind,
--       ADD UNIQUE KEY uk_source_message (user_id, source_message_id);

ALTER TABLE memory_episode
    DROP INDEX uk_source_message,
    ADD UNIQUE KEY uk_source_message_kind (user_id, source_message_id, kind);
