"""管理端只读接口：权限、列表、详情轨迹、全局用量。

最要紧的两条不变量：
- 非管理员一律 403，且 backend 模式下**伪造 `x-user-role` 无效**（角色只信后端）；
- 管理员看他人会话必须留 `admin.access` 审计日志（只记关系，不记内容）。
"""

from __future__ import annotations

import logging
import time

import httpx
import pytest
from conftest import AUTH_HEADERS, make_http, make_settings

from app.api import create_app
from app.domain.models import Intent, MemoryFact, ProfileSnapshot, Route, Run, Usage
from app.graph.prompts import PROMPT_VERSION
from app.llm import ScriptedModel
from app.storage import InMemoryRepository
from app.tasks import (
    TOPIC_AUDIT_TOOL,
    TOPIC_DOC_INGEST,
    TOPIC_MEMORY_OBSERVE,
    InProcessTaskQueue,
)

ADMIN_HEADERS = {"satoken": "token-admin", "x-user-id": "9001", "x-user-role": "admin"}


async def _chat(client: httpx.AsyncClient, headers: dict[str, str], text: str = "你好呀") -> str:
    """发一条 L1 消息并返回会话 id（从 route 事件里取）。"""
    resp = await client.post(
        "/agent/chat", json={"message": text, "channel": "app"}, headers=headers
    )
    assert resp.status_code == 200
    for block in resp.text.split("\n\n"):
        if "event: route" in block:
            for line in block.splitlines():
                if line.startswith("data: "):
                    import json

                    return json.loads(line[6:])["session_id"]
    raise AssertionError("没有收到 route 事件")


@pytest.mark.asyncio
async def test_non_admin_forbidden(client: httpx.AsyncClient) -> None:
    resp = await client.get("/agent/admin/sessions", headers=AUTH_HEADERS)
    assert resp.status_code == 403
    assert resp.json()["code"] == "forbidden"


@pytest.mark.asyncio
async def test_missing_token_unauthorized(client: httpx.AsyncClient) -> None:
    resp = await client.get("/agent/admin/sessions")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_admin_lists_and_filters(client: httpx.AsyncClient) -> None:
    sid = await _chat(client, AUTH_HEADERS, "我家猫今天有点打喷嚏")

    resp = await client.get("/agent/admin/sessions?user_id=1001", headers=ADMIN_HEADERS)
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 1
    assert body["items"][0]["id"] == sid
    assert body["items"][0]["message_count"] >= 2

    # 关键词不匹配时列表为空，说明过滤真的生效（不是回全量）
    miss = await client.get("/agent/admin/sessions?q=不存在的标题", headers=ADMIN_HEADERS)
    assert miss.json()["total"] == 0


@pytest.mark.asyncio
async def test_admin_detail_has_messages_and_steps(client: httpx.AsyncClient) -> None:
    sid = await _chat(client, AUTH_HEADERS)

    resp = await client.get(f"/agent/admin/sessions/{sid}", headers=ADMIN_HEADERS)
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["messages"]) >= 2
    user_message = next(m for m in body["messages"] if m["role"] == "user")
    assistant_message = next(m for m in body["messages"] if m["role"] == "assistant")
    # 用户消息没有内部 meta；assistant 的实际版本/模型必须透出，D6 才算在界面上收口
    assert user_message["meta"] == {}
    assert assistant_message["meta"]["prompt_version"] == PROMPT_VERSION
    assert assistant_message["meta"]["route"] == "L1"
    assert assistant_message["meta"]["model"]
    assert body["runs"], "至少有一次运行"
    run = body["runs"][-1]
    assert run["route"] == "L1"
    assert run["steps"], "步骤轨迹必须落库，否则管理端看不见它做了什么"
    assert run["steps"][0]["kind"] == "route"


@pytest.mark.asyncio
async def test_admin_detail_unknown_session_404(client: httpx.AsyncClient) -> None:
    resp = await client.get("/agent/admin/sessions/1794000000000000999", headers=ADMIN_HEADERS)
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_admin_detail_writes_audit_log(
    client: httpx.AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    sid = await _chat(client, AUTH_HEADERS)
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="agent.admin"):
        resp = await client.get(f"/agent/admin/sessions/{sid}", headers=ADMIN_HEADERS)
    assert resp.status_code == 200

    rec = next((r for r in caplog.records if r.getMessage().startswith("admin.access")), None)
    assert rec is not None
    ctx = getattr(rec, "ctx", {})
    assert ctx["admin_id"] == "9001"
    assert ctx["target_user"] == "1001"
    assert ctx["session_id"] == sid
    # 审计里不能出现消息正文
    assert "你好呀" not in str(ctx)


