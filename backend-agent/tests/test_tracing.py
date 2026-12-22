"""最小 OpenTelemetry trace（S1.67 / BACKLOG B5）验收。

覆盖：
1. 配置与开关：`PET_AGENT_OTEL_*` 环境变量、默认空 endpoint 关导出、header 解析、采样比例校验；
2. 生命周期：setup 幂等、无 endpoint 不构造真实导出器、显式 exporter 注入可替换、shutdown 复位；
3. 真实 run（ASGI 全链路，真实 runner/graph/gateway）：一次 run = 一条 trace，
   `agent.run` 根 span + `agent.llm.call` / `agent.tool.call` 子 span；attrs 只含元数据；
   日志 `trace_id` / `span_id` 与 span 一致；失败、取消路径也正确结束根 span；
4. 容错：导出器抛异常不影响对话；未初始化 tracing / 采样为 0 时 run 照常成功。
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx
import opentelemetry.exporter.otlp.proto.http.trace_exporter as otlp_http
import pytest
from conftest import AUTH_HEADERS, make_http, make_settings, parse_sse
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind, StatusCode
from pydantic import ValidationError

from app.api import create_app
from app.core import tracing
from app.core.errors import ModelError
from app.core.logging import JsonFormatter
from app.domain.events import EventType
from app.domain.models import RunStatus, Usage
from app.graph.prompts import PROMPT_VERSION
from app.llm import LLMReply, ScriptedModel, StreamChunk, ToolCall
from app.runtime import Caller, ChatCommand
from app.storage import InMemoryRepository


@pytest.fixture(autouse=True)
def _isolate_tracing() -> Any:
    """每个用例前后都复位 tracing 模块状态，绝不把注入的 exporter 留给别的测试文件。"""
    tracing.shutdown_tracing()
    yield
    tracing.shutdown_tracing()


class JsonCapture(logging.Handler):
    """按 JsonFormatter 的真实输出捕获日志（与线上日志同一套字段）。"""

    def __init__(self) -> None:
        super().__init__()
        self.setFormatter(JsonFormatter())
        self.records: list[dict[str, Any]] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(json.loads(self.format(record)))


class _ExplodingExporter(SpanExporter):
    """导出必炸的 exporter：验证导出失败不会冒泡到对话路径。"""

    def __init__(self) -> None:
        self.export_calls = 0

    def export(self, spans: Any) -> SpanExportResult:
        self.export_calls += 1
        raise RuntimeError("collector down")

    def shutdown(self) -> None:
        return None


class _FakeOTLPExporter:
    """替身 OTLPSpanExporter：记录构造参数（endpoint / headers）并收集导出的 span。"""

    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs
        self.exported: list[Any] = []
        self.shutdown_called = False

    def export(self, spans: Any) -> SpanExportResult:
        self.exported.extend(spans)
        return SpanExportResult.SUCCESS

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return True

    def shutdown(self) -> None:
        self.shutdown_called = True


def _span_hex(span: Any) -> tuple[str, str]:
    context = span.get_span_context()
    return format(context.trace_id, "032x"), format(context.span_id, "016x")


async def _wait_for_spans(
    exporter: InMemorySpanExporter, name: str = tracing.RUN_SPAN, timeout_s: float = 5.0
) -> list[Any]:
    """根 span 最后结束：一旦它出现在 exporter 里，本次 run 的全部子 span 都已结束。"""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        spans = list(exporter.get_finished_spans())
        if any(span.name == name for span in spans):
            return spans
        await asyncio.sleep(0.01)
    finished = [span.name for span in exporter.get_finished_spans()]
    raise AssertionError(f"等待 {name} span 超时；已结束的 span：{finished}")


async def _chat(client: httpx.AsyncClient, text: str, **body: Any) -> list[dict[str, Any]]:
    response = await client.post(
        "/agent/chat", json={"message": text, **body}, headers=AUTH_HEADERS
    )
    assert response.status_code == 200
    return parse_sse(response.text)


def _l2_model() -> ScriptedModel:
    """先调一次 search_logs，再基于工具结果作答（与 test_l2_end_to_end_with_tool 同款）。"""
    return ScriptedModel(
        replies=[
            LLMReply(
                tool_calls=[
                    ToolCall(
                        id="c1",
                        name="search_logs",
                        arguments={"keyword": "疫苗"},
                        raw_arguments='{"keyword": "疫苗"}',
                    )
                ]
            ),
            LLMReply(text="9 月 1 日打过加强针。"),
        ]
    )


def _register_json_capture() -> tuple[JsonCapture, logging.Logger]:
    """在 create_app 之后挂 handler（configure_logging 会重置 root handlers）。"""
    capture = JsonCapture()
    root_logger = logging.getLogger()
    root_logger.addHandler(capture)
    return capture, root_logger


# ---------------------------------------------------------------------- 配置 / 解析
def test_settings_defaults_and_env_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    defaults = make_settings()
    assert defaults.otel_endpoint == ""
    assert defaults.otel_service_name == "pet-agent"
    assert defaults.otel_headers == ""
    assert defaults.otel_sample_ratio == 1.0

    monkeypatch.setenv("PET_AGENT_OTEL_ENDPOINT", "http://localhost:4318/v1/traces")
    monkeypatch.setenv("PET_AGENT_OTEL_SERVICE_NAME", "pet-agent-ci")
    monkeypatch.setenv("PET_AGENT_OTEL_HEADERS", "Authorization=Bearer abc")
    monkeypatch.setenv("PET_AGENT_OTEL_SAMPLE_RATIO", "0.25")

    settings = make_settings()
    assert settings.otel_endpoint == "http://localhost:4318/v1/traces"
    assert settings.otel_service_name == "pet-agent-ci"
    assert settings.otel_headers == "Authorization=Bearer abc"
    assert settings.otel_sample_ratio == 0.25


def test_sample_ratio_must_stay_within_zero_and_one() -> None:
    with pytest.raises(ValidationError):
        make_settings(otel_sample_ratio=1.5)
    with pytest.raises(ValidationError):
        make_settings(otel_sample_ratio=-0.1)


def test_parse_otel_headers() -> None:
    assert tracing.parse_otel_headers("") == {}
    assert tracing.parse_otel_headers("Authorization=Bearer s3cret, X-Tenant = t1, bad, =oops,") == {
        "Authorization": "Bearer s3cret",
        "X-Tenant": "t1",
    }
    # 值里带 = 时只按第一个 = 切分
    assert tracing.parse_otel_headers("traceparent=00=abc") == {"traceparent": "00=abc"}


# ---------------------------------------------------------------------- 日志 formatter
def test_json_formatter_adds_trace_context_only_with_active_span() -> None:
    exporter = InMemorySpanExporter()
    assert tracing.setup_tracing(make_settings(), exporter=exporter) is True
    span = tracing.start_run_span(run_id="r-1", user_id="u-1", route="L1", session_id="s-1")
    assert span is not None
    trace_hex, span_hex = _span_hex(span)
    assert len(trace_hex) == 32
    assert len(span_hex) == 16

    record = logging.LogRecord("agent.run", logging.INFO, __file__, 1, "hello", (), None)
    formatter = JsonFormatter()
    outside = json.loads(formatter.format(record))
    assert "trace_id" not in outside
    assert "span_id" not in outside

    with tracing.activate_span(span):
        inside = json.loads(formatter.format(record))
    assert inside["trace_id"] == trace_hex
    assert inside["span_id"] == span_hex

    tracing.finish_run_span(span, outcome="succeeded")


# ---------------------------------------------------------------------- 生命周期
def test_setup_tracing_default_off_is_idempotent(monkeypatch: pytest.MonkeyPatch) -> None:
    def _forbidden(**kwargs: Any) -> Any:
        raise AssertionError("空 endpoint 不应构造真实 OTLP 导出器")

    monkeypatch.setattr(otlp_http, "OTLPSpanExporter", _forbidden)

    settings = make_settings()
    assert tracing.setup_tracing(settings) is True
    assert tracing.is_tracing_enabled() is True
    tracer = tracing.get_tracer()
    assert tracing.setup_tracing(settings) is False  # 幂等：不重建、不叠加 provider
    assert tracing.get_tracer() is tracer

    provider = tracing._provider
    assert provider is not None
    assert provider._active_span_processor._span_processors == ()  # 没配 endpoint → 没导出器

    tracing.shutdown_tracing()
    assert tracing.is_tracing_enabled() is False
    assert tracing._provider is None
    assert type(tracing.get_tracer()).__name__ == "NoOpTracer"
    tracing.shutdown_tracing()  # 重复 shutdown 是空操作
    assert tracing.setup_tracing(settings) is True  # shutdown 之后可以重新初始化


def test_setup_tracing_with_endpoint_uses_batch_otlp_exporter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created: list[_FakeOTLPExporter] = []

    def _factory(**kwargs: Any) -> _FakeOTLPExporter:
        exporter = _FakeOTLPExporter(**kwargs)
        created.append(exporter)
        return exporter

    monkeypatch.setattr(otlp_http, "OTLPSpanExporter", _factory)
    settings = make_settings(
        otel_endpoint="http://localhost:4318/v1/traces",
        otel_service_name="pet-agent-test",
        otel_headers="Authorization=Bearer s3cret, X-Tenant = t1",
    )
    assert tracing.setup_tracing(settings) is True
    assert len(created) == 1
    assert created[0].kwargs["endpoint"] == "http://localhost:4318/v1/traces"
    assert created[0].kwargs["headers"] == {"Authorization": "Bearer s3cret", "X-Tenant": "t1"}

    provider = tracing._provider
    assert provider is not None
    assert provider.resource.attributes["service.name"] == "pet-agent-test"
    processors = provider._active_span_processor._span_processors
    assert len(processors) == 1
    assert isinstance(processors[0], BatchSpanProcessor)

    span = tracing.start_run_span(run_id="r-batch", user_id="u-1")
    assert span is not None
    tracing.finish_run_span(span, outcome="succeeded")
    tracing.shutdown_tracing()  # flush + 关闭导出器
    assert created[0].shutdown_called is True
    assert [s.name for s in created[0].exported] == [tracing.RUN_SPAN]


def test_explicit_exporter_injection_replaces_previous_provider() -> None:
    first = InMemorySpanExporter()
    second = InMemorySpanExporter()
    assert tracing.setup_tracing(make_settings(), exporter=first) is True
    span = tracing.start_run_span(run_id="r-1", user_id="u-1")
    tracing.finish_run_span(span, outcome="succeeded")
    assert [s.name for s in first.get_finished_spans()] == [tracing.RUN_SPAN]

    assert tracing.setup_tracing(make_settings(), exporter=second) is True
    span = tracing.start_run_span(run_id="r-2", user_id="u-1")
    tracing.finish_run_span(span, outcome="succeeded")
    assert [s.name for s in second.get_finished_spans()] == [tracing.RUN_SPAN]
    assert len(first.get_finished_spans()) == 1  # 旧 exporter 不再收到新 span

    # 已初始化时再按配置 setup 不重置（幂等；不会吞掉注入的 exporter）
    assert tracing.setup_tracing(make_settings()) is False
    assert tracing.get_tracer() is not None


async def test_lifespan_sets_up_and_shuts_down_tracing() -> None:
    app = create_app(make_settings(), repo=InMemoryRepository(), http_client=make_http())
    assert tracing.is_tracing_enabled() is False
    async with app.router.lifespan_context(app):  # type: ignore[attr-defined]
        assert tracing.is_tracing_enabled() is True
    assert tracing.is_tracing_enabled() is False


def test_llm_attempt_counter_is_per_call_and_reflects_retries() -> None:
    exporter = InMemorySpanExporter()
    assert tracing.setup_tracing(make_settings(), exporter=exporter) is True
    with tracing.llm_call_span(model="scripted", phase="complete", route="L2"):
        tracing.note_llm_attempt()
        tracing.note_llm_attempt()
    with tracing.llm_call_span(model="scripted", phase="stream", route="L2"):
        pass
    spans = exporter.get_finished_spans()
    assert [s.attributes["attempt"] for s in spans] == [2, 1]


# ---------------------------------------------------------------------- 真实 run 集成
async def test_real_run_emits_root_llm_and_tool_spans() -> None:
    settings = make_settings()
    exporter = InMemorySpanExporter()
    assert tracing.setup_tracing(settings, exporter=exporter) is True
    app = create_app(
        settings,
        model=_l2_model(),
        repo=InMemoryRepository(),
        http_client=make_http(),
    )
    capture, root_logger = _register_json_capture()
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://agent"
        ) as client:
            events = await _chat(client, "上次疫苗是什么时候", pet_id="5001")
        spans = await _wait_for_spans(exporter)
        await app.state.supervisor.aclose()
    finally:
        root_logger.removeHandler(capture)
        tracing.shutdown_tracing()

    assert [e["event"] for e in events] == ["route", "tool", "delta", "delta", "done"]
    done = events[-1]["data"]
    run_id = done["run_id"]

    roots = [s for s in spans if s.name == tracing.RUN_SPAN]
    llm_spans = [s for s in spans if s.name == tracing.LLM_SPAN]
    tool_spans = [s for s in spans if s.name == tracing.TOOL_SPAN]
    assert len(roots) == 1
    # L2 工具循环：2 次 complete（工具决策 + 工具结果后的收口）+ 1 次流式最终回答。
    assert len(llm_spans) == 3
    assert len(tool_spans) == 1
    assert len(spans) == 5

    root = roots[0]
    assert root.parent is None
    trace_hex, root_span_hex = _span_hex(root)
    attrs = dict(root.attributes or {})
    assert attrs["run_id"] == run_id
    assert attrs["user_id"] == "1001"
    assert attrs["pet_id"] == "5001"
    assert attrs["route"] == "L2"
    assert attrs["intent"] == done["intent"]
    assert attrs["session_id"] == done["session_id"]
    assert attrs["channel"] == "app"
    assert attrs["model"] == "scripted"
    assert attrs["prompt_version"] == PROMPT_VERSION == done["prompt_version"]
    assert attrs["outcome"] == "succeeded"
    assert attrs["steps"] == len(done["steps"]) == 4
    assert attrs["citations"] == len(done["citations"]) == 1
    assert attrs["prompt_tokens"] == 10 == done["usage"]["prompt_tokens"]
    assert attrs["completion_tokens"] == 4 == done["usage"]["completion_tokens"]
    assert attrs["latency_ms"] >= 0
    assert root.status.status_code == StatusCode.OK

    for child in [*llm_spans, *tool_spans]:
        assert child.parent is not None
        assert child.parent.span_id == root.context.span_id
        assert child.parent.trace_id == root.context.trace_id
        assert child.context.trace_id == root.context.trace_id

    completes = sorted(
        (s for s in llm_spans if s.attributes.get("phase") == "complete"),
        key=lambda s: s.start_time,
    )
    stream = next(s for s in llm_spans if s.attributes.get("phase") == "stream")
    assert len(completes) == 2
    for span in completes:
        assert span.kind == SpanKind.CLIENT
        assert span.attributes["model"] == "scripted"
        assert span.attributes["route"] == "L2"
        assert span.attributes["attempt"] == 1
    assert [s.attributes["tool_calls"] for s in completes] == [1, 0]
    assert stream.kind == SpanKind.CLIENT
    assert stream.attributes["model"] == "scripted"
    assert stream.attributes["route"] == "L2"
    assert stream.attributes["attempt"] == 1
    assert stream.attributes["answer_chars"] == len("我在呢。")
    assert stream.attributes["prompt_tokens"] == 10
    assert stream.attributes["completion_tokens"] == 4

    tool = tool_spans[0]
    assert tool.attributes["tool"] == "search_logs"
    assert tool.attributes["ok"] is True
    assert tool.attributes["run_id"] == run_id
    assert tool.attributes["channel"] == "app"
    assert len(tool.attributes["args_digest"]) == 16
    assert tool.attributes["latency_ms"] >= 0
    assert "error_code" not in tool.attributes
    assert tool.status.status_code == StatusCode.UNSET

    # 不记正文：prompt / 回复 / 工具参数原文都不在 span 属性里，也没有原始字段名。
    serialized = "\n".join(
        json.dumps(dict(s.attributes or {}), ensure_ascii=False, default=str) for s in spans
    )
    for secret in ("上次疫苗是什么时候", "9 月 1 日打过加强针", "我在呢。", "疫苗", "keyword"):
        assert secret not in serialized
    for span in spans:
        for key in span.attributes or {}:
            assert key not in {"args", "arguments", "messages", "prompt", "answer", "text", "content"}

    # 同一个 run 的日志带同一个 trace_id；根 span 的 span_id 也一致；工具日志落在工具子 span。
    started = next(
        r for r in capture.records if r.get("logger") == "agent.run" and r["msg"] == "run started"
    )
    finished = next(
        r for r in capture.records if r.get("logger") == "agent.run" and r["msg"] == "run finished"
    )
    assert started["trace_id"] == trace_hex
    assert started["span_id"] == root_span_hex
    assert finished["trace_id"] == trace_hex
    assert finished["span_id"] == root_span_hex

    tool_record = next(
        r
        for r in capture.records
        if r.get("logger") == "agent.tool" and r["msg"] == "tool call"
    )
    assert tool_record["trace_id"] == trace_hex
    assert tool_record["span_id"] == format(tool.context.span_id, "016x")
    assert tool_record["span_id"] != root_span_hex  # 工具日志挂在子 span 上


async def test_failed_run_ends_root_span_with_error_status() -> None:
    exporter = InMemorySpanExporter()
    assert tracing.setup_tracing(make_settings(), exporter=exporter) is True
    app = create_app(
        make_settings(),
        model=ScriptedModel(fail_stream=ModelError("上游 429")),
        repo=InMemoryRepository(),
        http_client=make_http(),
    )
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://agent"
        ) as client:
            events = await _chat(client, "你好")
        spans = await _wait_for_spans(exporter)
        await app.state.supervisor.aclose()
    finally:
        tracing.shutdown_tracing()

    assert events[-1]["event"] == "error"
    assert events[-1]["data"]["code"] == "model_error"
    roots = [s for s in spans if s.name == tracing.RUN_SPAN]
    assert len(roots) == 1  # 只结束一次
    root = roots[0]
    assert root.attributes["outcome"] == "failed"
    assert root.attributes["error_code"] == "model_error"
    assert root.status.status_code == StatusCode.ERROR
    assert "model_error" in (root.status.description or "")

    llm_spans = [s for s in spans if s.name == tracing.LLM_SPAN]
    assert len(llm_spans) == 1
    assert llm_spans[0].status.status_code == StatusCode.ERROR
    assert llm_spans[0].parent.span_id == root.context.span_id


class _SlowModel(ScriptedModel):
    """每个 chunk 前 sleep 一点，给「取消」留出窗口（同 tests/test_reconnect.py 的 SlowModel）。"""

    def __init__(self, *, delay_s: float = 0.05) -> None:
        super().__init__()
        self._delay_s = delay_s

    async def stream(self, messages: list[dict[str, Any]]) -> AsyncIterator[StreamChunk]:
        self.stream_calls.append([dict(m) for m in messages])
        for text in ("第一段", "第二段", "第三段"):
            await asyncio.sleep(self._delay_s)
            yield StreamChunk(text=text)
        yield StreamChunk(usage=Usage(10, 4))


async def test_cancelled_run_ends_root_span_as_cancelled() -> None:
    exporter = InMemorySpanExporter()
    assert tracing.setup_tracing(make_settings(), exporter=exporter) is True
    repo = InMemoryRepository()
    app = create_app(make_settings(), model=_SlowModel(), repo=repo, http_client=make_http())
    agen = app.state.runner.stream(ChatCommand(message="你好"), Caller("1001", "token-1001"))
    try:
        first = await anext(agen)
        assert first.type is EventType.ROUTE
        run_id = first.data["run_id"]
        # 让后台 `_drain` 任务真正跑进流式 await 之后再模拟进程退出取消；
        # 若任务尚未开始就被 cancel，`_drive` 的 finally 不会执行（不能证明取消路径）。
        await asyncio.sleep(0.02)
        await app.state.supervisor.aclose()
        await agen.aclose()
        spans = await _wait_for_spans(exporter)
    finally:
        await agen.aclose()
        tracing.shutdown_tracing()

    roots = [s for s in spans if s.name == tracing.RUN_SPAN]
    assert len(roots) == 1  # 取消路径也只结束一次
    root = roots[0]
    assert root.attributes["outcome"] == "cancelled"
    assert "error_code" not in root.attributes
    assert root.status.status_code == StatusCode.UNSET

    stored = await repo.get_run(run_id)
    assert stored is not None and stored.status is RunStatus.CANCELLED


# ---------------------------------------------------------------------- 容错
async def test_exporter_failure_does_not_break_chat() -> None:
    exporter = _ExplodingExporter()
    assert tracing.setup_tracing(make_settings(), exporter=exporter) is True
    app = create_app(
        make_settings(),
        model=ScriptedModel(),
        repo=InMemoryRepository(),
        http_client=make_http(),
    )
    capture, root_logger = _register_json_capture()
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://agent"
        ) as client:
            events = await _chat(client, "你好")
        await app.state.supervisor.aclose()
    finally:
        root_logger.removeHandler(capture)
        tracing.shutdown_tracing()

    assert events[-1]["event"] == "done"
    assert events[-1]["data"]["answer"] == "我在呢。"
    assert exporter.export_calls >= 1  # 导出确实被调用并炸了
    started = next(
        r for r in capture.records if r.get("logger") == "agent.run" and r["msg"] == "run started"
    )
    assert len(started["trace_id"]) == 32  # 导出失败也不影响日志里的 trace 关联


async def test_sample_ratio_zero_still_serves_and_logs_trace_id() -> None:
    exporter = InMemorySpanExporter()
    settings = make_settings(otel_sample_ratio=0.0)
    assert tracing.setup_tracing(settings, exporter=exporter) is True
    app = create_app(
        settings,
        model=ScriptedModel(),
        repo=InMemoryRepository(),
        http_client=make_http(),
    )
    capture, root_logger = _register_json_capture()
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://agent"
        ) as client:
            events = await _chat(client, "你好")
        await app.state.supervisor.aclose()
    finally:
        root_logger.removeHandler(capture)
        tracing.shutdown_tracing()

    assert events[-1]["event"] == "done"
    assert exporter.get_finished_spans() == ()  # 0 采样：一个 span 都不导出
    started = next(
        r for r in capture.records if r.get("logger") == "agent.run" and r["msg"] == "run started"
    )
    assert len(started["trace_id"]) == 32  # 但 trace 上下文仍在，日志仍能按 trace 串
    assert len(started["span_id"]) == 16


async def test_run_without_tracing_setup_is_safe() -> None:
    """未调用 setup_tracing（等价于默认关闭 / 未启用）时 run 照常工作，日志不加 trace 字段。"""
    assert tracing.is_tracing_enabled() is False
    app = create_app(
        make_settings(),
        model=ScriptedModel(),
        repo=InMemoryRepository(),
        http_client=make_http(),
    )
    capture, root_logger = _register_json_capture()
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://agent"
        ) as client:
            events = await _chat(client, "你好")
        await app.state.supervisor.aclose()
    finally:
        root_logger.removeHandler(capture)

    assert events[-1]["event"] == "done"
    started = next(
        r for r in capture.records if r.get("logger") == "agent.run" and r["msg"] == "run started"
    )
    assert "trace_id" not in started
    assert "span_id" not in started
