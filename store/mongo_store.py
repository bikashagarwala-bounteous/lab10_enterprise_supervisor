from __future__ import annotations
import datetime
import os

import structlog
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import ASCENDING, DESCENDING

log = structlog.get_logger()


class MongoStore:
    def __init__(self):
        uri = os.environ["MONGO_URI"]
        db_name = os.environ.get("MONGO_DB", "enterprise_agents")
        self.client = AsyncIOMotorClient(uri, serverSelectionTimeoutMS=5000)
        self.db = self.client[db_name]
        self.sessions = self.db["sessions"]
        self.messages = self.db["messages"]
        self.reports = self.db["reports"]

    async def ensure_indexes(self):
        await self.sessions.create_index("session_id", unique=True)
        await self.messages.create_index(
            [("session_id", ASCENDING), ("timestamp", ASCENDING)]
        )
        await self.reports.create_index(
            [("session_id", ASCENDING), ("created_at", DESCENDING)]
        )
        log.info("mongo.indexes_ready")

    async def create_session(self, session_id: str, user_id: str, query: str) -> None:
        now = datetime.datetime.utcnow()
        await self.sessions.update_one(
            {"session_id": session_id},
            {
                "$setOnInsert": {
                    "session_id": session_id,
                    "user_id": user_id,
                    "query": query,
                    "status": "running",
                    "created_at": now,
                    "updated_at": now,
                }
            },
            upsert=True,
        )

    async def complete_session(self, session_id: str, status: str = "completed") -> None:
        await self.sessions.update_one(
            {"session_id": session_id},
            {"$set": {"status": status, "updated_at": datetime.datetime.utcnow()}},
        )

    async def append_message(self, session_id: str, message: dict) -> None:
        await self.messages.insert_one(
            {
                "session_id": session_id,
                "timestamp": datetime.datetime.utcnow(),
                **message,
            }
        )

    async def get_history(self, session_id: str, limit: int = 20) -> list[dict]:
        cursor = (
            self.messages.find({"session_id": session_id}, {"_id": 0})
            .sort("timestamp", ASCENDING)
            .limit(limit)
        )
        return [doc async for doc in cursor]

    async def save_report(self, session_id: str, report: str, score: int) -> None:
        await self.reports.insert_one(
            {
                "session_id": session_id,
                "final_report": report,
                "score": score,
                "created_at": datetime.datetime.utcnow(),
            }
        )

    async def get_report(self, session_id: str) -> dict | None:
        return await self.reports.find_one(
            {"session_id": session_id},
            {"_id": 0},
            sort=[("created_at", DESCENDING)],
        )