@pytest.mark.asyncio
async def test_admin_usage_overview(client: httpx.AsyncClient) -> None:
    await _chat(client, AUTH_HEADERS)

    resp = await client.get("/agent/admin/usage?days=7", headers=ADMIN_HEADERS)
    assert resp.status_code == 200
    body = resp.json()
    assert body["runs"] == 1
    assert body["users"] == 1
    assert body["total_tokens"] >= 0
    assert isinstance(body["by_day"], list)
    # 没有配置单价时也要给出 token 分账，但成本必须是 null，不能猜成 0
    assert len(body["by_model"]) == 1
    row = body["by_model"][0]
    assert row["model"] == "scripted"
    assert row["runs"] == 1
    assert row["total_tokens"] == body["total_tokens"]
    assert row["prompt_tokens"] + row["completion_tokens"] == row["total_tokens"]
    assert row["cost_usd"] is None
    # 分账必须能对回总量，否则管理端看到的是两套账
    assert sum(r["runs"] for r in body["by_model"]) == body["runs"]
    assert sum(r["total_tokens"] for r in body["by_model"]) == body["total_tokens"]


@pytest.mark.asyncio
async def test_admin_usage_by_model_cost() -> None:
    """配置单价后，成本按 run.model 匹配；1000 prompt + 500 completion → 0.002 USD。"""
    settings = make_settings(
        model_prices={"scripted": {"input_per_mtok": 1.0, "output_per_mtok": 2.0}}
    )
    app = create_app(
        settings,
        model=ScriptedModel(usage=Usage(1000, 500)),
        repo=InMemoryRepository(),
        http_client=make_http(),
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://agent"
    ) as http:
        await _chat(http, AUTH_HEADERS)
        resp = await http.get("/agent/admin/usage?days=7", headers=ADMIN_HEADERS)

    assert resp.status_code == 200
    body = resp.json()
    assert body["by_model"] == [
        {
            "model": "scripted",
            "runs": 1,
            "prompt_tokens": 1000,
            "completion_tokens": 500,
            "total_tokens": 1500,
            "cost_usd": 0.002,
        }
    ]


@pytest.mark.asyncio
async def test_admin_memory_requires_admin_and_returns_facts(
    client: httpx.AsyncClient,
) -> None:
    """管理员能看别人记住了什么；普通用户看自己的记忆只能走 /agent/memory/me。"""
    await _chat(client, AUTH_HEADERS, "我家猫叫Lumina，对牛奶过敏")

    denied = await client.get("/agent/admin/memory?user_id=1001", headers=AUTH_HEADERS)
    assert denied.status_code == 403

    resp = await client.get("/agent/admin/memory?user_id=1001", headers=ADMIN_HEADERS)
    assert resp.status_code == 200
    keys = {f["key"] for f in resp.json()["facts"]}
    assert "allergy" in keys
    assert "pet_name" in keys


@pytest.mark.asyncio
async def test_forged_header_role_is_ignored_in_backend_mode() -> None:
    """backend 模式：角色来自 /auth/current（user），请求头写 admin 也不放行。"""
    app = create_app(
        make_settings(auth_mode="backend"),
        model=ScriptedModel(),
        repo=InMemoryRepository(),
        http_client=make_http(),
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://agent"
    ) as http:
        resp = await http.get(
            "/agent/admin/sessions",
            headers={"satoken": "token-1001", "x-user-id": "9001", "x-user-role": "admin"},
        )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_admin_tasks_reports_disabled_when_backend_off(
    client: httpx.AsyncClient,
) -> None:
    """`TASK_BACKEND=off` 不是故障：要能一眼看出「没启用」，而不是以为队列空了。"""
    denied = await client.get("/agent/admin/tasks", headers=AUTH_HEADERS)
    assert denied.status_code == 403

    resp = await client.get("/agent/admin/tasks", headers=ADMIN_HEADERS)
    assert resp.status_code == 200
    body = resp.json()
    assert body["enabled"] is False
    assert body["backend"] == "off"
    assert {t["topic"] for t in body["topics"]} == {
        TOPIC_MEMORY_OBSERVE,
        TOPIC_AUDIT_TOOL,
        TOPIC_DOC_INGEST,
    }


