"""S1.77 夜间维护审计切片：情景相对时间越界钳位 + 身份 `user_id` 规范边界。

A. `extract_episodes` 的相对时间（固定词 / N 天前 / N 周前 / N 个月前）此前会把
   `400000天前` 算成 0931 年（MySQL DATETIME 写不进），更大的数字直接
   `OverflowError` / 超长数字 `ValueError`；旁路消费者没有兜底会重试/DLQ，同步兜底
   则把情景悄悄丢掉。现在统一钳到 MySQL DATETIME 下界 1000-01-01，`time_word` 保留原词。

B. `IdentityResolver` 此前把 `X-User-Id` 或 `/auth/current` 的 `id` 原样当 `user_id`：
   前导零 / 正号 / 空白 / 全角数字 / 超 BIGINT 都会成为合法身份，在 MySQL 侧被
   `int()` / collation 折叠或产生脏归属。现在两种模式统一只认规范正 BIGINT
   （backend 模式额外接受 JSON 整数），非法一律 401 且不写身份缓存。

memory 常驻；设置 `PET_AGENT_TEST_MYSQL_DSN` 后同一批仓储/HTTP 用例自动在真 MySQL 上再跑一遍。
"""

from __future__ import annotations

import asyncio
import os
import time
from collections.abc import AsyncIterator, Callable
from datetime import date, datetime
from itertools import count
from typing import Any

import httpx
import pytest
from conftest import make_http, make_settings, parse_sse

from app.api import create_app
from app.api.deps import IdentityResolver, _canonical_user_id
from app.core.errors import Unauthorized
from app.domain.models import MemoryEpisode, MemoryFact
from app.llm import ScriptedModel
from app.memory.episodes import (
    MIN_OCCURRED_DATE,
    extract_episode,
    extract_episodes,
    format_episode_line,
    score_episode,
    select_episodes,
)
from app.memory.service import MemoryService
from app.storage import AgentRepository, InMemoryRepository, MySqlRepository
from app.storage.base import MAX_SESSION_ID

_MYSQL_DSN = os.environ.get("PET_AGENT_TEST_MYSQL_DSN", "")
_FACTORIES: list[tuple[str, Callable[[], AgentRepository]]] = [("memory", InMemoryRepository)]
if _MYSQL_DSN:
    _FACTORIES.append(("mysql", lambda: MySqlRepository(_MYSQL_DSN)))

_NOW = datetime(2026, 11, 19, 21, 0, 0)
_FLOOR_DISTANCE = (date(2026, 11, 19) - date(1000, 1, 1)).days
_BIGINT_OVER = "9223372036854775808"
_FULLWIDTH_1001 = "１００１"
_ARABIC_1001 = "١٠٠١"

# 每个用例用全新的数字 user_id，避免真 MySQL 临时库多次运行/多用例之间串数据。
_RUN_BASE = time.time_ns() // 1_000_000
_USER_COUNTER = count(1)


def _new_user() -> str:
    return str(_RUN_BASE * 100_000 + 7_000_000 + next(_USER_COUNTER))


def _headers(user: str, *, role: str | None = None) -> dict[str, str]:
    headers = {"satoken": f"token-{user}", "x-user-id": user}
    if role is not None:
        headers["x-user-role"] = role
    return headers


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


def _make_header_app() -> tuple[httpx.AsyncClient, InMemoryRepository]:
    repo = InMemoryRepository()
    app = create_app(make_settings(), model=ScriptedModel(), repo=repo, http_client=make_http())
    return (
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://agent"),
        repo,
    )


