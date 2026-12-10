"""Lightweight fail-fast in-memory rate limiting and per-user concurrency guards."""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict, deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Request


def extract_client_ip(request: Request) -> str:
    """Return the client IP as resolved by Uvicorn (with --proxy-headers on Cloud Run)."""
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


class SlidingWindowRateLimiter:
    """Bounded-memory sliding window counter that fails fast (for HTTP 429)."""

    def __init__(
        self,
        max_requests: int,
        window_seconds: float,
        max_keys: int = 10_000,
    ):
        self.max_requests = max(1, max_requests)
        self.window_seconds = max(1.0, float(window_seconds))
        self.max_keys = max(100, max_keys)
        self._buckets: OrderedDict[str, deque[float]] = OrderedDict()

    def check(self, key: str) -> tuple[bool, int]:
        """Record an attempt for ``key``. Returns ``(allowed, retry_after_seconds)``."""
        now = time.monotonic()
        cutoff = now - self.window_seconds

        bucket = self._buckets.get(key)
        if bucket is None:
            while len(self._buckets) >= self.max_keys:
                self._buckets.popitem(last=False)
            bucket = deque()
            self._buckets[key] = bucket
        else:
            self._buckets.move_to_end(key)

        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

        if len(bucket) >= self.max_requests:
            retry_after = max(1, int(bucket[0] + self.window_seconds - now) + 1)
            return False, retry_after

        bucket.append(now)
        return True, 0


class ConcurrentUserGuard:
    """Limits a single user to at most ``max_concurrent`` active long-running operations."""

    def __init__(self, max_concurrent: int = 1):
        self.max_concurrent = max(1, max_concurrent)
        self._active: dict[str, int] = {}
        self._lock = asyncio.Lock()

    async def try_acquire(self, key: str) -> bool:
        async with self._lock:
            current = self._active.get(key, 0)
            if current >= self.max_concurrent:
                return False
            self._active[key] = current + 1
            return True

    async def release(self, key: str) -> None:
        async with self._lock:
            current = self._active.get(key, 0)
            if current <= 1:
                self._active.pop(key, None)
            else:
                self._active[key] = current - 1

    @asynccontextmanager
    async def slot(self, key: str) -> AsyncIterator[bool]:
        acquired = await self.try_acquire(key)
        try:
            yield acquired
        finally:
            if acquired:
                await self.release(key)