@pytest.mark.asyncio
async def test_admin_replays_dead_letters(settings) -> None:
    """死信要能被放回队列重试，且 attempt 归零——否则一失败又立刻进死信。"""
    queue = InProcessTaskQueue(topic=TOPIC_AUDIT_TOOL, max_attempts=2, retry_base_s=0.0, retry_cap_s=0.0)
    # 造一条死信：取出来两次都 nack（B4 起失败先进退避队列，要显式到期搬回）
    await queue.publish(TOPIC_AUDIT_TOOL, key="run:tool", payload={"name": "get_pet_profile"})
    for _ in range(2):
        message = await queue.receive(TOPIC_AUDIT_TOOL, timeout_s=0.05)
        assert message is not None
        await queue.nack(message, error="boom")
        await queue.retry_due([TOPIC_AUDIT_TOOL], now=time.time() + 3600)

    app = create_app(
        settings,
        model=ScriptedModel(),
        repo=InMemoryRepository(),
        http_client=make_http(),
        task_queue=queue,
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://agent"
    ) as http:
        before = await http.get("/agent/admin/tasks", headers=ADMIN_HEADERS)
        assert before.json()["enabled"] is True
        dead_before = {t["topic"]: t["dead_letters"] for t in before.json()["topics"]}
        assert dead_before[TOPIC_AUDIT_TOOL] == 1

        denied = await http.post(
            "/agent/admin/tasks/dead-letters/replay",
            json={"topic": TOPIC_AUDIT_TOOL},
            headers=AUTH_HEADERS,
        )
        assert denied.status_code == 403

        replay = await http.post(
            "/agent/admin/tasks/dead-letters/replay",
            json={"topic": TOPIC_AUDIT_TOOL},
            headers=ADMIN_HEADERS,
        )
        assert replay.status_code == 200
        assert replay.json() == {"topic": TOPIC_AUDIT_TOOL, "replayed": 1}

        after = await http.get("/agent/admin/tasks", headers=ADMIN_HEADERS)
        dead_after = {t["topic"]: t["dead_letters"] for t in after.json()["topics"]}
        assert dead_after[TOPIC_AUDIT_TOOL] == 0

        unknown = await http.post(
            "/agent/admin/tasks/dead-letters/replay",
            json={"topic": "agent.nope"},
            headers=ADMIN_HEADERS,
        )
        assert unknown.status_code == 400

    replayed = await queue.receive(TOPIC_AUDIT_TOOL, timeout_s=0.05)
    assert replayed is not None and replayed.attempt == 1


@pytest.mark.asyncio
async def test_admin_deletes_user_memory_with_audit() -> None:
    """客服场景：管理员替用户删掉抽错的事实，必须留审计。"""
    repo = InMemoryRepository()
    await repo.upsert_memory_fact(
        MemoryFact(id="", user_id="1001", key="allergy", value="牛奶", confidence=0.9)
    )
    app = create_app(
        make_settings(), model=ScriptedModel(), repo=repo, http_client=make_http()
    )
    # create_app 会重置 root handler（结构化日志接管），caplog 抓不到；
    # 这里直接挂在 `agent.admin` logger 上，只关心"有没有记这条审计"。
    records: list[logging.LogRecord] = []

    class _Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    handler = _Capture()
    admin_log = logging.getLogger("agent.admin")
    admin_log.addHandler(handler)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://agent"
        ) as http:
            denied = await http.delete(
                "/agent/admin/memory",
                params={"user_id": "1001", "key": "allergy"},
                headers=AUTH_HEADERS,
            )
            assert denied.status_code == 403

            missing = await http.delete(
                "/agent/admin/memory",
                params={"user_id": "1001", "key": "food_like"},
                headers=ADMIN_HEADERS,
            )
            assert missing.status_code == 404

            removed = await http.delete(
                "/agent/admin/memory",
                params={"user_id": "1001", "key": "allergy"},
                headers=ADMIN_HEADERS,
            )
            assert removed.status_code == 200
            assert removed.json() == {"deleted": True, "key": "allergy"}
    finally:
        admin_log.removeHandler(handler)

    assert await repo.list_memory_facts("1001", None) == []
    # log_event 把业务字段放在 `record.ctx` 里（不污染 LogRecord 内置属性）
    audits = [r for r in records if r.msg == "admin.access"]
    assert any(getattr(r, "ctx", {}).get("scope") == "memory.delete" for r in audits)


