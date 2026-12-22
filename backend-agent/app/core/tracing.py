"""最小 OpenTelemetry 接入（S1.67 B5）：一次 run 一条 trace，LLM / 工具调用是子 span。

设计要点（刻意保持最小、可测、可关）：

1. **默认关闭导出**：`settings.otel_endpoint` 为空时只建 TracerProvider（按采样记录 span，
   本地日志仍能带 trace_id/span_id），**不创建任何导出器**；填了 OTLP/HTTP 地址（例如
   `http://localhost:4318/v1/traces`）才懒加载 `OTLPSpanExporter` + `BatchSpanProcessor`。
2. **测试可注入**：不调用 `trace.set_tracer_provider`（SDK 的全局 provider 只能设置一次，
   反复注入 `InMemorySpanExporter` 会失效）。模块自己保存可替换的 provider/tracer，
   所有埋点统一走 `get_tracer()`。`setup_tracing(settings, exporter=...)` 是测试注入入口
   （走 `SimpleSpanProcessor`，span 结束即可断言）；`shutdown_tracing()` 复位。
3. **幂等**：`setup_tracing(settings)` 初始化过后再调用直接返回 False，不叠加 provider；
   显式注入 exporter/provider 时才替换旧状态。
4. **观测不能影响对话**：helper 全部容错；真实导出用 BatchSpanProcessor 异步批量发送，
   OTel SDK 自己会吞掉导出异常并记日志；未初始化时 `get_tracer()` 返回 NoOpTracer。
5. **不记正文**：span 属性只放 id、路由、模型、耗时、token 数、参数摘要（args_digest）
   这类元数据，绝不写 prompt / 回复 / 工具参数原文。
"""

from __future__ import annotations

import contextlib
import logging
import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SimpleSpanProcessor,
    SpanExporter,
)
from opentelemetry.sdk.trace.sampling import (
    ALWAYS_OFF,
    ALWAYS_ON,
    ParentBased,
    Sampler,
    TraceIdRatioBased,
)
from opentelemetry.trace import Span, SpanKind, Status, StatusCode, Tracer

if TYPE_CHECKING:  # 仅类型检查：运行期 config 不依赖 tracing，tracing 也不希望被 config 反向导入
    from ..config import Settings

tracing_log = logging.getLogger("agent.tracing")

# span 名称（看板/测试按这三个名字检索）
RUN_SPAN = "agent.run"
LLM_SPAN = "agent.llm.call"
TOOL_SPAN = "agent.tool.call"

_TRACER_NAME = "pet_agent"
_TRACER_VERSION = "0.3.0"

# 模块级可替换状态：所有埋点通过 get_tracer() 取 tracer，不依赖 OTel 全局 provider。
_provider: TracerProvider | None = None
_tracer: Tracer | None = None
_lock = threading.RLock()
_NOOP_TRACER = trace.NoOpTracer()

# 单次 LLM 调用里模型实现实际发起的上游 HTTP 尝试次数（重试时会 > 1）。
# 由 openai_compat 的每次尝试调用 note_llm_attempt() 累加，llm_call_span 退出时写成 attempt 属性。
_llm_attempts: ContextVar[int] = ContextVar("pet_agent_llm_attempts", default=0)


# ---------------------------------------------------------------------- 配置解析
def parse_otel_headers(raw: str) -> dict[str, str]:
    """把 `k=v,k2=v2` 解析成 OTLP HTTP 请求头；空项、缺 `=`、空 key 的坏项直接忽略。"""
    headers: dict[str, str] = {}
    for part in (raw or "").split(","):
        item = part.strip()
        if not item or "=" not in item:
            continue
        key, value = item.split("=", 1)
        key = key.strip()
        if key:
            headers[key] = value.strip()
    return headers


def _build_sampler(ratio: float) -> Sampler:
    try:
        value = float(ratio)
    except (TypeError, ValueError):
        value = 1.0
    if value >= 1.0:
        return ALWAYS_ON
    if value <= 0.0:
        return ALWAYS_OFF
    # 子 span 跟随父级采样结果：根 span 按比例抽，抽中的 run 整条链路都有
    return ParentBased(TraceIdRatioBased(value))


# ---------------------------------------------------------------------- 生命周期
def get_tracer() -> Tracer:
    """当前 tracer；未初始化时返回 NoOpTracer（span 调用仍安全，只是不记录）。"""
    return _tracer if _tracer is not None else _NOOP_TRACER


