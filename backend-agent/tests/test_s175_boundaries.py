"""S1.75 边界补漏：回放 `Last-Event-ID` 与文档路径 id 规范化。

覆盖两类已审计确认的 500 / 跨仓储不一致：
1. `GET /agent/runs/{run_id}/events` 的 `Last-Event-ID`：`²` / `¹` 等 Unicode 字符
   `.isdigit()` 为真但 `int()` 抛 ValueError→500；`٣` 会被误读成 12；超长数字会触发
   int 字符串位数上限。现在只有 1–19 位 ASCII 十进制且不超 BIGINT 才当游标，其余按 0。
2. `GET/DELETE /agent/documents/{document_id}`：MySQL 仓储直接 `int(document_id)`，
   使 `abc` / 全角 / 超 BIGINT 抛 500，`00123` 命中 123 号文档而 memory 查不到。
   现在 `DocumentService` 入口只允许规范 ASCII 正整数下传仓储，非规范一律按
   「查无此文档」→ 404，memory / MySQL 语义一致；`mysql.py` 不改。

memory 常驻；设置 `PET_AGENT_TEST_MYSQL_DSN` 后同一批 HTTP 用例自动在真 MySQL 上再跑一遍。
"""

from __future__ import annotations

import asyncio
import os
import time
from collections.abc import AsyncIterator, Callable
from typing import Any
from urllib.parse import quote

import httpx
import pytest
from conftest import AUTH_HEADERS, make_http, make_settings, parse_sse

from app.api import create_app
from app.api.routes import MAX_EVENT_SEQ, _parse_last_event_id
from app.llm import ScriptedModel
from app.rag.embedder import HashEmbedder
from app.rag.models import Document, DocumentStatus
from app.rag.ocr import NoopOcr
from app.rag.service import MAX_DOCUMENT_ID, DocumentService, normalize_document_id
from app.storage import AgentRepository, InMemoryRepository, MySqlRepository

_MYSQL_DSN = os.environ.get("PET_AGENT_TEST_MYSQL_DSN", "")
_FACTORIES: list[tuple[str, Callable[[], AgentRepository]]] = [("memory", InMemoryRepository)]
if _MYSQL_DSN:
    _FACTORIES.append(("mysql", lambda: MySqlRepository(_MYSQL_DSN)))

_BIGINT_OVER = "9223372036854775808"  # BIGINT 上限 + 1

# 这些写法在 memory / MySQL 两端都必须按「查无此文档」处理，且绝不能下传仓储。
_NON_CANONICAL_DOCUMENT_IDS: tuple[str, ...] = (
    "",
    "0",
    "00",
    "00123",
    "000123",
    "abc",
    "１２３",
    "²",
    "¹",
    "٣",
    "١٢٣",
    "+123",
    "-1",
    "-123",
    " 123",
    "123 ",
    " ",
    "123.0",
    "1e3",
    "123\n",
    _BIGINT_OVER,
    "9" * 30,
    "9" * 5000,
)

# 路径参数版本（空串与 5000 位超长串另由路由/纯函数用例覆盖，避免无意义的超长 URL）。
_BAD_DOCUMENT_PATH_IDS: tuple[str, ...] = (
    "abc",
    "00123",
    "000123",
    "１２３",
    "²",
    "¹",
    "٣",
    "١٢٣",
    "+123",
    "-1",
    " 123",
    "123 ",
    " ",
    "0",
    "00",
    "123.0",
    "1e3",
    _BIGINT_OVER,
    "9" * 30,
)

