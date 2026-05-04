from __future__ import annotations
from dataclasses import dataclass, field


@dataclass
class PipelineState:
    query: str
    session_id: str
    user_id: str = "anonymous"
    iteration: int = 0
    analyst_result: str = ""
    writer_draft: str = ""
    reviewer_score: int = 0
    reviewer_feedback: str = ""
    final_report: str = ""
    errors: list[str] = field(default_factory=list)
    agent_path: list[str] = field(default_factory=list)
    cache_hit: bool = False

    def to_dict(self) -> dict:
        return {
            "query": self.query,
            "session_id": self.session_id,
            "user_id": self.user_id,
            "iteration": self.iteration,
            "analyst_result": self.analyst_result,
            "writer_draft": self.writer_draft,
            "reviewer_score": self.reviewer_score,
            "reviewer_feedback": self.reviewer_feedback,
            "final_report": self.final_report,
            "errors": self.errors,
            "agent_path": self.agent_path,
            "cache_hit": self.cache_hit,
        }
