"""S1.76 边界补漏：运行 id / 情景 id 规范主键与长期事实键一致性。

审计确认三处 memory / MySQL 契约分叉（或 500）：
1. `GET /agent/runs/{run_id}/events?follow=1`：MySQL 仓储 `int(run_id)` 既会 500，
   又把 `+id`、`0id`、`id ` 等宽松归一后当成同一条 run。
2. `DELETE /agent/memory/me/episodes/{episode_id}`：MySQL 仓储 `int()` 宽松归一，
   `0<id>` 会误删规范行。
3. 事实键 `key`：MySQL 的 `utf8mb4_unicode_ci` 会把 `Allergy` / `allergy ` / `ällergy`
   折成 `allergy`，删除/回查时命中规范行；列表排序 `_` 与 `-` 权重也与 memory 不同。

S1.76 统一契约：主键只认规范正 BIGINT（`canonical_primary_id`）；事实键只认
`[a-z][a-z0-9_.-]{0,63}`（`canonical_fact_key` / `require_fact_key`）；memory 与 MySQL
共用 `sort_memory_facts`。memory 常驻；设置 `PET_AGENT_TEST_MYSQL_DSN` 后同一批仓储/HTTP
用例自动在真 MySQL 上再跑一遍。
"""

from __future__ import annotations

import asyncio
import os
import time
from collections.abc import AsyncIterator, Callable
from itertools import count
from typing import Any
from urllib.parse import quote

import httpx
import pytest
from conftest import make_http, make_settings, parse_sse

from app.api import create_app
from app.core.ids import new_id
from app.domain.models import MemoryEpisode, MemoryFact
from app.llm import ScriptedModel
from app.storage import AgentRepository, InMemoryRepository, MySqlRepository
from app.storage.base import (
    MAX_FACT_KEY_LENGTH,
    MAX_SESSION_ID,
    canonical_fact_key,
    canonical_primary_id,
    canonical_session_id,
    require_fact_key,
    sort_memory_facts,
)

_MYSQL_DSN = os.environ.get("PET_AGENT_TEST_MYSQL_DSN", "")
_FACTORIES: list[tuple[str, Callable[[], AgentRepository]]] = [("memory", InMemoryRepository)]
if _MYSQL_DSN:
    _FACTORIES.append(("mysql", lambda: MySqlRepository(_MYSQL_DSN)))

_BIGINT_OVER = "9223372036854775808"  # BIGINT 上限 + 1

# 每个用例用全新的数字 user_id，避免真 MySQL 临时库多次运行/多用例之间串数据。
_RUN_BASE = time.time_ns() // 1_000_000
_USER_COUNTER = count(1)

# HTTP query 里这些键都满足 Query(min_length=1, max_length=64)，但不符合事实键规范。
_BAD_FACT_KEYS: tuple[str, ...] = (
    "Allergy",
    "ALLERGY",
    " allergy",
    "allergy ",
    "allergy  ",
    "ällergy",
    ".allergy",
    "allergy\t",
    "allergy\n",
    "ａｌｌｅｒｇｙ",
    "1allergy",
    "-allergy",
    "_allergy",
    "allergy!",
    "allergy/_",
)
# 仓储层绕过 HTTP 校验的额外非法输入（超长、超过 64 位）。
_BAD_FACT_KEYS_REPO: tuple[str, ...] = (*_BAD_FACT_KEYS, "a" * (MAX_FACT_KEY_LENGTH + 1), "a" * 5000)


def _new_user() -> str:
    return str(_RUN_BASE * 100_000 + next(_USER_COUNTER))


def _headers(user: str) -> dict[str, str]:
    """header 认证模式直接信任 x-user-id（satoken 非空即可），便于每个用例隔离用户。"""
    return {"satoken": f"token-{user}", "x-user-id": user}


def _fullwidth_digits(text: str) -> str:
    return "".join(chr(ord("０") + int(ch)) for ch in text)


def _arabic_indic_digits(text: str) -> str:
    return "".join(chr(0x0660 + int(ch)) for ch in text)


