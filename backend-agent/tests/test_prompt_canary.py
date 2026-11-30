"""提示词灰度管理端（S1.46 D5 第二刀）：热改、显式关闭、校验、持久化与失败兜底。"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from conftest import AUTH_HEADERS, make_http, make_settings, parse_sse

from app.api import create_app
from app.core.errors import InvalidRequest
from app.domain.models import Role
from app.graph.prompts import PROMPT_VERSION, PROMPT_VERSIONS
from app.llm import ScriptedModel
from app.prompt_canary import (
    CanaryConfig,
    InMemoryCanaryStore,
    PromptCanaryService,
)
from app.storage import InMemoryRepository

OLD_VERSION = next(iter(PROMPT_VERSIONS))
ADMIN_HEADERS = {"satoken": "token-admin", "x-user-id": "9001", "x-user-role": "admin"}


def _settings(tmp_path: Path, **overrides: Any):
    base = {
        "prompt_canary_file": str(tmp_path / "prompt-canary.json"),
        "prompt_canary_cache_ttl_s": 0,
    }
    base.update(overrides)
    return make_settings(**base)


async def _chat(http: httpx.AsyncClient) -> str:
    resp = await http.post(
        "/agent/chat", json={"message": "你好呀", "channel": "app"}, headers=AUTH_HEADERS
    )
    assert resp.status_code == 200
    events = parse_sse(resp.text)
    route = next(event for event in events if event["event"] == "route")
    return route["data"]["session_id"]


async def _last_prompt_version(repo: InMemoryRepository, session_id: str) -> str:
    messages = await repo.list_messages(session_id, limit=10)
    assistant = [m for m in messages if m.role is Role.ASSISTANT]
    assert assistant, "一轮对话应当落一条 assistant 消息"
    return str(assistant[-1].meta["prompt_version"])


# ---------------------------------------------------------------- service 单测


@pytest.mark.asyncio
async def test_service_falls_back_to_env_without_row(tmp_path: Path) -> None:
    settings = _settings(
        tmp_path, prompt_canary_version=OLD_VERSION, prompt_canary_percent=10
    )
    service = PromptCanaryService(settings, InMemoryCanaryStore(settings.prompt_canary_file))
    config = await service.current()
    assert config.canary_version == OLD_VERSION
    assert config.percent == 10
    view = await service.describe()
    assert view["source"] == "env"
    assert view["stable_version"] == PROMPT_VERSION
    assert view["versions"] == sorted(PROMPT_VERSIONS)
    assert view["warning"] is None


@pytest.mark.asyncio
async def test_save_applies_immediately_and_persists(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    path = Path(settings.prompt_canary_file)
    service = PromptCanaryService(settings, InMemoryCanaryStore(path))
    view = await service.save(canary_version=OLD_VERSION, percent=25, updated_by="9001")
    assert view["source"] == "db"
    assert view["canary_version"] == OLD_VERSION
    assert view["percent"] == 25
    assert view["updated_by"] == "9001"
    assert view["update_time"]
    # 落盘内容可供下一次进程启动读取
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["canary_version"] == OLD_VERSION
    assert data["percent"] == 25
    reread = InMemoryCanaryStore(path)
    row = await reread.get()
    assert row == CanaryConfig(
        canary_version=OLD_VERSION,
        percent=25,
        updated_by="9001",
        update_time=view["update_time"],
    )


@pytest.mark.asyncio
async def test_ttl_zero_sees_another_instance_change(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    store_a = InMemoryCanaryStore(settings.prompt_canary_file)
    store_b = InMemoryCanaryStore(settings.prompt_canary_file)
    service_a = PromptCanaryService(settings, store_a)
    service_b = PromptCanaryService(settings, store_b)
    assert (await service_a.current()).percent == 0
    await service_b.save(canary_version=OLD_VERSION, percent=40, updated_by="9001")
    config, source = await service_a.snapshot()
    assert source == "db"
    assert config.percent == 40


@pytest.mark.asyncio
async def test_invalid_config_is_rejected_before_write(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    store = InMemoryCanaryStore(settings.prompt_canary_file)
    service = PromptCanaryService(settings, store)
    with pytest.raises(InvalidRequest):
        await service.save(canary_version="2099-01-01.1", percent=10, updated_by=None)
    with pytest.raises(InvalidRequest):
        await service.save(canary_version=PROMPT_VERSION, percent=10, updated_by=None)
    with pytest.raises(InvalidRequest):
        await service.save(canary_version="", percent=10, updated_by=None)
    assert await store.get() is None


class _FlakyStore:
    def __init__(self, config: CanaryConfig | None) -> None:
        self.config = config
        self.fail = False
        self.saved: CanaryConfig | None = None

    async def get(self) -> CanaryConfig | None:
        if self.fail:
            raise RuntimeError("db down")
        return self.config

    async def save(self, config: CanaryConfig) -> CanaryConfig:
        self.saved = config
        return config

    async def aclose(self) -> None:
        return None


@pytest.mark.asyncio
async def test_store_failure_keeps_last_good(tmp_path: Path) -> None:
    settings = _settings(tmp_path, prompt_canary_version=OLD_VERSION, prompt_canary_percent=5)
    store = _FlakyStore(CanaryConfig(canary_version=OLD_VERSION, percent=60))
    service = PromptCanaryService(settings, store)
    first = await service.current()
    assert first.percent == 60
    store.fail = True
    config, source = await service.snapshot()
    assert source == "db"
    assert config.percent == 60, "存储抖动时不能把灰度用户瞬间切回稳定版"
    view = await service.describe()
    assert "db down" in (view["error"] or "")


@pytest.mark.asyncio
async def test_store_failure_without_cache_falls_back_to_env(tmp_path: Path) -> None:
    settings = _settings(tmp_path, prompt_canary_version=OLD_VERSION, prompt_canary_percent=5)
    store = _FlakyStore(None)
    store.fail = True
    service = PromptCanaryService(settings, store)
    config, source = await service.snapshot()
    assert source == "env"
    assert config.canary_version == OLD_VERSION
    assert config.percent == 5
    assert (await service.describe())["error"]


# ---------------------------------------------------------------- API 契约


@pytest.fixture
async def canary_client(tmp_path: Path) -> AsyncIterator[tuple[httpx.AsyncClient, Any]]:
    settings = _settings(tmp_path)
    app = create_app(
        settings,
        model=ScriptedModel(),
        repo=InMemoryRepository(),
        http_client=make_http(),
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://agent"
    ) as http:
        yield http, app


async def test_non_admin_is_forbidden(canary_client: tuple[httpx.AsyncClient, Any]) -> None:
    http, _ = canary_client
    assert (await http.get("/agent/admin/prompt-canary", headers=AUTH_HEADERS)).status_code == 403
    resp = await http.put(
        "/agent/admin/prompt-canary",
        json={"canary_version": OLD_VERSION, "percent": 10},
        headers=AUTH_HEADERS,
    )
    assert resp.status_code == 403


async def test_get_reports_env_fallback(canary_client: tuple[httpx.AsyncClient, Any]) -> None:
    http, _ = canary_client
    resp = await http.get("/agent/admin/prompt-canary", headers=ADMIN_HEADERS)
    assert resp.status_code == 200
    body = resp.json()
    assert body["source"] == "env"
    assert body["percent"] == 0
    assert body["stable_version"] == PROMPT_VERSION
    assert OLD_VERSION in body["versions"]


async def test_save_applies_to_next_run_without_restart(
    canary_client: tuple[httpx.AsyncClient, Any],
) -> None:
    http, app = canary_client
    resp = await http.put(
        "/agent/admin/prompt-canary",
        json={"canary_version": OLD_VERSION, "percent": 100},
        headers=ADMIN_HEADERS,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["source"] == "db"
    session_id = await _chat(http)
    assert await _last_prompt_version(app.state.repo, session_id) == OLD_VERSION


async def test_percent_zero_overrides_env_canary(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path, prompt_canary_version=OLD_VERSION, prompt_canary_percent=100)
    repo = InMemoryRepository()
    app = create_app(
        settings, model=ScriptedModel(), repo=repo, http_client=make_http()
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://agent"
    ) as http:
        before = await _chat(http)
        assert await _last_prompt_version(repo, before) == OLD_VERSION, "环境变量先应生效"
        resp = await http.put(
            "/agent/admin/prompt-canary",
            json={"canary_version": OLD_VERSION, "percent": 0},
            headers=ADMIN_HEADERS,
        )
        assert resp.status_code == 200, resp.text
        after = await _chat(http)
        assert await _last_prompt_version(repo, after) == PROMPT_VERSION


async def test_invalid_save_returns_400_and_keeps_state(
    canary_client: tuple[httpx.AsyncClient, Any],
) -> None:
    http, _ = canary_client
    resp = await http.put(
        "/agent/admin/prompt-canary",
        json={"canary_version": "2099-01-01.1", "percent": 10},
        headers=ADMIN_HEADERS,
    )
    assert resp.status_code == 400, resp.text
    body = (await http.get("/agent/admin/prompt-canary", headers=ADMIN_HEADERS)).json()
    assert body["source"] == "env"
    assert body["percent"] == 0


async def test_percent_out_of_range_is_422(
    canary_client: tuple[httpx.AsyncClient, Any],
) -> None:
    http, _ = canary_client
    resp = await http.put(
        "/agent/admin/prompt-canary",
        json={"canary_version": OLD_VERSION, "percent": 101},
        headers=ADMIN_HEADERS,
    )
    assert resp.status_code == 422


async def test_saved_config_survives_new_process(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    first = create_app(
        settings, model=ScriptedModel(), repo=InMemoryRepository(), http_client=make_http()
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=first), base_url="http://agent"
    ) as http:
        resp = await http.put(
            "/agent/admin/prompt-canary",
            json={"canary_version": OLD_VERSION, "percent": 30},
            headers=ADMIN_HEADERS,
        )
        assert resp.status_code == 200, resp.text

    second = create_app(
        settings, model=ScriptedModel(), repo=InMemoryRepository(), http_client=make_http()
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=second), base_url="http://agent"
    ) as http:
        body = (await http.get("/agent/admin/prompt-canary", headers=ADMIN_HEADERS)).json()
    assert body["source"] == "db"
    assert body["canary_version"] == OLD_VERSION
    assert body["percent"] == 30
    assert body["updated_by"] == "9001"
