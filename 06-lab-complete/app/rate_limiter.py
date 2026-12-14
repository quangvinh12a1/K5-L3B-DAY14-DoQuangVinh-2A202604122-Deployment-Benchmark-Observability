"""
Rate limiting (tiêu chí 7): sliding window 60 giây cho mỗi API key, state trong Redis.

Redis sorted set `rl:<sha256(key)>`: ZREMRANGEBYSCORE (bỏ request cũ hơn 60 s) -> ZCARD -> ZADD -> EXPIRE.
Vượt RATE_LIMIT_PER_MINUTE -> 429 kèm Retry-After. Redis lỗi -> 503 (không cho qua mà không đếm).
REDIS_URL rỗng (dev) -> đếm trong RAM của process.
"""
import hashlib
import threading
import time
import uuid
from collections import deque

import redis
from fastapi import HTTPException

from app import redis_client
from app.config import settings

WINDOW = 60
_local: dict[str, deque] = {}
_lock = threading.Lock()


def _bucket(key: str) -> str:
    return "rl:" + hashlib.sha256(key.encode()).hexdigest()[:32]


def _too_many(retry_after: float):
    raise HTTPException(status_code=429, detail="Rate limit exceeded",
                        headers={"Retry-After": str(max(1, int(retry_after) + 1))})


def check_rate_limit(key: str) -> None:
    limit = settings.rate_limit_per_minute
    now = time.time()
    bucket = _bucket(key)
    r = redis_client.r
    if r is None:
        with _lock:
            win = _local.setdefault(bucket, deque())
            while win and win[0] <= now - WINDOW:
                win.popleft()
            if len(win) >= limit:
                _too_many(WINDOW - (now - win[0]))
            win.append(now)
        return
    try:
        pipe = r.pipeline()
        pipe.zremrangebyscore(bucket, 0, now - WINDOW)
        pipe.zcard(bucket)
        _, count = pipe.execute()
        if count >= limit:
            oldest = r.zrange(bucket, 0, 0, withscores=True)
            _too_many(WINDOW - (now - oldest[0][1]) if oldest else WINDOW)
        pipe = r.pipeline()
        pipe.zadd(bucket, {f"{now}:{uuid.uuid4().hex}": now})
        pipe.expire(bucket, WINDOW + 5)
        pipe.execute()
    except redis.RedisError:
        raise HTTPException(status_code=503, detail="Rate limiter unavailable")
