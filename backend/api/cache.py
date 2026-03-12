import json
import asyncio
from functools import wraps
from typing import Callable, Any

import redis.asyncio as aioredis

# Global Redis client (initialized in FastAPI lifespan)
redis_client: aioredis.Redis | None = None

async def init_redis(url: str = "redis://localhost:6379/0") -> aioredis.Redis:
    global redis_client
    if redis_client is None:
        redis_client = aioredis.from_url(url)
    return redis_client

def cache(ttl_seconds: int = 30):
    """Decorator to cache FastAPI endpoint JSON responses in Redis.
    The wrapped function must be async and return a JSON-serializable object.
    """
    def decorator(func: Callable[..., Any]):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            # Build a cache key based on function name and arguments
            request = kwargs.get("req") or (args[0] if args else None)
            if request is None:
                key = f"cache:{func.__name__}"
            else:
                # Use path and query params for uniqueness
                path = request.url.path
                query = str(request.query_params)
                key = f"cache:{func.__name__}:{path}:{query}"
            client = redis_client or await init_redis()
            cached = await client.get(key)
            if cached:
                return json.loads(cached)
            result = await func(*args, **kwargs)
            await client.set(key, json.dumps(result), ex=ttl_seconds)
            return result
        return wrapper
    return decorator
