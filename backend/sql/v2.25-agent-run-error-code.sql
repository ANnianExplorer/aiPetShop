-- v2.25 运行终态错误码留痕（S1.70 A 刀 / BACKLOG B2b、B4）。
--
-- 背景：agent_run 只存 error 文案，事件日志 TTL / 进程重启清空后，回放无法还原
-- error.code——此前 `_replay` 在日志为空时直接回成 done，失败 / 取消的 run 会被
-- 冒充成「成功且空答案」。本轮为 agent_run 增加 error_code VARCHAR(64) NULL：
--   - failed → AgentError.code（model_error / run_timeout / internal_error …）；
--   - cancelled → 巡检收敛写 run_timeout；客户端断开 / 进程退出写 internal_error；
--   - 成功行 / 旧行保持 NULL，回放时 failed 行回退 internal_error（retryable=false），
--     取消类终态一律回放为 retryable=true 的 error。
--
-- 只执行一次：MySQL 8.0 的 ADD COLUMN 没有 IF NOT EXISTS，重复执行会报
-- Duplicate column name。已有库按版本顺序执行（v2.24 之后）；
-- 全新环境直接跑 init.sql（已合并本列）即可，无需再跑本脚本。
-- 执行前可选检查：SHOW COLUMNS FROM agent_run LIKE 'error_code';
--
-- 回滚（仅回退到旧代码时；旧代码不读此列，留着也无害）：
--   ALTER TABLE agent_run DROP COLUMN error_code;

ALTER TABLE agent_run
    ADD COLUMN error_code VARCHAR(64) NULL COMMENT '终态错误码(失败/取消,事件日志过期后回放用)' AFTER error;
