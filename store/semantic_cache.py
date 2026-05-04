from __future__ import annotations
import hashlib
import json
import math
import os
from typing import Any

import structlog
from google import genai
from google.genai import types

from store.redis_cache import RedisCache

log = structlog.get_logger()

SIMILARITY_THRESHOLD = float(os.environ.get("SEMANTIC_CACHE_THRESHOLD", "0.92"))
EMBEDDING_MODEL = os.environ.get("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(x * x for x in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


class SemanticCache(RedisCache):
    """
    Extends RedisCache with semantic similarity-based lookup using Gemini embeddings.

    Instead of matching queries by exact text, it embeds each query and finds the
    most semantically similar cached entry. If similarity >= SEMANTIC_CACHE_THRESHOLD,
    the cached result is returned without calling the LLM.

    Redis layout for a given prefix:
      sem_emb:{prefix}        — Hash: entry_hash -> JSON{embedding, cache_key, query}
      sem:{prefix}:{hash}     — String: JSON-serialised cached value (with TTL)
    """

    def __init__(self):
        super().__init__()
        self._genai_client = genai.Client()

    async def _embed(self, text: str) -> list[float]:
        result = await self._genai_client.aio.models.embed_content(
            model=EMBEDDING_MODEL,
            contents=[text],
            config=types.EmbedContentConfig(task_type="SEMANTIC_SIMILARITY"),
        )
        return result.embeddings[0].values

    async def semantic_get(
        self,
        prefix: str,
        query: str,
        threshold: float = SIMILARITY_THRESHOLD,
    ) -> Any | None:
        try:
            r = await self.get_client()
            index_key = f"sem_emb:{prefix}"

            all_entries = await r.hgetall(index_key)
            if not all_entries:
                return None

            query_emb = await self._embed(query)

            best_sim = -1.0
            best_cache_key: str | None = None
            stale_hashes: list[str] = []

            for entry_hash, entry_json in all_entries.items():
                entry = json.loads(entry_json)
                cache_key = entry["cache_key"]

                # Skip and schedule cleanup for entries whose value TTL has expired
                val = await r.get(cache_key)
                if val is None:
                    stale_hashes.append(entry_hash)
                    continue

                sim = _cosine_similarity(query_emb, entry["embedding"])
                if sim > best_sim:
                    best_sim = sim
                    best_cache_key = cache_key

            # Lazy cleanup of stale index entries
            if stale_hashes:
                await r.hdel(index_key, *stale_hashes)

            if best_sim >= threshold and best_cache_key:
                log.info(
                    "semantic_cache.hit",
                    prefix=prefix,
                    similarity=round(best_sim, 4),
                    cache_key=best_cache_key,
                )
                await r.hincrby("cache:stats", "hits", 1)
                val = await r.get(best_cache_key)
                return json.loads(val) if val else None

            log.info(
                "semantic_cache.miss",
                prefix=prefix,
                best_similarity=round(best_sim, 4),
                threshold=threshold,
            )
            return None

        except Exception as e:
            log.warning("semantic_cache.get_failed", prefix=prefix, error=str(e))
            return None

    async def semantic_set(
        self,
        prefix: str,
        query: str,
        value: Any,
        ttl: int | None = None,
    ) -> None:
        try:
            query_emb = await self._embed(query)
            entry_hash = hashlib.sha256(query.encode()).hexdigest()[:16]
            cache_key = f"sem:{prefix}:{entry_hash}"

            await self.set(cache_key, value, ttl=ttl)

            r = await self.get_client()
            index_key = f"sem_emb:{prefix}"
            entry_json = json.dumps({
                "embedding": query_emb,
                "cache_key": cache_key,
                "query": query[:200],
            })
            await r.hset(index_key, entry_hash, entry_json)

            log.info("semantic_cache.stored", prefix=prefix, cache_key=cache_key)

        except Exception as e:
            log.warning("semantic_cache.set_failed", prefix=prefix, error=str(e))
