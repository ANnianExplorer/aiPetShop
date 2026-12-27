"""S1.72 C 刀：`/agent/usage/me?days=` 在 memory 仓储下真正按 since 过滤。

对照 `usage_overview` 与 MySQL 版（`create_time >= %s`）；修复前 memory 的
`usage_summary` 接收了 `since` 却从未使用，`days=7` 等于全时段。
"""

from __future__ import annotations

from datetime import datetime, timedelta

from conftest import AUTH_HEADERS

from app.domain.models import Intent, Route, Run, RunStatus, Usage
from app.storage import InMemoryRepository


def _stamp(delta_days: int) -> str:
    return (datetime.now() - timedelta(days=delta_days)).strftime("%Y-%m-%d %H:%M:%S.%f")


async def _seed_run(
    repo: InMemoryRepository,
    key: str,
    *,
    created: str,
    prompt: int = 10,
    completion: int = 4,
    latency_ms: int = 100,
    status: RunStatus = RunStatus.SUCCEEDED,
    user_id: str = "1001",
) -> str:
    session = await repo.get_or_create_session(None, user_id, None, "app", f"窗口-{key}")
    run = await repo.start_run(
        Run(
            id="",
            session_id=session.id,
            user_message_id="",
            route=Route.L1,
            intent=Intent.CHAT,
            model="scripted",
            user_id=user_id,
            idempotency_key=f"usage-window-{key}",
        )
    )
    await repo.finish_run(run.id, status, Usage(prompt, completion), latency_ms)
    repo._runs[run.id]["created"] = created
    return run.id


async def test_usage_days_excludes_old_runs_in_memory_repo(
    client, repo: InMemoryRepository
) -> None:
    await _seed_run(repo, "old-2000", created="2000-01-01 00:00:00.000000", prompt=100, completion=50, latency_ms=999)
    await _seed_run(repo, "recent", created=_stamp(0), prompt=10, completion=4, latency_ms=100)

    body = (await client.get("/agent/usage/me?days=7", headers=AUTH_HEADERS)).json()
    assert body["days"] == 7
    assert body["runs"] == 1
    assert body["prompt_tokens"] == 10
    assert body["completion_tokens"] == 4
    assert body["total_tokens"] == 14
    assert body["avg_latency_ms"] == 100


async def test_usage_days_boundaries_and_failed_runs(client, repo: InMemoryRepository) -> None:
    await _seed_run(repo, "outside-8d", created=_stamp(8), prompt=100, completion=0, latency_ms=500)
    await _seed_run(repo, "inside-6d", created=_stamp(6), prompt=7, completion=3, latency_ms=200)
    await _seed_run(repo, "failed-1d", created=_stamp(1), prompt=50, completion=50, latency_ms=50, status=RunStatus.FAILED)
    await _seed_run(repo, "other-user", created=_stamp(0), prompt=33, completion=33, latency_ms=33, user_id="2002")

    body = (await client.get("/agent/usage/me?days=7", headers=AUTH_HEADERS)).json()
    assert body["runs"] == 1  # 只算窗口内、本人、succeeded
    assert body["prompt_tokens"] == 7
    assert body["completion_tokens"] == 3
    assert body["total_tokens"] == 10
    assert body["avg_latency_ms"] == 200

    wide = (await client.get("/agent/usage/me?days=90", headers=AUTH_HEADERS)).json()
    assert wide["runs"] == 2  # 窗口放宽后，8 天前的 succeeded 计入；failed 仍不计
    assert wide["prompt_tokens"] == 107
    assert wide["completion_tokens"] == 3


async def test_usage_summary_repo_honours_since(repo: InMemoryRepository) -> None:
    await _seed_run(repo, "repo-old", created="2000-01-01 00:00:00.000000", prompt=100, completion=50)
    await _seed_run(repo, "repo-new", created=_stamp(0), prompt=10, completion=4)

    summary = await repo.usage_summary("1001", "2026-01-01 00:00:00")
    assert summary.runs == 1
    assert summary.prompt_tokens == 10
    assert summary.completion_tokens == 4

    everything = await repo.usage_summary("1001", None)
    assert everything.runs == 2
    assert everything.prompt_tokens == 110
