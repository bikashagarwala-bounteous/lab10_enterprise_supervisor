from __future__ import annotations
import os
import time

import structlog

from supervisor.gemini_client import generate_json
from supervisor.state import PipelineState
from supervisor.fault_tolerance import with_retry
from store.mongo_store import MongoStore
from store.redis_cache import RedisCache

log = structlog.get_logger()

MAX_ITERATIONS = int(os.environ.get("MAX_ITERATIONS", 5))

ROUTING_PROMPT = """
You are a supervisor for a report generation pipeline. Based on the current state,
decide which agent to invoke next.

Current state:
- Query: {query}
- Iteration: {iteration}
- Analyst result available: {has_analyst}
- Writer draft available: {has_draft}
- Reviewer score: {reviewer_score}/10
- Errors so far: {errors}

Routing rules (follow strictly in order):
1. If analyst_result is empty → next_agent: "data_analyst"
2. If analyst_result exists but writer_draft is empty → next_agent: "writer"
3. If writer_draft exists and reviewer_score is 0 → next_agent: "reviewer"
4. If reviewer_score >= 8 → next_agent: "END"
5. If reviewer_score is between 1-7 and iteration < {max_iter} → next_agent: "writer"
6. If iteration >= {max_iter} → next_agent: "END"

Respond with JSON only:
{{"next_agent": "data_analyst|writer|reviewer|END", "reasoning": "one sentence why"}}
"""


class SupervisorAgent:
    def __init__(self, mongo: MongoStore, cache: RedisCache):
        self.mongo = mongo
        self.cache = cache

    async def decide(self, state: PipelineState) -> tuple[str, str]:
        prompt = ROUTING_PROMPT.format(
            query=state.query,
            iteration=state.iteration,
            has_analyst="yes" if state.analyst_result else "no",
            has_draft="yes" if state.writer_draft else "no",
            reviewer_score=state.reviewer_score,
            errors=state.errors or "none",
            max_iter=MAX_ITERATIONS - 1,
        )

        cache_key = self.cache.make_key(
            "supervisor_route",
            state.query,
            state.iteration,
            bool(state.analyst_result),
            bool(state.writer_draft),
            state.reviewer_score,
        )

        cached = await self.cache.get(cache_key)
        if cached:
            log.info("supervisor.cache_hit", iteration=state.iteration)
            return cached["next_agent"], cached["reasoning"]

        result = await with_retry(generate_json, prompt)
        next_agent = result.get("next_agent", "END")
        reasoning = result.get("reasoning", "")

        await self.cache.set(cache_key, result, ttl=120)
        await self.mongo.append_message(
            state.session_id,
            {
                "role": "supervisor",
                "next_agent": next_agent,
                "reasoning": reasoning,
                "iteration": state.iteration,
            },
        )

        log.info(
            "supervisor.decision",
            next_agent=next_agent,
            iteration=state.iteration,
            reasoning=reasoning,
        )
        return next_agent, reasoning
