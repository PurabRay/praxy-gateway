"""Per-user daily request budget, stored in Redis.

Design notes (kept simple on purpose):
- One Redis key per user per UTC day: "budget:{user_id}:{YYYY-MM-DD}".
- We use INCR, which is atomic in Redis, so the count stays correct even
  when the same user fires many requests at once. No locks needed.
- The key expires at the end of the day, so old counters clean themselves up.
- If Redis is unreachable, we FAIL OPEN: log a warning and let the request
  through. A rate limiter outage must never become a full outage.
"""
import datetime

import redis.asyncio as redis

from .config import DAILY_LIMIT, REDIS_TIMEOUT, REDIS_URL
from .logging_utils import log_event

# One shared async client for the whole app. Short timeouts so a dead Redis
# adds at most ~0.5s, not a hang.
redis_client = redis.from_url(
    REDIS_URL,
    socket_connect_timeout=REDIS_TIMEOUT,
    socket_timeout=REDIS_TIMEOUT,
    decode_responses=True,
)


def _seconds_until_utc_midnight() -> int:
    now = datetime.datetime.now(datetime.timezone.utc)
    midnight = (now + datetime.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(int((midnight - now).total_seconds()), 60)


async def check_budget(user_id: str) -> tuple[bool, str]:
    """Count this request against the user's daily budget.

    Returns (allowed, mode):
      allowed = True/False  -> should the request proceed?
      mode    = "ok" | "over_budget" | "fail_open"  (for logging)
    """
    today = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    key = f"budget:{user_id}:{today}"
    try:
        count = await redis_client.incr(key)  # atomic: safe under concurrency
        if count == 1:
            # First request today: make the key expire at UTC midnight.
            await redis_client.expire(key, _seconds_until_utc_midnight())
        if count > DAILY_LIMIT:
            return False, "over_budget"
        return True, "ok"
    except Exception as exc:
        # Redis is down or slow -> fail open, but make it visible in logs.
        log_event("rate_limiter_fail_open", user_id=user_id, error=str(exc))
        return True, "fail_open"


async def redis_is_healthy() -> bool:
    """Used by the /ready endpoint."""
    try:
        await redis_client.ping()
        return True
    except Exception:
        return False
