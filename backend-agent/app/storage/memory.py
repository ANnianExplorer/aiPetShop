"""内存实现：零依赖，单测与本地开发用；语义必须与 MySQL 版一致。"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from typing import Any

from ..core.errors import Forbidden, NotFound
from ..core.ids import new_id
from ..domain.models import (
    DayUsage,
    MemoryEpisode,
    MemoryFact,
    Message,
    ModelUsage,
    ProfileSnapshot,
    Role,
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
from .base import (
    canonical_fact_key,
    canonical_primary_id,
    canonical_session_id,
    require_fact_key,
    session_title_matches,
    sort_memory_facts,
)

_TIME_FMT = "%Y-%m-%d %H:%M:%S.%f"


class InMemoryRepository:
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._messages: dict[str, list[Message]] = {}
        self._runs: dict[str, dict[str, Any]] = {}
        self._steps: dict[str, list[Step]] = {}
        self._tool_calls: list[dict[str, Any]] = []
        self._audit_ids: set[str] = set()
        self._facts: dict[tuple[str, str, str], MemoryFact] = {}
        # 情景记忆：id -> episode；幂等索引模拟 (user_id, source_message_id, kind) 唯一键
        self._episodes: dict[str, MemoryEpisode] = {}
        # 幂等键索引：(user_id, key) -> run_id，模拟库上的唯一键
        self._idem: dict[tuple[str, str], str] = {}
        # 文档问答：文档表 + 按 (user, sha) 去重索引 + 切片表
        self._documents: dict[str, Document] = {}
        self._doc_sha: dict[tuple[str, str], str] = {}
        self._chunks: dict[str, list[Chunk]] = {}
        # 画像快照：(user, pet) -> 版本列表（升序），模拟追加式版本表
        self._profiles: dict[tuple[str, str], list[ProfileSnapshot]] = {}

    # ------------------------------------------------------------ 会话
    async def get_or_create_session(
        self,
        session_id: str | None,
        user_id: str,
        pet_id: str | None,
        channel: str,
        title: str,
    ) -> Session:
        session, _created = await self.acquire_session(
            session_id, user_id, pet_id, channel, title
        )
        return session

    async def acquire_session(
        self,
        session_id: str | None,
        user_id: str,
        pet_id: str | None,
        channel: str,
        title: str,
    ) -> tuple[Session, bool]:
        # S1.74：非规范 session_id 与 MySQL 同语义——一律按「未指定」新建数字会话。
        canonical = canonical_session_id(session_id)
        if canonical is not None:
            existing = self._sessions.get(canonical)
            if existing is not None:
                if existing.user_id != user_id:
                    # 不暴露"该会话存在"这一事实，统一按无权限处理
                    raise Forbidden("会话不属于当前用户")
                return existing, False
        sid = canonical or new_id()
        session = Session(
            id=sid,
            user_id=user_id,
            channel=channel,
            pet_id=pet_id,
            title=title[:64],
            create_time=_now(),
        )
        self._sessions[sid] = session
        self._messages.setdefault(sid, [])
        return session, True

    async def discard_session_if_empty(self, session_id: str, user_id: str) -> bool:
        session = self._sessions.get(session_id)
        if session is None or session.user_id != user_id or session.message_count != 0:
            return False
        if self._messages.get(session_id):
            return False
        self._sessions.pop(session_id, None)
        self._messages.pop(session_id, None)
        return True

    async def get_session(self, session_id: str, user_id: str) -> Session | None:
        session = self._sessions.get(session_id)
        if session is None or session.user_id != user_id:
            return None
        return session

    async def list_sessions(
        self,
        *,
        page: int,
        page_size: int,
        user_id: str | None = None,
        query: str | None = None,
    ) -> tuple[int, list[SessionSummary]]:
        items = list(self._sessions.values())
        if user_id:
            items = [s for s in items if s.user_id == user_id]
        if query and query.strip():
            # 与 MySQL 共用 base.session_title_matches：NFC + casefold 字面子串，
            # `%` / `_` / `!` / `\` 都是普通字符；strip 后为空等价不筛。
            items = [s for s in items if session_title_matches(s.title, query)]

        def last_active(s: Session) -> tuple[str, str]:
            # 时间只到秒：同一秒内建的两个会话靠 id（雪花）再降序，和 MySQL 的
            # `ORDER BY last_message_time DESC, id DESC` 保持同一语义
            msgs = self._messages.get(s.id) or []
            stamp = (msgs[-1].create_time or "") if msgs else (s.create_time or "")
            return stamp, s.id

        items.sort(key=last_active, reverse=True)
        total = len(items)
        start = max(0, (page - 1) * page_size)
        return total, [SessionSummary.of(s) for s in items[start : start + page_size]]

    async def get_session_any(self, session_id: str) -> Session | None:
        return self._sessions.get(session_id)

    async def list_runs(self, session_id: str) -> list[RunDetail]:
        out: list[RunDetail] = []
        for record in self._runs.values():
            run: Run = record["run"]
            if run.session_id != session_id:
                continue
            usage: Usage = record["usage"]
            out.append(
                RunDetail(
                    id=run.id,
                    route=run.route,
                    intent=run.intent,
                    status=record["status"],
                    prompt_tokens=usage.prompt_tokens,
                    completion_tokens=usage.completion_tokens,
                    latency_ms=int(record["latency_ms"]),
                    error=record["error"],
                    error_code=record.get("error_code"),
                    steps=list(self._steps.get(run.id, [])),
                )
            )
        out.sort(key=lambda r: r.id)
        return out

    # ------------------------------------------------------------ 消息
    async def add_message(self, msg: Message) -> Message:
        if not msg.id:
            msg.id = new_id()
        msg.create_time = msg.create_time or _now()
        self._messages.setdefault(msg.session_id, []).append(msg)
        session = self._sessions.get(msg.session_id)
        if session is not None:
            session.message_count += 1
        return msg

    async def history(self, session_id: str, limit: int) -> list[dict[str, Any]]:
        if limit <= 0:
            return []
        msgs = [
            m
            for m in self._messages.get(session_id, [])
            if m.role in (Role.USER, Role.ASSISTANT)
        ][-limit:]
        return [{"role": m.role.value, "content": m.content} for m in msgs]

    async def list_messages(self, session_id: str, limit: int = 50) -> list[Message]:
        if limit <= 0:
            return []
        return list(self._messages.get(session_id, [])[-limit:])

    # ------------------------------------------------------------ 运行
    async def start_run(self, run: Run) -> Run:
        if not run.id:
            run.id = new_id()
        if run.idempotency_key:
            key = (run.user_id, run.idempotency_key)
            existing_id = self._idem.get(key)
            if existing_id is not None:
                # 与 MySQL 唯一键同语义：已存在就返回旧 run，不新建（调用方据此回放）
                existing = self._runs.get(existing_id)
                if existing is not None:
                    return existing["run"]
            self._idem[key] = run.id
        self._runs[run.id] = {
            "run": run,
            "status": RunStatus.RUNNING,
            "error": None,
            "error_code": None,
            "usage": Usage(),
            "latency_ms": 0,
            "created": _now(),
        }
        self._steps.setdefault(run.id, [])
        return run

    async def start_run_with_message(
        self, user_message: Message, run: Run
    ) -> RunStart:
        """单事件循环内无 await 间隙：占幂等键、写消息、计数与建 run 是原子的。"""
        session = self._sessions.get(user_message.session_id)
        if session is None or session.user_id != run.user_id:
            raise NotFound("会话不存在或不属于当前用户")
        if run.idempotency_key:
            existing_id = self._idem.get((run.user_id, run.idempotency_key))
            if existing_id is not None:
                existing = self._runs.get(existing_id)
                if existing is not None:
                    return RunStart(
                        run=existing["run"], user_message=None, created=False
                    )
        if not user_message.id:
            user_message.id = new_id()
        user_message.create_time = user_message.create_time or _now()
        run.user_message_id = user_message.id
        self._messages.setdefault(user_message.session_id, []).append(user_message)
        session.message_count += 1
        if not run.id:
            run.id = new_id()
        if run.idempotency_key:
            self._idem[(run.user_id, run.idempotency_key)] = run.id
        self._runs[run.id] = {
            "run": run,
            "status": RunStatus.RUNNING,
            "error": None,
            "error_code": None,
            "usage": Usage(),
            "latency_ms": 0,
            "created": _now(),
        }
        self._steps.setdefault(run.id, [])
        return RunStart(run=run, user_message=user_message, created=True)

    async def get_run(self, run_id: str) -> Run | None:
        # S1.76：非规范 run id 与 MySQL 一致按「查无此运行」处理（memory 精确匹配本就不会命中，
        # 这里显式守卫，保证直接调用仓储的语义与 MySQL 仓储一致）。
        canonical = canonical_primary_id(run_id)
        if canonical is None:
            return None
        record = self._runs.get(canonical)
        return record["run"] if record else None

    async def find_run_by_idempotency(self, user_id: str, idempotency_key: str) -> Run | None:
        run_id = self._idem.get((user_id, idempotency_key))
        if run_id is None:
            return None
        return await self.get_run(run_id)

    async def add_steps(self, run_id: str, steps: list[Step], start_seq: int = 1) -> None:
        bucket = self._steps.setdefault(run_id, [])
        if bucket:
            start_seq = max(start_seq, bucket[-1].seq + 1)
        for offset, step in enumerate(steps):
            step.seq = start_seq + offset
            bucket.append(step)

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
        record = self._runs.get(run_id)
        if record is None:
            raise NotFound(f"运行不存在：{run_id}")
        current: RunStatus = record["status"]
        if current is not RunStatus.RUNNING:
            raise ValueError(f"运行已处于终态 {current.value}，不能再次结束")
        record.update(
            {
                "status": status,
                "usage": usage,
                "latency_ms": latency_ms,
                "error": error,
                "error_code": error_code,
            }
        )
        # `get_run` 返回的是这个 Run 对象本身，状态 / 错误码不同步的话它会永远停在 running
        # （MySQL 版每次从行里重建，天然一致）。断线跟随靠状态与 error_code 收口，这里必须对齐。
        record["run"].status = status
        record["run"].error = error
        record["run"].error_code = error_code

    async def sweep_stale_runs(
        self, older_than_s: float, *, error: str, error_code: str | None = None
    ) -> list[str]:
        now = datetime.now()
        stale: list[tuple[str, int]] = []
        for run_id, record in self._runs.items():
            if record["status"] is not RunStatus.RUNNING:
                continue
            created = datetime.strptime(str(record["created"]), _TIME_FMT)
            elapsed = (now - created).total_seconds()
            if elapsed >= older_than_s:
                stale.append((run_id, int(max(0.0, elapsed) * 1000)))
        closed: list[str] = []
        for run_id, elapsed_ms in stale:
            try:
                await self.finish_run(
                    run_id,
                    RunStatus.CANCELLED,
                    Usage(),
                    elapsed_ms,
                    error,
                    error_code=error_code,
                )
            except ValueError:
                # 巡检和真正的收尾撞上了：对方已经写了终态，这里认输就好
                continue
            closed.append(run_id)
        return closed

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
    ) -> None:
        # 队列是 at-least-once：同一条审计消息重复投递时按 event_id 去重
        if event_id is not None:
            if event_id in self._audit_ids:
                return
            self._audit_ids.add(event_id)
        self._tool_calls.append(
            {
                "id": event_id or new_id(),
                "run_id": run_id,
                "name": name,
                "ok": ok,
                "code": code,
                "latency_ms": latency_ms,
                "args_digest": args_digest,
            }
        )

    # ------------------------------------------------------------ 测试辅助
    def steps_of(self, run_id: str) -> list[Step]:
        return list(self._steps.get(run_id, []))

    def run_record(self, run_id: str) -> dict[str, Any]:
        return dict(self._runs.get(run_id, {}))

    def tool_calls(self) -> list[dict[str, Any]]:
        return list(self._tool_calls)

    async def ping(self) -> None:
        # 内存实现永远可用；保留此方法是为了让 /readyz 不必区分实现
        return None

    # ------------------------------------------------------------ 长期记忆
    async def get_memory_fact(
        self, user_id: str, pet_id: str | None, key: str
    ) -> MemoryFact | None:
        # S1.76：只认规范事实键；非规范键不可能来自合法写入，按不存在处理。
        canonical = canonical_fact_key(key)
        if canonical is None:
            return None
        return self._facts.get((user_id, pet_id or "", canonical))

    async def upsert_memory_fact(self, fact: MemoryFact) -> MemoryFact:
        # S1.76：写路径只接收规范键；非法键抛 ValueError（与 MySQL 仓储一致），不静默改名。
        key = require_fact_key(fact.key)
        slot = (fact.user_id, fact.pet_id or "", key)
        existing = self._facts.get(slot)
        if existing is not None and not fact.id:
            fact.id = existing.id
            fact.create_time = existing.create_time
        if not fact.id:
            fact.id = new_id()
        fact.create_time = fact.create_time or _now()
        fact.update_time = _now()
        self._facts[slot] = fact
        return fact

    async def delete_memory_fact(self, user_id: str, pet_id: str | None, key: str) -> bool:
        canonical = canonical_fact_key(key)
        if canonical is None:
            return False
        slot = (user_id, pet_id or "", canonical)
        return self._facts.pop(slot, None) is not None

    async def list_memory_facts(
        self, user_id: str, pet_id: str | None, limit: int | None = 10
    ) -> list[MemoryFact]:
        if limit is not None and limit <= 0:
            return []
        items = [
            f
            for (uid, pid, _key), f in self._facts.items()
            if uid == user_id
            and pid == (pet_id or "")
            and canonical_fact_key(f.key) is not None
        ]
        items = sort_memory_facts(items)
        return items if limit is None else items[:limit]

    async def list_all_memory_facts(self, user_id: str) -> list[MemoryFact]:
        """该用户全部范围（通用 + 所有宠物）的事实，一次遍历；排序同单范围。"""
        # 历史非规范键按不存在处理（不可读 / 不可删 / 不列出），与 MySQL 契约一致。
        items = [
            f
            for (uid, _pid, _key), f in self._facts.items()
            if uid == user_id and canonical_fact_key(f.key) is not None
        ]
        return sort_memory_facts(items)

    # ------------------------------------------------------------ 情景记忆
    # 幂等键：同一 (user, source_message, kind, source_index) 只落一行。
    async def add_memory_episode(self, episode: MemoryEpisode) -> MemoryEpisode:
        if episode.source_message_id:
            for existing in self._episodes.values():
                if (
                    existing.user_id == episode.user_id
                    and existing.source_message_id == episode.source_message_id
                    and existing.kind == episode.kind
                    and existing.source_index == episode.source_index
                ):
                    return existing
        if not episode.id:
            episode.id = new_id()
        episode.create_time = episode.create_time or _now()
        self._episodes[episode.id] = episode
        return episode

    async def list_memory_episodes(
        self, user_id: str, pet_id: str | None, limit: int | None = 50
    ) -> list[MemoryEpisode]:
        if limit is not None and limit <= 0:
            return []
        slot = pet_id or ""
        items = [
            episode
            for episode in self._episodes.values()
            if episode.user_id == user_id and (episode.pet_id or "") == slot
        ]
        items.sort(
            key=lambda e: (e.occurred_at or "", e.create_time or "", e.id), reverse=True
        )
        return items if limit is None else items[:limit]

    async def delete_memory_episode(
        self, user_id: str, pet_id: str | None, episode_id: str
    ) -> bool:
        # S1.76：只认规范正 BIGINT；非规范 id 按不存在处理（MySQL 仓储曾 int() 归一误删）。
        canonical = canonical_primary_id(episode_id)
        if canonical is None:
            return False
        episode = self._episodes.get(canonical)
        if (
            episode is None
            or episode.user_id != user_id
            or (episode.pet_id or "") != (pet_id or "")
        ):
            return False
        self._episodes.pop(canonical, None)
        return True

    # ------------------------------------------------------------ 用量
    async def usage_summary(self, user_id: str, since: str | None = None) -> UsageSummary:
        runs = 0
        prompt = 0
        completion = 0
        latencies: list[int] = []
        for record in self._runs.values():
            run: Run = record["run"]
            if record["status"] is not RunStatus.SUCCEEDED:
                continue
            created: str = record.get("created") or ""
            if since and created < since:
                continue
            session = self._sessions.get(run.session_id)
            if session is None or session.user_id != user_id:
                continue
            runs += 1
            prompt += record["usage"].prompt_tokens
            completion += record["usage"].completion_tokens
            latencies.append(int(record["latency_ms"]))
        avg = int(sum(latencies) / len(latencies)) if latencies else 0
        return UsageSummary(
            runs=runs,
            prompt_tokens=prompt,
            completion_tokens=completion,
            avg_latency_ms=avg,
        )

    # ---- 画像快照 ----
    @staticmethod
    def _profile_slot(user_id: str, pet_id: str | None) -> tuple[str, str]:
        return user_id, pet_id or ""

    async def next_profile_version(self, user_id: str, pet_id: str | None) -> int:
        versions = self._profiles.get(self._profile_slot(user_id, pet_id)) or []
        return (versions[-1].version + 1) if versions else 1

    async def save_profile_snapshot(self, snapshot: ProfileSnapshot) -> ProfileSnapshot:
        slot = self._profile_slot(snapshot.user_id, snapshot.pet_id)
        versions = self._profiles.setdefault(slot, [])
        if any(item.version == snapshot.version for item in versions):
            # 与 MySQL 唯一键同语义：并发重算时只有一个写入成功
            raise ValueError(f"画像版本已存在：{snapshot.version}")
        saved = replace(snapshot, create_time=snapshot.create_time or _now())
        versions.append(saved)
        versions.sort(key=lambda item: item.version)
        return saved

    async def latest_profile_snapshot(
        self, user_id: str, pet_id: str | None
    ) -> ProfileSnapshot | None:
        versions = self._profiles.get(self._profile_slot(user_id, pet_id)) or []
        return versions[-1] if versions else None

    async def list_profile_versions(
        self, user_id: str, pet_id: str | None, limit: int = 10
    ) -> list[ProfileSnapshot]:
        if limit <= 0:
            return []
        versions = self._profiles.get(self._profile_slot(user_id, pet_id)) or []
        return list(reversed(versions))[:limit]

    async def prune_profile_versions(self, user_id: str, pet_id: str | None, keep: int) -> int:
        if keep < 1:
            return 0
        slot = self._profile_slot(user_id, pet_id)
        versions = self._profiles.get(slot) or []
        if len(versions) <= keep:
            return 0
        removed = len(versions) - keep
        self._profiles[slot] = versions[-keep:]
        return removed

    async def latest_memory_update(self, user_id: str, pet_id: str | None) -> str | None:
        slot = (user_id, pet_id or "")
        stamps = [
            fact.update_time or fact.create_time
            for key, fact in self._facts.items()
            if (key[0], key[1]) == slot and (fact.update_time or fact.create_time)
        ]
        return max(stamps) if stamps else None

    async def usage_overview(self, since: str | None = None) -> UsageOverview:
        runs = 0
        prompt = 0
        completion = 0
        latencies: list[int] = []
        users: set[str] = set()
        days: dict[str, list[int]] = {}
        models: dict[str, list[int]] = {}
        for record in self._runs.values():
            if record["status"] is not RunStatus.SUCCEEDED:
                continue
            created: str = record.get("created") or ""
            if since and created < since:
                continue
            run: Run = record["run"]
            session = self._sessions.get(run.session_id)
            usage: Usage = record["usage"]
            runs += 1
            prompt += usage.prompt_tokens
            completion += usage.completion_tokens
            latencies.append(int(record["latency_ms"]))
            if session is not None:
                users.add(session.user_id)
            bucket = days.setdefault(created[:10], [0, 0])
            bucket[0] += 1
            bucket[1] += usage.total
            model = run.model or "unknown"
            model_bucket = models.setdefault(model, [0, 0, 0])
            model_bucket[0] += 1
            model_bucket[1] += usage.prompt_tokens
            model_bucket[2] += usage.completion_tokens
        avg = int(sum(latencies) / len(latencies)) if latencies else 0
        by_model = [
            ModelUsage(
                model=model,
                runs=v[0],
                prompt_tokens=v[1],
                completion_tokens=v[2],
            )
            for model, v in models.items()
        ]
        by_model.sort(key=lambda m: (-m.total_tokens, m.model))
        return UsageOverview(
            runs=runs,
            users=len(users),
            prompt_tokens=prompt,
            completion_tokens=completion,
            avg_latency_ms=avg,
            by_day=[DayUsage(day=d, runs=v[0], tokens=v[1]) for d, v in sorted(days.items())],
            by_model=by_model,
        )

    # ------------------------------------------------------------ 文档问答
    async def create_document(self, document: Document) -> Document:
        key = (document.user_id, document.sha256)
        existing_id = self._doc_sha.get(key)
        if existing_id:
            return self._documents[existing_id]
        if document.id in self._documents:
            raise ValueError(f"文档 id 重复：{document.id}")
        document.create_time = document.create_time or datetime.now()
        self._documents[document.id] = document
        self._doc_sha[key] = document.id
        return document

    async def get_document(self, user_id: str, document_id: str) -> Document | None:
        doc = self._documents.get(document_id)
        if doc is None or doc.user_id != user_id:
            return None
        return doc

    async def get_document_by_sha(self, user_id: str, sha256: str) -> Document | None:
        document_id = self._doc_sha.get((user_id, sha256))
        return self._documents.get(document_id) if document_id else None

    async def list_documents(
        self, user_id: str, *, pet_id: str | None = None, limit: int = 50
    ) -> list[Document]:
        items = [d for d in self._documents.values() if d.user_id == user_id]
        if pet_id:
            items = [d for d in items if d.pet_id == pet_id]
        items.sort(key=lambda d: (d.create_time or datetime.min, d.id), reverse=True)
        return items[:limit]

    async def update_document(
        self,
        document_id: str,
        *,
        status: DocumentStatus | None = None,
        error: str | None = None,
        chunk_count: int | None = None,
    ) -> Document:
        doc = self._documents.get(document_id)
        if doc is None:
            raise NotFound(f"文档不存在：{document_id}")
        if status is not None:
            doc.status = status
        if error is not None:
            doc.error = error
        if chunk_count is not None:
            doc.chunk_count = chunk_count
        return doc

    async def delete_document(self, user_id: str, document_id: str) -> bool:
        doc = self._documents.get(document_id)
        if doc is None or doc.user_id != user_id:
            return False
        del self._documents[document_id]
        self._doc_sha.pop((user_id, doc.sha256), None)
        self._chunks.pop(document_id, None)
        return True

    async def add_chunks(self, chunks: list[Chunk]) -> None:
        for chunk in chunks:
            self._chunks.setdefault(chunk.file_id, []).append(chunk)

    async def list_chunks(
        self, user_id: str, *, pet_id: str | None = None, limit: int = 2000
    ) -> list[Chunk]:
        rows: list[Chunk] = []
        for chunks in self._chunks.values():
            for chunk in chunks:
                if chunk.user_id != user_id:
                    continue
                if pet_id and chunk.pet_id != pet_id:
                    continue
                rows.append(chunk)
        rows.sort(key=lambda c: (c.file_id, c.chunk_index))
        return rows[:limit]

    async def aclose(self) -> None:
        return None

def _now() -> str:
    # 微秒精度：内存实现没有数据库的 NOW()，同一秒内多次写入必须可区分，
    # 否则「画像是否过期」「同秒会话排序」这类比较会失真。
    return datetime.now().strftime(_TIME_FMT)
