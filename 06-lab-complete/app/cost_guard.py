"""
Cost guard (tiêu chí 8): cộng dồn chi phí LLM (theo token) vào Redis theo ngày và tháng (UTC);
vượt DAILY_BUDGET_USD hoặc MONTHLY_BUDGET_USD -> 402. REDIS_URL rỗng (dev) -> cộng trong RAM.
"""
import threading
from datetime import datetime, timezone

import redis
from fastapi import HTTPException

from app import redis_client
from app.config import settings

# Giá USD / 1K tokens (tham khảo gpt-4o-mini)
PRICE_INPUT_PER_1K = 0.00015
PRICE_OUTPUT_PER_1K = 0.0006

_local: dict[str, float] = {}
_lock = threading.Lock()


def _keys() -> tuple[str, str]:
    now = datetime.now(timezone.utc)
    return f"cost:day:{now:%Y-%m-%d}", f"cost:month:{now:%Y-%m}"


def _spent() -> tuple[float, float]:
    day, month = _keys()
    r = redis_client.r
    if r is None:
        with _lock:
            return _local.get(day, 0.0), _local.get(month, 0.0)
    d, m = r.mget(day, month)
    return float(d or 0), float(m or 0)


def check_budget() -> None:
    """Gọi TRƯỚC khi gọi LLM. Hết budget -> HTTPException 402."""
    try:
        day, month = _spent()
    except redis.RedisError:
        raise HTTPException(status_code=503, detail="Cost guard unavailable")
    if day >= settings.daily_budget_usd or month >= settings.monthly_budget_usd:
        raise HTTPException(status_code=402, detail="Budget exceeded")


def record_cost(input_tokens: int, output_tokens: int) -> float:
    """Gọi SAU khi gọi LLM. Cộng chi phí của request vào tổng, trả về chi phí request."""
    cost = input_tokens / 1000 * PRICE_INPUT_PER_1K + output_tokens / 1000 * PRICE_OUTPUT_PER_1K
    day, month = _keys()
    r = redis_client.r
    if r is None:
        with _lock:
            _local[day] = _local.get(day, 0.0) + cost
            _local[month] = _local.get(month, 0.0) + cost
        return cost
    try:
        pipe = r.pipeline()
        pipe.incrbyfloat(day, cost)
        pipe.expire(day, 2 * 86400)
        pipe.incrbyfloat(month, cost)
        pipe.expire(month, 32 * 86400)
        pipe.execute()
    except redis.RedisError:
        pass  # câu trả lời đã có; chỉ mất một lần ghi chi phí, log ở tầng gọi
    return cost