@pytest.mark.asyncio
async def test_admin_graph_has_three_layers() -> None:
    """宠物 — 事实 — 事件：三层都要有节点，边都挂在宠物节点上。"""
    repo = InMemoryRepository()
    for key, value in (("pet_name", "Lumina"), ("allergy", "牛奶")):
        await repo.upsert_memory_fact(
            MemoryFact(id="", user_id="1001", key=key, value=value, confidence=0.9)
        )
    app = create_app(
        make_settings(), model=ScriptedModel(), repo=repo, http_client=make_http()
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://agent"
    ) as http:
        # 造一条真实 run，让"事件"层有东西可画
        await http.post("/agent/chat", json={"message": "你好"}, headers=AUTH_HEADERS)

        denied = await http.get("/agent/admin/graph?user_id=1001", headers=AUTH_HEADERS)
        assert denied.status_code == 403

        resp = await http.get("/agent/admin/graph?user_id=1001", headers=ADMIN_HEADERS)
        assert resp.status_code == 200
        body = resp.json()
        kinds = [node["kind"] for node in body["nodes"]]
        assert kinds.count("pet") == 1
        assert kinds.count("fact") == 2
        assert kinds.count("event") == 1

        pet_id = next(n["id"] for n in body["nodes"] if n["kind"] == "pet")
        assert all(edge["source"] == pet_id for edge in body["edges"])
        assert {edge["kind"] for edge in body["edges"]} == {"remembered", "happened"}


# ------------------------------------------------- S1.71 管理端分页/上限对齐（与对外契约一致）


@pytest.mark.asyncio
async def test_admin_sessions_default_page_size_is_10(
    client: httpx.AsyncClient, repo: InMemoryRepository
) -> None:
    """管理端会话列表默认每页 10 条（不是 20）；page_size 上限仍是 50。"""
    for index in range(12):
        await repo.get_or_create_session(None, "1001", None, "app", f"分页会话 {index:02d}")

    default = await client.get(
        "/agent/admin/sessions", params={"user_id": "1001"}, headers=ADMIN_HEADERS
    )
    assert default.status_code == 200
    body = default.json()
    assert body["page"] == 1
    assert body["page_size"] == 10
    assert body["total"] == 12
    assert len(body["items"]) == 10
    assert all(item["user_id"] == "1001" for item in body["items"])

    # 第二页接下剩下的 2 条：分页窗口对得上 total，不重不漏。
    second = (
        await client.get(
            "/agent/admin/sessions",
            params={"user_id": "1001", "page": 2},
            headers=ADMIN_HEADERS,
        )
    ).json()
    assert second["page"] == 2
    assert second["page_size"] == 10
    assert second["total"] == 12
    assert len(second["items"]) == 2
    first_ids = {item["id"] for item in body["items"]}
    second_ids = {item["id"] for item in second["items"]}
    assert first_ids.isdisjoint(second_ids)
    assert len(first_ids | second_ids) == 12

    # 上限 50 仍合法：一次能拿全 12 条。
    at_max = await client.get(
        "/agent/admin/sessions",
        params={"user_id": "1001", "page_size": 50},
        headers=ADMIN_HEADERS,
    )
    assert at_max.status_code == 200
    assert at_max.json()["page_size"] == 50
    assert len(at_max.json()["items"]) == 12

    # 51 越界（page_size 上限仍是 50）：参数校验直接 422。
    too_large = await client.get(
        "/agent/admin/sessions",
        params={"user_id": "1001", "page_size": 51},
        headers=ADMIN_HEADERS,
    )
    assert too_large.status_code == 422


@pytest.mark.asyncio
async def test_admin_profile_versions_limit_bounds(
    client: httpx.AsyncClient, repo: InMemoryRepository
) -> None:
    """画像版本历史默认 10 条，上限收到 20：limit=20 合法、21 → 422。"""
    for version in range(1, 16):
        await repo.save_profile_snapshot(
            ProfileSnapshot(
                id=f"pv-{version}",
                user_id="1001",
                pet_id=None,
                version=version,
                data={"summary": f"画像 v{version}"},
            )
        )

    default = await client.get(
        "/agent/admin/profile/versions", params={"user_id": "1001"}, headers=ADMIN_HEADERS
    )
    assert default.status_code == 200
    body = default.json()
    assert body["total"] == 10
    # 新 → 旧：默认取最近 10 个版本（15..6）。
    assert [item["version"] for item in body["items"]] == list(range(15, 5, -1))

    # limit=20 合法：15 个版本全部返回。
    at_max = await client.get(
        "/agent/admin/profile/versions",
        params={"user_id": "1001", "limit": 20},
        headers=ADMIN_HEADERS,
    )
    assert at_max.status_code == 200
    assert at_max.json()["total"] == 15
    assert [item["version"] for item in at_max.json()["items"]] == list(range(15, 0, -1))

    # 21 越界（旧上限 50 已不再接受）；0 也不合法。
    for bad in ("21", "0", "-1"):
        response = await client.get(
            "/agent/admin/profile/versions",
            params={"user_id": "1001", "limit": bad},
            headers=ADMIN_HEADERS,
        )
        assert response.status_code == 422, bad