# `Last-Event-ID` 的非规范/恶意 header：用原始字节发请求，避开 httpx 对 str header 的
# ASCII 编码限制；Starlette 会按 latin-1 把 b"\xb2" 解成 "²"（审计中的真实触发路径）。
_BAD_LAST_EVENT_IDS: tuple[bytes, ...] = (
    b"\xb2",  # latin-1 "²"：isdigit()=True、isascii()=False
    b"\xb9",  # latin-1 "¹"
    "٣".encode(),  # wire 上是 UTF-8 字节，按 latin-1 到达是乱码，同样必须拒绝
    "１２３".encode(),
    b"abc",
    b"",
    b"   ",
    b"-1",
    b"+3",
    b"3.0",
    _BIGINT_OVER.encode(),
    b"9" * 20,
    b"9" * 5000,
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


def _raw_headers(name: str, raw_value: bytes) -> list[tuple[bytes, bytes]]:
    """认证头保持 ASCII，额外塞一个原始字节 header 值（可携带非 ASCII 字节）。"""
    headers = [(key.encode("ascii"), value.encode("ascii")) for key, value in AUTH_HEADERS.items()]
    headers.append((name.encode("ascii"), raw_value))
    return headers


async def _chat_run(
    client: httpx.AsyncClient,
) -> tuple[str, list[dict[str, Any]]]:
    """跑一轮真实 chat，返回 (run_id, 实时流事件)。默认 ScriptedModel：route/2×delta/done。"""
    response = await client.post("/agent/chat", json={"message": "你好"}, headers=AUTH_HEADERS)
    assert response.status_code == 200, response.text
    events = parse_sse(response.text)
    assert [event["event"] for event in events] == ["route", "delta", "delta", "done"]
    assert [event["id"] for event in events] == [1, 2, 3, 4]
    run_id = events[0]["data"]["run_id"]
    assert run_id
    return run_id, events


async def _settled_terminal_events(client: httpx.AsyncClient, url: str) -> list[dict[str, Any]]:
    """等到**落盘的真实终止事件**出现在事件日志里，再返回快照。

    真 MySQL 下 `finish_run(SUCCEEDED)` 在 `_observe` 之前、真实 done 在 `_observe`
    之后才入日志；chat 请求的 follow 端会在这段毫秒级窗口里先按库内终态合成一条
    `from_db` done（`replayed=true`，steps/usage 为空）。因此 chat 流收到 done 的
    那一刻，事件日志可能还只有 3 条；紧接的无 header 回放（只读日志、不合成）就会
    少一条 done。这里轮询到日志里真的出现 done 为止，避免把该既有时序当作本切片
    的契约；同时也不拿 chat 流的合成 done 与日志里的真实 done 做相等比较。
    """
    deadline = time.monotonic() + 10.0
    last: list[dict[str, Any]] = []
    while True:
        response = await client.get(url, headers=AUTH_HEADERS)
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
        (None, 0),
        ("", 0),
        (" ", 0),
        ("  3", 0),
        ("3 ", 0),
        ("-1", 0),
        ("+3", 0),
        ("abc", 0),
        ("3.0", 0),
        ("²", 0),
        ("¹", 0),
        ("٣", 0),
        ("١٢", 0),
        ("１２３", 0),
        ("9" * 19, 0),  # 19 位但超过 BIGINT
        ("9" * 20, 0),  # 超长
        ("9" * 5000, 0),  # 超长：必须在 int() 之前按长度拒绝，不能触发 int 位数上限
        (str(MAX_EVENT_SEQ + 1), 0),
        ("0", 0),
        ("1", 1),
        ("3", 3),
        ("03", 3),
        (str(MAX_EVENT_SEQ), MAX_EVENT_SEQ),
    ],
)
def test_parse_last_event_id_only_accepts_ascii_decimal(raw: str | None, expected: int) -> None:
    assert _parse_last_event_id(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1", "1"),
        ("123", "123"),
        (str(MAX_DOCUMENT_ID), str(MAX_DOCUMENT_ID)),
        (None, None),
        ("", None),
        ("0", None),
        ("00", None),
        ("00123", None),
        ("abc", None),
        ("１２３", None),
        ("²", None),
        ("¹", None),
        ("٣", None),
        ("١٢٣", None),
        ("+123", None),
        ("-1", None),
        ("-123", None),
        (" 123", None),
        ("123 ", None),
        ("123\n", None),
        ("123.0", None),
        ("1e3", None),
        (str(MAX_DOCUMENT_ID + 1), None),
        ("9" * 30, None),
        ("9" * 5000, None),
    ],
)
def test_normalize_document_id_only_accepts_canonical_ascii(raw: str | None, expected: str | None) -> None:
    assert normalize_document_id(raw) == expected


