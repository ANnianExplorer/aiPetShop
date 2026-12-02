"""跨副本熔断：共享状态、单探测、fail-open 与 /readyz 联动。

假 Redis 只实现熔断器用到的命令（带可控时钟），不引入新测试依赖；
真 Redis 用例需要 `PET_AGENT_TEST_REDIS_URL`，未设置时跳过（CI 不依赖 Redis）。
"""

from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from conftest import AUTH_HEADERS, make_http, make_settings

from app.api import create_app
from app.core.circuit import CircuitBreaker, RedisCircuitBreaker
from app.core.errors import BackendError, CircuitOpen, Unauthorized
from app.llm import ScriptedModel
from app.storage import InMemoryRepository

REAL_REDIS_URL = os.environ.get("PET_AGENT_TEST_REDIS_URL", "").strip()


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeRedis:
    """最小异步 Redis 替身：字符串 + TTL，够熔断器用。"""

    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._values: dict[str, str] = {}
        self._expires: dict[str, float] = {}
        self.down = False
        self.closed = False

    def _check(self) -> None:
        if self.down:
            raise ConnectionError("redis unavailable")

    def _purge(self, key: str) -> None:
        deadline = self._expires.get(key)
        if deadline is not None and deadline <= self._clock():
            self._values.pop(key, None)
            self._expires.pop(key, None)

    async def get(self, key: str) -> str | None:
        self._check()
        self._purge(key)
        return self._values.get(key)

    async def set(
        self,
        key: str,
        value: Any,
        *,
        nx: bool = False,
        px: int | None = None,
    ) -> bool | None:
        self._check()
        self._purge(key)
        if nx and key in self._values:
            return None
        self._values[key] = str(value)
        if px is None:
            self._expires.pop(key, None)
        else:
            self._expires[key] = self._clock() + px / 1000
        return True

    async def incr(self, key: str) -> int:
        self._check()
        self._purge(key)
        value = int(self._values.get(key, "0")) + 1
        self._values[key] = str(value)
        return value

    async def expire(self, key: str, seconds: int) -> bool:
        self._check()
        self._purge(key)
        if key not in self._values:
            return False
        self._expires[key] = self._clock() + seconds
        return True

    async def delete(self, *keys: str) -> int:
        self._check()
        removed = 0
        for key in keys:
            self._purge(key)
            if key in self._values:
                removed += 1
                del self._values[key]
                self._expires.pop(key, None)
        return removed

    async def pttl(self, key: str) -> int:
        self._check()
        self._purge(key)
        if key not in self._values:
            return -2
        deadline = self._expires.get(key)
        if deadline is None:
            return -1
        return max(1, int((deadline - self._clock()) * 1000))

    async def exists(self, key: str) -> int:
        self._check()
        self._purge(key)
        return 1 if key in self._values else 0

    async def aclose(self) -> None:
        self.closed = True


async def _boom() -> None:
    raise BackendError("下游 502")


async def _ok() -> str:
    return "ok"


async def _unauthorized() -> None:
    raise Unauthorized("登录态失效")


def _shared(
    redis: FakeRedis,
    name: str = "llm",
    *,
    threshold: int = 3,
    cooldown_s: float = 30.0,
    probe_lease_s: float = 60.0,
) -> RedisCircuitBreaker:
    return RedisCircuitBreaker(
        name,
        redis,
        threshold=threshold,
        cooldown_s=cooldown_s,
        probe_lease_s=probe_lease_s,
        key_prefix="test:cb",
    )


# ---------------------------------------------------------------- 跨副本状态机
async def test_shared_state_trips_across_replicas() -> None:
    clock = FakeClock()
    redis = FakeRedis(clock)
    a = _shared(redis, threshold=3)
    b = _shared(redis, threshold=3)

    for _ in range(3):
        with pytest.raises(BackendError):
            await a.call(_boom)

    snapshot = await b.snapshot()
    assert snapshot.state == "open"
    assert snapshot.trips == 1

    calls = {"n": 0}

    async def counted() -> str:
        calls["n"] += 1
        return "should-not-run"

    with pytest.raises(CircuitOpen) as excinfo:
        await b.call(counted)
    assert calls["n"] == 0, "B 看到 A 的熔断后不能再打到下游"
    assert excinfo.value.retry_after_s == 30


async def test_late_success_does_not_erase_another_replicas_trip() -> None:
    clock = FakeClock()
    redis = FakeRedis(clock)
    a = _shared(redis, threshold=1)
    b = _shared(redis, threshold=1)

    await a.record_failure()  # A 跳闸
    await b.record_success()  # B 的在途请求此刻才成功，不能把 A 的熔断抹掉

    snapshot = await b.snapshot()
    assert snapshot.state == "open"
    assert snapshot.trips == 1


async def test_half_open_probe_is_shared_and_failure_reopens() -> None:
    clock = FakeClock()
    redis = FakeRedis(clock)
    a = _shared(redis, threshold=1, cooldown_s=30)
    b = _shared(redis, threshold=1, cooldown_s=30)

    with pytest.raises(BackendError):
        await a.call(_boom)
    clock.advance(31)
    assert (await b.snapshot()).state == "half_open"

    # 只有 A 能抢到跨副本唯一探测名额
    await a.ensure_allowed()
    with pytest.raises(CircuitOpen):
        await b.ensure_allowed()

    # 探测失败：立刻重开，trips 再 +1
    await a.record_failure()
    snapshot = await b.snapshot()
    assert snapshot.state == "open"
    assert snapshot.trips == 2

    clock.advance(31)
    await b.ensure_allowed()
    with pytest.raises(CircuitOpen):
        await a.ensure_allowed()
    await b.record_success()
    assert (await a.snapshot()).state == "closed"


