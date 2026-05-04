from __future__ import annotations
import hashlib
import json
import os
from typing import Any

import structlog
import redis.asyncio as aioredis

log = structlog.get_logger()


class RedisCache:
    def __init__(self):
        self._client: aioredis.Redis | None = None
        self.default_ttl = int(os.environ.get("CACHE_TTL_SECONDS", 300))

    async def get_client(self) -> aioredis.Redis:
        if self._client is None:
            self._client = await aioredis.from_url(
                os.environ["REDIS_URL"],
                encoding="utf-8",
                decode_responses=True,
                max_connections=20,
            )
        return self._client

    @staticmethod
    def make_key(prefix: str, *parts) -> str:
        raw = ":".join(str(p) for p in parts)
        h = hashlib.sha256(raw.encode()).hexdigest()[:16]
        return f"{prefix}:{h}"

    async def get(self, key: str) -> Any | None:
        try:
            r = await self.get_client()
            val = await r.get(key)
            if val is None:
                return None
            await r.hincrby("cache:stats", "hits", 1)
            return json.loads(val)
        except Exception as e:
            log.warning("cache.get_failed", key=key, error=str(e))
            return None

    async def set(self, key: str, value: Any, ttl: int | None = None) -> None:
        try:
            r = await self.get_client()
            await r.setex(key, ttl or self.default_ttl, json.dumps(value, default=str))
        except Exception as e:
            log.warning("cache.set_failed", key=key, error=str(e))

    async def delete(self, key: str) -> None:
        try:
            r = await self.get_client()
            await r.delete(key)
        except Exception as e:
            log.warning("cache.delete_failed", key=key, error=str(e))

    async def get_stats(self) -> dict:
        try:
            r = await self.get_client()
            info = await r.info("stats")
            stats = await r.hgetall("cache:stats")
            return {
                "hits": int(stats.get("hits", 0)),
                "keyspace_hits": info.get("keyspace_hits", 0),
                "keyspace_misses": info.get("keyspace_misses", 0),
                "used_memory_human": (await r.info("memory")).get("used_memory_human", "?"),
            }
        except Exception as e:
            return {"error": str(e)}

    async def check_rate_limit(self, user_id: str, max_rpm: int | None = None) -> bool:
        max_rpm = max_rpm or int(os.environ.get("RATE_LIMIT_RPM", 30))
        try:
            r = await self.get_client()
            key = f"rate_limit:{user_id}"
            count = await r.incr(key)
            if count == 1:
                await r.expire(key, 60)
            return count <= max_rpm
        except Exception:
            return True  # Fail open if Redis is unavailable