def _auth_transport(payload_for_token: Callable[[str], Any]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/auth/current":
            token = request.headers.get("satoken", "")
            return httpx.Response(
                200, json={"code": 0, "data": payload_for_token(token), "message": "ok"}
            )
        return httpx.Response(404, json={"code": 40400, "message": "unknown"})

    return httpx.MockTransport(handler)


def _make_backend_app(
    transport: httpx.MockTransport,
) -> tuple[httpx.AsyncClient, InMemoryRepository]:
    repo = InMemoryRepository()
    app = create_app(
        make_settings(auth_mode="backend"),
        model=ScriptedModel(),
        repo=repo,
        http_client=httpx.AsyncClient(transport=transport),
    )
    return (
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://agent"),
        repo,
    )


async def _chat(
    client: httpx.AsyncClient, headers: dict[str, str], message: str
) -> list[dict[str, Any]]:
    response = await client.post("/agent/chat", json={"message": message}, headers=headers)
    assert response.status_code == 200, response.text
    events = parse_sse(response.text)
    assert events and events[-1]["event"] == "done", events
    return events


# ================================================================ A：情景相对时间越界


def test_min_occurred_date_matches_mysql_datetime_floor() -> None:
    assert MIN_OCCURRED_DATE.isoformat() == "1000-01-01"


@pytest.mark.parametrize(
    ("text", "time_word"),
    [
        ("400000天前洗澡了", "400000天前"),
        ("1000000000天前洗澡了", "1000000000天前"),
        ("400000个月前洗澡了", "400000个月前"),
        ("1000000000周前洗澡了", "1000000000周前"),
        ("400000个星期前洗澡了", "400000周前"),
        ("99999999999999999999天前洗澡了", "99999999999999999999天前"),
        ("9" * 5000 + "天前洗澡了", "9" * 5000 + "天前"),
    ],
    ids=["400k-days", "1e9-days", "400k-months", "1e9-weeks", "400k-xingqi", "20-digit", "5000-digit"],
)
def test_relative_time_beyond_mysql_floor_is_clamped(text: str, time_word: str) -> None:
    candidate = extract_episode(text, now=_NOW)
    assert candidate is not None
    assert candidate.kind == "bath"
    assert candidate.occurred_at == "1000-01-01 00:00:00"
    assert candidate.time_word == time_word
    assert candidate.label == "洗澡"


def test_relative_time_in_range_is_exact_and_leading_zeros_only_affect_parsing() -> None:
    candidate = extract_episode("0000000001天前洗澡了", now=_NOW)
    assert candidate is not None
    assert candidate.occurred_at == "2026-11-18 00:00:00"
    assert candidate.time_word == "0000000001天前"

    candidate = extract_episode("000000000400000天前洗澡了", now=_NOW)
    assert candidate is not None
    assert candidate.occurred_at == "1000-01-01 00:00:00"
    assert candidate.time_word == "000000000400000天前"

    candidate = extract_episode("300000天前洗澡了", now=_NOW)
    assert candidate is not None
    assert candidate.occurred_at == "1205-07-06 00:00:00"
    assert candidate.time_word == "300000天前"

    candidate = extract_episode(f"{_FLOOR_DISTANCE}天前洗澡了", now=_NOW)
    assert candidate is not None
    assert candidate.occurred_at == "1000-01-01 00:00:00"
    assert candidate.time_word == f"{_FLOOR_DISTANCE}天前"

    candidate = extract_episode(f"{_FLOOR_DISTANCE - 1}天前洗澡了", now=_NOW)
    assert candidate is not None
    assert candidate.occurred_at == "1000-01-02 00:00:00"
    assert candidate.time_word == f"{_FLOOR_DISTANCE - 1}天前"

    candidate = extract_episode("0天前洗澡了", now=_NOW)
    assert candidate is not None
    assert candidate.occurred_at == "2026-11-19 00:00:00"
    assert candidate.time_word == "0天前"


@pytest.mark.parametrize(
    ("now", "text"),
    [
        (datetime(1000, 1, 1, 8), "1天前洗澡了"),
        (datetime(1000, 1, 1, 8), "昨天洗澡了"),
        (datetime(1000, 1, 2, 8), "昨天洗澡了"),
        (datetime(1000, 1, 1, 8), "上上上个月洗澡了"),
        (datetime(999, 12, 31, 8), "今天洗澡了"),
        (datetime(999, 12, 31, 8), "刚洗了澡"),
    ],
    ids=["day-before-floor", "yesterday-on-floor", "yesterday-to-floor", "fixed-months", "today-before-floor", "default-today"],
)
def test_relative_time_never_produces_date_before_floor(now: datetime, text: str) -> None:
    candidate = extract_episode(text, now=now)
    assert candidate is not None
    assert candidate.occurred_at == "1000-01-01 00:00:00"


def test_absurd_relative_time_in_multi_event_and_trailing_time_word_never_raises() -> None:
    events = extract_episodes("1000000000天前吐了今天又吐了", now=_NOW)
    assert [(e.kind, e.occurred_at, e.time_word) for e in events] == [
        ("vomit", "1000-01-01 00:00:00", "1000000000天前"),
        ("vomit", "2026-11-19 00:00:00", "今天"),
    ]

    text = "昨天吐了" + "9" * 5000 + "天前又吐了"
    events = extract_episodes(text, now=_NOW)
    assert [(e.kind, e.occurred_at) for e in events] == [
        ("vomit", "2026-11-18 00:00:00"),
        ("vomit", "1000-01-01 00:00:00"),
    ]
    assert events[1].time_word == "9" * 5000 + "天前"


def test_clamped_episode_scores_and_formats_without_error() -> None:
    episode = MemoryEpisode(
        id="9001",
        user_id="1001",
        summary="很久以前洗澡了",
        occurred_at="1000-01-01 00:00:00",
        kind="bath",
        source_index=0,
    )
    assert format_episode_line(episode) == "- 1000-01-01（洗澡）：很久以前洗澡了"
    assert score_episode("洗澡", episode, now=_NOW) == pytest.approx(0.9)
    assert select_episodes("洗澡", [episode], now=_NOW) == [episode]


async def test_record_episodes_and_http_roundtrip_clamped_episode(
    http_env: tuple[httpx.AsyncClient, AgentRepository],
) -> None:
    client, repo = http_env
    user = _new_user()
    service = MemoryService(repo)
    # MySQL 的 source_message_id 是 BIGINT（消息 id 由 new_id() 生成），两端都用规范数字 id。
    message_id = "1900000000000000001"
    saved = await service.record_episodes(
        user,
        None,
        "400000天前给它洗澡了",
        message_id=message_id,
        run_id=f"run-{user}",
        now=_NOW,
    )
    assert len(saved) == 1
    assert saved[0].occurred_at == "1000-01-01 00:00:00"
    assert saved[0].summary == "400000天前给它洗澡了"
    assert (saved[0].detail or {})["time_word"] == "400000天前"
    assert await service.episode_lines(user, None, "上次洗澡是什么时候", now=_NOW) == [
        f"- 1000-01-01（洗澡）：400000天前给它洗澡了（来源消息 {message_id}）"
    ]

    headers = _headers(user)
    listed = await client.get("/agent/memory/me/episodes", headers=headers)
    assert listed.status_code == 200, listed.text
    episodes = listed.json()["episodes"]
    assert [(e["kind"], e["summary"], e["occurred_at"]) for e in episodes] == [
        ("bath", "400000天前给它洗澡了", "1000-01-01 00:00:00")
    ]
    exported = await client.get("/agent/memory/me/export", headers=headers)
    assert exported.status_code == 200, exported.text
    assert [(e["kind"], e["occurred_at"]) for e in exported.json()["episodes"]] == [
        ("bath", "1000-01-01 00:00:00")
    ]


async def test_chat_with_absurd_relative_time_persists_clamped_episode(
    http_env: tuple[httpx.AsyncClient, AgentRepository],
) -> None:
    client, _repo = http_env
    user = _new_user()
    headers = _headers(user)
    events = await _chat(client, headers, "400000天前给它洗澡了")
    assert events[-1]["data"]["answer"]

    # MySQL 仓储下 finish_run 先落库，SSE 的 done 可能由 follow 合成，记忆旁路写入稍后完成；
    # 轮询等待落库（最多 3 秒），避免在 observe_memory 完成前就断言/关闭连接池。
    episodes: list[dict[str, Any]] = []
    for _ in range(150):
        listed = await client.get("/agent/memory/me/episodes", headers=headers)
        assert listed.status_code == 200, listed.text
        episodes = listed.json()["episodes"]
        if episodes:
            break
        await asyncio.sleep(0.02)
    assert [(e["kind"], e["occurred_at"], e["summary"]) for e in episodes] == [
        ("bath", "1000-01-01 00:00:00", "400000天前给它洗澡了")
    ]


# ================================================================ B：身份 user_id 规范边界


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1", "1"),
        ("1001", "1001"),
        (str(MAX_SESSION_ID), str(MAX_SESSION_ID)),
        (1001, "1001"),
        (MAX_SESSION_ID, str(MAX_SESSION_ID)),
        (None, None),
        ("", None),
        ("0", None),
        ("00", None),
        ("01001", None),
        ("+1001", None),
        ("-1", None),
        (" 1001", None),
        ("1001 ", None),
        ("1001\n", None),
        ("1001\t", None),
        ("1001.0", None),
        ("1e3", None),
        ("1_001", None),
        ("abc", None),
        ("user-42", None),
        (_FULLWIDTH_1001, None),
        (_ARABIC_1001, None),
        ("²", None),
        ("¹", None),
        ("٣", None),
        (_BIGINT_OVER, None),
        ("9" * 30, None),
        ("9" * 5000, None),
        (True, None),
        (False, None),
        (0, None),
        (-1, None),
        (1.0, None),
        (float("nan"), None),
        ([], None),
        ({}, None),
        ((), None),
    ],
)
def test_canonical_user_id_only_accepts_canonical_positive_bigint(
    raw: object, expected: str | None
) -> None:
    assert _canonical_user_id(raw) == expected


