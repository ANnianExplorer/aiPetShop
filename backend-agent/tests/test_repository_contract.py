"""存储契约：内存版与 MySQL 版必须表现一致，所以断言写在协议层。

MySQL 用例默认跳过；设置 `PET_AGENT_TEST_MYSQL_DSN`（例如
`mysql://root:pwd@127.0.0.1:3306/petlumina`，且已执行 backend/sql/v2.10-agent.sql）后自动纳入。
"""

from __future__ import annotations

import asyncio
import os
import time
from collections.abc import Callable

import pytest

from app.core.errors import Forbidden, NotFound
from app.domain.models import (
    Intent,
    Message,
    Role,
    Route,
    Run,
    RunStart,
    RunStatus,
    Step,
    StepKind,
    StepStatus,
    Usage,
)
from app.storage import AgentRepository, InMemoryRepository, MySqlRepository

_MYSQL_DSN = os.environ.get("PET_AGENT_TEST_MYSQL_DSN", "")

_FACTORIES: list[tuple[str, Callable[[], AgentRepository]]] = [
    ("memory", InMemoryRepository),
]
if _MYSQL_DSN:
    _FACTORIES.append(("mysql", lambda: MySqlRepository(_MYSQL_DSN)))

_RUN_SEQ = time.time_ns() // 1_000


def _unique_id(offset: int) -> str:
    """MySQL 变体共用一个真库：固定 id 会跨用例/跨轮次互相污染，这里按进程生成唯一 id。"""
    return str(_RUN_SEQ * 10 + offset)


@pytest.fixture(params=_FACTORIES, ids=[name for name, _ in _FACTORIES])
async def repo(request: pytest.FixtureRequest):
    """每条用例一个仓储实例，用完必须 `aclose()`。

    MySQL 版不关会在 GC 时抛 `PytestUnraisableExceptionWarning`（连接池挂在
    已关闭的事件循环上），看起来像"偶发噪声"，其实是测试在漏连接。
    """
    instance = request.param[1]()
    try:
        yield instance
    finally:
        await instance.aclose()


async def _session(repo: AgentRepository, user_id: str = "1001") -> str:
    session = await repo.get_or_create_session(None, user_id, None, "app", "测试会话")
    return session.id


async def test_session_is_reused(repo: AgentRepository) -> None:
    sid = await _session(repo)
    again = await repo.get_or_create_session(sid, "1001", None, "app", "忽略")
    assert again.id == sid


async def test_foreign_session_is_forbidden(repo: AgentRepository) -> None:
    sid = await _session(repo, "1001")
    with pytest.raises(Forbidden):
        await repo.get_or_create_session(sid, "1002", None, "app", "冒名")
    assert await repo.get_session(sid, "1002") is None


async def test_history_ordered_and_filtered(repo: AgentRepository) -> None:
    sid = await _session(repo)
    for role, text in (
        (Role.USER, "第一句"),
        (Role.ASSISTANT, "第二句"),
        (Role.SYSTEM, "不该出现"),
    ):
        await repo.add_message(Message(id="", session_id=sid, role=role, content=text))
    history = await repo.history(sid, 10)
    assert [h["role"] for h in history] == ["user", "assistant"]
    assert [h["content"] for h in history] == ["第一句", "第二句"]


async def test_history_limit_keeps_latest(repo: AgentRepository) -> None:
    sid = await _session(repo)
    for i in range(5):
        await repo.add_message(
            Message(id="", session_id=sid, role=Role.USER, content=f"m{i}")
        )
    history = await repo.history(sid, 2)
    assert [h["content"] for h in history] == ["m3", "m4"]


async def test_message_meta_roundtrip(repo: AgentRepository) -> None:
    """assistant 的调试 meta（版本/模型）两种仓储都必须原样读回，空 meta 为 {}。"""
    sid = await _session(repo)
    meta = {
        "route": "L1",
        "intent": "chat",
        "model": "stub",
        "prompt_version": "v1",
        "prompt_canary": False,
        "memory_facts": 2,
    }
    await repo.add_message(
        Message(id="", session_id=sid, role=Role.USER, content="普通消息")
    )
    await repo.add_message(
        Message(id="", session_id=sid, role=Role.ASSISTANT, content="带元数据", meta=meta)
    )

    messages = await repo.list_messages(sid)
    assert [m.meta for m in messages] == [{}, meta]


async def test_steps_seq_continuous(repo: AgentRepository) -> None:
    sid = await _session(repo)
    run = await repo.start_run(
        Run(id="", session_id=sid, user_message_id="", route=Route.L2, intent=Intent.LOG, model="m")
    )
    await repo.add_steps(run.id, [Step(0, StepKind.ROUTE, "classify")])
    await repo.add_steps(
        run.id,
        [
            Step(0, StepKind.LLM, "agent"),
            Step(0, StepKind.TOOL, "search_logs"),
        ],
    )
    steps = repo.steps_of(run.id) if isinstance(repo, InMemoryRepository) else []
    if steps:
        assert [s.seq for s in steps] == [1, 2, 3]


async def test_finish_run_once_only(repo: AgentRepository) -> None:
    sid = await _session(repo)
    run = await repo.start_run(
        Run(id="", session_id=sid, user_message_id="", route=Route.L1, intent=Intent.CHAT, model="m")
    )
    await repo.finish_run(run.id, RunStatus.SUCCEEDED, Usage(3, 5), 120)
    with pytest.raises(ValueError):
        await repo.finish_run(run.id, RunStatus.FAILED, Usage(), 1)

    stored = await repo.get_run(run.id)
    assert stored is not None and stored.session_id == sid
    # 状态必须跟着落库走：断线跟随靠它判断"这轮是不是还没结束"，
    # 内存版若返回创建时的旧对象，客户端会一直等下去。
    assert stored.status is RunStatus.SUCCEEDED


async def test_finish_unknown_run(repo: AgentRepository) -> None:
    with pytest.raises(NotFound):
        await repo.finish_run("9999999999999999999", RunStatus.SUCCEEDED, Usage(), 1)


