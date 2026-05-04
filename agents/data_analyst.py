from __future__ import annotations
import os
import time

import httpx
import structlog

from supervisor.gemini_client import generate, generate_json
from supervisor.fault_tolerance import CircuitBreaker, with_retry
from supervisor.state import PipelineState
from store.mongo_store import MongoStore

log = structlog.get_logger()

EXECUTOR_URL = os.environ.get("CODE_EXECUTOR_URL", "http://code-executor:8001")
EXECUTOR_TIMEOUT = int(os.environ.get("CODE_EXECUTOR_TIMEOUT", 30))

executor_breaker = CircuitBreaker(failure_threshold=3, recovery_timeout=60)

CODE_GEN_PROMPT = """You are a data analyst. Write Python code to answer the following query.

Requirements:
- Use pandas, numpy as needed
- Print a clear text summary of findings to stdout
- End with: print("RESULT:", result) where result is a plain text summary
- Handle potential errors gracefully (no actual data file needed - synthesize or estimate)
- Do NOT use matplotlib.show() or save any files

Query: {query}

Return ONLY the Python code, no markdown fences, no explanation.
"""

INTERPRET_PROMPT = """Interpret these data analysis results for a business audience.

Query: {query}
Code output:
{output}

Provide:
- 3-5 key findings as bullet points
- Any notable numbers or statistics
- Actionable insights

Keep it concise and factual. If code had errors, work with what's available.
"""

FALLBACK_PROMPT = """Perform a data analysis of the following query using your knowledge.
No code execution available. Be specific, use realistic estimates, and be clear this is an estimated analysis.

Query: {query}

Provide key findings, statistics, and insights in a structured format.
"""


class DataAnalystAgent:
    def __init__(self, mongo: MongoStore):
        self.mongo = mongo

    async def run(self, state: PipelineState) -> PipelineState:
        t0 = time.time()
        try:
            result = await self._analyze(state.query)
            state.analyst_result = result
            state.agent_path.append("data_analyst")
            await self.mongo.append_message(
                state.session_id, {"role": "data_analyst", "content": result[:500]}
            )
            log.info("analyst.complete", duration=round(time.time() - t0, 2))
        except Exception as e:
            log.error("analyst.failed", error=str(e))
            state.errors.append(f"analyst: {e}")
            state.analyst_result = await self._fallback_analysis(state.query)
            state.agent_path.append("data_analyst(fallback)")
        return state

    async def _analyze(self, query: str) -> str:
        code_prompt = CODE_GEN_PROMPT.format(query=query)
        code = await with_retry(generate, code_prompt)
        code = code.strip()
        if code.startswith("```"):
            code = code.split("\n", 1)[1].rsplit("```", 1)[0].strip()

        exec_result = await executor_breaker.call(self._execute_code, code)

        if not exec_result.get("success"):
            log.warning("analyst.code_failed", error=exec_result.get("error", ""))
            fix_prompt = f"Fix this Python code:\n{code}\nError: {exec_result.get('error', '')}\nReturn only fixed code."
            fixed_code = await generate(fix_prompt)
            fixed_code = fixed_code.strip()
            if fixed_code.startswith("```"):
                fixed_code = fixed_code.split("\n", 1)[1].rsplit("```", 1)[0].strip()
            exec_result = await self._execute_code(fixed_code)

        output = exec_result.get("stdout", "") or exec_result.get("error", "no output")
        interpret_prompt = INTERPRET_PROMPT.format(query=query, output=output[:2000])
        return await with_retry(generate, interpret_prompt)

    async def _execute_code(self, code: str) -> dict:
        async with httpx.AsyncClient(timeout=EXECUTOR_TIMEOUT + 5) as client:
            resp = await client.post(
                f"{EXECUTOR_URL}/execute",
                json={"code": code, "timeout_s": EXECUTOR_TIMEOUT},
            )
            return resp.json()

    async def _fallback_analysis(self, query: str) -> str:
        return await generate(FALLBACK_PROMPT.format(query=query))
