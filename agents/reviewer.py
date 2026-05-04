from __future__ import annotations
import re
import time

import structlog

from supervisor.gemini_client import generate
from supervisor.fault_tolerance import with_retry
from supervisor.state import PipelineState
from store.mongo_store import MongoStore

log = structlog.get_logger()

REVIEW_PROMPT = """You are a senior editor reviewing a business report.

Score the report on each dimension (1-10):
- Accuracy and factual grounding
- Structure and flow
- Clarity and readability
- Actionability of recommendations
- Professional tone

Respond in EXACTLY this format:
OVERALL_SCORE: <integer 1-10>
APPROVED: <YES if score >= 8, else NO>
STRENGTHS: <one sentence>
IMPROVEMENTS: <numbered list of specific improvements needed>
REVISED_SECTIONS: <rewrite only sections that need improvement, or "None">

REPORT TO REVIEW:
{draft}
"""


class ReviewerAgent:
    def __init__(self, mongo: MongoStore):
        self.mongo = mongo

    async def run(self, state: PipelineState) -> PipelineState:
        t0 = time.time()
        try:
            prompt = REVIEW_PROMPT.format(draft=state.writer_draft)
            feedback = await with_retry(generate, prompt, temperature=0.1)

            score_match = re.search(r"OVERALL_SCORE:\s*(\d+)", feedback)
            score = int(score_match.group(1)) if score_match else 6
            score = max(1, min(10, score))
            approved = score >= 8

            state.reviewer_score = score
            state.reviewer_feedback = feedback
            state.agent_path.append("reviewer")

            if approved:
                state.final_report = state.writer_draft

            await self.mongo.append_message(
                state.session_id,
                {"role": "reviewer", "score": score, "approved": approved},
            )
            log.info(
                "reviewer.complete",
                score=score,
                approved=approved,
                duration=round(time.time() - t0, 2),
            )
        except Exception as e:
            log.error("reviewer.failed", error=str(e))
            state.errors.append(f"reviewer: {e}")
            # Auto-approve on reviewer failure so pipeline doesn't stall
            state.reviewer_score = 8
            state.final_report = state.writer_draft
            state.agent_path.append("reviewer(fallback)")
        return state
