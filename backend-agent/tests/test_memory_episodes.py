"""C1 第一刀 + 第二刀：情景记忆的抽取（单/多事件）、幂等、召回与隔离。

这里只测规则与服务层；HTTP 形状在 `test_memory_api.py`，跨轮注入在 `test_api.py`。
"""

from __future__ import annotations

from datetime import datetime

from app.domain.models import MemoryEpisode
from app.memory.episodes import (
    EPISODE_KINDS,
    MAX_EPISODES_PER_MESSAGE,
    extract_episode,
    extract_episodes,
    format_episode_line,
    label_of_kind,
    score_episode,
    select_episodes,
)
from app.memory.service import MemoryService
from app.storage.memory import InMemoryRepository

NOW = datetime(2026, 11, 19, 21, 0, 0)


def test_extracts_bath_with_relative_date() -> None:
    candidate = extract_episode("上周给豆豆洗澡了", now=NOW)
    assert candidate is not None
    assert candidate.kind == "bath"
    assert candidate.label == "洗澡"
    assert candidate.occurred_at == "2026-11-12 00:00:00"
    assert candidate.summary == "上周给豆豆洗澡了"
    assert candidate.time_word == "上周"


def test_extracts_event_without_time_word_when_completed() -> None:
    candidate = extract_episode("刚给豆豆洗了澡", now=NOW)
    assert candidate is not None
    assert candidate.kind == "bath"
    assert candidate.occurred_at == "2026-11-19 00:00:00"


def test_extracts_numeric_days_ago() -> None:
    candidate = extract_episode("豆豆 3 天前吐了", now=NOW)
    assert candidate is not None
    assert candidate.kind == "vomit"
    assert candidate.occurred_at == "2026-11-16 00:00:00"


def test_extracts_last_month() -> None:
    candidate = extract_episode("上个月给它做了驱虫", now=NOW)
    assert candidate is not None
    assert candidate.kind == "deworm"
    assert candidate.occurred_at == "2026-10-20 00:00:00"


def test_question_is_not_an_episode() -> None:
    assert extract_episode("上次洗澡是什么时候？", now=NOW) is None


def test_negation_is_not_an_episode() -> None:
    assert extract_episode("今天没洗澡", now=NOW) is None


def test_habit_is_not_an_episode() -> None:
    assert extract_episode("它洗澡特别乖", now=NOW) is None


def test_unknown_event_is_not_an_episode() -> None:
    assert extract_episode("昨天带它去公园了", now=NOW) is None


# ---------------------------------------------------------------- C1 第二刀：一条消息多事件


def test_extract_episodes_returns_each_distinct_kind() -> None:
    events = extract_episodes("今天给年糕洗了澡，还剪了指甲", now=NOW)
    assert [event.kind for event in events] == ["bath", "nails"]
    assert [event.label for event in events] == ["洗澡", "剪指甲"]
    assert [event.summary for event in events] == ["今天给年糕洗了澡", "还剪了指甲"]
    assert [event.occurred_at for event in events] == [
        "2026-11-19 00:00:00",
        "2026-11-19 00:00:00",
    ]
    assert [event.time_word for event in events] == ["今天", "今天"]


def test_extract_episodes_splits_on_clause_punctuation_and_newline() -> None:
    events = extract_episodes("昨天吐了；还拉稀了\n今天洗澡了", now=NOW)
    assert [event.kind for event in events] == ["vomit", "diarrhea", "bath"]
    assert [event.occurred_at for event in events] == [
        "2026-11-18 00:00:00",
        "2026-11-18 00:00:00",
        "2026-11-19 00:00:00",
    ]
    assert [event.time_word for event in events] == ["昨天", "昨天", "今天"]


def test_extract_episodes_splits_on_conjunctions_without_punctuation() -> None:
    events = extract_episodes("今天洗了澡然后驱虫了", now=NOW)
    assert [event.kind for event in events] == ["bath", "deworm"]
    assert [event.summary for event in events] == ["今天洗了澡", "然后驱虫了"]

    events = extract_episodes("今天给年糕洗了澡还剪了指甲", now=NOW)
    assert [event.kind for event in events] == ["bath", "nails"]
    assert [event.summary for event in events] == ["今天给年糕洗了澡", "还剪了指甲"]

    # 「也」后面也是独立事件时照样切；后段无时间词就继承前段的「昨天」。
    events = extract_episodes("昨天洗澡了也剪了指甲", now=NOW)
    assert [event.kind for event in events] == ["bath", "nails"]
    assert [event.occurred_at for event in events] == [
        "2026-11-18 00:00:00",
        "2026-11-18 00:00:00",
    ]


