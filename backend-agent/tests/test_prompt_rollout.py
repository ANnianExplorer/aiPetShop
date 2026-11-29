"""提示词灰度分流（BACKLOG D5 第一刀）：分桶、边界与配置自检。

这里只测纯函数和配置，不碰 HTTP；「配置真的传到模型/meta/日志」由
`tests/test_prompts.py` 的集成用例负责。
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.graph.prompt_rollout import (
    bucket_of,
    canary_config_warning,
    choose_prompt,
)
from app.graph.prompts import PROMPT_VERSION, PROMPT_VERSIONS, SYSTEM_PROMPT

OLD = "2026-11-15.1"


def test_old_version_is_a_registered_non_current_version() -> None:
    """金丝雀用例必须真的不是当前稳定版，否则测了个寂寞。"""
    assert OLD in PROMPT_VERSIONS
    assert OLD != PROMPT_VERSION


def test_bucket_is_stable_and_in_range() -> None:
    for user_id in ("1001", "user-42", "小明", "a" * 200):
        first = bucket_of(user_id)
        assert 0 <= first < 100
        assert bucket_of(user_id) == first


def test_default_config_is_fully_stable() -> None:
    choice = choose_prompt("1001")
    assert choice.version == PROMPT_VERSION
    assert choice.text == SYSTEM_PROMPT
    assert choice.canary is False


def test_zero_percent_ignores_canary_version() -> None:
    choice = choose_prompt("1001", canary_version=OLD, canary_percent=0)
    assert choice.version == PROMPT_VERSION
    assert choice.canary is False


def test_full_rollout_uses_canary_text() -> None:
    choice = choose_prompt("1001", canary_version=OLD, canary_percent=100)
    assert choice.version == OLD
    assert choice.text == PROMPT_VERSIONS[OLD]
    assert choice.canary is True


def test_unknown_version_fails_closed_to_stable() -> None:
    choice = choose_prompt("1001", canary_version="2099-01-01.1", canary_percent=100)
    assert choice.version == PROMPT_VERSION
    assert choice.text == SYSTEM_PROMPT
    assert choice.canary is False
    warning = canary_config_warning("2099-01-01.1", 100)
    assert warning is not None and "not registered" in warning


def test_canary_equal_to_stable_is_stable() -> None:
    choice = choose_prompt("1001", canary_version=PROMPT_VERSION, canary_percent=100)
    assert choice.version == PROMPT_VERSION
    assert choice.canary is False
    warning = canary_config_warning(PROMPT_VERSION, 100)
    assert warning is not None and "equals stable version" in warning


def test_percent_without_version_warns() -> None:
    choice = choose_prompt("1001", canary_version="", canary_percent=50)
    assert choice.version == PROMPT_VERSION
    warning = canary_config_warning("", 50)
    assert warning is not None and "version is empty" in warning


def test_valid_canary_config_has_no_warning() -> None:
    assert canary_config_warning(OLD, 10) is None
    assert canary_config_warning("", 0) is None


def _user_with_bucket(target: int) -> str:
    for i in range(100_000):
        candidate = f"bucket-probe-{i}"
        if bucket_of(candidate) == target:
            return candidate
    raise AssertionError(f"没有找到桶号为 {target} 的用户")  # pragma: no cover


def test_threshold_is_bucket_lt_percent() -> None:
    """边界必须明确：桶 50 在 50% 下不命中、在 51% 下命中。"""
    user_id = _user_with_bucket(50)
    assert bucket_of(user_id) == 50
    assert choose_prompt(user_id, canary_version=OLD, canary_percent=50).canary is False
    assert choose_prompt(user_id, canary_version=OLD, canary_percent=51).canary is True


def test_fifty_percent_split_is_roughly_balanced() -> None:
    users = [f"split-user-{i}" for i in range(2000)]
    canary = sum(
        1
        for user_id in users
        if choose_prompt(user_id, canary_version=OLD, canary_percent=50).canary
    )
    ratio = canary / len(users)
    assert 0.42 <= ratio <= 0.58, f"分桶偏斜：{ratio:.3f}"


def test_same_user_always_same_choice() -> None:
    first = choose_prompt("1001", canary_version=OLD, canary_percent=50)
    for _ in range(20):
        again = choose_prompt("1001", canary_version=OLD, canary_percent=50)
        assert (again.version, again.canary, again.bucket) == (
            first.version,
            first.canary,
            first.bucket,
        )


@pytest.mark.parametrize("percent", [-1, 101])
def test_settings_reject_out_of_range_percent(percent: int) -> None:
    with pytest.raises(ValidationError):
        Settings(env="test", prompt_canary_percent=percent)


def test_settings_accept_canary_fields() -> None:
    settings = Settings(
        env="test", prompt_canary_version=OLD, prompt_canary_percent=25
    )
    assert settings.prompt_canary_version == OLD
    assert settings.prompt_canary_percent == 25