async def test_sweep_never_touches_fresh_runs(repo: AgentRepository) -> None:
    """巡检的判据是「开始时间」，刚起来的 run 一根汗毛都不该动。

    MySQL 库里可能残留别的用例留下的老 run，所以只断言「我们这条没被碰」，
    不断言返回值是空列表。
    """
    sid = await _session(repo)
    run = await repo.start_run(
        Run(id="", session_id=sid, user_message_id="", route=Route.L1, intent=Intent.CHAT, model="m")
    )
    closed = await repo.sweep_stale_runs(900, error="巡检")
    assert run.id not in closed
    stored = await repo.get_run(run.id)
    assert stored is not None and stored.status is RunStatus.RUNNING


async def test_audit_tool_call(repo: AgentRepository) -> None:
    await repo.audit_tool_call("9000000000000000001", "search_logs", True, None, 12, "abc123")
    if isinstance(repo, InMemoryRepository):
        assert repo.tool_calls()[0]["name"] == "search_logs"


# ---------------------------------------------------------------- 长期记忆（两套实现同一套断言）

async def test_memory_fact_upsert_dedupes_by_key(repo: AgentRepository) -> None:
    from app.domain.models import MemoryFact

    first = await repo.upsert_memory_fact(
        MemoryFact(id="", user_id="1001", pet_id="5001", key="allergy", value="\u725b\u5976", confidence=0.9)
    )
    second = await repo.upsert_memory_fact(
        MemoryFact(id="", user_id="1001", pet_id="5001", key="allergy", value="\u725b\u5976", confidence=0.5)
    )
    assert first.id and second.id == first.id, "\u5355\u4e00\u4e8b\u5b9e\u53ea\u80fd\u6709\u4e00\u884c"

    facts = await repo.list_memory_facts("1001", "5001")
    assert len(facts) == 1
    assert facts[0].value == "\u725b\u5976"


async def test_memory_fact_is_scoped_by_pet_and_user(repo: AgentRepository) -> None:
    from app.domain.models import MemoryFact

    await repo.upsert_memory_fact(MemoryFact(id="", user_id="1001", pet_id="5001", key="allergy", value="A"))
    await repo.upsert_memory_fact(MemoryFact(id="", user_id="1001", pet_id="5002", key="allergy", value="B"))
    await repo.upsert_memory_fact(MemoryFact(id="", user_id="1002", pet_id="5001", key="allergy", value="C"))

    assert [f.value for f in await repo.list_memory_facts("1001", "5001")] == ["A"]
    assert [f.value for f in await repo.list_memory_facts("1001", "5002")] == ["B"]
    assert [f.value for f in await repo.list_memory_facts("1002", "5001")] == ["C"]
    assert await repo.get_memory_fact("1001", "5001", "allergy") is not None
    assert await repo.get_memory_fact("1001", "5001", "missing") is None


async def test_list_all_memory_facts_covers_all_scopes_sorted(repo: AgentRepository) -> None:
    """聚合查询：一次拿通用 + 所有宠物，置信度降序，且只返回本用户。"""
    from app.domain.models import MemoryFact

    user_id = _unique_id(31)
    other_user = _unique_id(32)
    pet_a = _unique_id(33)
    pet_b = _unique_id(34)

    await repo.upsert_memory_fact(
        MemoryFact(id="", user_id=user_id, pet_id=None, key="user_city", value="杭州", confidence=0.8)
    )
    await repo.upsert_memory_fact(
        MemoryFact(id="", user_id=user_id, pet_id=pet_a, key="pet_name", value="豆豆", confidence=0.95)
    )
    await repo.upsert_memory_fact(
        MemoryFact(id="", user_id=user_id, pet_id=pet_b, key="allergy", value="花生", confidence=0.9)
    )
    await repo.upsert_memory_fact(
        MemoryFact(id="", user_id=user_id, pet_id=pet_a, key="food_like", value="冻干", confidence=0.7)
    )
    await repo.upsert_memory_fact(
        MemoryFact(
            id="", user_id=other_user, pet_id=pet_a, key="pet_name", value="别人家的", confidence=0.99
        )
    )

    facts = await repo.list_all_memory_facts(user_id)
    # 通用与两只宠物都在同一结果里；跨范围按置信度降序（置信度各不相同，顺序确定）。
    assert [(f.pet_id, f.key) for f in facts] == [
        (pet_a, "pet_name"),
        (pet_b, "allergy"),
        (None, "user_city"),
        (pet_a, "food_like"),
    ]
    assert [f.value for f in facts] == ["豆豆", "花生", "杭州", "冻干"]
    assert all(f.user_id == user_id for f in facts)
    assert all(f.update_time for f in facts)

    assert [f.value for f in await repo.list_all_memory_facts(other_user)] == ["别人家的"]
    assert await repo.list_all_memory_facts(_unique_id(35)) == []


# ---------------------------------------------------------------- 情景记忆（两套实现同一套断言）