def _bad_primary_ids(canonical: str) -> list[str]:
    """规范正 BIGINT 的各种「旧实现会被 int() 宽松归一」写法。"""
    return [
        "0" + canonical,
        "00" + canonical,
        " " + canonical,
        canonical + " ",
        "+" + canonical,
        canonical + "\n",
        canonical + "\t",
        canonical + ".0",
        canonical + "e0",
        "1e3",
        _fullwidth_digits(canonical),
        _arabic_indic_digits(canonical),
        canonical[0] + "_" + canonical[1:],
        "-" + canonical,
        "0",
        "00",
        "-1",
        "abc",
        "not-a-number",
        _BIGINT_OVER,
        "9" * 30,
    ]


def _fact(
    key: str,
    *,
    confidence: float = 0.5,
    update_time: str | None = None,
    pet_id: str | None = None,
) -> MemoryFact:
    return MemoryFact(
        id="",
        user_id="1001",
        key=key,
        value=f"值-{key}",
        pet_id=pet_id,
        confidence=confidence,
        source="test",
        update_time=update_time,
    )


async def _seed_fact(
    repo: AgentRepository,
    user: str,
    *,
    key: str = "allergy",
    value: str = "牛奶",
    pet_id: str | None = None,
    confidence: float = 0.9,
) -> MemoryFact:
    return await repo.upsert_memory_fact(
        MemoryFact(
            id="",
            user_id=user,
            key=key,
            value=value,
            pet_id=pet_id,
            confidence=confidence,
            source="test",
        )
    )


async def _seed_episode(
    repo: AgentRepository,
    user: str,
    *,
    pet_id: str | None = None,
    summary: str = "S1.76 边界情景",
) -> MemoryEpisode:
    return await repo.add_memory_episode(
        MemoryEpisode(
            id="",
            user_id=user,
            summary=summary,
            occurred_at="2026-11-12 00:00:00",
            pet_id=pet_id,
            kind="bath",
            source_index=0,
        )
    )


@pytest.fixture(params=_FACTORIES, ids=[name for name, _ in _FACTORIES])
async def http_env(
    request: pytest.FixtureRequest,
) -> AsyncIterator[tuple[httpx.AsyncClient, AgentRepository]]:
    repo = request.param[1]()
    app = create_app(make_settings(), model=ScriptedModel(), repo=repo, http_client=make_http())
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://agent"
        ) as client:
            yield client, repo
    finally:
        await repo.aclose()


@pytest.fixture(params=_FACTORIES, ids=[name for name, _ in _FACTORIES])
async def repo_env(request: pytest.FixtureRequest) -> AsyncIterator[AgentRepository]:
    repo = request.param[1]()
    try:
        yield repo
    finally:
        await repo.aclose()


async def _chat_run(client: httpx.AsyncClient, headers: dict[str, str]) -> tuple[str, list[dict[str, Any]]]:
    """跑一轮真实 chat，返回 (run_id, 实时流事件)。默认 ScriptedModel：route/2×delta/done。"""
    response = await client.post("/agent/chat", json={"message": "你好"}, headers=headers)
    assert response.status_code == 200, response.text
    events = parse_sse(response.text)
    assert [event["event"] for event in events] == ["route", "delta", "delta", "done"]
    assert [event["id"] for event in events] == [1, 2, 3, 4]
    run_id = events[0]["data"]["run_id"]
    assert isinstance(run_id, str) and run_id
    return run_id, events


async def _settled_terminal_events(
    client: httpx.AsyncClient, url: str, headers: dict[str, str]
) -> list[dict[str, Any]]:
    """等到落盘的真实 done 出现在事件日志里再返回快照（真 MySQL 下存在毫秒级窗口）。"""
    deadline = time.monotonic() + 10.0
    last: list[dict[str, Any]] = []
    while True:
        response = await client.get(url, headers=headers)
        assert response.status_code == 200, response.text
        last = parse_sse(response.text)
        if last and last[-1]["event"] == "done":
            return last
        if time.monotonic() >= deadline:
            pytest.fail(
                "run 的真实 done 未在 10s 内落盘："
                f"{[(event['id'], event['event']) for event in last]}"
            )
        await asyncio.sleep(0.05)


# ---------------------------------------------------------------- 纯函数边界


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1", "1"),
        ("123", "123"),
        (str(MAX_SESSION_ID), str(MAX_SESSION_ID)),
        (None, None),
        ("", None),
        ("0", None),
        ("00", None),
        ("00123", None),
        ("000123", None),
        ("abc", None),
        ("not-a-number", None),
        ("１２３", None),
        ("²", None),
        ("¹", None),
        ("٣", None),
        ("١٢٣", None),
        ("1_23", None),
        ("+123", None),
        ("-1", None),
        ("-123", None),
        (" 123", None),
        ("123 ", None),
        ("123\n", None),
        ("123\t", None),
        ("123.0", None),
        ("1e3", None),
        (_BIGINT_OVER, None),
        ("9" * 20, None),
        ("9" * 30, None),
        ("9" * 5000, None),
    ],
)
def test_canonical_primary_id_only_accepts_canonical_bigint(
    raw: str | None, expected: str | None
) -> None:
    assert canonical_primary_id(raw) == expected


