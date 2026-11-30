-- v2.20 提示词灰度单行配置：管理端热改版本与比例，多副本按 TTL 收敛。
--
-- 设计取舍：
--   1. 单行（id=1）：灰度是全局开关，不存在按用户的多行配置；显式约束 id=1 防误插。
--   2. 无行 = 回退 PET_AGENT_PROMPT_CANARY_* 环境变量，兼容 S1.45 的部署方式。
--   3. 有行即生效（percent=0 也表示显式关闭），删行才会回退环境变量。
--   4. percent 用 TINYINT UNSIGNED + CHECK 限制 0–100；版本非空时由应用校验是否已登记。
--
-- 注意：本表只存「当前生效的一份配置」，最后修改人与时间随行覆盖；审计流水留给后续批次。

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
