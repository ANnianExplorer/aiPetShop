"""HTTP 路由：只做协议转换（取值 → 校验 → 调运行时 → 编码 SSE），不放业务逻辑。"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, File, Query, Request, UploadFile
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse

from ..config import Settings
from ..core.errors import (
    AgentError,
    BackendError,
    Forbidden,
    InvalidRequest,
    NotFound,
    RateLimited,
    Unauthorized,
)
from ..core.logging import log_event
from ..core.metrics import DLQ_DEPTH, QUEUE_DEPTH, metrics
from ..core.pricing import estimate_cost_usd
from ..core.ratelimit import RateLimiter
from ..feature_flags import FeatureFlagService
from ..memory import label_of, label_of_kind
from ..model_config import ModelConfigService
from ..prompt_canary import PromptCanaryService
from ..rag.models import DocumentStatus
from ..runtime import AgentRunner, Caller, ChatCommand
from ..runtime.eventlog import EventStore
from ..runtime.follow import follow_events
from ..storage.base import AgentRepository, canonical_fact_key, canonical_primary_id
from ..tasks import TOPIC_DOC_INGEST, TOPICS
from ..tasks.base import TaskQueueFull
from .params import AdminFilterUserIdQuery, AdminUserIdQuery, PetIdForm, PetIdQuery, echo_pet_id
from .schemas import (
    AdminDayUsage,
    AdminGraphOut,
    AdminMessageOut,
    AdminModelUsage,
    AdminRunOut,
    AdminSessionDetail,
    AdminSessionItem,
    AdminSessionList,
    AdminStepOut,
    AdminTasksOut,
    AdminTaskTopicOut,
    AdminUsageOut,
    CapabilitiesOut,
    ChatRequest,
    DocumentListOut,
    DocumentOut,
    FeatureFlagDeleteOut,
    FeatureFlagIn,
    FeatureFlagListOut,
    FeatureFlagOut,
    FeatureFlagsOut,
    GraphEdgeOut,
    GraphNodeOut,
    HealthOut,
    MemoryEpisodeOut,
    MemoryEpisodesOut,
    MemoryExportOut,
    MemoryFactOut,
    MemoryFactsOut,
    MemoryOut,
    MemoryScopedFactOut,
    MessageOut,
    MessagesOut,
    ModelConfigIn,
    ModelConfigOut,
    ModelConfigTestOut,
    ProfileListOut,
    ProfileOut,
    PromptCanaryIn,
    PromptCanaryOut,
    ReplayDeadLetterOut,
    ReplayDeadLetterRequest,
    SessionItemOut,
    SessionListOut,
    UsageOut,
)

router = APIRouter()
ready_log = logging.getLogger("agent.readiness")
memory_log = logging.getLogger("agent.memory")
profile_log = logging.getLogger("agent.profile")

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}

MAX_EVENT_SEQ = 9223372036854775807  # MySQL BIGINT 上限；事件序号只会更小


def _parse_last_event_id(raw: str | None) -> int:
    """把 `Last-Event-ID` 解析成事件游标；非法值一律按 0（等价于未带 header）。

    只接受 1–19 位 ASCII 十进制数字且不超过 BIGINT 上限：
    - `²` / `¹` / `٣` 的 `.isdigit()` 为 True 但不是 ASCII 十进制，`int()` 会抛
      ValueError 或把阿拉伯-印度数字误读成别的数（S1.75 审计）；
    - 空串、空白、负数/带符号、字母、小数、超长（>19 位）与越界数字均按未带 header；
    - 先判长度再 `int()`，避免超长数字串触发 Python 的 int 字符串位数上限。
    """
    if not raw or len(raw) > 19 or not raw.isascii() or not raw.isdigit():
        return 0
    value = int(raw)
    return value if value <= MAX_EVENT_SEQ else 0


def _token(request: Request) -> str:
    token = request.headers.get("satoken") or ""
    if token:
        return token
    auth = request.headers.get("authorization") or ""
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return ""


async def _identity(request: Request):
    resolver = request.app.state.identity
    try:
        return await resolver.resolve(
            _token(request),
            header_user_id=request.headers.get("x-user-id"),
            header_role=request.headers.get("x-user-role"),
        )
    except Unauthorized:
        raise
    except AgentError:
        # 身份服务的下游故障保持原语义：BackendError 502 retryable / CircuitOpen 503，
        # 不能再吞成不可重试的 400 invalid_request（S1.72 审计 P1）。
        raise
    except Exception as exc:  # 兜底：未知异常同样按身份服务不可用处理，不伪装成未登录
        raise BackendError("身份服务暂时不可用") from exc


async def _admin_identity(request: Request):
    """管理员判定只认后端返回的 role；请求头伪造 role 在 backend 模式下无效。"""
    identity = await _identity(request)
    if not identity.is_admin:
        raise Forbidden("需要管理员权限")
    return identity


def _repo(request: Request) -> AgentRepository:
    return request.app.state.repo


def _runtime_model_ready(request: Request) -> bool:
    """运行时模型是否可用：DB 配置算数，env 模型要求环境里确实有 key。"""
    if getattr(request.app.state, "model_name", None) is None:
        return False
    if getattr(request.app.state, "model_source", "none") == "db":
        return True
    settings: Settings = request.app.state.settings
    return settings.model_configured


@router.get("/healthz", response_model=HealthOut)
async def healthz(request: Request) -> HealthOut:
    settings: Settings = request.app.state.settings
    gateway = request.app.state.gateway
    model_name = getattr(request.app.state, "model_name", None)
    return HealthOut(
        status="ok",
        repo=settings.repo_backend,
        model=model_name,
        model_configured=_runtime_model_ready(request),
        model_source=getattr(request.app.state, "model_source", "none"),
        tools=list(gateway.names_for("app")),
        graph_ready=request.app.state.graph is not None,
        auth_mode=settings.auth_mode,
    )


@router.get("/readyz")
async def readyz(request: Request) -> JSONResponse:
    """就绪探针：区分「进程活着」（/healthz）与「能接流量」（本接口）。

    存储不可用或模型未配置都返回 503，让编排系统不要把流量打进来。
    """
    checks: dict[str, str] = {}
    ready = True

    try:
        await _repo(request).ping()
        checks["repo"] = "ok"
    except Exception as exc:  # 依赖失败不能伪装成 200，也不能把堆栈返回给调用方
        checks["repo"] = type(exc).__name__
        ready = False

    if _runtime_model_ready(request):
        checks["model"] = "ok"
    else:
        checks["model"] = "not_configured"
        ready = False

    # 熔断打开时说明下游已经在连续失败：此时接流量只会把请求排进超时队列
    for name in ("llm_breaker", "backend_breaker"):
        breaker = getattr(request.app.state, name, None)
        if breaker is None:
            continue
        snap = await breaker.snapshot()
        if snap.state == "unknown":
            # 共享状态读不到时 fail-open：如实暴露 unknown，但不把整个副本摘流量
            checks[f"circuit:{snap.name}"] = "unknown"
            continue
        checks[f"circuit:{snap.name}"] = "ok" if snap.healthy else "open"
        if not snap.healthy:
            ready = False

    payload = {"status": "ready" if ready else "degraded", "checks": checks}
    log_event(ready_log, logging.WARNING if not ready else logging.INFO, "readiness check", **checks)
    return JSONResponse(payload, status_code=200 if ready else 503)


@router.post("/agent/chat")
async def chat(payload: ChatRequest, request: Request) -> StreamingResponse:
    settings: Settings = request.app.state.settings
    if payload.channel not in settings.allowed_channels:
        raise Forbidden(f"通道 {payload.channel} 未开放")

    message = payload.message.strip()
    if not message:
        raise InvalidRequest("message 不能为空")

    identity = await _identity(request)
    limiter: RateLimiter = request.app.state.limiter
    quota_headers: dict[str, str] = {}
    if settings.rate_limit_enabled:
        decision = await limiter.hit(identity.user_id)
        if not decision.allowed:
            raise RateLimited(
                "请求太频繁，请稍后再试",
                retry_after_s=decision.retry_after_s,
                scope=decision.scope,
                limit=decision.limit,
            )
        quota_headers["X-RateLimit-Limit"] = str(decision.limit)
        quota_headers["X-RateLimit-Remaining"] = str(decision.remaining)

    runner: AgentRunner = request.app.state.runner
    command = ChatCommand(
        message=message,
        session_id=payload.session_id,
        pet_id=payload.pet_id,
        channel=payload.channel,
        client_message_id=payload.client_message_id,
    )

    async def events() -> AsyncIterator[str]:
        async for event in runner.stream(command, Caller(identity.user_id, identity.token)):
            yield event.to_sse()

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={**SSE_HEADERS, **quota_headers},
    )


@router.get("/agent/runs/{run_id}/events")
async def replay_run(
    run_id: str,
    request: Request,
    after: int | None = Query(default=None, ge=0),
    follow: bool = Query(default=False),
) -> StreamingResponse:
    """断线续传：`Last-Event-ID` 或 `?after=N` 之后的增量事件。

    `follow=1` 时不止读一次，而是**等到本轮结束**：run 还在跑就继续挂，
    直到读到 done/error、库里的 run 已终态、或跟随超时。默认 `follow=0`
    保持 S1.5 的快照语义，老客户端行为不变。
    """
    identity = await _identity(request)
    repo = _repo(request)

    # S1.76：运行 id 只认规范正 BIGINT；前导零 / 空白 / 正号 / 全角数字等一律按
    # 「运行不存在」处理，且不下传仓储（MySQL 仓储曾把 `+id`/`0id` 宽松归一后返回 200 空流，
    # 非数字则 int() 抛错 500）。
    canonical_run_id = canonical_primary_id(run_id)
    if canonical_run_id is None:
        raise NotFound("运行不存在")
    run = await repo.get_run(canonical_run_id)
    if run is None:
        raise NotFound("运行不存在")
    if await repo.get_session(run.session_id, identity.user_id) is None:
        raise NotFound("运行不存在")

    # 查询参数 `after` 存在时永远优先于 header；非规范 header 按未带处理（游标 0）。
    after_seq = after if after is not None else _parse_last_event_id(request.headers.get("last-event-id"))

    settings: Settings = request.app.state.settings
    log: EventStore = request.app.state.eventlog

    async def replay() -> AsyncIterator[str]:
        if follow:
            async for event in follow_events(
                log,
                repo,
                canonical_run_id,
                after_seq,
                poll_s=settings.run_follow_poll_s,
                idle_timeout_s=settings.run_follow_timeout_s,
            ):
                yield event.to_sse()
            return
        for event in await log.events(canonical_run_id, after_seq):
            yield event.to_sse()

    return StreamingResponse(replay(), media_type="text/event-stream", headers=SSE_HEADERS)


@router.get("/agent/usage/me", response_model=UsageOut)
async def usage_me(
    request: Request,
    days: int = Query(default=7, ge=1, le=90),
) -> UsageOut:
    """我这个账号最近 N 天的用量：给"这个月花了多少"和成本排查用。"""
    identity = await _identity(request)
    since = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    summary = await _repo(request).usage_summary(identity.user_id, since)
    return UsageOut(
        days=days,
        runs=summary.runs,
        prompt_tokens=summary.prompt_tokens,
        completion_tokens=summary.completion_tokens,
        total_tokens=summary.total_tokens,
        avg_latency_ms=summary.avg_latency_ms,
    )


@router.get("/agent/memory/me", response_model=MemoryOut)
async def memory_me(
    request: Request,
    pet_id: PetIdQuery = None,
    limit: int = Query(default=20, ge=1, le=50),
) -> MemoryOut:
    """我这个账号（可选某只宠物）的长期事实记忆：给"它记住了什么"和排障用。"""
    identity = await _identity(request)
    facts = await _repo(request).list_memory_facts(identity.user_id, pet_id, limit)
    return MemoryOut(
        pet_id=pet_id,
        facts=[
            MemoryFactOut(
                id=f.id,
                key=f.key,
                label=label_of(f.key),
                value=f.value,
                confidence=f.confidence,
                update_time=f.update_time,
            )
            for f in facts
        ],
    )


@router.get("/agent/memory/me/facts", response_model=MemoryFactsOut)
async def memory_facts_all(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
) -> MemoryFactsOut:
    """我这个账号全部范围（通用 + 所有宠物）的长期事实，一次请求拿全。

    仓储只按 `user_id` 查一次；这里按 `pet_id` 分组，每个范围最多保留 `limit` 条
    （排序沿用单范围接口：confidence DESC → update_time DESC → key ASC）。
    """
    identity = await _identity(request)
    facts = await _repo(request).list_all_memory_facts(identity.user_id)
    per_scope: dict[str, int] = {}
    items: list[MemoryScopedFactOut] = []
    for f in facts:
        pet_id = f.pet_id or None
        slot = pet_id or ""
        count = per_scope.get(slot, 0)
        if count >= limit:
            continue
        per_scope[slot] = count + 1
        items.append(
            MemoryScopedFactOut(
                id=f.id,
                key=f.key,
                label=label_of(f.key),
                value=f.value,
                confidence=f.confidence,
                update_time=f.update_time,
                pet_id=pet_id,
            )
        )
    return MemoryFactsOut(facts=items)


@router.delete("/agent/memory/me")
async def delete_memory(
    request: Request,
    key: str = Query(min_length=1, max_length=64),
    pet_id: PetIdQuery = None,
) -> dict[str, bool | str]:
    """删除我的一条长期事实（用户行使删除权）；不存在返回 404。"""
    identity = await _identity(request)
    # S1.76：事实键只认规范小写 ASCII 标识符；非规范键在 memory 里本就不存在，
    # 直接按 404 处理，绝不下传仓储（MySQL 的 utf8mb4_unicode_ci 会把 `Allergy`、
    # `allergy `、`ällergy` 折成 `allergy` 而误删）。
    canonical_key = canonical_fact_key(key)
    if canonical_key is None:
        raise NotFound(f"没有这条记忆：{key}")
    removed = await _repo(request).delete_memory_fact(
        identity.user_id, pet_id, canonical_key
    )
    if not removed:
        raise NotFound(f"没有这条记忆：{key}")
    log_event(
        memory_log, logging.INFO, "memory deleted", user_id=identity.user_id, key=canonical_key
    )
    return {"deleted": True, "key": canonical_key}


def _episode_out(episode) -> MemoryEpisodeOut:
    return MemoryEpisodeOut(
        id=episode.id,
        kind=episode.kind,
        label=label_of_kind(episode.kind),
        summary=episode.summary,
        occurred_at=episode.occurred_at,
        source_message_id=episode.source_message_id,
        source_index=episode.source_index,
        session_id=episode.session_id,
        create_time=episode.create_time,
    )


@router.get("/agent/memory/me/episodes", response_model=MemoryEpisodesOut)
async def memory_episodes(
    request: Request,
    pet_id: PetIdQuery = None,
    limit: int = Query(default=20, ge=1, le=50),
) -> MemoryEpisodesOut:
    """我（某只宠物）的情景往事：按发生时间倒序，带原消息 id 供核对。"""
    identity = await _identity(request)
    episodes = await _repo(request).list_memory_episodes(
        identity.user_id, pet_id, limit
    )
    return MemoryEpisodesOut(
        pet_id=pet_id,
        episodes=[_episode_out(episode) for episode in episodes],
    )


@router.delete("/agent/memory/me/episodes/{episode_id}")
async def delete_memory_episode(
    request: Request,
    episode_id: str,
    pet_id: PetIdQuery = None,
) -> dict[str, bool | str]:
    """删除我的一条情景往事；不存在或不属于我，都返回 404。"""
    identity = await _identity(request)
    # S1.76：情景 id 只认规范正 BIGINT；`0<id>`、` <id>`、`<id> `、`+<id>`、全角数字、
    # `1_000`、尾随换行等必须按「查无此条」处理且不下传仓储（MySQL 曾 int() 归一后误删）。
    canonical_episode_id = canonical_primary_id(episode_id)
    if canonical_episode_id is None:
        raise NotFound(f"没有这条往事：{episode_id}")
    removed = await _repo(request).delete_memory_episode(
        identity.user_id, pet_id, canonical_episode_id
    )
    if not removed:
        raise NotFound(f"没有这条往事：{episode_id}")
    log_event(
        memory_log,
        logging.INFO,
        "memory episode deleted",
        user_id=identity.user_id,
        episode_id=canonical_episode_id,
    )
    return {"deleted": True, "id": canonical_episode_id}


@router.get("/agent/memory/me/export", response_model=MemoryExportOut)
async def export_memory(
    request: Request,
    pet_id: PetIdQuery = None,
) -> MemoryExportOut:
    """导出我的全部长期事实与往事：给用户留底，也便于迁移。

    这是全量导出，不套用列表接口的 1–200 条上限（仓储 `limit=None` 表示不截断）。
    """
    identity = await _identity(request)
    facts = await _repo(request).list_memory_facts(identity.user_id, pet_id, None)
    episodes = await _repo(request).list_memory_episodes(identity.user_id, pet_id, None)
    return MemoryExportOut(
        version=2,
        exported_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        pet_id=pet_id,
        facts=[
            MemoryFactOut(
                id=f.id,
                key=f.key,
                label=label_of(f.key),
                value=f.value,
                confidence=f.confidence,
                update_time=f.update_time,
            )
            for f in facts
        ],
        episodes=[_episode_out(episode) for episode in episodes],
    )


def _profile_out(snapshot, *, stale: bool = False, with_user: bool = False) -> ProfileOut:
    return ProfileOut(
        id=snapshot.id,
        user_id=snapshot.user_id if with_user else None,
        pet_id=echo_pet_id(snapshot.pet_id),
        version=snapshot.version,
        fact_count=snapshot.fact_count,
        confidence=snapshot.confidence,
        create_time=snapshot.create_time,
        stale=stale,
        data=snapshot.data,
    )


def _profiles(request: Request):
    service = getattr(request.app.state, "profiles", None)
    if service is None:
        raise NotFound("画像服务未启用")
    return service


@router.get("/agent/profile/me", response_model=ProfileOut)
async def my_profile(
    request: Request,
    pet_id: PetIdQuery = None,
) -> ProfileOut:
    """我的宠物画像（最新一版）。没有画像返回 404，由客户端引导先对话或手动重算。"""
    identity = await _identity(request)
    view = await _profiles(request).get(identity.user_id, pet_id)
    if view is None:
        raise NotFound("还没有画像：先聊两句，或调用 refresh 手动生成")
    return _profile_out(view.snapshot, stale=view.stale)


@router.post("/agent/profile/me/refresh", response_model=ProfileOut)
async def refresh_my_profile(
    request: Request,
    pet_id: PetIdQuery = None,
) -> ProfileOut:
    """按当前事实重算一版画像（同步返回新版本）。"""
    identity = await _identity(request)
    snapshot = await _profiles(request).rebuild(identity.user_id, pet_id)
    log_event(profile_log, logging.INFO, "profile rebuilt", user_id=identity.user_id,
              version=snapshot.version, facts=snapshot.fact_count)
    return _profile_out(snapshot)


@router.get("/agent/admin/profile", response_model=ProfileOut)
async def admin_profile(
    request: Request,
    user_id: AdminUserIdQuery,
    pet_id: PetIdQuery = None,
) -> ProfileOut:
    """管理端：查看某个账号（某只宠物）的画像摘要。"""
    admin = await _admin_identity(request)
    view = await _profiles(request).get(user_id, pet_id)
    if view is None:
        raise NotFound("该账号还没有画像")
    log_event(admin_log, logging.INFO, "admin.access", admin_id=admin.user_id,
              target_user=user_id, scope="profile")
    return _profile_out(view.snapshot, stale=view.stale, with_user=True)


@router.get("/agent/admin/profile/versions", response_model=ProfileListOut)
async def admin_profile_versions(
    request: Request,
    user_id: AdminUserIdQuery,
    pet_id: PetIdQuery = None,
    limit: int = Query(default=10, ge=1, le=20),
) -> ProfileListOut:
    """管理端：画像版本历史（新→旧），用于 diff 与追责。"""
    admin = await _admin_identity(request)
    items = await _profiles(request).versions(user_id, pet_id, limit=limit)
    log_event(admin_log, logging.INFO, "admin.access", admin_id=admin.user_id,
              target_user=user_id, scope="profile.versions")
    if not items:
        raise NotFound("该账号还没有画像版本")
    return ProfileListOut(
        total=len(items),
        items=[_profile_out(item, with_user=True) for item in items],
    )


@router.get("/agent/sessions", response_model=SessionListOut)
async def my_sessions(
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
) -> SessionListOut:
    """我的会话列表：App 历史入口。只返回本人会话，按最后活跃时间倒序。"""
    identity = await _identity(request)
    total, items = await _repo(request).list_sessions(
        page=page, page_size=page_size, user_id=identity.user_id
    )
    return SessionListOut(
        total=total,
        page=page,
        page_size=page_size,
        items=[
            SessionItemOut(
                id=s.id,
                pet_id=echo_pet_id(s.pet_id),
                channel=s.channel,
                title=s.title,
                message_count=s.message_count,
                create_time=s.create_time,
            )
            for s in items
        ],
    )


@router.get("/agent/sessions/{session_id}/messages", response_model=MessagesOut)
async def session_messages(
    session_id: str,
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
) -> MessagesOut:
    identity = await _identity(request)
    repo = _repo(request)
    session = await repo.get_session(session_id, identity.user_id)
    if session is None:
        raise NotFound("会话不存在")

    messages = await repo.list_messages(session_id, limit)
    return MessagesOut(
        session_id=session_id,
        messages=[
            MessageOut(
                id=m.id,
                role=m.role.value,
                content=m.content,
                run_id=m.run_id,
                citations=[c.to_dict() for c in m.citations],
                create_time=m.create_time,
            )
            for m in messages
        ],
    )


# ---------------------------------------------------------------- 管理端（只读）
admin_log = logging.getLogger("agent.admin")


def _model_config(request: Request) -> ModelConfigService:
    service = getattr(request.app.state, "model_config", None)
    if service is None:
        raise InvalidRequest("模型配置服务未启用（进程使用注入模型或关闭了管理端配置）")
    return service


def _prompt_canary(request: Request) -> PromptCanaryService:
    service = getattr(request.app.state, "prompt_canary", None)
    if service is None:
        raise InvalidRequest("提示词灰度服务未启用")
    return service


def _feature_flags(request: Request) -> FeatureFlagService:
    service = getattr(request.app.state, "feature_flags", None)
    if service is None:
        raise InvalidRequest("功能开关服务未启用")
    return service


@router.get("/agent/admin/model-config", response_model=ModelConfigOut)
async def admin_get_model_config(request: Request) -> ModelConfigOut:
    admin = await _admin_identity(request)
    view = await _model_config(request).describe()
    log_event(admin_log, logging.INFO, "admin.access", admin_id=admin.user_id,
              scope="model_config.read")
    return ModelConfigOut(**view)


@router.put("/agent/admin/model-config", response_model=ModelConfigOut)
async def admin_save_model_config(
    payload: ModelConfigIn, request: Request
) -> ModelConfigOut:
    """保存并立即生效；api_key 留空表示沿用已保存的 Key。"""
    admin = await _admin_identity(request)
    view = await _model_config(request).save(
        provider=payload.provider,
        base_url=payload.base_url,
        model=payload.model,
        api_key=payload.api_key,
        enabled=payload.enabled,
        updated_by=admin.user_id,
    )
    log_event(
        admin_log,
        logging.INFO,
        "admin.model_config.update",
        admin_id=admin.user_id,
        provider=payload.provider,
        model=payload.model,
        enabled=payload.enabled,
        source=view.get("source"),
    )
    return ModelConfigOut(**view)


@router.post("/agent/admin/model-config/test", response_model=ModelConfigTestOut)
async def admin_test_model_config(
    payload: ModelConfigIn, request: Request
) -> ModelConfigTestOut:
    """用当前表单或已保存的 Key 发一次最小请求，不落库、不切换运行时。"""
    admin = await _admin_identity(request)
    result = await _model_config(request).test_connection(
        provider=payload.provider,
        base_url=payload.base_url,
        model=payload.model,
        api_key=payload.api_key,
    )
    log_event(admin_log, logging.INFO, "admin.model_config.test", admin_id=admin.user_id,
              provider=payload.provider, model=payload.model, latency_ms=result["latency_ms"])
    return ModelConfigTestOut(**result)


@router.get("/agent/admin/prompt-canary", response_model=PromptCanaryOut)
async def admin_get_prompt_canary(request: Request) -> PromptCanaryOut:
    admin = await _admin_identity(request)
    view = await _prompt_canary(request).describe()
    log_event(admin_log, logging.INFO, "admin.access", admin_id=admin.user_id,
              scope="prompt_canary.read", source=view["source"])
    return PromptCanaryOut(**view)


@router.put("/agent/admin/prompt-canary", response_model=PromptCanaryOut)
async def admin_save_prompt_canary(
    payload: PromptCanaryIn, request: Request
) -> PromptCanaryOut:
    """保存并立即生效：本副本下一次 run 即用新配置，其他副本在 TTL 内收敛。"""
    admin = await _admin_identity(request)
    view = await _prompt_canary(request).save(
        canary_version=payload.canary_version,
        percent=payload.percent,
        updated_by=admin.user_id,
    )
    log_event(
        admin_log,
        logging.INFO,
        "admin.prompt_canary.update",
        admin_id=admin.user_id,
        canary_version=view["canary_version"] or None,
        percent=view["percent"],
        source=view["source"],
    )
    return PromptCanaryOut(**view)


@router.get("/agent/features", response_model=FeatureFlagsOut)
async def my_feature_flags(
    request: Request,
    channel: str = Query(default="", max_length=32),
    region: str = Query(default="", max_length=32),
    device: str = Query(default="", max_length=32),
) -> FeatureFlagsOut:
    """当前用户的开关求值结果；未定义的 key 不出现，客户端按关闭处理。"""
    identity = await _identity(request)
    flags, source = await _feature_flags(request).evaluate_all(
        user_id=identity.user_id, channel=channel, region=region, device=device
    )
    return FeatureFlagsOut(flags=flags, source=source)


@router.get("/agent/admin/feature-flags", response_model=FeatureFlagListOut)
async def admin_list_feature_flags(request: Request) -> FeatureFlagListOut:
    admin = await _admin_identity(request)
    view = await _feature_flags(request).describe()
    log_event(admin_log, logging.INFO, "admin.access", admin_id=admin.user_id,
              scope="feature_flags.read", source=view["source"])
    return FeatureFlagListOut(**view)


@router.put("/agent/admin/feature-flags/{flag_key}", response_model=FeatureFlagOut)
async def admin_save_feature_flag(
    flag_key: str, payload: FeatureFlagIn, request: Request
) -> FeatureFlagOut:
    """保存并立即生效；其他副本在 feature_flag_cache_ttl_s 内收敛。"""
    admin = await _admin_identity(request)
    view = await _feature_flags(request).save(
        flag_key,
        enabled=payload.enabled,
        percent=payload.percent,
        channels=payload.channels,
        regions=payload.regions,
        devices=payload.devices,
        description=payload.description,
        updated_by=admin.user_id,
    )
    log_event(
        admin_log,
        logging.INFO,
        "admin.feature_flag.update",
        admin_id=admin.user_id,
        flag_key=view["key"],
        enabled=view["enabled"],
        percent=view["percent"],
    )
    return FeatureFlagOut(**view)


@router.delete(
    "/agent/admin/feature-flags/{flag_key}", response_model=FeatureFlagDeleteOut
)
async def admin_delete_feature_flag(
    flag_key: str, request: Request
) -> FeatureFlagDeleteOut:
    admin = await _admin_identity(request)
    view = await _feature_flags(request).delete(flag_key)
    log_event(
        admin_log,
        logging.INFO,
        "admin.feature_flag.delete",
        admin_id=admin.user_id,
        flag_key=view["key"],
    )
    return FeatureFlagDeleteOut(**view)


@router.get("/agent/admin/sessions", response_model=AdminSessionList)
async def admin_sessions(
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=50),
    user_id: AdminFilterUserIdQuery = None,
    q: str | None = Query(default=None, max_length=64),
) -> AdminSessionList:
    """全部会话列表：运营/客服排查的第一入口。"""
    await _admin_identity(request)
    total, items = await _repo(request).list_sessions(
        page=page, page_size=page_size, user_id=user_id, query=q
    )
    return AdminSessionList(
        total=total,
        page=page,
        page_size=page_size,
        items=[
            AdminSessionItem(
                id=s.id,
                user_id=s.user_id,
                pet_id=echo_pet_id(s.pet_id),
                channel=s.channel,
                title=s.title,
                message_count=s.message_count,
                create_time=s.create_time,
            )
            for s in items
        ],
    )


@router.get("/agent/admin/sessions/{session_id}", response_model=AdminSessionDetail)
async def admin_session_detail(session_id: str, request: Request) -> AdminSessionDetail:
    """一个会话的全貌：消息流 + 每次运行的步骤轨迹。"""
    admin = await _admin_identity(request)
    repo = _repo(request)
    session = await repo.get_session_any(session_id)
    if session is None:
        raise NotFound("会话不存在")

    # 管理员看别人数据必须留痕：只记关系，不记内容
    log_event(
        admin_log,
        logging.INFO,
        "admin.access",
        admin_id=admin.user_id,
        target_user=session.user_id,
        session_id=session_id,
    )

    messages = await repo.list_messages(session_id, 200)
    runs = await repo.list_runs(session_id)
    return AdminSessionDetail(
        session=AdminSessionItem(
            id=session.id,
            user_id=session.user_id,
            pet_id=echo_pet_id(session.pet_id),
            channel=session.channel,
            title=session.title,
            message_count=session.message_count,
            create_time=session.create_time,
        ),
        messages=[
            AdminMessageOut(
                id=m.id,
                role=m.role.value,
                content=m.content,
                run_id=m.run_id,
                citations=[c.to_dict() for c in m.citations],
                create_time=m.create_time,
                meta=m.meta,
            )
            for m in messages
        ],
        runs=[
            AdminRunOut(
                id=r.id,
                route=r.route.value,
                intent=r.intent.value,
                status=r.status.value,
                prompt_tokens=r.prompt_tokens,
                completion_tokens=r.completion_tokens,
                total_tokens=r.total_tokens,
                latency_ms=r.latency_ms,
                error=r.error,
                error_code=r.error_code,
                steps=[
                    AdminStepOut(
                        seq=s.seq,
                        kind=s.kind.value,
                        name=s.name,
                        status=s.status.value,
                        latency_ms=s.latency_ms,
                        error=s.error,
                    )
                    for s in r.steps
                ],
            )
            for r in runs
        ],
    )


@router.get("/agent/admin/memory", response_model=MemoryOut)
async def admin_memory(
    request: Request,
    user_id: AdminUserIdQuery,
    pet_id: PetIdQuery = None,
    limit: int = Query(default=20, ge=1, le=50),
) -> MemoryOut:
    """管理员视角看某个账号记住了什么：抽取错了能当场发现。

    `limit` 默认 20、取值 1–50（对外契约见 spec 6.3）。
    """
    admin = await _admin_identity(request)
    log_event(
        admin_log,
        logging.INFO,
        "admin.access",
        admin_id=admin.user_id,
        target_user=user_id,
        scope="memory",
    )
    facts = await _repo(request).list_memory_facts(user_id, pet_id, limit)
    return MemoryOut(
        pet_id=pet_id,
        facts=[
            MemoryFactOut(
                id=f.id,
                key=f.key,
                label=label_of(f.key),
                value=f.value,
                confidence=f.confidence,
                update_time=f.update_time,
            )
            for f in facts
        ],
    )


@router.delete("/agent/admin/memory")
async def admin_delete_memory(
    request: Request,
    user_id: AdminUserIdQuery,
    key: str = Query(..., min_length=1, max_length=64),
    pet_id: PetIdQuery = None,
) -> dict[str, Any]:
    """管理员替用户清理一条抽错的事实（客服场景：用户说"它记错了"）。

    与用户自助删除共用同一个仓储方法，区别只在授权与审计。
    """
    admin = await _admin_identity(request)
    deleted = await _repo(request).delete_memory_fact(user_id, pet_id, key)
    if not deleted:
        raise NotFound("这条记忆不存在")
    log_event(
        admin_log,
        logging.INFO,
        "admin.access",
        admin_id=admin.user_id,
        target_user=user_id,
        scope="memory.delete",
        key=key,
    )
    return {"deleted": True, "key": key}


@router.get("/agent/admin/graph", response_model=AdminGraphOut)
async def admin_graph(
    request: Request,
    user_id: AdminUserIdQuery,
    pet_id: PetIdQuery = None,
    sessions: int = Query(default=3, ge=1, le=10),
    runs_per_session: int = Query(default=3, ge=1, le=10),
) -> AdminGraphOut:
    """三层图：宠物（中心）— 记忆事实 — 最近对话事件（run）。

    刻意不画业务库里的健康记录/生活记录：那些数据的所有权在 Java 侧，
    要在 Agent 里画就得复制一份口径，迟早对不上。这里的"事件"指 Agent 自己的 run。
    `sessions` / `runs_per_session` 默认 3、取值 1–10；事实最多取 50 条。
    """
    admin = await _admin_identity(request)
    log_event(
        admin_log,
        logging.INFO,
        "admin.access",
        admin_id=admin.user_id,
        target_user=user_id,
        scope="graph",
    )
    repo = _repo(request)
    pet_node_id = f"pet:{pet_id or 'all'}"
    nodes: list[GraphNodeOut] = [
        GraphNodeOut(
            id=pet_node_id,
            kind="pet",
            label=f"宠物 {pet_id}" if pet_id else "全部宠物",
        )
    ]
    edges: list[GraphEdgeOut] = []

    facts = await repo.list_memory_facts(user_id, pet_id, limit=50)
    for fact in facts:
        node_id = f"fact:{fact.key}"
        nodes.append(
            GraphNodeOut(
                id=node_id,
                kind="fact",
                label=f"{label_of(fact.key)}：{fact.value}",
                detail=f"confidence={fact.confidence}",
            )
        )
        edges.append(GraphEdgeOut(source=pet_node_id, target=node_id, kind="remembered", label="记得"))

    _, items = await repo.list_sessions(page=1, page_size=sessions, user_id=user_id)
    for session in items:
        for run in (await repo.list_runs(session.id))[-runs_per_session:]:
            node_id = f"run:{run.id}"
            nodes.append(
                GraphNodeOut(
                    id=node_id,
                    kind="event",
                    label=f"{run.route} · {run.status}",
                    detail=f"{run.latency_ms} ms · {run.total_tokens} tokens",
                )
            )
            edges.append(
                GraphEdgeOut(source=pet_node_id, target=node_id, kind="happened", label="对话")
            )

    return AdminGraphOut(user_id=user_id, pet_id=pet_id, nodes=nodes, edges=edges)


@router.get("/agent/admin/usage", response_model=AdminUsageOut)
async def admin_usage(
    request: Request,
    days: int = Query(default=7, ge=1, le=90),
) -> AdminUsageOut:
    """全局用量与按天趋势：成本排查与容量预估用。"""
    await _admin_identity(request)
    settings: Settings = request.app.state.settings
    since = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    overview = await _repo(request).usage_overview(since)
    return AdminUsageOut(
        days=days,
        runs=overview.runs,
        users=overview.users,
        prompt_tokens=overview.prompt_tokens,
        completion_tokens=overview.completion_tokens,
        total_tokens=overview.total_tokens,
        avg_latency_ms=overview.avg_latency_ms,
        by_day=[
            AdminDayUsage(day=d.day, runs=d.runs, tokens=d.tokens) for d in overview.by_day
        ],
        by_model=[
            AdminModelUsage(
                model=m.model,
                runs=m.runs,
                prompt_tokens=m.prompt_tokens,
                completion_tokens=m.completion_tokens,
                total_tokens=m.total_tokens,
                cost_usd=estimate_cost_usd(
                    m.prompt_tokens,
                    m.completion_tokens,
                    settings.model_prices.get(m.model),
                ),
            )
            for m in overview.by_model
        ],
    )


@router.get("/agent/admin/tasks", response_model=AdminTasksOut)
async def admin_tasks(request: Request) -> AdminTasksOut:
    """旁路队列现场：剩多少没消费、死信堆了多少、worker 处理/失败计数。

    死信是「该被看见」的东西——不提供这个接口，死信就只是日志里的一行。
    """
    await _admin_identity(request)
    settings: Settings = request.app.state.settings
    queue = request.app.state.tasks
    worker = request.app.state.task_worker
    if queue is None:
        return AdminTasksOut(
            enabled=False,
            backend=settings.task_backend,
            processed=0,
            failed=0,
            topics=[AdminTaskTopicOut(topic=t, depth=0, dead_letters=0) for t in TOPICS],
        )
    topics: list[AdminTaskTopicOut] = []
    for topic in TOPICS:
        topics.append(
            AdminTaskTopicOut(
                topic=topic,
                depth=await queue.depth(topic),
                # 用原始条数：坏 payload 也是死信，不能从运维视野里消失
                dead_letters=await queue.dead_letter_count(topic),
            )
        )
    return AdminTasksOut(
        enabled=True,
        backend=settings.task_backend,
        processed=worker.processed if worker is not None else 0,
        failed=worker.failed if worker is not None else 0,
        topics=topics,
    )


@router.post("/agent/admin/tasks/dead-letters/replay", response_model=ReplayDeadLetterOut)
async def admin_replay_dead_letter(
    request: Request,
    payload: ReplayDeadLetterRequest,
) -> ReplayDeadLetterOut:
    """把死信放回队列重试（`attempt` 重置为 1）。修完下游之后用，不用重启进程。"""
    admin = await _admin_identity(request)
    queue = request.app.state.tasks
    if queue is None:
        raise NotFound("任务队列未启用")
    if payload.topic not in TOPICS:
        raise InvalidRequest(f"未知 topic：{payload.topic}")
    log_event(
        admin_log,
        logging.INFO,
        "admin.access",
        admin_id=admin.user_id,
        target_user="",
        scope=f"tasks.replay:{payload.topic}",
        limit=payload.limit,
    )
    replayed = await queue.replay_dead_letter(payload.topic, limit=payload.limit)
    return ReplayDeadLetterOut(topic=payload.topic, replayed=replayed)


# ---------------------------------------------------------------- 文档问答（RAG）


def _docs(request: Request):
    service = request.app.state.docs
    if service is None:
        raise NotFound("文档服务未启用")
    return service


def _document_out(document) -> DocumentOut:
    return DocumentOut(
        id=document.id,
        name=document.name,
        mime=document.mime,
        size_bytes=document.size_bytes,
        pet_id=echo_pet_id(document.pet_id),
        status=int(document.status),
        status_label=document.status.label,
        error=document.error,
        chunk_count=document.chunk_count,
        create_time=str(document.create_time) if document.create_time else None,
    )


@router.get("/agent/documents/capabilities", response_model=CapabilitiesOut)
async def document_capabilities(request: Request) -> CapabilitiesOut:
    """能力矩阵：前端据此决定"能不能传图片/视频"，并显示不可用原因。"""
    await _identity(request)
    return CapabilitiesOut(**_docs(request).capabilities())


@router.post("/agent/documents", response_model=DocumentOut, status_code=202)
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    pet_id: PetIdForm = None,
) -> DocumentOut:
    identity = await _identity(request)
    service = _docs(request)
    data = await file.read()
    try:
        document = await service.ingest(
            user_id=identity.user_id,
            pet_id=pet_id or None,
            name=file.filename or "未命名文件",
            mime=file.content_type or "",
            data=data,
        )
    except ValueError as exc:  # 空文件 / 超限，给 400 而不是 500
        raise InvalidRequest(str(exc)) from exc

    if document.status is DocumentStatus.QUEUED:
        queue = request.app.state.tasks
        if queue is not None:
            try:
                await queue.publish(
                    TOPIC_DOC_INGEST,
                    key=f"{identity.user_id}:{document.id}",
                    payload={"user_id": identity.user_id, "document_id": document.id},
                )
            except TaskQueueFull:
                document = await service.process(document)
        else:
            # 没启用队列：同步解析，保证"上传完就能问"
            document = await service.process(document)
    return _document_out(document)


@router.get("/agent/documents", response_model=DocumentListOut)
async def list_documents(
    request: Request,
    pet_id: PetIdQuery = None,
    limit: int = Query(default=50, ge=1, le=100),
) -> DocumentListOut:
    identity = await _identity(request)
    items = await _docs(request).list(identity.user_id, pet_id=pet_id, limit=limit)
    return DocumentListOut(total=len(items), items=[_document_out(d) for d in items])


@router.get("/agent/documents/{document_id}", response_model=DocumentOut)
async def get_document(request: Request, document_id: str) -> DocumentOut:
    identity = await _identity(request)
    document = await _docs(request).get(identity.user_id, document_id)
    if document is None:
        raise NotFound("文档不存在")
    return _document_out(document)


@router.delete("/agent/documents/{document_id}")
async def delete_document(request: Request, document_id: str) -> dict[str, bool]:
    identity = await _identity(request)
    removed = await _docs(request).delete(identity.user_id, document_id)
    if not removed:
        raise NotFound("文档不存在")
    return {"deleted": True}


@router.get("/metrics", include_in_schema=False)
async def prometheus_metrics(request: Request) -> PlainTextResponse:
    """Prometheus 抓取端点。

    刻意不加鉴权：抓取方通常是同网段的 Prometheus，里面没有任何用户内容
    （只有计数、耗时与队列深度）；生产上建议在网关层限制来源。
    """
    extra: list[str] = []
    queue = getattr(request.app.state, "tasks", None)
    if queue is not None:
        extra.append(f"# TYPE {QUEUE_DEPTH} gauge")
        for topic in TOPICS:
            with contextlib.suppress(Exception):
                depth = await queue.depth(topic)
                extra.append(f'{QUEUE_DEPTH}{{topic="{topic}"}} {depth}')
        extra.append(f"# TYPE {DLQ_DEPTH} gauge")
        for topic in TOPICS:
            with contextlib.suppress(Exception):
                depth = await queue.dead_letter_count(topic)
                extra.append(f'{DLQ_DEPTH}{{topic="{topic}"}} {depth}')
    return PlainTextResponse(metrics.render(extra), media_type="text/plain; version=0.0.4; charset=utf-8")
