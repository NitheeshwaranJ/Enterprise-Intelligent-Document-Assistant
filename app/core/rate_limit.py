"""In-memory rate limiter for EIDA API endpoints.

Thread-safe sliding-window implementation supporting per-client limits based on IP
or authenticated user ID.
"""

from collections import defaultdict, deque
import time
from threading import Lock
from typing import Callable
from fastapi import HTTPException, Request, status


class SlidingWindowRateLimiter:
    """Thread-safe sliding window rate limiter."""

    def __init__(self, requests_limit: int, window_seconds: int) -> None:
        self.requests_limit = requests_limit
        self.window_seconds = window_seconds
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def is_allowed(self, key: str) -> tuple[bool, int]:
        """Check whether an event is allowed for `key`.

        Returns:
            (allowed: bool, retry_after_seconds: int)
        """
        now = time.monotonic()
        cutoff = now - self.window_seconds

        with self._lock:
            queue = self._events[key]

            # Evict timestamps outside the window
            while queue and queue[0] < cutoff:
                queue.popleft()

            if len(queue) < self.requests_limit:
                queue.append(now)
                return True, 0

            # Rate limit exceeded: retry after oldest item rolls out
            oldest = queue[0]
            retry_after = max(1, int(oldest + self.window_seconds - now))
            return False, retry_after

    def reset(self) -> None:
        """Clear all stored rate limit history."""
        with self._lock:
            self._events.clear()


from app.core.config import settings


def rate_limit(
    requests_limit: int = 30,
    window_seconds: int = 60,
    key_func: Callable[[Request], str] | None = None,
    enforce_in_testing: bool = False,
):
    """FastAPI dependency factory enforcing rate limits."""
    limiter = SlidingWindowRateLimiter(
        requests_limit=requests_limit,
        window_seconds=window_seconds,
    )

    def dependency(request: Request) -> None:
        import os
        if (
            "PYTEST_CURRENT_TEST" in os.environ
            or settings.app_env == "testing"
        ) and not enforce_in_testing:
            return

        # Default key: client host IP; fallback to 'unknown'
        if key_func is not None:
            key = key_func(request)
        else:
            client = request.client
            key = client.host if client else "unknown_client"

        allowed, retry_after = limiter.is_allowed(key)
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please try again later.",
                headers={"Retry-After": str(retry_after)},
            )

    return dependency