@pytest.mark.asyncio
async def test_admin_memory_limit_default_and_bounds(
    client: httpx.AsyncClient, repo: InMemoryRepository
) -> None:
    """管理端看记忆：默认 limit 20；上限 50；0 与 51 都是 422。"""
    total = 25
    for index in range(total):
        await repo.upsert_memory_fact(
            MemoryFact(
                id="",
                user_id="1001",
                key=f"admin_fact_{index:02d}",
                value=f"值 {index}",
                confidence=round(0.90 - index / 100, 2),
            )
        )
    # 诱饵：别的用户的事实无论 limit 多大都不该混进来。
    await repo.upsert_memory_fact(
        MemoryFact(
            id="", user_id="2002", key="someone_else", value="不该出现", confidence=0.99
        )
    )

    default = await client.get(
        "/agent/admin/memory", params={"user_id": "1001"}, headers=ADMIN_HEADERS
    )
    assert default.status_code == 200
    body = default.json()
    assert len(body["facts"]) == 20
    assert [item["key"] for item in body["facts"]] == [
        f"admin_fact_{index:02d}" for index in range(20)
    ]

    at_max = await client.get(
        "/agent/admin/memory",
        params={"user_id": "1001", "limit": 50},
        headers=ADMIN_HEADERS,
    )
    assert at_max.status_code == 200
    facts_at_max = at_max.json()["facts"]
    assert len(facts_at_max) == total
    assert {item["key"] for item in facts_at_max} == {
        f"admin_fact_{index:02d}" for index in range(total)
    }
    assert all(item["key"] != "someone_else" for item in facts_at_max)

    # 小 limit 仍按置信度降序截断。
    small = await client.get(
        "/agent/admin/memory",
        params={"user_id": "1001", "limit": 1},
        headers=ADMIN_HEADERS,
    )
    assert small.status_code == 200
    assert [item["key"] for item in small.json()["facts"]] == ["admin_fact_00"]

    # 0 与 51 越界 → 422（limit 取 1–50；0 不是"取全部"）。
    for bad in ("0", "51"):
        response = await client.get(
            "/agent/admin/memory",
            params={"user_id": "1001", "limit": bad},
            headers=ADMIN_HEADERS,
        )
        assert response.status_code == 422, bad


@pytest.mark.asyncio
async def test_admin_graph_limit_bounds_and_defaults(
    client: httpx.AsyncClient, repo: InMemoryRepository
) -> None:
    """图谱默认 3 个会话 × 每会话最近 3 条 run；两参数取值 1–10，11 → 422。"""
    for session_index in range(5):
        session = await repo.get_or_create_session(
            None, "1001", None, "app", f"图谱会话 {session_index:02d}"
        )
        for _ in range(5):
            await repo.start_run(
                Run(
                    id="",
                    session_id=session.id,
                    user_message_id="",
                    route=Route.L1,
                    intent=Intent.CHAT,
                    model="scripted",
                    user_id="1001",
                )
            )

    default = await client.get(
        "/agent/admin/graph", params={"user_id": "1001"}, headers=ADMIN_HEADERS
    )
    assert default.status_code == 200
    kinds = [node["kind"] for node in default.json()["nodes"]]
    assert kinds.count("pet") == 1
    assert kinds.count("fact") == 0
    # 5 个会话 × 5 条 run 里只取默认的 3 × 3：多画或少画都说明默认值没对齐。
    assert kinds.count("event") == 3 * 3

    # 上下界 1 合法：单会话单 run 只画 1 个事件。
    one = await client.get(
        "/agent/admin/graph",
        params={"user_id": "1001", "sessions": 1, "runs_per_session": 1},
        headers=ADMIN_HEADERS,
    )
    assert one.status_code == 200
    assert [n["kind"] for n in one.json()["nodes"]].count("event") == 1

    # 上界 10 合法：5 个会话 × 5 条 run 全部纳入（25 个事件）。
    full = await client.get(
        "/agent/admin/graph",
        params={"user_id": "1001", "sessions": 10, "runs_per_session": 10},
        headers=ADMIN_HEADERS,
    )
    assert full.status_code == 200
    assert [n["kind"] for n in full.json()["nodes"]].count("event") == 25

    # 11 越界 → 422；两个参数各自校验，不能只拦其中一个。
    for params in (
        {"user_id": "1001", "sessions": 11},
        {"user_id": "1001", "runs_per_session": 11},
        {"user_id": "1001", "sessions": 0},
        {"user_id": "1001", "runs_per_session": 0},
    ):
        response = await client.get(
            "/agent/admin/graph", params=params, headers=ADMIN_HEADERS
        )
        assert response.status_code == 422, params