async def test_memory_episode_dedupes_by_source_message_and_kind(
    repo: AgentRepository,
) -> None:
    from app.domain.models import MemoryEpisode

    user_id = _unique_id(1)
    pet_id = _unique_id(2)
    source_id = _unique_id(3)
    first = await repo.add_memory_episode(
        MemoryEpisode(
            id="",
            user_id=user_id,
            pet_id=pet_id,
            session_id="11",
            source_message_id=source_id,
            kind="bath",
            summary="上周给豆豆洗澡了",
            occurred_at="2026-11-12 00:00:00",
            detail={"time_word": "上周"},
        )
    )
    second = await repo.add_memory_episode(
        MemoryEpisode(
            id="",
            user_id=user_id,
            pet_id=pet_id,
            source_message_id=source_id,
            kind="bath",
            summary="上周给豆豆洗澡了",
            occurred_at="2026-11-12 00:00:00",
        )
    )
    assert first.id and second.id == first.id
    assert first.detail.get("time_word") == "上周"
    assert len(await repo.list_memory_episodes(user_id, pet_id)) == 1

    # 同一 source_message_id、不同 kind：是两条独立的情景（新幂等键含 kind）
    other_kind = await repo.add_memory_episode(
        MemoryEpisode(
            id="",
            user_id=user_id,
            pet_id=pet_id,
            session_id="11",
            source_message_id=source_id,
            kind="nails",
            summary="还剪了指甲",
            occurred_at="2026-11-12 00:00:00",
        )
    )
    assert other_kind.id and other_kind.id != first.id
    assert other_kind.kind == "nails"

    # 同消息同 kind 再写一次仍命中已有行（nails 维度也幂等）
    again = await repo.add_memory_episode(
        MemoryEpisode(
            id="",
            user_id=user_id,
            pet_id=pet_id,
            source_message_id=source_id,
            kind="nails",
            summary="还剪了指甲",
            occurred_at="2026-11-12 00:00:00",
        )
    )
    assert again.id == other_kind.id

    # 同消息同 kind 的下一次发生带 source_index=1：是新行，不再被同 kind 去重吃掉。
    repeated_bath = await repo.add_memory_episode(
        MemoryEpisode(
            id="",
            user_id=user_id,
            pet_id=pet_id,
            session_id="11",
            source_message_id=source_id,
            kind="bath",
            source_index=1,
            summary="今天又给豆豆洗澡了",
            occurred_at="2026-11-13 00:00:00",
        )
    )
    assert repeated_bath.id and repeated_bath.id != first.id
    assert repeated_bath.source_index == 1
    assert repeated_bath.occurred_at == "2026-11-13 00:00:00"

    # 四元组（含 source_index）才幂等：index=1 重放返回同一条，不新增。
    repeated_again = await repo.add_memory_episode(
        MemoryEpisode(
            id="",
            user_id=user_id,
            pet_id=pet_id,
            source_message_id=source_id,
            kind="bath",
            source_index=1,
            summary="内容不同也不会覆盖已有行",
            occurred_at="2026-11-13 00:00:00",
        )
    )
    assert repeated_again.id == repeated_bath.id
    assert repeated_again.source_index == 1
    assert repeated_again.summary == "今天又给豆豆洗澡了"

    listed = await repo.list_memory_episodes(user_id, pet_id)
    assert len(listed) == 3
    assert {(episode.kind, episode.source_index) for episode in listed} == {
        ("bath", 0),
        ("bath", 1),
        ("nails", 0),
    }
    assert all(episode.source_message_id == source_id for episode in listed)

    assert await repo.delete_memory_episode(user_id, pet_id, first.id) is True
    remaining = await repo.list_memory_episodes(user_id, pet_id)
    assert {(episode.kind, episode.source_index) for episode in remaining} == {
        ("bath", 1),
        ("nails", 0),
    }
    assert await repo.delete_memory_episode(user_id, pet_id, repeated_bath.id) is True
    assert await repo.delete_memory_episode(user_id, pet_id, other_kind.id) is True
    assert await repo.list_memory_episodes(user_id, pet_id) == []
    # 非数字 id 不能把 MySQL 仓储冒成 ValueError；两种仓储都只返回 False（路由 404）。
    assert await repo.delete_memory_episode(user_id, pet_id, "not-a-number") is False


async def test_memory_episode_same_source_is_isolated_by_user(repo: AgentRepository) -> None:
    from app.domain.models import MemoryEpisode

    user_a, user_b = _unique_id(12), _unique_id(13)
    pet_id = _unique_id(14)
    source_id = _unique_id(15)
    mine = await repo.add_memory_episode(
        MemoryEpisode(
            id="",
            user_id=user_a,
            pet_id=pet_id,
            source_message_id=source_id,
            kind="bath",
            summary="我的洗澡",
            occurred_at="2026-11-12 00:00:00",
        )
    )
    other_user = await repo.add_memory_episode(
        MemoryEpisode(
            id="",
            user_id=user_b,
            pet_id=pet_id,
            source_message_id=source_id,
            kind="bath",
            summary="别人的洗澡",
            occurred_at="2026-11-13 00:00:00",
        )
    )
    # 唯一键带 user_id：不同用户撞同一个 source_message_id / kind 仍是两行，互不可见。
    assert other_user.id and other_user.id != mine.id
    assert [episode.summary for episode in await repo.list_memory_episodes(user_a, pet_id)] == [
        "我的洗澡"
    ]
    assert [episode.summary for episode in await repo.list_memory_episodes(user_b, pet_id)] == [
        "别人的洗澡"
    ]
    again = await repo.add_memory_episode(
        MemoryEpisode(
            id="",
            user_id=user_a,
            pet_id=pet_id,
            source_message_id=source_id,
            kind="bath",
            summary="我的洗澡",
            occurred_at="2026-11-12 00:00:00",
        )
    )
    assert again.id == mine.id
    assert len(await repo.list_memory_episodes(user_a, pet_id)) == 1
    assert await repo.delete_memory_episode(user_a, pet_id, mine.id) is True
    assert len(await repo.list_memory_episodes(user_b, pet_id)) == 1
    assert await repo.delete_memory_episode(user_b, pet_id, other_user.id) is True


async def test_memory_episode_is_scoped_and_deletable(repo: AgentRepository) -> None:
    from app.domain.models import MemoryEpisode

    user_a, user_b = _unique_id(4), _unique_id(5)
    pet_a, pet_b = _unique_id(6), _unique_id(7)
    mine = await repo.add_memory_episode(
        MemoryEpisode(
            id="",
            user_id=user_a,
            pet_id=pet_a,
            source_message_id=_unique_id(8),
            kind="bath",
            summary="洗澡",
            occurred_at="2026-11-12 00:00:00",
        )
    )
    other_pet = await repo.add_memory_episode(
        MemoryEpisode(
            id="",
            user_id=user_a,
            pet_id=pet_b,
            source_message_id=_unique_id(9),
            kind="bath",
            summary="别的宠物",
            occurred_at="2026-11-13 00:00:00",
        )
    )
    other_user = await repo.add_memory_episode(
        MemoryEpisode(
            id="",
            user_id=user_b,
            pet_id=pet_a,
            source_message_id=_unique_id(10),
            kind="bath",
            summary="别的用户",
            occurred_at="2026-11-14 00:00:00",
        )
    )

    listed = await repo.list_memory_episodes(user_a, pet_a)
    assert [episode.summary for episode in listed] == ["洗澡"]
    assert await repo.delete_memory_episode(user_b, pet_a, mine.id) is False
    assert await repo.delete_memory_episode(user_a, pet_b, mine.id) is False
    assert await repo.delete_memory_episode(user_a, pet_a, mine.id) is True
    assert await repo.delete_memory_episode(user_a, pet_a, mine.id) is False
    assert await repo.list_memory_episodes(user_a, pet_a) == []
    assert await repo.delete_memory_episode(user_a, pet_b, other_pet.id) is True
    assert await repo.delete_memory_episode(user_b, pet_a, other_user.id) is True


