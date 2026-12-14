"""
Kết nối Redis dùng chung cho rate limiter và cost guard.

  • REDIS_URL có giá trị  -> dùng Redis (state chung giữa worker / instance, còn sau restart).
  • REDIS_URL rỗng        -> chế độ dev: kho tạm trong RAM của process (chỉ để chạy local).
  • App khởi động được khi Redis chưa sẵn sàng: client tạo lười, không ping lúc import.
"""
import redis

from app.config import settings

r = redis.from_url(settings.redis_url, decode_responses=True,
                   socket_connect_timeout=1, socket_timeout=1) if settings.redis_url else None


def redis_enabled() -> bool:
    return r is not None


def redis_healthy() -> bool:
    """Cho GET /ready. Không cấu hình Redis (dev) -> True; có cấu hình mà không ping được -> False."""
    if r is None:
        return True
    try:
        return bool(r.ping())
    except redis.RedisError:
        return False
