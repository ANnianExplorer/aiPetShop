"""提示词灰度配置的存储层：单行配置，内存/文件与 MySQL 两种实现。

- `repo_backend=memory`（默认本地开发）落到 `data/prompt-canary.json`，重启不丢；
- `repo_backend=mysql` 落到 `agent_prompt_canary`（id=1），多实例共享；
- 无行时由 service 回退 `PET_AGENT_PROMPT_CANARY_*` 环境变量。
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import unquote, urlparse

from ..config import Settings

_TABLE = "agent_prompt_canary"


class CanaryStoreError(RuntimeError):
    """配置存储不可用或内容损坏。"""


@dataclass
class CanaryConfig:
    canary_version: str = ""
    percent: int = 0
    updated_by: str | None = None
    update_time: str | None = None


class CanaryStore(Protocol):
    async def get(self) -> CanaryConfig | None: ...

    async def save(self, config: CanaryConfig) -> CanaryConfig: ...

    async def aclose(self) -> None: ...


class InMemoryCanaryStore:
    """内存实现；给了 path 就原子落盘，供单机/默认 memory 模式持久化。"""

    def __init__(self, path: str | Path | None = None) -> None:
        self._path = Path(path) if path else None
        self._lock = asyncio.Lock()
        self._config: CanaryConfig | None = None
        if self._path is not None and self._path.exists():
            self._config = self._load(self._path)

    @staticmethod
    def _load(path: Path) -> CanaryConfig:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return CanaryConfig(
                canary_version=str(data.get("canary_version", "")),
                percent=int(data.get("percent", 0)),
                updated_by=data.get("updated_by"),
                update_time=data.get("update_time"),
            )
        except (OSError, ValueError, TypeError) as exc:
            raise CanaryStoreError(f"提示词灰度配置文件损坏：{path}") from exc

    async def get(self) -> CanaryConfig | None:
        async with self._lock:
            if self._path is None:
                return self._config
            # 文件是跨实例共享的真相：每次 get 都读盘，TTL 缓存由 service 负责。
            # 若这里返回进程内旧值，多副本/多实例永远看不到别人写的新配置。
            if not self._path.exists():
                self._config = None
                return None
            self._config = self._load(self._path)
            return self._config

    async def save(self, config: CanaryConfig) -> CanaryConfig:
        async with self._lock:
            self._config = config
            if self._path is not None:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self._path.with_name(self._path.name + ".tmp")
                tmp.write_text(
                    json.dumps(asdict(config), ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
                with contextlib.suppress(OSError):
                    os.chmod(tmp, 0o600)
                os.replace(tmp, self._path)
            return config

    async def aclose(self) -> None:
        return None


class MySqlCanaryStore:
    def __init__(self, dsn: str) -> None:
        parsed = urlparse(dsn)
        if parsed.scheme not in ("mysql", "mysql+aiomysql", ""):
            raise ValueError(f"不支持的 DSN scheme：{parsed.scheme}")
        self._cfg: dict[str, Any] = {
            "host": parsed.hostname or "127.0.0.1",
            "port": parsed.port or 3306,
            "user": unquote(parsed.username or "root"),
            "password": unquote(parsed.password or ""),
            "db": (parsed.path or "/petlumina").lstrip("/"),
            "charset": "utf8mb4",
            "autocommit": True,
        }
        self._pool: Any = None

    async def _ensure_pool(self) -> Any:
        if self._pool is None:
            import aiomysql

            self._pool = await aiomysql.create_pool(minsize=1, maxsize=3, **self._cfg)
        return self._pool

    async def get(self) -> CanaryConfig | None:
        pool = await self._ensure_pool()
        import aiomysql

        async with pool.acquire() as conn, conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute(
                "SELECT canary_version,percent,updated_by,update_time FROM " + _TABLE + " WHERE id=1"
            )
            row = await cur.fetchone()
        if row is None:
            return None
        return CanaryConfig(
            canary_version=str(row["canary_version"] or ""),
            percent=int(row["percent"] or 0),
            updated_by=str(row["updated_by"]) if row["updated_by"] is not None else None,
            update_time=str(row["update_time"]) if row["update_time"] is not None else None,
        )

    async def save(self, config: CanaryConfig) -> CanaryConfig:
        pool = await self._ensure_pool()
        async with pool.acquire() as conn, conn.cursor() as cur:
            await cur.execute(
                "INSERT INTO "
                + _TABLE
                + " (id,canary_version,percent,updated_by,update_time)"
                " VALUES (1,%s,%s,%s,NOW())"
                " ON DUPLICATE KEY UPDATE canary_version=VALUES(canary_version),"
                " percent=VALUES(percent),updated_by=VALUES(updated_by),update_time=NOW()",
                (config.canary_version, config.percent, config.updated_by),
            )
        return config

    async def aclose(self) -> None:
        if self._pool is not None:
            self._pool.close()
            await self._pool.wait_closed()
            self._pool = None


def create_canary_store(settings: Settings) -> CanaryStore:
    if settings.repo_backend == "mysql":
        if not settings.mysql_dsn:
            raise CanaryStoreError("repo_backend=mysql 但 PET_AGENT_MYSQL_DSN 为空")
        return MySqlCanaryStore(settings.mysql_dsn)
    return InMemoryCanaryStore(settings.prompt_canary_file or None)