async def test_memory_episode_without_source_is_not_deduped(repo: AgentRepository) -> None:
    from app.domain.models import MemoryEpisode

    user_id = _unique_id(11)
    episodes = []
    for summary in ("第一次", "第二次"):
        episodes.append(
            await repo.add_memory_episode(
                MemoryEpisode(
                    id="",
                    user_id=user_id,
                    pet_id=None,
                    source_message_id=None,
                    kind="vet",
                    summary=summary,
                    occurred_at="2026-11-12 00:00:00",
                )
            )
        )
    assert len(await repo.list_memory_episodes(user_id, None)) == 2
    for episode in episodes:
        assert await repo.delete_memory_episode(user_id, None, episode.id) is True


# ------------------------------------------- limit=None 全量导出契约（内存 / MySQL 同一套断言）
# 导出接口要把某个范围的全部事实/往事交出去：limit=None 不截断、limit<=0 仍是空；
# 不传 limit 时旧的默认值（事实 10、往事 50）必须原样保留。


async def test_memory_fact_limit_none_returns_all_and_non_positive_empty(
    repo: AgentRepository,
) -> None:
    from app.domain.models import MemoryFact

    user_id, pet_id = _unique_id(51), _unique_id(52)
    other_user, other_pet = _unique_id(53), _unique_id(54)
    total = 12  # 大于缺省 limit=10，缺省仍须只回 10 条
    for index in range(total):
        await repo.upsert_memory_fact(
            MemoryFact(
                id="",
                user_id=user_id,
                pet_id=pet_id,
                key=f"limit_fact_{index:02d}",
                value=f"值 {index}",
                confidence=round(0.50 + index / 100, 2),
            )
        )
    # 诱饵：置信度更高；如果 limit=None 顺手丢了范围过滤，就会排在最前面露馅。
    await repo.upsert_memory_fact(
        MemoryFact(
            id="", user_id=user_id, pet_id=other_pet, key="decoy_scope", value="别的范围",
            confidence=0.99,
        )
    )
    await repo.upsert_memory_fact(
        MemoryFact(
            id="", user_id=other_user, pet_id=pet_id, key="decoy_user", value="别的用户",
            confidence=0.99,
        )
    )

    all_facts = await repo.list_memory_facts(user_id, pet_id, limit=None)
    assert len(all_facts) == total
    assert [f.key for f in all_facts] == [
        f"limit_fact_{index:02d}" for index in range(total - 1, -1, -1)
    ]
    assert all(f.user_id == user_id and f.pet_id == pet_id for f in all_facts)
    assert not any(f.key.startswith("decoy_") for f in all_facts)

    # 缺省行为不变：仍是最多 10 条，且是同一排序下的前 10 条。
    default = await repo.list_memory_facts(user_id, pet_id)
    assert len(default) == 10
    assert [f.key for f in default] == [f.key for f in all_facts[:10]]
    assert [f.key for f in default] == [
        f"limit_fact_{index:02d}" for index in range(total - 1, 1, -1)
    ]

    # 正数 limit 仍生效（含大于总数的值）。
    assert [f.key for f in await repo.list_memory_facts(user_id, pet_id, limit=3)] == [
        "limit_fact_11",
        "limit_fact_10",
        "limit_fact_09",
    ]
    assert len(await repo.list_memory_facts(user_id, pet_id, limit=100)) == total
    # limit<=0 不是"不截断"，而是空列表。
    assert await repo.list_memory_facts(user_id, pet_id, limit=0) == []
    assert await repo.list_memory_facts(user_id, pet_id, limit=-1) == []
    # limit=None 也不会把空范围变成报错。
    assert await repo.list_memory_facts(_unique_id(55), pet_id, limit=None) == []


async def test_memory_episode_limit_none_returns_all_and_non_positive_empty(
    repo: AgentRepository,
) -> None:
    from app.domain.models import MemoryEpisode

    user_id, pet_id = _unique_id(61), _unique_id(62)
    other_user, other_pet = _unique_id(63), _unique_id(64)
    total = 55  # 大于缺省 limit=50，缺省仍须只回 50 条
    for index in range(total):
        await repo.add_memory_episode(
            MemoryEpisode(
                id="",
                user_id=user_id,
                pet_id=pet_id,
                source_message_id=_unique_id(1000 + index),
                kind="bath",
                summary=f"契约往事 {index}",
                # 发生时间唯一（11-12 → 11-14），排序不靠时钟或平局规则。
                occurred_at=f"2026-11-{12 + index // 24:02d} {index % 24:02d}:00:00",
            )
        )
    # 诱饵：发生时间更新、置信度无关；如果 limit=None 丢了范围过滤会排到最前面。
    await repo.add_memory_episode(
        MemoryEpisode(
            id="",
            user_id=user_id,
            pet_id=other_pet,
            source_message_id=_unique_id(2000),
            kind="bath",
            summary="别处往事",
            occurred_at="2026-12-01 00:00:00",
        )
    )
    await repo.add_memory_episode(
        MemoryEpisode(
            id="",
            user_id=other_user,
            pet_id=pet_id,
            source_message_id=_unique_id(2001),
            kind="bath",
            summary="别人往事",
            occurred_at="2026-12-02 00:00:00",
        )
    )

    all_episodes = await repo.list_memory_episodes(user_id, pet_id, limit=None)
    assert len(all_episodes) == total
    assert [e.summary for e in all_episodes] == [
        f"契约往事 {index}" for index in range(total - 1, -1, -1)
    ]
    assert all(e.user_id == user_id and e.pet_id == pet_id for e in all_episodes)
    assert not any("别" in e.summary for e in all_episodes)

    # 缺省行为不变：仍是按发生时间倒序的前 50 条（恰为全量结果的前缀）。
    default = await repo.list_memory_episodes(user_id, pet_id)
    assert len(default) == 50
    assert [e.id for e in default] == [e.id for e in all_episodes[:50]]
    assert default[0].summary == "契约往事 54"
    assert default[-1].summary == "契约往事 5"

    # 正数 limit 仍生效（含大于总数的值）。
    assert [e.summary for e in await repo.list_memory_episodes(user_id, pet_id, limit=3)] == [
        "契约往事 54",
        "契约往事 53",
        "契约往事 52",
    ]
    assert len(await repo.list_memory_episodes(user_id, pet_id, limit=500)) == total
    # limit<=0 不是"不截断"，而是空列表。
    assert await repo.list_memory_episodes(user_id, pet_id, limit=0) == []
    assert await repo.list_memory_episodes(user_id, pet_id, limit=-1) == []
    # limit=None 也不会把空范围变成报错。
    assert await repo.list_memory_episodes(_unique_id(65), pet_id, limit=None) == []


