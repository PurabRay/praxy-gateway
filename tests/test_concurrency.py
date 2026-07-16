"""Fires 30 concurrent /chat requests from ONE user and checks that exactly
DAILY_LIMIT (20) succeed and the rest get 429. Proves the Redis counter is
race-free.

Run (with the gateway + Redis up):  python tests/test_concurrency.py
"""
import asyncio
import uuid

import httpx

GATEWAY = "http://localhost:8000"
LIMIT = 20
TOTAL = 30


async def one_request(client: httpx.AsyncClient, user_id: str) -> int:
    resp = await client.post(f"{GATEWAY}/chat", json={"user_id": user_id, "message": "hi"})
    return resp.status_code


async def main():
    user_id = f"stress-{uuid.uuid4().hex[:8]}"  # fresh user, empty budget
    async with httpx.AsyncClient(timeout=30) as client:
        codes = await asyncio.gather(*[one_request(client, user_id) for _ in range(TOTAL)])
    ok = codes.count(200)
    throttled = codes.count(429)
    print(f"200s: {ok}  429s: {throttled}  (expected {LIMIT} / {TOTAL - LIMIT})")
    assert ok == LIMIT and throttled == TOTAL - LIMIT, "counter is NOT concurrency-safe!"
    print("PASS: budget counter is exact under concurrency")


if __name__ == "__main__":
    asyncio.run(main())
