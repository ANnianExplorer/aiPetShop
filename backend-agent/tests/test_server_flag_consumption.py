"""服务端开关消费（S1.58 D5 第六刀）：decide 语义、run 内记忆三开关、任务载荷透传。

覆盖四层：
1. `FeatureFlagService.decide()` 的「未配置走消费点默认值、配置后严格求值、存储故障兜底」；
2. `AgentRunner` 在同步（inline）路径下对事实 / 情景 / 画像三个开关的召回与写入；
3. 管理端热改只影响下一轮 run（在途 run 用启动快照）、渠道定向、开关服务缺失/异常回落默认；
4. 旁路任务路径：run 把开关快照随载荷投递，consumer 按载荷执行，旧载荷缺字段按 true 兼容。
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
from conftest import AUTH_HEADERS, make_http, make_settings, parse_sse

from app.api import create_app
from app.domain.models import MemoryEpisode, MemoryFact
from app.feature_flags import (
    FLAG_MEMORY_EPISODES,
    FLAG_MEMORY_FACTS,
    FLAG_MEMORY_PROFILE,
    SERVER_FLAG_BY_KEY,
    SERVER_FLAGS,
    FeatureFlag,
    FeatureFlagService,
    FeatureFlagStoreError,
    InMemoryFeatureFlagStore,
    stable_bucket,
)
from app.llm import ScriptedModel
from app.memory import MemoryService
from app.profile import ProfileService
from app.storage import InMemoryRepository
from app.tasks import TOPIC_MEMORY_OBSERVE, InProcessTaskQueue, TaskMessage
from app.tasks.consumers import build_handlers

ADMIN_HEADERS = {"satoken": "token-admin", "x-user-id": "9001", "x-user-role": "admin"}

# 三个记忆开关相关的 system prompt 段落标题（见 app/graph/nodes.py prepare_node）
FACTS_HEADER = "已知的这只宠物的事实"
PROFILE_HEADER = "这只宠物的画像摘要"
EPISODES_HEADER = "与这次问题相关的往事"


# ---------------------------------------------------------------- 测试基座


def _settings(tmp_path: Path, **overrides: Any):
    base: dict[str, Any] = {
        "feature_flag_file": str(tmp_path / "feature-flags.json"),
        "feature_flag_cache_ttl_s": 0,
    }
    base.update(overrides)
    return make_settings(**base)


async def _save_flag(http: httpx.AsyncClient, key: str, **body: Any) -> httpx.Response:
    payload: dict[str, Any] = {
        "enabled": True,
        "percent": 100,
        "channels": [],
        "regions": [],
        "devices": [],
        "description": "S1.58 服务端消费测试",
    }
    payload.update(body)
    response = await http.put(
        f"/agent/admin/feature-flags/{key}", json=payload, headers=ADMIN_HEADERS
    )
    assert response.status_code == 200, response.text
    return response


async def _delete_flag(http: httpx.AsyncClient, key: str) -> httpx.Response:
    response = await http.delete(f"/agent/admin/feature-flags/{key}", headers=ADMIN_HEADERS)
    assert response.status_code == 200, response.text
    return response


async def _chat(http: httpx.AsyncClient, text: str, **body: Any) -> list[dict[str, Any]]:
    response = await http.post(
        "/agent/chat", json={"message": text, **body}, headers=AUTH_HEADERS
    )
    assert response.status_code == 200, response.text
    events = parse_sse(response.text)
    assert events and events[-1]["event"] == "done", events
    return events


@asynccontextmanager
async def _open(
    settings: Any,
    *,
    model: ScriptedModel | None = None,
    repo: InMemoryRepository | None = None,
    task_queue: Any = None,
) -> AsyncIterator[tuple[httpx.AsyncClient, Any, InMemoryRepository, ScriptedModel]]:
    repo = repo if repo is not None else InMemoryRepository()
    model = model if model is not None else ScriptedModel()
    app = create_app(
        settings,
        model=model,
        repo=repo,
        http_client=make_http(),
        task_queue=task_queue,
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://agent"
    ) as http:
        yield http, app, repo, model


def _system(model: ScriptedModel) -> str:
    return str(model.stream_calls[-1][0]["content"])


async def _assistant_meta(repo: InMemoryRepository, events: list[dict[str, Any]]) -> dict[str, Any]:
    done = events[-1]["data"]
    messages = await repo.list_messages(done["session_id"])
    message = next(m for m in messages if m.id == done["message_id"])
    return dict(message.meta or {})


async def _seed_memory(repo: InMemoryRepository) -> None:
    """一条过敏事实 + 一条洗澡情景 + 由事实重建的画像（「风险：对牛奶过敏」）。"""
    await repo.upsert_memory_fact(
        MemoryFact(id="", user_id="1001", pet_id=None, key="allergy", value="牛奶", confidence=0.95)
    )
    await repo.add_memory_episode(
        MemoryEpisode(
            id="",
            user_id="1001",
            pet_id=None,
            summary="上周给豆豆洗澡了",
            occurred_at="2026-12-10 00:00:00",
            kind="bath",
            source_message_id="msg-seed-1",
        )
    )
    await ProfileService(repo).rebuild("1001", None)


# ---------------------------------------------------------------- decide 语义


def test_server_flag_registry_declares_existing_memory_switches_on_by_default() -> None:
    assert [spec.key for spec in SERVER_FLAGS] == [
        FLAG_MEMORY_FACTS,
        FLAG_MEMORY_EPISODES,
        FLAG_MEMORY_PROFILE,
    ]
    assert all(spec.default is True for spec in SERVER_FLAGS)
    assert set(SERVER_FLAG_BY_KEY) == {spec.key for spec in SERVER_FLAGS}


async def test_decide_unconfigured_uses_consumer_default_while_evaluate_stays_closed(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    service = FeatureFlagService(settings, InMemoryFeatureFlagStore(settings.feature_flag_file))
    try:
        decision = await service.decide(
            FLAG_MEMORY_FACTS, user_id="1001", channel="app", default=True
        )
        assert decision.key == FLAG_MEMORY_FACTS
        assert decision.enabled is True
        assert decision.default is True
        assert decision.configured is False
        assert decision.source == "file"

        # 未配置时默认值只属于 decide 的调用方；客户端口径的 evaluate 仍然失败关闭。
        assert await service.evaluate(FLAG_MEMORY_FACTS, user_id="1001", channel="app") is False

        new_flag = await service.decide("agent.new_capability", user_id="1001", default=False)
        assert new_flag.enabled is False and new_flag.configured is False
    finally:
        await service.aclose()


async def test_decide_configured_flag_is_strict_on_channel_and_disable(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    service = FeatureFlagService(settings, InMemoryFeatureFlagStore(settings.feature_flag_file))
    try:
        await service.save(
            FLAG_MEMORY_FACTS,
            enabled=True,
            percent=100,
            channels=["app"],
            regions=[],
            devices=[],
            description="仅 App 生效",
            updated_by="9001",
        )
        hit = await service.decide(FLAG_MEMORY_FACTS, user_id="1001", channel="app", default=True)
        assert hit.enabled is True and hit.configured is True

        # 配置了允许清单之后，default=True 不再参与求值：渠道不匹配 / 缺上下文一律算未命中。
        miss = await service.decide(FLAG_MEMORY_FACTS, user_id="1001", channel="web", default=True)
        assert miss.enabled is False and miss.default is True and miss.configured is True
        missing_ctx = await service.decide(FLAG_MEMORY_FACTS, user_id="1001", default=True)
        assert missing_ctx.enabled is False and missing_ctx.configured is True

        await service.save(
            FLAG_MEMORY_FACTS,
            enabled=False,
            percent=100,
            channels=[],
            regions=[],
            devices=[],
            description="显式关闭",
            updated_by="9001",
        )
        off = await service.decide(FLAG_MEMORY_FACTS, user_id="1001", channel="app", default=True)
        assert off.enabled is False and off.configured is True

        # 删除配置 = 回到未配置：再次按消费点默认值走。
        await service.delete(FLAG_MEMORY_FACTS)
        back = await service.decide(FLAG_MEMORY_FACTS, user_id="1001", channel="web", default=True)
        assert back.enabled is True and back.configured is False and back.source == "file"
    finally:
        await service.aclose()


async def test_decide_percent_uses_stable_bucket(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    service = FeatureFlagService(settings, InMemoryFeatureFlagStore(settings.feature_flag_file))
    try:
        await service.save(
            FLAG_MEMORY_EPISODES,
            enabled=True,
            percent=50,
            channels=[],
            regions=[],
            devices=[],
            description="五成用户",
            updated_by="9001",
        )
        seen: set[bool] = set()
        for user in ("1001", "1002", "1003", "2001", "abc"):
            expected = stable_bucket(FLAG_MEMORY_EPISODES, user) < 50
            first = await service.decide(FLAG_MEMORY_EPISODES, user_id=user, default=True)
            again = await service.decide(FLAG_MEMORY_EPISODES, user_id=user, default=True)
            assert first.enabled is expected and again.enabled is expected
            seen.add(first.enabled)
        # 50% 的桶在这个样本里必须既有命中也有未命中，否则上面的断言等于没测。
        assert seen == {True, False}

        await service.save(
            FLAG_MEMORY_EPISODES,
            enabled=True,
            percent=0,
            channels=[],
            regions=[],
            devices=[],
            description="零比例",
            updated_by="9001",
        )
        zero = await service.decide(FLAG_MEMORY_EPISODES, user_id="1001", default=True)
        assert zero.enabled is False and zero.configured is True
    finally:
        await service.aclose()


class _FlakyStore:
    """可切换故障的开关存储：验证 decide 的冷启动兜底、上次好值与恢复。"""

    source = "flaky"

    def __init__(self, flag: FeatureFlag) -> None:
        self.flag = flag
        self.fail = False

    async def list(self) -> tuple[dict[str, FeatureFlag], str]:
        if self.fail:
            raise FeatureFlagStoreError("模拟存储不可用")
        return {self.flag.key: self.flag}, self.source

    async def upsert(self, flag: FeatureFlag) -> FeatureFlag:
        self.flag = flag
        return flag

    async def delete(self, key: str) -> bool:
        return True

    async def aclose(self) -> None:
        return None


async def test_decide_store_failure_falls_back_to_default_and_keeps_last_good_value(
    tmp_path: Path,
) -> None:
    store = _FlakyStore(FeatureFlag(key=FLAG_MEMORY_FACTS, enabled=False, percent=100))
    store.fail = True
    service = FeatureFlagService(_settings(tmp_path), store)
    try:
        cold = await service.decide(FLAG_MEMORY_FACTS, user_id="1001", channel="app", default=True)
        assert cold.enabled is True and cold.configured is False and cold.source == "unavailable"
        # 存储还坏着：缓存的空快照继续失败安全 → 回 default。
        still = await service.decide(FLAG_MEMORY_FACTS, user_id="1001", channel="app", default=True)
        assert still.enabled is True and still.configured is False

        store.fail = False
        configured = await service.decide(
            FLAG_MEMORY_FACTS, user_id="1001", channel="app", default=True
        )
        assert configured.enabled is False and configured.configured is True
        assert configured.source == "flaky"

        store.fail = True
        cached = await service.decide(FLAG_MEMORY_FACTS, user_id="1001", channel="app", default=True)
        # 故障期间保留上一次好值（哪怕它比 default 更严格），而不是悄悄回到默认开。
        assert cached.enabled is False and cached.configured is True
        assert cached.source == "flaky"
    finally:
        await service.aclose()


# ---------------------------------------------------------------- Runner（inline 路径）


async def test_default_unconfigured_keeps_facts_profile_and_episode_on(tmp_path: Path) -> None:
    repo = InMemoryRepository()
    await _seed_memory(repo)
    model = ScriptedModel()
    async with _open(_settings(tmp_path), model=model, repo=repo) as (http, _app, repo, model):
        first = await _chat(http, "它对什么过敏")
        first_system = _system(model)
        first_meta = await _assistant_meta(repo, first)

        second = await _chat(http, "上次给豆豆洗澡是什么时候")
        second_system = _system(model)
        second_meta = await _assistant_meta(repo, second)

    # 未配置任何开关 → 三个消费点各自声明的默认值（存量能力默认开）都生效。
    assert FACTS_HEADER in first_system and "过敏：牛奶" in first_system
    assert PROFILE_HEADER in first_system and "风险：对牛奶过敏" in first_system
    assert first_meta["memory_facts"] == 1
    assert first_meta["memory_episodes"] == 0

    assert EPISODES_HEADER in second_system and "（洗澡）：上周给豆豆洗澡了" in second_system
    assert second_meta["memory_facts"] == 1
    assert second_meta["memory_episodes"] == 1


async def test_facts_flag_off_skips_fact_recall_and_write_only(tmp_path: Path) -> None:
    repo = InMemoryRepository()
    await _seed_memory(repo)
    model = ScriptedModel()
    async with _open(_settings(tmp_path), model=model, repo=repo) as (http, _app, repo, model):
        await _save_flag(http, FLAG_MEMORY_FACTS, enabled=False, percent=0)
        events = await _chat(http, "它叫Lumina，对牛奶过敏")
        system = _system(model)
        meta = await _assistant_meta(repo, events)
        facts = await repo.list_memory_facts("1001", None)
        episodes = await repo.list_memory_episodes("1001", None, 10)

    assert FACTS_HEADER not in system
    assert "过敏：牛奶" not in system
    assert meta["memory_facts"] == 0
    # 关闭事实开关不连带关掉画像与情景：它们仍按各自的默认值开。
    assert PROFILE_HEADER in system and "风险：对牛奶过敏" in system
    # 写入侧也被拦住：这句话本来会学出 pet_name / allergy，现在只剩种子事实。
    assert {f.key: f.value for f in facts} == {"allergy": "牛奶"}
    assert len(episodes) == 1


async def test_episodes_flag_off_skips_episode_recall_and_write_only(tmp_path: Path) -> None:
    repo = InMemoryRepository()
    await _seed_memory(repo)
    model = ScriptedModel()
    async with _open(_settings(tmp_path), model=model, repo=repo) as (http, _app, repo, model):
        await _save_flag(http, FLAG_MEMORY_EPISODES, enabled=False, percent=0)

        ask = await _chat(http, "上次给豆豆洗澡是什么时候")
        ask_system = _system(model)
        ask_meta = await _assistant_meta(repo, ask)

        tell = await _chat(http, "上周给豆豆洗澡了")
        tell_meta = await _assistant_meta(repo, tell)

        episodes = await repo.list_memory_episodes("1001", None, 10)

    assert EPISODES_HEADER not in ask_system
    assert "（洗澡）：上周给豆豆洗澡了" not in ask_system
    assert ask_meta["memory_episodes"] == 0
    # 事实开关默认开：同一轮里的画像和事实照样注入。
    assert FACTS_HEADER in ask_system and "过敏：牛奶" in ask_system
    assert PROFILE_HEADER in ask_system and "风险：对牛奶过敏" in ask_system
    # 写入侧也被拦住：「上周给豆豆洗澡了」没有写成新情景，只剩种子那条。
    assert tell_meta["memory_episodes"] == 0
    assert len(episodes) == 1 and episodes[0].summary == "上周给豆豆洗澡了"


async def test_profile_flag_off_skips_profile_context_only(tmp_path: Path) -> None:
    repo = InMemoryRepository()
    await _seed_memory(repo)
    model = ScriptedModel()
    async with _open(_settings(tmp_path), model=model, repo=repo) as (http, _app, repo, model):
        await _save_flag(http, FLAG_MEMORY_PROFILE, enabled=False, percent=0)
        await _chat(http, "它对什么过敏")
        system = _system(model)
        facts = await repo.list_memory_facts("1001", None)

    assert PROFILE_HEADER not in system
    assert "风险：对牛奶过敏" not in system
    # 事实召回不受画像开关影响。
    assert FACTS_HEADER in system and "过敏：牛奶" in system
    assert {f.key: f.value for f in facts} == {"allergy": "牛奶"}


async def test_all_memory_flags_off_still_answers_and_writes_nothing(tmp_path: Path) -> None:
    repo = InMemoryRepository()
    await _seed_memory(repo)
    model = ScriptedModel()
    async with _open(_settings(tmp_path), model=model, repo=repo) as (http, _app, repo, model):
        for key in (FLAG_MEMORY_FACTS, FLAG_MEMORY_EPISODES, FLAG_MEMORY_PROFILE):
            await _save_flag(http, key, enabled=False, percent=0)

        events = await _chat(http, "它叫Lumina，对牛奶过敏，上周给豆豆洗澡了")
        system = _system(model)
        meta = await _assistant_meta(repo, events)
        facts = await repo.list_memory_facts("1001", None)
        episodes = await repo.list_memory_episodes("1001", None, 10)

    assert events[-1]["event"] == "done"
    assert events[-1]["data"]["answer"]
    assert FACTS_HEADER not in system and PROFILE_HEADER not in system
    assert EPISODES_HEADER not in system
    assert "过敏：牛奶" not in system and "风险：对牛奶过敏" not in system
    assert meta["memory_facts"] == 0 and meta["memory_episodes"] == 0
    # 事实和情景的写入全部关闭：种子里的一条过敏 + 一条洗澡保持原样。
    assert {f.key: f.value for f in facts} == {"allergy": "牛奶"}
    assert len(episodes) == 1 and episodes[0].summary == "上周给豆豆洗澡了"


async def test_channel_targeting_applies_to_server_side_consumption(tmp_path: Path) -> None:
    repo = InMemoryRepository()
    await _seed_memory(repo)
    model = ScriptedModel()
    async with _open(_settings(tmp_path), model=model, repo=repo) as (http, _app, repo, model):
        await _save_flag(http, FLAG_MEMORY_FACTS, enabled=True, percent=100, channels=["app"])

        web_events = await _chat(http, "它对什么过敏", channel="web")
        web_system = _system(model)
        web_meta = await _assistant_meta(repo, web_events)

        app_events = await _chat(http, "它对什么过敏", channel="app")
        app_system = _system(model)
        app_meta = await _assistant_meta(repo, app_events)

    # 同一个用户、同一句话：web 渠道不在允许清单里 → 关；app 渠道 → 开。
    assert FACTS_HEADER not in web_system and "过敏：牛奶" not in web_system
    assert web_meta["memory_facts"] == 0
    assert FACTS_HEADER in app_system and "过敏：牛奶" in app_system
    assert app_meta["memory_facts"] == 1


async def test_hot_change_applies_to_next_run_and_delete_restores_default(tmp_path: Path) -> None:
    repo = InMemoryRepository()
    await _seed_memory(repo)
    model = ScriptedModel()
    async with _open(_settings(tmp_path), model=model, repo=repo) as (http, _app, repo, model):
        first = await _chat(http, "它对什么过敏")
        assert FACTS_HEADER in _system(model)

        await _save_flag(http, FLAG_MEMORY_FACTS, enabled=False, percent=0)
        second = await _chat(http, "它对什么过敏")
        assert FACTS_HEADER not in _system(model)

        await _delete_flag(http, FLAG_MEMORY_FACTS)
        third = await _chat(http, "它对什么过敏")
        assert FACTS_HEADER in _system(model)

    assert (await _assistant_meta(repo, first))["memory_facts"] == 1
    assert (await _assistant_meta(repo, second))["memory_facts"] == 0
    assert (await _assistant_meta(repo, third))["memory_facts"] == 1


class _ExplodingFlags:
    async def decide(self, *args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("开关服务异常")


async def test_runner_falls_back_to_defaults_when_flag_service_missing_or_broken(
    tmp_path: Path,
) -> None:
    repo = InMemoryRepository()
    await _seed_memory(repo)
    model = ScriptedModel()
    async with _open(_settings(tmp_path), model=model, repo=repo) as (http, app, repo, model):
        await _save_flag(http, FLAG_MEMORY_FACTS, enabled=False, percent=0)
        runner = app.state.runner
        original = runner._feature_flags
        try:
            runner._feature_flags = None
            await _chat(http, "它对什么过敏")
            assert "过敏：牛奶" in _system(model)

            runner._feature_flags = _ExplodingFlags()
            await _chat(http, "它对什么过敏")
            assert "过敏：牛奶" in _system(model)
        finally:
            runner._feature_flags = original

        # 恢复正常服务后，已配置的「关」重新生效，说明上面两次确实是回落默认值。
        await _chat(http, "它对什么过敏")
        assert "过敏：牛奶" not in _system(model)


class _FlagFlipModel(ScriptedModel):
    """首次进入 stream() 时热改开关：验证在途 run 用的是启动时的快照。"""

    def __init__(self, flip: Callable[[], Awaitable[None]]) -> None:
        super().__init__()
        self._flip = flip
        self.fired = False

    async def stream(self, messages: list[dict[str, Any]]) -> AsyncIterator[Any]:
        if not self.fired:
            self.fired = True
            await self._flip()
        async for chunk in super().stream(messages):
            yield chunk


async def test_inflight_run_uses_start_snapshot_and_next_run_sees_hot_change(
    tmp_path: Path,
) -> None:
    repo = InMemoryRepository()
    holder: dict[str, Any] = {}

    async def flip() -> None:
        await holder["flags"].save(
            FLAG_MEMORY_FACTS,
            enabled=False,
            percent=0,
            channels=[],
            regions=[],
            devices=[],
            description="stream 中途热改",
            updated_by="9001",
        )

    model = _FlagFlipModel(flip)
    async with _open(_settings(tmp_path), model=model, repo=repo) as (http, app, repo, model):
        holder["flags"] = app.state.feature_flags

        # 开跑时 facts 未配置（默认开）；stream 中途管理端把它关掉。
        first = await _chat(http, "它叫Lumina，对牛奶过敏")
        assert first[-1]["event"] == "done"
        facts_after_first = await repo.list_memory_facts("1001", None)
        # 在途 run 用启动快照：虽然 stream 期间开关已关，本轮仍照常写入事实。
        assert {f.key: f.value for f in facts_after_first} == {
            "pet_name": "Lumina",
            "allergy": "牛奶",
        }

        # 下一轮 run 才看到热改：不召回、也不再写入新事实。
        second = await _chat(http, "它叫团子，对花生过敏")
        assert FACTS_HEADER not in _system(model)
        assert (await _assistant_meta(repo, second))["memory_facts"] == 0
        facts_after_second = await repo.list_memory_facts("1001", None)
        assert {f.key: f.value for f in facts_after_second} == {
            "pet_name": "Lumina",
            "allergy": "牛奶",
        }

        # 删除配置回到默认开 → 再下一轮恢复召回。
        await _delete_flag(http, FLAG_MEMORY_FACTS)
        await _chat(http, "它叫什么名字")
        assert "宠物名字：Lumina" in _system(model)


# ---------------------------------------------------------------- 旁路任务路径


def _task(payload: dict[str, Any]) -> TaskMessage:
    return TaskMessage(
        id=f"task-{abs(hash(str(payload))) % 10**12:012d}",
        topic=TOPIC_MEMORY_OBSERVE,
        key="1001:run-1",
        payload=payload,
    )


async def test_consumer_respects_payload_flags_for_facts_and_profile() -> None:
    repo = InMemoryRepository()
    await repo.upsert_memory_fact(
        MemoryFact(id="", user_id="1001", pet_id=None, key="allergy", value="牛奶", confidence=0.95)
    )
    handlers = build_handlers(MemoryService(repo), repo, profiles=ProfileService(repo))

    await handlers[TOPIC_MEMORY_OBSERVE](
        _task(
            {
                "user_id": "1001",
                "pet_id": None,
                "text": "它叫Lumina，对牛奶过敏",
                "session_id": "s-1",
                "message_id": "m-1",
                "run_id": "r-1",
                "facts": False,
                "episodes": True,
            }
        )
    )

    # facts=false：不写新事实，也不触发画像重建（连版本都不该出现）。
    facts = await repo.list_memory_facts("1001", None)
    assert {f.key: f.value for f in facts} == {"allergy": "牛奶"}
    assert await repo.list_profile_versions("1001", None) == []


async def test_consumer_respects_payload_flags_for_episodes() -> None:
    repo = InMemoryRepository()
    handlers = build_handlers(MemoryService(repo), repo, profiles=ProfileService(repo))

    await handlers[TOPIC_MEMORY_OBSERVE](
        _task(
            {
                "user_id": "1001",
                "pet_id": None,
                "text": "上周给豆豆洗澡了",
                "message_id": "m-2",
                "facts": True,
                "episodes": False,
            }
        )
    )
    assert await repo.list_memory_episodes("1001", None, 10) == []

    await handlers[TOPIC_MEMORY_OBSERVE](
        _task(
            {
                "user_id": "1001",
                "pet_id": None,
                "text": "上周给豆豆洗澡了",
                "message_id": "m-3",
                "facts": True,
                "episodes": True,
            }
        )
    )
    episodes = await repo.list_memory_episodes("1001", None, 10)
    assert len(episodes) == 1 and episodes[0].source_message_id == "m-3"


async def test_consumer_legacy_payload_without_flag_fields_keeps_old_behaviour() -> None:
    repo = InMemoryRepository()
    handlers = build_handlers(MemoryService(repo), repo, profiles=ProfileService(repo))

    # 旧版本 run 投递的载荷没有 facts / episodes 字段 → 必须按 true 处理，向后兼容。
    await handlers[TOPIC_MEMORY_OBSERVE](
        _task(
            {
                "user_id": "1001",
                "pet_id": None,
                "text": "它叫Lumina，对牛奶过敏",
                "session_id": "s-1",
                "message_id": "m-4",
                "run_id": "r-4",
            }
        )
    )
    facts = await repo.list_memory_facts("1001", None)
    assert {f.key: f.value for f in facts} == {"pet_name": "Lumina", "allergy": "牛奶"}
    versions = await repo.list_profile_versions("1001", None)
    assert len(versions) == 1 and versions[0].fact_count == 2

    await handlers[TOPIC_MEMORY_OBSERVE](
        _task(
            {
                "user_id": "1001",
                "pet_id": None,
                "text": "上周给豆豆洗澡了",
                "message_id": "m-5",
            }
        )
    )
    episodes = await repo.list_memory_episodes("1001", None, 10)
    assert len(episodes) == 1 and episodes[0].kind == "bath"


async def test_task_payload_carries_flag_snapshot_to_consumer(tmp_path: Path) -> None:
    repo = InMemoryRepository()
    queue = InProcessTaskQueue(
        topic=TOPIC_MEMORY_OBSERVE, max_attempts=2, retry_base_s=0.0, retry_cap_s=0.0
    )
    async with _open(
        _settings(tmp_path, task_backend="memory"), repo=repo, task_queue=queue
    ) as (http, _app, repo, _model):
        await _chat(http, "你好呀")
        first = await queue.receive(TOPIC_MEMORY_OBSERVE, timeout_s=0.5)
        assert first is not None
        assert first.payload["facts"] is True
        assert first.payload["episodes"] is True

        # 只关事实：仍然投递任务（情景还要写），载荷里的 facts 变成 false、episodes 仍为 true。
        await _save_flag(http, FLAG_MEMORY_FACTS, enabled=False, percent=0)
        await _chat(http, "它叫Lumina")
        second = await queue.receive(TOPIC_MEMORY_OBSERVE, timeout_s=0.5)
        assert second is not None
        assert second.payload["facts"] is False
        assert second.payload["episodes"] is True
        # 端口上下文原样带上，consumer 才能把画像重建放对槽位。
        assert second.payload["user_id"] == "1001"
        assert second.payload["run_id"]

        # 连续两次 run 都设成 true 的开关没变；episodes 再关掉后两个都 false → run 直接跳过投递。
        await _save_flag(http, FLAG_MEMORY_EPISODES, enabled=False, percent=0)
        await _chat(http, "你好呀")
        assert await queue.receive(TOPIC_MEMORY_OBSERVE, timeout_s=0.3) is None