# ---------------------------------------------------------------- S1.73 输入边界 / error_code / limit 契约

_NON_NUMERIC_SESSION_IDS = (
    "abc",
    "123abc",
    "12.5",
    " 123",
    "123 ",
    "00123",
    "+123",
    "-1",
    "0",
    "１２３",
    "١٢٣",
    "9223372036854775808",
    "9" * 40,
)


async def test_list_sessions_query_is_literal_substring(repo: AgentRepository) -> None:
    """q 是字面大小写不敏感子串：% _ ! \\ 都不能当通配/转义生效（memory 与 MySQL 同一语义）。"""
    uid = _unique_id(70)
    other = _unique_id(79)
    tag = f"S{_RUN_SEQ % 100_000_000}"
    titles = {
        "percent": f"{tag} 100% 纯肉",
        "plain": f"{tag} 1000 纯肉",
        "underscore": f"{tag} a_b 测试",
        "plain_x": f"{tag} axb 测试",
        "bang": f"{tag} 猫!重要",
        "bang2": f"{tag} 惊叹!!双",
        "plain_bang": f"{tag} 猫重要",
        "backslash": f"{tag} Back\\slash",
        "plain_bs": f"{tag} Backslash",
        "mixed": f"{tag} 混合%_结束",
        "mixed_decoy": f"{tag} 混合%X_结束",
        "case_cn": f"{tag} CASE Mixed 中文",
    }
    for title in titles.values():
        session = await repo.get_or_create_session(None, uid, None, "app", title)
        assert session.id
    other_session = await repo.get_or_create_session(
        None, other, None, "app", f"{tag} 别人的 100% 纯肉"
    )

    async def query_titles(keyword: str | None) -> set[str]:
        total, items = await repo.list_sessions(page=1, page_size=50, user_id=uid, query=keyword)
        assert total == len(items)
        return {item.title for item in items}

    # 通配符必须按字面命中：q=% 只匹配含 % 的标题，不会把所有标题都捞出来。
    assert await query_titles("%") == {titles["percent"], titles["mixed"], titles["mixed_decoy"]}
    assert await query_titles("_") == {titles["underscore"], titles["mixed"], titles["mixed_decoy"]}
    assert await query_titles("%_") == {titles["mixed"]}
    assert await query_titles("!") == {titles["bang"], titles["bang2"]}
    assert await query_titles("!!") == {titles["bang2"]}
    assert await query_titles("\\") == {titles["backslash"]}
    assert await query_titles("a_b") == {titles["underscore"]}
    assert await query_titles("100%") == {titles["percent"]}

    # ASCII 大小写不敏感；中文按原样子串；首尾空白先 strip；纯空白等价不筛。
    assert await query_titles("case mixed") == {titles["case_cn"]}
    assert await query_titles("中文") == {titles["case_cn"]}
    assert await query_titles("纯肉") == {titles["percent"], titles["plain"]}
    assert await query_titles("  猫!重要  ") == {titles["bang"]}
    assert await query_titles("  混合%_结束  ") == {titles["mixed"]}
    assert await query_titles("   ") == set(titles.values())
    assert await query_titles("") == set(titles.values())
    assert await query_titles(None) == set(titles.values())
    assert await query_titles("不存在的关键词") == set()

    # 别人的同关键词会话不能混进来。
    other_total, other_items = await repo.list_sessions(
        page=1, page_size=50, user_id=other, query="纯肉"
    )
    assert other_total == 1
    assert [item.id for item in other_items] == [other_session.id]


async def test_list_sessions_user_filter_and_optional_query(repo: AgentRepository) -> None:
    uid = _unique_id(71)
    other = _unique_id(72)
    tag = f"F{_RUN_SEQ % 100_000_000}"
    first = await repo.get_or_create_session(None, uid, None, "app", f"{tag} 筛选甲")
    second = await repo.get_or_create_session(None, uid, None, "app", f"{tag} 筛选乙")
    other_session = await repo.get_or_create_session(None, other, None, "app", f"{tag} 别人的")

    # 规范十进制 user_id 过滤正常，别的用户不混入。
    total, items = await repo.list_sessions(page=1, page_size=50, user_id=uid)
    assert total == 2
    assert {item.id for item in items} == {first.id, second.id}
    assert all(item.user_id == uid for item in items)
    assert other_session.id not in {item.id for item in items}

    # q 缺省/空串/纯空白：等价不筛（仍按 user_id 过滤）。
    for blank in (None, "", "   ", "\t  "):
        total, items = await repo.list_sessions(page=1, page_size=50, user_id=uid, query=blank)
        assert total == 2, blank
        assert {item.id for item in items} == {first.id, second.id}, blank

    # 分页与总数不受 query 默认值影响。
    total, page_two = await repo.list_sessions(page=2, page_size=1, user_id=uid)
    assert total == 2
    assert len(page_two) == 1
    assert page_two[0].id in {first.id, second.id}


