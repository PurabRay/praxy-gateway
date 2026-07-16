# Guardrailed LLM Gateway

A small FastAPI service that sits in front of an LLM and survives the real world: it streams replies, enforces per-user daily budgets in Redis, fails open when Redis dies, and falls back gracefully when the LLM hangs or errors.

**Live URL:** https://praxy-gateway-edk7.onrender.com/health

## API

| Method | Path      | What it does |
|--------|-----------|--------------|
| POST   | `/chat`   | `{"user_id": str, "message": str}` → streams the LLM reply as SSE (`data: {"delta": "..."}` events, ends with `data: [DONE]`) |
| GET    | `/health` | Liveness. Always 200 if the process is up. No dependencies. |
| GET    | `/ready`  | Readiness. 200 if Redis is reachable, 503 (`degraded`) if not. |

Over budget → `429` with `{"error": {"code": "daily_budget_exceeded", "message": "..."}}`.
Suggested Redis timeout: 2
## Run locally

```bash
cp .env.example .env          
docker compose up --build
curl -N -X POST localhost:8000/chat \
  -H 'Content-Type: application/json' \
  -d '{"user_id": "demo", "message": "Give me one resume tip"}'
```

No API key handy? Run the bundled mock LLM instead:

```bash
python -m uvicorn tests.mock_llm:app --port 9000 &
LLM_API_URL=http://localhost:9000/v1/chat/completions LLM_API_KEY=test \
  python -m uvicorn app.main:app --port 8000
```

The mock also simulates failures: send message `"HANG"` (tests the timeout) or `"ERROR"` (tests the 500 fallback).

## Deploy (Railway)

1. Push this repo to GitHub, create a new Railway project from it (it auto-detects the Dockerfile).
2. Add a Redis service in the same project; Railway injects `REDIS_URL` — map it in the gateway's variables.
3. Set `LLM_API_KEY` in the gateway's variables.
4. Point the health check at `/health`. Done.

(Render/Fly work the same way: Dockerfile + a managed Redis + two env vars.)

## Tests

```bash
python tests/test_concurrency.py   # 30 concurrent requests, 1 user → exactly 20×200, 10×429
```

Manual failure drills (what the Loom shows):
- Kill Redis → `/chat` still streams, `/ready` reports 503, log line `rate_limiter_fail_open` appears. Restart Redis → recovers automatically, no service restart.
- Send `"HANG"` against the mock LLM → clean fallback message after the read timeout, never a hang.

## Decisions & Trade-offs

**Redis `INCR` for the budget counter, no locks.** `INCR` is atomic inside Redis, so 30 simultaneous requests from one user produce exactly the right count (proven by `tests/test_concurrency.py`). Simpler and faster than any lock-based scheme. One accepted imperfection: a request that ends in an LLM failure still consumes budget. I chose to count *attempts*, not *successes* — refunding on failure invites a retry-storm loophole during provider outages.

**Fail open, loudly.** Every Redis call is wrapped: on any exception we log `rate_limiter_fail_open` and let the request through. Rate limiting is a cost control; it should never become the outage itself. The 0.5s Redis timeouts mean a dead Redis adds at most half a second, not a hang. Trade-off: during a Redis outage, users are effectively unlimited — acceptable for minutes, and the log line makes it alertable.

**Read timeout, not just total timeout, on the LLM call.** A "hanging" model usually means silence between chunks, so the httpx *read* timeout (max silence, 15s) is the right knob; a total-duration cap would also kill healthy long answers. If the stream dies midway, we append the fallback as a new sentence rather than cutting off silently.

**Keys expire at UTC midnight, not 24h after first use.** "Daily budget" should mean the same thing for every user; rolling 24h windows are confusing to explain in an error message.

**Token estimate = chars/4.** Provider usage fields aren't consistently present on streamed responses across providers. chars/4 is within ~±20% for English and costs nothing. Good enough for observability; billing would need the real tokenizer.

**Deliberately left out:** auth (the assignment scopes it out — `user_id` is trusted), conversation history (stateless single-turn keeps the demo honest), retries on LLM failure (a retry doubles provider load exactly when the provider is struggling; fallback-fast is kinder), request queuing, and per-token budgets.

**With 10x the time:** (1) token-based budgets with real usage accounting, since requests ≠ cost; (2) provider failover (Groq → OpenRouter) behind the same interface, with circuit breakers; (3) metrics (Prometheus) + alerts on `fail_open` rate and p95 latency; (4) load tests under uvicorn multi-worker; (5) per-IP abuse limits since `user_id` is client-supplied.

## Top 3 failure modes I worry about

1. **Client-supplied `user_id` = free budget bypass.** Anyone can rotate `user_id` values and get unlimited requests. In production this must come from an auth token, not the request body. It's the biggest hole, and it's intentional per scope — but I'd fix it first.
2. **Slow Redis is worse than dead Redis.** A dead Redis fails fast; a Redis at 400ms latency silently adds 400ms to every request. The 0.5s socket timeouts cap the damage, but a properly sick Redis could still double latency fleet-wide. A circuit breaker (skip Redis for 30s after N failures) is the fix.
3. **Fallback masks a total provider outage.** Every user politely getting "try again in a moment" looks calm in the logs while revenue is zero. The `llm_error` log line exists precisely so an alert can fire on its rate — without alerting, graceful degradation becomes silent degradation.

## Project layout

```
app/
  main.py           # endpoints: /chat, /health, /ready
  rate_limit.py     # Redis daily budget (atomic INCR, fail-open)
  llm.py            # streaming LLM client (timeout + fallback, never raises)
  config.py         # all env vars in one place
  logging_utils.py  # one JSON log line per event
tests/
  mock_llm.py       # fake OpenAI-compatible API (normal / HANG / ERROR modes)
  test_concurrency.py
Dockerfile, docker-compose.yml, .env.example
```
