"""
Rate limiting (tiêu chí 7) — sliding window 60 giây, state trong Redis.

Mỗi API key một sorted set: member = một request, score = thời điểm của request.
Redis dùng chung nên mọi worker/instance cùng đếm và state còn sau khi restart agent.
"""
import time
import uuid

from fastapi import HTTPException

from app.config import settings
from app.redis_client import r

WINDOW_SECONDS = 60


def check_rate_limit(key: str) -> None:
    """Quá RATE_LIMIT_PER_MINUTE request trong 60 giây gần nhất → 429 kèm Retry-After."""
    limit = settings.rate_limit_per_minute
    redis_key = f"rate:{key}"
    now = time.time()
    member = f"{now}:{uuid.uuid4().hex[:8]}"

    # MULTI/EXEC: xóa cũ → thêm request này → đếm → gia hạn TTL, atomic giữa các worker
    pipe = r.pipeline(transaction=True)
    pipe.zremrangebyscore(redis_key, 0, now - WINDOW_SECONDS)
    pipe.zadd(redis_key, {member: now})
    pipe.zcard(redis_key)
    pipe.zrange(redis_key, 0, 0, withscores=True)
    pipe.expire(redis_key, WINDOW_SECONDS + 1)
    _, _, count, oldest, _ = pipe.execute()

    if count > limit:
        r.zrem(redis_key, member)  # request bị từ chối không chiếm chỗ trong window
        retry_after = max(1, int(oldest[0][1] + WINDOW_SECONDS - now) + 1) if oldest else WINDOW_SECONDS
        raise HTTPException(
            status_code=429,
            detail={"error": "Rate limit exceeded", "limit": limit, "window_seconds": WINDOW_SECONDS},
            headers={"Retry-After": str(retry_after)},
        )