async def test_list_sessions_query_unicode_casefold_is_deterministic(
    repo: AgentRepository,
) -> None:
    """S1.75：极端 Unicode 标题检索在 memory 与 MySQL 上必须一致。

    规则：先 NFC，再 casefold（ß/ẞ→ss、终 sigma ς→σ、连字 ﬁ→fi）；**不做** NFKC
    （全角 ＡＢＣ ≠ 半角 abc），也**不去音调**（café ≠ cafe）。期望值手写字面量，
    不复用被测实现，避免「同实现自证」。
    """
    uid = _unique_id(80)
    other = _unique_id(81)
    tag = f"U{_RUN_SEQ % 100_000_000}"
    titles = {
        "strasse_cap": f"{tag} Straße 猫",
        "strasse_upper": f"{tag} STRASSE 狗",
        "sigma_upper": f"{tag} ΟΣ 希腊",
        "sigma_lower": f"{tag} ος 小写",
        "istanbul_dotted": f"{tag} İstanbul 土耳其",
        "istanbul_plain": f"{tag} istanbul 城市",
        "fullwidth": f"{tag} ＡＢＣ 全角",
        "ascii_abc": f"{tag} abc 半角",
        "cafe_nfc": f"{tag} café 组合",
        "cafe_nfd": f"{tag} cafe\u0301 分解",
        "fi_ligature": f"{tag} ﬁle 连字",
        "file_upper": f"{tag} FILE 大写",
        "sharp_s_upper": f"{tag} ẞ 大写",
        "dotless_i": f"{tag} ı 无点",
        "emoji": f"{tag} 🐾 猫猫",
    }
    seeded: dict[str, str] = {}
    for name, title in titles.items():
        seeded[name] = (await repo.get_or_create_session(None, uid, None, "app", title)).id
    other_session = (
        await repo.get_or_create_session(None, other, None, "app", f"{tag} StrAße 别人的")
    ).id

    async def query_ids(keyword: str | None) -> set[str]:
        total, items = await repo.list_sessions(page=1, page_size=50, user_id=uid, query=keyword)
        assert total == len(items), keyword
        return {item.id for item in items}

    def expected(*names: str) -> set[str]:
        return {seeded[name] for name in names}

    all_ids = set(seeded.values())
    cases: tuple[tuple[str | None, set[str]], ...] = (
        # ß / ẞ / ss 的 casefold 折叠，以及首尾空白先 strip。
        ("STRASSE", expected("strasse_cap", "strasse_upper")),
        ("straße", expected("strasse_cap", "strasse_upper")),
        ("Straße", expected("strasse_cap", "strasse_upper")),
        ("  STRASSE  ", expected("strasse_cap", "strasse_upper")),
        ("ß", expected("strasse_cap", "strasse_upper", "sharp_s_upper")),
        ("ẞ", expected("strasse_cap", "strasse_upper", "sharp_s_upper")),
        ("ss", expected("strasse_cap", "strasse_upper", "sharp_s_upper")),
        ("SS", expected("strasse_cap", "strasse_upper", "sharp_s_upper")),
        # 希腊终 sigma：ΟΣ / ος / ς / σ 全部折叠成 οσ。
        ("ΟΣ", expected("sigma_upper", "sigma_lower")),
        ("ος", expected("sigma_upper", "sigma_lower")),
        ("ς", expected("sigma_upper", "sigma_lower")),
        ("σ", expected("sigma_upper", "sigma_lower")),
        ("Σ", expected("sigma_upper", "sigma_lower")),
        # 带点 İ 折叠成 i + U+0307：与纯 ASCII istanbul 互不命中。
        ("İstanbul", expected("istanbul_dotted")),
        ("İSTANBUL", expected("istanbul_dotted")),
        ("istanbul", expected("istanbul_plain")),
        ("ISTANBUL", expected("istanbul_plain")),
        ("ı", expected("dotless_i")),
        # 不做 NFKC：全角 ＡＢＣ 折叠成全角 ａｂｃ，与半角 abc 互不命中。
        ("ＡＢＣ", expected("fullwidth")),
        ("ａｂｃ", expected("fullwidth")),
        ("abc", expected("ascii_abc")),
        ("ABC", expected("ascii_abc")),
        # 不做去音调：café 命中预组合与 e+U+0301 分解两种拼写，cafe 不命中。
        ("café", expected("cafe_nfc", "cafe_nfd")),
        ("CAFÉ", expected("cafe_nfc", "cafe_nfd")),
        ("cafe\u0301", expected("cafe_nfc", "cafe_nfd")),
        ("cafe", set()),
        # 连字 ﬁ 折叠成 fi：ﬁle / FILE / file 都能命中两种拼写。
        ("ﬁle", expected("fi_ligature", "file_upper")),
        ("FILE", expected("fi_ligature", "file_upper")),
        ("file", expected("fi_ligature", "file_upper")),
        # 中文与 emoji 按原样子串匹配。
        ("🐾 猫猫", expected("emoji")),
        ("猫猫", expected("emoji")),
        ("🐾", expected("emoji")),
        # NBSP / 全角空格同样被 strip；纯空白等价不筛。
        ("\u00a0ΟΣ\u3000", expected("sigma_upper", "sigma_lower")),
        ("   \u00a0\t", all_ids),
        ("", all_ids),
        ("   ", all_ids),
        (None, all_ids),
        # 不存在的关键词；以及 LIKE 通配符在卸载 LIKE 后仍按字面处理。
        ("不存在的关键词", set()),
        ("%", set()),
        ("_", set()),
        ("\\", set()),
    )
    for keyword, want in cases:
        assert await query_ids(keyword) == want, repr(keyword)

    # 过滤后分页：先筛后切页，total 是过滤后的总数；顺序沿用 (last_message_time, id) 降序。
    total, page_one = await repo.list_sessions(page=1, page_size=2, user_id=uid, query="ss")
    assert total == 3
    assert [item.id for item in page_one] == [
        seeded["sharp_s_upper"],
        seeded["strasse_upper"],
    ]
    total_two, page_two = await repo.list_sessions(page=2, page_size=2, user_id=uid, query="ss")
    assert total_two == 3
    assert [item.id for item in page_two] == [seeded["strasse_cap"]]
    total_three, page_three = await repo.list_sessions(
        page=3, page_size=2, user_id=uid, query="ss"
    )
    assert total_three == 3
    assert page_three == []

    # 别人的 ß 标题不会被当前用户的 q 混入，但会出现在对方自己的筛选里。
    assert other_session not in await query_ids("STRASSE")
    other_total, other_items = await repo.list_sessions(
        page=1, page_size=50, user_id=other, query="STRASSE"
    )
    assert other_total == 1
    assert [item.id for item in other_items] == [other_session]


async def test_non_numeric_session_ids_are_treated_as_missing(repo: AgentRepository) -> None:
    """路径/入参里的非规范 session_id 一律按「查无此会话」处理，不得抛 ValueError 变成 500。"""
    user_id = _unique_id(73)
    for raw in _NON_NUMERIC_SESSION_IDS:
        assert await repo.get_session(raw, user_id) is None, raw
        assert await repo.get_session_any(raw) is None, raw
        assert await repo.list_messages(raw) == [], raw
        assert await repo.list_messages(raw, 0) == [], raw
        assert await repo.list_messages(raw, -1) == [], raw
        assert await repo.list_runs(raw) == [], raw
        assert await repo.history(raw, 20) == [], raw
        assert await repo.history(raw, 0) == [], raw
        assert await repo.delete_memory_episode(user_id, None, raw) is False, raw


