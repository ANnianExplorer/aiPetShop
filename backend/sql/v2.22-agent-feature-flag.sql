-- v2.22 通用功能开关（S1.56 D5 第四刀）。
--
-- 设计取舍：
--   1. 一 key 一行，flag_key 是稳定标识（^[a-z][a-z0-9_.-]{0,63}$）；
--   2. 求值顺序：enabled → 渠道 → 地域 → 设备 → 百分比；空清单 = 不限；
--   3. 百分比用确定性哈希（sha256(flag_key:user_id) 前 4 字节 mod 100），
--      同一用户跨副本、跨重启结果稳定，不做随机放量；
--   4. 渠道/地域/设备各自最多 16 项，按 CSV 存放（应用层读写、去重、禁用逗号）；
--   5. 无行 = 未定义开关，所有调用方失败关闭；删除即下线。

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
