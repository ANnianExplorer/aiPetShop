"""S1.72 C 刀：身份解析下游故障不再吞成 400；未处理异常兜底 JSON 500 + x-request-id。

- `auth_mode=backend` 下 `/api/v1/auth/current` 5xx / 网络错误 → 502 `backend_error` retryable=true；
- 401 → 401 `unauthorized`；熔断打开 → 503 `circuit_open` retryable=true；
- 未知异常 → 500 `{code:"internal_error", message:"服务内部错误", retryable:false}` 且带 `x-request-id`，
  响应体不能泄露异常文案。
"""

from __future__ import annotations

import httpx
import pytest
from conftest import AUTH_HEADERS, make_settings

from app.api import create_app
from app.llm import ScriptedModel
from app.storage import InMemoryRepository


def _auth_fails(status: int) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/auth/current":
            return httpx.Response(status, json={"code": 50000, "message": "auth db down"})
        return httpx.Response(404, json={"code": 40400, "message": "unknown"})

    return httpx.MockTransport(handler)


def _auth_unreachable() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    return httpx.MockTransport(handler)


def _auth_unauthorized() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/auth/current":
            return httpx.Response(401, json={"code": 40100, "message": "token expired"})
        return httpx.Response(404, json={"code": 40400, "message": "unknown"})

    return httpx.MockTransport(handler)


def _auth_ok() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/auth/current":
            return httpx.Response(
                200, json={"code": 0, "data": {"id": "1001", "role": "user", "nickname": "小年"}}
            )
        return httpx.Response(404, json={"code": 40400, "message": "unknown"})

    return httpx.MockTransport(handler)


async def _get(transport: httpx.MockTransport, path: str, *, headers: dict[str, str], **overrides: object):
    settings = make_settings(auth_mode="backend", **overrides)
    app = create_app(
        settings,
        model=ScriptedModel(),
        repo=InMemoryRepository(),
        http_client=httpx.AsyncClient(transport=transport),
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://agent"
    ) as http:
        return await http.get(path, headers=headers)


@pytest.mark.parametrize(
    "transport",
    [_auth_fails(500), _auth_unreachable()],
    ids=["auth-500", "connect-error"],
)
async def test_backend_auth_downstream_failure_is_502_backend_error(
    transport: httpx.MockTransport,
) -> None:
    response = await _get(transport, "/agent/memory/me", headers={"satoken": "token-abc"})
    assert response.status_code == 502, response.text
    body = response.json()
    assert body["code"] == "backend_error"
    assert body["retryable"] is True
    assert body["message"]  # 有可读文案
    assert response.headers["x-request-id"]


async def test_backend_auth_401_stays_401() -> None:
    response = await _get(_auth_unauthorized(), "/agent/memory/me", headers={"satoken": "token-expired"})
    assert response.status_code == 401
    assert response.json()["code"] == "unauthorized"


async def test_backend_auth_failure_is_not_cached_and_recovers() -> None:
    """身份解析失败不能写进 60s 缓存：后端恢复后同一个 token 立刻可用。"""
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        if request.url.path == "/api/v1/auth/current":
            calls += 1
            if calls == 1:
                return httpx.Response(500, json={"code": 50000, "message": "auth db down"})
            return httpx.Response(
                200, json={"code": 0, "data": {"id": "1001", "role": "user"}}
            )
        return httpx.Response(404, json={"code": 40400, "message": "unknown"})

    settings = make_settings(auth_mode="backend")
    app = create_app(
        settings,
        model=ScriptedModel(),
        repo=InMemoryRepository(),
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://agent"
    ) as http:
        first = await http.get("/agent/memory/me", headers={"satoken": "token-abc"})
        assert first.status_code == 502
        assert first.json()["code"] == "backend_error"

        second = await http.get("/agent/memory/me", headers={"satoken": "token-abc"})
        assert second.status_code == 200, second.text
        assert calls == 2


async def test_backend_auth_healthy_still_works() -> None:
    response = await _get(_auth_ok(), "/agent/memory/me", headers={"satoken": "token-ok"})
    assert response.status_code == 200
    assert response.json()["pet_id"] is None


async def test_no_token_in_backend_mode_is_still_401() -> None:
    response = await _get(_auth_ok(), "/agent/memory/me", headers={})
    assert response.status_code == 401
    assert response.json()["code"] == "unauthorized"


async def test_unhandled_exception_returns_json_500_with_request_id(
    client: httpx.AsyncClient,
) -> None:
    repo = client.app.state.repo  # type: ignore[attr-defined]
    original = repo.list_memory_facts

    async def boom(*args: object, **kwargs: object) -> object:
        raise RuntimeError("db password leaked: s3cr3t")

    repo.list_memory_facts = boom
    try:
        response = await client.get(
            "/agent/memory/me", headers={**AUTH_HEADERS, "x-request-id": "req-500-abc"}
        )
    finally:
        repo.list_memory_facts = original

    assert response.status_code == 500, response.text
    assert response.headers["content-type"].startswith("application/json")
    assert response.headers["x-request-id"] == "req-500-abc"
    body = response.json()
    assert body == {"code": "internal_error", "message": "服务内部错误", "retryable": False}
    assert "s3cr3t" not in response.text
    assert "RuntimeError" not in response.text

    # 兜底不吞后续正常请求：同一个 app 继续可用，健康检查仍有 request id
    healthy = await client.get("/healthz")
    assert healthy.status_code == 200
    assert healthy.headers["x-request-id"]


async def test_unhandled_exception_generates_request_id(client: httpx.AsyncClient) -> None:
    repo = client.app.state.repo  # type: ignore[attr-defined]

    async def boom(*args: object, **kwargs: object) -> object:
        raise ConnectionError("mysql gone away")

    repo.list_memory_facts = boom
    try:
        response = await client.get("/agent/memory/me", headers=AUTH_HEADERS)
    finally:
        repo.list_memory_facts = repo.__class__.list_memory_facts.__get__(repo)  # type: ignore[method-assign]

    assert response.status_code == 500
    generated = response.headers.get("x-request-id", "")
    assert len(generated) == 32
    int(generated, 16)  # uuid4().hex
    assert response.json()["code"] == "internal_error"
    assert "mysql gone away" not in response.text
