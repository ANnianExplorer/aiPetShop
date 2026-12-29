"""S1.74 幂等切片：显式 session_id / 旧格式 session_id / 并发首次请求。

覆盖审计发现的三类「幂等键没兜住」问题：
1. 重试时带了另一个显式 session_id（不存在或已存在），旧实现先建会话再复查，
   会在新会话里留下 0 消息空壳；
2. 旧格式/非规范 session_id（如 `00042`）：memory 与 MySQL 语义分叉，且每次重试
   新建一个空会话；
3. 两个并发首次请求都通过 precheck：旧实现各自写 user_message 再撞唯一键，
   同会话出现两条用户消息、message_count 虚增。
"""

from __future__ import annotations

import asyncio

import httpx
from conftest import AUTH_HEADERS, make_http, make_settings, parse_sse

from app.api import create_app
from app.domain.models import Message, Run, RunStart
from app.llm import ScriptedModel
from app.storage import InMemoryRepository


def _done(events: list[dict]) -> dict:
    done = [e for e in events if e["event"] == "done"]
    assert done, f"没有 done 事件：{[e['event'] for e in events]}"
    return done[-1]["data"]


async def _send(
    http: httpx.AsyncClient,
    key: str,
    *,
    session_id: str | None = None,
    message: str = "上次打疫苗是什么时候",
) -> list[dict]:
    payload: dict[str, object] = {"message": message, "client_message_id": key}
    if session_id is not None:
        payload["session_id"] = session_id
    response = await http.post("/agent/chat", json=payload, headers=AUTH_HEADERS)
    assert response.status_code == 200, response.text
    return parse_sse(response.text)


async def test_retry_with_explicit_other_session_leaves_no_empty_session() -> None:
    """带别的 session_id 重试同一 key：只回放旧 run，不建新会话、不污染目标会话。"""
    settings = make_settings()
    repo = InMemoryRepository()
    model = ScriptedModel(chunks=("我", "在呢。"))
    app = create_app(settings, model=model, repo=repo, http_client=make_http())

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://agent"
    ) as http:
        first = await _send(http, "switch-session-key")
        first_done = _done(first)
        session_a = first_done["session_id"]

        # 场景 1：重试显式带了一个库里不存在的 session_id。
        missing_sid = "9223372036854775806"
        retry_missing = await _send(
            http, "switch-session-key", session_id=missing_sid
        )
        missing_done = _done(retry_missing)
        assert missing_done["replayed"] is True
        assert missing_done["run_id"] == first_done["run_id"]
        assert missing_done["session_id"] == session_a
        assert await repo.get_session(missing_sid, "1001") is None

        # 造出另一个真实会话 B，再用 B 的 id 重试 key A。
        other = await _send(http, "other-session-key")
        session_b = _done(other)["session_id"]
        assert session_b != session_a
        retry_other = await _send(
            http, "switch-session-key", session_id=session_b
        )
        other_done = _done(retry_other)
        assert other_done["replayed"] is True
        assert other_done["run_id"] == first_done["run_id"]
        assert other_done["session_id"] == session_a

        sessions_resp = await http.get("/agent/sessions", headers=AUTH_HEADERS)

    assert sessions_resp.status_code == 200
    sessions = sessions_resp.json()
    assert sessions["total"] == 2
    assert {item["id"] for item in sessions["items"]} == {session_a, session_b}
    assert {item["id"]: item["message_count"] for item in sessions["items"]} == {
        session_a: 2,
        session_b: 2,
    }

    # 旧 run 所在会话只有首轮的一问一答；B 没被塞入重试消息，也没有多出 run。
    assert [m.role.value for m in await repo.list_messages(session_a)] == [
        "user",
        "assistant",
    ]
    assert [m.content for m in await repo.list_messages(session_b)] == [
        "上次打疫苗是什么时候",
        "我在呢。",
    ]
    assert len(await repo.list_runs(session_a)) == 1
    assert len(await repo.list_runs(session_b)) == 1
    assert len(repo._runs) == 2
    assert len(repo._sessions) == 2
    assert len(model.stream_calls) == 2