async def test_document_service_blocks_non_canonical_id_before_repository(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    """非规范 id 必须在 service 被拦下：既不到 memory，也不会让 MySQL 执行 int()。"""
    repo = InMemoryRepository()
    seen: list[tuple[str, str]] = []
    original_get = repo.get_document
    original_delete = repo.delete_document

    async def spy_get(user_id: str, document_id: str) -> Document | None:
        seen.append(("get", document_id))
        return await original_get(user_id, document_id)

    async def spy_delete(user_id: str, document_id: str) -> bool:
        seen.append(("delete", document_id))
        return await original_delete(user_id, document_id)

    monkeypatch.setattr(repo, "get_document", spy_get)
    monkeypatch.setattr(repo, "delete_document", spy_delete)

    service = DocumentService(repo, HashEmbedder(dim=32), storage_dir=tmp_path / "docs", ocr=NoopOcr())
    document = Document(
        id="123",
        user_id="1001",
        name="边界.txt",
        mime="text/plain",
        sha256="s175-boundary-sha",
        storage_key="1001/s175-boundary-sha",
    )
    await repo.create_document(document)

    for bad in _NON_CANONICAL_DOCUMENT_IDS:
        assert await service.get("1001", bad) is None, bad
        assert await service.delete("1001", bad) is False, bad
    assert seen == []  # 非规范 id 根本没有下传仓储

    # 00123 这种前导零写法也没有误删规范 id「123」
    assert await service.get("1001", "123") is document
    assert await service.get("1001", "00123") is None
    assert await service.delete("1001", "00123") is False
    assert await service.get("1001", "123") is document
    assert await service.delete("1001", "123") is True
    assert await service.get("1001", "123") is None
    assert seen == [("get", "123"), ("get", "123"), ("delete", "123"), ("get", "123")]


# ---------------------------------------------------------------- 回放 Last-Event-ID（HTTP）


async def test_replay_non_canonical_last_event_id_equals_no_header(
    http_env: tuple[httpx.AsyncClient, AgentRepository],
) -> None:
    client, _repo = http_env
    run_id, _chat_events = await _chat_run(client)
    url = f"/agent/runs/{run_id}/events"

    full = await _settled_terminal_events(client, url)
    assert [event["event"] for event in full] == ["route", "delta", "delta", "done"]
    assert [event["id"] for event in full] == [1, 2, 3, 4]

    for raw in _BAD_LAST_EVENT_IDS:
        response = await client.get(url, headers=_raw_headers("Last-Event-ID", raw))
        assert response.status_code == 200, (raw, response.status_code, response.text)
        assert parse_sse(response.text) == full, raw


async def test_replay_valid_last_event_id_and_after_precedence(
    http_env: tuple[httpx.AsyncClient, AgentRepository],
) -> None:
    client, _repo = http_env
    run_id, _chat_events = await _chat_run(client)
    url = f"/agent/runs/{run_id}/events"

    async def replay(headers: dict[str, str], params: dict[str, int] | None = None) -> list[dict[str, Any]]:
        response = await client.get(url, headers=headers, params=params or {})
        assert response.status_code == 200, response.text
        return parse_sse(response.text)

    full = await _settled_terminal_events(client, url)
    assert [event["event"] for event in full] == ["route", "delta", "delta", "done"]

    # Last-Event-ID: 0 与无 header 等价；"1" 保留原有 after=1 语义
    assert await replay({**AUTH_HEADERS, "Last-Event-ID": "0"}) == full
    after_one = await replay({**AUTH_HEADERS, "Last-Event-ID": "1"})
    assert [event["id"] for event in after_one] == [2, 3, 4]
    assert [event["event"] for event in after_one] == ["delta", "delta", "done"]

    # "3" 只回 seq>3 的 done，事件内容与完整流最后一条一致
    only_done = await replay({**AUTH_HEADERS, "Last-Event-ID": "3"})
    assert [event["event"] for event in only_done] == ["done"]
    assert only_done[0]["id"] == 4
    assert only_done[0]["data"] == full[-1]["data"]

    # 查询参数 after 存在时始终优先于 header（含 after=0 这种 falsy 值）
    by_after = await replay(AUTH_HEADERS, {"after": 2})
    assert [event["event"] for event in by_after] == ["delta", "done"]
    assert [event["id"] for event in by_after] == [3, 4]
    assert await replay({**AUTH_HEADERS, "Last-Event-ID": "3"}, {"after": 2}) == by_after
    assert await replay({**AUTH_HEADERS, "Last-Event-ID": "3"}, {"after": 0}) == full


# ---------------------------------------------------------------- 文档 id（HTTP）


async def test_document_non_canonical_ids_404_on_both_repositories(
    http_env: tuple[httpx.AsyncClient, AgentRepository],
) -> None:
    client, _repo = http_env
    # 内容带纳秒时间戳：MySQL 模式多轮/多用例共享库时不会被同 sha 去重串到旧文档
    content = f"S1.75 边界测试文档 {time.time_ns()}".encode()
    upload = await client.post(
        "/agent/documents",
        headers=AUTH_HEADERS,
        files={"file": ("边界.txt", content, "text/plain")},
    )
    assert upload.status_code == 202, upload.text
    uploaded = upload.json()
    doc_id = uploaded["id"]
    assert isinstance(doc_id, str) and doc_id.isascii() and doc_id.isdigit()
    assert doc_id == str(int(doc_id)) and not doc_id.startswith("0")
    assert uploaded["status"] == DocumentStatus.READY

    # 非规范 id：GET 查无此文档 → 404；DELETE 沿用现有「未找到 → 404」契约，绝不能 500
    for bad in _BAD_DOCUMENT_PATH_IDS:
        encoded = quote(bad, safe="")
        get_response = await client.get(f"/agent/documents/{encoded}", headers=AUTH_HEADERS)
        assert get_response.status_code == 404, (bad, get_response.status_code, get_response.text)
        assert get_response.json()["code"] == "not_found", bad
        delete_response = await client.delete(f"/agent/documents/{encoded}", headers=AUTH_HEADERS)
        assert delete_response.status_code == 404, (
            bad,
            delete_response.status_code,
            delete_response.text,
        )
        assert delete_response.json()["code"] == "not_found", bad

    # 所有错误写法（包括 00123）都没有误删规范 id 对应的文档
    detail = await client.get(f"/agent/documents/{doc_id}", headers=AUTH_HEADERS)
    assert detail.status_code == 200, detail.text
    assert detail.json()["id"] == doc_id
    listing = await client.get("/agent/documents", headers=AUTH_HEADERS)
    assert listing.status_code == 200, listing.text
    assert any(item["id"] == doc_id for item in listing.json()["items"])

    # 规范 id 行为保持完全不变：DELETE 200 → 再次 GET / DELETE 均 404
    deleted = await client.delete(f"/agent/documents/{doc_id}", headers=AUTH_HEADERS)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json() == {"deleted": True}
    again_get = await client.get(f"/agent/documents/{doc_id}", headers=AUTH_HEADERS)
    assert again_get.status_code == 404
    again_delete = await client.delete(f"/agent/documents/{doc_id}", headers=AUTH_HEADERS)
    assert again_delete.status_code == 404
    after = await client.get("/agent/documents", headers=AUTH_HEADERS)
    assert after.status_code == 200
    assert all(item["id"] != doc_id for item in after.json()["items"])


async def test_document_empty_path_segment_is_not_500(
    http_env: tuple[httpx.AsyncClient, AgentRepository],
) -> None:
    client, _repo = http_env
    # 空串 id 不走 `{document_id}` 路由：`/agent/documents/` 被 Starlette 307 重定向到
    # 列表路由 `/agent/documents`；绝不 500，也不会删到任何文档。
    for method in ("GET", "DELETE"):
        redirect = await client.request(method, "/agent/documents/", headers=AUTH_HEADERS)
        assert redirect.status_code == 307, (method, redirect.status_code, redirect.text)
        assert redirect.headers["location"].endswith("/agent/documents")
    followed_get = await client.get("/agent/documents/", headers=AUTH_HEADERS, follow_redirects=True)
    assert followed_get.status_code == 200
    followed_delete = await client.delete("/agent/documents/", headers=AUTH_HEADERS, follow_redirects=True)
    assert followed_delete.status_code == 405  # 列表路由只注册了 GET
    # 单个空格以 %20 进入路由（等价于空白 id）→ 按查无此文档 404
    assert (await client.get("/agent/documents/%20", headers=AUTH_HEADERS)).status_code == 404
    assert (await client.delete("/agent/documents/%20", headers=AUTH_HEADERS)).status_code == 404
