"""通用功能开关（S1.56 D5 第四刀）。"""

from .evaluation import evaluate_flag, stable_bucket
from .models import FeatureFlag, normalize_key, normalize_selectors
from .service import FeatureFlagService
from .store import (
    FeatureFlagStore,
    FeatureFlagStoreError,
    InMemoryFeatureFlagStore,
    MySqlFeatureFlagStore,
    create_feature_flag_store,
)

__all__ = [
    "FeatureFlag",
    "FeatureFlagService",
    "FeatureFlagStore",
    "FeatureFlagStoreError",
    "InMemoryFeatureFlagStore",
    "MySqlFeatureFlagStore",
    "create_feature_flag_store",
    "evaluate_flag",
    "normalize_key",
    "normalize_selectors",
    "stable_bucket",
]
