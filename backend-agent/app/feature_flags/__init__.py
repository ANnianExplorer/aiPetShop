"""通用功能开关（S1.56 D5 第四刀；S1.58 增服务端消费约定）。"""

from .consumption import (
    FLAG_MEMORY_EPISODES,
    FLAG_MEMORY_FACTS,
    FLAG_MEMORY_PROFILE,
    SERVER_FLAG_BY_KEY,
    SERVER_FLAGS,
    ServerFlag,
    server_flag,
)
from .evaluation import evaluate_flag, stable_bucket
from .models import FeatureFlag, FlagDecision, normalize_key, normalize_selectors
from .service import FeatureFlagService
from .store import (
    FeatureFlagStore,
    FeatureFlagStoreError,
    InMemoryFeatureFlagStore,
    MySqlFeatureFlagStore,
    create_feature_flag_store,
)

__all__ = [
    "FLAG_MEMORY_EPISODES",
    "FLAG_MEMORY_FACTS",
    "FLAG_MEMORY_PROFILE",
    "SERVER_FLAGS",
    "SERVER_FLAG_BY_KEY",
    "FeatureFlag",
    "FeatureFlagService",
    "FeatureFlagStore",
    "FeatureFlagStoreError",
    "FlagDecision",
    "InMemoryFeatureFlagStore",
    "MySqlFeatureFlagStore",
    "ServerFlag",
    "create_feature_flag_store",
    "evaluate_flag",
    "normalize_key",
    "normalize_selectors",
    "server_flag",
    "stable_bucket",
]