def test_extract_episodes_keeps_event_noun_before_conjunction() -> None:
    # 「事件名词 + 连词 + 动词」切开会把完成体「了」丢给右段，整条没有时间词时
    # 左段会因缺完成体被跳过、右段又没有类型：这类句子必须保持旧版整句行为。
    events = extract_episodes("体检也做了", now=NOW)
    assert [(event.kind, event.occurred_at, event.summary) for event in events] == [
        ("checkup", "2026-11-19 00:00:00", "体检也做了")
    ]
    assert [event.kind for event in extract_episodes("疫苗又打了", now=NOW)] == ["vaccine"]
    # 右侧虽无事件类型但带否定时仍切：否定只跳后段，前段的正事件保留。
    events = extract_episodes("今天洗澡了但没洗干净", now=NOW)
    assert [(event.kind, event.summary) for event in events] == [("bath", "今天洗澡了")]


def test_extract_episodes_inherits_latest_time_anchor() -> None:
    events = extract_episodes("昨天带它去体检了，今天又吐了，还拉稀了", now=NOW)
    assert [event.kind for event in events] == ["checkup", "vomit", "diarrhea"]
    assert [event.occurred_at for event in events] == [
        "2026-11-18 00:00:00",
        "2026-11-19 00:00:00",
        "2026-11-19 00:00:00",
    ]
    assert [event.time_word for event in events] == ["昨天", "今天", "今天"]


def test_extract_episodes_anchor_survives_negated_or_unmatched_fragments() -> None:
    # 被否定的片段不产出情景，但它识别到的时间仍是后续片段的锚点。
    events = extract_episodes("昨天没洗澡，只剪了指甲", now=NOW)
    assert [event.kind for event in events] == ["nails"]
    assert events[0].occurred_at == "2026-11-18 00:00:00"
    assert events[0].time_word == "昨天"

    # 未命中类型但带时间词的片段也推进锚点；后面的「还洗了澡」继承「今天」。
    events = extract_episodes("昨天带它去公园了，今天剪了指甲，还洗了澡", now=NOW)
    assert [event.kind for event in events] == ["nails", "bath"]
    assert [event.occurred_at for event in events] == [
        "2026-11-19 00:00:00",
        "2026-11-19 00:00:00",
    ]

    # 一个片段命中多个类型时仍按 EPISODE_KINDS 顺序只取第一个。
    assert extract_episodes("今天洗澡了还剪了指甲", now=NOW)[0].kind == "bath"


def test_extract_episodes_skips_negated_fragment_only() -> None:
    events = extract_episodes("今天给年糕洗了澡，但是没剪指甲", now=NOW)
    assert [event.kind for event in events] == ["bath"]
    assert len(events) == 1

    events = extract_episodes("今天没洗澡，还剪了指甲", now=NOW)
    assert [event.kind for event in events] == ["nails"]

    # 「了」不能把否定片段并进前段：前段的洗澡仍要记，后段的驱虫被跳过。
    events = extract_episodes("今天洗澡了还没驱虫", now=NOW)
    assert [event.kind for event in events] == ["bath"]
    assert events[0].summary == "今天洗澡了"


def test_extract_episodes_whole_question_or_blank_returns_empty() -> None:
    assert extract_episodes("今天洗澡了，还剪了指甲吗？", now=NOW) == []
    assert extract_episodes("今天洗澡了吗", now=NOW) == []
    assert extract_episodes("  ", now=NOW) == []
    assert extract_episodes("", now=NOW) == []


def test_extract_episodes_keeps_same_kind_occurrences_with_source_index() -> None:
    events = extract_episodes("昨天洗澡了，今天又洗澡了，还剪了指甲", now=NOW)
    assert [event.kind for event in events] == ["bath", "bath", "nails"]
    assert [event.summary for event in events] == [
        "昨天洗澡了",
        "今天又洗澡了",
        "还剪了指甲",
    ]
    assert [event.occurred_at for event in events] == [
        "2026-11-18 00:00:00",
        "2026-11-19 00:00:00",
        "2026-11-19 00:00:00",
    ]
    assert [event.source_index for event in events] == [0, 1, 0]


