"""情景记忆：把用户说过的「已经发生的事」抽成一段可召回的往事。

边界（与事实记忆一致，测试盯着）：
1. 只抽用户明确说过已经发生的事；整句问句不抽，否定只跳过所在片段，习惯句不抽；
2. 一条消息可抽出多个情景（`extract_episodes`）：按标点/并列连词切片，片段内按
   `EPISODE_KINDS` 的顺序取第一个命中；同 kind 可多次记录（按出现顺序带
   `source_index`，0 起），最多 `MAX_EPISODES_PER_MESSAGE` 条（按总候选计）。
   `extract_episode` 是只取首条的兼容包装；
3. 发生时间只精确到日，时间部分固定 `00:00:00`；相对时间按自然日近似；后一片段
   没有自己的时间词时继承前面最近一次识别到的时间，整条没有时间词则沿用旧规则
   （片段带完成体标记才记、默认今天）；越界到 MySQL DATETIME 下界（1000-01-01）
   之前的相对时间统一钳到该下界，`time_word` 仍保留用户原词；
4. 召回是确定性规则打分，不依赖向量库；召回失败不影响对话主链路。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from ..domain.models import MemoryEpisode

# 顺序即优先级：一句话里出现多个事件词时，记第一个。
EPISODE_KINDS: dict[str, str] = {
    "bath": "洗澡",
    "deworm": "驱虫",
    "vaccine": "疫苗",
    "checkup": "体检",
    "vet": "就医",
    "neuter": "绝育",
    "grooming": "美容",
    "nails": "剪指甲",
    "vomit": "呕吐",
    "diarrhea": "腹泻",
}

_ALIASES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("bath", ("洗澡", "泡澡", "洗了澡", "洗个澡")),
    ("deworm", ("驱虫",)),
    ("vaccine", ("疫苗", "打针", "接种")),
    ("checkup", ("体检", "复查")),
    ("vet", ("去医院", "看病", "就诊", "看医生", "挂号")),
    ("neuter", ("绝育",)),
    ("grooming", ("美容", "剃毛", "剪毛")),
    ("nails", ("剪指甲", "修指甲")),
    ("vomit", ("呕吐", "吐了", "吐过")),
    ("diarrhea", ("拉稀", "腹泻", "软便", "拉肚子")),
)

# 问句判定（整条）：不能因为陈述里夹了疑问词就把已经发生的事整条丢掉。
# 先抹掉「没什么问题」「没怎么闹」「哪里都没去」这类非疑问搭配，再找疑问词/疑问结构；
# 「几次 / 几天」只有在句尾才是提问（「吐了几次了」是陈述）。
_QUESTION_MARKERS = (
    "?",
    "？",
    "吗",
    "什么",
    "啥",
    "哪",
    "怎么",
    "多少",
    "是否",
    "多久",
    "是不是",
    "有没有",
    "能不能",
    "要不要",
    "会不会",
    "可不可以",
    "该不该",
    "行不行",
    "用不用",
)
_NON_QUESTION_RE = re.compile(
    r"没什么|没怎么|哪里都|哪儿都|哪都|哪也|什么都没|什么也|啥都|啥也|什么都|什么的"
    r"|哪怕|吗啡|不怎么样|多少有点"
)
_QUESTION_COUNT_TAIL = ("几次", "几天")
_NEGATION_MARKERS = ("没", "未", "不用", "不要", "不需要", "还没")
_COMPLETION_MARKERS = ("了", "过", "刚", "已经")

# 一条消息最多记 5 条情景：防「报菜名」式长消息把情景记忆灌爆。
MAX_EPISODES_PER_MESSAGE = 5

# 分句标点：先把消息切成候选片段（换行也算），再在片段内做连词细切。
_CLAUSE_SPLIT_RE = re.compile(r"[，,。；;！!？?\n\r、…]+")
# 并列/转折连词：只有左侧已经命中事件类型、且右侧还像一件事（命中类型或带否定）
# 才在此切分。这样「它又吐了」「今天又吐了」「今天天气不错还给它洗了澡」不会被切坏，
# 「体检也做了」「疫苗又打了」这类「事件名词 + 连词 + 动词」也不会把完成体切丢。
# 「还」在「还有/还要/还能」等固定搭配里不切；但「还没/没有」不保护——它们应该
# 作为后一片段的否定被跳过，而不是并回前段把前面的正事件也一起否定掉。
_CONJUNCTIONS: tuple[str, ...] = (
    "然后",
    "接着",
    "并且",
    "顺便",
    "而且",
    "但是",
    "可是",
    "不过",
    "然而",
    "只是",
    "还",
    "又",
    "但",
    "只",
    "也",
)
_CONJUNCTION_WORDS = tuple(sorted(_CONJUNCTIONS, key=len, reverse=True))
_HAI_PROTECT_NEXT = "有要能在算得可想欠愿"
_HAI_PROTECT_PREV = "归偿返退交奉送借"

_CN_NUMBERS = {
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
}
_SPACE_RE = re.compile(r"\s+")
_NUMBER_RE = r"(\d+|[一二两三四五六七八九十])"
_DAYS_AGO_RE = re.compile(_NUMBER_RE + r"\s*天前")
_WEEKS_AGO_RE = re.compile(_NUMBER_RE + r"\s*(?:周|个?星期)前")
_MONTHS_AGO_RE = re.compile(_NUMBER_RE + r"\s*个?月前")
_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")
# 连词切分时把前段末尾的时间词还给后段（见 `_move_trailing_time_word`）。
_TIME_WORD_TAIL_RE = re.compile(
    r"(?:大前天|前天|昨天|上上上个月|上上个月|上个月|半个月前|上上上周|上上周|上周|上星期"
    r"|今天|刚才|刚刚|这周|本周"
    r"|\d+\s*天前|\d+\s*(?:周|个?星期)前|\d+\s*个?月前"
    r"|[一二两三四五六七八九十]\s*天前|[一二两三四五六七八九十]\s*(?:周|个?星期)前"
    r"|[一二两三四五六七八九十]\s*个?月前)$"
)

# 召回阈值：0.55×类型命中 + 0.35×字符重叠 + 0.10×新鲜度。
# 阈值 0.50 意味着「事件类型必须命中」——只有时间/宠物名等碎词重合不会触发注入。
RECALL_THRESHOLD = 0.50
_RECENCY_DAYS = 90

# MySQL DATETIME 的下界是 1000-01-01 00:00:00。与其把「400000天前」写成 0931 年让
# MySQL 写入失败（旁路消费者重试/DLQ，同步兜底被 suppress 后情景静默丢失），不如在
# 抽取阶段就钳到可存储的下界；用户原话仍保留在 summary / time_word 里。
MIN_OCCURRED_DATE = date(1000, 1, 1)
# 超过 9 位的纯数字串不交给 int()/timedelta（位数上限/溢出），统一封顶后钳位。
_MAX_AGO_DAYS = 10**9


@dataclass(frozen=True)
class EpisodeCandidate:
    kind: str
    label: str
    summary: str
    occurred_at: str
    time_word: str
    source_index: int = 0


def label_of_kind(kind: str) -> str:
    return EPISODE_KINDS.get(kind, kind)


def extract_episodes(text: str, *, now: datetime | None = None) -> list[EpisodeCandidate]:
    """从一条用户消息里抽 0..N 个情景（同 kind 可按出现顺序多次记录）。

    切分：先按标点切成片段，再在「左侧已命中事件类型、右侧仍像事件（命中类型或带
    否定）」的连词前细切；切不出多个片段时整条按旧规则处理（summary 也保持原文），
    单事件消息行为与旧版一致。
    序号：同一条消息内同 kind 的候选按出现顺序编号（`source_index` 从 0 起），
    不同 kind 各自从 0 起；上限按总候选数计，重复 kind 也占名额。
    时间：片段自带相对时间就用它并更新锚点；没有就继承最近一次识别到的时间；
    没有可继承的锚点时沿用旧规则——片段带「了/过/刚/已经」才记、默认今天。
    相对时间算出早于 `MIN_OCCURRED_DATE` 的日期时钳到下界（`time_word` 不改）。
    """
    source = (text or "").strip()
    raw = _SPACE_RE.sub(" ", source).strip()
    if not raw or _looks_like_question(raw):
        return []
    moment = now or datetime.now()
    fragments = _split_fragments(source)
    fragments = (
        [raw] if len(fragments) <= 1 else _move_trailing_time_word(fragments, moment)
    )

    candidates: list[EpisodeCandidate] = []
    counts: dict[str, int] = {}
    anchor: tuple[date, str] | None = None
    for fragment in fragments:
        relative = _relative_date(fragment, moment)
        if relative is not None:
            # 任一前序片段（哪怕没命中类型或被否定）识别到时间，都作为后续片段的锚点：
            # 「昨天没洗澡，只剪了指甲」里的剪指甲也应落在昨天。
            anchor = relative
        kind = _match_kind(fragment)
        if kind is None or _is_negated(fragment):
            continue
        if relative is None:
            relative = anchor
        if relative is None and not any(marker in fragment for marker in _COMPLETION_MARKERS):
            # 没有时间词、也没有可继承的锚点：更像习惯（"它洗澡特别乖"），不记。
            continue
        occurred, time_word = relative or (_clamp_date(moment.date()), "今天")
        occurred_at = datetime.combine(occurred, datetime.min.time()).strftime("%Y-%m-%d %H:%M:%S")
        source_index = counts.get(kind, 0)
        candidates.append(
            EpisodeCandidate(
                kind=kind,
                label=label_of_kind(kind),
                summary=fragment[:180],
                occurred_at=occurred_at,
                time_word=time_word,
                source_index=source_index,
            )
        )
        counts[kind] = source_index + 1
        if len(candidates) >= MAX_EPISODES_PER_MESSAGE:
            break
    return candidates


def extract_episode(text: str, *, now: datetime | None = None) -> EpisodeCandidate | None:
    """单事件兼容包装：返回 `extract_episodes` 的首条；没有可记的内容返回 None。"""
    candidates = extract_episodes(text, now=now)
    return candidates[0] if candidates else None


def _split_fragments(source: str) -> list[str]:
    """按标点与并列/转折连词把消息切成候选片段（保留原词，只去首尾空白）。"""
    fragments: list[str] = []
    for chunk in _CLAUSE_SPLIT_RE.split(source):
        chunk = _SPACE_RE.sub(" ", chunk).strip()
        if chunk:
            fragments.extend(_split_conjunctions(chunk))
    return fragments


def _split_conjunctions(chunk: str) -> list[str]:
    """在左侧已命中事件类型、右侧仍像事件（命中类型或带否定）的连词前切。

    连词留在后一片段里（如「还剪了指甲」）；右侧既无类型又无否定时不切，避免把
    「体检也做了」切成「体检」+「也做了」而丢掉完成体「了」。
    """
    parts: list[str] = []
    start = 0
    index = 0
    while index < len(chunk):
        word = next((item for item in _CONJUNCTION_WORDS if chunk.startswith(item, index)), None)
        if word is not None:
            if (
                _can_split_before(chunk, index, word)
                and _match_kind(chunk[start:index]) is not None
                and (_match_kind(chunk[index:]) is not None or _is_negated(chunk[index:]))
            ):
                left = chunk[start:index].strip()
                if left:
                    parts.append(left)
                    start = index
            index += len(word)
            continue
        index += 1
    tail = chunk[start:].strip()
    if tail:
        parts.append(tail)
    return parts


def _can_split_before(chunk: str, index: int, word: str) -> bool:
    """「还/但」作固定搭配的一部分时不是连词，不切（如「还有」「不但」）。"""
    if word == "还":
        nxt = chunk[index + 1 : index + 2]
        prev = chunk[index - 1 : index] if index > 0 else ""
        if nxt and nxt in _HAI_PROTECT_NEXT:
            return False
        if prev and prev in _HAI_PROTECT_PREV:
            return False
    if word == "但":
        prev = chunk[index - 1 : index] if index > 0 else ""
        if prev and prev in "不非":
            return False
    return True


def _move_trailing_time_word(fragments: list[str], moment: datetime) -> list[str]:
    """无标点连词切分时，把前段末尾、其实修饰后段时间词挪回后段。

    「昨天吐了今天又吐了」先被切成「昨天吐了今天」+「又吐了」；不挪的话两条都会落在
    昨天，前一条 summary 还会多出「今天」。只在前段去掉时间词后仍命中事件、且后段
    自己没有时间词时才挪，避免影响「今天洗澡了还剪指甲」这类正常继承锚点的情况。
    """
    for index in range(1, len(fragments)):
        if _relative_date(fragments[index], moment) is not None:
            continue
        match = _TIME_WORD_TAIL_RE.search(fragments[index - 1])
        if match is None:
            continue
        head = fragments[index - 1][: match.start()].rstrip()
        if not head or _match_kind(head) is None:
            continue
        fragments[index - 1] = head
        fragments[index] = match.group(0) + fragments[index]
    return fragments


def score_episode(
    question: str, episode: MemoryEpisode, *, now: datetime | None = None
) -> float:
    """问题与往事的相关度：事件类型命中是主信号，字符重叠只用于排序。"""
    kind_hit = 1.0 if _kind_hit(question, episode) else 0.0
    overlap = _char_overlap(question, episode.summary)
    recency = _recency(episode.occurred_at, now or datetime.now())
    return round(0.55 * kind_hit + 0.35 * overlap + 0.10 * recency, 4)


def select_episodes(
    question: str,
    episodes: list[MemoryEpisode],
    *,
    limit: int = 3,
    now: datetime | None = None,
) -> list[MemoryEpisode]:
    """按相关度取前 N 条；同分时新的优先。"""
    if limit <= 0:
        return []
    scored = [(score_episode(question, episode, now=now), episode) for episode in episodes]
    scored.sort(
        key=lambda pair: (pair[0], pair[1].occurred_at or "", pair[1].id),
        reverse=True,
    )
    return [episode for score, episode in scored if score >= RECALL_THRESHOLD][:limit]


def format_episode_line(episode: MemoryEpisode) -> str:
    """给模型读的一行：日期 + 类型 + 原话 + 来源消息 id。"""
    day = (episode.occurred_at or "")[:10]
    head = f"{day}（{label_of_kind(episode.kind)}）：{episode.summary}" if day else (
        f"（{label_of_kind(episode.kind)}）：{episode.summary}"
    )
    line = f"- {head}"
    if episode.source_message_id:
        line += f"（来源消息 {episode.source_message_id}）"
    return line


def _looks_like_question(text: str) -> bool:
    stripped = text.rstrip("。.!！…~～ ")
    if stripped.endswith(("?", "？")):
        return True
    if stripped.endswith(_QUESTION_COUNT_TAIL):
        return True
    cleaned = _NON_QUESTION_RE.sub("", text)
    return any(marker in cleaned for marker in _QUESTION_MARKERS)


def _is_negated(text: str) -> bool:
    return any(marker in text for marker in _NEGATION_MARKERS)


def _alias_hit(text: str, alias: str) -> bool:
    """别名命中；允许在首字后插入一个「了」（剪指甲 / 剪了指甲、剃毛 / 剃了毛）。

    旧别名表只收「剪指甲」不收「剪了指甲」，导致「还剪了指甲」这类最常见的
    完成体说法命中不了 nails；这里统一兜住，`_match_kind` 与 `_kind_hit` 共用。
    """
    if alias in text:
        return True
    if len(alias) < 2 or "了" in alias or "过" in alias:
        return False
    return f"{alias[0]}了{alias[1:]}" in text


def _match_kind(text: str) -> str | None:
    for kind, aliases in _ALIASES:
        if any(_alias_hit(text, alias) for alias in aliases):
            return kind
    return None


def _relative_date(text: str, now: datetime) -> tuple[date, str] | None:
    today = now.date()
    # 「上上个月」包含「上个月」，「上上周」包含「上周」：长的必须排在前面。
    fixed: tuple[tuple[str, int], ...] = (
        ("大前天", 3),
        ("前天", 2),
        ("昨天", 1),
        ("上上上个月", 90),
        ("上上个月", 60),
        ("上个月", 30),
        ("半个月前", 15),
        ("上上上周", 21),
        ("上上周", 14),
        ("上周", 7),
        ("上星期", 7),
    )
    for word, days in fixed:
        if word in text:
            return _days_ago(today, days), word
    for word in ("今天", "刚才", "刚刚", "这周", "本周"):
        if word in text:
            return _clamp_date(today), "今天"
    for pattern, unit_days, label in (
        (_DAYS_AGO_RE, 1, "天前"),
        (_WEEKS_AGO_RE, 7, "周前"),
        (_MONTHS_AGO_RE, 30, "个月前"),
    ):
        match = pattern.search(text)
        if match is None:
            continue
        amount = _parse_number(match.group(1))
        if amount is not None:
            return _days_ago(today, amount * unit_days), f"{match.group(1)}{label}"
    return None


def _clamp_date(value: date) -> date:
    return MIN_OCCURRED_DATE if value < MIN_OCCURRED_DATE else value


def _days_ago(today: date, days: int) -> date:
    """`today` 往前 `days` 天；越过 MySQL DATETIME 下界就钳到 `MIN_OCCURRED_DATE`。"""
    if today <= MIN_OCCURRED_DATE or days >= (today - MIN_OCCURRED_DATE).days:
        return MIN_OCCURRED_DATE
    return today - timedelta(days=days)


def _parse_number(raw: str) -> int | None:
    if raw.isdigit():
        digits = raw.lstrip("0") or "0"
        if len(digits) > 9:
            return _MAX_AGO_DAYS
        if digits.isdecimal():
            return int(digits)
        return None
    return _CN_NUMBERS.get(raw)


def _kind_hit(question: str, episode: MemoryEpisode) -> bool:
    if label_of_kind(episode.kind) in question:
        return True
    for kind, aliases in _ALIASES:
        if kind == episode.kind and any(_alias_hit(question, alias) for alias in aliases):
            return True
    return False


def _char_overlap(question: str, summary: str) -> float:
    left = set(_CHAR_RE.findall(question))
    right = set(_CHAR_RE.findall(summary))
    if not left or not right:
        return 0.0
    return len(left & right) / min(len(left), len(right))


def _recency(occurred_at: str, now: datetime) -> float:
    try:
        occurred = datetime.strptime((occurred_at or "")[:10], "%Y-%m-%d").date()
    except ValueError:
        return 0.0
    days = max(0, (now.date() - occurred).days)
    return max(0.0, 1.0 - days / _RECENCY_DAYS)
