from contextlib import asynccontextmanager

from dotenv import load_dotenv

load_dotenv()

import json
import logging
import os

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from slack_bolt.adapter.fastapi.async_handler import AsyncSlackRequestHandler

import bus
import db
from integrations.slack_handler import slack_app
from logging_config import configure_logging

logger = logging.getLogger(__name__)

_slack_handler = AsyncSlackRequestHandler(slack_app)


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    db_path = os.environ.get("DATABASE_PATH", "./db.sqlite")
    logger.info("Starting up", extra={"database_path": db_path, "log_level": os.environ.get("LOG_LEVEL", "INFO")})
    await db.init_db(db_path)
    yield
    logger.info("Shutting down")
    await db.close_db()


app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.get("/healthcheck")
async def healthcheck():
    return {"status": "ok"}


@app.post("/slack/events")
async def slack_events(req: Request):
    return await _slack_handler.handle(req)


@app.get("/tickets")
async def get_tickets():
    return await db.get_all_tickets_with_messages()


@app.get("/stream")
async def stream():
    async def event_generator():
        q = bus.subscribe()
        try:
            while True:
                event = await q.get()
                yield f"data: {json.dumps(event)}\n\n"
        finally:
            bus.unsubscribe(q)

    return StreamingResponse(event_generator(), media_type="text/event-stream")