async def test_probe_lease_expires_after_crash() -> None:
    clock = FakeClock()
    redis = FakeRedis(clock)
    a = _shared(redis, threshold=1, cooldown_s=5, probe_lease_s=10)
    b = _shared(redis, threshold=1, cooldown_s=5, probe_lease_s=10)

    with pytest.raises(BackendError):
        await a.call(_boom)
    clock.advance(6)
    await a.ensure_allowed()  # A 拿走探测后「崩溃」，不 release
    with pytest.raises(CircuitOpen):
        await b.ensure_allowed()

    clock.advance(11)  # 探测租约过期
    await b.ensure_allowed()
    await b.record_success()
    assert (await a.snapshot()).state == "closed"


async def test_concurrent_trip_counts_once() -> None:
    clock = FakeClock()
    redis = FakeRedis(clock)
    a = _shared(redis, threshold=1)
    b = _shared(redis, threshold=1)

    await a.record_failure()
    await b.record_failure()

    snapshot = await a.snapshot()
    assert snapshot.state == "open"
    assert snapshot.trips == 1, "两个副本同时跳闸只能记一次打开"


async def test_client_errors_do_not_trip_shared_breaker() -> None:
    clock = FakeClock()
    redis = FakeRedis(clock)
    breaker = _shared(redis, threshold=1)

    for _ in range(5):
        with pytest.raises(Unauthorized):
            await breaker.call(_unauthorized)

    snapshot = await breaker.snapshot()
    assert snapshot.state == "closed", "401 是调用方问题，不该把后端熔断"
    assert snapshot.failures == 0
    assert snapshot.trips == 0


async def test_redis_failure_fails_open() -> None:
    clock = FakeClock()
    redis = FakeRedis(clock)
    breaker = _shared(redis, threshold=1)
    redis.down = True

    await breaker.ensure_allowed()  # 不抛 CircuitOpen
    await breaker.record_failure()  # 不抛
    assert await breaker.call(_ok) == "ok"

    snapshot = await breaker.snapshot()
    assert snapshot.state == "unknown"
    assert snapshot.healthy is True, "共享状态不可用时不能把整站摘流量"


async def test_memory_breaker_still_has_async_contract() -> None:
    breaker = CircuitBreaker("backend", threshold=1)
    with pytest.raises(BackendError):
        await breaker.call(_boom)
    assert (await breaker.snapshot()).state == "open"
    await breaker.release()
    await breaker.aclose()


# ---------------------------------------------------------------- 真 Redis
async def _clear_prefix(client: Any, prefix: str) -> None:
    keys = [key async for key in client.scan_iter(match=f"{prefix}:*")]
    if keys:
        await client.delete(*keys)


@pytest.mark.skipif(not REAL_REDIS_URL, reason="未设置 PET_AGENT_TEST_REDIS_URL")
async def test_real_redis_shared_breaker() -> None:
    from app.core.redis_client import create_redis

    client = create_redis(REAL_REDIS_URL)
    prefix = f"pytest-cb-{uuid.uuid4().hex}"
    try:
        a = RedisCircuitBreaker(
            "llm", client, threshold=2, cooldown_s=1, key_prefix=prefix
        )
        b = RedisCircuitBreaker(
            "llm", client, threshold=2, cooldown_s=1, key_prefix=prefix
        )
        for _ in range(2):
            with pytest.raises(BackendError):
                await a.call(_boom)

        snapshot = await b.snapshot()
        assert snapshot.state == "open"
        assert snapshot.trips == 1
        with pytest.raises(CircuitOpen):
            await b.call(_ok)

        await asyncio.sleep(1.2)
        await b.ensure_allowed()
        with pytest.raises(CircuitOpen):
            await a.ensure_allowed()
        await b.record_success()
        assert (await a.snapshot()).state == "closed"
    finally:
        await _clear_prefix(client, prefix)
        await client.aclose()


@pytest.mark.skipif(not REAL_REDIS_URL, reason="未设置 PET_AGENT_TEST_REDIS_URL")
async def test_readyz_sees_other_replicas_open_circuit() -> None:
    from app.core.redis_client import create_redis

    prefix = f"pytest-app-cb-{uuid.uuid4().hex}"
    settings = make_settings(
        circuit_backend="redis",
        circuit_key_prefix=prefix,
        redis_url=REAL_REDIS_URL,
        circuit_threshold=2,
        circuit_cooldown_s=30,
    )
    app_a = create_app(
        settings,
        model=ScriptedModel(),
        repo=InMemoryRepository(),
        http_client=make_http(),
    )
    app_b = create_app(
        settings,
        model=ScriptedModel(),
        repo=InMemoryRepository(),
        http_client=make_http(),
    )
    cleanup = create_redis(REAL_REDIS_URL)
    try:
        for _ in range(2):
            await app_a.state.llm_breaker.record_failure()

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app_b), base_url="http://agent"
        ) as http:
            ready = await http.get("/readyz")
            health = await http.get("/healthz", headers=AUTH_HEADERS)

        assert ready.status_code == 503
        body = ready.json()
        assert body["status"] == "degraded"
        assert body["checks"]["circuit:llm"] == "open"
        assert body["checks"]["circuit:backend"] == "ok"
        assert health.status_code == 200
    finally:
        await _clear_prefix(cleanup, prefix)
        await cleanup.aclose()
        await app_a.state.llm_breaker.aclose()
        await app_a.state.backend_breaker.aclose()
        await app_b.state.llm_breaker.aclose()
        await app_b.state.backend_breaker.aclose()
