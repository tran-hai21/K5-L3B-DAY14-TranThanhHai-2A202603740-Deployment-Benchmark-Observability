"""
Cost guard (tiêu chí 8).

- Cộng dồn chi phí LLM (tính theo token) vào Redis.
- Tổng chi phí vượt DAILY_BUDGET_USD hoặc MONTHLY_BUDGET_USD -> HTTP 402.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException

from .config import settings
from .redis_client import get_redis

# Giá USD / 1K tokens (tham khảo gpt-4o-mini)
PRICE_INPUT_PER_1K = 0.00015
PRICE_OUTPUT_PER_1K = 0.0006


def _keys(now: datetime | None = None) -> tuple[str, str]:
    now = now or datetime.now(timezone.utc)
    return (
        f"cost:daily:{now.strftime('%Y-%m-%d')}",
        f"cost:monthly:{now.strftime('%Y-%m')}",
    )


def _read_cost(client, key: str) -> float:
    try:
        return float(client.get(key) or 0)
    except (TypeError, ValueError):
        return 0.0


def check_budget() -> None:
    """Gọi TRƯỚC khi gọi LLM. Hết budget -> raise HTTPException(402)."""
    client = get_redis()
    if client is None:
        raise HTTPException(status_code=503, detail="Cost guard unavailable")

    daily_key, monthly_key = _keys()
    try:
        daily = _read_cost(client, daily_key)
        monthly = _read_cost(client, monthly_key)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Cost guard unavailable") from exc

    if daily >= settings.daily_budget_usd or monthly >= settings.monthly_budget_usd:
        raise HTTPException(
            status_code=402,
            detail={
                "error": "Budget exceeded",
                "daily_usd": round(daily, 8),
                "monthly_usd": round(monthly, 8),
            },
        )


def record_cost(input_tokens: int, output_tokens: int) -> float:
    """Gọi SAU khi gọi LLM. Cộng chi phí của request vào tổng, trả về chi phí request."""
    cost = (
        max(0, input_tokens) / 1000 * PRICE_INPUT_PER_1K
        + max(0, output_tokens) / 1000 * PRICE_OUTPUT_PER_1K
    )
    client = get_redis()
    if client is None:
        return cost

    daily_key, monthly_key = _keys()
    try:
        pipe = client.pipeline()
        pipe.incrbyfloat(daily_key, cost)
        pipe.expire(daily_key, 2 * 24 * 3600)
        pipe.incrbyfloat(monthly_key, cost)
        pipe.expire(monthly_key, 32 * 24 * 3600)
        pipe.execute()
    except Exception:
        # Không làm hỏng request chỉ vì ghi nhận chi phí thất bại.
        pass
    return cost
