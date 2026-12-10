"""功能开关求值：确定性、失败关闭（S1.56 D5 第四刀）。

求值顺序固定为：enabled → 三个允许清单 → 稳定百分比。
- 清单为空表示不限；请求上下文缺字段时，非空清单不命中。
- 百分比按 `sha256("<flag_key>:<user_id>")` 前 4 字节取模 100，同一用户/开关恒定。
- 未知 key、enabled=false、percent=0 一律 false；percent=100 直接 true。
"""

from __future__ import annotations

import hashlib

from .models import FeatureFlag


def stable_bucket(flag_key: str, user_id: str) -> int:
    digest = hashlib.sha256(f"{flag_key}:{user_id}".encode()).digest()
    return int.from_bytes(digest[:4], "big") % 100


def _matches(allowlist: tuple[str, ...], value: str) -> bool:
    return not allowlist or value.strip().lower() in allowlist


def evaluate_flag(
    flag: FeatureFlag,
    *,
    user_id: str,
    channel: str = "",
    region: str = "",
    device: str = "",
) -> bool:
    if not flag.enabled:
        return False
    if not _matches(flag.channels, channel):
        return False
    if not _matches(flag.regions, region):
        return False
    if not _matches(flag.devices, device):
        return False
    if flag.percent <= 0:
        return False
    if flag.percent >= 100:
        return True
    return stable_bucket(flag.key, user_id) < flag.percent
