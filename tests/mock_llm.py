"""A tiny fake OpenAI-compatible LLM for local testing (no API key needed).

Run:    python -m uvicorn tests.mock_llm:app --port 9000
Then:   LLM_API_URL=http://localhost:9000/v1/chat/completions LLM_API_KEY=test \
        python -m uvicorn app.main:app --port 8000

Modes (set via the user message):
  normal message -> streams a short reply word by word
  "HANG"         -> never responds (tests the read timeout)
  "ERROR"        -> returns HTTP 500 (tests the error fallback)
"""
import asyncio
import json

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

app = FastAPI()


@app.post("/v1/chat/completions")
async def completions(request: Request):
    body = await request.json()
    user_message = body["messages"][-1]["content"]

    if user_message == "ERROR":
        return JSONResponse(status_code=500, content={"error": "mock LLM exploded"})

    async def stream():
        if user_message == "HANG":
            await asyncio.sleep(3600)  # simulate a model that never answers
        words = "Hello! I am a mock LLM streaming this reply one word at a time.".split()
        for word in words:
            chunk = {"choices": [{"delta": {"content": word + " "}}]}
            yield f"data: {json.dumps(chunk)}\n\n"
            await asyncio.sleep(0.05)
        yield "data: [DONE]\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream")
