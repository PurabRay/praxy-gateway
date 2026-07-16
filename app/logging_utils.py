"""One-line JSON logs so they are easy to grep / ship to a log aggregator."""
import json
import logging
import sys
import time

logging.basicConfig(stream=sys.stdout, level=logging.INFO, format="%(message)s")
logger = logging.getLogger("gateway")


def log_event(event: str, **fields):
    """Print one JSON object per log line, e.g.:
    {"ts": ..., "event": "chat_request", "latency_ms": 812, "throttled": false, ...}
    """
    record = {"ts": round(time.time(), 3), "event": event, **fields}
    logger.info(json.dumps(record))