def test_canonical_user_id_rejects_huge_python_int_without_string_conversion() -> None:
    assert _canonical_user_id(10**400) is None
    assert _canonical_user_id(10**5000) is None


async def test_header_resolver_rejects_non_canonical_ids_and_preserves_role() -> None:
    async with make_http() as http:
        resolver = IdentityResolver(make_settings(auth_mode="header"), http)
        identity = await resolver.resolve(
            "token-1", header_user_id=str(MAX_SESSION_ID), header_role="admin"
        )
        assert identity.user_id == str(MAX_SESSION_ID)
        assert identity.is_admin is True

        for raw in (
            "0",
            "00",
            "01001",
            "+1001",
            " 1001",
            "1001 ",
            "1001\n",
            "1001\t",
            "abc",
            _FULLWIDTH_1001,
            _ARABIC_1001,
            _BIGINT_OVER,
            "9" * 5000,
        ):
            with pytest.raises(Unauthorized):
                await resolver.resolve("token-1", header_user_id=raw, header_role="admin")

        with pytest.raises(Unauthorized) as missing:
            await resolver.resolve("token-1")
        assert "X-User-Id" in missing.value.message
        with pytest.raises(Unauthorized):
            await resolver.resolve("", header_user_id="1001")


_BAD_HTTP_USER_IDS: tuple[str, ...] = (
    "0",
    "00",
    "01001",
    "+1001",
    "-1",
    "abc",
    "1001.0",
    "1e3",
    "1_001",
    _BIGINT_OVER,
    "9" * 30,
    "9" * 5000,
)

