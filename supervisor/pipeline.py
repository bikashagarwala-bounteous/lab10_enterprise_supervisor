from __future__ import annotations
import os
import time
import uuid

import structlog

from supervisor.state import PipelineState
from supervisor.supervisor_agent import SupervisorAgent, MAX_ITERATIONS
from agents.data_analyst import DataAnalystAgent
from agents.writer import WriterAgent
from agents.reviewer import ReviewerAgent
from store.mongo_store import MongoStore
from store.semantic_cache import SemanticCache

log = structlog.get_logger()


class Pipeline:
    def __init__(self):
        self.mongo = MongoStore()
        self.cache = SemanticCache()
        self.supervisor = SupervisorAgent(self.mongo, self.cache)
        self.analyst = DataAnalystAgent(self.mongo)
        self.writer = WriterAgent(self.mongo, self.cache)
        self.reviewer = ReviewerAgent(self.mongo)

    async def run(
        self,
        query: str,
        session_id: str | None = None,
        user_id: str = "anonymous",
        use_cache: bool = True,
    ) -> PipelineState:
        session_id = session_id or str(uuid.uuid4())
        t0 = time.time()

        # Full-result semantic cache check
        if use_cache:
            cached = await self.cache.semantic_get("full_report", query)
            if cached:
                log.info("pipeline.cache_hit", session_id=session_id)
                state = PipelineState(**cached)
                state.session_id = session_id
                state.cache_hit = True
                return state

        await self.mongo.create_session(session_id, user_id, query)
        state = PipelineState(query=query, session_id=session_id, user_id=user_id)

        try:
            while state.iteration < MAX_ITERATIONS:
                next_agent, _ = await self.supervisor.decide(state)

                if next_agent == "END":
                    break

                if next_agent == "data_analyst":
                    state = await self.analyst.run(state)
                elif next_agent == "writer":
                    state = await self.writer.run(state)
                elif next_agent == "reviewer":
                    state = await self.reviewer.run(state)
                else:
                    log.warning("pipeline.unknown_agent", agent=next_agent)
                    break

                state.iteration += 1

            # Ensure final_report is populated
            if not state.final_report and state.writer_draft:
                state.final_report = state.writer_draft

        except Exception as e:
            log.error("pipeline.failed", error=str(e))
            state.errors.append(str(e))
            if state.writer_draft and not state.final_report:
                state.final_report = state.writer_draft

        await self.mongo.save_report(
            session_id, state.final_report, state.reviewer_score
        )
        await self.mongo.complete_session(session_id)

        if use_cache and state.final_report and not state.errors:
            await self.cache.semantic_set("full_report", query, state.to_dict(), ttl=600)

        log.info(
            "pipeline.complete",
            session_id=session_id,
            duration=round(time.time() - t0, 2),
            score=state.reviewer_score,
            path=state.agent_path,
        )
        return state