def test_extract_episodes_source_index_is_per_kind_in_appearance_order() -> None:
    events = extract_episodes(
        "昨天洗澡了，今天又洗澡了，还剪了指甲，今天又剪了指甲", now=NOW
    )
    assert [event.kind for event in events] == ["bath", "bath", "nails", "nails"]
    assert [event.source_index for event in events] == [0, 1, 0, 1]
    assert [event.occurred_at for event in events] == [
        "2026-11-18 00:00:00",
        "2026-11-19 00:00:00",
        "2026-11-19 00:00:00",
        "2026-11-19 00:00:00",
    ]


def test_extract_episodes_without_time_requires_completion_or_inherits_anchor() -> None:
    # 无时间词、无完成体 → 不记（旧规则）
    assert extract_episodes("它洗澡特别乖", now=NOW) == []
    # 无时间词、有完成体 → 默认今天
    events = extract_episodes("刚给豆豆洗了澡", now=NOW)
    assert [(event.kind, event.occurred_at) for event in events] == [
        ("bath", "2026-11-19 00:00:00")
    ]
    # 前一段有时间锚点时，后一段没有时间词/完成体也继承今天
    events = extract_episodes("今天洗了澡还剪指甲", now=NOW)
    assert [event.kind for event in events] == ["bath", "nails"]
    assert events[1].occurred_at == "2026-11-19 00:00:00"
    # 整条没有时间词：每段各凭完成体标记（「刚」/「了」）记，默认今天；
    # 默认今天不设锚点，后段「还剪指甲」没有完成体标记所以不记
    events = extract_episodes("刚洗了澡还剪了指甲", now=NOW)
    assert [event.kind for event in events] == ["bath", "nails"]
    assert [event.occurred_at for event in events] == [
        "2026-11-19 00:00:00",
        "2026-11-19 00:00:00",
    ]
    assert [event.kind for event in extract_episodes("刚洗了澡还剪指甲", now=NOW)] == ["bath"]


def test_extract_episodes_caps_at_max_per_message() -> None:
    text = "今天洗澡了，还剪了指甲，还驱虫了，还打疫苗了，还体检了，还绝育了"
    events = extract_episodes(text, now=NOW)
    assert MAX_EPISODES_PER_MESSAGE == 5
    assert [event.kind for event in events] == [
        "bath",
        "nails",
        "deworm",
        "vaccine",
        "checkup",
    ]
    assert all(event.occurred_at == "2026-11-19 00:00:00" for event in events)


def test_extract_episodes_cap_counts_repeated_kinds() -> None:
    text = "昨天洗澡了，今天又洗澡了，还洗澡了，又洗澡了，还洗澡了，又洗澡了"
    events = extract_episodes(text, now=NOW)
    assert [event.kind for event in events] == ["bath"] * MAX_EPISODES_PER_MESSAGE
    assert [event.source_index for event in events] == [0, 1, 2, 3, 4]
    assert [event.occurred_at for event in events] == [
        "2026-11-18 00:00:00",
        "2026-11-19 00:00:00",
        "2026-11-19 00:00:00",
        "2026-11-19 00:00:00",
        "2026-11-19 00:00:00",
    ]


def test_extract_episodes_normalizes_whitespace_and_truncates_summary() -> None:
    events = extract_episodes("  今天   洗澡了，\n 还剪了指甲  ", now=NOW)
    assert [event.summary for event in events] == ["今天 洗澡了", "还剪了指甲"]

    long_tail = "还剪了指甲" + "啊" * 300
    events = extract_episodes(f"今天洗澡了，{long_tail}", now=NOW)
    assert [event.kind for event in events] == ["bath", "nails"]
    assert len(events[1].summary) == 180
    assert events[1].summary == long_tail[:180]


def test_extract_episodes_does_not_split_protected_haiyou() -> None:
    # 「还有」不是并列连词：不切分，整条只按 EPISODE_KINDS 顺序取第一个命中。
    events = extract_episodes("今天洗澡了还有驱虫", now=NOW)
    assert [event.kind for event in events] == ["bath"]
    assert events[0].summary == "今天洗澡了还有驱虫"


def test_extract_episode_is_first_candidate_compat_wrapper() -> None:
    texts = (
        "上周给豆豆洗澡了",
        "今天给年糕洗了澡，还剪了指甲",
        "上次洗澡是什么时候？",
        "今天没洗澡",
        "   ",
    )
    for text in texts:
        events = extract_episodes(text, now=NOW)
        single = extract_episode(text, now=NOW)
        assert single == (events[0] if events else None)
    first = extract_episode("今天给年糕洗了澡，还剪了指甲", now=NOW)
    assert first is not None
    assert first.kind == "bath"