_BUSINESS_ROUTES: tuple[tuple[str, str, dict[str, Any]], ...] = (
    ("chat", "POST", {"json": {"message": "你好"}}),
    ("memory", "GET", {}),
    ("sessions", "GET", {}),
    ("admin-sessions", "GET", {}),
    ("upload-document", "POST", {"files": {"file": ("note.txt", b"hello", "text/plain")}}),
)
_ROUTE_PATHS = {
    "chat": "/agent/chat",
    "memory": "/agent/memory/me",
    "sessions": "/agent/sessions",
    "admin-sessions": "/agent/admin/sessions",
    "upload-document": "/agent/documents",
}


async def test_header_mode_rejects_non_canonical_user_id_before_any_business_route() -> None:
    http, repo = _make_header_app()
    async with http:
        for bad in _BAD_HTTP_USER_IDS:
            headers = {"satoken": f"token-{bad[:8]}", "x-user-id": bad, "x-user-role": "admin"}
            for name, method, kwargs in _BUSINESS_ROUTES:
                response = await http.request(
                    method, _ROUTE_PATHS[name], headers=headers, **kwargs
                )
                assert response.status_code == 401, (bad, name, response.text)
                assert response.json()["code"] == "unauthorized"

        # 没有任何请求穿透到业务层：无会话、无消息、无文档、无记忆。
        assert await repo.list_sessions(page=1, page_size=50) == (0, [])
        assert await repo.list_memory_facts("1001", None, None) == []
        assert await repo.list_memory_facts("01001", None, None) == []
        assert await repo.list_memory_episodes("1001", None, None) == []
        assert await repo.list_documents("1001") == []


