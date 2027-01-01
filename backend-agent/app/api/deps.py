"""身份解析：token 换用户，绝不信任请求体里的 user_id。

两种模式：
- backend（默认）：拿 `satoken` 调 Java `/auth/current`，用户身份由业务后端的会话决定；
- header（仅 dev/test）：读 `X-User-Id`，方便本地无后端联调，生产环境配置校验会直接拒绝。

缓存按 token 的 SHA-256 前 16 位做键（不落原文），TTL 默认 60s：
既避免每次对话都打一次后端，又能在用户被禁用后一分钟内失效。

两种模式解析出的 `user_id` 都必须是规范的正 BIGINT 十进制字符串（见
`_canonical_user_id`）：身份字段里的前导零、正号、空白、全角/阿拉伯数字、超界数字
一律 401，不写身份缓存，也不进入业务层——避免同一个用户在 MySQL 的 int/collation
下被折叠成别人或产生脏归属。
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass

import httpx

from ..config import Settings
from ..core.errors import Unauthorized
from ..storage.base import canonical_primary_id
from ..tools.client import BackendClient

_MAX_CACHE = 512


def _canonical_user_id(raw: object) -> str | None:
    """把身份来源里的用户 id 收敛成规范正 BIGINT 字符串；不合法返回 None。

    header 的 `X-User-Id` 与 `/auth/current` 的 `id` 同一口径：只接受十进制正整数；
    字符串必须已是规范形式（无前导零/符号/空白/非 ASCII 数字/下划线等），JSON 整数
    只接受 64 位有符号正整数（布尔、浮点、容器都不算）。`canonical_primary_id` 是
    仓储层已有的同一口径，这里复用它避免两处规则漂移。
    """
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        if raw <= 0 or raw.bit_length() > 63:
            return None
        return str(raw)
    if not isinstance(raw, str):
        return None
    return canonical_primary_id(raw)


@dataclass(frozen=True)
class Identity:
    user_id: str
    token: str
    role: str = "user"

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


class IdentityResolver:
    def __init__(self, settings: Settings, http: httpx.AsyncClient) -> None:
        self._settings = settings
        self._http = http
        self._cache: dict[str, tuple[Identity, float]] = {}

    async def resolve(
        self,
        token: str,
        *,
        header_user_id: str | None = None,
        header_role: str | None = None,
    ) -> Identity:
        if not token:
            raise Unauthorized("缺少登录凭证")
        if self._settings.auth_mode == "header":
            if header_user_id is None or header_user_id == "":
                raise Unauthorized("header 认证模式需要 X-User-Id 请求头")
            user_id = _canonical_user_id(header_user_id)
            if user_id is None:
                raise Unauthorized("X-User-Id 必须是规范的正整数用户 id")
            return Identity(user_id=user_id, token=token, role=header_role or "user")

        key = hashlib.sha256(token.encode("utf-8")).hexdigest()[:16]
        now = time.monotonic()
        cached = self._cache.get(key)
        if cached is not None and cached[1] > now:
            return cached[0]

        client = BackendClient(
            self._settings.backend_base_url,
            token,
            self._http,
            timeout_s=self._settings.backend_timeout_s,
        )
        data = await client.get("/auth/current")
        if not isinstance(data, dict):
            raise Unauthorized("无法从登录态解析用户身份")
        user_id = _canonical_user_id(data.get("id"))
        if user_id is None:
            raise Unauthorized("无法从登录态解析用户身份")

        # 角色同样只信后端：请求头里的 role 一律忽略（header 模式除外，且仅 dev 可用）
        identity = Identity(user_id=user_id, token=token, role=str(data.get("role") or "user"))
        if len(self._cache) > _MAX_CACHE:
            self._cache.clear()
        self._cache[key] = (identity, now + self._settings.identity_cache_ttl_s)
        return identity
