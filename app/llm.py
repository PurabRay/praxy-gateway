"""Streams a chat reply from an OpenAI-compatible LLM API (Groq by default).

The one promise this module makes: `stream_reply()` ALWAYS yields some text
and NEVER raises. If the model hangs, errors, or the API key is missing, the
caller gets a clean fallback message instead of an exception.
"""
import json

import httpx

from .config import (
    FALLBACK_MESSAGE,
    LLM_API_KEY,
    LLM_API_URL,
    LLM_CONNECT_TIMEOUT,
    LLM_MODEL,
    LLM_READ_TIMEOUT,
)
from .logging_utils import log_event

SYSTEM_PROMPT = "You are Praxy, a friendly and concise AI career copilot."


async def stream_reply(message: str):
    """Yield the assistant's reply chunk by chunk (plain text strings)."""
    payload = {
        "model": LLM_MODEL,
        "stream": True,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": message},
        ],
    }
    headers = {"Authorization": f"Bearer {LLM_API_KEY}"}
    # read timeout = max silence between chunks -> catches a "hanging" model.
    timeout = httpx.Timeout(LLM_READ_TIMEOUT, connect=LLM_CONNECT_TIMEOUT)

    sent_anything = False
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream("POST", LLM_API_URL, json=payload, headers=headers) as resp:
                resp.raise_for_status()
                # The API sends Server-Sent Events: lines like "data: {...}".
                async for line in resp.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    data = line[len("data: "):]
                    if data.strip() == "[DONE]":
                        break
                    chunk = json.loads(data)["choices"][0]["delta"].get("content")
                    if chunk:
                        sent_anything = True
                        yield chunk
    except Exception as exc:
        # Timeout, network error, bad status, malformed JSON... all end here.
        log_event("llm_error", error=type(exc).__name__, detail=str(exc)[:200])
        if sent_anything:
            # The stream died midway; apologize cleanly instead of cutting off.
            yield "\n\n[" + FALLBACK_MESSAGE + "]"
        else:
            yield FALLBACK_MESSAGE
