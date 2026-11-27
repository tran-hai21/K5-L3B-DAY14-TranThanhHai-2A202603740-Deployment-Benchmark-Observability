"""
Rate limiting (tiêu chí 7) — sliding window 60 giây, state trong Redis.

Mỗi API key tối đa RATE_LIMIT_PER_MINUTE request trong 60 giây.
Vượt giới hạn -> HTTP 429 kèm header Retry-After.
"""
from __future__ import annotations

import time
import uuid

from fastapi import HTTPException

from .config import settings
from .redis_client import get_redis

WINDOW_SECONDS = 60


def check_rate_limit(key: str) -> None:
    client = get_redis()
    if client is None:
        raise HTTPException(status_code=503, detail="Rate limiter unavailable")

    now = time.time()
    window_start = now - WINDOW_SECONDS
    redis_key = f"ratelimit:{key}"

    try:
        pipe = client.pipeline()
        pipe.zremrangebyscore(redis_key, 0, window_start)
        pipe.zcard(redis_key)
        _, count = pipe.execute()

        limit = max(1, settings.rate_limit_per_minute)
        if count >= limit:
            oldest = client.zrange(redis_key, 0, 0, withscores=True)
            retry_after = 1
            if oldest:
                retry_after = max(1, int(oldest[0][1] + WINDOW_SECONDS - now) + 1)
            raise HTTPException(
                status_code=429,
                detail={
                    "error": "Rate limit exceeded",
                    "limit": limit,
                    "window_seconds": WINDOW_SECONDS,
                    "retry_after_seconds": retry_after,
                },
                headers={"Retry-After": str(retry_after)},
            )

        member = f"{now}:{uuid.uuid4().hex}"
        pipe = client.pipeline()
        pipe.zadd(redis_key, {member: now})
        pipe.expire(redis_key, WINDOW_SECONDS + 1)
        pipe.execute()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Rate limiter unavailable") from exc
