"""通用功能开关的领域模型与选择器规范化（S1.56 D5 第四刀）。

开关是「全局唯一 key + 总开关 + 稳定百分比 + 渠道/地域/设备允许清单」。
这里只放纯函数与数据形状，不碰存储和 HTTP。
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from ..core.errors import InvalidRequest

# 小写字母开头，避免与未来环境/租户前缀冲突；点、下划线、连字符用于分组。
_KEY_RE = re.compile(r"^[a-z][a-z0-9_.-]{0,63}$")
# 渠道/地域/设备值：ASCII，允许点、下划线、冒号、连字符；不含逗号（存储用逗号拼接）。
_SELECTOR_RE = re.compile(r"^[a-z0-9][a-z0-9_.:-]{0,31}$")

MAX_SELECTORS = 16
MAX_SELECTOR_JOINED_LEN = 255
MAX_DESCRIPTION_LEN = 200


@dataclass(frozen=True)
class FeatureFlag:
    """一条功能开关配置；元组字段在存储层与 JSON 数组互转。"""

    key: str
    enabled: bool = False
    percent: int = 0
    channels: tuple[str, ...] = ()
    regions: tuple[str, ...] = ()
    devices: tuple[str, ...] = ()
    description: str = ""
    updated_by: str | None = None
    update_time: str | None = None


@dataclass(frozen=True)
class FlagDecision:
    """服务端消费一次开关求值的结果（S1.58 D5 第六刀）。

    - `configured=false`：快照里没有这个 key，走了消费点声明的 `default`；
    - `configured=true`：严格按 6.12.2 求值，未命中即 `enabled=false`（`default` 不参与）。
    """

    key: str
    enabled: bool
    default: bool
    configured: bool
    source: str


def normalize_key(value: str) -> str:
    key = value.strip().lower()
    if not _KEY_RE.fullmatch(key):
        raise InvalidRequest(f"功能开关 key 非法：{value!r}（需小写字母开头，仅 a-z0-9_.-，最长 64）")
    return key


def normalize_selectors(label: str, values: Iterable[str]) -> tuple[str, ...]:
    """去空白、转小写、去重；非法字符或超长直接拒绝，避免写入后无法求值。"""
    normalized: list[str] = []
    for raw in values:
        value = raw.strip().lower()
        if not value:
            continue
        if not _SELECTOR_RE.fullmatch(value):
            raise InvalidRequest(f"{label} 取值非法：{raw!r}（仅 a-z0-9_.:-，最长 32）")
        if value not in normalized:
            normalized.append(value)
    if len(normalized) > MAX_SELECTORS:
        raise InvalidRequest(f"{label} 最多 {MAX_SELECTORS} 项")
    if len(",".join(normalized)) > MAX_SELECTOR_JOINED_LEN:
        raise InvalidRequest(f"{label} 拼接后不能超过 {MAX_SELECTOR_JOINED_LEN} 字符")
    return tuple(normalized)


def normalize_description(value: str) -> str:
    description = value.strip()
    if len(description) > MAX_DESCRIPTION_LEN:
        raise InvalidRequest(f"说明不能超过 {MAX_DESCRIPTION_LEN} 字符")
    return description