def test_canonical_session_id_delegates_to_primary_id() -> None:
    assert canonical_session_id("7") == "7"
    assert canonical_session_id("07") is None
    assert canonical_session_id("１２３") is None
    assert canonical_session_id("١٢٣") is None
    assert canonical_session_id("+123") is None
    assert canonical_session_id(None) is None


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        ("allergy", "allergy"),
        ("a", "a"),
        ("a" * MAX_FACT_KEY_LENGTH, "a" * MAX_FACT_KEY_LENGTH),
        ("pet_name", "pet_name"),
        ("food-like", "food-like"),
        ("food_like", "food_like"),
        ("x1-y", "x1-y"),
        ("g.high", "g.high"),
        ("pet.weight", "pet.weight"),
        ("a.b-c_d", "a.b-c_d"),
        ("a0_-", "a0_-"),
        ("a0_.-", "a0_.-"),
        (None, None),
        ("", None),
        ("Allergy", None),
        ("ALLERGY", None),
        ("1allergy", None),
        ("-allergy", None),
        ("_allergy", None),
        ("allergy ", None),
        (" allergy", None),
        ("allergy\n", None),
        ("allergy\t", None),
        (".allergy", None),
        ("ällergy", None),
        ("ａｌｌｅｒｇｙ", None),
        ("a" * (MAX_FACT_KEY_LENGTH + 1), None),
        ("allergy!", None),
        ("allergy/_", None),
    ],
)
def test_canonical_fact_key_only_accepts_lowercase_ascii_identifier(
    key: str | None, expected: str | None
) -> None:
    assert canonical_fact_key(key) == expected


def test_require_fact_key_accepts_and_rejects() -> None:
    assert require_fact_key("allergy") == "allergy"
    assert require_fact_key("a" * MAX_FACT_KEY_LENGTH) == "a" * MAX_FACT_KEY_LENGTH
    for bad in _BAD_FACT_KEYS_REPO:
        with pytest.raises(ValueError, match="非法事实键"):
            require_fact_key(bad)


def test_sort_memory_facts_codepoint_key_order_and_priority() -> None:
    same_time = "2026-01-01 00:00:00"
    same = [
        _fact(key, confidence=0.5, update_time=same_time)
        for key in ["a_b", "a-b", "a.b", "ab", "x1_y", "x1-y"]
    ]
    original = list(same)
    ordered = sort_memory_facts(same)
    # utf8mb4_unicode_ci 下 `_` 权重低于 `-`，这里要求统一的码点序：
    # '-'(45) < '.'(46) < '_'(95) < 'b'(98)
    assert [f.key for f in ordered] == ["a-b", "a.b", "a_b", "ab", "x1-y", "x1_y"]
    assert same == original  # 不修改入参

    mixed = [
        _fact("k2", confidence=0.9, update_time="2026-01-01 00:00:02"),
        _fact("k1", confidence=0.9, update_time="2026-01-01 00:00:01"),
        _fact("k3", confidence=0.95, update_time="2026-01-01 00:00:00"),
        _fact("k0", confidence=0.5, update_time="2026-01-01 00:00:09"),
    ]
    assert [f.key for f in sort_memory_facts(mixed)] == ["k3", "k2", "k1", "k0"]

    with_missing_time = [
        _fact("old", confidence=0.8, update_time="2026-01-01 00:00:01"),
        _fact("none", confidence=0.8, update_time=None),
        _fact("new", confidence=0.8, update_time="2026-01-01 00:00:05"),
    ]
    assert [f.key for f in sort_memory_facts(with_missing_time)] == ["new", "old", "none"]


# ---------------------------------------------------------------- 运行 id（HTTP）


