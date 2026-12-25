"""B3/B4 回归：流式已吐字后断流不得重试；``run_timeout`` 可重试。

B3：旧 ``_stream_once`` 把「已经向下游 yield 过 delta 的流中断」也当可重试，
attempt 循环会重新发请求并从头发 chunk，客户端会把同一段正文拼两遍。现在的契约：

- 本轮请求已吐过任何 chunk → ``httpx.TimeoutException`` / ``httpx.TransportError``
  以及任何重试路径一律立即 ``ModelError``，不 sleep、不重发、不从头重放；
- 未吐字前 → 429/5xx/超时仍按 ``llm_max_retries`` 原次数重试；
- ``stream_options`` 降级只在尚未吐字时发生。

B4：``RunTimeout.retryable = True``，对齐 ``docs/spec/agent-runtime-api.md`` 4.3.1。

全部使用 ``httpx.MockTransport`` + 自定义 ``AsyncByteStream``，不发真实网络请求；
``asyncio.sleep`` 被替换为只记录时长的桩，测试不真的等待。
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

import httpx
import pytest
from conftest import make_settings

from app.core.circuit import counts_as_failure
from app.core.errors import AgentError, BudgetExceeded, ModelError, RunTimeout
from app.domain.models import Usage
from app.llm import openai_compat
from app.llm.base import StreamChunk
from app.llm.openai_compat import OpenAICompatModel

MESSAGES: list[dict[str, Any]] = [{"role": "user", "content": "今天适合带猫出门吗？"}]

Handler = Callable[[httpx.Request], httpx.Response]


def _sse_delta(text: str) -> bytes:
    obj = {"choices": [{"delta": {"content": text}}]}
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n".encode()


def _sse_usage() -> bytes:
    obj = {"choices": [], "usage": {"prompt_tokens": 11, "completion_tokens": 7}}
    return f"data: {json.dumps(obj)}\n\n".encode()


def _full_sse() -> list[bytes]:
    """一次正常完整的 SSE 响应：两段正文 + usage 帧 + [DONE]。"""
    return [_sse_delta("第一段"), _sse_delta("第二段"), _sse_usage(), b"data: [DONE]\n\n"]


class _ScriptedByteStream(httpx.AsyncByteStream):
    """按脚本先吐出若干字节，再抛出给定异常，模拟流到一半断掉。"""

    def __init__(self, chunks: list[bytes], error: Exception | None = None) -> None:
        self._chunks = chunks
        self._error = error

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for chunk in self._chunks:
            yield chunk
        if self._error is not None:
            raise self._error

    async def aclose(self) -> None:
        return None


@asynccontextmanager
async def _open_model(handler: Handler, *, max_retries: int = 2) -> AsyncIterator[OpenAICompatModel]:
    settings = make_settings(
        llm_base_url="http://llm.test/v1",
        llm_model="test-model",
        llm_max_retries=max_retries,
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        yield OpenAICompatModel(settings, client)


def _patch_sleep(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """替换 ``openai_compat.asyncio.sleep``：只记录退避时长，不真的等待。"""
    delays: list[float] = []

    async def fake_sleep(delay: float) -> None:
        delays.append(delay)

    monkeypatch.setattr(openai_compat.asyncio, "sleep", fake_sleep)
    return delays


# ---------------------------------------------------------------------------
# B3：已吐字 → 断流不重试，delta 不重复
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "error",
    [
        httpx.ReadError("connection reset by peer"),
        httpx.ReadTimeout("read timed out"),
    ],
    ids=["transport-error", "timeout"],
)
async def test_interrupted_stream_after_delta_is_not_retried(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    sleeps = _patch_sleep(monkeypatch)
    payloads: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payloads.append(json.loads(request.content))
        return httpx.Response(
            200,
            stream=_ScriptedByteStream([_sse_delta("前半段"), _sse_delta("后半段")], error),
        )

    async with _open_model(handler, max_retries=2) as model:
        seen: list[str] = []
        with pytest.raises(ModelError) as excinfo:
            async for chunk in model.stream(MESSAGES):
                seen.append(chunk.text or "")
        snapshot = await model.breaker.snapshot()

    assert len(payloads) == 1, "已吐字后的断流不得再发请求重试"
    assert seen == ["前半段", "后半段"], "每个 delta 只能出现一次，不能从头重放"
    assert sleeps == [], "已吐字后不得 sleep 退避"
    assert excinfo.value.__cause__ is error
    assert "中断" in str(excinfo.value)
    assert "已输出部分内容" in str(excinfo.value)
    assert excinfo.value.retryable is True
    # 仍然按模型失败计数（ModelError.retryable=True），熔断语义不变
    assert counts_as_failure(excinfo.value) is True
    assert snapshot.failures == 1


# ---------------------------------------------------------------------------
# B2：未吐字 → 传输错误 / 超时 / 429 / 5xx 仍按原次数重试
# ---------------------------------------------------------------------------


async def test_transport_error_before_first_chunk_retries_and_succeeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps = _patch_sleep(monkeypatch)
    payloads: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payloads.append(json.loads(request.content))
        if len(payloads) == 1:
            raise httpx.ConnectError("connection refused", request=request)
        return httpx.Response(200, stream=_ScriptedByteStream(_full_sse()))

    async with _open_model(handler, max_retries=2) as model:
        chunks = [chunk async for chunk in model.stream(MESSAGES)]

    assert len(payloads) == 2
    assert sleeps == [0.4], "首次重试按 0.4s 退避（现有 _backoff 语义不变）"
    assert [c.text for c in chunks if c.text] == ["第一段", "第二段"]
    assert chunks[-1].usage == Usage(prompt_tokens=11, completion_tokens=7)


async def test_stream_breaks_before_first_chunk_retries_and_succeeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps = _patch_sleep(monkeypatch)
    payloads: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payloads.append(json.loads(request.content))
        if len(payloads) == 1:
            # 200 已建立但一帧都没吐就断：仍属「未吐字」，可以重试
            return httpx.Response(
                200,
                stream=_ScriptedByteStream([], httpx.ReadError("reset before first byte")),
            )
        return httpx.Response(200, stream=_ScriptedByteStream(_full_sse()))

    async with _open_model(handler, max_retries=2) as model:
        chunks = [chunk async for chunk in model.stream(MESSAGES)]

    assert len(payloads) == 2
    assert sleeps == [0.4]
    assert [c.text for c in chunks if c.text] == ["第一段", "第二段"]
    assert chunks[-1].usage == Usage(prompt_tokens=11, completion_tokens=7)


@pytest.mark.parametrize(
    "error_cls",
    [httpx.ConnectError, httpx.ReadTimeout],
    ids=["connect-error", "read-timeout"],
)
async def test_transport_error_before_output_exhausts_original_attempts(
    monkeypatch: pytest.MonkeyPatch, error_cls: type[httpx.TransportError]
) -> None:
    sleeps = _patch_sleep(monkeypatch)
    payloads: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payloads.append(json.loads(request.content))
        raise error_cls("boom")

    async with _open_model(handler, max_retries=2) as model:
        with pytest.raises(ModelError) as excinfo:
            async for _ in model.stream(MESSAGES):
                pass

    assert len(payloads) == 3, "llm_max_retries=2 → 首发 1 次 + 重试 2 次"
    assert sleeps == [0.4, 0.8]
    assert "模型接口不可达" in str(excinfo.value)


async def test_retryable_status_before_output_still_retries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps = _patch_sleep(monkeypatch)
    payloads: list[dict[str, Any]] = []
    statuses = [429, 500]

    def handler(request: httpx.Request) -> httpx.Response:
        payloads.append(json.loads(request.content))
        if statuses:
            status = statuses.pop(0)
            headers = {"Retry-After": "1.5"} if status == 429 else {}
            return httpx.Response(status, headers=headers, json={"error": "busy"})
        return httpx.Response(200, stream=_ScriptedByteStream(_full_sse()))

    async with _open_model(handler, max_retries=2) as model:
        chunks = [chunk async for chunk in model.stream(MESSAGES)]

    assert len(payloads) == 3
    assert sleeps == [1.5, 0.8], "429 尊重 Retry-After；5xx 用指数退避（0.4 * 2^1）"
    assert [c.text for c in chunks if c.text] == ["第一段", "第二段"]


@pytest.mark.parametrize("status", [429, 500, 503])
async def test_retryable_status_before_output_exhausts_original_attempts(
    monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    sleeps = _patch_sleep(monkeypatch)
    payloads: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payloads.append(json.loads(request.content))
        return httpx.Response(status, json={"error": "busy"})

    async with _open_model(handler, max_retries=2) as model:
        with pytest.raises(ModelError) as excinfo:
            async for _ in model.stream(MESSAGES):
                pass

    assert len(payloads) == 3, "llm_max_retries=2 → 首发 1 次 + 重试 2 次"
    assert sleeps == [0.4, 0.8]
    assert excinfo.value.detail["status"] == status
    assert "body" in excinfo.value.detail


# ---------------------------------------------------------------------------
# stream_options 降级：只在未吐字时发生
# ---------------------------------------------------------------------------


async def test_stream_options_downgrade_retries_without_option(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps = _patch_sleep(monkeypatch)
    payloads: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payloads.append(json.loads(request.content))
        if len(payloads) == 1:
            return httpx.Response(
                400, json={"error": {"message": "Unknown parameter: 'stream_options'"}}
            )
        return httpx.Response(200, stream=_ScriptedByteStream(_full_sse()))

    async with _open_model(handler, max_retries=2) as model:
        chunks = [chunk async for chunk in model.stream(MESSAGES)]

    assert len(payloads) == 2
    assert payloads[0]["stream_options"] == {"include_usage": True}
    assert "stream_options" not in payloads[1]
    assert payloads[1]["stream"] is True
    assert sleeps == [], "400 降级不走退避 sleep"
    assert [c.text for c in chunks if c.text] == ["第一段", "第二段"]
    assert chunks[-1].usage == Usage(prompt_tokens=11, completion_tokens=7)


async def test_non_400_error_does_not_downgrade_stream_options(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps = _patch_sleep(monkeypatch)
    payloads: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payloads.append(json.loads(request.content))
        return httpx.Response(422, json={"error": {"message": "bad request"}})

    async with _open_model(handler, max_retries=2) as model:
        with pytest.raises(ModelError) as excinfo:
            async for _ in model.stream(MESSAGES):
                pass

    assert len(payloads) == 1
    assert sleeps == []
    assert excinfo.value.detail["status"] == 422


async def test_downgrade_is_skipped_once_any_chunk_was_yielded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """锁住 ``_stream_guarded`` 的 yielded 护栏。

    真实传输里 400 只会在吐字前出现，所以这里打桩 ``_stream_once``：
    先 yield 一个 chunk，再抛一个「看起来像 stream_options 400」的 ModelError，
    断言外层不会 pop 掉 stream_options 再调一次 `_stream_once`。
    """
    payloads: list[dict[str, Any]] = []

    async def fake_stream_once(payload: dict[str, Any]) -> AsyncIterator[StreamChunk]:
        payloads.append(dict(payload))
        yield StreamChunk(text="半截")
        raise ModelError(
            "模型接口 400",
            detail={"status": 400, "body": "Unknown parameter: 'stream_options'"},
        )

    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover - 不应被调用
        raise AssertionError("已吐字后不应再发请求")

    async with _open_model(handler, max_retries=2) as model:
        monkeypatch.setattr(model, "_stream_once", fake_stream_once)
        seen: list[str] = []
        with pytest.raises(ModelError) as excinfo:
            async for chunk in model.stream(MESSAGES):
                seen.append(chunk.text or "")

    assert seen == ["半截"]
    assert len(payloads) == 1, "已吐字后不得降级再请求"
    assert "stream_options" in payloads[0]
    assert excinfo.value.detail["status"] == 400


# ---------------------------------------------------------------------------
# B4：RunTimeout 可重试（spec 4.3.1）
# ---------------------------------------------------------------------------


def test_run_timeout_retryable_matches_spec() -> None:
    err = RunTimeout("运行超过限额未完成")

    assert err.code == "run_timeout"
    assert err.retryable is True
    assert err.to_payload() == {
        "code": "run_timeout",
        "message": "运行超过限额未完成",
        "retryable": True,
    }
    # retryable=True 同时流入熔断计数口径（counts_as_failure 只看 retryable）
    assert counts_as_failure(err) is True


def test_other_error_retryable_flags_unchanged() -> None:
    """B4 只改 RunTimeout：其它错误类的 retryable 保持原值。"""
    assert AgentError("x").retryable is False
    assert BudgetExceeded("x").retryable is False
    assert ModelError("x").retryable is True
