"""提示词灰度的热读取与保存（S1.46 D5 第二刀）。

数据流：
1. 管理端 `PUT /agent/admin/prompt-canary` 写入版本与比例；
2. 本副本立即更新内存缓存，下一次 run 生效；
3. 其他副本在 `prompt_canary_cache_ttl_s`（默认 5 秒）内重新读存储收敛；
4. 存储无行时回退 `PET_AGENT_PROMPT_CANARY_*` 环境变量（兼容 S1.45 部署）；
5. 存储读失败时保留上一次好值，绝不让灰度读取拖垮对话。
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any

from ..config import Settings
from ..core.errors import InvalidRequest
from ..graph.prompt_rollout import canary_config_warning
from ..graph.prompts import PROMPT_VERSION, PROMPT_VERSIONS
from .store import CanaryConfig, CanaryStore

_log = logging.getLogger("agent.prompt_canary")


class PromptCanaryService:
    def __init__(
        self,
        settings: Settings,
        store: CanaryStore,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._settings = settings
        self._store = store
        self._clock = clock
        self._ttl = float(settings.prompt_canary_cache_ttl_s)
        self._lock = asyncio.Lock()
        self._cached: CanaryConfig | None = None
        self._cached_at = 0.0
        self._source = "env"
        self._last_error: str | None = None

    # ------------------------------------------------------------ 查询
    async def current(self) -> CanaryConfig:
        """返回当前生效配置：DB 行优先，无行回退环境变量。"""
        config, _ = await self.snapshot()
        return config

    async def snapshot(self) -> tuple[CanaryConfig, str]:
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
            return self._cached or self._env_config(), self._source

    async def describe(self) -> dict[str, Any]:
        config, source = await self.snapshot()
        return {
            "source": source,
            "canary_version": config.canary_version,
            "percent": config.percent,
            "stable_version": PROMPT_VERSION,
            "versions": sorted(PROMPT_VERSIONS),
            "updated_by": config.updated_by,
            "update_time": config.update_time,
            "warning": canary_config_warning(config.canary_version, config.percent),
            "cache_ttl_s": self._ttl,
            "error": self._last_error,
        }

    # ------------------------------------------------------------ 保存
    async def save(
        self,
        *,
        canary_version: str,
        percent: int,
        updated_by: str | None,
    ) -> dict[str, Any]:
        version = canary_version.strip()
        if version and version not in PROMPT_VERSIONS:
            raise InvalidRequest(f"提示词版本未登记：{version}")
        if percent > 0:
            if not version:
                raise InvalidRequest("启用灰度必须选择提示词版本")
            if version == PROMPT_VERSION:
                raise InvalidRequest(f"{PROMPT_VERSION} 已是稳定版，不能作为金丝雀版本")
        candidate = CanaryConfig(
            canary_version=version,
            percent=percent,
            updated_by=updated_by,
            update_time=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )
        try:
            await self._store.save(candidate)
        except Exception as exc:
            raise InvalidRequest(f"保存提示词灰度配置失败：{exc}") from exc
        async with self._lock:
            self._cached = candidate
            self._cached_at = self._clock()
            self._source = "db"
            self._last_error = None
        _log.info(
            "prompt canary updated",
            extra={
                "canary_version": candidate.canary_version or None,
                "percent": candidate.percent,
                "updated_by": updated_by,
            },
        )
        return await self.describe()

    # ------------------------------------------------------------ 内部
    def _env_config(self) -> CanaryConfig:
        return CanaryConfig(
            canary_version=self._settings.prompt_canary_version.strip(),
            percent=self._settings.prompt_canary_percent,
        )

    async def _refresh_locked(self, now: float) -> None:
        try:
            row = await self._store.get()
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            if message != self._last_error:
                _log.warning(
                    "prompt canary store unavailable; serving cached or env config",
                    extra={"error": message},
                )
            self._last_error = message
            if self._cached is None:
                self._cached = self._env_config()
                self._source = "env"
            self._cached_at = now
            return
        self._last_error = None
        if row is not None:
            self._cached = row
            self._source = "db"
        else:
            self._cached = self._env_config()
            self._source = "env"
        self._cached_at = now

    async def aclose(self) -> None:
        await self._store.aclose()