async def test_replay_non_canonical_run_ids_404_on_both_repositories(
    http_env: tuple[httpx.AsyncClient, AgentRepository],
) -> None:
    client, _repo = http_env
    user = _new_user()
    headers = _headers(user)
    run_id, _chat_events = await _chat_run(client, headers)
    assert run_id.isascii() and run_id.isdigit()
    url = f"/agent/runs/{run_id}/events"
    full = await _settled_terminal_events(client, url, headers)
    assert [event["event"] for event in full] == ["route", "delta", "delta", "done"]

    for bad in _bad_primary_ids(run_id):
        encoded = quote(bad, safe="")
        response = await client.get(f"/agent/runs/{encoded}/events", headers=headers)
        assert response.status_code == 404, (bad, response.status_code, response.text)
        assert response.json()["code"] == "not_found", bad

    # follow=1 也不能绕过：旧实现追的是 int() 归一后的 run 并返回 200 空流/已完成流
    follow_bad = (
        "0" + run_id,
        " " + run_id,
        run_id + " ",
        "+" + run_id,
        run_id[0] + "_" + run_id[1:],
        _fullwidth_digits(run_id),
        "abc",
        _BIGINT_OVER,
    )
    for bad in follow_bad:
        encoded = quote(bad, safe="")
        response = await client.get(
            f"/agent/runs/{encoded}/events", params={"follow": 1}, headers=headers
        )
        assert response.status_code == 404, (bad, response.status_code, response.text)
        assert response.json()["code"] == "not_found", bad

    # 规范 id 的回放保持原行为
    canonical = await client.get(url, headers=headers)
    assert canonical.status_code == 200, canonical.text
    assert parse_sse(canonical.text) == full

    # 别人的 run / 不存在的规范 id 依旧 404
    other = _new_user()
    assert (await client.get(url, headers=_headers(other))).status_code == 404
    assert (
        await client.get(f"/agent/runs/{MAX_SESSION_ID}/events", headers=headers)
    ).status_code == 404


# ---------------------------------------------------------------- 情景 id（HTTP）


async def test_delete_episode_non_canonical_ids_never_delete(
    http_env: tuple[httpx.AsyncClient, AgentRepository],
) -> None:
    client, repo = http_env
    user = _new_user()
    headers = _headers(user)
    saved = await _seed_episode(repo, user)
    episode_id = saved.id
    assert episode_id.isascii() and episode_id.isdigit()
    url = f"/agent/memory/me/episodes/{episode_id}"

    async def remaining() -> list[str]:
        return [episode.id for episode in await repo.list_memory_episodes(user, None, 50)]

    assert await remaining() == [episode_id]

    for bad in _bad_primary_ids(episode_id):
        response = await client.delete(
            f"/agent/memory/me/episodes/{quote(bad, safe='')}", headers=headers
        )
        assert response.status_code == 404, (bad, response.status_code, response.text)
        assert response.json()["code"] == "not_found", bad
        # 前导零 / 空白 / 正号等写法都没有误删规范行
        assert await remaining() == [episode_id], bad

    # 其他用户、其他 pet_id 均不能删除
    other = _new_user()
    assert (await client.delete(url, headers=_headers(other))).status_code == 404
    assert (
        await client.delete(url, headers=headers, params={"pet_id": "999"})
    ).status_code == 404
    assert await remaining() == [episode_id]

    deleted = await client.delete(url, headers=headers)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json() == {"deleted": True, "id": episode_id}
    assert await remaining() == []
    again = await client.delete(url, headers=headers)
    assert again.status_code == 404
    assert again.json()["code"] == "not_found"


# ---------------------------------------------------------------- 事实键（HTTP）


async def test_delete_fact_non_canonical_keys_404_and_canonical_untouched(
    http_env: tuple[httpx.AsyncClient, AgentRepository],
) -> None:
    client, repo = http_env
    user = _new_user()
    headers = _headers(user)
    other = _new_user()
    await _seed_fact(repo, user, key="allergy", value="牛奶")
    await _seed_fact(repo, other, key="allergy", value="花生")

    for bad in _BAD_FACT_KEYS:
        response = await client.delete("/agent/memory/me", params={"key": bad}, headers=headers)
        assert response.status_code == 404, (bad, response.status_code, response.text)
        assert response.json()["code"] == "not_found", bad
        # 大小写/尾随空格/重音/全角变体都不得命中规范键 allergy
        mine = await repo.get_memory_fact(user, None, "allergy")
        assert mine is not None and mine.value == "牛奶", bad
        theirs = await repo.get_memory_fact(other, None, "allergy")
        assert theirs is not None and theirs.value == "花生", bad

    deleted = await client.delete("/agent/memory/me", params={"key": "allergy"}, headers=headers)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json() == {"deleted": True, "key": "allergy"}
    assert await repo.get_memory_fact(user, None, "allergy") is None
    # 只删了自己的那一条
    theirs = await repo.get_memory_fact(other, None, "allergy")
    assert theirs is not None and theirs.value == "花生"

    again = await client.delete("/agent/memory/me", params={"key": "allergy"}, headers=headers)
    assert again.status_code == 404
    assert again.json()["code"] == "not_found"


