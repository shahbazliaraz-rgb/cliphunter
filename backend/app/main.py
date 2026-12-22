"""ClipHunter API (FastAPI)."""
from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager

import redis.asyncio as aioredis
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles

from .api import clips, exports, misc, projects, uploads
from .config import get_settings
from .db import init_db
from .events import CHANNEL

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("cliphunter.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    s = get_settings()
    log.info("ClipHunter API ready · Claude %s · data %s", "on" if s.claude_enabled else "off (heuristic mode)", s.data_dir)
    if s.demo_on_start:
        from sqlalchemy import func, select

        from .db import session_scope
        from .models import Project

        with session_scope() as db:
            empty = (db.scalar(select(func.count(Project.id))) or 0) == 0
        if empty:
            from .api.projects import DemoImport, create_demo
            from .db import _sessionmaker

            with _sessionmaker()() as db:
                create_demo(DemoImport(), db)
            log.info("demo project seeded")
    yield


app = FastAPI(title="ClipHunter API", version="1.0.0", lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=2048)
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in get_settings().cors_origins.split(",") if o.strip()],
                   allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?", allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])

for r in (projects.router, uploads.router, clips.router, exports.router, misc.router):
    app.include_router(r)

app.mount("/media", StaticFiles(directory=str(get_settings().data_dir), check_dir=False), name="media")


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.websocket("/ws")
async def ws(websocket: WebSocket) -> None:
    """Forwards every Redis pub/sub event (job progress, project status, exports) to the browser."""
    await websocket.accept()
    r = aioredis.from_url(get_settings().redis_url)
    pubsub = r.pubsub()
    await pubsub.subscribe(CHANNEL)

    async def pump() -> None:
        async for msg in pubsub.listen():
            if msg.get("type") == "message":
                await websocket.send_text(msg["data"].decode() if isinstance(msg["data"], bytes) else msg["data"])

    task = asyncio.create_task(pump())
    try:
        while True:
            await websocket.receive_text()  # pings from the client; disconnect ends the loop
    except WebSocketDisconnect:
        pass
    finally:
        task.cancel()
        await pubsub.unsubscribe(CHANNEL)
        await pubsub.aclose()
        await r.aclose()
