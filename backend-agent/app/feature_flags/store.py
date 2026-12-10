"""功能开关存储层：memory 文件 + MySQL 两种实现（S1.56 D5 第四刀）。

- `repo_backend=memory`（默认本地开发）落到 `data/feature-flags.json`，原子写，重启不丢；
- `repo_backend=mysql` 落到 `agent_feature_flag`，多实例共享；
- 文件模式每次读取都读盘，多实例的可见性交给 service 的 TTL 缓存；
- 存储内容损坏时抛 `FeatureFlagStoreError`，由 service 统一失败关闭。
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import unquote, urlparse

from ..config import Settings
from ..core.errors import InvalidRequest
from .models import (
    FeatureFlag,
    normalize_description,
    normalize_key,
    normalize_selectors,
)

_TABLE = "agent_feature_flag"


class FeatureFlagStoreError(RuntimeError):
    """开关存储不可用或内容损坏。"""


class FeatureFlagStore(Protocol):
    source: str

    async def list(self) -> tuple[dict[str, FeatureFlag], str]: ...

    async def upsert(self, flag: FeatureFlag) -> FeatureFlag: ...

    async def delete(self, key: str) -> bool: ...

    async def aclose(self) -> None: ...


def _row_to_flag(row: dict[str, Any]) -> FeatureFlag:
    try:
        key = normalize_key(str(row.get("key", "")))
        enabled = row.get("enabled", False)
        if not isinstance(enabled, bool):
            raise ValueError("enabled 必须是布尔值")
        percent = int(row.get("percent", 0))
        if not 0 <= percent <= 100:
            raise ValueError("percent 必须在 0–100")
        return FeatureFlag(
            key=key,
            enabled=enabled,
            percent=percent,
            channels=normalize_selectors("channels", row.get("channels") or ()),
            regions=normalize_selectors("regions", row.get("regions") or ()),
            devices=normalize_selectors("devices", row.get("devices") or ()),
            description=normalize_description(str(row.get("description", ""))),
            updated_by=(str(row["updated_by"]) if row.get("updated_by") is not None else None),
            update_time=(str(row["update_time"]) if row.get("update_time") is not None else None),
        )
    except (InvalidRequest, TypeError, ValueError) as exc:
        raise FeatureFlagStoreError(f"功能开关配置损坏：{exc}") from exc


def _flag_to_row(flag: FeatureFlag) -> dict[str, Any]:
    return {
        "key": flag.key,
        "enabled": flag.enabled,
        "percent": flag.percent,
        "channels": list(flag.channels),
        "regions": list(flag.regions),
        "devices": list(flag.devices),
        "description": flag.description,
        "updated_by": flag.updated_by,
        "update_time": flag.update_time,
    }


class InMemoryFeatureFlagStore:
    """单机/默认 memory 模式；给了 path 就原子落盘，供重启与多实例读取。"""

    source = "file"

    def __init__(self, path: str | Path | None = None) -> None:
        self._path = Path(path) if path else None
        self._lock = asyncio.Lock()
        # 不在构造时读盘：文件损坏不能让进程起不来，交给 service 失败关闭。
        self._flags: dict[str, FeatureFlag] = {}

    @staticmethod
    def _load(path: Path) -> dict[str, FeatureFlag]:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            rows = data.get("flags") if isinstance(data, dict) else None
            if not isinstance(rows, list):
                raise ValueError("根节点必须是 {flags: [...]}")
            return {flag.key: flag for flag in (_row_to_flag(row) for row in rows)}
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
            raise FeatureFlagStoreError(f"功能开关配置文件损坏：{path}") from exc

    def _read_unlocked(self) -> dict[str, FeatureFlag]:
        if self._path is None:
            return dict(self._flags)
        if not self._path.exists():
            return {}
        return self._load(self._path)

    def _write_unlocked(self, flags: dict[str, FeatureFlag]) -> None:
        if self._path is None:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        rows = [_flag_to_row(flag) for _, flag in sorted(flags.items())]
        tmp = self._path.with_name(self._path.name + ".tmp")
        tmp.write_text(
            json.dumps({"flags": rows}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        with contextlib.suppress(OSError):
            os.chmod(tmp, 0o600)
        os.replace(tmp, self._path)

    async def list(self) -> tuple[dict[str, FeatureFlag], str]:
        async with self._lock:
            self._flags = self._read_unlocked()
            return dict(self._flags), self.source

    async def upsert(self, flag: FeatureFlag) -> FeatureFlag:
        async with self._lock:
            flags = self._read_unlocked()
            flags[flag.key] = flag
            self._write_unlocked(flags)
            self._flags = flags
            return flag

    async def delete(self, key: str) -> bool:
        async with self._lock:
            flags = self._read_unlocked()
            existed = key in flags
            if existed:
                del flags[key]
                self._write_unlocked(flags)
                self._flags = flags
            return existed

    async def aclose(self) -> None:
        return None


class MySqlFeatureFlagStore:
    source = "mysql"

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

    @staticmethod
    def _split(value: Any) -> tuple[str, ...]:
        return tuple(part for part in str(value or "").split(",") if part)

    async def list(self) -> tuple[dict[str, FeatureFlag], str]:
        pool = await self._ensure_pool()
        import aiomysql

        async with pool.acquire() as conn, conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute(
                "SELECT flag_key,enabled,percent,channels,regions,devices,"
                "description,updated_by,update_time FROM " + _TABLE + " ORDER BY flag_key"
            )
            rows = await cur.fetchall()
        flags = {
            str(row["flag_key"]): FeatureFlag(
                key=str(row["flag_key"]),
                enabled=bool(row["enabled"]),
                percent=int(row["percent"] or 0),
                channels=self._split(row["channels"]),
                regions=self._split(row["regions"]),
                devices=self._split(row["devices"]),
                description=str(row["description"] or ""),
                updated_by=(str(row["updated_by"]) if row["updated_by"] is not None else None),
                update_time=(str(row["update_time"]) if row["update_time"] is not None else None),
            )
            for row in rows
        }
        return flags, self.source

    async def upsert(self, flag: FeatureFlag) -> FeatureFlag:
        pool = await self._ensure_pool()
        async with pool.acquire() as conn, conn.cursor() as cur:
            await cur.execute(
                "INSERT INTO " + _TABLE + " (flag_key,enabled,percent,channels,regions,devices,description,"
                "updated_by,update_time) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,NOW())"
                " ON DUPLICATE KEY UPDATE enabled=VALUES(enabled),percent=VALUES(percent),"
                "channels=VALUES(channels),regions=VALUES(regions),devices=VALUES(devices),"
                "description=VALUES(description),updated_by=VALUES(updated_by),"
                "update_time=NOW()",
                (
                    flag.key,
                    int(flag.enabled),
                    flag.percent,
                    ",".join(flag.channels),
                    ",".join(flag.regions),
                    ",".join(flag.devices),
                    flag.description,
                    flag.updated_by,
                ),
            )
        return flag

    async def delete(self, key: str) -> bool:
        pool = await self._ensure_pool()
        async with pool.acquire() as conn, conn.cursor() as cur:
            await cur.execute("DELETE FROM " + _TABLE + " WHERE flag_key=%s", (key,))
            deleted = int(cur.rowcount or 0) > 0
        return deleted

    async def aclose(self) -> None:
        if self._pool is not None:
            self._pool.close()
            await self._pool.wait_closed()
            self._pool = None


def create_feature_flag_store(settings: Settings) -> FeatureFlagStore:
    if settings.repo_backend == "mysql":
        if not settings.mysql_dsn:
            raise FeatureFlagStoreError("repo_backend=mysql 但 PET_AGENT_MYSQL_DSN 为空")
        return MySqlFeatureFlagStore(settings.mysql_dsn)
    return InMemoryFeatureFlagStore(settings.feature_flag_file or None)
