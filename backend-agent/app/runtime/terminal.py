"""事件日志缺失终止事件时，按库内终态重建唯一的终止事件（S1.70 / B2b）。

为什么需要：事件日志有 TTL、进程重启也会清空。过去 `AgentRunner._replay` 在日志为空时
无条件拼一条 `route` + `done`，失败 / 取消的 run 会被回放成「成功且空答案」；
`follow_events` 在「库已终态、日志没有终止事件」时直接 `return`，客户端没有任何
终止事件可读。两处必须用同一套规则收口：

- `failed` / `cancelled` → `error`，`code` 取库内 `error_code`（旧行缺失回退
  `internal_error`），`retryable` 与实时事件的可重试表一致；**取消一律可重试**；
- `succeeded` → `done`，答案 / 版本只从**属于本 run** 的 assistant 回填
  （沿用 S1.69 的归属规则，不借用后续轮次）；
- 其它状态（`running` / `awaiting_confirmation`）不合成终止事件，返回 None。

合成事件不写事件日志：回放是只读的，不产生新事实。
"""

from __future__ import annotations

from typing import Any

from ..domain.events import Event, EventType
from ..domain.models import Role, Run, RunStatus
from ..storage.base import AgentRepository

TERMINAL_EVENT_TYPES = frozenset({EventType.DONE, EventType.ERROR})

# 与 `app/core/errors.py` 里 `retryable=True` 的 AgentError 子类一一对应：
# tool_failed / backend_error / model_error / run_timeout / rate_limited / circuit_open。
# `internal_error` 不在表内——实时兜底事件的 retryable 是 false，回放必须与首次一致；
# 取消类终态（无论什么 code）在 `is_retryable_error` 里单独放行。
# tests/test_replay_truth.py 有契约测试防止两侧漂移。
RETRYABLE_ERROR_CODES = frozenset(
    {
        "tool_failed",
        "backend_error",
        "model_error",
        "run_timeout",
        "rate_limited",
        "circuit_open",
    }
)

_INTERNAL_ERROR = "internal_error"
_INTERNAL_MESSAGE = "服务内部错误"
_CANCELLED_MESSAGE = "运行已取消"


def is_retryable_error(code: str, status: RunStatus) -> bool:
    """回放出来的 error.retryable 由库内 code + 终态决定，不依赖已丢失的原始事件。"""
    if status is RunStatus.CANCELLED:
        # 客户端断开 / 进程消失 / 巡检收敛：服务端中断，重试是合理的恢复手段。
        return True
    return code in RETRYABLE_ERROR_CODES


def error_event_from_db(run: Run, seq: int) -> Event:
    """用库内 status / error_code / error 重建 `error` 事件，载荷形状与实时事件一致。"""
    code = run.error_code or _INTERNAL_ERROR
    if run.status is RunStatus.CANCELLED:
        message = run.error or _CANCELLED_MESSAGE
    elif run.error_code == _INTERNAL_ERROR:
        # 未预期异常的原始文案（如 `ValueError: ...`）只留库内排查，不回给客户端。
        message = _INTERNAL_MESSAGE
    else:
        message = run.error or _INTERNAL_MESSAGE
    return Event(
        EventType.ERROR,
        {
            "code": code,
            "message": message,
            "retryable": is_retryable_error(code, run.status),
        },
        seq,
    )


async def done_event_from_db(
    repo: AgentRepository, session_id: str, run: Run, seq: int
) -> Event:
    """用库内消息重建 `done`：答案 / 版本 / message_id 只认属于本 run 的 assistant。"""
    messages = await repo.list_messages(session_id, limit=2)
    latest = next((m for m in reversed(messages) if m.role is Role.ASSISTANT), None)
    # 只有能确认这条 assistant 属于本 run 时才回填；否则宁可留空，
    # 也不把同一会话后一轮的回答 / 提示词版本算到旧 run 头上。
    same_run = latest if latest is not None and latest.run_id == run.id else None
    answer = same_run.content if same_run is not None else ""
    meta: dict[str, Any] = same_run.meta if same_run is not None else {}
    prompt_version = meta.get("prompt_version")
    prompt_canary = meta.get("prompt_canary")
    return Event(
        EventType.DONE,
        {
            "session_id": session_id,
            "run_id": run.id,
            "message_id": same_run.id if same_run is not None else None,
            "route": run.route.value,
            "intent": run.intent.value,
            "answer": answer,
            "citations": [],
            "steps": [],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0},
            "prompt_version": (
                prompt_version
                if isinstance(prompt_version, str) and prompt_version
                else None
            ),
            "prompt_canary": (
                prompt_canary if isinstance(prompt_canary, bool) else None
            ),
            "latency_ms": 0,
            "replayed": True,
            "replay_mode": "from_db",
        },
        seq,
    )


async def terminal_event_from_db(
    repo: AgentRepository, session_id: str, run: Run, seq: int
) -> Event | None:
    """库已终态时返回与状态一致的终止事件；非终态（或未知状态）返回 None。"""
    if run.status in (RunStatus.FAILED, RunStatus.CANCELLED):
        return error_event_from_db(run, seq)
    if run.status is RunStatus.SUCCEEDED:
        return await done_event_from_db(repo, session_id, run, seq)
    return None
