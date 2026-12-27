"""S1.72 A 刀：`pet_id` 边界统一（协议层归一 / 非法 422 / 回显 null 或规范十进制）。

约定见 `docs/spec/agent-runtime-api.md` §4.1 / §6.1 与 `app/api/params.py`：
- 空、纯空白、`0` → 未指定（None）；
- 只接受 ≤32 位 ASCII 十进制且 ≤ BIGINT 上限，规范成 `str(int)`；
- 非法在 422 拦截，不再落到仓储 `int(pet_id)` 变 500；
- 读路径上历史遗留的 `""` / `"0"` 回显为 null（`echo_pet_id`）。
"""

from __future__ import annotations

import os
import time

import httpx
import pytest
from conftest import AUTH_HEADERS, make_http, make_settings, parse_sse

from app.api import create_app
from app.api.params import MAX_PET_ID, echo_pet_id, normalize_pet_id
from app.domain.models import MemoryFact, Message, Role
from app.llm import ScriptedModel
from app.rag.models import Document
from app.storage import InMemoryRepository

ADMIN_HEADERS = {"satoken": "token-admin", "x-user-id": "9001", "x-user-role": "admin"}
_MYSQL_DSN = os.environ.get("PET_AGENT_TEST_MYSQL_DSN", "")


# --------------------------------------------------------------------------- 纯函数


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("\t", None),
        ("0", None),
        ("000", None),
        ("5001", "5001"),
        (" 5001 ", "5001"),
        ("012", "12"),
        (str(MAX_PET_ID), str(MAX_PET_ID)),
        ("0" * 30 + "42", "42"),
    ],
)
def test_normalize_pet_id_accepts(raw: str | None, expected: str | None) -> None:
    assert normalize_pet_id(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "abc",
        "-1",
        "+1",
        "5.0",
        "1e3",
        "1_000",
        "0x10",
        "1,000",
        "５００１",  # 全角数字不是 ASCII 十进制
        "9" * 32,
        str(MAX_PET_ID + 1),
    ],
)
def test_normalize_pet_id_rejects(raw: str) -> None:
    with pytest.raises(ValueError):
        normalize_pet_id(raw)


def test_echo_pet_id_hides_empty_and_normalizes_legacy_forms() -> None:
    assert echo_pet_id(None) is None
    assert echo_pet_id("") is None
    assert echo_pet_id("0") is None
    assert echo_pet_id("000") is None
    assert echo_pet_id("012") == "12"
    assert echo_pet_id("5001") == "5001"
    # 历史脏值（例如迁移前写入的非数字）读路径原样回显，不因此 500
    assert echo_pet_id("legacy-weird") == "legacy-weird"


# --------------------------------------------------------------------------- HTTP（memory 仓储）


async def _seed_scoped_facts(repo: InMemoryRepository) -> None:
    await repo.upsert_memory_fact(
        MemoryFact(id="", user_id="1001", pet_id=None, key="allergy", value="牛奶", confidence=0.9)
    )
    await repo.upsert_memory_fact(
        MemoryFact(id="", user_id="1001", pet_id="12", key="allergy", value="鸡肉", confidence=0.8)
    )