async def test_legacy_session_id_creates_canonical_session_and_replays() -> None:
    """非规范 `00042` 不能成为会话主键，也不能让每次重试都多一个空会话。"""
    settings = make_settings()
    repo = InMemoryRepository()
    model = ScriptedModel(chunks=("好", "的。"))
    app = create_app(settings, model=model, repo=repo, http_client=make_http())

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://agent"
    ) as http:
        first = await _send(http, "legacy-session-key", session_id="00042")
        first_done = _done(first)
        sid = first_done["session_id"]
        # 与 MySQL 对齐：非规范 id 按「未指定」新建随机数字会话（不是原样落库）。
        assert sid != "00042"
        assert sid.isascii() and sid.isdigit()
        assert not sid.startswith("0")
        assert await repo.get_session("00042", "1001") is None

        # 同一 key 反复带旧格式 id 重试：必须全部回放，不能再建空会话。
        second = await _send(http, "legacy-session-key", session_id="00042")
        third = await _send(http, "legacy-session-key", session_id="00042")
        fourth = await _send(http, "legacy-session-key")

        sessions_resp = await http.get("/agent/sessions", headers=AUTH_HEADERS)

    for events in (second, third, fourth):
        done = _done(events)
        assert done["replayed"] is True
        assert done["run_id"] == first_done["run_id"]
        assert done["session_id"] == sid

    assert sessions_resp.status_code == 200
    sessions = sessions_resp.json()
    assert sessions["total"] == 1
    assert [item["id"] for item in sessions["items"]] == [sid]
    assert sessions["items"][0]["message_count"] == 2
    assert len(repo._sessions) == 1
    assert len(repo._runs) == 1
    assert [m.role.value for m in await repo.list_messages(sid)] == ["user", "assistant"]
    assert len(model.stream_calls) == 1


class _ConcurrentFirstRequestRepo(InMemoryRepository):
    """让两个首次请求都在 precheck 为空后进入原子落库，再同时放行。"""

    def __init__(self) -> None:
        super().__init__()
        self.arrived = 0
        self._release = asyncio.Event()

    async def start_run_with_message(
        self, user_message: Message, run: Run
    ) -> RunStart:
        self.arrived += 1
        if self.arrived >= 2:
            self._release.set()
        await asyncio.wait_for(self._release.wait(), timeout=5)
        return await super().start_run_with_message(user_message, run)


async def test_concurrent_first_requests_same_key_write_one_user_message() -> None:
    """并发首次请求：只有一个赢家写 user_message/计数/run，败者回放且不留空会话。"""
    settings = make_settings()
    repo = _ConcurrentFirstRequestRepo()
    model = ScriptedModel(chunks=("并发", "完成"))
    app = create_app(settings, model=model, repo=repo, http_client=make_http())

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://agent"
    ) as http:
        results = await asyncio.gather(
            _send(http, "concurrent-first-key"),
            _send(http, "concurrent-first-key"),
        )
        sessions_resp = await http.get("/agent/sessions", headers=AUTH_HEADERS)

    assert repo.arrived == 2
    dones = [_done(result) for result in results]
    assert len({d["run_id"] for d in dones}) == 1
    assert len({d["session_id"] for d in dones}) == 1
    assert sorted(bool(d.get("replayed")) for d in dones) == [False, True]
    replay = next(d for d in dones if d.get("replayed"))
    assert replay["answer"] == "并发完成"

    session_id = dones[0]["session_id"]
    assert len(model.stream_calls) == 1
    assert len(repo._sessions) == 1
    assert len(repo._runs) == 1
    assert [m.role.value for m in await repo.list_messages(session_id)] == [
        "user",
        "assistant",
    ]
    sessions = sessions_resp.json()
    assert sessions["total"] == 1
    assert sessions["items"][0]["id"] == session_id
    assert sessions["items"][0]["message_count"] == 2


class _FailBeforeAtomicRepo(InMemoryRepository):
    async def history(self, session_id: str, limit: int) -> list[dict]:
        raise RuntimeError("history boom")


async def test_failure_after_session_acquire_cleans_empty_session() -> None:
    """取到新会话后在原子落库前失败：按本人 + 空会话回收，不留 0 消息壳。"""
    settings = make_settings()
    repo = _FailBeforeAtomicRepo()
    model = ScriptedModel()
    app = create_app(settings, model=model, repo=repo, http_client=make_http())

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://agent"
    ) as http:
        response = await http.post(
            "/agent/chat",
            json={"message": "这次会失败", "client_message_id": "fail-before-atomic"},
            headers=AUTH_HEADERS,
        )

    assert response.status_code == 200
    events = parse_sse(response.text)
    assert [e["event"] for e in events if e["event"] == "error"] == ["error"]
    assert repo._sessions == {}
    assert repo._runs == {}
    assert repo._messages == {}
    assert len(model.stream_calls) == 0
