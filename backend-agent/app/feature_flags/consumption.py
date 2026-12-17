"""服务端业务消费的开关清单（S1.58 D5 第六刀）。

客户端消费（spec 6.12.5）读 `GET /agent/features`，未知 key 一律 false；服务端在 run
内直接调 `FeatureFlagService.decide()`，未配置的 key 用这里声明的默认值：
**存量能力默认开，将来新增能力默认关**。一旦为某个 key 建了配置，就严格按 6.12.2
求值（渠道不匹配、比例之外、缺上下文都算未命中 = 关闭），默认值不再参与。

这里只登记「哪些 key 是服务端在消费」，不自动创建配置、不写存储。
"""

from __future__ import annotations

from dataclasses import dataclass

FLAG_MEMORY_FACTS = "agent.memory.facts"
FLAG_MEMORY_EPISODES = "agent.memory.episodes"
FLAG_MEMORY_PROFILE = "agent.memory.profile"


@dataclass(frozen=True)
class ServerFlag:
    key: str
    default: bool
    description: str


SERVER_FLAGS: tuple[ServerFlag, ...] = (
    ServerFlag(
        key=FLAG_MEMORY_FACTS,
        default=True,
        description="长期事实记忆：召回 + 写入 + 触发画像重建",
    ),
    ServerFlag(
        key=FLAG_MEMORY_EPISODES,
        default=True,
        description="情景记忆：召回 + 写入",
    ),
    ServerFlag(
        key=FLAG_MEMORY_PROFILE,
        default=True,
        description="画像（风险/待办）上下文注入",
    ),
)

SERVER_FLAG_BY_KEY: dict[str, ServerFlag] = {flag.key: flag for flag in SERVER_FLAGS}


def server_flag(key: str) -> ServerFlag:
    return SERVER_FLAG_BY_KEY[key]


__all__ = ["SERVER_FLAGS", "SERVER_FLAG_BY_KEY", "ServerFlag", "server_flag"]
