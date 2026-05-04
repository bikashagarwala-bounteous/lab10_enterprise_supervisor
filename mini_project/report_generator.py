"""
Enterprise Report Generator
Run with: python -m mini_project.report_generator
Requires all services running via docker compose.
"""
from __future__ import annotations
import asyncio
import os
import sys
import time
import uuid
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from supervisor.pipeline import Pipeline
from supervisor.state import PipelineState


@dataclass
class ReportConfig:
    query: str
    user_id: str = "cli-user"
    session_id: str | None = None
    use_cache: bool = True


class EnterpriseReportGenerator:
    def __init__(self):
        self.pipeline = Pipeline()

    async def generate(self, config: ReportConfig) -> PipelineState:
        session_id = config.session_id or str(uuid.uuid4())
        print(f"\nSession ID : {session_id}")
        print(f"Query      : {config.query[:80]}...")
        print("-" * 60)

        state = await self.pipeline.run(
            query=config.query,
            session_id=session_id,
            user_id=config.user_id,
            use_cache=config.use_cache,
        )
        return state


def print_result(state: PipelineState):
    print(f"\n{'=' * 60}")
    print(f"Score      : {state.reviewer_score}/10")
    print(f"Cache hit  : {state.cache_hit}")
    print(f"Agent path : {' -> '.join(state.agent_path) or 'cached'}")
    if state.errors:
        print(f"Errors     : {state.errors}")
    print(f"\n{state.final_report}")
    print("=" * 60)


async def main():
    generator = EnterpriseReportGenerator()

    query = (
        "Analyze our Q3 2024 performance: revenue grew 18% YoY, "
        "top product category is SaaS licenses at 45% of revenue, "
        "churn rate is 3.2%, NPS score is 68. "
        "Write an executive report with actionable recommendations."
    )

    config = ReportConfig(query=query, use_cache=True)
    state = await generator.generate(config)
    print_result(state)


if __name__ == "__main__":
    asyncio.run(main())