def is_tracing_enabled() -> bool:
    """是否已由 setup_tracing 初始化出 SDK tracer。"""
    return _tracer is not None


def setup_tracing(
    settings: Settings,
    *,
    exporter: SpanExporter | None = None,
    provider: TracerProvider | None = None,
) -> bool:
    """按配置初始化进程级 tracer；返回本次是否真正完成了初始化。

    - 默认（不传 exporter/provider）：`otel_endpoint` 为空 → 只建 TracerProvider，不建导出器；
      非空 → 建 OTLPSpanExporter + BatchSpanProcessor。
    - 测试注入：`exporter=InMemorySpanExporter()` → SimpleSpanProcessor（同步导出，立刻可断言）；
      也可直接传现成的 `provider`。显式注入会先关闭旧 provider 再替换，便于同一进程反复注入。
    - 幂等：已初始化且本次没有显式注入 → 直接返回 False，不会叠加 provider / 导出器。
    - 初始化失败只告警并返回 False，不抛出（不能让 tracing 拖垮进程启动或对话）。
    """
    global _provider, _tracer
    with _lock:
        explicit = exporter is not None or provider is not None
        if not explicit and _tracer is not None:
            return False
        old = _provider
        _provider = None
        _tracer = None
        if old is not None:
            _shutdown_provider(old)
        try:
            active = provider
            if active is None:
                active = _build_provider(
                    settings, exporter=exporter, simple=exporter is not None
                )
            tracer = active.get_tracer(_TRACER_NAME, _TRACER_VERSION)
            _provider = active
            _tracer = tracer
            return True
        except Exception:  # 配置写错 / 导出器构造失败都不应影响业务
            tracing_log.warning("tracing setup failed; spans stay disabled", exc_info=True)
            _provider = None
            _tracer = None
            return False


def shutdown_tracing() -> None:
    """flush 并关闭当前 provider，复位模块状态（可重复调用；未初始化时是空操作）。"""
    global _provider, _tracer
    with _lock:
        provider = _provider
        _provider = None
        _tracer = None
    if provider is not None:
        _shutdown_provider(provider)


def _shutdown_provider(provider: TracerProvider) -> None:
    try:
        provider.shutdown()
    except Exception:  # 关闭失败只告警，绝不能影响进程退出
        tracing_log.warning("tracing provider shutdown failed", exc_info=True)


def _build_provider(
    settings: Settings, *, exporter: SpanExporter | None, simple: bool
) -> TracerProvider:
    resource = Resource.create({"service.name": settings.otel_service_name or "pet-agent"})
    provider = TracerProvider(
        resource=resource, sampler=_build_sampler(settings.otel_sample_ratio)
    )
    if exporter is None and settings.otel_endpoint:
        # 延迟导入：未配置 endpoint 时连导出器模块都不加载，更不会创建真实导出器。
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        exporter = OTLPSpanExporter(
            endpoint=settings.otel_endpoint,
            headers=parse_otel_headers(settings.otel_headers) or None,
        )
    if exporter is not None:
        processor = SimpleSpanProcessor(exporter) if simple else BatchSpanProcessor(exporter)
        provider.add_span_processor(processor)
    return provider


# ---------------------------------------------------------------------- 属性 / 上下文 helper
def _clean_attrs(attributes: Mapping[str, Any]) -> dict[str, Any]:
    """OTel 属性不接受 None：去掉 None（保留 0 / False / ""），让属性集合稳定可断言。"""
    return {key: value for key, value in attributes.items() if value is not None}


@contextmanager
def activate_span(span: Span | None) -> Iterator[None]:
    """把已创建的 span 设为当前 span（不负责结束它）；span=None 时为空操作。

    runner 的 `_drive` 是跨 task 续跑的 async generator，不能把 OTel 的
    `start_as_current_span` 上下文跨 yield 持有（context token 不能跨 task detach）。
    所以根 span 手动 start，在真正执行的后台任务里用本 helper 挂成 current。
    """
    if span is None:
        yield
        return
    with trace.use_span(span, end_on_exit=False):
        yield


