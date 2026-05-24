from slowapi import Limiter
from slowapi.util import get_remote_address

from app.config import settings


def _key(request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return get_remote_address(request)


# Redis-backed limiter so limits hold across multiple backend workers.
limiter = Limiter(
    key_func=_key,
    storage_uri=settings.redis_url,
    default_limits=[],
    headers_enabled=True,
)
