"""通用功能开关（S1.56 D5 第四刀）：确定性求值、定向、热改、失败关闭。"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from conftest import AUTH_HEADERS, make_http, make_settings

from app.api import create_app
from app.core.errors import InvalidRequest, NotFound
from app.feature_flags import (
    FeatureFlag,
    FeatureFlagService,
    InMemoryFeatureFlagStore,
    MySqlFeatureFlagStore,
    create_feature_flag_store,
    evaluate_flag,
    stable_bucket,
)
from app.llm import ScriptedModel
from app.storage import InMemoryRepository

ADMIN_HEADERS = {"satoken": "token-admin", "x-user-id": "9001", "x-user-role": "admin"}


def _settings(tmp_path: Path, **overrides: Any):
    base = {
        "feature_flag_file": str(tmp_path / "feature-flags.json"),
        "feature_flag_cache_ttl_s": 0,
    }
    base.update(overrides)
    return make_settings(**base)


def _app(settings):
    return create_app(
        settings,
        model=ScriptedModel(),
        repo=InMemoryRepository(),
        http_client=make_http(),
    )


async def _client(settings) -> AsyncIterator[httpx.AsyncClient]:
    app = _app(settings)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://agent") as http:
        http.app = app  # type: ignore[attr-defined]
        yield http


@pytest.fixture
async def http(tmp_path: Path) -> AsyncIterator[httpx.AsyncClient]:
    async for client in _client(_settings(tmp_path)):
        yield client


async def _save(http: httpx.AsyncClient, key: str, **body: Any) -> httpx.Response:
    payload = {
        "enabled": True,
        "percent": 100,
        "channels": [],
        "regions": [],
        "devices": [],
        "description": "测试开关",
    }
    payload.update(body)
    return await http.put(f"/agent/admin/feature-flags/{key}", json=payload, headers=ADMIN_HEADERS)


# ---------------------------------------------------------------- 纯函数


def test_stable_bucket_is_deterministic_and_bounded() -> None:
    assert stable_bucket("new_home", "1001") == stable_bucket("new_home", "1001")
    assert stable_bucket("new_home", "1001") != stable_bucket("new_home", "1002")
    for user in ("1001", "1002", "9001", ""):
        assert 0 <= stable_bucket("new_home", user) < 100


def test_evaluate_order_enabled_targeting_percent() -> None:
    flag = FeatureFlag(
        key="new_home",
        enabled=True,
        percent=100,
        channels=("app",),
        regions=("cn",),
        devices=("ios",),
    )
    assert evaluate_flag(flag, user_id="1001", channel="APP", region="CN", device="iOS")
    assert not evaluate_flag(flag, user_id="1001", channel="web", region="cn", device="ios")
    assert not evaluate_flag(flag, user_id="1001", channel="app", region="us", device="ios")
    assert not evaluate_flag(flag, user_id="1001", channel="app", region="cn", device="android")
    # 缺上下文时非空允许清单不命中，避免「没传就等于不限」的误放量。
    assert not evaluate_flag(flag, user_id="1001")
    assert not evaluate_flag(FeatureFlag(key="off", enabled=False, percent=100), user_id="1001")
    assert not evaluate_flag(FeatureFlag(key="zero", enabled=True, percent=0), user_id="1001")
    assert evaluate_flag(FeatureFlag(key="all", enabled=True, percent=100), user_id="1001")


def test_evaluate_percent_uses_stable_bucket() -> None:
    flag = FeatureFlag(key="half", enabled=True, percent=50)
    first = evaluate_flag(flag, user_id="1001")
    assert all(evaluate_flag(flag, user_id="1001") == first for _ in range(5))
    bucket = stable_bucket("half", "1001")
    assert first is (bucket < 50)


def test_factory_selects_store_by_backend(tmp_path: Path) -> None:
    memory = _settings(tmp_path)
    assert isinstance(create_feature_flag_store(memory), InMemoryFeatureFlagStore)
    mysql = _settings(
        tmp_path,
        repo_backend="mysql",
        mysql_dsn="mysql+aiomysql://user:pass@127.0.0.1:3306/petlumina",
    )
    assert isinstance(create_feature_flag_store(mysql), MySqlFeatureFlagStore)


# ---------------------------------------------------------------- 服务


@pytest.mark.asyncio
async def test_save_is_immediately_visible_and_unknown_key_is_off(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    service = FeatureFlagService(settings, InMemoryFeatureFlagStore(settings.feature_flag_file))

    assert not await service.evaluate("new_home", user_id="1001")
    await service.save(
        "new_home",
        enabled=True,
        percent=100,
        channels=(),
        regions=(),
        devices=(),
        description="",
        updated_by="9001",
    )
    assert await service.evaluate("new_home", user_id="1001")
    flags, source = await service.evaluate_all(user_id="1001")
    assert flags == {"new_home": True}
    assert source == "file"
    assert not await service.evaluate("missing", user_id="1001")

    view = await service.describe()
    assert view["flags"][0]["key"] == "new_home"
    assert view["cache_ttl_s"] == 0
    await service.aclose()


@pytest.mark.asyncio
async def test_save_rejects_bad_key_percent_and_selectors(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    service = FeatureFlagService(settings, InMemoryFeatureFlagStore(settings.feature_flag_file))
    base = dict(
        enabled=True,
        percent=100,
        channels=(),
        regions=(),
        devices=(),
        description="",
        updated_by="9001",
    )

    with pytest.raises(InvalidRequest):
        await service.save("1bad", **base)
    with pytest.raises(InvalidRequest):
        await service.save("ok", **{**base, "percent": 101})
    with pytest.raises(InvalidRequest):
        await service.save("ok", **{**base, "channels": tuple(f"c{i}" for i in range(17))})
    with pytest.raises(InvalidRequest):
        await service.save("ok", **{**base, "devices": ("bad value",)})
    with pytest.raises(InvalidRequest):
        await service.save("ok", **{**base, "description": "x" * 201})
    await service.aclose()


@pytest.mark.asyncio
async def test_delete_and_missing_key(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    service = FeatureFlagService(settings, InMemoryFeatureFlagStore(settings.feature_flag_file))
    common = dict(
        enabled=True,
        percent=100,
        channels=(),
        regions=(),
        devices=(),
        description="",
        updated_by="9001",
    )
    await service.save("temp", **common)
    assert await service.evaluate("temp", user_id="1001")
    await service.delete("temp")
    assert not await service.evaluate("temp", user_id="1001")
    with pytest.raises(NotFound):
        await service.delete("temp")
    await service.aclose()


@pytest.mark.asyncio
async def test_file_store_persists_and_cross_instance_converges(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    path = Path(settings.feature_flag_file)
    first = FeatureFlagService(settings, InMemoryFeatureFlagStore(path))
    second = FeatureFlagService(settings, InMemoryFeatureFlagStore(path))
    await first.save(
        "new_home",
        enabled=True,
        percent=100,
        channels=("app",),
        regions=(),
        devices=(),
        description="",
        updated_by="9001",
    )
    # ttl=0：第二个副本下一次求值必须重新读盘。
    assert await second.evaluate("new_home", user_id="1001", channel="app")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["flags"][0]["key"] == "new_home"
    assert data["flags"][0]["channels"] == ["app"]
    await first.aclose()
    await second.aclose()


class _FlakyStore(InMemoryFeatureFlagStore):
    fail = False

    async def list(self):
        if self.fail:
            raise RuntimeError("store down")
        return await super().list()


@pytest.mark.asyncio
async def test_store_failure_serves_last_good_then_fails_closed(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    store = _FlakyStore(settings.feature_flag_file)
    service = FeatureFlagService(settings, store)
    await service.save(
        "new_home",
        enabled=True,
        percent=100,
        channels=(),
        regions=(),
        devices=(),
        description="",
        updated_by="9001",
    )
    assert await service.evaluate("new_home", user_id="1001")
    store.fail = True
    # 有上一次好值：继续按旧值服务，不因存储抖动全量关停。
    assert await service.evaluate("new_home", user_id="1001")
    view = await service.describe()
    assert view["error"] and "store down" in view["error"]

    # 从未成功读过：空集合 + unavailable，所有开关关闭。
    cold_store = _FlakyStore(settings.feature_flag_file)
    cold_store.fail = True
    cold = FeatureFlagService(settings, cold_store)
    flags, source = await cold.evaluate_all(user_id="1001")
    assert flags == {}
    assert source == "unavailable"
    await service.aclose()
    await cold.aclose()


# ---------------------------------------------------------------- HTTP


@pytest.mark.asyncio
async def test_client_features_requires_login(tmp_path: Path) -> None:
    async for http in _client(_settings(tmp_path)):
        resp = await http.get("/agent/features")
        assert resp.status_code == 401, resp.text


@pytest.mark.asyncio
async def test_admin_crud_and_client_read_only(http: httpx.AsyncClient) -> None:
    resp = await _save(http, "new_home", channels=["app"], description="新首页")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["key"] == "new_home"
    assert body["enabled"] is True
    assert body["channels"] == ["app"]
    assert body["updated_by"] == "9001"

    listing = await http.get("/agent/admin/feature-flags", headers=ADMIN_HEADERS)
    assert listing.status_code == 200, listing.text
    assert listing.json()["source"] == "file"
    assert [row["key"] for row in listing.json()["flags"]] == ["new_home"]

    features = await http.get("/agent/features?channel=APP", headers=AUTH_HEADERS)
    assert features.status_code == 200, features.text
    assert features.json() == {"flags": {"new_home": True}, "source": "file"}
    assert "description" not in json.dumps(features.json())

    blocked = await http.get("/agent/features?channel=web", headers=AUTH_HEADERS)
    assert blocked.json()["flags"] == {"new_home": False}

    deleted = await http.delete("/agent/admin/feature-flags/new_home", headers=ADMIN_HEADERS)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json() == {"key": "new_home", "deleted": True}
    assert (await http.get("/agent/features", headers=AUTH_HEADERS)).json()["flags"] == {}
    gone = await http.delete("/agent/admin/feature-flags/new_home", headers=ADMIN_HEADERS)
    assert gone.status_code == 404, gone.text


@pytest.mark.asyncio
async def test_admin_endpoints_require_admin(http: httpx.AsyncClient) -> None:
    assert (await http.get("/agent/admin/feature-flags", headers=AUTH_HEADERS)).status_code == 403
    assert (await _save(http, "new_home", regions=["cn"])).status_code == 200
    resp = await http.put(
        "/agent/admin/feature-flags/new_home",
        json={"enabled": True, "percent": 100},
        headers=AUTH_HEADERS,
    )
    assert resp.status_code == 403, resp.text


@pytest.mark.asyncio
async def test_invalid_payloads_are_rejected(http: httpx.AsyncClient) -> None:
    assert (await _save(http, "ok", percent=101)).status_code == 422
    assert (await _save(http, "ok", channels=["bad value"])).status_code == 422
    assert (await _save(http, "ok", extra_field=1)).status_code == 422
    assert (await _save(http, "1bad")).status_code == 400
    assert (await _save(http, "ok", channels=[f"c{i}" for i in range(17)])).status_code == 422


@pytest.mark.asyncio
async def test_config_survives_app_restart(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    async for http in _client(settings):
        assert (await _save(http, "new_home", percent=100)).status_code == 200

    async for http in _client(settings):
        listing = await http.get("/agent/admin/feature-flags", headers=ADMIN_HEADERS)
        assert listing.status_code == 200, listing.text
        assert [row["key"] for row in listing.json()["flags"]] == ["new_home"]
