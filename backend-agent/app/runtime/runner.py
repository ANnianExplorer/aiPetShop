"""运行时编排：一次对话 = 建会话 → 召回记忆 → 存档 → 跑图 → 流式输出 → 落库 → 收尾。

这里只做「编排」，具体能力在 graph / gateway / storage / memory 里，便于替换。
四个硬约束：
1. 无论成功、失败还是客户端断开，`agent_run` 必须有终态（不留下永远 running 的脏数据）；
2. 事件先写事件存储再下推，客户端断线可用 `Last-Event-ID` 回放（内存或 Redis，见 ADR-0003）；
3. 用量按「图内 LLM 调用 + 最终流式生成」相加，不漏算；
4. 记忆是增强项不是依赖：召回/写入失败只记日志，绝不让对话失败。
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from ..config import Settings
from ..core import tracing
from ..core.errors import AgentError, ModelNotConfigured, RunTimeout
from ..core.logging import log_event, run_id_var, user_id_var
from ..core.metrics import RUNS, TOKENS, metrics
from ..domain.events import Event, EventType
from ..domain.models import Message, Role, Run, RunStatus, StepKind, Usage, dedupe_citations
from ..domain.router import classify
from ..feature_flags.consumption import (
    FLAG_MEMORY_EPISODES,
    FLAG_MEMORY_FACTS,
    FLAG_MEMORY_PROFILE,
    SERVER_FLAGS,
)
from ..feature_flags.service import FeatureFlagService
from ..graph.prompt_rollout import choose_prompt
from ..llm.base import ChatModel
from ..memory import MemoryService
from ..profile import ProfileService
from ..prompt_canary.service import PromptCanaryService
from ..storage.base import AgentRepository
from ..tasks.base import TaskQueue, TaskQueueFull
from ..tools import ToolGateway
from .eventlog import EventStore
from .follow import follow_events
from .supervisor import RunSupervisor
from .terminal import TERMINAL_EVENT_TYPES, terminal_event_from_db

FALLBACK_ANSWER = "（这次没有生成内容，换个说法再问我一次？）"
run_log = logging.getLogger("agent.run")
memory_log = logging.getLogger("agent.memory")
profile_log = logging.getLogger("agent.profile")


@dataclass(frozen=True)
class ChatCommand:
    message: str
    session_id: str | None = None
    pet_id: str | None = None
    channel: str = "app"
    # 客户端为每条消息生成的幂等键：重试同一个键时回放已有 run，不重复调用模型
    client_message_id: str | None = None


@dataclass(frozen=True)
class Caller:
    """可信调用方：user_id 由服务端从 token 解析，永远不来自请求体。"""

    user_id: str
    token: str


@dataclass
class _StreamContext:
    """`_drive` 与 `stream` 之间的交接牌：这次到底有没有可托管的新 run。

    - `run_id`：新 run 建出来后填上，表示"后续事件可以去事件日志里等"；
    - `replay_only`：幂等命中了已有 run，事件是现成的回放，不该再被后台接管
      （否则会重新驱动一次执行，等于把 I16 撕开）。
    """

    run_id: str | None = None
    replay_only: bool = False
    # 根 span `agent.run`：`_drive` 里建出来，交给 `_drain` 在后台任务里激活
    span: Any = None


class AgentRunner:
    def __init__(
        self,
        *,
        settings: Settings,
        repo: AgentRepository,
        gateway: ToolGateway,
        model: ChatModel | None,
        graph: Any,
        eventlog: EventStore,
        memory: MemoryService | None = None,
        tasks: TaskQueue | None = None,
        profiles: ProfileService | None = None,
        supervisor: RunSupervisor | None = None,
        prompt_canary: PromptCanaryService | None = None,
        feature_flags: FeatureFlagService | None = None,
    ) -> None:
        self._settings = settings
        self._repo = repo
        self._gateway = gateway
        self._model = model
        self._graph = graph
        self._eventlog = eventlog
        self._memory = memory
        self._tasks = tasks
        self._profiles = profiles
        self._supervisor = supervisor or RunSupervisor()
        self._prompt_canary = prompt_canary
        self._feature_flags = feature_flags

    def reconfigure(self, *, model: ChatModel | None, graph: Any) -> None:
        """管理端切换模型后热替换。

        已经在跑的 run 持有旧 graph/model 的引用，继续跑完；新 run 从下一次
        `_drive` 开始读新字段。旧 model 由调用方延迟关闭，避免打断在途流。
        """
        self._model = model
        self._graph = graph

    async def stream(self, cmd: ChatCommand, caller: Caller) -> AsyncIterator[Event]:
        """对外的唯一入口：先同步拿到首事件，再把执行交给后台任务。

        首事件（route / error / 幂等回放的第一条）必须留在请求路径里：客户端要它才知道
        run_id，重连才有游标可谈。从第二条事件起一律走事件日志——请求路径只是"读者"，
        它断开不会影响写者（后台任务）。
        """
        ctx = _StreamContext()
        drive = self._drive(cmd, caller, ctx)
        try:
            first = await anext(drive)
        except StopAsyncIteration:
            return

        if ctx.replay_only or ctx.run_id is None:
            # 没有可托管的 run：要么是幂等回放（事件已经现成），要么压根没建出 run
            # （模型未配置）。这两种情况都没有"续传"可言，原样转发即可。
            yield first
            async for event in drive:
                yield event
            return

        run_id = ctx.run_id
        # 先托管、再交付首事件：客户端可能收到 route 就断（切后台），
        # 若先 yield 再 spawn，那一瞬间的断开仍会把 run 冲掉——窗口小，但不是零。
        self._supervisor.spawn(
            self._drain(drive, run_id, span=ctx.span), name=f"run:{run_id}"
        )
        yield first
        async for event in follow_events(
            self._eventlog,
            self._repo,
            run_id,
            first.seq,
            poll_s=self._settings.run_follow_poll_s,
            idle_timeout_s=self._settings.run_follow_timeout_s,
        ):
            yield event

    async def _drain(
        self, drive: AsyncIterator[Event], run_id: str, *, span: Any = None
    ) -> None:
        """后台把运行跑完：事件由 `_record` 直接写进日志，这里只负责推进执行。

        绝不能在客户端断开时被取消——"运行的生命周期属于 run，不属于这条连接"。
        只有进程退出（supervisor.aclose）才会取消它，届时 `_drive` 的 finally 会把
        run 收成 cancelled，不留 `running` 僵尸。
        """
        try:
            # 根 span 必须在真正执行 run 的后台任务里设为 current：LLM / 工具子 span
            # 与 run started/finished 日志的 trace 上下文都从这里继承。
            with tracing.activate_span(span):
                async for _event in drive:
                    pass
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # `_drive` 已把 AgentError 转成 error 事件，这里只兜底
            log_event(
                run_log,
                logging.ERROR,
                "run drain crashed",
                run_id=run_id,
                error=f"{type(exc).__name__}: {exc}",
            )
        finally:
            with contextlib.suppress(Exception):
                await drive.aclose()

    async def _drive(
        self, cmd: ChatCommand, caller: Caller, ctx: _StreamContext
    ) -> AsyncIterator[Event]:
        if self._model is None or self._graph is None:
            yield await self._record(
                None,
                Event(EventType.ERROR, ModelNotConfigured("模型未配置：请设置 PET_AGENT_LLM_API_KEY").to_payload()),
            )
            return

        # 固定本次运行使用的模型/图：配置热切换只影响之后的新 run，
        # 在途 run 不会出现「旧图跑一半、新模型收尾」的混搭。
        model = self._model
        graph = self._graph
        # 一次 run 只选一次版本：工具循环与最终生成都消费同一份 system 提示词。
        # S1.46：管理端热改走 service（带 TTL 缓存）；未注入时保持直接读 env 的旧语义。
        if self._prompt_canary is not None:
            canary = await self._prompt_canary.current()
            canary_version = canary.canary_version
            canary_percent = canary.percent
        else:
            canary_version = self._settings.prompt_canary_version
            canary_percent = self._settings.prompt_canary_percent
        prompt = choose_prompt(
            caller.user_id,
            canary_version=canary_version,
            canary_percent=canary_percent,
        )

        started = time.perf_counter()
        user_id_var.set(caller.user_id)
        # S1.58：本轮的记忆开关只在这里求值一次；在途 run 用启动时的快照，
        # 管理端热改只影响之后的新 run。求值异常 / 未注入一律回落到消费点默认值。
        flags = await self._server_flags(caller.user_id, cmd.channel)
        memory_facts_on = flags[FLAG_MEMORY_FACTS]
        memory_episodes_on = flags[FLAG_MEMORY_EPISODES]
        memory_profile_on = flags[FLAG_MEMORY_PROFILE]
        decision = classify(cmd.message)
        run_id: str | None = None
        terminal = False
        # S1.67 B5：一次 run 一条根 span `agent.run`；成功 / 失败 / 取消都在 finally 收尾。
        run_span: Any = None
        outcome = "cancelled"
        error_code: str | None = None
        latency_ms: int | None = None
        span_stats: dict[str, int] = {}
        # S1.74：本次新建的会话若最终没有落任何消息（幂等败者或途中失败），
        # 在收尾时按「仅本人 + message_count==0」原子回收，避免留下空壳。
        cleanup_session_id: str | None = None

        try:
            # S1.69/S1.74：幂等重试先查幂等键（不论是否带 session_id）。命中就直接回放旧 run，
            # 不再先建会话——旧实现每次重试都会多建一个 0 消息空会话。
            # 原子落库 start_run_with_message 再兜住「并发 Precheck 都为空」的窗口：
            # 败者不写消息、不增计数，回收本次新建的空会话后回放胜者 run。
            existing: Run | None = None
            if cmd.client_message_id:
                existing = await self._repo.find_run_by_idempotency(
                    caller.user_id, cmd.client_message_id
                )
            if existing is not None:
                log_event(
                    run_log,
                    logging.INFO,
                    "run replayed",
                    session_id=existing.session_id,
                    run_id=existing.id,
                    idempotency_key=cmd.client_message_id,
                )
                ctx.replay_only = True
                async for event in self._replay(existing.session_id, existing):
                    yield event
                return

            session, acquired_new = await self._repo.acquire_session(
                cmd.session_id, caller.user_id, cmd.pet_id, cmd.channel, cmd.message[:24]
            )
            if acquired_new:
                cleanup_session_id = session.id
            # 建会话后再查一次：覆盖「第一次 precheck 之后、建会话之前」对手已落库的窗口。
            # 按 user 维度查而不是 session：首次请求可能失败在会话建出来之前。
            if cmd.client_message_id:
                existing = await self._repo.find_run_by_idempotency(
                    caller.user_id, cmd.client_message_id
                )
                if existing is not None:
                    if acquired_new:
                        await self._repo.discard_session_if_empty(session.id, caller.user_id)
                        cleanup_session_id = None
                    log_event(
                        run_log,
                        logging.INFO,
                        "run replayed",
                        session_id=existing.session_id,
                        run_id=existing.id,
                        idempotency_key=cmd.client_message_id,
                    )
                    ctx.replay_only = True
                    async for event in self._replay(existing.session_id, existing):
                        yield event
                    return

            history = await self._repo.history(session.id, self._settings.history_limit)
            memory_lines = (
                await self._recall(caller.user_id, cmd.pet_id) if memory_facts_on else []
            )
            episode_lines = (
                await self._episode_recall(caller.user_id, cmd.pet_id, cmd.message)
                if memory_episodes_on
                else []
            )
            user_message = Message(
                id="", session_id=session.id, role=Role.USER, content=cmd.message
            )
            run = Run(
                id="",
                session_id=session.id,
                user_id=caller.user_id,
                user_message_id="",
                route=decision.route,
                intent=decision.intent,
                model=model.name,
                idempotency_key=cmd.client_message_id,
            )
            started_run = await self._repo.start_run_with_message(user_message, run)
            if not started_run.created:
                # 并发撞唯一键：用户消息与计数已随事务回滚，回收本次新建的空会话后回放胜者。
                if acquired_new:
                    await self._repo.discard_session_if_empty(session.id, caller.user_id)
                    cleanup_session_id = None
                log_event(
                    run_log,
                    logging.INFO,
                    "run replayed",
                    session_id=started_run.run.session_id,
                    run_id=started_run.run.id,
                    idempotency_key=cmd.client_message_id,
                    reason="unique_key_race",
                )
                ctx.replay_only = True
                # 竞态败者回放胜者 run 的 session：败者刚建的会话里没有它的消息。
                async for event in self._replay(started_run.run.session_id, started_run.run):
                    yield event
                return
            run = started_run.run
            user_message = started_run.user_message or user_message
            cleanup_session_id = None
            run_id = run.id
            ctx.run_id = run_id
            self._gateway.reset_run(run_id)
            run_id_var.set(run_id)
            run_span = tracing.start_run_span(
                run_id=run_id,
                user_id=caller.user_id,
                pet_id=cmd.pet_id,
                route=decision.route.value,
                session_id=session.id,
                channel=cmd.channel,
                intent=decision.intent.value,
                model=model.name,
                prompt_version=prompt.version,
            )
            ctx.span = run_span
            with tracing.activate_span(run_span):
                log_event(
                    run_log,
                    logging.INFO,
                    "run started",
                    user_id=caller.user_id,
                    session_id=session.id,
                    route=decision.route.value,
                    intent=decision.intent.value,
                    channel=cmd.channel,
                    msg_chars=len(cmd.message),
                    memory_facts=len(memory_lines),
                    memory_episodes=len(episode_lines),
                    prompt_version=prompt.version,
                    prompt_canary=prompt.canary,
                    prompt_bucket=prompt.bucket,
                    flags=flags,
                )

            yield await self._record(
                run_id,
                Event(
                    EventType.ROUTE,
                    {
                        "session_id": session.id,
                        "run_id": run_id,
                        "route": decision.route.value,
                        "intent": decision.intent.value,
                        "reason": decision.reason,
                    },
                ),
            )

            profile_lines = (
                await self._profile_context(caller.user_id, cmd.pet_id)
                if memory_profile_on
                else []
            )
            state: dict[str, Any] = {
                "question": cmd.message,
                "channel": cmd.channel,
                "user_id": caller.user_id,
                "token": caller.token,
                "pet_id": cmd.pet_id,
                "run_id": run_id,
                "history": history,
                "memory_lines": memory_lines,
                "episode_lines": episode_lines,
                "profile_lines": profile_lines,
                "system_prompt": prompt.text,
                "prompt_version": prompt.version,
                "citations": [],
                "hops": 0,
            }

            try:
                result = await asyncio.wait_for(
                    graph.ainvoke(
                        state, config={"configurable": {"thread_id": run_id}}
                    ),
                    timeout=self._settings.run_deadline_s,
                )
            except TimeoutError as exc:
                raise RunTimeout(f"运行超过 {self._settings.run_deadline_s:.0f} 秒未完成") from exc

            steps = list(result.get("steps") or [])
            await self._repo.add_steps(run_id, steps)
            for step in steps:
                if getattr(step, "kind", None) == StepKind.TOOL:
                    yield await self._record(
                        run_id,
                        Event(
                            EventType.TOOL,
                            {
                                "name": step.name,
                                "status": step.status.value,
                                "latency_ms": step.latency_ms,
                            },
                        ),
                    )

            # 正常终止时由节点给出 answer_messages；达到 hop 上限时退回图内上下文
            # （此时最后一条是工具结果，模型据此收口，而不是把用户问题再复述一遍）。
            answer_messages = (
                result.get("answer_messages")
                or result.get("messages")
                or [
                    {"role": "system", "content": prompt.text},
                    {"role": "user", "content": cmd.message},
                ]
            )

            parts: list[str] = []
            stream_usage = Usage()
            # 最终流式生成同样是一个 LLM 调用子 span（整段流只开一个，不是每个 delta 一个）。
            with tracing.llm_call_span(
                model=model.name, phase="stream", route=decision.route.value
            ) as llm_span:
                async for chunk in model.stream(answer_messages):
                    if chunk.text:
                        parts.append(chunk.text)
                        yield await self._record(run_id, Event(EventType.DELTA, {"text": chunk.text}))
                    if chunk.usage is not None:
                        stream_usage = chunk.usage
                llm_span.set_attribute("answer_chars", sum(len(part) for part in parts))
                llm_span.set_attribute("prompt_tokens", stream_usage.prompt_tokens)
                llm_span.set_attribute("completion_tokens", stream_usage.completion_tokens)

            answer = "".join(parts).strip() or FALLBACK_ANSWER
            citations = dedupe_citations(list(result.get("citations") or []))
            usage = (
                Usage(
                    int(result.get("prompt_tokens") or 0),
                    int(result.get("completion_tokens") or 0),
                )
                + stream_usage
            )

            assistant = await self._repo.add_message(
                Message(
                    id="",
                    session_id=session.id,
                    role=Role.ASSISTANT,
                    content=answer,
                    run_id=run_id,
                    citations=citations,
                    meta={
                        "route": decision.route.value,
                        "intent": decision.intent.value,
                        "reason": decision.reason,
                        "model": model.name,
                        "prompt_version": prompt.version,
                        "prompt_canary": prompt.canary,
                        "memory_facts": len(memory_lines),
                        "memory_episodes": len(episode_lines),
                    },
                )
            )
            latency_ms = int((time.perf_counter() - started) * 1000)
            await self._repo.finish_run(run_id, RunStatus.SUCCEEDED, usage, latency_ms)
            terminal = True
            metrics.inc(RUNS, {"route": decision.route.value, "status": RunStatus.SUCCEEDED.value})
            metrics.inc(TOKENS, {"direction": "prompt"}, usage.prompt_tokens)
            metrics.inc(TOKENS, {"direction": "completion"}, usage.completion_tokens)
            log_event(
                run_log,
                logging.INFO,
                "run finished",
                session_id=session.id,
                route=decision.route.value,
                prompt_version=prompt.version,
                prompt_canary=prompt.canary,
                steps=len(steps),
                citations=len(citations),
                prompt_tokens=usage.prompt_tokens,
                completion_tokens=usage.completion_tokens,
                answer_chars=len(answer),
                latency_ms=latency_ms,
            )
            outcome = "succeeded"
            span_stats = {
                "steps": len(steps),
                "citations": len(citations),
                "prompt_tokens": usage.prompt_tokens,
                "completion_tokens": usage.completion_tokens,
            }

            await self._observe(
                caller.user_id,
                cmd.pet_id,
                cmd.message,
                session_id=session.id,
                message_id=user_message.id,
                run_id=run_id,
                facts=memory_facts_on,
                episodes=memory_episodes_on,
            )

            yield await self._record(
                run_id,
                Event(
                    EventType.DONE,
                    {
                        "run_id": run_id,
                        "session_id": session.id,
                        "message_id": assistant.id,
                        "route": decision.route.value,
                        "intent": decision.intent.value,
                        "answer": answer,
                        "citations": [c.to_dict() for c in citations],
                        "steps": [s.to_dict() for s in steps],
                        "usage": {
                            "prompt_tokens": usage.prompt_tokens,
                            "completion_tokens": usage.completion_tokens,
                        },
                        "prompt_version": prompt.version,
                        "prompt_canary": prompt.canary,
                        "latency_ms": latency_ms,
                    },
                ),
            )

        except AgentError as exc:
            terminal = True
            outcome = "failed"
            error_code = exc.code
            await self._finish_failed(run_id, exc, started)
            yield await self._record(run_id, Event(EventType.ERROR, exc.to_payload()))
        except Exception as exc:  # 兜底：任何未预期异常都要落一条可排查的错误
            terminal = True
            outcome = "failed"
            error_code = "internal_error"
            # 原始异常文案只留库内排查（error_code=internal_error）；对客户端仍只回通用文案。
            await self._finish_failed(
                run_id,
                AgentError(f"{type(exc).__name__}: {exc}", code="internal_error"),
                started,
            )
            yield await self._record(
                run_id,
                Event(EventType.ERROR, {"code": "internal_error", "message": "服务内部错误", "retryable": False}),
            )
        finally:
            if cleanup_session_id is not None:
                with contextlib.suppress(Exception):
                    await self._repo.discard_session_if_empty(
                        cleanup_session_id, caller.user_id
                    )
            if run_id is not None and not terminal:
                # 客户端断开 / 任务被取消：run 不能永远停在 running。
                # S1.70：写 error_code=internal_error，事件过期后回放为可重试的 error 而非 done。
                with contextlib.suppress(Exception):
                    await self._repo.finish_run(
                        run_id,
                        RunStatus.CANCELLED,
                        Usage(),
                        int((time.perf_counter() - started) * 1000),
                        "客户端断开或任务被取消",
                        error_code="internal_error",
                    )
            # 成功 / AgentError / 未预期异常 / 取消（含任务被 cancel）都从这里结束根 span。
            tracing.finish_run_span(
                run_span,
                outcome=outcome,
                error_code=error_code,
                latency_ms=latency_ms
                if latency_ms is not None
                else int((time.perf_counter() - started) * 1000),
                **span_stats,
            )

    # ------------------------------------------------------------------ 回放
    async def _replay(self, session_id: str, run: Run) -> AsyncIterator[Event]:
        """回放一次已完成的运行，而不是重新执行（S1.70 起以库内终态为准）。

        优先用事件日志里的原始事件（保真，客户端拿到的和第一次一模一样）。
        日志缺失终止事件时（TTL / 进程重启 / 写完状态还没来得及写事件），
        必须按库内终态补齐：failed / cancelled 补 `error`，只有 succeeded 才能补 `done`——
        绝不能再让失败 run 回成 `answer=""` 的成功终态。
        库仍是 running 的幂等重试不重复执行：回放已有事件后挂到 follow 直到终态。
        """
        events = await self._eventlog.events(run.id, 0)
        last_seq = 0
        terminal_seen = False
        for event in events:
            last_seq = max(last_seq, event.seq)
            if event.type is EventType.DONE:
                event = Event(EventType.DONE, {**event.data, "replayed": True}, event.seq)
            if event.type in TERMINAL_EVENT_TYPES:
                terminal_seen = True
            yield event
        if terminal_seen:
            return

        current = await self._repo.get_run(run.id)
        if current is None:
            return
        if current.status is RunStatus.RUNNING:
            # 首个请求还没跑完：贴上去等它的终止事件，不重复执行、不提前收口。
            async for event in follow_events(
                self._eventlog, self._repo, run.id, after=last_seq
            ):
                if event.type is EventType.DONE:
                    event = Event(EventType.DONE, {**event.data, "replayed": True}, event.seq)
                yield event
            return

        if not events:
            # 事件日志为空（TTL / 进程重启）：重建最小事件流 route + 终止事件。
            last_seq = 1
            yield Event(
                EventType.ROUTE,
                {
                    "session_id": session_id,
                    "run_id": run.id,
                    "route": current.route.value,
                    "intent": current.intent.value,
                    "reason": "replay:from_db",
                },
                1,
            )

        # 合成终止事件不写事件日志：回放只读，不产生新事实。
        terminal = await terminal_event_from_db(
            self._repo, session_id, current, last_seq + 1
        )
        if terminal is not None:
            yield terminal

    # ------------------------------------------------------------------ 记忆
    async def _server_flags(self, user_id: str, channel: str) -> dict[str, bool]:
        """服务端消费的开关快照（S1.58）：每个 run 只求值一次，失败绝不阻断对话。"""
        flags: dict[str, bool] = {}
        for spec in SERVER_FLAGS:
            if self._feature_flags is None:
                flags[spec.key] = spec.default
                continue
            try:
                decision = await self._feature_flags.decide(
                    spec.key,
                    user_id=user_id,
                    channel=channel,
                    default=spec.default,
                )
            except Exception as exc:  # 开关是增强项：求值异常走默认值
                log_event(
                    run_log,
                    logging.WARNING,
                    "feature flag decision failed",
                    flag_key=spec.key,
                    error=type(exc).__name__,
                )
                flags[spec.key] = spec.default
                continue
            flags[spec.key] = decision.enabled
        return flags

    async def _recall(self, user_id: str, pet_id: str | None) -> list[str]:
        if self._memory is None:
            return []
        try:
            return await self._memory.recall_lines(user_id, pet_id)
        except Exception as exc:  # 记忆不可用不影响对话
            log_event(memory_log, logging.WARNING, "memory recall failed", error=type(exc).__name__)
            return []

    async def _episode_recall(
        self, user_id: str, pet_id: str | None, question: str
    ) -> list[str]:
        if self._memory is None:
            return []
        try:
            return await self._memory.episode_lines(user_id, pet_id, question)
        except Exception as exc:  # 情景召回不可用不影响对话
            log_event(
                memory_log,
                logging.WARNING,
                "episode recall failed",
                error=type(exc).__name__,
            )
            return []

    async def _observe(
        self,
        user_id: str,
        pet_id: str | None,
        text: str,
        *,
        session_id: str | None = None,
        message_id: str | None = None,
        run_id: str | None = None,
        facts: bool = True,
        episodes: bool = True,
    ) -> None:
        """记忆写入走旁路队列：不占响应时间；队列不可用时退回同步，绝不丢。"""
        if self._memory is None or (not facts and not episodes):
            return
        if self._tasks is not None:
            try:
                await self._tasks.publish(
                    "agent.memory.observe",
                    key=f"{user_id}:{run_id or ''}",
                    payload={
                        "user_id": user_id,
                        "pet_id": pet_id,
                        "text": text,
                        "session_id": session_id,
                        "message_id": message_id,
                        "run_id": run_id,
                        "facts": facts,
                        "episodes": episodes,
                    },
                )
                return
            except TaskQueueFull:
                log_event(memory_log, logging.WARNING, "task queue full, memory inline")
        with contextlib.suppress(Exception):
            if facts:
                await self._memory.observe(user_id, pet_id, text)
        if episodes:
            with contextlib.suppress(Exception):
                await self._memory.record_episodes(
                    user_id,
                    pet_id,
                    text,
                    session_id=session_id,
                    message_id=message_id,
                    run_id=run_id,
                )

    async def _profile_context(self, user_id: str, pet_id: str | None) -> list[str]:
        """画像只贡献「风险 / 待办」两行；没有画像或读失败都不影响对话。"""
        if self._profiles is None:
            return []
        with contextlib.suppress(Exception):
            return await self._profiles.context_lines(user_id, pet_id)
        return []

    # ------------------------------------------------------------------ 内部
    async def _finish_failed(self, run_id: str | None, err: AgentError, started: float) -> None:
        if run_id is None:
            return
        latency_ms = int((time.perf_counter() - started) * 1000)
        with contextlib.suppress(Exception):
            await self._repo.finish_run(
                run_id,
                RunStatus.FAILED,
                Usage(),
                latency_ms,
                err.message[:500],
                error_code=err.code,
            )
        metrics.inc(RUNS, {"route": "unknown", "status": RunStatus.FAILED.value})
        log_event(
            run_log,
            logging.WARNING,
            "run failed",
            code=err.code,
            retryable=err.retryable,
            latency_ms=latency_ms,
        )

    async def _record(self, run_id: str | None, event: Event) -> Event:
        if run_id is None:
            return event
        return await self._eventlog.append(run_id, event)