async def test_header_identity_variants_cannot_touch_canonical_user_data(
    http_env: tuple[httpx.AsyncClient, AgentRepository],
) -> None:
    client, repo = http_env
    user = _new_user()
    headers = _headers(user)
    await repo.upsert_memory_fact(
        MemoryFact(
            id="",
            user_id=user,
            key="allergy",
            value="牛奶",
            confidence=0.9,
            source="test",
        )
    )

    for variant in ("0" + user, "00" + user, "+" + user, "-" + user, "abc", _BIGINT_OVER, "9" * 30):
        bad_headers = {"satoken": f"token-{variant}", "x-user-id": variant, "x-user-role": "admin"}
        for name, method, kwargs in _BUSINESS_ROUTES:
            response = await client.request(
                method, _ROUTE_PATHS[name], headers=bad_headers, **kwargs
            )
            assert response.status_code == 401, (variant, name, response.text)
            assert response.json()["code"] == "unauthorized"

    ok = await client.get("/agent/memory/me", headers=headers)
    assert ok.status_code == 200, ok.text
    assert [(f["key"], f["value"]) for f in ok.json()["facts"]] == [("allergy", "牛奶")]
    assert [f.key for f in await repo.list_memory_facts(user, None, None)] == ["allergy"]
    assert await repo.list_memory_episodes(user, None, None) == []
    total, _items = await repo.list_sessions(page=1, page_size=20, user_id=user)
    assert total == 0


_BAD_AUTH_PAYLOADS: tuple[tuple[str, Any], ...] = (
    ("id-leading-zero", {"id": "01001", "role": "user"}),
    ("id-leading-zero-int", {"id": "001001", "role": "user"}),
    ("id-plus", {"id": "+1001", "role": "user"}),
    ("id-leading-space", {"id": " 1001", "role": "user"}),
    ("id-trailing-space", {"id": "1001 ", "role": "user"}),
    ("id-zero-string", {"id": "0", "role": "user"}),
    ("id-zero-int", {"id": 0, "role": "user"}),
    ("id-negative-int", {"id": -1, "role": "user"}),
    ("id-bool-true", {"id": True, "role": "user"}),
    ("id-bool-false", {"id": False, "role": "user"}),
    ("id-float", {"id": 1.0, "role": "user"}),
    ("id-fullwidth", {"id": "１００１", "role": "user"}),
    ("id-arabic-indic", {"id": "١٠٠١", "role": "user"}),
    ("id-x", {"id": "1x001", "role": "user"}),
    ("id-underscore", {"id": "1_001", "role": "user"}),
    ("id-bigint-over", {"id": "9223372036854775808", "role": "user"}),
    ("id-bigint-over-int", {"id": 9223372036854775808, "role": "user"}),
    ("id-huge-str", {"id": "9" * 5000, "role": "user"}),
    ("id-list", {"id": [], "role": "user"}),
    ("id-dict", {"id": {}, "role": "user"}),
    ("id-missing", {"role": "user"}),
    ("id-none", {"id": None, "role": "user"}),
    ("data-none", None),
    ("data-list", []),
    ("data-string", "1001"),
    ("data-int", 1001),
    ("data-empty-dict", {}),
    ("data-admin-bad-id", {"id": "01001", "role": "admin"}),
)