def test_label_of_kind_falls_back_to_raw_kind() -> None:
    assert label_of_kind("bath") == "洗澡"
    assert label_of_kind("unknown") == "unknown"
    assert "bath" in EPISODE_KINDS


async def test_record_episode_is_idempotent_by_source_message() -> None:
    repo = InMemoryRepository()
    service = MemoryService(repo)

    first = await service.record_episode(
        "1001", None, "昨天给豆豆洗澡了", session_id="11", message_id="9001", now=NOW
    )
    second = await service.record_episode(
        "1001", None, "昨天给豆豆洗澡了", session_id="11", message_id="9001", now=NOW
    )

    assert first is not None and second is not None
    assert first.id == second.id
    episodes = await repo.list_memory_episodes("1001", None, 10)
    assert len(episodes) == 1
    assert episodes[0].source_message_id == "9001"
    assert episodes[0].session_id == "11"


async def test_record_episode_skips_question() -> None:
    repo = InMemoryRepository()
    service = MemoryService(repo)
    saved = await service.record_episode("1001", None, "上次洗澡是什么时候", now=NOW)
    assert saved is None
    assert await repo.list_memory_episodes("1001", None, 10) == []


async def test_record_episodes_saves_all_kinds_and_is_idempotent() -> None:
    repo = InMemoryRepository()
    service = MemoryService(repo)
    text = "今天给豆豆洗了澡，还剪了指甲"
    first = await service.record_episodes(
        "1001", None, text, session_id="11", message_id="9001", now=NOW
    )
    assert [episode.kind for episode in first] == ["bath", "nails"]
    assert [episode.summary for episode in first] == ["今天给豆豆洗了澡", "还剪了指甲"]
    assert all(episode.source_message_id == "9001" for episode in first)
    assert all(episode.session_id == "11" for episode in first)
    assert [episode.detail.get("time_word") for episode in first] == ["今天", "今天"]
    assert len({episode.id for episode in first}) == 2

    # 同消息重复投递：同 kind 命中已有行，不新增
    second = await service.record_episodes(
        "1001", None, text, session_id="11", message_id="9001", now=NOW
    )
    assert [episode.id for episode in second] == [episode.id for episode in first]
    episodes = await repo.list_memory_episodes("1001", None, 10)
    assert sorted(episode.kind for episode in episodes) == ["bath", "nails"]
    assert len(episodes) == 2

    # 不同消息、同类型：是两条独立情景（幂等键只在同一 source_message_id 内生效）
    third = await service.record_episodes(
        "1001", None, "今天又给豆豆洗了澡", session_id="12", message_id="9002", now=NOW
    )
    assert [episode.kind for episode in third] == ["bath"]
    assert third[0].id not in {episode.id for episode in first}
    episodes = await repo.list_memory_episodes("1001", None, 10)
    assert sorted((episode.source_message_id, episode.kind) for episode in episodes) == [
        ("9001", "bath"),
        ("9001", "nails"),
        ("9002", "bath"),
    ]


async def test_record_episodes_returns_empty_for_non_episode_message() -> None:
    repo = InMemoryRepository()
    service = MemoryService(repo)
    assert await service.record_episodes("1001", None, "上次洗澡是什么时候", now=NOW) == []
    assert await service.record_episodes("1001", None, "今天没洗澡", now=NOW) == []
    assert await repo.list_memory_episodes("1001", None, 10) == []


async def test_record_episode_compat_wrapper_returns_first_and_saves_all() -> None:
    repo = InMemoryRepository()
    service = MemoryService(repo)
    first = await service.record_episode(
        "1001", None, "今天给豆豆洗了澡，还剪了指甲", message_id="9001", now=NOW
    )
    assert first is not None
    assert first.kind == "bath"
    episodes = await repo.list_memory_episodes("1001", None, 10)
    assert sorted(episode.kind for episode in episodes) == ["bath", "nails"]


