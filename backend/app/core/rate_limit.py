"""Thread-safe in-memory sliding-window rate limiter (zero external dependencies)."""

from __future__ import annotations

from collections import defaultdict, deque
import math
import threading
import time
from typing import Callable

from fastapi import Request, status

from app.core.errors import AppError

_WINDOW_SECONDS = 60.0


class RateLimitExceededError(AppError):
    """HTTP 429 error carrying a Retry-After duration."""

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__(
            "Too many requests. Please slow down and try again shortly.",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            code="RATE_LIMITED",
        )
        self.retry_after_seconds = max(1, retry_after_seconds)


class SlidingWindowRateLimiter:
    """Bounded per-(scope, client_key) sliding-window counter."""

    def __init__(self, max_buckets: int = 10_000) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._max_buckets = max_buckets

    def check(self, *, scope: str, client_key: str, limit: int, window_seconds: float = _WINDOW_SECONDS) -> tuple[bool, int]:
        """Record a hit and return ``(allowed, retry_after_seconds)``."""
        now = time.monotonic()
        cutoff = now - window_seconds
        key = (scope, client_key)
        with self._lock:
            if key not in self._buckets and len(self._buckets) >= self._max_buckets:
                # Evict expired entries lazily to prevent unbounded memory growth.
                stale_keys = [
                    k for k, q in self._buckets.items() if not q or q[-1] <= cutoff
                ]
                for stale in stale_keys:
                    self._buckets.pop(stale, None)
                if len(self._buckets) >= self._max_buckets:
                    self._buckets.pop(next(iter(self._buckets)), None)

            bucket = self._buckets[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = math.ceil(window_seconds - (now - bucket[0]))
                return False, max(1, retry_after)
            bucket.append(now)
            return True, 0

    def reset(self) -> None:
        """Clear all tracked rate-limit buckets (used by tests)."""
        with self._lock:
            self._buckets.clear()


rate_limiter = SlidingWindowRateLimiter()


def _client_identifier(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def rate_limit_dependency(
    scope: str,
    limit_selector: Callable[[Request], int],
):
    """Build a FastAPI dependency enforcing a per-IP sliding-window limit."""

    def _enforce(request: Request) -> None:
        limit = limit_selector(request)
        if limit <= 0:
            return
        allowed, retry_after = rate_limiter.check(
            scope=scope,
            client_key=_client_identifier(request),
            limit=limit,
        )
        if not allowed:
            raise RateLimitExceededError(retry_after)

    return _enforce
