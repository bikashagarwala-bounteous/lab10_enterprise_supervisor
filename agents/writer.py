from __future__ import annotations
import time

import structlog

from supervisor.gemini_client import generate
from supervisor.fault_tolerance import with_retry
from supervisor.state import PipelineState
from store.mongo_store import MongoStore
from store.redis_cache import RedisCache

log = structlog.get_logger()

WRITER_PROMPT = """You are a senior business report writer. Write a professional enterprise report.

Original query: {query}

Analyst findings:
{analyst_result}

Reviewer feedback (if any):
{feedback}

Structure the report as:
1. Executive Summary
2. Key Findings
3. Data Insights
4. Recommendations
5. Conclusion

Tone: authoritative, clear, data-driven. No jargon. Be specific with numbers when available.
"""

FALLBACK_REPORT = """# Report

**Note:** Report generation encountered issues. Below is a summary based on available information.

Query: {query}

Analyst findings:
{analyst_result}

*This is a partial report. Please retry for a complete analysis.*
"""


class WriterAgent:
    def __init__(self, mongo: MongoStore, cache: RedisCache):
        self.mongo = mongo
        self.cache = cache

    async def run(self, state: PipelineState) -> PipelineState:
        t0 = time.time()
        try:
            cache_key = None
            if not state.reviewer_feedback:
                cache_key = self.cache.make_key("writer_draft", state.analyst_result[:200])
                cached = await self.cache.get(cache_key)
                if cached:
                    state.writer_draft = cached
                    state.agent_path.append("writer(cached)")
                    return state

            prompt = WRITER_PROMPT.format(
                query=state.query,
                analyst_result=state.analyst_result or "No analyst data available.",
                feedback=state.reviewer_feedback or "None",
            )
            draft = await with_retry(generate, prompt, temperature=0.4)
            state.writer_draft = draft
            state.agent_path.append("writer")

            if cache_key:
                await self.cache.set(cache_key, draft, ttl=300)

            await self.mongo.append_message(
                state.session_id, {"role": "writer", "content": draft[:500]}
            )
            log.info("writer.complete", duration=round(time.time() - t0, 2))
        except Exception as e:
            log.error("writer.failed", error=str(e))
            state.errors.append(f"writer: {e}")
            state.writer_draft = FALLBACK_REPORT.format(
                query=state.query, analyst_result=state.analyst_result
            )
            state.agent_path.append("writer(fallback)")
        return state
