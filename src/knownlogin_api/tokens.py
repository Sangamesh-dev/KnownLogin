"""Random tokens in Redis. Only their hashes are stored, so a leaked copy of Redis is useless."""

import hashlib
import json
import secrets

from fastapi import HTTPException
from redis import Redis


def key(kind: str, token: str) -> str:
    return f"{kind}:{hashlib.sha256(token.encode()).hexdigest()}"


def put(redis: Redis, kind: str, value: dict, seconds: int) -> str:
    token = secrets.token_urlsafe(32)
    redis.set(key(kind, token), json.dumps(value), ex=seconds)
    return token


def get(redis: Redis, kind: str, token: str | None) -> dict | None:
    saved = redis.get(key(kind, token)) if token else None
    return json.loads(saved) if saved else None


def drop(redis: Redis, kind: str, token: str) -> None:
    redis.delete(key(kind, token))


def limit(redis: Redis, kind: str, who: str, most: int, seconds: int = 60) -> None:
    """Refuse with 429 after this many tries in the window."""
    counter = key(f"limit:{kind}", who)
    with redis.pipeline() as pipe:   # one transaction, so a counter always gets its expiry
        tries, left = pipe.set(counter, 0, ex=seconds, nx=True).incr(counter).ttl(counter).execute()[1:]
    if tries > most:
        raise HTTPException(429, "Too many tries. Wait a moment.", {"Retry-After": str(max(left, 1))})
