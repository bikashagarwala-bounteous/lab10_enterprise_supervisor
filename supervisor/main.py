from __future__ import annotations
import os
from contextlib import asynccontextmanager

import structlog
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

load_dotenv()

import logging
import sys

structlog.configure(
    processors=[
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.JSONRenderer(),
    ],
    logger_factory=structlog.stdlib.LoggerFactory(),
)
logging.basicConfig(stream=sys.stdout, level=os.environ.get("LOG_LEVEL", "INFO"))

from supervisor.pipeline import Pipeline
from store.mongo_store import MongoStore
from store.redis_cache import RedisCache

log = structlog.get_logger()

mongo = MongoStore()
cache = RedisCache()
pipeline: Pipeline | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global pipeline
    await mongo.ensure_indexes()
    pipeline = Pipeline()
    log.info("api.started")
    yield
    log.info("api.shutdown")


app = FastAPI(title="Enterprise Supervisor API", version="1.0.0", lifespan=lifespan)


class ReportRequest(BaseModel):
    query: str
    session_id: str | None = None
    user_id: str = "anonymous"
    use_cache: bool = True


@app.post("/report")
async def generate_report(req: ReportRequest):
    allowed = await cache.check_rate_limit(req.user_id)
    if not allowed:
        raise HTTPException(status_code=429, detail="Rate limit exceeded")

    state = await pipeline.run(
        query=req.query,
        session_id=req.session_id,
        user_id=req.user_id,
        use_cache=req.use_cache,
    )
    return state.to_dict()


@app.get("/history/{session_id}")
async def get_history(session_id: str):
    return await mongo.get_history(session_id)


@app.get("/report/{session_id}")
async def get_report(session_id: str):
    report = await mongo.get_report(session_id)
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    return report


@app.get("/health")
async def health():
    checks: dict = {}

    try:
        await mongo.client.admin.command("ping")
        checks["mongodb"] = "ok"
    except Exception as e:
        checks["mongodb"] = f"error: {e}"

    try:
        r = await cache.get_client()
        await r.ping()
        checks["redis"] = "ok"
    except Exception as e:
        checks["redis"] = f"error: {e}"

    checks["cache_stats"] = await cache.get_stats()
    all_ok = all(v == "ok" for k, v in checks.items() if k not in ("cache_stats",))
    return {"status": "ok" if all_ok else "degraded", "checks": checks}


@app.get("/cache/stats")
async def cache_stats():
    return await cache.get_stats()
