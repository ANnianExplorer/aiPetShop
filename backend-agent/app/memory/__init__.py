"""记忆层：抽取（extract）→ 决策（ops）→ 服务（service）。

目录边界与存储层一致：这里不 import 存储实现，只依赖 `AgentRepository` 协议。
"""

from .episodes import (
    EPISODE_KINDS,
    MAX_EPISODES_PER_MESSAGE,
    EpisodeCandidate,
    extract_episode,
    extract_episodes,
    format_episode_line,
    label_of_kind,
    select_episodes,
)
from .extract import FACT_LABELS, MemoryCandidate, extract, label_of
from .ops import Decision, MemoryOp, decide, normalize
from .service import MemoryService

__all__ = [
    "EPISODE_KINDS",
    "FACT_LABELS",
    "MAX_EPISODES_PER_MESSAGE",
    "Decision",
    "EpisodeCandidate",
    "MemoryCandidate",
    "MemoryOp",
    "MemoryService",
    "decide",
    "extract",
    "extract_episode",
    "extract_episodes",
    "format_episode_line",
    "label_of",
    "label_of_kind",
    "normalize",
    "select_episodes",
]
