-- v2.21 统一历史表 collation（S1.54，BACKLOG §5 遗留观察）
--
-- 背景：v2.13 / v2.15 / v2.16 建表只写 DEFAULT CHARSET=utf8mb4，未写 COLLATE。
-- 在默认 collation = utf8mb4_0900_ai_ci 的库上，这几张表会继承 0900，
-- 与基础表的 utf8mb4_unicode_ci 混用，跨表 JOIN 字符串列可能报
-- Illegal mix of collations。
--
-- 本脚本把五张表统一为 utf8mb4_unicode_ci，并把当前库默认 collation 显式对齐。
-- 前置：已有库需先按顺序执行过 v2.13 / v2.15 / v2.16；全新库只跑 init.sql，不需要本脚本。
-- 幂等：重复执行成功且结果不变（第二次不会改变表定义）。
-- 注意：CONVERT TO 会重建表，执行前请备份；建议在低峰期执行。

ALTER TABLE `notification_read` CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
ALTER TABLE `sensitive_word` CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
ALTER TABLE `violation_record` CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
ALTER TABLE `doc_file` CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
ALTER TABLE `doc_chunk` CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

-- 库默认也显式对齐（不写库名 = 当前库），避免后续新表再次继承 0900。
ALTER DATABASE CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
