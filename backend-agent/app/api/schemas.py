"""HTTP 层的数据形状：请求体严格校验（extra=forbid），响应与 domain 解耦。"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .params import normalize_pet_id


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=4000, description="用户本轮输入")
    session_id: str | None = Field(default=None, max_length=32, description="会话ID；为空则新建")
    pet_id: str | None = Field(default=None, max_length=32, description="本轮聚焦的宠物ID")
    channel: Literal["app", "web", "internal"] = "app"
    client_message_id: str | None = Field(
        default=None,
        max_length=64,
        pattern=r"^[A-Za-z0-9_-]{1,64}$",
        description="客户端生成的幂等键；重试同一条消息时带上它，服务端不会重复执行",
    )

    @field_validator("pet_id")
    @classmethod
    def _normalize_pet_id(cls, value: str | None) -> str | None:
        """与 query/form 同一套 pet_id 边界（S1.72）：空白/0 → None，非法 → 422。"""
        return normalize_pet_id(value)


class MessageOut(BaseModel):
    id: str
    role: str
    content: str
    run_id: str | None = None
    citations: list[dict[str, str]] = Field(default_factory=list)
    create_time: str | None = None


class MessagesOut(BaseModel):
    session_id: str
    messages: list[MessageOut]


class SessionItemOut(BaseModel):
    """App 侧看到的会话摘要：不含 user_id（本来就是自己的）。"""

    id: str
    pet_id: str | None = None
    channel: str
    title: str
    message_count: int
    create_time: str | None = None


class SessionListOut(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[SessionItemOut]

class HealthOut(BaseModel):
    status: str
    repo: str
    model: str | None
    model_configured: bool
    model_source: str = "none"
    tools: list[str]
    graph_ready: bool
    auth_mode: str


class ModelConfigIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1, max_length=32)
    base_url: str = Field(min_length=1, max_length=255)
    model: str = Field(min_length=1, max_length=128)
    api_key: str = Field(default="", max_length=512, repr=False)
    enabled: bool = True

    @field_validator("base_url")
    @classmethod
    def _check_base_url(cls, value: str) -> str:
        normalized = value.strip().rstrip("/")
        if not normalized.startswith(("http://", "https://")):
            raise ValueError("base_url 必须以 http:// 或 https:// 开头")
        return normalized


class ModelConfigOut(BaseModel):
    provider: str
    base_url: str
    model: str
    enabled: bool
    source: str
    has_api_key: bool
    api_key_masked: str
    updated_by: str | None = None
    update_time: str | None = None
    fallback: str
    runtime_model: str | None = None
    runtime_source: str
    error: str | None = None


class ModelConfigTestOut(BaseModel):
    ok: bool
    latency_ms: int
    model: str
    provider: str


class PromptCanaryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # 空字符串 = 清除版本（配合 percent=0 显式关闭）；非空必须是已登记版本。
    canary_version: str = Field(default="", max_length=64)
    percent: int = Field(default=0, ge=0, le=100)


class PromptCanaryOut(BaseModel):
    source: str
    canary_version: str
    percent: int
    stable_version: str
    versions: list[str]
    updated_by: str | None = None
    update_time: str | None = None
    warning: str | None = None
    cache_ttl_s: float
    error: str | None = None


_SELECTOR_RE = re.compile(r"^[a-z0-9][a-z0-9_.:-]{0,31}$", re.IGNORECASE)


class FeatureFlagIn(BaseModel):
    """管理端写入形状；默认关闭，必须显式打开，避免漏传参数导致误放量。"""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    percent: int = Field(default=0, ge=0, le=100)
    channels: list[str] = Field(default_factory=list, max_length=16)
    regions: list[str] = Field(default_factory=list, max_length=16)
    devices: list[str] = Field(default_factory=list, max_length=16)
    description: str = Field(default="", max_length=200)

    @field_validator("channels", "regions", "devices")
    @classmethod
    def _check_selectors(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        for raw in values:
            value = raw.strip().lower()
            if not value:
                continue
            if not _SELECTOR_RE.fullmatch(value):
                raise ValueError(
                    f"选择器取值非法：{raw!r}（仅 a-z0-9_.:-，最长 32）"
                )
            cleaned.append(value)
        return cleaned


class FeatureFlagOut(BaseModel):
    key: str
    enabled: bool
    percent: int
    channels: list[str]
    regions: list[str]
    devices: list[str]
    description: str
    updated_by: str | None = None
    update_time: str | None = None


class FeatureFlagListOut(BaseModel):
    flags: list[FeatureFlagOut]
    source: str
    cache_ttl_s: float
    error: str | None = None


class FeatureFlagsOut(BaseModel):
    """普通用户只读求值：只暴露 key → bool 与来源，不泄露管理端元数据。"""

    flags: dict[str, bool]
    source: str


class FeatureFlagDeleteOut(BaseModel):
    key: str
    deleted: bool


class UsageOut(BaseModel):
    days: int
    runs: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    avg_latency_ms: int


class MemoryFactOut(BaseModel):
    id: str
    key: str
    label: str
    value: str
    confidence: float
    update_time: str | None = None


class MemoryEpisodeOut(BaseModel):
    """一条情景往事：`source_message_id` 是写入它的那条用户消息，便于核对。

    `source_index` 是同消息内同 kind 的出现序号（0 起）；同一消息同 kind 可有多条。
    """

    id: str
    kind: str
    label: str
    summary: str
    occurred_at: str
    source_message_id: str | None = None
    source_index: int = 0
    session_id: str | None = None
    create_time: str | None = None


class MemoryEpisodesOut(BaseModel):
    pet_id: str | None
    episodes: list[MemoryEpisodeOut]


class MemoryOut(BaseModel):
    pet_id: str | None
    facts: list[MemoryFactOut]


class MemoryScopedFactOut(MemoryFactOut):
    """聚合接口里的事实：在单范围字段之外带上所属范围（通用为 null）。"""

    pet_id: str | None = None


class MemoryFactsOut(BaseModel):
    """`GET /agent/memory/me/facts`：当前用户全部范围的事实（各范围已截断）。"""

    facts: list[MemoryScopedFactOut]


class MemoryExportOut(BaseModel):
    """用户数据导出：版本号是为了将来字段变更时，导入方能识别格式。"""

    version: int = 2
    exported_at: str
    pet_id: str | None = None
    facts: list[MemoryFactOut]
    episodes: list[MemoryEpisodeOut] = Field(default_factory=list)


class ProfileOut(BaseModel):
    """画像快照：`data` 内部结构由 `build_profile` 决定，对外按 JSON 原样透出。"""

    id: str
    user_id: str | None = None
    pet_id: str | None = None
    version: int
    fact_count: int
    confidence: float
    create_time: str | None = None
    # 事实比这份画像新时为 True：前端据此提示「有更新，建议重算」
    stale: bool = False
    data: dict[str, Any]


class ProfileListOut(BaseModel):
    total: int
    items: list[ProfileOut]


class GraphNodeOut(BaseModel):
    id: str
    kind: str  # pet / fact / event
    label: str
    detail: str | None = None


class GraphEdgeOut(BaseModel):
    source: str
    target: str
    kind: str  # remembered / happened
    label: str | None = None


class AdminGraphOut(BaseModel):
    """管理端知识图谱：以「宠物」为中心，连记忆事实与最近对话事件。

    只画 Agent 自己库里的数据（memory_fact / agent_run），不反查业务库——
    业务真源在 Java，跨服务拼图容易把权限边界拼漏。
    """

    user_id: str
    pet_id: str | None = None
    nodes: list[GraphNodeOut]
    edges: list[GraphEdgeOut]


class ErrorOut(BaseModel):
    code: str
    message: str
    retryable: bool = False
    detail: dict[str, Any] | None = None


# ---------------------------------------------------------------- 管理端（只读）


class AdminSessionItem(BaseModel):
    id: str
    user_id: str
    pet_id: str | None = None
    channel: str
    title: str
    message_count: int
    create_time: str | None = None


class AdminSessionList(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[AdminSessionItem]


class AdminStepOut(BaseModel):
    seq: int
    kind: str
    name: str
    status: str
    latency_ms: int
    error: str | None = None


class AdminRunOut(BaseModel):
    id: str
    route: str
    intent: str
    status: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    latency_ms: int
    error: str | None = None
    error_code: str | None = None
    steps: list[AdminStepOut]


class AdminMessageOut(MessageOut):
    """管理端消息：在用户可见字段之外透出内部 meta（模型/提示词版本/路由）。

    App 的 `/agent/sessions/{id}/messages` 仍用 `MessageOut`，不暴露这些内部信息。
    """

    meta: dict[str, Any] = Field(default_factory=dict)


class AdminSessionDetail(BaseModel):
    session: AdminSessionItem
    messages: list[AdminMessageOut]
    runs: list[AdminRunOut]


class AdminDayUsage(BaseModel):
    day: str
    runs: int
    tokens: int


class AdminModelUsage(BaseModel):
    model: str
    runs: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    # 未配置该模型单价时为 null：只报 token，不猜钱
    cost_usd: float | None = None


class AdminUsageOut(BaseModel):
    days: int
    runs: int
    users: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    avg_latency_ms: int
    by_day: list[AdminDayUsage]
    by_model: list[AdminModelUsage]


class AdminTaskTopicOut(BaseModel):
    """一个 topic 的现场：还没消费的、卡在死信里的。"""

    topic: str
    depth: int
    dead_letters: int


class AdminTasksOut(BaseModel):
    """`TASK_BACKEND=off` 时 `enabled=false`，两个计数恒为 0——不是故障，是没启用。"""

    enabled: bool
    backend: str
    processed: int
    failed: int
    topics: list[AdminTaskTopicOut]


class ReplayDeadLetterRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=64)
    limit: int = Field(default=10, ge=1, le=100)


class ReplayDeadLetterOut(BaseModel):
    topic: str
    replayed: int


# ---------------------------------------------------------------- 文档问答（RAG）


class DocumentOut(BaseModel):
    id: str
    name: str
    mime: str
    size_bytes: int
    pet_id: str | None = None
    status: int
    status_label: str
    error: str | None = None
    chunk_count: int
    create_time: str | None = None


class DocumentListOut(BaseModel):
    total: int
    items: list[DocumentOut]


class CapabilityGroup(BaseModel):
    supported: bool
    suffixes: list[str] = Field(default_factory=list)
    reason: str | None = None


class CapabilitiesOut(BaseModel):
    text: CapabilityGroup
    pdf: CapabilityGroup
    image: CapabilityGroup
    video: CapabilityGroup
    embedder: dict[str, Any]
    max_bytes: int