async def test_record_episodes_same_kind_occurrences_get_distinct_rows() -> None:
    repo = InMemoryRepository()
    service = MemoryService(repo)
    saved = await service.record_episodes(
        "1001", None, "昨天洗澡了，今天又洗澡了，还剪了指甲", message_id="9001", now=NOW
    )
    assert [episode.kind for episode in saved] == ["bath", "bath", "nails"]
    assert [episode.source_index for episode in saved] == [0, 1, 0]
    assert [episode.occurred_at for episode in saved] == [
        "2026-11-18 00:00:00",
        "2026-11-19 00:00:00",
        "2026-11-19 00:00:00",
    ]
    assert len({episode.id for episode in saved}) == 3
    listed = await repo.list_memory_episodes("1001", None, 10)
    assert len(listed) == 3

    # 同一条消息重放：四元组幂等命中已有行，不新增也不改日期。
    replay = await service.record_episodes(
        "1001", None, "昨天洗澡了，今天又洗澡了，还剪了指甲", message_id="9001", now=NOW
    )
    assert [episode.id for episode in replay] == [episode.id for episode in saved]
    assert len(await repo.list_memory_episodes("1001", None, 10)) == 3


async def test_episode_lines_recall_includes_same_kind_occurrences() -> None:
    repo = InMemoryRepository()
    service = MemoryService(repo)
    await service.record_episodes(
        "1001", None, "昨天洗澡了，今天又洗澡了，还剪了指甲", message_id="9001", now=NOW
    )
    lines = await service.episode_lines("1001", None, "上次洗澡是什么时候", now=NOW)
    assert len(lines) == 2
    assert {
        "- 2026-11-18（洗澡）：昨天洗澡了（来源消息 9001）",
        "- 2026-11-19（洗澡）：今天又洗澡了（来源消息 9001）",
    } <= set(lines)


async def test_episode_lines_recall_new_kind_from_multi_episode_message() -> None:
    repo = InMemoryRepository()
    service = MemoryService(repo)
    await service.record_episodes(
        "1001", None, "今天给豆豆洗了澡，还剪了指甲", message_id="9001", now=NOW
    )
    nails_lines = await service.episode_lines("1001", None, "上次剪指甲是什么时候", now=NOW)
    assert nails_lines == ["- 2026-11-19（剪指甲）：还剪了指甲（来源消息 9001）"]
    bath_lines = await service.episode_lines("1001", None, "上次洗澡是什么时候", now=NOW)
    assert bath_lines == ["- 2026-11-19（洗澡）：今天给豆豆洗了澡（来源消息 9001）"]


async def test_episode_lines_recall_matching_event_only() -> None:
    repo = InMemoryRepository()
    service = MemoryService(repo)
    bath = await service.record_episode(
        "1001", None, "上周给豆豆洗澡了", message_id="9001", now=NOW
    )
    await service.record_episode(
        "1001", None, "昨天带它去打了疫苗", message_id="9002", now=NOW
    )
    assert bath is not None

    lines = await service.episode_lines("1001", None, "上次洗澡是什么时候", now=NOW)
    assert lines == ["- 2026-11-12（洗澡）：上周给豆豆洗澡了（来源消息 9001）"]
    unrelated = await service.episode_lines("1001", None, "它今天吃饭怎么样", now=NOW)
    assert unrelated == []


async def test_episode_is_isolated_by_user_and_pet() -> None:
    repo = InMemoryRepository()
    service = MemoryService(repo)
    await service.record_episode(
        "1001", "p1", "昨天给豆豆洗澡了", message_id="9001", now=NOW
    )

    assert await service.episode_lines("1001", "p1", "上次洗澡是什么时候", now=NOW)
    assert await service.episode_lines("1001", "p2", "上次洗澡是什么时候", now=NOW) == []
    assert await service.episode_lines("2002", "p1", "上次洗澡是什么时候", now=NOW) == []


def test_format_episode_line_without_source() -> None:
    episode = MemoryEpisode(
        id="1",
        user_id="1001",
        summary="豆豆吐了",
        occurred_at="2026-11-18 00:00:00",
        kind="vomit",
    )
    assert format_episode_line(episode) == "- 2026-11-18（呕吐）：豆豆吐了"


def test_select_episodes_requires_kind_match() -> None:
    old = MemoryEpisode(
        id="1",
        user_id="1001",
        summary="上周给豆豆洗澡了",
        occurred_at="2026-11-12 00:00:00",
        kind="bath",
    )
    unrelated = MemoryEpisode(
        id="2",
        user_id="1001",
        summary="昨天带它去打了疫苗",
        occurred_at="2026-11-18 00:00:00",
        kind="vaccine",
    )
    picked = select_episodes("上次洗澡是什么时候", [old, unrelated], now=NOW)
    assert [episode.id for episode in picked] == ["1"]
    assert score_episode("上次洗澡是什么时候", old, now=NOW) >= 0.5


