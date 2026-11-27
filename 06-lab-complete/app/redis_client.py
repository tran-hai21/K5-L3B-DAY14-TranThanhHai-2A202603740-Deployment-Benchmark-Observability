"""
Kết nối Redis dùng chung cho rate limiter và cost guard.

- Client được tạo lazy: app vẫn khởi động được khi Redis chưa sẵn sàng.
- redis_healthy() dùng cho GET /ready: Redis không kết nối được -> False.
"""
from __future__ import annotations

import redis

from .config import settings

_client: redis.Redis | None = None


def get_redis() -> redis.Redis | None:
    """Trả về Redis client dùng chung, hoặc None nếu chưa cấu hình."""
    global _client
    if _client is None:
        if not settings.redis_url:
            return None
        try:
            _client = redis.from_url(
                settings.redis_url,
                decode_responses=True,
                socket_connect_timeout=1,
                socket_timeout=1,
                health_check_interval=30,
            )
        except Exception:
            return None
    return _client


def redis_healthy() -> bool:
    """Ping Redis; mọi lỗi kết nối đều trả False."""
    client = get_redis()
    if client is None:
        return False
    try:
        return bool(client.ping())
    except Exception:
        return False
