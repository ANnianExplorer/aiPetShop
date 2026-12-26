"""B7：记忆可导出、可删除，且严格限定本人。

接口层验证（仓储细节由 `test_repository_contract.py` 的契约测试覆盖）。
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
import pytest
from conftest import AUTH_HEADERS, make_http, make_settings

from app.api.app import create_app
from app.domain.models import MemoryEpisode, MemoryFact
from app.llm.fake import ScriptedModel
from app.storage.memory import InMemoryRepository

OTHER_HEADERS = {"satoken": "token-2002", "x-user-id": "2002"}


@pytest.fixture
async def ctx() -> AsyncIterator[tuple[httpx.AsyncClient, InMemoryRepository]]:
    repo = InMemoryRepository()
    app = create_app(make_settings(), model=ScriptedModel(), repo=repo, http_client=make_http())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://agent"
    ) as http:
        yield http, repo


async def _seed(repo: InMemoryRepository, user_id: str = "1001") -> None:
    for key, value in (("pet_name", "Lumina"), ("allergy", "牛奶")):
        await repo.upsert_memory_fact(
            MemoryFact(id="", user_id=user_id, key=key, value=value, confidence=0.9)
        )


async def _seed_episode(
    repo: InMemoryRepository, user_id: str = "1001", pet_id: str | None = None
) -> MemoryEpisode:
    return await repo.add_memory_episode(
        MemoryEpisode(
            id="",
            user_id=user_id,
            pet_id=pet_id,
            summary="上周给豆豆洗澡了",
            occurred_at="2026-11-12 00:00:00",
            kind="bath",
            source_message_id="9001",
        )
    )


async def test_export_is_empty_for_new_user(ctx) -> None:
    client, _repo = ctx
    response = await client.get("/agent/memory/me/export", headers=AUTH_HEADERS)
    assert response.status_code == 200
    payload = response.json()
    assert payload["version"] == 2
    assert payload["facts"] == []
    assert payload["episodes"] == []


async def test_export_contains_labels_and_values(ctx) -> None:
    client, repo = ctx
    await _seed(repo)
    await _seed_episode(repo)
    payload = (await client.get("/agent/memory/me/export", headers=AUTH_HEADERS)).json()
    facts = {item["key"]: item for item in payload["facts"]}
    assert facts["pet_name"]["value"] == "Lumina"
    assert facts["pet_name"]["label"] == "宠物名字"
    assert facts["allergy"]["label"] == "过敏"
    assert payload["episodes"][0]["label"] == "洗澡"
    assert payload["episodes"][0]["source_message_id"] == "9001"


async def test_episodes_endpoint_lists_and_deletes(ctx) -> None:
    client, repo = ctx
    episode = await _seed_episode(repo)

    listed = await client.get("/agent/memory/me/episodes", headers=AUTH_HEADERS)
    assert listed.status_code == 200
    body = listed.json()
    assert [item["id"] for item in body["episodes"]] == [episode.id]
    assert body["episodes"][0]["occurred_at"] == "2026-11-12 00:00:00"

    deleted = await client.delete(
        f"/agent/memory/me/episodes/{episode.id}", headers=AUTH_HEADERS
    )
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True, "id": episode.id}
    assert (await client.get("/agent/memory/me/episodes", headers=AUTH_HEADERS)).json()[
        "episodes"
    ] == []

    again = await client.delete(
        f"/agent/memory/me/episodes/{episode.id}", headers=AUTH_HEADERS
    )
    assert again.status_code == 404

    # 非数字 id 在两种仓储里都只是「查无此条」：必须是 404，不能是 MySQL 的 500。
    malformed = await client.delete(
        "/agent/memory/me/episodes/not-a-number", headers=AUTH_HEADERS
    )
    assert malformed.status_code == 404


async def test_episodes_are_isolated_between_users(ctx) -> None:
    client, repo = ctx
    episode = await _seed_episode(repo)

    other = await client.get("/agent/memory/me/episodes", headers=OTHER_HEADERS)
    assert other.json()["episodes"] == []
    denied = await client.delete(
        f"/agent/memory/me/episodes/{episode.id}", headers=OTHER_HEADERS
    )
    assert denied.status_code == 404

    mine = await client.get("/agent/memory/me/episodes", headers=AUTH_HEADERS)
    assert len(mine.json()["episodes"]) == 1


async def test_episodes_from_one_message_share_source_but_differ_by_kind(ctx) -> None:
    """C1 残留：同一 source 的 bath(0) + bath(1) + nails(0) 都能列出/导出/单独删除。"""
    client, repo = ctx
    bath = await _seed_episode(repo)
    nails = await repo.add_memory_episode(
        MemoryEpisode(
            id="",
            user_id="1001",
            pet_id=None,
            summary="还剪了指甲",
            occurred_at="2026-11-12 00:00:00",
            kind="nails",
            source_message_id="9001",
        )
    )
    assert nails.id != bath.id
    later_bath = await repo.add_memory_episode(
        MemoryEpisode(
            id="",
            user_id="1001",
            pet_id=None,
            summary="今天又给豆豆洗澡了",
            occurred_at="2026-11-13 00:00:00",
            kind="bath",
            source_message_id="9001",
            source_index=1,
        )
    )
    assert later_bath.id not in {bath.id, nails.id}

    listed = (
        await client.get("/agent/memory/me/episodes", headers=AUTH_HEADERS)
    ).json()["episodes"]
    assert {
        (
            item["id"],
            item["kind"],
            item["label"],
            item["source_message_id"],
            item["source_index"],
        )
        for item in listed
    } == {
        (bath.id, "bath", "洗澡", "9001", 0),
        (later_bath.id, "bath", "洗澡", "9001", 1),
        (nails.id, "nails", "剪指甲", "9001", 0),
    }
    # 发生时间倒序：较新的同类型第二次洗澡排在首条 bath 前面。
    assert listed[0]["id"] == later_bath.id

    exported = (
        await client.get("/agent/memory/me/export", headers=AUTH_HEADERS)
    ).json()["episodes"]
    assert {item["id"] for item in exported} == {bath.id, later_bath.id, nails.id}
    assert {(item["kind"], item["source_index"]) for item in exported} == {
        ("bath", 0),
        ("bath", 1),
        ("nails", 0),
    }

    # 删掉首条 bath，同消息的 bath(index=1) 与 nails 仍在。
    deleted = await client.delete(
        f"/agent/memory/me/episodes/{bath.id}", headers=AUTH_HEADERS
    )
    assert deleted.status_code == 200
    remaining = (
        await client.get("/agent/memory/me/episodes", headers=AUTH_HEADERS)
    ).json()["episodes"]
    assert [(item["id"], item["kind"], item["source_index"]) for item in remaining] == [
        (later_bath.id, "bath", 1),
        (nails.id, "nails", 0),
    ]
    after_export = (
        await client.get("/agent/memory/me/export", headers=AUTH_HEADERS)
    ).json()["episodes"]
    assert {item["id"] for item in after_export} == {later_bath.id, nails.id}


async def test_delete_then_export_is_empty(ctx) -> None:
    client, repo = ctx
    await _seed(repo)

    deleted = await client.delete(
        "/agent/memory/me", params={"key": "allergy"}, headers=AUTH_HEADERS
    )
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True, "key": "allergy"}

    payload = (await client.get("/agent/memory/me/export", headers=AUTH_HEADERS)).json()
    assert [item["key"] for item in payload["facts"]] == ["pet_name"]

    again = await client.delete(
        "/agent/memory/me", params={"key": "allergy"}, headers=AUTH_HEADERS
    )
    assert again.status_code == 404


async def test_memory_is_isolated_between_users(ctx) -> None:
    client, repo = ctx
    await _seed(repo)

    # 别人导出看不到、删不动
    other_export = (await client.get("/agent/memory/me/export", headers=OTHER_HEADERS)).json()
    assert other_export["facts"] == []
    denied = await client.delete(
        "/agent/memory/me", params={"key": "allergy"}, headers=OTHER_HEADERS
    )
    assert denied.status_code == 404

    # 原用户的数据仍在
    mine = (await client.get("/agent/memory/me/export", headers=AUTH_HEADERS)).json()
    assert len(mine["facts"]) == 2


async def test_memory_endpoints_require_token(ctx) -> None:
    client, _repo = ctx
    assert (await client.get("/agent/memory/me/facts")).status_code == 401
    assert (await client.get("/agent/memory/me/export")).status_code == 401
    assert (await client.delete("/agent/memory/me", params={"key": "x"})).status_code == 401
    assert (await client.get("/agent/memory/me/episodes")).status_code == 401
    assert (await client.delete("/agent/memory/me/episodes/1")).status_code == 401


# ------------------------------------------------------------ B7 聚合接口（一次拿全范围）
# GET /agent/memory/me/facts：通用 + 所有宠物一次返回，各范围按 limit 截断。


async def _seed_scoped(
    repo: InMemoryRepository,
    user_id: str,
    pet_id: str | None,
    *,
    items: tuple[tuple[str, str, float], ...],
) -> None:
    for key, value, confidence in items:
        await repo.upsert_memory_fact(
            MemoryFact(
                id="",
                user_id=user_id,
                pet_id=pet_id,
                key=key,
                value=value,
                confidence=confidence,
            )
        )


async def _seed_aggregate(repo: InMemoryRepository, user_id: str = "1001") -> None:
    """通用 1 条 + 两只宠物各若干条；置信度刻意交错，便于断言全局排序。"""
    await _seed_scoped(repo, user_id, None, items=(("food_like", "冻干", 0.72),))
    await _seed_scoped(
        repo,
        user_id,
        "5001",
        items=(("allergy", "牛奶", 0.95), ("pet_name", "豆豆", 0.85)),
    )
    await _seed_scoped(repo, user_id, "5002", items=(("pet_name", "花花", 0.9),))


async def test_aggregate_facts_returns_general_and_all_pets_in_one_call(ctx) -> None:
    client, repo = ctx
    await _seed_aggregate(repo)
    await _seed_scoped(repo, "2002", "5001", items=(("pet_name", "别人家的", 0.99),))

    response = await client.get("/agent/memory/me/facts", headers=AUTH_HEADERS)
    assert response.status_code == 200
    payload = response.json()
    assert set(payload) == {"facts"}
    facts = payload["facts"]
    # 全局按置信度降序；通用与两只宠交错出现在同一响应里
    assert [(item["pet_id"], item["key"]) for item in facts] == [
        ("5001", "allergy"),
        ("5002", "pet_name"),
        ("5001", "pet_name"),
        (None, "food_like"),
    ]
    assert [item["value"] for item in facts] == ["牛奶", "花花", "豆豆", "冻干"]
    assert facts[0]["label"] == "过敏"
    assert facts[1]["label"] == "宠物名字"
    assert facts[3]["label"] == "爱吃"
    assert all(item["id"] for item in facts)
    assert all(isinstance(item["confidence"], float) for item in facts)
    assert all(item["update_time"] for item in facts)
    # 不泄漏其他用户
    assert all(item["value"] != "别人家的" for item in facts)

    # 旧单范围接口语义不变：只给指定范围（通用只给通用；带 pet_id 只给该宠物）
    general = (
        await client.get("/agent/memory/me", headers=AUTH_HEADERS)
    ).json()
    assert general["pet_id"] is None
    assert [item["key"] for item in general["facts"]] == ["food_like"]
    single = (
        await client.get(
            "/agent/memory/me", params={"pet_id": "5001"}, headers=AUTH_HEADERS
        )
    ).json()
    assert single["pet_id"] == "5001"
    assert [item["key"] for item in single["facts"]] == ["allergy", "pet_name"]
    assert "pet_id" not in single["facts"][0]


async def test_aggregate_facts_limit_applies_per_scope(ctx) -> None:
    client, repo = ctx
    await _seed_scoped(
        repo,
        "1001",
        None,
        items=(("g.high", "1", 0.9), ("g.mid", "2", 0.8), ("g.low", "3", 0.7)),
    )
    await _seed_scoped(
        repo,
        "1001",
        "5001",
        items=(("a.high", "1", 0.99), ("a.mid", "2", 0.81), ("a.low", "3", 0.71)),
    )
    await _seed_scoped(repo, "1001", "5002", items=(("b.only", "1", 0.6),))

    payload = (
        await client.get(
            "/agent/memory/me/facts", params={"limit": 2}, headers=AUTH_HEADERS
        )
    ).json()
    facts = payload["facts"]
    by_scope: dict[str | None, list[str]] = {}
    for item in facts:
        by_scope.setdefault(item["pet_id"], []).append(item["key"])
    # 每个范围各自截断，互不挤占：通用 2、5001 2、5002 1
    assert by_scope == {
        None: ["g.high", "g.mid"],
        "5001": ["a.high", "a.mid"],
        "5002": ["b.only"],
    }
    assert len(facts) == 5
    # 全局仍按置信度降序
    confidences = [item["confidence"] for item in facts]
    assert confidences == sorted(confidences, reverse=True)


async def test_aggregate_facts_default_limit_is_50_and_upper_bound_is_200(ctx) -> None:
    client, repo = ctx
    await _seed_scoped(
        repo,
        "1001",
        None,
        items=tuple((f"k{index:02d}", f"v{index}", 0.5) for index in range(55)),
    )

    default = (await client.get("/agent/memory/me/facts", headers=AUTH_HEADERS)).json()
    assert len(default["facts"]) == 50
    assert all(item["pet_id"] is None for item in default["facts"])

    full = (
        await client.get(
            "/agent/memory/me/facts", params={"limit": 200}, headers=AUTH_HEADERS
        )
    ).json()
    assert len(full["facts"]) == 55
    assert {item["key"] for item in full["facts"]} == {
        f"k{index:02d}" for index in range(55)
    }


async def test_aggregate_facts_limit_is_validated(ctx) -> None:
    client, _repo = ctx
    for bad in ("0", "201", "-1", "abc"):
        response = await client.get(
            "/agent/memory/me/facts", params={"limit": bad}, headers=AUTH_HEADERS
        )
        assert response.status_code == 422, bad
    for good in ("1", "200"):
        response = await client.get(
            "/agent/memory/me/facts", params={"limit": good}, headers=AUTH_HEADERS
        )
        assert response.status_code == 200, good


async def test_aggregate_facts_sort_confidence_then_update_time_then_key(ctx) -> None:
    client, repo = ctx
    await _seed_scoped(
        repo,
        "1001",
        "5001",
        items=(("alpha", "旧", 0.9), ("beta", "新", 0.9), ("gamma", "低", 0.8)),
    )
    # 手工固定 update_time，避免依赖真实时钟精度：alpha 旧、beta 新、gamma 最新但分低。
    for fact in repo._facts.values():
        fact.update_time = {
            "alpha": "2026-12-01 00:00:00",
            "beta": "2026-12-02 00:00:00",
            "gamma": "2026-12-03 00:00:00",
        }[fact.key]

    payload = (await client.get("/agent/memory/me/facts", headers=AUTH_HEADERS)).json()
    # confidence 优先：gamma 的 update_time 最新也只能排最后；同分时更新时间新的在前。
    assert [item["key"] for item in payload["facts"]] == ["beta", "alpha", "gamma"]

    # 再全部置成同一时刻：平局按 key ASC。
    for fact in repo._facts.values():
        fact.update_time = "2026-12-01 00:00:00"
    tied = (await client.get("/agent/memory/me/facts", headers=AUTH_HEADERS)).json()
    assert [item["key"] for item in tied["facts"]] == ["alpha", "beta", "gamma"]


async def test_aggregate_facts_empty_and_isolated_between_users(ctx) -> None:
    client, repo = ctx
    empty = await client.get("/agent/memory/me/facts", headers=AUTH_HEADERS)
    assert empty.status_code == 200
    assert empty.json() == {"facts": []}

    await _seed_aggregate(repo, "2002")
    assert (await client.get("/agent/memory/me/facts", headers=AUTH_HEADERS)).json() == {
        "facts": []
    }
    other = (await client.get("/agent/memory/me/facts", headers=OTHER_HEADERS)).json()
    assert {item["value"] for item in other["facts"]} == {"冻干", "牛奶", "豆豆", "花花"}


# ------------------------------------------------------------ B6 全量导出（不套列表的 200 条上限）
# GET /agent/memory/me/export 是给用户留底的全量导出；同一个范围的 /me/facts 仍按 1–200 截断。


@pytest.mark.parametrize("pet_id", [None, "5001"], ids=["general", "per_pet"])
async def test_export_returns_all_facts_and_episodes_beyond_200(
    ctx, pet_id: str | None
) -> None:
    client, repo = ctx
    total = 205
    for index in range(total):
        await repo.upsert_memory_fact(
            MemoryFact(
                id="",
                user_id="1001",
                pet_id=pet_id,
                key=f"export_fact_{index:03d}",
                value=f"事实 {index}",
                confidence=0.5 + (index % 40) / 100,
            )
        )
        await repo.add_memory_episode(
            MemoryEpisode(
                id="",
                user_id="1001",
                pet_id=pet_id,
                summary=f"往事 {index}",
                occurred_at="2026-11-12 00:00:00",
                kind="bath",
                source_message_id=str(100000 + index),
            )
        )

    # 诱饵：另一个范围、另一个用户都不能出现在本次导出里（全量不等于不筛选）。
    other_scope = "5002" if pet_id is not None else "5001"
    await _seed_scoped(repo, "1001", other_scope, items=(("decoy_scope", "别的范围", 0.99),))
    await _seed_scoped(repo, "2002", pet_id, items=(("decoy_user", "别的用户", 0.99),))
    await _seed_episode(repo, user_id="1001", pet_id=other_scope)
    await _seed_episode(repo, user_id="2002", pet_id=pet_id)

    # 通用范围的 pet_id 必须"不传"而不是传 None：httpx 会把 None 编码成 `pet_id=`（空串）。
    params = {"pet_id": pet_id} if pet_id is not None else None
    response = await client.get(
        "/agent/memory/me/export", params=params, headers=AUTH_HEADERS
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["version"] == 2
    assert payload["pet_id"] == pet_id
    # 205 条全部导出：旧实现按 200 截断，这里会少 5 条。
    assert len(payload["facts"]) == total
    assert len(payload["episodes"]) == total
    assert {item["key"] for item in payload["facts"]} == {
        f"export_fact_{index:03d}" for index in range(total)
    }
    assert {item["summary"] for item in payload["episodes"]} == {
        f"往事 {index}" for index in range(total)
    }
    assert all(item["value"] != "别的范围" for item in payload["facts"])
    assert all(item["value"] != "别的用户" for item in payload["facts"])
    assert all(item["summary"] != "上周给豆豆洗澡了" for item in payload["episodes"])

    # 列表接口仍保留每范围 1–200 的上限：205 条只给 200，201 直接 422。
    listed = await client.get(
        "/agent/memory/me/facts", params={"limit": 200}, headers=AUTH_HEADERS
    )
    assert listed.status_code == 200
    scoped_keys = [
        item["key"] for item in listed.json()["facts"] if item["pet_id"] == pet_id
    ]
    assert len(scoped_keys) == 200
    assert len(set(scoped_keys)) == 200
    assert "decoy_scope" not in scoped_keys

    too_many = await client.get(
        "/agent/memory/me/facts", params={"limit": 201}, headers=AUTH_HEADERS
    )
    assert too_many.status_code == 422