# ---------------------------------------------------------------------- 根 span
def start_run_span(
    *,
    run_id: str,
    user_id: str,
    pet_id: str | None = None,
    route: str | None = None,
    session_id: str | None = None,
    channel: str | None = None,
    intent: str | None = None,
    model: str | None = None,
    prompt_version: str | None = None,
) -> Span | None:
    """开启一次 run 的根 span `agent.run`（不设为 current；配合 activate_span 使用）。

    None 属性一律省略：`pet_id` 没传时 span 上就没有 `pet_id` 这个 key。
    创建失败只告警并返回 None，不影响 run 本身。
    """
    attributes = _clean_attrs(
        {
            "run_id": run_id,
            "user_id": user_id,
            "pet_id": pet_id,
            "route": route,
            "session_id": session_id,
            "channel": channel,
            "intent": intent,
            "model": model,
            "prompt_version": prompt_version,
        }
    )
    try:
        return get_tracer().start_span(RUN_SPAN, attributes=attributes)
    except Exception:
        tracing_log.warning("failed to start run span", exc_info=True)
        return None


def finish_run_span(
    span: Span | None,
    *,
    outcome: str,
    error_code: str | None = None,
    latency_ms: int | None = None,
    steps: int | None = None,
    citations: int | None = None,
    prompt_tokens: int | None = None,
    completion_tokens: int | None = None,
) -> None:
    """写 outcome / status 并结束根 span（整个 run 只在这里 end 一次）。

    outcome: "succeeded" → status OK；"failed" → status ERROR + error_code；
    "cancelled" → status 保持 UNSET，仅用 outcome 属性区分。
    """
    if span is None:
        return
    try:
        span.set_attribute("outcome", outcome)
        for key, value in _clean_attrs(
            {
                "error_code": error_code,
                "latency_ms": latency_ms,
                "steps": steps,
                "citations": citations,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
            }
        ).items():
            span.set_attribute(key, value)
        if outcome == "succeeded":
            span.set_status(Status(StatusCode.OK))
        elif outcome == "failed":
            span.set_status(Status(StatusCode.ERROR, error_code or "run_failed"))
    except Exception:
        tracing_log.warning("failed to annotate run span", exc_info=True)
    finally:
        try:
            span.end()
        except Exception:
            tracing_log.warning("failed to end run span", exc_info=True)


# ---------------------------------------------------------------------- 子 span
def note_llm_attempt() -> None:
    """模型实现每发起一次上游 HTTP 尝试调用一次（重试时计数 > 1）。"""
    with contextlib.suppress(Exception):  # 统计失败绝不能影响模型调用
        _llm_attempts.set(_llm_attempts.get() + 1)


@contextmanager
def llm_call_span(
    *, model: str, phase: str, route: str | None = None
) -> Iterator[Span]:
    """LLM 调用子 span `agent.llm.call`：只记元数据，不记 prompt / 回复正文。

    phase："complete"（图内工具决策）或 "stream"（最终流式回答）；每次调用一个 span，
    不是每个增量 chunk 一个。`attempt` 由 `note_llm_attempt()` 的计数写入（至少 1）。
    """
    attributes = _clean_attrs({"model": model, "phase": phase, "route": route})
    token = _llm_attempts.set(0)
    try:
        with get_tracer().start_as_current_span(
            LLM_SPAN, kind=SpanKind.CLIENT, attributes=attributes
        ) as span:
            try:
                yield span
            finally:
                with contextlib.suppress(Exception):
                    span.set_attribute("attempt", max(1, _llm_attempts.get()))
    finally:
        _llm_attempts.reset(token)


@contextmanager
def tool_call_span(
    *, tool: str, run_id: str | None = None, channel: str | None = None
) -> Iterator[Span]:
    """工具调用子 span `agent.tool.call`：参数原文不入 span，结果只记摘要/错误码。"""
    attributes = _clean_attrs({"tool": tool, "run_id": run_id, "channel": channel})
    with get_tracer().start_as_current_span(TOOL_SPAN, attributes=attributes) as span:
        yield span


def mark_tool_span(
    span: Span,
    *,
    ok: bool,
    error_code: str | None = None,
    args_digest: str | None = None,
    latency_ms: int | None = None,
) -> None:
    """工具执行结束后写结果元数据（`ok` / `error_code` / `args_digest` / `latency_ms`）。

    失败（含被策略拒绝、参数不合法、预算用尽）时把 span status 置 ERROR，description 只放错误码。
    """
    try:
        span.set_attribute("ok", ok)
        for key, value in _clean_attrs(
            {"error_code": error_code, "args_digest": args_digest, "latency_ms": latency_ms}
        ).items():
            span.set_attribute(key, value)
        if not ok:
            span.set_status(Status(StatusCode.ERROR, error_code or "tool_failed"))
    except Exception:
        tracing_log.warning("failed to annotate tool span", exc_info=True)
