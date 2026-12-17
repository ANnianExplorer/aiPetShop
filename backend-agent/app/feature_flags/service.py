"""功能开关的读取、求值与热改（S1.56 D5 第四刀）。

数据流与提示词灰度一致：
1. 管理端 PUT/DELETE 写存储；
2. 本副本立即更新缓存，下一次求值生效；
3. 其他副本在 `feature_flag_cache_ttl_s`（默认 5 秒）内重新读存储收敛；
4. 存储读失败保留上一次好值；从未读到过则返回空集合，所有开关失败关闭。
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any

from ..config import Settings
from ..core.errors import InvalidRequest, NotFound
from .evaluation import evaluate_flag
from .models import (
    FeatureFlag,
    FlagDecision,
    normalize_description,
    normalize_key,
    normalize_selectors,
)
from .store import FeatureFlagStore

_log = logging.getLogger("agent.feature_flags")


class FeatureFlagService:
    def __init__(
        self,
        settings: Settings,
        store: FeatureFlagStore,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._settings = settings
        self._store = store
        self._clock = clock
        self._ttl = float(settings.feature_flag_cache_ttl_s)
        self._lock = asyncio.Lock()
        self._cached: dict[str, FeatureFlag] | None = None
        self._cached_at = 0.0
        self._source = "unknown"
        self._last_error: str | None = None

    # ------------------------------------------------------------ 查询/求值
    async def snapshot(self) -> tuple[dict[str, FeatureFlag], str]:
        now = self._clock()
        cached = self._cached
        if cached is not None and self._ttl > 0 and now - self._cached_at < self._ttl:
            return cached, self._source
        async with self._lock:
            cached = self._cached
            now = self._clock()
            if cached is not None and self._ttl > 0 and now - self._cached_at < self._ttl:
                return cached, self._source
            await self._refresh_locked(now)
            return self._cached or {}, self._source

    async def evaluate(
        self,
        flag_key: str,
        *,
        user_id: str,
        channel: str = "",
        region: str = "",
        device: str = "",
    ) -> bool:
        flags, _ = await self.snapshot()
        flag = flags.get(normalize_key(flag_key))
        if flag is None:
            return False
        return evaluate_flag(flag, user_id=user_id, channel=channel, region=region, device=device)

    async def decide(
        self,
        flag_key: str,
        *,
        user_id: str,
        channel: str = "",
        region: str = "",
        device: str = "",
        default: bool = False,
    ) -> FlagDecision:
        """服务端业务消费（S1.58）：未配置走消费点默认值，配置了严格按 6.12.2 求值。

        与 `evaluate()` 的差别只在「key 不在快照里」：`evaluate()` 一律 false（客户端
        失败关闭），`decide()` 返回调用方声明的 `default`（存量能力默认开、新能力默认关）。
        存储读失败时 `snapshot()` 已兜底（保留上一次好值 / 冷启动空集合→default）。
        """
        key = normalize_key(flag_key)
        flags, source = await self.snapshot()
        flag = flags.get(key)
        if flag is None:
            return FlagDecision(
                key=key,
                enabled=bool(default),
                default=bool(default),
                configured=False,
                source=source,
            )
        return FlagDecision(
            key=key,
            enabled=evaluate_flag(
                flag, user_id=user_id, channel=channel, region=region, device=device
            ),
            default=bool(default),
            configured=True,
            source=source,
        )

    async def evaluate_all(
        self,
        *,
        user_id: str,
        channel: str = "",
        region: str = "",
        device: str = "",
    ) -> tuple[dict[str, bool], str]:
        flags, source = await self.snapshot()
        result = {
            key: evaluate_flag(
                flags[key],
                user_id=user_id,
                channel=channel,
                region=region,
                device=device,
            )
            for key in sorted(flags)
        }
        return result, source

    async def describe(self) -> dict[str, Any]:
        flags, source = await self.snapshot()
        return {
            "flags": [self._view(flags[key]) for key in sorted(flags)],
            "source": source,
            "cache_ttl_s": self._ttl,
            "error": self._last_error,
        }

    # ------------------------------------------------------------ 管理端写
    async def save(
        self,
        flag_key: str,
        *,
        enabled: bool,
        percent: int,
        channels: tuple[str, ...] | list[str],
        regions: tuple[str, ...] | list[str],
        devices: tuple[str, ...] | list[str],
        description: str,
        updated_by: str | None,
    ) -> dict[str, Any]:
        key = normalize_key(flag_key)
        if not 0 <= percent <= 100:
            raise InvalidRequest("percent 必须在 0–100")
        candidate = FeatureFlag(
            key=key,
            enabled=bool(enabled),
            percent=int(percent),
            channels=normalize_selectors("channels", channels),
            regions=normalize_selectors("regions", regions),
            devices=normalize_selectors("devices", devices),
            description=normalize_description(description),
            updated_by=updated_by,
            update_time=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )
        try:
            saved = await self._store.upsert(candidate)
        except Exception as exc:
            raise InvalidRequest(f"保存功能开关失败：{exc}") from exc
        async with self._lock:
            # 从未读过存储时不能只缓存刚写入的这一条，否则会短暂隐藏其他开关；
            # 保持未加载状态，下一次快照会读全量。
            if self._cached is not None:
                self._cached[key] = saved
                self._cached_at = self._clock()
                self._source = self._store.source
            self._last_error = None
        _log.info(
            "feature flag updated",
            extra={
                "flag_key": key,
                "enabled": candidate.enabled,
                "percent": candidate.percent,
                "updated_by": updated_by,
            },
        )
        return self._view(saved)

    async def delete(self, flag_key: str) -> dict[str, Any]:
        key = normalize_key(flag_key)
        try:
            deleted = await self._store.delete(key)
        except Exception as exc:
            raise InvalidRequest(f"删除功能开关失败：{exc}") from exc
        if not deleted:
            raise NotFound(f"功能开关不存在：{key}")
        async with self._lock:
            if self._cached is not None:
                self._cached.pop(key, None)
            self._cached_at = self._clock()
            self._source = self._store.source
            self._last_error = None
        _log.info("feature flag deleted", extra={"flag_key": key})
        return {"key": key, "deleted": True}

    # ------------------------------------------------------------ 内部
    @staticmethod
    def _view(flag: FeatureFlag) -> dict[str, Any]:
        return {
            "key": flag.key,
            "enabled": flag.enabled,
            "percent": flag.percent,
            "channels": list(flag.channels),
            "regions": list(flag.regions),
            "devices": list(flag.devices),
            "description": flag.description,
            "updated_by": flag.updated_by,
            "update_time": flag.update_time,
        }

    async def _refresh_locked(self, now: float) -> None:
        try:
            flags, source = await self._store.list()
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            if message != self._last_error:
                _log.warning(
                    "feature flag store unavailable; serving cached or fail-closed",
                    extra={"error": message},
                )
            self._last_error = message
            if self._cached is None:
                self._cached = {}
                self._source = "unavailable"
            self._cached_at = now
            return
        self._cached = flags
        self._source = source
        self._last_error = None
        self._cached_at = now

    async def aclose(self) -> None:
        await self._store.aclose()
