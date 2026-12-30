"""S1.73 输入边界 / AdminRunOut.error_code / list_messages limit：HTTP 层回归。

memory 仓储常驻；设置 `PET_AGENT_TEST_MYSQL_DSN` 后同一批用例自动在真 MySQL 上再跑一遍
（与 `test_repository_contract.py` 的 `repo` 夹具同一思路，覆盖 6 个 admin user_id 入口、
`q` 字面检索、非规范 session path 404、管理端详情 error_code 与 App API 不变）。
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import AsyncIterator, Callable
from urllib.parse import quote

import httpx
import pytest
from conftest import AUTH_HEADERS, make_http, make_settings

from app.api import create_app
from app.domain.models import (
    Intent,
    MemoryFact,
    Message,
    ProfileSnapshot,
    Role,
    Route,
    Run,
    RunStatus,
    Step,
    StepKind,
    StepStatus,
    Usage,
)
from app.llm import ScriptedModel
from app.storage import AgentRepository, InMemoryRepository, MySqlRepository

ADMIN_HEADERS = {"satoken": "token-admin", "x-user-id": "9001", "x-user-role": "admin"}

_MYSQL_DSN = os.environ.get("PET_AGENT_TEST_MYSQL_DSN", "")
_FACTORIES: list[tuple[str, Callable[[], AgentRepository]]] = [("memory", InMemoryRepository)]
if _MYSQL_DSN:
    _FACTORIES.append(("mysql", lambda: MySqlRepository(_MYSQL_DSN)))

_RUN_TAG = f"S{time.time_ns() // 1_000 % 100_000_000}"
_UID_BASE = (time.time_ns() // 1_000) * 100
_uid_counter = 0


def _fresh_user_id() -> str:
    """真库多用例共享：按进程生成不重复的规范十进制 user_id（时间戳基数 + 计数）。"""
    global _uid_counter
    _uid_counter += 1
    return str(_UID_BASE + _uid_counter)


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


async def _chat_session(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    text: str = "你好呀",
    *,
    session_id: str | None = None,
) -> tuple[int, str | None]:
    """发一条消息，返回 (HTTP 状态码, route 事件里的 session_id)。"""
    payload: dict[str, object] = {"message": text, "channel": "app"}
    if session_id is not None:
        payload["session_id"] = session_id
    resp = await client.post("/agent/chat", json=payload, headers=headers)
    sid: str | None = None
    for block in resp.text.split("\n\n"):
        if "event: route" in block:
            for line in block.splitlines():
                if line.startswith("data: "):
                    sid = json.loads(line[6:])["session_id"]
    return resp.status_code, sid


# 5 个 user_id 必填入口 + 1 个 user_id 可选入口（admin/sessions 另行断言「缺省/纯空白不筛」）。
_REQUIRED_ENDPOINTS: tuple[tuple[str, str, dict[str, str]], ...] = (
    ("GET", "/agent/admin/profile", {}),
    ("GET", "/agent/admin/profile/versions", {}),
    ("GET", "/agent/admin/memory", {}),
    ("DELETE", "/agent/admin/memory", {"key": "any-key"}),
    ("GET", "/agent/admin/graph", {}),
)
_OPTIONAL_ENDPOINT: tuple[str, str, dict[str, str]] = ("GET", "/agent/admin/sessions", {})

# 非法 user_id：字母 / 字面 %20 / 小数 / 科学计数 / 负数 / 加号 / 0 / 全角 / 阿拉伯-印度数字 /
# 超长（Query max_length=32）/ 超出 BIGINT / 数字中间夹空格。
_BAD_USER_IDS = (
    "abc",
    "%20",
    "12.5",
    "1e3",
    "-1",
    "+123",
    "0",
    "00",
    "9223372036854775808",
    "9" * 33,
    "１２３",
    "١٢٣",
    "1 23",
)


async def test_admin_required_user_id_rejects_invalid_values(
    http_env: tuple[httpx.AsyncClient, AgentRepository],
) -> None:
    client, repo = http_env
    uid = _fresh_user_id()
    session = await repo.get_or_create_session(None, uid, None, "app", f"边界校验 {_RUN_TAG}")
    assert session.id

    for method, path, extra in _REQUIRED_ENDPOINTS:
        # 缺参 / 空串 / 纯空白：全部 422（JSON 校验错误体，不是 500）。
        for params in ({}, {"user_id": ""}, {"user_id": "   "}, {"user_id": "\t "}):
            resp = await client.request(method, path, params={**extra, **params}, headers=ADMIN_HEADERS)
            assert resp.status_code == 422, (method, path, params)
            assert "detail" in resp.json(), (method, path, params)

        for bad in _BAD_USER_IDS:
            resp = await client.request(method, path, params={**extra, "user_id": bad}, headers=ADMIN_HEADERS)
            assert resp.status_code == 422, (method, path, bad)
            assert "detail" in resp.json(), (method, path, bad)

        # "+" 不是十进制数字：即使后缀是合法账号也必须拒绝（允许前导零，不允许加号）。
        resp = await client.request(
            method, path, params={**extra, "user_id": f"+{uid}"}, headers=ADMIN_HEADERS
        )
        assert resp.status_code == 422, (method, path, "+uid")


async def test_admin_sessions_user_id_optional_and_literal_q(
    http_env: tuple[httpx.AsyncClient, AgentRepository],
) -> None:
    client, repo = http_env
    uid = _fresh_user_id()
    other = _fresh_user_id()
    tag = f"Q{_RUN_TAG}"
    titles = {
        "percent": f"{tag} 100% 纯肉",
        "plain": f"{tag} 1000 纯肉",
        "underscore": f"{tag} a_b 测试",
        "plain_x": f"{tag} axb 测试",
        "bang": f"{tag} 猫!重要",
        "bang2": f"{tag} 惊叹!!双",
        "backslash": f"{tag} Back\\slash",
        "mixed": f"{tag} 混合%_结束",
        "mixed_decoy": f"{tag} 混合%X_结束",
        "case_cn": f"{tag} CASE Mixed 中文",
    }
    seeded: dict[str, str] = {}
    for name, title in titles.items():
        seeded[name] = (await repo.get_or_create_session(None, uid, None, "app", title)).id
    other_session = (await repo.get_or_create_session(None, other, None, "app", f"{tag} 别人的 100% 纯肉")).id

    # admin/sessions 不传 user_id / 空串 / 纯空白：一律不筛（总数与缺省调用一致）。
    base = await client.get("/agent/admin/sessions", headers=ADMIN_HEADERS)
    assert base.status_code == 200
    for blank in ("", "   ", "\t "):
        resp = await client.get("/agent/admin/sessions", params={"user_id": blank}, headers=ADMIN_HEADERS)
        assert resp.status_code == 200, blank
        assert resp.json()["total"] == base.json()["total"], blank

    # 用唯一 tag 限定范围，避免真库里其它用例数据干扰；缺省 user_id 时应包含两个账号。
    unfiltered = await client.get(
        "/agent/admin/sessions", params={"q": tag, "page_size": 50}, headers=ADMIN_HEADERS
    )
    assert unfiltered.status_code == 200
    body = unfiltered.json()
    assert body["total"] == len(titles) + 1
    assert {item["id"] for item in body["items"]} == set(seeded.values()) | {other_session}
    for blank in ("", "   "):
        resp = await client.get(
            "/agent/admin/sessions",
            params={"q": tag, "page_size": 50, "user_id": blank},
            headers=ADMIN_HEADERS,
        )
        assert resp.status_code == 200, blank
        assert resp.json()["total"] == len(titles) + 1, blank

    # 规范 user_id 过滤生效（带前导零同样规范成同一账号）。
    filtered = await client.get(
        "/agent/admin/sessions",
        params={"q": tag, "page_size": 50, "user_id": f"0{uid}"},
        headers=ADMIN_HEADERS,
    )
    assert filtered.status_code == 200
    filtered_body = filtered.json()
    assert filtered_body["total"] == len(titles)
    assert {item["id"] for item in filtered_body["items"]} == set(seeded.values())
    assert all(item["user_id"] == uid for item in filtered_body["items"])

    # admin/sessions 的 user_id 非法值同样 422（可选 ≠ 可乱传）。
    for bad in _BAD_USER_IDS:
        resp = await client.get("/agent/admin/sessions", params={"user_id": bad}, headers=ADMIN_HEADERS)
        assert resp.status_code == 422, bad
        assert "detail" in resp.json(), bad

    async def ids_for(q: str) -> set[str]:
        resp = await client.get(
            "/agent/admin/sessions",
            params={"q": q, "page_size": 50, "user_id": f"0{uid}"},
            headers=ADMIN_HEADERS,
        )
        assert resp.status_code == 200, q
        payload = resp.json()
        assert payload["total"] == len(payload["items"]), q
        return {item["id"] for item in payload["items"]}

    # 期望值用 Python 字面规则算：MySQL LIKE 若把 % _ ! \ 当通配/转义，或排序规则不区分大小写，
    # 结果就会与 memory 的 `q in title.lower()` 对不上。
    def expected(needle: str) -> set[str]:
        lowered = needle.strip().lower()
        if not lowered:
            return set(seeded.values())
        return {seeded[name] for name, title in titles.items() if lowered in title.lower()}

    for q in (
        f"{tag} %",
        f"{tag} %_",
        f"{tag} _b",
        f"{tag} !",
        f"{tag} !!",
        f"{tag} Back\\",
        f"{tag} 100%",
        f"  {tag} 100%  ",
        f"{tag} case mixed",
        f"{tag} 纯肉",
        f"  {tag} 混合%_结束  ",
        "   ",
        "",
    ):
        assert await ids_for(q) == expected(q), q


async def test_admin_sessions_q_unicode_casefold_matches_across_repositories(
    http_env: tuple[httpx.AsyncClient, AgentRepository],
) -> None:
    """S1.75：管理端 `q` 的极端 Unicode 折叠经 HTTP 层在 memory / MySQL 上同一结果。

    覆盖 ß/ẞ↔ss、希腊终 sigma ς↔σ、İ 与纯 ASCII i、全角/半角（不 NFKC）、
    café 预组合/分解（NFC）、连字 ﬁ、NBSP 全角空格 strip、过滤后分页；
    DSN 开启时 http_env 会在真 MySQL 上再跑一遍。
    """
    client, repo = http_env
    uid = _fresh_user_id()
    other = _fresh_user_id()
    tag = f"V{_RUN_TAG}"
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
    }
    seeded: dict[str, str] = {}
    for name, title in titles.items():
        seeded[name] = (await repo.get_or_create_session(None, uid, None, "app", title)).id
    other_session = (
        await repo.get_or_create_session(None, other, None, "app", f"{tag} StrAße 别人的")
    ).id

    async def ids_for(q: str) -> set[str]:
        resp = await client.get(
            "/agent/admin/sessions",
            params={"q": q, "page_size": 50, "user_id": uid},
            headers=ADMIN_HEADERS,
        )
        assert resp.status_code == 200, (q, resp.text)
        payload = resp.json()
        assert payload["total"] == len(payload["items"]), q
        return {item["id"] for item in payload["items"]}

    def expected(*names: str) -> set[str]:
        return {seeded[name] for name in names}

    all_ids = set(seeded.values())
    cases: tuple[tuple[str, set[str]], ...] = (
        ("STRASSE", expected("strasse_cap", "strasse_upper")),
        ("Straße", expected("strasse_cap", "strasse_upper")),
        ("ß", expected("strasse_cap", "strasse_upper", "sharp_s_upper")),
        ("ẞ", expected("strasse_cap", "strasse_upper", "sharp_s_upper")),
        ("ss", expected("strasse_cap", "strasse_upper", "sharp_s_upper")),
        ("ΟΣ", expected("sigma_upper", "sigma_lower")),
        ("ος", expected("sigma_upper", "sigma_lower")),
        ("ς", expected("sigma_upper", "sigma_lower")),
        ("İstanbul", expected("istanbul_dotted")),
        ("istanbul", expected("istanbul_plain")),
        ("ı", expected("dotless_i")),
        ("ＡＢＣ", expected("fullwidth")),
        ("abc", expected("ascii_abc")),
        ("café", expected("cafe_nfc", "cafe_nfd")),
        ("cafe\u0301", expected("cafe_nfc", "cafe_nfd")),
        ("cafe", set()),
        ("file", expected("fi_ligature", "file_upper")),
        ("\u00a0ΟΣ\u3000", expected("sigma_upper", "sigma_lower")),
        ("   \u00a0\t", all_ids),
        ("   ", all_ids),
        ("不存在的关键词", set()),
        ("%", set()),
        ("_", set()),
        ("\\", set()),
    )
    for q, want in cases:
        assert await ids_for(q) == want, repr(q)

    # 过滤后分页：page=2,page_size=2 时 total 仍为 3（过滤后总数），且只剩最旧那条。
    resp = await client.get(
        "/agent/admin/sessions",
        params={"q": "ss", "page": 2, "page_size": 2, "user_id": uid},
        headers=ADMIN_HEADERS,
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["total"] == 3
    assert [item["id"] for item in payload["items"]] == [seeded["strasse_cap"]]

    # 别的用户的 ß 标题不混入；对方自己的筛选能命中。
    assert other_session not in await ids_for("STRASSE")
    other_resp = await client.get(
        "/agent/admin/sessions",
        params={"q": "STRASSE", "page_size": 50, "user_id": other},
        headers=ADMIN_HEADERS,
    )
    assert other_resp.status_code == 200
    other_payload = other_resp.json()
    assert other_payload["total"] == 1
    assert [item["id"] for item in other_payload["items"]] == [other_session]


async def test_admin_user_id_canonical_forms_work_on_all_endpoints(
    http_env: tuple[httpx.AsyncClient, AgentRepository],
) -> None:
    client, repo = http_env
    uid = _fresh_user_id()
    canonical = f"0{uid}"  # 前导零：规范化后必须仍是同一个账号
    tag = f"C{_RUN_TAG}"
    now_ns = time.time_ns()
    await repo.save_profile_snapshot(
        ProfileSnapshot(id=str(now_ns), user_id=uid, pet_id=None, version=1, data={"summary": "画像 v1"})
    )
    await repo.save_profile_snapshot(
        ProfileSnapshot(id=str(now_ns + 1), user_id=uid, pet_id=None, version=2, data={"summary": "画像 v2"})
    )
    key_keep = f"keep-{uid}"
    key_drop = f"drop-{uid}"
    await repo.upsert_memory_fact(
        MemoryFact(id="", user_id=uid, pet_id=None, key=key_keep, value="喜欢鸡肉", confidence=0.9)
    )
    await repo.upsert_memory_fact(
        MemoryFact(id="", user_id=uid, pet_id=None, key=key_drop, value="怕打雷", confidence=0.8)
    )
    session = await repo.get_or_create_session(None, uid, None, "app", f"{tag} 规范化会话")
    failed = await repo.start_run(
        Run(
            id="",
            session_id=session.id,
            user_message_id="",
            route=Route.L1,
            intent=Intent.CHAT,
            model="m",
            user_id=uid,
        )
    )
    await repo.finish_run(failed.id, RunStatus.FAILED, Usage(4, 0), 30, "模型超时", error_code="model_error")

    # 1) 画像：前导零规范成 canonical uid；首尾空白 strip 后同样接受。
    for params in ({"user_id": canonical}, {"user_id": f"  {canonical}  "}):
        resp = await client.get("/agent/admin/profile", params=params, headers=ADMIN_HEADERS)
        assert resp.status_code == 200, params
        profile = resp.json()
        assert profile["user_id"] == uid
        assert profile["version"] == 2
        assert profile["data"]["summary"] == "画像 v2"

    # 2) 画像版本历史：回显与过滤都是 canonical uid。
    resp = await client.get(
        "/agent/admin/profile/versions", params={"user_id": canonical}, headers=ADMIN_HEADERS
    )
    assert resp.status_code == 200
    versions = resp.json()
    assert versions["total"] == 2
    assert [item["version"] for item in versions["items"]] == [2, 1]
    assert all(item["user_id"] == uid for item in versions["items"])

    # 3) 会话列表：按 canonical uid 过滤到唯一会话。
    resp = await client.get("/agent/admin/sessions", params={"user_id": canonical}, headers=ADMIN_HEADERS)
    assert resp.status_code == 200
    sessions_body = resp.json()
    assert sessions_body["total"] == 1
    assert [item["id"] for item in sessions_body["items"]] == [session.id]
    assert sessions_body["items"][0]["user_id"] == uid

    # 4) 记忆读取：两条事实都在，键值不变。
    resp = await client.get("/agent/admin/memory", params={"user_id": canonical}, headers=ADMIN_HEADERS)
    assert resp.status_code == 200
    facts = {item["key"]: item["value"] for item in resp.json()["facts"]}
    assert facts == {key_keep: "喜欢鸡肉", key_drop: "怕打雷"}

    # 5) 记忆删除：用带前导零的 user_id 只能删到目标账号的那一条。
    resp = await client.delete(
        "/agent/admin/memory",
        params={"user_id": canonical, "key": key_drop},
        headers=ADMIN_HEADERS,
    )
    assert resp.status_code == 200
    assert resp.json() == {"deleted": True, "key": key_drop}
    after = await client.get("/agent/admin/memory", params={"user_id": uid}, headers=ADMIN_HEADERS)
    assert [item["key"] for item in after.json()["facts"]] == [key_keep]

    # 6) 图谱：回显规范化后的 user_id，剩余事实与 run 事件都在。
    resp = await client.get("/agent/admin/graph", params={"user_id": canonical}, headers=ADMIN_HEADERS)
    assert resp.status_code == 200
    graph = resp.json()
    assert graph["user_id"] == uid
    assert graph["pet_id"] is None
    node_ids = {node["id"] for node in graph["nodes"]}
    assert f"fact:{key_keep}" in node_ids
    assert f"fact:{key_drop}" not in node_ids
    assert f"run:{failed.id}" in node_ids

    # 六个入口都拒绝 "+" 前缀（不是十进制）：不能把加号当合法数字。
    for method, path, extra in (*_REQUIRED_ENDPOINTS, _OPTIONAL_ENDPOINT):
        resp = await client.request(
            method, path, params={**extra, "user_id": f"+{uid}"}, headers=ADMIN_HEADERS
        )
        assert resp.status_code == 422, (method, path)


_NON_NUMERIC_PATH_IDS = (
    "abc",
    "123abc",
    "12.5",
    "00123",
    " 123",
    "-1",
    "0",
    "１２３",
    "9223372036854775808",
    "9" * 40,
)


async def test_non_numeric_session_path_ids_return_404(
    http_env: tuple[httpx.AsyncClient, AgentRepository],
) -> None:
    """两个会话详情路由收到非规范 session_id 都必须是 404，而不是 500。"""
    client, _repo = http_env
    for raw in _NON_NUMERIC_PATH_IDS:
        encoded = quote(raw, safe="")
        resp = await client.get(f"/agent/sessions/{encoded}/messages", headers=AUTH_HEADERS)
        assert resp.status_code == 404, raw
        assert resp.json()["code"] == "not_found", raw

        resp = await client.get(f"/agent/admin/sessions/{encoded}", headers=ADMIN_HEADERS)
        assert resp.status_code == 404, raw
        assert resp.json()["code"] == "not_found", raw


async def test_non_numeric_episode_delete_returns_404(
    http_env: tuple[httpx.AsyncClient, AgentRepository],
) -> None:
    """`DELETE /agent/memory/me/episodes/{id}`：非规范 episode_id 两个仓储都按不存在 → 404。"""
    client, _repo = http_env
    for raw in ("abc", "12.5", " 123", "-1", "１２３", "9223372036854775808", "9" * 40):
        encoded = quote(raw, safe="")
        resp = await client.delete(f"/agent/memory/me/episodes/{encoded}", headers=AUTH_HEADERS)
        assert resp.status_code == 404, raw
        assert resp.json()["code"] == "not_found", raw


async def test_admin_session_detail_exposes_run_error_code(
    http_env: tuple[httpx.AsyncClient, AgentRepository],
) -> None:
    client, repo = http_env
    uid = _fresh_user_id()
    tag = f"D{_RUN_TAG}"
    session = await repo.get_or_create_session(None, uid, None, "app", f"{tag} 详情会话")
    await repo.add_message(Message(id="", session_id=session.id, role=Role.USER, content="它今天打喷嚏"))
    await repo.add_message(
        Message(id="", session_id=session.id, role=Role.ASSISTANT, content="先观察精神食欲")
    )

    async def start() -> Run:
        return await repo.start_run(
            Run(
                id="",
                session_id=session.id,
                user_message_id="",
                route=Route.L1,
                intent=Intent.CHAT,
                model="m",
                user_id=uid,
            )
        )

    failed = await start()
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
    await repo.finish_run(failed.id, RunStatus.FAILED, Usage(11, 0), 50, "模型超时", error_code="model_error")

    cancelled = await start()
    await repo.finish_run(
        cancelled.id, RunStatus.CANCELLED, Usage(), 9000, "巡检超时", error_code="run_timeout"
    )

    succeeded = await start()
    await repo.finish_run(succeeded.id, RunStatus.SUCCEEDED, Usage(3, 5), 120)

    resp = await client.get(f"/agent/admin/sessions/{session.id}", headers=ADMIN_HEADERS)
    assert resp.status_code == 200
    detail = resp.json()
    assert detail["session"]["id"] == session.id
    assert detail["session"]["user_id"] == uid
    assert len(detail["messages"]) == 2

    runs = {run["id"]: run for run in detail["runs"]}
    assert set(runs) == {failed.id, cancelled.id, succeeded.id}

    # 现有 run 形状字段一个不少（旧前端只读这些字段，不能被新字段挤掉）。
    expected_keys = {
        "id",
        "route",
        "intent",
        "status",
        "prompt_tokens",
        "completion_tokens",
        "total_tokens",
        "latency_ms",
        "error",
        "error_code",
        "steps",
    }
    for run in runs.values():
        assert set(run) == expected_keys

    failed_out = runs[failed.id]
    assert failed_out["status"] == "failed"
    assert failed_out["route"] == "L1"
    assert failed_out["intent"] == "chat"
    assert failed_out["prompt_tokens"] == 11
    assert failed_out["completion_tokens"] == 0
    assert failed_out["total_tokens"] == 11
    assert failed_out["latency_ms"] == 50
    assert failed_out["error"] == "模型超时"
    assert failed_out["error_code"] == "model_error"
    assert [step["seq"] for step in failed_out["steps"]] == [1, 2]
    assert failed_out["steps"][1]["status"] == "error"
    assert failed_out["steps"][1]["error"] == "模型超时"
    assert set(failed_out["steps"][0]) == {"seq", "kind", "name", "status", "latency_ms", "error"}

    cancelled_out = runs[cancelled.id]
    assert cancelled_out["status"] == "cancelled"
    assert cancelled_out["error"] == "巡检超时"
    assert cancelled_out["error_code"] == "run_timeout"
    assert cancelled_out["steps"] == []

    succeeded_out = runs[succeeded.id]
    assert succeeded_out["status"] == "succeeded"
    assert succeeded_out["error"] is None
    assert succeeded_out["error_code"] is None
    assert succeeded_out["prompt_tokens"] == 3
    assert succeeded_out["completion_tokens"] == 5
    assert succeeded_out["total_tokens"] == 8
    assert succeeded_out["steps"] == []


async def test_app_messages_http_limit_guard_unchanged_and_no_error_code(
    http_env: tuple[httpx.AsyncClient, AgentRepository],
) -> None:
    """切片 C 只改仓储层：HTTP 的 limit 仍 ge=1 le=200；App API 不暴露 error_code。"""
    client, repo = http_env
    session = await repo.get_or_create_session(None, "1001", None, "app", f"App 会话 {_RUN_TAG}")
    for index in range(1, 4):
        await repo.add_message(Message(id="", session_id=session.id, role=Role.USER, content=f"消息 {index}"))
    run = await repo.start_run(
        Run(
            id="",
            session_id=session.id,
            user_message_id="",
            route=Route.L1,
            intent=Intent.CHAT,
            model="m",
            user_id="1001",
        )
    )
    await repo.finish_run(run.id, RunStatus.FAILED, Usage(), 20, "模型超时", error_code="model_error")

    for bad in ("0", "-1", "201"):
        resp = await client.get(
            f"/agent/sessions/{session.id}/messages",
            params={"limit": bad},
            headers=AUTH_HEADERS,
        )
        assert resp.status_code == 422, bad

    resp = await client.get(
        f"/agent/sessions/{session.id}/messages", params={"limit": 2}, headers=AUTH_HEADERS
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["session_id"] == session.id
    assert [m["content"] for m in body["messages"]] == ["消息 2", "消息 3"]
    # App API 不变：不向 App 暴露 error_code。
    assert "error_code" not in resp.text

    resp = await client.get(f"/agent/sessions/{session.id}/messages", headers=AUTH_HEADERS)
    assert resp.status_code == 200
    assert len(resp.json()["messages"]) == 3


async def test_chat_with_non_canonical_session_id_does_not_500(
    http_env: tuple[httpx.AsyncClient, AgentRepository],
) -> None:
    """`/agent/chat` 的 session_id 来自客户端（ChatIn 仅 max_length=32）。

    非规范值在 MySQL 无法落 BIGINT 主键：以前 int(sid) 直接 500；现在 MySQL 按「未带会话」
    新建，memory 仍沿用原字符串建会话——两者都不再 500（语义差异见 S1.73 报告残余项）。
    """
    client, repo = http_env
    status, sid = await _chat_session(client, AUTH_HEADERS, "你好呀", session_id="not-a-number")
    assert status == 200
    assert sid
    if isinstance(repo, MySqlRepository):
        assert sid.isascii() and sid.isdigit()
        assert sid != "not-a-number"
