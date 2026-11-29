"""按用户稳定分流的提示词灰度（BACKLOG D5 第一刀：灰度与回滚）。

为什么是「按 user_id 哈希取桶」而不是随机：
- 灰度必须让同一用户稳定看到同一版，否则同一会话前后风格漂移，问题无法归因；
- 纯函数分桶不依赖进程内状态，多副本、重启、扩缩容结果都一致，不需要 Redis 分流表；
- 分桶只决定「谁看新版」，正文仍来自 `prompts.PROMPT_VERSIONS` 登记表，不复制正文。

硬约束：
1. 默认关闭（版本为空或比例为 0）→ 全量稳定版，行为与 D6 完全一致；
2. 金丝雀版本必须在登记表里；配置写错时失败关闭回稳定版，并在启动时告警，
   不因为一个增强项把整个 Agent 拖垮；
3. 正文改动仍然只能走 `prompts.py` 的「新增版本 + 冻结哈希」，这里不碰正文。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from .prompts import PROMPT_VERSION, PROMPT_VERSIONS, SYSTEM_PROMPT


@dataclass(frozen=True)
class PromptChoice:
    """一次 run 的提示词选择结果；`canary=False` 表示走稳定版。"""

    version: str
    text: str
    canary: bool
    bucket: int


def bucket_of(user_id: str) -> int:
    """0–99 的稳定桶号：同一 user_id 永远落在同一桶。"""
    digest = hashlib.sha256(user_id.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") % 100


def choose_prompt(
    user_id: str, *, canary_version: str = "", canary_percent: int = 0
) -> PromptChoice:
    """选出本次 run 用的提示词版本；配置不合法时失败关闭到稳定版。"""
    bucket = bucket_of(user_id)
    stable = PromptChoice(PROMPT_VERSION, SYSTEM_PROMPT, False, bucket)
    version = (canary_version or "").strip()
    if not version or version == PROMPT_VERSION or canary_percent <= 0:
        return stable
    text = PROMPT_VERSIONS.get(version)
    if text is None:
        return stable
    if bucket < min(canary_percent, 100):
        return PromptChoice(version, text, True, bucket)
    return stable


def canary_config_warning(canary_version: str, canary_percent: int) -> str | None:
    """启动时自检金丝雀配置；返回人类可读的问题描述，None 表示配置可用。

    只告警、不抛异常：灰度写错时服务仍应以稳定版正常提供对话。
    """
    version = (canary_version or "").strip()
    if canary_percent <= 0:
        return None
    if not version:
        return "prompt canary percent > 0 but version is empty; canary disabled"
    if version not in PROMPT_VERSIONS:
        return (
            f"prompt canary version {version!r} is not registered; "
            f"falling back to {PROMPT_VERSION}"
        )
    if version == PROMPT_VERSION:
        return (
            f"prompt canary version equals stable version {PROMPT_VERSION}; "
            "canary disabled"
        )
    return None


__all__ = [
    "PromptChoice",
    "bucket_of",
    "canary_config_warning",
    "choose_prompt",
]
