"""存储契约：会话 / 消息 / 运行 / 步骤。

四个不变量（memory 与 mysql 两套实现都必须满足，测试用同一套断言跑）：
1. 会话有主：`session_id` 存在但属于别的用户 → 抛 `Forbidden`，绝不"顺手新建"；
2. 消息顺序：`history()` 必须按时间正序返回，且只含 user/assistant；
3. 步骤序号：同一 run 内 `seq` 从 1 连续递增，跨 run 不串；
4. 运行终态：`finish_run` 之后 status 只能是 succeeded/failed/cancelled，不允许再改。
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Protocol

from ..domain.models import (
    MemoryEpisode,
    MemoryFact,
    Message,
    ProfileSnapshot,
    Run,
    RunDetail,
    RunStart,
    RunStatus,
    Session,
    SessionSummary,
    Step,
    Usage,
    UsageOverview,
    UsageSummary,
)
from ..rag.models import Chunk, Document, DocumentStatus

MAX_SESSION_ID = 9223372036854775807  # 与 MySQL BIGINT 主键上限一致
MAX_FACT_KEY_LENGTH = 64  # 事实键上限：小写 ASCII 标识符 [a-z][a-z0-9_.-]{0,63}
_FACT_KEY_RE = re.compile(r"[a-z][a-z0-9_.-]{0,63}")


def canonical_primary_id(raw: str | None) -> str | None:
    """返回规范正 BIGINT 主键（ASCII 正十进制、无前导零、≤ BIGINT），否则 None。

    S1.74 起会话 id 使用这一判定；S1.76 起运行 id、情景记忆 id 也共用同一把尺子：
    路由入口与仓储层都只认规范值，非规范一律按「查无此条」处理，绝不做 `int()`
    宽松归一（前导零 / 正号 / 全角数字 / 尾随空白都会借此误命中 MySQL 行）。
    先按 19 位长度上限拒绝，避免超长数字触发 Python 的 int 位数上限。
    """
    if not isinstance(raw, str) or not raw or len(raw) > 19:
        return None
    if not raw.isascii() or not raw.isdigit():
        return None
    number = int(raw)
    if number <= 0 or number > MAX_SESSION_ID or str(number) != raw:
        return None
    return str(number)


def canonical_session_id(session_id: str | None) -> str | None:
    """返回规范会话 id（ASCII 正十进制、无前导零、≤ BIGINT），否则 None。

    S1.74 起 memory 与 MySQL 共用这一个判定：`/agent/chat` 传入的非规范
    `session_id` 两端都按「未指定」处理（新建随机数字会话），读路径与路径参数
    则一律按「查无此会话」处理。S1.76 起委托给通用的 `canonical_primary_id`。
    """
    return canonical_primary_id(session_id)


def canonical_fact_key(key: str | None) -> str | None:
    """返回规范事实键（小写 ASCII 标识符 `[a-z][a-z0-9_.-]{0,63}`），否则 None。

    S1.76 起 memory 与 MySQL 共用这个契约：事实键是大小写敏感、逐字节精确的
    标识符（内部抽取器固定产出 pet_name/pet_age/pet_weight/allergy/food_avoid/
    food_like/vaccine 等小写键；点号允许出现，既有聚合测试使用 `g.high` 一类键）。
    MySQL 的 `utf8mb4_unicode_ci` 会把 `Allergy`、
    `allergy `、`ällergy` 折成 `allergy`，因此 SQL 比较改用 BINARY，且写路径
    只接收规范键（见 `require_fact_key`）；读/删/列路径把非规范键视作不存在。
    """
    if not isinstance(key, str) or _FACT_KEY_RE.fullmatch(key) is None:
        return None
    return key


def require_fact_key(key: str | None) -> str:
    """写路径（upsert）的事实键校验：不合规直接 ValueError，不静默小写化或改名。"""
    canonical = canonical_fact_key(key)
    if canonical is None:
        raise ValueError(
            f"非法事实键 {key!r}：只接受 [a-z][a-z0-9_.-]{{0,63}}"
            f"（1–{MAX_FACT_KEY_LENGTH} 位小写 ASCII 标识符）"
        )
    return canonical


def sort_memory_facts(items: list[MemoryFact]) -> list[MemoryFact]:
    """事实的统一排序：confidence DESC → update_time DESC（空值最后）→ key 码点序 ASC → pet_id ASC。

    S1.76 起 memory 与 MySQL 共用：MySQL 不再 `ORDER BY fact_key`
    （`utf8mb4_unicode_ci` 下 `_` 与 `-` 权重不同，`a_b` 会排到 `a-b` 之前），
    取回后用本函数排序再截断 limit。返回新列表，不修改入参。
    """
    ordered = sorted(items, key=lambda f: (f.key, f.pet_id or ""))
    ordered.sort(key=lambda f: (f.confidence, f.update_time or ""), reverse=True)
    return ordered


def fold_session_title(value: str | None) -> str:
    """管理端会话检索的唯一归一：先 NFC 组合，再 casefold。

    刻意不做 NFKC 与去音调：全角 `ＡＢＣ` 不等于半角 `abc`、`café` 不等于 `cafe`；
    casefold 负责 `ß`/`ẞ`→`ss`、希腊终 sigma `ς`→`σ`、连字 `ﬁ`→`fi` 等极端大小写折叠。
    """
    return unicodedata.normalize("NFC", value or "").casefold()


def session_title_matches(title: str | None, query: str | None) -> bool:
    """管理端会话 `q` 的判定：strip 后为空不筛，否则按 NFC+casefold 做字面子串匹配。

    S1.75 起 memory 与 MySQL 共用这一个函数：MySQL 不再用 `title LIKE`
    （utf8mb4_unicode_ci 既不折叠 `ß`/终 sigma，又把全角当半角），改为取回后由
    Python 统一过滤再分页，避免两端在极端 Unicode 上分叉。
    """
    if not query:
        return True
    needle = query.strip()
    if not needle:
        return True
    return fold_session_title(needle) in fold_session_title(title)


class AgentRepository(Protocol):
    async def get_or_create_session(
        self,
        session_id: str | None,
        user_id: str,
        pet_id: str | None,
        channel: str,
        title: str,
    ) -> Session: ...

    async def acquire_session(
        self,
        session_id: str | None,
        user_id: str,
        pet_id: str | None,
        channel: str,
        title: str,
    ) -> tuple[Session, bool]:
        """`get_or_create_session` 的同义入口，额外返回「本次是否新建了会话」。

        `/agent/chat` 的幂等败者可能在原子落库前刚建出一个空会话；只有本次新建的
        空会话才允许由 `discard_session_if_empty` 回收，避免误删已有对话。
        """
        ...

    async def discard_session_if_empty(self, session_id: str, user_id: str) -> bool:
        """删除本人且 `message_count==0` 的空会话；返回是否真的删掉。

        与 `start_run_with_message` 对同一条会话行加锁，避免并发写消息时被误删。
        """
        ...

    async def get_session(self, session_id: str, user_id: str) -> Session | None: ...

    async def add_message(self, msg: Message) -> Message: ...

    async def start_run(self, run: Run) -> Run: ...

    async def start_run_with_message(
        self, user_message: Message, run: Run
    ) -> RunStart:
        """原子占幂等键 + 写首条用户消息 + 递增会话消息数（S1.74）。

        唯一键 `(user_id, idempotency_key)` 仍由库层兜底：
        - 先到者：同一事务写入 run 与 user_message，`RunStart.created=True`；
        - 并发败者：不写消息、不递增计数，返回已有 run 与 `created=False`，
          `user_message=None`。调用方据此回放已有 run，保证「一条消息最多一次执行，
          也最多一条用户消息」。
        """
        ...

    async def find_run_by_idempotency(self, user_id: str, idempotency_key: str) -> Run | None:
        """按幂等键查已有运行；查不到返回 None。

        按**用户**而不是会话去重：首次请求可能失败在「会话还没建出来」之前，
        客户端此时拿不到 session_id，重试只能重发同一条消息；
        若按会话去重，重试会新建会话再执行一遍，幂等就失效了。

        唯一键 `(user_id, idempotency_key)` 在库层兜底：并发重复提交时，
        `start_run` 会撞唯一键并回查已有 run，保证「一条消息最多一次执行」。
        """
        ...

    async def get_run(self, run_id: str) -> Run | None: ...

    async def add_steps(self, run_id: str, steps: list[Step], start_seq: int = 1) -> None: ...

    async def finish_run(
        self,
        run_id: str,
        status: RunStatus,
        usage: Usage,
        latency_ms: int,
        error: str | None = None,
        *,
        error_code: str | None = None,
    ) -> None:
        """写终态；`error_code` 是机器可读错误码（S1.70），供事件日志过期后回放/收口。"""
        ...

    async def sweep_stale_runs(
        self, older_than_s: float, *, error: str, error_code: str | None = None
    ) -> list[str]:
        """把「进程没了、run 还停在 running」的脏数据收敛成终态，返回被收敛的 id。

        判据是**开始时间**而不是最后活动时间：运行总时长本来就被 `run_deadline_s` 兜住，
        超过阈值还停在 `running` 只能是进程没来得及收尾（强杀、OOM、断电）。
        必须条件更新（`WHERE status='running'`），多副本同时巡检时只有第一个能改到，
        第二个拿到 0 行就跳过——不能无脑覆盖别人的活。
        `error_code` 同 `finish_run`：janitor 巡检收敛写 `run_timeout`。
        """
        ...

    async def audit_tool_call(
        self,
        run_id: str,
        name: str,
        ok: bool,
        code: str | None,
        latency_ms: int,
        args_digest: str,
        *,
        event_id: str | None = None,
    ) -> None: ...

    async def history(self, session_id: str, limit: int) -> list[dict[str, Any]]: ...

    async def list_messages(self, session_id: str, limit: int = 50) -> list[Message]: ...

    async def ping(self) -> None:
        """就绪探针：连接可用则正常返回，否则抛异常（/readyz 据此判定 503）。"""
        ...

    # ---- 长期记忆 ----
    async def get_memory_fact(
        self, user_id: str, pet_id: str | None, key: str
    ) -> MemoryFact | None: ...

    async def upsert_memory_fact(self, fact: MemoryFact) -> MemoryFact: ...

    async def list_memory_facts(
        self, user_id: str, pet_id: str | None, limit: int | None = 10
    ) -> list[MemoryFact]:
        """按 `confidence DESC → update_time DESC → key ASC` 返回该 `(user, pet)` 的事实。

        `limit=None` 表示不截断（供数据导出使用）；`limit<=0` 返回空列表。
        """
        ...

    async def list_all_memory_facts(self, user_id: str) -> list[MemoryFact]:
        """一次查询列出该用户全部范围的事实（通用 + 所有宠物），供聚合接口分组截断。

        排序与单范围列表一致：`confidence DESC → update_time DESC → key ASC`；
        只返回该 `user_id` 的行，不做跨用户查询。
        """
        ...

    async def delete_memory_fact(self, user_id: str, pet_id: str | None, key: str) -> bool:
        """删除一条事实，返回是否真的删到了（False → 接口层 404）。

        物理删除：这是用户行使删除权，不是管理端审计场景；
        `pet_id=None` 与 `pet_id=0` 视为同一槽位（与 `uk_user_pet_key` 一致）。
        """
        ...

    # ---- 情景记忆 ----
    async def add_memory_episode(self, episode: MemoryEpisode) -> MemoryEpisode:
        """写入一条情景；同一
        `(user_id, source_message_id, kind, source_index)` 重复写入返回已有行。
        """
        ...

    async def list_memory_episodes(
        self, user_id: str, pet_id: str | None, limit: int | None = 50
    ) -> list[MemoryEpisode]:
        """按发生时间倒序返回该 `(user, pet)` 的情景。

        `limit=None` 表示不截断（供数据导出使用）；`limit<=0` 返回空列表。
        """
        ...

    async def delete_memory_episode(
        self, user_id: str, pet_id: str | None, episode_id: str
    ) -> bool:
        """删除一条情景，返回是否真的删到了（False → 接口层 404）。"""
        ...

    # ---- 用量 ----
    async def usage_summary(self, user_id: str, since: str | None = None) -> UsageSummary: ...

    # ---- 画像快照（追加式版本） ----
    async def next_profile_version(self, user_id: str, pet_id: str | None) -> int:
        """返回该 `(user, pet)` 的下一个版本号（1 起；并发下由唯一键兜底）。"""
        ...

    async def save_profile_snapshot(self, snapshot: ProfileSnapshot) -> ProfileSnapshot:
        """写入一版画像；同一 `(user, pet, version)` 重复写入抛 `ValueError`。"""
        ...

    async def latest_profile_snapshot(
        self, user_id: str, pet_id: str | None
    ) -> ProfileSnapshot | None:
        """取最新一版；没有返回 None（接口层转 404）。"""
        ...

    async def list_profile_versions(
        self, user_id: str, pet_id: str | None, limit: int = 10
    ) -> list[ProfileSnapshot]:
        """按版本倒序返回历史快照，供管理端 diff。"""
        ...

    async def prune_profile_versions(self, user_id: str, pet_id: str | None, keep: int) -> int:
        """只保留最近 `keep` 版，返回删除条数（画像膨胀保护）。"""
        ...

    async def latest_memory_update(self, user_id: str, pet_id: str | None) -> str | None:
        """最新一条事实的更新时间：用于判断画像是否过期（stale）。"""
        ...

    # ---- 管理端只读（调用方必须先校验 admin 角色，仓储层不做权限判断） ----
    async def list_sessions(
        self,
        *,
        page: int,
        page_size: int,
        user_id: str | None = None,
        query: str | None = None,
    ) -> tuple[int, list[SessionSummary]]:
        """分页列出会话：返回 (总数, 当前页)。排序固定为最近活跃在前。"""
        ...

    async def get_session_any(self, session_id: str) -> Session | None:
        """无条件按 id 取会话（管理员视角）；普通用户路径不要用这个。"""
        ...

    async def list_runs(self, session_id: str) -> list[RunDetail]:
        """某会话的全部运行轨迹（含 steps），按时间正序。"""
        ...

    async def usage_overview(self, since: str | None = None) -> UsageOverview:
        """全局用量：总量 + 按天趋势 + 按模型分账，只统计 succeeded 的 run。"""
        ...

    # ---- 文档问答（RAG）----
    # 契约：所有读写都带 user_id；`get_document` / `delete_document` 传别人 id 返回 None，
    # 不抛异常（接口层统一 404，避免泄露"存在但不属于你"）。
    async def create_document(self, document: Document) -> Document:
        """落一条文档记录；同一用户同 sha 已存在时返回既有记录（去重）。"""
        ...

    async def get_document(self, user_id: str, document_id: str) -> Document | None: ...

    async def get_document_by_sha(self, user_id: str, sha256: str) -> Document | None: ...

    async def list_documents(
        self, user_id: str, *, pet_id: str | None = None, limit: int = 50
    ) -> list[Document]: ...

    async def update_document(
        self,
        document_id: str,
        *,
        status: DocumentStatus | None = None,
        error: str | None = None,
        chunk_count: int | None = None,
    ) -> Document:
        """只改状态机字段；文档不存在抛 NotFound（由上层兜）。"""
        ...

    async def delete_document(self, user_id: str, document_id: str) -> bool:
        """软删文档 + 硬删其切片，返回是否删到。"""
        ...

    async def add_chunks(self, chunks: list[Chunk]) -> None: ...

    async def list_chunks(
        self, user_id: str, *, pet_id: str | None = None, limit: int = 2000
    ) -> list[Chunk]:
        """检索用：只返回该用户的块，按创建时间倒序截断。"""
        ...

    async def aclose(self) -> None: ...