@pytest.mark.parametrize(
    "params",
    [None, {"pet_id": ""}, {"pet_id": " "}, {"pet_id": "0"}, {"pet_id": "000"}],
    ids=["omitted", "empty", "space", "zero", "zeros"],
)
async def test_memory_empty_whitespace_zero_equal_unspecified(
    client: httpx.AsyncClient, repo: InMemoryRepository, params: dict[str, str] | None
) -> None:
    await _seed_scoped_facts(repo)
    response = await client.get("/agent/memory/me", params=params, headers=AUTH_HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert body["pet_id"] is None
    assert [f["value"] for f in body["facts"]] == ["牛奶"]


@pytest.mark.parametrize("raw", ["12", "012", " 0012 "])
async def test_memory_pet_id_is_normalized(client: httpx.AsyncClient, repo: InMemoryRepository, raw: str) -> None:
    await _seed_scoped_facts(repo)
    response = await client.get("/agent/memory/me", params={"pet_id": raw}, headers=AUTH_HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert body["pet_id"] == "12"
    assert [f["value"] for f in body["facts"]] == ["鸡肉"]


@pytest.mark.parametrize(
    "raw",
    ["abc", "-1", "5.0", str(MAX_PET_ID + 1), "9" * 32, "1" * 33],
    ids=["alpha", "negative", "decimal", "overflow", "32-digit-overflow", "33-chars"],
)
async def test_invalid_pet_id_is_422_before_repo(
    client: httpx.AsyncClient, repo: InMemoryRepository, monkeypatch: pytest.MonkeyPatch, raw: str
) -> None:
    calls: list[tuple[object, ...]] = []
    original = repo.list_memory_facts

    async def spy(*args: object, **kwargs: object) -> list[MemoryFact]:
        calls.append(args)
        return await original(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(repo, "list_memory_facts", spy)
    response = await client.get("/agent/memory/me", params={"pet_id": raw}, headers=AUTH_HEADERS)
    assert response.status_code == 422, raw
    assert response.headers["x-request-id"]
    assert calls == []  # 校验在路由/仓储之前就拦下了


async def test_invalid_pet_id_is_422_for_all_pet_id_query_endpoints(client: httpx.AsyncClient) -> None:
    paths = [
        "/agent/memory/me",
        "/agent/memory/me/episodes",
        "/agent/memory/me/export",
        "/agent/profile/me",
        "/agent/documents",
    ]
    for path in paths:
        response = await client.get(path, params={"pet_id": "abc"}, headers=AUTH_HEADERS)
        assert response.status_code == 422, path
    # 管理端带 pet_id 的读接口同样在协议层拦截
    for path in ("/agent/admin/memory", "/agent/admin/graph"):
        response = await client.get(
            path, params={"user_id": "1001", "pet_id": "abc"}, headers=ADMIN_HEADERS
        )
        assert response.status_code == 422, path

    # `/agent/memory/me/facts` 是「全部范围」视图，没有 pet_id 入参：带了也不生效、不报 500
    all_facts = await client.get(
        "/agent/memory/me/facts", params={"pet_id": "abc"}, headers=AUTH_HEADERS
    )
    assert all_facts.status_code == 200


async def test_chat_body_pet_id_invalid_is_422(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/agent/chat", json={"message": "你好", "pet_id": "abc"}, headers=AUTH_HEADERS
    )
    assert response.status_code == 422


async def test_chat_body_pet_id_is_normalized(client: httpx.AsyncClient) -> None:
    blank = await client.post(
        "/agent/chat", json={"message": "你好", "pet_id": "   "}, headers=AUTH_HEADERS
    )
    assert blank.status_code == 200
    blank_sid = parse_sse(blank.text)[0]["data"]["session_id"]

    padded = await client.post(
        "/agent/chat", json={"message": "你好", "pet_id": "012"}, headers=AUTH_HEADERS
    )
    assert padded.status_code == 200
    padded_sid = parse_sse(padded.text)[0]["data"]["session_id"]

    listing = await client.get("/agent/sessions", headers=AUTH_HEADERS)
    assert listing.status_code == 200
    by_id = {item["id"]: item for item in listing.json()["items"]}
    assert by_id[blank_sid]["pet_id"] is None
    assert by_id[padded_sid]["pet_id"] == "12"


async def test_profile_refresh_with_empty_pet_id_does_not_pollute_general_slot(
    client: httpx.AsyncClient, repo: InMemoryRepository
) -> None:
    await repo.upsert_memory_fact(
        MemoryFact(id="", user_id="1001", pet_id=None, key="pet_name", value="Lumina")
    )
    refreshed = await client.post(
        "/agent/profile/me/refresh", params={"pet_id": ""}, headers=AUTH_HEADERS
    )
    assert refreshed.status_code == 200
    assert refreshed.json()["pet_id"] is None

    # 无参 / 0 / 空白 都读到同一个通用槽，而且回显都是 null（不再出现 "pet_id": ""）
    for params in (None, {"pet_id": "0"}, {"pet_id": " "}):
        got = await client.get("/agent/profile/me", params=params, headers=AUTH_HEADERS)
        assert got.status_code == 200
        body = got.json()
        assert body["pet_id"] is None
        assert body["id"] == refreshed.json()["id"]
    # 通用槽的版本只有 1 版（没有因 "" 槽多写一版）
    versions = await client.get(
        "/agent/admin/profile/versions", params={"user_id": "1001"}, headers=ADMIN_HEADERS
    )
    assert versions.status_code == 200
    assert versions.json()["total"] == 1


async def test_admin_memory_and_graph_echo_null_for_empty_pet_id(
    client: httpx.AsyncClient, repo: InMemoryRepository
) -> None:
    await _seed_scoped_facts(repo)

    memory = await client.get(
        "/agent/admin/memory", params={"user_id": "1001", "pet_id": " "}, headers=ADMIN_HEADERS
    )
    assert memory.status_code == 200
    body = memory.json()
    assert body["pet_id"] is None
    assert [f["value"] for f in body["facts"]] == ["牛奶"]

    graph = await client.get(
        "/agent/admin/graph", params={"user_id": "1001", "pet_id": "0"}, headers=ADMIN_HEADERS
    )
    assert graph.status_code == 200
    gbody = graph.json()
    assert gbody["pet_id"] is None
    pet_nodes = [n for n in gbody["nodes"] if n["kind"] == "pet"]
    assert [n["id"] for n in pet_nodes] == ["pet:all"]
    # 回显空串的老问题：graph 里 pet 节点标签不能再是 "宠物 " 这种带空值的文本
    assert pet_nodes[0]["label"] == "全部宠物"

    graph12 = await client.get(
        "/agent/admin/graph", params={"user_id": "1001", "pet_id": "012"}, headers=ADMIN_HEADERS
    )
    assert graph12.status_code == 200
    assert graph12.json()["pet_id"] == "12"
    assert graph12.json()["nodes"][0]["id"] == "pet:12"


async def test_legacy_blank_or_zero_slots_echo_as_null_for_sessions_and_documents(
    client: httpx.AsyncClient, repo: InMemoryRepository
) -> None:
    empty_session = await repo.get_or_create_session(None, "1001", "", "app", "旧空会话")
    zero_session = await repo.get_or_create_session(None, "1001", "0", "app", "旧零会话")
    await repo.add_message(Message(id="", session_id=empty_session.id, role=Role.USER, content="hi"))
    await repo.add_message(Message(id="", session_id=zero_session.id, role=Role.USER, content="hi"))

    mine = (await client.get("/agent/sessions", headers=AUTH_HEADERS)).json()["items"]
    by_id = {item["id"]: item for item in mine}
    assert by_id[empty_session.id]["pet_id"] is None
    assert by_id[zero_session.id]["pet_id"] is None

    admin_list = (
        await client.get("/agent/admin/sessions", params={"user_id": "1001"}, headers=ADMIN_HEADERS)
    ).json()["items"]
    admin_by_id = {item["id"]: item for item in admin_list}
    assert admin_by_id[empty_session.id]["pet_id"] is None
    assert admin_by_id[zero_session.id]["pet_id"] is None

    detail = await client.get(f"/agent/admin/sessions/{empty_session.id}", headers=ADMIN_HEADERS)
    assert detail.status_code == 200
    assert detail.json()["session"]["pet_id"] is None

    # 文档：历史 "" / "0" 回显 null；"012" 规范成 "12"
    for doc_id, pet in (("doc-legacy-empty", ""), ("doc-legacy-zero", "0"), ("doc-legacy-pad", "012")):
        await repo.create_document(
            Document(id=doc_id, user_id="1001", name=f"{doc_id}.txt", pet_id=pet, sha256=doc_id)
        )
    docs = await client.get("/agent/documents", headers=AUTH_HEADERS)
    assert docs.status_code == 200
    echo = {item["id"]: item["pet_id"] for item in docs.json()["items"]}
    assert echo == {"doc-legacy-empty": None, "doc-legacy-zero": None, "doc-legacy-pad": "12"}


# --------------------------------------------------------------------------- HTTP（MySQL 仓储，真 DSN）


@pytest.mark.skipif(not _MYSQL_DSN, reason="未设置 PET_AGENT_TEST_MYSQL_DSN，跳过 MySQL 变体")
async def test_pet_id_boundary_mysql_http() -> None:
    """真 MySQL：空白/0 落通用槽、前导零等价、非法 422（旧实现 `int('abc')` 会 500）。"""
    from app.storage import MySqlRepository

    repo = MySqlRepository(_MYSQL_DSN)
    stamp = str(time.time_ns())
    pet_id = "7" + stamp[-8:]
    general_key = f"boundary-general-{stamp}"[:64]
    pet_key = f"boundary-pet-{stamp}"[:64]

    app = create_app(
        make_settings(), model=ScriptedModel(), repo=repo, http_client=make_http()
    )
    try:
        await repo.upsert_memory_fact(
            MemoryFact(id="", user_id="1001", pet_id=None, key=general_key, value="通用", confidence=0.9)
        )
        await repo.upsert_memory_fact(
            MemoryFact(id="", user_id="1001", pet_id=pet_id, key=pet_key, value="专属", confidence=0.9)
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://agent"
        ) as http:
            # 空白 / 0 与不传等价：通用槽、回显 null、不带出宠物专属事实
            for params in ({"pet_id": " "}, {"pet_id": "0"}):
                general = await http.get("/agent/memory/me", params=params, headers=AUTH_HEADERS)
                assert general.status_code == 200, general.text
                gbody = general.json()
                assert gbody["pet_id"] is None
                keys = {f["key"] for f in gbody["facts"]}
                assert general_key in keys
                assert pet_key not in keys

            # 012…（前导零）与规范值等价，回显规范十进制
            padded = await http.get(
                "/agent/memory/me", params={"pet_id": "0" + pet_id}, headers=AUTH_HEADERS
            )
            assert padded.status_code == 200, padded.text
            pbody = padded.json()
            assert pbody["pet_id"] == pet_id
            assert [f["key"] for f in pbody["facts"]] == [pet_key]

            # 旧实现：int("abc") → ValueError → 未处理 500；现在协议层 422
            invalid = await http.get(
                "/agent/memory/me", params={"pet_id": "abc"}, headers=AUTH_HEADERS
            )
            assert invalid.status_code == 422, invalid.text
            assert invalid.headers["x-request-id"]
    finally:
        await repo.aclose()