async def test_list_messages_limit_zero_negative_and_tail(repo: AgentRepository) -> None:
    sid = await _session(repo, user_id=_unique_id(74))
    contents = [f"消息 {index}" for index in range(1, 5)]
    for content in contents:
        await repo.add_message(Message(id="", session_id=sid, role=Role.USER, content=content))

    # limit<=0 立即返回空，与 history 的既有语义对齐。
    assert await repo.list_messages(sid, 0) == []
    assert await repo.list_messages(sid, -1) == []
    # 正数 limit 仍取「最近的 limit 条」，按时间从旧到新返回。
    assert [m.content for m in await repo.list_messages(sid, 2)] == contents[-2:]
    assert [m.content for m in await repo.list_messages(sid, 10)] == contents
    assert [m.content for m in await repo.list_messages(sid)] == contents

    # 不存在的会话（数字/非数字）都是空列表，不抛错。
    missing = _unique_id(75)
    assert await repo.list_messages(missing, 2) == []
    assert await repo.list_messages(missing, 0) == []
    assert await repo.list_messages(missing, -5) == []


async def test_list_runs_exposes_error_code_for_terminal_states(repo: AgentRepository) -> None:
    sid = await _session(repo, user_id=_unique_id(76))

    async def start_run() -> Run:
        return await repo.start_run(
            Run(
                id="",
                session_id=sid,
                user_message_id="",
                route=Route.L1,
                intent=Intent.CHAT,
                model="m",
            )
        )

    running = await start_run()
    succeeded = await start_run()
    await repo.finish_run(succeeded.id, RunStatus.SUCCEEDED, Usage(3, 5), 120)

    failed = await start_run()
    await repo.add_steps(
        failed.id,
        [
            Step(0, StepKind.ROUTE, "classify"),
            Step(
                seq=0,
                kind=StepKind.LLM,
                name="generate",
                status=StepStatus.ERROR,
                latency_ms=42,
                error="模型超时",
            ),
        ],
    )
    await repo.finish_run(
        failed.id, RunStatus.FAILED, Usage(10, 0), 50, "模型超时", error_code="model_error"
    )

    cancelled = await start_run()
    await repo.finish_run(
        cancelled.id,
        RunStatus.CANCELLED,
        Usage(),
        9000,
        "巡检超时",
        error_code="run_timeout",
    )

    runs = {run.id: run for run in await repo.list_runs(sid)}
    assert set(runs) == {running.id, succeeded.id, failed.id, cancelled.id}

    # failed：error 文案与机器可读 error_code 都落库，步骤轨迹保持完整。
    assert runs[failed.id].status is RunStatus.FAILED
    assert runs[failed.id].error == "模型超时"
    assert runs[failed.id].error_code == "model_error"
    assert runs[failed.id].prompt_tokens == 10
    assert [step.seq for step in runs[failed.id].steps] == [1, 2]
    assert runs[failed.id].steps[1].status is StepStatus.ERROR
    assert runs[failed.id].steps[1].error == "模型超时"

    # cancelled（巡检收敛）：error_code 同样可读。
    assert runs[cancelled.id].status is RunStatus.CANCELLED
    assert runs[cancelled.id].error == "巡检超时"
    assert runs[cancelled.id].error_code == "run_timeout"

    # succeeded：没有错误码，存的是 null 而不是缺字段。
    assert runs[succeeded.id].status is RunStatus.SUCCEEDED
    assert runs[succeeded.id].error is None
    assert runs[succeeded.id].error_code is None
    assert runs[succeeded.id].prompt_tokens == 3
    assert runs[succeeded.id].completion_tokens == 5
    assert runs[succeeded.id].steps == []

    # 仍在 running / 尚未写过 error_code 的行：读取为 null。
    assert runs[running.id].status is RunStatus.RUNNING
    assert runs[running.id].error_code is None

    # 内存版旧记录可能根本没有 error_code 键：必须 .get 兜底为 None，且不影响其它 run。
    if isinstance(repo, InMemoryRepository):
        repo._runs[succeeded.id].pop("error_code", None)
        assert repo._runs[failed.id]["error_code"] == "model_error"
        reloaded = {run.id: run for run in await repo.list_runs(sid)}
        assert reloaded[succeeded.id].error_code is None
        assert reloaded[failed.id].error_code == "model_error"
        assert reloaded[cancelled.id].error_code == "run_timeout"


async def test_acquire_session_reports_created_and_rejects_noncanonical(
    repo: AgentRepository,
) -> None:
    """S1.74：只有本次新建才返回 created=True；非规范 id 按「未指定」新建数字会话。"""
    user_id = _unique_id(80)
    session, created = await repo.acquire_session(None, user_id, None, "app", "首次")
    assert created is True
    assert session.id.isascii() and session.id.isdigit()

    same, created_again = await repo.acquire_session(
        session.id, user_id, None, "app", "忽略"
    )
    assert created_again is False
    assert same.id == session.id

    # 00123 不是规范主键：不能复用/误查已有会话，更不能把它当主键直接插入。
    legacy, legacy_created = await repo.acquire_session(
        "00123", user_id, None, "app", "旧格式"
    )
    assert legacy_created is True
    assert legacy.id != "00123"
    assert legacy.id != session.id
    assert legacy.id.isascii() and legacy.id.isdigit()
    assert await repo.get_session("00123", user_id) is None

    with pytest.raises(Forbidden):
        await repo.acquire_session(session.id, _unique_id(81), None, "app", "冒名")


async def test_discard_session_if_empty_respects_owner_and_messages(
    repo: AgentRepository,
) -> None:
    user_id = _unique_id(82)
    empty, _ = await repo.acquire_session(None, user_id, None, "app", "空会话")

    # 别人的会话不能删，也不能因为传错 user_id 产生任何副作用。
    assert await repo.discard_session_if_empty(empty.id, _unique_id(83)) is False
    assert await repo.get_session(empty.id, user_id) is not None

    assert await repo.discard_session_if_empty("00123", user_id) is False
    assert await repo.discard_session_if_empty(empty.id, user_id) is True
    assert await repo.get_session(empty.id, user_id) is None
    assert await repo.discard_session_if_empty(empty.id, user_id) is False

    non_empty, _ = await repo.acquire_session(None, user_id, None, "app", "已有消息")
    await repo.add_message(
        Message(id="", session_id=non_empty.id, role=Role.USER, content="别删我")
    )
    assert await repo.discard_session_if_empty(non_empty.id, user_id) is False
    kept = await repo.get_session(non_empty.id, user_id)
    assert kept is not None and kept.message_count == 1