@pytest.mark.parametrize(
    ("payload_name", "payload"),
    _BAD_AUTH_PAYLOADS,
    ids=[name for name, _ in _BAD_AUTH_PAYLOADS],
)
async def test_backend_auth_rejects_non_canonical_identity(
    payload_name: str, payload: Any
) -> None:
    transport = _auth_transport(lambda _token: payload)
    http, repo = _make_backend_app(transport)
    async with http:
        response = await http.get(
            "/agent/memory/me",
            headers={"satoken": "token-bad", "x-user-id": "1001", "x-user-role": "admin"},
        )
        assert response.status_code == 401, (payload_name, response.text)
        body = response.json()
        assert body["code"] == "unauthorized"
        assert body["message"]
    assert await repo.list_sessions(page=1, page_size=20) == (0, [])


async def test_backend_admin_route_rejects_invalid_identity_with_401_not_403() -> None:
    transport = _auth_transport(lambda _token: {"id": "01001", "role": "admin"})
    http, _repo = _make_backend_app(transport)
    async with http:
        response = await http.get(
            "/agent/admin/sessions",
            headers={"satoken": "token-bad", "x-user-id": "1001", "x-user-role": "admin"},
        )
    assert response.status_code == 401, response.text
    assert response.json()["code"] == "unauthorized"


async def test_backend_identity_accepts_canonical_string_and_json_integer_as_same_user() -> None:
    def payload(token: str) -> Any:
        if token == "token-int":
            return {"id": 1001, "role": "user"}
        if token == "token-str":
            return {"id": "1001", "role": "user"}
        return {"id": "01001", "role": "user"}

    transport = _auth_transport(payload)
    http, _repo = _make_backend_app(transport)
    async with http:
        # backend 模式忽略请求头里的身份：即使带非法 x-user-id，仍只认 /auth/current。
        first = await http.get(
            "/agent/memory/me", headers={"satoken": "token-int", "x-user-id": "01001"}
        )
        assert first.status_code == 200, first.text
        chat = await http.post(
            "/agent/chat",
            json={"message": "你好"},
            headers={"satoken": "token-int", "x-user-id": "01001"},
        )
        assert chat.status_code == 200, chat.text
        assert parse_sse(chat.text)[-1]["event"] == "done"

        bad = await http.get("/agent/memory/me", headers={"satoken": "token-bad"})
        assert bad.status_code == 401, bad.text
        assert bad.json()["code"] == "unauthorized"

        second = await http.get("/agent/sessions", headers={"satoken": "token-str"})
        assert second.status_code == 200, second.text
        body = second.json()
        assert body["total"] == 1
        assert len(body["items"]) == 1


# 缓存恢复用例的服务端首次返回载荷：非法 id 与畸形 data。
@pytest.mark.parametrize(
    "first_payload",
    [{"id": "01001", "role": "user"}, None],
    ids=["bad-id", "null-data"],
)
async def test_backend_invalid_identity_is_not_cached_and_recovers_parametrized(
    first_payload: Any,
) -> None:
    calls = 0

    def payload(_token: str) -> Any:
        nonlocal calls
        calls += 1
        return first_payload if calls == 1 else {"id": "1001", "role": "user"}

    transport = _auth_transport(payload)
    http, _repo = _make_backend_app(transport)
    async with http:
        first = await http.get("/agent/memory/me", headers={"satoken": "token-recover"})
        assert first.status_code == 401, first.text
        assert first.json()["code"] == "unauthorized"
        second = await http.get("/agent/memory/me", headers={"satoken": "token-recover"})
        assert second.status_code == 200, second.text
    assert calls == 2


async def test_header_app_healthz_still_public() -> None:
    http, _repo = _make_header_app()
    async with http:
        response = await http.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
