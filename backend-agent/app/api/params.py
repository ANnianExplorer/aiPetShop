"""HTTP 入参的公共归一：`pet_id` 与管理员 `user_id` 边界（spec 4.1 / 6.1）。

约定（v1.33 / S1.72 起，`user_id` 归一见 v1.34 / S1.73）：
- `pet_id` 空、纯空白、`0` 都等同「未指定宠物」（`None`）：MySQL 仓储的通用槽就是 0；
- 非空时只接受 ≤32 位 ASCII 十进制、且 ≤ BIGINT 上限的整数，规范成十进制字符串（去前导零）；
- 其它输入（负数、小数、字母、全角数字、超界）在协议层 422，绝不落到仓储 `int(pet_id)` 炸成 500。

管理员 `user_id`（`/agent/admin/*`）：
- 必填入口用 `normalize_user_id`：strip 后只接受 1..BIGINT 上限的 ASCII 十进制，规范成 `str(int)`；
  `None`、空/纯空白、`0`、负数、小数、字母、全角数字、超界一律 `ValueError` → 422；
- 可选过滤（`admin/sessions?user_id=`）用 `normalize_filter_user_id`：缺省或纯空白视为「不筛用户」，
  其余值走同一套严格校验（`0` / 非数字 → 422，避免脏过滤被静默当成「不筛用户」）。

归一放在 HTTP 边界：仓储只收 `None` 或合法槽位，历史数据里的 `""`/`"0"` 回显由 `echo_pet_id` 兜底。
"""

from __future__ import annotations

import re
from typing import Annotated

from fastapi import Form, Query
from pydantic import AfterValidator

MAX_PET_ID = 9223372036854775807  # MySQL BIGINT 上限
_PET_ID_RE = re.compile(r"[0-9]+")
MAX_USER_ID = 9223372036854775807  # MySQL BIGINT 上限（与 agent_user / user_id 列一致）
_USER_ID_RE = re.compile(r"[0-9]+")
_USER_ID_RULE = "user_id 必须是 1–9223372036854775807 的十进制整数"


def normalize_pet_id(value: str | None) -> str | None:
    """把 query/body 里的 `pet_id` 归一成规范十进制字符串或 `None`；非法抛 `ValueError`。"""
    if value is None:
        return None
    raw = value.strip()
    if not raw:
        return None
    if _PET_ID_RE.fullmatch(raw) is None:
        raise ValueError("pet_id 必须是 1–9223372036854775807 的十进制整数")
    number = int(raw)
    if number == 0:
        return None
    if number > MAX_PET_ID:
        raise ValueError(f"pet_id 超出 BIGINT 上限（{MAX_PET_ID}）")
    return str(number)


def echo_pet_id(value: str | None) -> str | None:
    """响应回显读路径的值：`""`/`"0"`/前导零归一；历史脏值原样回显，读接口不因此 500。"""
    if not value:
        return None
    try:
        return normalize_pet_id(value) or None
    except ValueError:
        return value


def normalize_user_id(value: str | None) -> str:
    """把管理端必填 `user_id` 归一成规范十进制字符串；缺失或非法抛 `ValueError`。

    规则：strip 后必须是 1..BIGINT 上限的 ASCII 十进制整数（无符号、无小数点/科学计数法/全角数字），
    返回 `str(int(raw))`（去前导零）。`None`、空/纯空白、`0`、超界都拒绝——管理端不猜"默认用户"。
    """
    if value is None:
        raise ValueError(_USER_ID_RULE)
    raw = value.strip()
    if not raw:
        raise ValueError(_USER_ID_RULE)
    if _USER_ID_RE.fullmatch(raw) is None:
        raise ValueError(_USER_ID_RULE)
    number = int(raw)
    if number == 0:
        raise ValueError(_USER_ID_RULE)
    if number > MAX_USER_ID:
        raise ValueError(f"user_id 超出 BIGINT 上限（{MAX_USER_ID}）")
    return str(number)


def normalize_filter_user_id(value: str | None) -> str | None:
    """把管理端可选过滤 `user_id` 归一：缺省/纯空白 → `None`（不筛）；有值则同 `normalize_user_id`。"""
    if value is None:
        return None
    if not value.strip():
        return None
    return normalize_user_id(value)


PetIdQuery = Annotated[str | None, Query(max_length=32), AfterValidator(normalize_pet_id)]
PetIdForm = Annotated[str | None, Form(max_length=32), AfterValidator(normalize_pet_id)]
AdminUserIdQuery = Annotated[
    str, Query(min_length=1, max_length=32), AfterValidator(normalize_user_id)
]
AdminFilterUserIdQuery = Annotated[
    str | None,
    Query(max_length=32),
    AfterValidator(normalize_filter_user_id),
]