def test_select_episodes_keeps_multiple_same_kind_candidates() -> None:
    older = MemoryEpisode(
        id="1",
        user_id="1001",
        summary="昨天洗澡了",
        occurred_at="2026-11-18 00:00:00",
        kind="bath",
        source_message_id="9001",
        source_index=0,
    )
    newer = MemoryEpisode(
        id="2",
        user_id="1001",
        summary="今天又洗澡了",
        occurred_at="2026-11-19 00:00:00",
        kind="bath",
        source_message_id="9001",
        source_index=1,
    )
    picked = select_episodes("上次洗澡是什么时候", [older, newer], now=NOW)
    assert {episode.id for episode in picked} == {"1", "2"}


# ---------------------------------------------------------------- S1.69：抽取边界


def test_question_words_inside_statements_do_not_drop_episodes() -> None:
    """陈述里夹着「没什么 / 没怎么 / 哪里都」时，不能把已发生的事整条当问句丢掉。"""
    checkup = extract_episodes("昨天带它去体检了，医生说没什么问题", now=NOW)
    assert [(event.kind, event.occurred_at) for event in checkup] == [
        ("checkup", "2026-11-18 00:00:00")
    ]
    bath = extract_episodes("今天给它洗澡了，它很乖，没怎么闹", now=NOW)
    assert [(event.kind, event.occurred_at) for event in bath] == [
        ("bath", "2026-11-19 00:00:00")
    ]
    checkup = extract_episodes("昨天带它去体检了，哪里都没去", now=NOW)
    assert [(event.kind, event.occurred_at) for event in checkup] == [
        ("checkup", "2026-11-18 00:00:00")
    ]


def test_question_structures_are_still_questions() -> None:
    """收窄问句判定后，真正在提问的句子（含「是不是 / 有没有 / 几次」）仍不记。"""
    for text in (
        "上次洗澡是什么时候",
        "它是不是洗澡了",
        "今天有没有洗澡",
        "今天要不要洗澡",
        "今天能不能洗澡",
        "它今天吐了几次",
        "它吐了几天",
    ):
        assert extract_episodes(text, now=NOW) == [], text
    # 「吐了几次了」是陈述（句尾是完成体「了」），不是句尾的「几次」。
    events = extract_episodes("它今天吐了几次了", now=NOW)
    assert [event.kind for event in events] == ["vomit"]


def test_extract_episodes_moves_trailing_time_word_without_punctuation() -> None:
    """无标点连词切分时，前段末尾的时间词属于后一事件，不能两条都记成昨天。"""
    events = extract_episodes("昨天吐了今天又吐了", now=NOW)
    assert [
        (event.kind, event.occurred_at, event.summary, event.time_word) for event in events
    ] == [
        ("vomit", "2026-11-18 00:00:00", "昨天吐了", "昨天"),
        ("vomit", "2026-11-19 00:00:00", "今天又吐了", "今天"),
    ]

    events = extract_episodes("昨天给豆豆洗了澡今天又剪了指甲", now=NOW)
    assert [(event.kind, event.occurred_at, event.summary) for event in events] == [
        ("bath", "2026-11-18 00:00:00", "昨天给豆豆洗了澡"),
        ("nails", "2026-11-19 00:00:00", "今天又剪了指甲"),
    ]

    events = extract_episodes("昨天洗澡了今天又洗澡了", now=NOW)
    assert [
        (event.occurred_at, event.summary, event.source_index) for event in events
    ] == [
        ("2026-11-18 00:00:00", "昨天洗澡了", 0),
        ("2026-11-19 00:00:00", "今天又洗澡了", 1),
    ]


def test_extract_episodes_supports_multi_digit_days_ago() -> None:
    """原来只支持 1–2 位数字，会把「100天前」截成「00天前」→ 记成今天。"""
    events = extract_episodes("100天前洗澡了", now=NOW)
    assert [event.occurred_at for event in events] == ["2026-08-11 00:00:00"]
    events = extract_episodes("365天前带它去体检了", now=NOW)
    assert [event.occurred_at for event in events] == ["2025-11-19 00:00:00"]


def test_extract_episodes_understands_this_week_and_three_weeks_ago() -> None:
    events = extract_episodes("上上上周洗澡了", now=NOW)
    assert [event.occurred_at for event in events] == ["2026-10-29 00:00:00"]
    events = extract_episodes("上周洗澡了，这周又洗澡了", now=NOW)
    assert [event.occurred_at for event in events] == [
        "2026-11-12 00:00:00",
        "2026-11-19 00:00:00",
    ]
    assert [event.time_word for event in events] == ["上周", "今天"]
