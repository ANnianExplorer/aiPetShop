"""S1.70 回放与重试的「终态保真」契约（BACKLOG B2b / B3 / B4）。

守三条不变量：
- 失败 / 取消的 run 在事件日志过期后，回放只能是 `route` + `error`（code / retryable 与库内
  终态一致），绝不能回成 `answer=""` 的 `done`；
- `follow_events` 在「库已终态、日志没有终止事件」时必须补发唯一的终止事件，不能静默 return；
- 库仍是 running 的幂等重试贴上去等终态，不重复执行；成功 run 的 from_db 回放保持原样。
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

import httpx
import pytest
from conftest import AUTH_HEADERS, make_http, make_settings, parse_sse

from app.api import create_app
from app.core.errors import (
    BackendError,
    BudgetExceeded,
    CircuitOpen,
    InvalidRequest,
    ModelError,
    RateLimited,
    RunTimeout,
    ToolFailed,
)
from app.domain.events import Event, EventType
from app.domain.models import Intent, Route, Run, RunStatus, Usage
from app.llm import ScriptedModel, StreamChunk
from app.runtime import Caller, ChatCommand, MemoryEventStore
from app.runtime.follow import follow_events
from app.runtime.terminal import RETRYABLE_ERROR_CODES, terminal_event_from_db
from app.storage import InMemoryRepository

SLOW_CHUNKS = ("第一段", "第二段", "第三段")


class SlowModel(ScriptedModel):
    """逐段慢吐的脚本模型：给「运行中」窗口留出可观测的时间。"""

    def __init__(self, *, delay_s: float = 0.05, chunks: tuple[str, ...] = SLOW_CHUNKS) -> None:
        super().__init__(chunks=chunks)
        self._slow_chunks = list(chunks)
        self._slow_usage = Usage(10, 4)
        self._delay = delay_s

    async def stream(self, messages: list[dict[str, Any]]) -> AsyncIterator[StreamChunk]:
        self.stream_calls.append([dict(m) for m in messages])
        for text in self._slow_chunks:
            await asyncio.sleep(self._delay)
            yield StreamChunk(text=text)
        yield StreamChunk(usage=self._slow_usage)


def _events(events: list[dict[str, Any]]) -> list[str]:
    return [e["event"] for e in events]


async def _chat(http: httpx.AsyncClient, key: str) -> list[dict[str, Any]]:
    response = await http.post(
        "/agent/chat",
        json={"message": "上次打疫苗是什么时候", "client_message_id": key},
        headers=AUTH_HEADERS,
    )
    assert response.status_code == 200, response.text
    return parse_sse(response.text)


async def _wait_until(
    predicate: Callable[[], Awaitable[bool]], *, timeout_s: float = 3.0
) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if await predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("等待条件超时")


async def test_failed_run_from_db_replays_as_error_not_done() -> None:
    """B2b 主场景：失败 run 的事件日志过期后，同 key 重试必须回 error，而不是空答案 done。"""
    settings = make_settings()
    repo = InMemoryRepository()
    store = MemoryEventStore()
    model = ScriptedModel(fail_stream=ModelError("上游 502"))
    app = create_app(
        settings, model=model, repo=repo, http_client=make_http(), event_store=store
    )
    key = "fail-from-db-1"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://agent"
    ) as http:
        first = await _chat(http, key)
        assert _events(first)[-1] == "error"
        first_error = first[-1]["data"]
        assert first_error["code"] == "model_error"
        assert first_error["retryable"] is True
        assert first_error["message"] == "上游 502"
        run_id = first[0]["data"]["run_id"]
        run = await repo.get_run(run_id)
        assert run is not None and run.status is RunStatus.FAILED
        assert run.error_code == "model_error"
        assert run.error == "上游 502"

        await store.aclose()  # 事件日志 TTL 过期 / 进程重启
        second = await _chat(http, key)

    assert len(model.stream_calls) == 1, "同 key 回放不得再次调用模型"
    assert _events(second) == ["route", "error"]
    assert [e["id"] for e in second] == [1, 2]
    assert second[0]["data"]["reason"] == "replay:from_db"
    assert "done" not in _events(second)
    assert second[-1]["data"] == first_error
    assert second[-1]["data"]["retryable"] is True
    assert second[-1]["data"]["message"] == "上游 502"


@pytest.mark.parametrize(
    ("exc", "expected_code", "expected_retryable", "expected_message"),
    [
        (RuntimeError("boom"), "internal_error", False, "服务内部错误"),
        (RunTimeout("运行超过 0 秒未完成"), "run_timeout", True, "运行超过 0 秒未完成"),
    ],
)
async def test_unexpected_and_timeout_failures_replay_with_matching_code(
    exc: Exception,
    expected_code: str,
    expected_retryable: bool,
    expected_message: str,
) -> None:
    """未预期异常 / 运行超时：from_db 回放的 code、retryable、message 与首次事件一致。"""
    settings = make_settings()
    repo = InMemoryRepository()
    store = MemoryEventStore()
    model = ScriptedModel(fail_stream=exc)
    app = create_app(
        settings, model=model, repo=repo, http_client=make_http(), event_store=store
    )
    key = f"{expected_code}-from-db-1"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://agent"
    ) as http:
        first = await _chat(http, key)
        assert _events(first) == ["route", "error"]
        first_error = first[-1]["data"]
        assert first_error["code"] == expected_code
        assert first_error["retryable"] is expected_retryable
        run_id = first[0]["data"]["run_id"]
        run = await repo.get_run(run_id)
        assert run is not None and run.status is RunStatus.FAILED
        assert run.error_code == expected_code

        await store.aclose()
        second = await _chat(http, key)

    assert len(model.stream_calls) == 1
    assert _events(second) == ["route", "error"]
    payload = second[-1]["data"]
    assert payload["code"] == expected_code
    assert payload["retryable"] is expected_retryable
    assert payload["message"] == expected_message
    assert "done" not in _events(second)


def test_retryable_codes_match_error_classes() -> None:
    """回放用的 retryable 表必须和 `app/core/errors.py` 里 retryable=True 的错误类保持一致。"""
    retryable_classes = [ToolFailed, BackendError, ModelError, RunTimeout, RateLimited, CircuitOpen]
    assert {cls.code for cls in retryable_classes if cls.retryable} == set(RETRYABLE_ERROR_CODES)
    assert "internal_error" not in RETRYABLE_ERROR_CODES
    assert RunTimeout("x").retryable is True
    assert InvalidRequest("x").retryable is False
    assert BudgetExceeded("x").retryable is False


async def test_cancelled_run_replays_as_retryable_error() -> None:
    """被取消的 run：from_db 回放为 error（可重试），不能是 done。"""
    settings = make_settings()
    repo = InMemoryRepository()
    store = MemoryEventStore()
    model = SlowModel(delay_s=0.05)
    app = create_app(
        settings, model=model, repo=repo, http_client=make_http(), event_store=store
    )
    runner = app.state.runner
    key = "cancel-from-db-1"

    agen = runner.stream(
        ChatCommand(message="你好", client_message_id=key), Caller("1001", "token-1001")
    )
    try:
        first = await anext(agen)
        assert first.type is EventType.ROUTE
        run_id = first.data["run_id"]
        await asyncio.sleep(0.02)
        await app.state.supervisor.aclose()
    finally:
        await agen.aclose()

    async def _is_cancelled() -> bool:
        run = await repo.get_run(run_id)
        return run is not None and run.status is RunStatus.CANCELLED

    await _wait_until(_is_cancelled)
    run = await repo.get_run(run_id)
    assert run is not None
    assert run.error_code == "internal_error"

    await store.aclose()
    replay = [
        event
        async for event in runner.stream(
            ChatCommand(message="你好", client_message_id=key), Caller("1001", "token-1001")
        )
    ]
    assert [e.type for e in replay] == [EventType.ROUTE, EventType.ERROR]
    assert replay[0].data["reason"] == "replay:from_db"
    payload = replay[1].data
    assert payload["code"] == "internal_error"
    assert payload["retryable"] is True
    assert payload["message"] == run.error == "客户端断开或任务被取消"


async def test_janitor_swept_run_replays_as_run_timeout_error() -> None:
    """巡检把僵尸 run 收敛成 cancelled(run_timeout)：回放必须是可重试的 run_timeout error。"""
    settings = make_settings()
    repo = InMemoryRepository()
    session = await repo.get_or_create_session(None, "1001", None, "app", "巡检会话")
    key = "swept-from-db-1"
    run = await repo.start_run(
        Run(
            id="",
            session_id=session.id,
            user_message_id="",
            route=Route.L1,
            intent=Intent.CHAT,
            model="scripted",
            user_id="1001",
            idempotency_key=key,
        )
    )
    repo._runs[run.id]["created"] = "2000-01-01 00:00:00.000000"

    from app.runtime.janitor import sweep_once

    closed = await sweep_once(repo, timeout_s=900)
    assert closed == [run.id]
    swept = await repo.get_run(run.id)
    assert swept is not None
    assert swept.status is RunStatus.CANCELLED
    assert swept.error_code == "run_timeout"

    store = MemoryEventStore()
    model = ScriptedModel()
    app = create_app(
        settings, model=model, repo=repo, http_client=make_http(), event_store=store
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://agent"
    ) as http:
        replay = await _chat(http, key)

    assert len(model.stream_calls) == 0
    assert _events(replay) == ["route", "error"]
    assert replay[0]["data"]["reason"] == "replay:from_db"
    payload = replay[-1]["data"]
    assert payload["code"] == "run_timeout"
    assert payload["retryable"] is True
    assert payload["message"] == swept.error


async def test_success_from_db_replay_still_returns_done() -> None:
    """成功 run 的 from_db 回放保持原样：route + done，答案 / message_id 仍从库内回填。"""
    settings = make_settings()
    repo = InMemoryRepository()
    store = MemoryEventStore()
    model = ScriptedModel(chunks=("我在", "呢。"))
    app = create_app(
        settings, model=model, repo=repo, http_client=make_http(), event_store=store
    )
    key = "ok-from-db-1"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://agent"
    ) as http:
        first = await _chat(http, key)
        await store.aclose()
        second = await _chat(http, key)

    assert len(model.stream_calls) == 1
    assert _events(second) == ["route", "done"]
    first_done = first[-1]["data"]
    done = second[-1]["data"]
    assert done["replayed"] is True
    assert done["replay_mode"] == "from_db"
    assert done["answer"] == "我在呢。"
    assert done["answer"] == first_done["answer"]
    assert done["message_id"] == first_done["message_id"]


async def test_failed_run_with_intact_log_replays_once_without_duplicate_error() -> None:
    """事件日志还在时原样回放：不合成第二条 error，也不出现 done。"""
    settings = make_settings()
    repo = InMemoryRepository()
    store = MemoryEventStore()
    model = ScriptedModel(fail_stream=ModelError("上游 502"))
    app = create_app(
        settings, model=model, repo=repo, http_client=make_http(), event_store=store
    )
    key = "fail-with-log-1"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://agent"
    ) as http:
        first = await _chat(http, key)
        second = await _chat(http, key)

    assert len(model.stream_calls) == 1
    assert _events(second) == ["route", "error"]
    assert [e["id"] for e in second] == [e["id"] for e in first]
    assert _events(second).count("error") == 1
    assert second[-1]["data"] == first[-1]["data"]
    assert "done" not in _events(second)


async def test_follow_synthesizes_done_when_event_log_lost() -> None:
    """follow：库已 succeeded、日志已清空 → 合成唯一 done（不写日志）。"""
    settings = make_settings()
    repo = InMemoryRepository()
    store = MemoryEventStore()
    app = create_app(
        settings,
        model=ScriptedModel(chunks=("我在", "呢。")),
        repo=repo,
        http_client=make_http(),
        event_store=store,
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://agent"
    ) as http:
        first = await _chat(http, "ok-follow-lost-1")
    run_id = first[0]["data"]["run_id"]
    await store.aclose()

    seen = [
        e
        async for e in follow_events(
            store, repo, run_id, 0, poll_s=0.01, idle_timeout_s=1.0
        )
    ]
    assert [e.type for e in seen] == [EventType.DONE]
    assert seen[0].seq == 1
    assert seen[0].data["answer"] == "我在呢。"
    assert seen[0].data["replay_mode"] == "from_db"
    assert seen[0].data["replayed"] is True
    assert seen[0].data["run_id"] == run_id
    assert await store.events(run_id, 0) == [], "合成事件只读，不得写回日志"


async def test_follow_synthesizes_error_when_event_log_lost() -> None:
    """follow：库已 failed、日志已清空 → 合成 error（seq = 游标 + 1），不能静默 return。"""
    settings = make_settings()
    repo = InMemoryRepository()
    store = MemoryEventStore()
    model = ScriptedModel(fail_stream=ModelError("上游 502"))
    app = create_app(
        settings, model=model, repo=repo, http_client=make_http(), event_store=store
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://agent"
    ) as http:
        first = await _chat(http, "fail-follow-lost-1")
    run_id = first[0]["data"]["run_id"]
    await store.aclose()

    seen = [
        e
        async for e in follow_events(
            store, repo, run_id, 2, poll_s=0.01, idle_timeout_s=1.0
        )
    ]
    assert [e.type for e in seen] == [EventType.ERROR]
    assert seen[0].seq == 3
    data = seen[0].data
    assert data["code"] == "model_error"
    assert data["retryable"] is True
    assert data["message"] == "上游 502"
    assert await store.events(run_id, 0) == []


async def test_partial_log_is_completed_with_synthesized_terminal() -> None:
    """事件日志只剩一条 route（写到一半被清）：follow 与 from_db 回放都补一条终止事件。"""
    settings = make_settings()
    repo = InMemoryRepository()
    store = MemoryEventStore()
    model = ScriptedModel(fail_stream=ModelError("上游 502"))
    app = create_app(
        settings, model=model, repo=repo, http_client=make_http(), event_store=store
    )
    key = "partial-log-1"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://agent"
    ) as http:
        first = await _chat(http, key)
        await store.aclose()
        run_id = first[0]["data"]["run_id"]
        session_id = first[0]["data"]["session_id"]
        await store.append(
            run_id,
            Event(
                EventType.ROUTE,
                {
                    "session_id": session_id,
                    "run_id": run_id,
                    "route": "L1",
                    "intent": "chat",
                    "reason": "default",
                },
                1,
            ),
        )

        seen = [
            e
            async for e in follow_events(
                store, repo, run_id, 0, poll_s=0.01, idle_timeout_s=1.0
            )
        ]
        assert [e.type for e in seen] == [EventType.ROUTE, EventType.ERROR]
        assert [e.seq for e in seen] == [1, 2]
        assert seen[1].data["code"] == "model_error"

        second = await _chat(http, key)

    assert len(model.stream_calls) == 1
    assert _events(second) == ["route", "error"]
    assert [e["id"] for e in second] == [1, 2]
    assert second[-1]["data"]["code"] == "model_error"
    assert second[-1]["data"]["retryable"] is True
    assert second[0]["data"]["reason"] == "default"
    log = await store.events(run_id, 0)
    assert [e.type for e in log] == [EventType.ROUTE], "重放补出的终止事件不得写回日志"


async def test_idempotent_retry_while_running_attaches_to_terminal() -> None:
    """库仍 RUNNING 的幂等重试：回放已有事件并 follow 到终态，不重复执行、不提前收口。"""
    settings = make_settings()
    repo = InMemoryRepository()
    store = MemoryEventStore()
    model = SlowModel(delay_s=0.03)
    app = create_app(
        settings, model=model, repo=repo, http_client=make_http(), event_store=store
    )
    key = "running-attach-1"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://agent"
    ) as http:
        first_task = asyncio.create_task(_chat(http, key))

        async def _running() -> bool:
            existing = await repo.find_run_by_idempotency("1001", key)
            return existing is not None and existing.status is RunStatus.RUNNING

        await _wait_until(_running)

        second = await _chat(http, key)
        first = await first_task

    assert len(model.stream_calls) == 1, "运行中的同 key 重试不得重复执行"
    assert _events(second).count("done") == 1, f"第二个响应必须恰好一个 done：{_events(second)}"
    assert _events(second).count("error") == 0
    assert _events(first)[-1] == "done"
    assert _events(second)[-1] == "done"
    assert second[-1]["data"]["run_id"] == first[-1]["data"]["run_id"]
    assert second[-1]["data"]["answer"] == "第一段第二段第三段"
    assert first[-1]["data"]["answer"] == "第一段第二段第三段"
    assert second[-1]["data"]["replayed"] is True
    ids = [e["id"] for e in second]
    assert ids == sorted(ids) and len(ids) == len(set(ids)), "回放事件 id 必须严格递增不重复"


async def test_terminal_event_from_db_returns_none_for_non_terminal() -> None:
    """非终态（如 awaiting_confirmation）不合成终止事件。"""
    repo = InMemoryRepository()
    run = Run(
        id="r-wait",
        session_id="s1",
        user_message_id="m1",
        route=Route.L1,
        intent=Intent.CHAT,
        model="scripted",
        status=RunStatus.AWAITING_CONFIRMATION,
    )
    assert await terminal_event_from_db(repo, "s1", run, 5) is None
