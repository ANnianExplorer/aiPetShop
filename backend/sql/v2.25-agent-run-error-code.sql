-- v2.25 运行终态错误码留痕（S1.70 A 刀 / BACKLOG B2b、B4；S1.72 幂等化）。
--
-- 背景：agent_run 只存 error 文案，事件日志 TTL / 进程重启清空后，回放无法还原
-- error.code——此前 `_replay` 在日志为空时直接回成 done，失败 / 取消的 run 会被
-- 冒充成「成功且空答案」。本轮为 agent_run 增加 error_code VARCHAR(64) NULL：
--   - failed → AgentError.code（model_error / run_timeout / internal_error …）；
--   - cancelled → 巡检收敛写 run_timeout；客户端断开 / 进程退出写 internal_error；
--   - 成功行 / 旧行保持 NULL，回放时 failed 行回退 internal_error（retryable=false），
--     取消类终态一律回放为 retryable=true 的 error。
--
-- 可重放（S1.72）：MySQL 8.0 的 ADD COLUMN 没有 IF NOT EXISTS，直接重复执行会报
-- 1060 Duplicate column name（S1.71 演练已复现）。改为先查 information_schema.COLUMNS
-- 判断本库 agent_run.error_code 是否存在：
--   - 列不存在 → 动态 DDL 执行原 ADD COLUMN ... AFTER error（与旧脚本等价）；
--   - 列已存在 → 动态 DDL 为 DO 0（no-op），不重建表、不改列定义、不动数据。
-- 因此第 1 次补列，第 2 次起均为 no-op（exit 0、无 warning），可安全重放 / 断点续跑。
-- 已有库按版本顺序执行（v2.24 之后）；全新环境直接跑 init.sql（已合并本列）即可，
-- 再跑本脚本同样是 no-op。执行前可选检查：SHOW COLUMNS FROM agent_run LIKE 'error_code';
--
-- 回滚（仅回退到旧代码时；旧代码不读此列，留着也无害）：
--   ALTER TABLE agent_run DROP COLUMN error_code;
--   （回滚后重放本脚本会重新补列，属预期。）
--
-- 注意：动态 SQL 的字面量里不能出现 -- 或 ;，否则 Java 测试的注释剥离 / 分号切分会误伤。

SET @petlumina_v225_ddl = (
    SELECT IF(
        COUNT(*) = 0,
        'ALTER TABLE `agent_run` ADD COLUMN `error_code` VARCHAR(64) NULL COMMENT ''终态错误码(失败/取消,事件日志过期后回放用)'' AFTER `error`',
        'DO 0'
    )
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'agent_run'
      AND COLUMN_NAME = 'error_code'
);
PREPARE petlumina_v225_stmt FROM @petlumina_v225_ddl;
EXECUTE petlumina_v225_stmt;
DEALLOCATE PREPARE petlumina_v225_stmt;
SET @petlumina_v225_ddl = NULL;
