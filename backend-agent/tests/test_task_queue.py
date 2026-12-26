"""任务队列契约测试（at-least-once / 重试 / 死信 / 幂等）。

两个实现跑同一套语义断言：进程内与 Redis 列表必须表现一致，
否则「本地好了线上不一样」又会重演。
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import time

import pytest

from app.core.metrics import DLQ_ALERTS, metrics
from app.memory import MemoryService
from app.storage.memory import InMemoryRepository
from app.tasks import (
    TOPIC_AUDIT_TOOL,
    TOPIC_MEMORY_OBSERVE,
    InProcessTaskQueue,
    RedisTaskQueue,
    TaskWorker,
)
from app.tasks.base import TaskMessage, backoff_seconds
from app.tasks.consumers import build_handlers


class FakeRedis:
    """只实现队列用到的命令：LPUSH / RPOPLPUSH / LREM / LLEN / LRANGE + ZSET 三件套。"""

    def __init__(self) -> None:
        self.lists: dict[str, list[str]] = {}
        self.zsets: dict[str, dict[str, float]] = {}
        self.closed = False

    async def lpush(self, key: str, *values: str) -> int:
        bucket = self.lists.setdefault(key, [])
        for value in values:
            bucket.insert(0, value)
        return len(bucket)

    async def rpoplpush(self, src: str, dst: str) -> str | None:
        source = self.lists.get(src) or []
        if not source:
            return None
        value = source.pop()
        self.lists.setdefault(dst, []).insert(0, value)
        return value

    async def brpoplpush(self, src: str, dst: str, timeout: int) -> str | None:
        return await self.rpoplpush(src, dst)

    async def lrem(self, key: str, count: int, value: str) -> int:
        bucket = self.lists.get(key) or []
        removed = 0
        while value in bucket:
            bucket.remove(value)
            removed += 1
            if count and removed >= count:
                break
        return removed

    async def llen(self, key: str) -> int:
        return len(self.lists.get(key) or [])

    async def lrange(self, key: str, start: int, end: int) -> list[str]:
        bucket = self.lists.get(key) or []
        return bucket[start:] if end == -1 else bucket[start : end + 1]

    # ---- ZSET（在途登记）----
    async def zadd(self, key: str, mapping: dict[str, float]) -> int:
        bucket = self.zsets.setdefault(key, {})
        added = 0
        for member, score in mapping.items():
            if member not in bucket:
                added += 1
            bucket[member] = float(score)
        return added

    async def zrem(self, key: str, *values: str) -> int:
        bucket = self.zsets.get(key) or {}
        removed = 0
        for value in values:
            if bucket.pop(value, None) is not None:
                removed += 1
        return removed

    async def zrangebyscore(self, key: str, minimum: float, maximum: float) -> list[str]:
        bucket = self.zsets.get(key) or {}
        picked = [(score, member) for member, score in bucket.items() if minimum <= score <= maximum]
        return [member for _score, member in sorted(picked)]

    async def aclose(self) -> None:
        self.closed = True


@pytest.fixture(params=["inprocess", "redis"])
def queue(request: pytest.FixtureRequest):
    if request.param == "inprocess":
        return InProcessTaskQueue(topic="t", max_attempts=2)
    return RedisTaskQueue(FakeRedis(), max_attempts=2)


async def test_publish_receive_ack(queue) -> None:
    message_id = await queue.publish("t", key="u1:r1", payload={"text": "hi"})
    assert len(message_id) == 19

    message = await queue.receive("t", timeout_s=0.05)
    assert message is not None
    assert message.key == "u1:r1"
    assert message.payload["text"] == "hi"
    assert message.attempt == 1

    await queue.ack(message)
    assert await queue.depth("t") == 0
    assert await queue.receive("t", timeout_s=0.05) is None


async def test_nack_retries_then_dead_letters(queue) -> None:
    await queue.publish("t", key="k", payload={"n": 1})
    first = await queue.receive("t", timeout_s=0.05)
    assert first is not None
    await queue.nack(first, error="boom")

    # B4：失败不立刻回主队列，先进退避队列（否则下游抖动会变成热循环）
    assert await queue.depth("t") == 0
    assert await queue.receive("t", timeout_s=0.05) is None
    promoted = await queue.retry_due(["t"], now=time.time() + 3600)
    assert promoted == 1

    second = await queue.receive("t", timeout_s=0.05)
    assert second is not None
    assert second.attempt == 2
    assert second.id == first.id  # 同一条消息，只加尝试次数

    await queue.nack(second, error="boom again")
    assert await queue.depth("t") == 0
    assert await queue.receive("t", timeout_s=0.05) is None
    dead = await queue.dead_letters("t")
    assert len(dead) == 1
    assert dead[0].key == "k"


async def test_receive_does_not_lose_message_on_ack_miss(queue) -> None:
    """没 ack 就断了：Redis 实现能 recover，进程内实现不承诺（文档里写明）。"""
    await queue.publish("t", key="k", payload={})
    message = await queue.receive("t", timeout_s=0.05)
    assert message is not None
    if isinstance(queue, RedisTaskQueue):
        assert await queue.recover_inflight("t") == 1
        again = await queue.receive("t", timeout_s=0.05)
        assert again is not None
        assert again.id == message.id


async def test_inprocess_queue_full_raises() -> None:
    queue = InProcessTaskQueue(topic="t", max_size=1)
    await queue.publish("t", key="k1", payload={})
    with pytest.raises(Exception) as exc:
        await queue.publish("t", key="k2", payload={})
    assert "已满" in str(exc.value)


async def test_worker_dispatches_and_retries() -> None:
    # B4：重试先退避，worker 的巡检负责到期搬回；这里把退避压到 0 让用例可确定
    queue = InProcessTaskQueue(topic=TOPIC_MEMORY_OBSERVE, max_attempts=2, retry_base_s=0.0, retry_cap_s=0.0)
    seen: list[TaskMessage] = []
    attempts = {"n": 0}

    async def flaky(message: TaskMessage) -> None:
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise RuntimeError("第一次失败")
        seen.append(message)

    worker = TaskWorker(queue, {TOPIC_MEMORY_OBSERVE: flaky}, sweep_interval_s=0.01)
    await worker.start()
    try:
        await queue.publish(TOPIC_MEMORY_OBSERVE, key="k", payload={})
        await _wait_until(lambda: len(seen) == 1)
    finally:
        await worker.stop()

    assert seen[0].attempt == 2
    assert worker.processed == 1
    assert worker.failed == 1


async def test_worker_dead_letters_after_max_attempts() -> None:
    queue = InProcessTaskQueue(
        topic=TOPIC_AUDIT_TOOL, max_attempts=2, retry_base_s=0.0, retry_cap_s=0.0
    )

    async def always_fail(_: TaskMessage) -> None:
        raise RuntimeError("永久失败")

    worker = TaskWorker(queue, {TOPIC_AUDIT_TOOL: always_fail}, sweep_interval_s=0.01)
    await worker.start()
    try:
        await queue.publish(TOPIC_AUDIT_TOOL, key="k", payload={})
        await _wait_until_async(lambda: _has_dead(queue))
    finally:
        await worker.stop()

    assert worker.failed == 2
    assert worker.processed == 0
    assert worker.promoted >= 1  # 至少一次「退避到期搬回」


async def _has_dead(queue) -> bool:
    return len(await queue.dead_letters(TOPIC_AUDIT_TOOL)) == 1


async def test_memory_consumer_writes_fact() -> None:
    repo = InMemoryRepository()
    memory = MemoryService(repo)
    queue = InProcessTaskQueue(topic=TOPIC_MEMORY_OBSERVE, max_attempts=2)
    worker = TaskWorker(queue, build_handlers(memory, repo))
    await worker.start()
    try:
        await queue.publish(
            TOPIC_MEMORY_OBSERVE,
            key="1001:r1",
            payload={"user_id": "1001", "pet_id": None, "text": "我家猫叫Lumina，对牛奶过敏"},
        )
        await _wait_until(lambda: len(repo._facts) == 2)
    finally:
        await worker.stop()

    facts = await repo.list_memory_facts("1001", None)
    assert {fact.key for fact in facts} == {"pet_name", "allergy"}


async def test_memory_consumer_writes_episode_with_source_message() -> None:
    repo = InMemoryRepository()
    memory = MemoryService(repo)
    handlers = build_handlers(memory, repo)
    message = TaskMessage(
        id="1794027476119000002",
        topic=TOPIC_MEMORY_OBSERVE,
        key="1001:r2",
        payload={
            "user_id": "1001",
            "pet_id": None,
            "text": "上周给豆豆洗澡了",
            "session_id": "77",
            "message_id": "9001",
            "run_id": "r2",
        },
    )

    await handlers[TOPIC_MEMORY_OBSERVE](message)
    await handlers[TOPIC_MEMORY_OBSERVE](message)  # 队列重复投递

    episodes = await repo.list_memory_episodes("1001", None)
    assert len(episodes) == 1
    assert episodes[0].kind == "bath"
    assert episodes[0].session_id == "77"
    assert episodes[0].source_message_id == "9001"


async def test_memory_consumer_writes_multiple_episode_kinds_from_one_message() -> None:
    repo = InMemoryRepository()
    memory = MemoryService(repo)
    handlers = build_handlers(memory, repo)
    message = TaskMessage(
        id="1794027476119000003",
        topic=TOPIC_MEMORY_OBSERVE,
        key="1001:r3",
        payload={
            "user_id": "1001",
            "pet_id": None,
            "text": "今天给年糕洗了澡，还剪了指甲",
            "session_id": "78",
            "message_id": "9002",
            "run_id": "r3",
        },
    )

    await handlers[TOPIC_MEMORY_OBSERVE](message)
    await handlers[TOPIC_MEMORY_OBSERVE](message)  # 队列重复投递：同消息同 kind 仍各只有一行

    episodes = await repo.list_memory_episodes("1001", None)
    assert sorted((episode.kind, episode.summary) for episode in episodes) == [
        ("bath", "今天给年糕洗了澡"),
        ("nails", "还剪了指甲"),
    ]
    assert {episode.source_message_id for episode in episodes} == {"9002"}
    assert all(episode.session_id == "78" for episode in episodes)


async def test_audit_consumer_is_idempotent_on_duplicate_delivery() -> None:
    repo = InMemoryRepository()
    memory = MemoryService(repo)
    handlers = build_handlers(memory, repo)
    payload = {
        "run_id": "1794027476119000000",
        "name": "get_pet_profile",
        "ok": True,
        "code": None,
        "latency_ms": 12,
        "args_digest": "abcdef0123456789",
    }
    message = TaskMessage(id="1794027476119000001", topic=TOPIC_AUDIT_TOOL, key="k", payload=payload)

    await handlers[TOPIC_AUDIT_TOOL](message)
    await handlers[TOPIC_AUDIT_TOOL](message)  # 队列重复投递

    assert len(repo.tool_calls()) == 1


async def _wait_until(predicate, timeout_s: float = 2.0) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout_s
    while loop.time() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("等待条件超时")


async def _wait_until_async(predicate, timeout_s: float = 2.0) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout_s
    while loop.time() < deadline:
        if await predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("等待条件超时")


def test_redis_payload_is_json_roundtrip() -> None:
    raw = json.dumps(
        TaskMessage(id="1", topic="t", key="k", payload={"a": [1, 2]}).to_json(), ensure_ascii=False
    )
    parsed = TaskMessage.from_json(json.loads(raw))
    assert parsed.payload == {"a": [1, 2]}


async def test_dead_letter_count_matches_list(queue) -> None:
    """计数接口必须与列表长度一致；告警与管理端都以它为准。"""
    for index in range(3):
        await queue.publish("t", key=f"k{index}", payload={})
        for _ in range(2):  # max_attempts=2：第 2 次 nack 进死信
            message = await queue.receive("t", timeout_s=0.05)
            assert message is not None
            await queue.nack(message, error="boom")
            await queue.retry_due(["t"], now=time.time() + 3600)
    assert await queue.dead_letter_count("t") == 3
    assert await queue.dead_letter_count("t") == len(await queue.dead_letters("t"))


async def test_redis_dead_letter_count_includes_corrupt_payload() -> None:
    """坏 payload 解析不出来，但它仍然占着死信位，告警必须看见。"""
    client = FakeRedis()
    queue = RedisTaskQueue(client, max_attempts=2)
    valid = TaskMessage(id="1", topic="t", key="k", payload={}).to_json()
    await client.lpush("pet:task:t:dlq", "{not-json")
    await client.lpush("pet:task:t:dlq", json.dumps(valid, ensure_ascii=False))

    assert len(await queue.dead_letters("t")) == 1  # 列表只能展示可解析的
    assert await queue.dead_letter_count("t") == 2  # 计数不能漏掉坏消息


def _raw_payload_with_counter(*, attempt: str = "1", redrives: str = "0") -> str:
    """按 JSON 字面量拼消息：`Infinity` / `1e400` 原样进 raw，不被 Python 先转成 inf。"""
    return (
        '{"id": "1", "topic": "t", "key": "k", "payload": {}, '
        f'"attempt": {attempt}, "redrives": {redrives}}}'
    )


@pytest.mark.parametrize(
    "bad_raw",
    [
        "{not-json",
        json.dumps({"id": "1", "topic": "t"}),
        _raw_payload_with_counter(attempt="Infinity"),
        _raw_payload_with_counter(redrives="Infinity"),
        _raw_payload_with_counter(attempt="1e400"),
        _raw_payload_with_counter(redrives="1e400"),
    ],
    ids=[
        "malformed-json",
        "missing-field",
        "attempt-Infinity",
        "redrives-Infinity",
        "attempt-1e400",
        "redrives-1e400",
    ],
)
async def test_bad_payload_dead_lettered_and_removed_from_processing(
    bad_raw: str, caplog: pytest.LogCaptureFixture
) -> None:
    """B5：坏 payload 进死信后必须从 :processing 摘掉。

    它没登记 :claimed（sweep 扫不到）；不 LREM 就会永远占着在途，
    还会被 recover_inflight 搬回主队列 → 下一轮 receive 再死信一次，无限循环。

    S1.71：`attempt` / `redrives` 为 `Infinity` 或 `1e400` 时 `json.loads` 给出
    `float('inf')`，`TaskMessage.from_json` 的 `int(...)` 抛 `OverflowError`；
    它必须与其它坏 payload 一样进死信，而不是从 `receive` 逃逸、卡在 :processing。
    """
    client = FakeRedis()
    queue = RedisTaskQueue(client, max_attempts=2)
    await client.lpush("pet:task:t", bad_raw)
    caplog.set_level(logging.ERROR, logger="agent.task")

    assert await queue.receive("t", timeout_s=0.05) is None

    # 进死信（原始坏 payload 原样保留），但不再占着在途，也没登记 claimed
    assert client.lists.get("pet:task:t:dlq") == [bad_raw]
    assert await queue.dead_letter_count("t") == 1
    assert await queue.dead_letters("t") == []
    assert client.lists.get("pet:task:t:processing", []) == []
    assert client.lists.get("pet:task:t", []) == []
    assert client.zsets.get("pet:task:t:claimed", {}) == {}
    assert await queue.depth("t") == 0

    # 既有日志事件保留
    invalid_logs = _dlq_alert_records(caplog, "task payload invalid")
    assert len(invalid_logs) == 1
    assert invalid_logs[0].levelno == logging.ERROR
    assert invalid_logs[0].ctx["topic"] == "t"
    assert invalid_logs[0].ctx["error"]

    # 回收/巡检都扫不到它：主队列不会重现坏消息，死信也不会被重复累加
    assert await queue.recover_inflight("t") == 0
    assert await queue.sweep(["t"], older_than_s=1) == 0
    assert await queue.depth("t") == 0
    assert client.lists.get("pet:task:t:processing", []) == []
    assert await queue.receive("t", timeout_s=0.05) is None
    assert await queue.dead_letter_count("t") == 1


@pytest.mark.parametrize("token", ["Infinity", "1e400"], ids=["Infinity", "1e400"])
def test_non_finite_counter_literals_overflow_int(token: str) -> None:
    """前提校验：两种 JSON 写法都被 `json.loads` 接受成 inf，`int()` 随后抛 OverflowError。

    `TaskMessage.from_json` 的字段类型约定不变（仍拒绝非有限计数），收口只在解析入口的 catch。
    """
    parsed = json.loads(_raw_payload_with_counter(attempt=token))
    assert math.isinf(parsed["attempt"])
    with pytest.raises(OverflowError):
        TaskMessage.from_json(parsed)


async def test_bad_payload_does_not_disturb_valid_messages() -> None:
    """坏消息只影响它自己：前后正常消息仍能 receive/ack，在途与登记都干净。"""
    client = FakeRedis()
    queue = RedisTaskQueue(client, max_attempts=2)
    await queue.publish("t", key="k1", payload={"n": 1})
    await client.lpush("pet:task:t", "{not-json")
    await queue.publish("t", key="k2", payload={"n": 2})

    first = await queue.receive("t", timeout_s=0.05)
    assert first is not None
    assert first.key == "k1"
    await queue.ack(first)

    assert await queue.receive("t", timeout_s=0.05) is None  # 坏消息排在两条正常消息之间

    second = await queue.receive("t", timeout_s=0.05)
    assert second is not None
    assert second.key == "k2"
    await queue.ack(second)

    assert client.lists.get("pet:task:t:dlq") == ["{not-json"]
    assert await queue.dead_letter_count("t") == 1
    assert await queue.dead_letters("t") == []
    assert await queue.depth("t") == 0
    assert client.lists.get("pet:task:t:processing", []) == []
    assert client.zsets.get("pet:task:t:claimed", {}) == {}
    assert await queue.recover_inflight("t") == 0
    assert await queue.receive("t", timeout_s=0.05) is None


# --- S1.71 C：Infinity / 1e400 计数器不能在 receive 之外的解析入口逃逸 ----------


async def test_dead_letters_skips_infinity_payload() -> None:
    """dead_letters 展示层跳过非有限计数器，且不妨碍同列表里的合法死信。"""
    client = FakeRedis()
    queue = RedisTaskQueue(client, max_attempts=2)
    bad_raw = _raw_payload_with_counter(attempt="Infinity")
    valid_raw = json.dumps(
        TaskMessage(id="2", topic="t", key="k", payload={}).to_json(), ensure_ascii=False
    )
    await client.lpush("pet:task:t:dlq", valid_raw)
    await client.lpush("pet:task:t:dlq", bad_raw)

    assert [message.id for message in await queue.dead_letters("t")] == ["2"]
    assert await queue.dead_letter_count("t") == 2


async def test_replay_dead_letter_keeps_infinity_payload_in_dlq() -> None:
    """replay 不能把非有限计数器的坏消息搬回主队列，也不抛 OverflowError。"""
    client = FakeRedis()
    queue = RedisTaskQueue(client, max_attempts=2)
    bad_raw = _raw_payload_with_counter(redrives="Infinity")
    await client.lpush("pet:task:t:dlq", bad_raw)

    assert await queue.replay_dead_letter("t", limit=10) == 0
    assert client.lists.get("pet:task:t:dlq") == [bad_raw]
    assert client.lists.get("pet:task:t", []) == []
    assert await queue.dead_letter_count("t") == 1


async def test_retry_due_dead_letters_infinity_payload() -> None:
    """退避到期的 Infinity 消息：从 :retry 摘掉后进死信，不回到主队列。"""
    client = FakeRedis()
    queue = RedisTaskQueue(client, max_attempts=2)
    bad_raw = _raw_payload_with_counter(attempt="1e400")
    await client.zadd("pet:task:t:retry", {bad_raw: 0.0})

    assert await queue.retry_due(["t"], now=time.time() + 3600) == 0
    assert client.lists.get("pet:task:t:dlq") == [bad_raw]
    assert client.zsets.get("pet:task:t:retry", {}) == {}
    assert client.lists.get("pet:task:t", []) == []


async def test_redrive_dead_letters_skips_infinity_payload() -> None:
    """自动重投遇到 Infinity 死信：留在死信、不抛异常、不污染主队列。"""
    client = FakeRedis()
    queue = RedisTaskQueue(client, max_attempts=2)
    bad_raw = _raw_payload_with_counter(attempt="Infinity")
    await client.lpush("pet:task:t:dlq", bad_raw)

    assert await queue.redrive_dead_letters(["t"], limit_per_topic=5, max_redrives=3) == 0
    assert client.lists.get("pet:task:t:dlq") == [bad_raw]
    assert client.lists.get("pet:task:t", []) == []


async def test_sweep_dead_letters_infinity_payload() -> None:
    """巡检回收到的过期在途若是 Infinity 消息：清 :processing/:claimed 后进死信。"""
    client = FakeRedis()
    queue = RedisTaskQueue(client, max_attempts=2)
    bad_raw = _raw_payload_with_counter(attempt="Infinity")
    await client.lpush("pet:task:t:processing", bad_raw)
    await client.zadd("pet:task:t:claimed", {bad_raw: time.time() - 100})

    assert await queue.sweep(["t"], older_than_s=1) == 0
    assert client.lists.get("pet:task:t:dlq") == [bad_raw]
    assert client.lists.get("pet:task:t:processing", []) == []
    assert client.zsets.get("pet:task:t:claimed", {}) == {}
    assert client.lists.get("pet:task:t", []) == []


async def test_recover_returns_inflight_messages(queue) -> None:
    """启动补偿：进程崩溃时卡在「在途」的消息必须能回到待消费队列。"""
    await queue.publish("t", key="k", payload={})
    message = await queue.receive("t", timeout_s=0.05)
    assert message is not None

    recovered = await queue.recover(["t"])
    if isinstance(queue, RedisTaskQueue):
        assert recovered == 1
        again = await queue.receive("t", timeout_s=0.05)
        assert again is not None and again.id == message.id
    else:
        # 内存实现没有在途态：消息被取走就是被取走，不做假承诺
        assert recovered == 0


async def test_replay_dead_letter_resets_attempt(queue) -> None:
    await queue.publish("t", key="k", payload={"n": 1})
    for _ in range(2):  # max_attempts=2：第 2 次 nack 进死信
        message = await queue.receive("t", timeout_s=0.05)
        assert message is not None
        await queue.nack(message, error="boom")
        await queue.retry_due(["t"], now=time.time() + 3600)

    dead = await queue.dead_letters("t")
    assert len(dead) == 1
    assert dead[0].attempt == 2

    assert await queue.replay_dead_letter("t", limit=10) == 1
    assert await queue.dead_letters("t") == []
    assert await queue.depth("t") == 1

    replayed = await queue.receive("t", timeout_s=0.05)
    assert replayed is not None
    assert replayed.id == dead[0].id
    assert replayed.attempt == 1  # 重新开始计数，否则一失败就又进死信


async def test_replay_dead_letter_respects_limit(queue) -> None:
    for index in range(3):
        await queue.publish("t", key=f"k{index}", payload={})
        message = await queue.receive("t", timeout_s=0.05)
        assert message is not None
        await queue.nack(message, error="boom")
        await queue.retry_due(["t"], now=time.time() + 3600)
        message = await queue.receive("t", timeout_s=0.05)
        assert message is not None
        await queue.nack(message, error="boom")
    assert len(await queue.dead_letters("t")) == 3

    assert await queue.replay_dead_letter("t", limit=2) == 2
    assert len(await queue.dead_letters("t")) == 1
    assert await queue.depth("t") == 2


async def test_sweep_reclaims_stale_inflight(queue) -> None:
    """B3：取走后卡死没 ack 的消息，必须能被巡检搬回（attempt+1）。"""
    await queue.publish("t", key="k1", payload={"n": 1})
    message = await queue.receive("t", timeout_s=0.05)
    assert message is not None

    if not isinstance(queue, RedisTaskQueue):
        # 内存实现不假装能扫跨进程在途
        assert await queue.sweep(["t"], older_than_s=0.01) == 0
        return

    # 把取用时刻改到 100s 之前，模拟消费者卡死
    raw = json.dumps(message.to_json(), ensure_ascii=False)
    queue._redis.zsets["pet:task:t:claimed"][raw] = time.time() - 100

    assert await queue.sweep(["t"], older_than_s=1) == 1
    assert await queue.depth("t") == 1
    assert queue._redis.zsets["pet:task:t:claimed"] == {}

    again = await queue.receive("t", timeout_s=0.05)
    assert again is not None and again.id == message.id and again.attempt == 2
    await queue.ack(again)
    assert await queue.sweep(["t"], older_than_s=1) == 0


async def test_sweep_ignores_acked_messages(queue) -> None:
    """已 ack 的消息不能被巡检误搬回队列（登记残留要能自愈）。"""
    await queue.publish("t", key="k2", payload={})
    message = await queue.receive("t", timeout_s=0.05)
    assert message is not None
    await queue.ack(message)

    if isinstance(queue, RedisTaskQueue):
        # 人为留一条过期登记，验证 sweep 不会把不存在的在途搬回去
        raw = json.dumps(message.to_json(), ensure_ascii=False)
        queue._redis.zsets.setdefault("pet:task:t:claimed", {})[raw] = time.time() - 100

    assert await queue.sweep(["t"], older_than_s=1) == 0
    assert await queue.depth("t") == 0

# --- B4 退避与有界重投 -------------------------------------------------------


def test_backoff_grows_and_caps() -> None:
    assert backoff_seconds(1) == 5.0
    assert backoff_seconds(2) == 10.0
    assert backoff_seconds(5) == 80.0
    assert backoff_seconds(100) == 600.0  # 封顶，不能指数爆炸
    assert backoff_seconds(1, base=0.0) == 0.0
    assert backoff_seconds(-3) == 5.0  # 非法次数按首次算


async def test_retry_not_promoted_before_due(queue) -> None:
    await queue.publish("t", key="k", payload={})
    message = await queue.receive("t", timeout_s=0.05)
    assert message is not None
    await queue.nack(message, error="boom")

    # 还没到期：不能提前搬回，否则退避等于没做
    assert await queue.retry_due(["t"], now=time.time()) == 0
    assert await queue.depth("t") == 0
    assert await queue.retry_due(["t"], now=time.time() + 3600) == 1
    assert await queue.depth("t") == 1


async def test_redrive_dead_letters_respects_max_redrives(queue) -> None:
    await queue.publish("t", key="k", payload={})
    for _ in range(2):
        message = await queue.receive("t", timeout_s=0.05)
        assert message is not None
        await queue.nack(message, error="boom")
        await queue.retry_due(["t"], now=time.time() + 3600)
    assert len(await queue.dead_letters("t")) == 1

    # 上限 0：一条都不许自动放回（默认关闭的语义）
    assert await queue.redrive_dead_letters(["t"], limit_per_topic=5, max_redrives=0) == 0
    assert len(await queue.dead_letters("t")) == 1

    # 上限 1：放回一次并记 redrives=1
    assert await queue.redrive_dead_letters(["t"], limit_per_topic=5, max_redrives=1) == 1
    replayed = await queue.receive("t", timeout_s=0.05)
    assert replayed is not None
    assert replayed.attempt == 1 and replayed.redrives == 1

    # 再失败两次回到死信；此时 redrives 已达上限，不许再放回
    for _ in range(2):
        await queue.nack(replayed, error="boom")
        await queue.retry_due(["t"], now=time.time() + 3600)
        nxt = await queue.receive("t", timeout_s=0.05)
        if nxt is not None:
            replayed = nxt
    assert len(await queue.dead_letters("t")) == 1
    assert await queue.redrive_dead_letters(["t"], limit_per_topic=5, max_redrives=1) == 0


# --- B4 死信阈值告警 ---------------------------------------------------------


def _dlq_alert_records(
    caplog: pytest.LogCaptureFixture, message: str
) -> list[logging.LogRecord]:
    return [
        record
        for record in caplog.records
        if record.name == "agent.task" and record.getMessage() == message
    ]


async def test_worker_alerts_once_when_dlq_threshold_crossed(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """边沿触发：首次越阈值告警一次，持续超阈值不刷屏，回落后再升会重新告警。"""
    metrics.reset()
    topic = TOPIC_AUDIT_TOOL
    queue = InProcessTaskQueue(topic=topic, max_attempts=1)

    async def always_fail(_: TaskMessage) -> None:
        raise RuntimeError("永久失败")

    worker = TaskWorker(
        queue,
        {topic: always_fail},
        topics=[topic],
        sweep_interval_s=0.01,
        dlq_alert_threshold=1,
    )
    caplog.set_level(logging.INFO, logger="agent.task")
    await worker.start()
    try:
        await queue.publish(topic, key="k1", payload={})
        await _wait_until(
            lambda: len(_dlq_alert_records(caplog, "task dlq threshold exceeded")) == 1
        )
        raised = _dlq_alert_records(caplog, "task dlq threshold exceeded")[0]
        assert raised.levelno == logging.WARNING
        assert raised.ctx == {"topic": topic, "dead_letters": 1, "threshold": 1}
        assert metrics.counter_value(DLQ_ALERTS, {"topic": topic}) == 1

        # 继续堆死信：仍然只应有一条 WARNING
        await queue.publish(topic, key="k2", payload={})
        await _wait_until(lambda: len(queue._dlq.get(topic, [])) == 2)
        await asyncio.sleep(0.05)
        assert len(_dlq_alert_records(caplog, "task dlq threshold exceeded")) == 1

        # 模拟运维清空死信：回落日志出现，告警状态复位
        queue._dlq[topic].clear()
        await _wait_until(
            lambda: len(_dlq_alert_records(caplog, "task dlq below threshold")) == 1
        )
        recovered = _dlq_alert_records(caplog, "task dlq below threshold")[0]
        assert recovered.levelno == logging.INFO
        assert recovered.ctx["dead_letters"] == 0
        assert recovered.ctx["threshold"] == 1

        # 再坏一次：必须重新告警
        await queue.publish(topic, key="k3", payload={})
        await _wait_until(
            lambda: len(_dlq_alert_records(caplog, "task dlq threshold exceeded")) == 2
        )
    finally:
        await worker.stop()

    assert metrics.counter_value(DLQ_ALERTS, {"topic": topic}) == 2


async def test_worker_dlq_alert_disabled_when_threshold_zero(
    caplog: pytest.LogCaptureFixture,
) -> None:
    topic = TOPIC_AUDIT_TOOL
    queue = InProcessTaskQueue(topic=topic, max_attempts=1)

    async def always_fail(_: TaskMessage) -> None:
        raise RuntimeError("永久失败")

    worker = TaskWorker(
        queue,
        {topic: always_fail},
        topics=[topic],
        sweep_interval_s=0.01,
        dlq_alert_threshold=0,
    )
    caplog.set_level(logging.INFO, logger="agent.task")
    await worker.start()
    try:
        await queue.publish(topic, key="k", payload={})
        await _wait_until(lambda: len(queue._dlq.get(topic, [])) == 1)
        await asyncio.sleep(0.05)  # 给巡检几轮机会，确认它确实不打日志
    finally:
        await worker.stop()

    assert _dlq_alert_records(caplog, "task dlq threshold exceeded") == []
    assert _dlq_alert_records(caplog, "task dlq below threshold") == []


async def test_worker_dlq_alert_is_per_topic(caplog: pytest.LogCaptureFixture) -> None:
    """一个 topic 复位不能把另一个 topic 的告警状态也清掉。"""
    topics = [TOPIC_MEMORY_OBSERVE, TOPIC_AUDIT_TOOL]
    queue = InProcessTaskQueue(topic=topics[0], max_attempts=1)

    async def always_fail(_: TaskMessage) -> None:
        raise RuntimeError("永久失败")

    worker = TaskWorker(
        queue,
        {topic: always_fail for topic in topics},
        topics=topics,
        sweep_interval_s=0.01,
        dlq_alert_threshold=1,
    )
    caplog.set_level(logging.INFO, logger="agent.task")
    await worker.start()
    try:
        for topic in topics:
            await queue.publish(topic, key="k", payload={})
        await _wait_until(
            lambda: len(_dlq_alert_records(caplog, "task dlq threshold exceeded")) == 2
        )
        alerted = _dlq_alert_records(caplog, "task dlq threshold exceeded")
        assert {record.ctx["topic"] for record in alerted} == set(topics)

        queue._dlq[topics[0]].clear()
        await _wait_until(
            lambda: len(_dlq_alert_records(caplog, "task dlq below threshold")) == 1
        )
        await asyncio.sleep(0.05)
        # 只复位了第一个 topic；第二个仍在阈值上，不能被重新告警
        assert len(_dlq_alert_records(caplog, "task dlq threshold exceeded")) == 2
        assert _dlq_alert_records(caplog, "task dlq below threshold")[0].ctx["topic"] == topics[0]
    finally:
        await worker.stop()
