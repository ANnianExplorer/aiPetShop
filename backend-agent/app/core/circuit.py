"""熔断器：连续失败就快速失败，别让一次下游故障把整条链路拖死。

为什么需要（而不是靠重试）：LLM / Java 后端挂掉时，重试会让每个请求都等满超时，
并发一高就把线程/连接池占满，最后连 `/healthz` 都排不上队。熔断的作用是把
「等 10 秒再失败」变成「立刻失败」，把资源留给还能服务的请求。

状态机（三态，标准实现）::

    closed --失败达阈值--> open --冷却结束--> half_open --探测成功--> closed
                              ^                    |
                              +----探测失败--------+

设计取舍：
- 默认仍是单实例内存计数（`CircuitBreaker`）；多副本部署显式设
  `CIRCUIT_BACKEND=redis`，让所有副本共享一份状态（`RedisCircuitBreaker`，见 ADR-0010）。
- `half_open` 只放一个探测请求，避免「恢复瞬间被流量打死」；Redis 版用
  `SET probe NX PX` 抢占跨副本唯一探测名额。
- 只把 `Exception` 记成失败：`CancelledError`（客户端断开）不算下游故障，不能误伤熔断。
- Redis 不可用时 fail-open（放行）：熔断设施故障不能升级成全站不可用，与限流器口径一致。
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Protocol, TypeVar

from .errors import AgentError, CircuitOpen
from .logging import log_event

T = TypeVar("T")

CLOSED = "closed"
OPEN = "open"
HALF_OPEN = "half_open"
UNKNOWN = "unknown"

CIRCUIT_KEY_PREFIX = "agent:cb"
DEFAULT_PROBE_LEASE_S = 60.0
DEFAULT_FAILURE_TTL_S = 600.0

circuit_log = logging.getLogger("agent.circuit")


def counts_as_failure(exc: BaseException) -> bool:
    """判定异常是否算「下游故障」。

    - 非 AgentError 的异常（网络、解析、未知 bug）算；
    - AgentError 里只有 `retryable=True` 的算（模型 5xx、后端 502、超时）；
    - 401/403/422 这类调用方问题不算，否则一个过期 token 就能把后端熔断掉。
    """
    if isinstance(exc, AgentError):
        return bool(exc.retryable)
    return True


@dataclass(frozen=True)
class BreakerSnapshot:
    """给 `/readyz` 和日志用的只读快照。"""

    name: str
    state: str
    failures: int
    trips: int
    retry_after_s: float | None

    @property
    def healthy(self) -> bool:
        return self.state != OPEN


class CircuitBreakerLike(Protocol):
    """内存 / Redis 两种实现的共同接口（方法均为 async，便于统一 await）。"""

    name: str

    async def ensure_allowed(self) -> None: ...

    async def record_success(self) -> None: ...

    async def record_failure(self) -> None: ...

    async def release(self) -> None: ...

    async def snapshot(self) -> BreakerSnapshot: ...

    async def call(
        self,
        fn: Callable[..., Awaitable[T]],
        *args: Any,
        **kwargs: Any,
    ) -> T: ...

    async def aclose(self) -> None: ...


async def _guarded_call[T](
    breaker: CircuitBreakerLike,
    fn: Callable[..., Awaitable[T]],
    *args: Any,
    **kwargs: Any,
) -> T:
    """放行判断 → 执行 → 记成功/失败。异常原样抛出，不改语义。"""
    await breaker.ensure_allowed()
    try:
        result = await fn(*args, **kwargs)
    except asyncio.CancelledError:
        # 调用方取消（进程收尾/客户端断开）不是下游故障，但要释放探测名额
        await breaker.release()
        raise
    except Exception as exc:
        if counts_as_failure(exc):
            await breaker.record_failure()
        else:
            await breaker.release()
        raise
    await breaker.record_success()
    return result


class CircuitBreaker:
    """单实例内存实现：进程内计数，多副本各看各的（默认后端）。"""

    def __init__(
        self,
        name: str,
        *,
        threshold: int = 5,
        cooldown_s: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if threshold < 1:
            raise ValueError("threshold 必须 >= 1")
        self._name = name
        self._threshold = threshold
        self._cooldown_s = float(cooldown_s)
        self._clock = clock
        self._state = CLOSED
        self._failures = 0
        self._trips = 0
        self._opened_at: float | None = None
        self._probe_in_flight = False

    @property
    def name(self) -> str:
        return self._name

    # ------------------------------------------------------------------ 读状态
    @property
    def state(self) -> str:
        # 读的时候顺手推进「冷却结束 → half_open」，避免外部漏调 ensure_allowed
        if self._state == OPEN and self._cooled_down():
            self._state = HALF_OPEN
            self._probe_in_flight = False
        return self._state

    async def snapshot(self) -> BreakerSnapshot:
        state = self.state
        retry_after = None
        if state == OPEN and self._opened_at is not None:
            retry_after = max(0.0, self._cooldown_s - (self._clock() - self._opened_at))
        return BreakerSnapshot(
            name=self._name,
            state=state,
            failures=self._failures,
            trips=self._trips,
            retry_after_s=retry_after,
        )

    # ------------------------------------------------------------------ 放行判断
    async def ensure_allowed(self) -> None:
        """不满足放行条件就抛 `CircuitOpen`；half_open 时抢占唯一探测名额。"""
        state = self.state
        if state == CLOSED:
            return
        if state == HALF_OPEN and not self._probe_in_flight:
            self._probe_in_flight = True
            return
        retry_after = 1
        if state == OPEN and self._opened_at is not None:
            retry_after = max(1, int(self._cooldown_s - (self._clock() - self._opened_at)) + 1)
        raise CircuitOpen(
            f"{self._name} 连续失败已熔断，请稍后再试",
            retry_after_s=retry_after,
            breaker=self._name,
        )

    # ------------------------------------------------------------------ 结果回写
    async def record_success(self) -> None:
        self._failures = 0
        self._state = CLOSED
        self._opened_at = None
        self._probe_in_flight = False

    async def record_failure(self) -> None:
        if self._state == HALF_OPEN:  # 探测失败：立刻重新打开，冷却重新计时
            self._trip()
            return
        self._failures += 1
        if self._failures >= self._threshold:
            self._trip()

    async def release(self) -> None:
        """流式调用被客户端中断（GeneratorExit）：不记成功也不记失败，只释放探测名额。"""
        self._probe_in_flight = False

    async def call(
        self,
        fn: Callable[..., Awaitable[T]],
        *args: Any,
        **kwargs: Any,
    ) -> T:
        """包一层：放行判断 → 执行 → 记成功/失败。异常原样抛出，不改语义。"""
        return await _guarded_call(self, fn, *args, **kwargs)

    async def aclose(self) -> None:
        """内存实现没有需要释放的资源；保留方法让两种后端可互换。"""

    # ------------------------------------------------------------------ 内部
    def _cooled_down(self) -> bool:
        if self._opened_at is None:
            return True
        return (self._clock() - self._opened_at) >= self._cooldown_s

    def _trip(self) -> None:
        self._state = OPEN
        self._opened_at = self._clock()
        self._trips += 1
        self._probe_in_flight = False


class RedisCircuitBreaker:
    """多副本实现：状态放 Redis，所有副本看到同一份熔断。

    键（前缀默认 `agent:cb:{name}:`）：
      - `fail`    连续失败计数，`failure_ttl_s` 内没有新失败会自然过期；
      - `open`    存在即 open，TTL = 冷却毫秒；
      - `tripped` 冷却结束后的半开标记，成功时删除；
      - `probe`   探测租约（`SET NX PX`），保证跨副本同一时刻只有一个探测；
      - `trips`   累计打开次数（只统计真正抢到 `open` 的那一次）。

    Redis 故障时 fail-open：放行请求并打 WARNING，避免熔断设施自己变成全站故障点。
    """

    def __init__(
        self,
        name: str,
        client: Any,
        *,
        threshold: int = 5,
        cooldown_s: float = 30.0,
        probe_lease_s: float = DEFAULT_PROBE_LEASE_S,
        failure_ttl_s: float = DEFAULT_FAILURE_TTL_S,
        key_prefix: str = CIRCUIT_KEY_PREFIX,
    ) -> None:
        if threshold < 1:
            raise ValueError("threshold 必须 >= 1")
        if cooldown_s <= 0:
            raise ValueError("cooldown_s 必须 > 0")
        if probe_lease_s <= 0:
            raise ValueError("probe_lease_s 必须 > 0")
        if failure_ttl_s <= 0:
            raise ValueError("failure_ttl_s 必须 > 0")
        self._name = name
        self._client = client
        self._threshold = threshold
        self._cooldown_ms = max(1, int(cooldown_s * 1000))
        self._probe_ms = max(1, int(probe_lease_s * 1000))
        self._failure_ttl_s = max(1, int(failure_ttl_s))
        self._key_prefix = key_prefix
        self._probe_token: str | None = None

    @property
    def name(self) -> str:
        return self._name

    def _key(self, suffix: str) -> str:
        return f"{self._key_prefix}:{self._name}:{suffix}"

    # ------------------------------------------------------------------ 放行判断
    async def ensure_allowed(self) -> None:
        try:
            open_ttl_ms = int(await self._client.pttl(self._key("open")))
            if open_ttl_ms > 0:
                raise CircuitOpen(
                    f"{self._name} 连续失败已熔断，请稍后再试",
                    retry_after_s=max(1, (open_ttl_ms + 999) // 1000),
                    breaker=self._name,
                )
            if await self._client.exists(self._key("tripped")):
                token = uuid.uuid4().hex
                acquired = await self._client.set(
                    self._key("probe"), token, nx=True, px=self._probe_ms
                )
                if acquired:
                    self._probe_token = token
                    return
                raise CircuitOpen(
                    f"{self._name} 正在探测恢复，请稍后再试",
                    retry_after_s=1,
                    breaker=self._name,
                )
        except CircuitOpen:
            raise
        except Exception as exc:  # 熔断设施故障不能升级成全站不可用
            log_event(
                circuit_log,
                logging.WARNING,
                "circuit state unavailable",
                breaker=self._name,
                error=type(exc).__name__,
            )

    # ------------------------------------------------------------------ 结果回写
    async def record_success(self) -> None:
        token = self._probe_token
        self._probe_token = None
        try:
            # 普通成功只清失败计数：别的副本可能刚跳闸，不能被一个在途成功「顺手」关掉。
            # 只有持探测租约的成功才允许关闭 open/tripped。
            await self._client.delete(self._key("fail"))
            if token is not None:
                await self._client.delete(self._key("open"), self._key("tripped"))
                await self._drop_probe(token)
        except Exception as exc:
            log_event(
                circuit_log,
                logging.WARNING,
                "circuit record failed",
                breaker=self._name,
                op="success",
                error=type(exc).__name__,
            )

    async def record_failure(self) -> None:
        token = self._probe_token
        if token is not None:  # 探测失败：立刻重开，冷却重新计时
            self._probe_token = None
            try:
                await self._drop_probe(token)
                await self._trip()
            except Exception as exc:
                self._log_record_error("failure-probe", exc)
            return

        try:
            failures = int(await self._client.incr(self._key("fail")))
            await self._client.expire(self._key("fail"), self._failure_ttl_s)
            if failures >= self._threshold:
                await self._trip()
        except Exception as exc:
            self._log_record_error("failure", exc)

    async def release(self) -> None:
        """只释放本实例持有的探测租约，不影响其他副本。"""
        token = self._probe_token
        self._probe_token = None
        if token is None:
            return
        try:
            await self._drop_probe(token)
        except Exception as exc:
            self._log_record_error("release", exc)

    async def call(
        self,
        fn: Callable[..., Awaitable[T]],
        *args: Any,
        **kwargs: Any,
    ) -> T:
        return await _guarded_call(self, fn, *args, **kwargs)

    async def aclose(self) -> None:
        closer = getattr(self._client, "aclose", None) or getattr(self._client, "close", None)
        if closer is not None:
            with contextlib.suppress(Exception):
                await closer()

    # ------------------------------------------------------------------ 读状态
    async def snapshot(self) -> BreakerSnapshot:
        try:
            open_ttl_ms = int(await self._client.pttl(self._key("open")))
            tripped = bool(await self._client.exists(self._key("tripped")))
            failures = int(await self._client.get(self._key("fail")) or 0)
            trips = int(await self._client.get(self._key("trips")) or 0)
        except Exception as exc:
            log_event(
                circuit_log,
                logging.WARNING,
                "circuit state unavailable",
                breaker=self._name,
                error=type(exc).__name__,
            )
            return BreakerSnapshot(self._name, UNKNOWN, 0, 0, None)

        if open_ttl_ms > 0:
            return BreakerSnapshot(
                self._name,
                OPEN,
                failures,
                trips,
                max(1.0, (open_ttl_ms + 999) / 1000),
            )
        return BreakerSnapshot(
            self._name,
            HALF_OPEN if tripped else CLOSED,
            failures,
            trips,
            None,
        )

    # ------------------------------------------------------------------ 内部
    async def _trip(self) -> None:
        # NX 保证并发跳闸只记一次 trips；冷却期由 open 键 TTL 控制。
        opened = await self._client.set(
            self._key("open"), "1", nx=True, px=self._cooldown_ms
        )
        if opened:
            await self._client.set(self._key("tripped"), "1")
            await self._client.incr(self._key("trips"))
        await self._client.delete(self._key("fail"))

    async def _drop_probe(self, token: str) -> None:
        # GET + DEL 之间理论上可被另一个副本抢先；最坏只多放一个探测，
        # 不为毫秒级窗口引入 Lua/WATCH 的复杂度。
        if await self._client.get(self._key("probe")) == token:
            await self._client.delete(self._key("probe"))

    def _log_record_error(self, op: str, exc: Exception) -> None:
        log_event(
            circuit_log,
            logging.WARNING,
            "circuit record failed",
            breaker=self._name,
            op=op,
            error=type(exc).__name__,
        )


def create_breaker(name: str, settings: Any) -> CircuitBreakerLike:
    """按 `settings.circuit_backend` 创建熔断器；默认 memory，不改变单副本行为。"""
    if getattr(settings, "circuit_backend", "memory") == "redis":
        from .redis_client import create_redis

        return RedisCircuitBreaker(
            name,
            create_redis(settings.redis_url),
            threshold=settings.circuit_threshold,
            cooldown_s=settings.circuit_cooldown_s,
            key_prefix=settings.circuit_key_prefix,
        )
    return CircuitBreaker(
        name,
        threshold=settings.circuit_threshold,
        cooldown_s=settings.circuit_cooldown_s,
    )