# ---------------------------------------------------------------- 路由不下传仓储


async def test_routes_reject_non_canonical_ids_before_repository(
    http_env: tuple[httpx.AsyncClient, AgentRepository],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """非规范 id/key 必须在路由层被拦下：不到 memory，也不让 MySQL 执行 int()/折叠查询。"""
    client, repo = http_env
    user = _new_user()
    headers = _headers(user)
    run_id, _events = await _chat_run(client, headers)
    episode = await _seed_episode(repo, user)
    await _seed_fact(repo, user, key="allergy", value="牛奶")

    calls: list[tuple[str, tuple[Any, ...]]] = []
    for name in ("get_run", "delete_memory_episode", "delete_memory_fact"):
        original = getattr(repo, name)

        async def spy(*args: Any, __name: str = name, __original: Any = original) -> Any:
            calls.append((__name, args))
            return await __original(*args)

        monkeypatch.setattr(repo, name, spy)

    for bad in ("0" + run_id, " " + run_id, run_id + " ", "abc"):
        response = await client.get(
            f"/agent/runs/{quote(bad, safe='')}/events", headers=headers
        )
        assert response.status_code == 404, (bad, response.text)
        follow = await client.get(
            f"/agent/runs/{quote(bad, safe='')}/events",
            params={"follow": 1},
            headers=headers,
        )
        assert follow.status_code == 404, (bad, follow.text)
    for bad in ("0" + episode.id, "+" + episode.id, episode.id + " ", "abc"):
        response = await client.delete(
            f"/agent/memory/me/episodes/{quote(bad, safe='')}", headers=headers
        )
        assert response.status_code == 404, (bad, response.text)
    for bad in ("Allergy", "allergy ", " allergy", "allergy!"):
        response = await client.delete("/agent/memory/me", params={"key": bad}, headers=headers)
        assert response.status_code == 404, (bad, response.text)
    assert calls == []  # 非规范输入根本没有下传仓储

    # 规范输入仍然各下传仓储一次
    assert (
        await client.get(f"/agent/runs/{run_id}/events", headers=headers)
    ).status_code == 200
    assert (
        await client.delete(f"/agent/memory/me/episodes/{episode.id}", headers=headers)
    ).status_code == 200
    assert (
        await client.delete("/agent/memory/me", params={"key": "allergy"}, headers=headers)
    ).status_code == 200
    assert calls == [
        ("get_run", (run_id,)),
        ("delete_memory_episode", (user, None, episode.id)),
        ("delete_memory_fact", (user, None, "allergy")),
    ]


# ---------------------------------------------------------------- 仓储契约（memory + 真 MySQL）


async def test_repository_fact_key_contract(repo_env: AgentRepository) -> None:
    repo = repo_env
    user = _new_user()
    await _seed_fact(repo, user, key="allergy", value="牛奶")

    for bad in _BAD_FACT_KEYS_REPO:
        with pytest.raises(ValueError, match="非法事实键"):
            await repo.upsert_memory_fact(
                MemoryFact(
                    id="",
                    user_id=user,
                    key=bad,
                    value="脏数据",
                    confidence=0.99,
                    source="test",
                )
            )
        assert await repo.get_memory_fact(user, None, bad) is None, bad
        assert await repo.delete_memory_fact(user, None, bad) is False, bad
    assert [(f.key, f.value) for f in await repo.list_memory_facts(user, None, None)] == [
        ("allergy", "牛奶")
    ]

    # 大小写变体写入失败，不覆盖已有规范值，也不新增行
    with pytest.raises(ValueError, match="非法事实键"):
        await repo.upsert_memory_fact(
            MemoryFact(
                id="",
                user_id=user,
                key="Allergy",
                value="v2",
                confidence=0.99,
                source="test",
            )
        )
    facts = await repo.list_all_memory_facts(user)
    assert [(f.key, f.value) for f in facts] == [("allergy", "牛奶")]

    # 规范键更新仍是一行：值更新、置信度按既有契约取较大值
    updated = await repo.upsert_memory_fact(
        MemoryFact(
            id="",
            user_id=user,
            key="allergy",
            value="v2",
            confidence=0.95,
            source="test",
        )
    )
    assert updated.key == "allergy" and updated.value == "v2"
    facts = await repo.list_memory_facts(user, None, None)
    assert len(facts) == 1
    assert facts[0].key == "allergy" and facts[0].value == "v2"
    assert facts[0].confidence == pytest.approx(0.95)

    assert await repo.delete_memory_fact(user, None, "allergy") is True
    assert await repo.list_memory_facts(user, None, None) == []
    assert await repo.delete_memory_fact(user, None, "allergy") is False


async def test_repository_facts_sort_by_codepoint_and_hide_legacy_keys(
    repo_env: AgentRepository,
) -> None:
    repo = repo_env
    user = _new_user()
    keys = ["a_b", "a-b", "a.b", "ab", "x1_y", "x1-y"]
    for key in keys:
        await _seed_fact(repo, user, key=key, value=f"值-{key}", confidence=0.5)

    # 把两端 update_time 对齐到同一时刻，单独验证同分同时间下的 key 码点序。
    # （MySQL DATETIME 只有秒精度；memory 的 update_time 是微秒，不归一会因插入逆序而不同。）
    same_time = "2026-01-01 00:00:00"
    if isinstance(repo, InMemoryRepository):
        for (uid, _pid, _key), fact in repo._facts.items():
            if uid == user:
                fact.update_time = same_time
    else:
        # 注意：不要用 `async with pool`，退出会关掉仓储共用的连接池；测试后面还要继续用仓储。
        pool = await repo._ensure_pool()  # type: ignore[attr-defined]
        async with pool.acquire() as conn, conn.cursor() as cur:
            await cur.execute(
                "UPDATE memory_fact SET update_time=%s WHERE user_id=%s",
                (same_time, int(user)),
            )

    expected = ["a-b", "a.b", "a_b", "ab", "x1-y", "x1_y"]
    assert [f.key for f in await repo.list_memory_facts(user, None, None)] == expected
    assert [f.key for f in await repo.list_memory_facts(user, None, 3)] == expected[:3]
    assert [f.key for f in await repo.list_all_memory_facts(user)] == expected
    assert await repo.list_memory_facts(user, None, 0) == []

    # 历史遗留的非规范键（旧版本或手工 SQL 写入）：按不存在处理，不列出/不可读/不可删
    legacy_user = _new_user()
    if isinstance(repo, InMemoryRepository):
        repo._facts[(legacy_user, "", "Allergy")] = MemoryFact(
            id=new_id(),
            user_id=legacy_user,
            key="Allergy",
            value="legacy",
            confidence=0.99,
            source="test",
        )
    else:
        pool = await repo._ensure_pool()  # type: ignore[attr-defined]
        async with pool.acquire() as conn, conn.cursor() as cur:
            await cur.execute(
                "INSERT INTO memory_fact (id,user_id,pet_id,fact_key,fact_value,"
                "confidence,source) VALUES (%s,%s,0,%s,%s,0.99,'test')",
                (int(new_id()), int(legacy_user), "Allergy", "legacy"),
            )
    assert await repo.list_memory_facts(legacy_user, None, None) == []
    assert await repo.list_all_memory_facts(legacy_user) == []
    assert await repo.get_memory_fact(legacy_user, None, "Allergy") is None
    assert await repo.get_memory_fact(legacy_user, None, "allergy") is None
    assert await repo.delete_memory_fact(legacy_user, None, "Allergy") is False
    assert await repo.delete_memory_fact(legacy_user, None, "allergy") is False

    # 规范写入不能被历史行挡住：MySQL 唯一键大小写不敏感，旧行会在 upsert 时被纠正为规范键。
    healed = await repo.upsert_memory_fact(
        MemoryFact(
            id="",
            user_id=legacy_user,
            key="allergy",
            value="新值",
            confidence=0.9,
            source="test",
        )
    )
    assert healed.key == "allergy" and healed.value == "新值"
    assert [(f.key, f.value) for f in await repo.list_memory_facts(legacy_user, None, None)] == [
        ("allergy", "新值")
    ]
