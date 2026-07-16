"""Guardrailed LLM Gateway - a small FastAPI service that:
  1. streams LLM replies over SSE,
  2. enforces a per-user daily budget in Redis (fail-open if Redis dies),
  3. falls back gracefully when the LLM hangs or errors,
  4. exposes /health and /ready,
  5. writes one structured JSON log line per request.
"""
import json
import time

from fastapi import FastAPI
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from .config import DAILY_LIMIT
from .llm import stream_reply
from .logging_utils import log_event
from .rate_limit import check_budget, redis_is_healthy

app = FastAPI(title="Praxy Guardrailed LLM Gateway")


class ChatRequest(BaseModel):
    user_id: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=4000)


@app.post("/chat")
async def chat(req: ChatRequest):
    start = time.monotonic()

    # 1) Budget check (atomic INCR in Redis; fails open if Redis is down).
    allowed, budget_mode = await check_budget(req.user_id)
    if not allowed:
        log_event(
            "chat_request",
            user_id=req.user_id,
            throttled=True,
            latency_ms=round((time.monotonic() - start) * 1000, 1),
            est_tokens=0,
        )
        return JSONResponse(
            status_code=429,
            content={
                "error": {
                    "code": "daily_budget_exceeded",
                    "message": f"You have used all {DAILY_LIMIT} requests for today. "
                               "Your budget resets at midnight UTC.",
                }
            },
        )

    # 2) Stream the reply. Token estimate: ~1 token per 4 characters.
    async def event_stream():
        chars_out = 0
        async for chunk in stream_reply(req.message):
            chars_out += len(chunk)
            yield f"data: {json.dumps({'delta': chunk})}\n\n"
        yield "data: [DONE]\n\n"
        log_event(
            "chat_request",
            user_id=req.user_id,
            throttled=False,
            rate_limit_mode=budget_mode,  # "ok" or "fail_open"
            latency_ms=round((time.monotonic() - start) * 1000, 1),
            est_tokens=chars_out // 4,
        )

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.get("/health")
async def health():
    """Liveness: is the process up? No dependencies checked."""
    return {"status": "ok"}


@app.get("/ready")
async def ready():
    """Readiness: can we serve at full capability? Checks Redis."""
    if await redis_is_healthy():
        return {"status": "ready", "redis": "up"}
    # 503 tells the orchestrator "don't route new traffic here yet".
    # Note: the service still WORKS without Redis (fail-open), this endpoint
    # just reports degraded readiness honestly.
    return JSONResponse(status_code=503, content={"status": "degraded", "redis": "down"})