async def test_start_run_with_message_is_atomic_under_idempotency(
    repo: AgentRepository,
) -> None:
    """S1.74：首条用户消息、会话计数、run 与幂等键同一个事务；败者不增消息。"""
    user_id = _unique_id(84)
    key = f"idem-{user_id}"
    session_obj, _ = await repo.acquire_session(None, user_id, None, "app", "原子落库")
    sid = session_obj.id

    def make_msg(text: str, session_id: str) -> Message:
        return Message(id="", session_id=session_id, role=Role.USER, content=text)

    def make_run(session_id: str) -> Run:
        return Run(
            id="",
            session_id=session_id,
            user_id=user_id,
            user_message_id="",
            route=Route.L1,
            intent=Intent.CHAT,
            model="scripted",
            idempotency_key=key,
        )

    first = await repo.start_run_with_message(make_msg("只应出现一次", sid), make_run(sid))
    assert first.created is True
    assert first.user_message is not None
    assert first.user_message.id
    assert first.run.user_message_id == first.user_message.id
    assert first.run.id

    messages = await repo.list_messages(sid)
    assert [(m.role, m.content) for m in messages] == [(Role.USER, "只应出现一次")]
    session = await repo.get_session(sid, user_id)
    assert session is not None and session.message_count == 1
    assert await repo.find_run_by_idempotency(user_id, key) is not None
    assert await repo.find_run_by_idempotency(user_id, key) == first.run
    assert await repo.history(sid, 10) == [{"role": "user", "content": "只应出现一次"}]

    # 同会话重复：返回旧 run，不写第二条用户消息、不重复计数。
    second = await repo.start_run_with_message(make_msg("重复消息", sid), make_run(sid))
    assert second.created is False
    assert second.user_message is None
    assert second.run.id == first.run.id
    assert [m.content for m in await repo.list_messages(sid)] == ["只应出现一次"]
    session = await repo.get_session(sid, user_id)
    assert session is not None and session.message_count == 1
    assert len(await repo.list_runs(sid)) == 1

    # 换了新会话但同一个幂等键：败者的会话保持 0 消息、0 run，可回收。
    session_obj2, _ = await repo.acquire_session(None, user_id, None, "app", "败者会话")
    sid2 = session_obj2.id
    third = await repo.start_run_with_message(make_msg("第三人", sid2), make_run(sid2))
    assert third.created is False
    assert third.run.id == first.run.id
    assert await repo.list_messages(sid2) == []
    assert await repo.list_runs(sid2) == []
    loser = await repo.get_session(sid2, user_id)
    assert loser is not None and loser.message_count == 0
    assert await repo.discard_session_if_empty(sid2, user_id) is True


async def test_start_run_with_message_concurrent_same_session_one_winner(
    repo: AgentRepository,
) -> None:
    """并发同 key 同会话：唯一键兜底，只落一条用户消息、一个 run、计数 +1。"""
    user_id = _unique_id(85)
    key = f"race-same-{user_id}"
    session_obj, _ = await repo.acquire_session(None, user_id, None, "app", "并发同会话")
    sid = session_obj.id

    async def attempt(text: str) -> RunStart:
        return await repo.start_run_with_message(
            Message(id="", session_id=sid, role=Role.USER, content=text),
            Run(
                id="",
                session_id=sid,
                user_id=user_id,
                user_message_id="",
                route=Route.L1,
                intent=Intent.CHAT,
                model="scripted",
                idempotency_key=key,
            ),
        )

    results = await asyncio.gather(attempt("并发甲"), attempt("并发乙"))
    winners = [r for r in results if r.created]
    losers = [r for r in results if not r.created]
    assert len(winners) == 1 and len(losers) == 1
    assert losers[0].user_message is None
    assert winners[0].run.id == losers[0].run.id

    messages = await repo.list_messages(sid)
    assert len(messages) == 1
    assert messages[0].content in {"并发甲", "并发乙"}
    session = await repo.get_session(sid, user_id)
    assert session is not None and session.message_count == 1
    assert len(await repo.list_runs(sid)) == 1


async def test_start_run_with_message_concurrent_cross_session_rolls_back_loser(
    repo: AgentRepository,
) -> None:
    """并发同 key 跨会话：败者事务整体回滚，自己的会话不留消息/计数/run。"""
    user_id = _unique_id(86)
    key = f"race-cross-{user_id}"
    session_a, _ = await repo.acquire_session(None, user_id, None, "app", "并发 A")
    session_b, _ = await repo.acquire_session(None, user_id, None, "app", "并发 B")
    sid_a, sid_b = session_a.id, session_b.id

    async def attempt(session_id: str, text: str) -> RunStart:
        return await repo.start_run_with_message(
            Message(id="", session_id=session_id, role=Role.USER, content=text),
            Run(
                id="",
                session_id=session_id,
                user_id=user_id,
                user_message_id="",
                route=Route.L1,
                intent=Intent.CHAT,
                model="scripted",
                idempotency_key=key,
            ),
        )

    results = await asyncio.gather(attempt(sid_a, "甲会话"), attempt(sid_b, "乙会话"))
    winners = [r for r in results if r.created]
    losers = [r for r in results if not r.created]
    assert len(winners) == 1 and len(losers) == 1

    winner_session = winners[0].run.session_id
    loser_session = sid_b if winner_session == sid_a else sid_a
    assert winner_session in {sid_a, sid_b}

    winner_msgs = await repo.list_messages(winner_session)
    assert len(winner_msgs) == 1
    assert len(await repo.list_runs(winner_session)) == 1
    winner_obj = await repo.get_session(winner_session, user_id)
    assert winner_obj is not None and winner_obj.message_count == 1

    assert await repo.list_messages(loser_session) == []
    assert await repo.list_runs(loser_session) == []
    loser_obj = await repo.get_session(loser_session, user_id)
    assert loser_obj is not None and loser_obj.message_count == 0
    assert await repo.discard_session_if_empty(loser_session, user_id) is True
