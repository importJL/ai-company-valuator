"""Per-source rate limiting and jittered backoff (PRD FR-1.6, FR-1.4).

* Token bucket per ``source_id`` — capacity ``requests``, refill ``requests / per_seconds``.
* Exponential backoff with full jitter when a source answers ``429`` (rate limited).
* Circuit breaker that opens after repeated ``403`` (SEC fair-access policy).
"""

from __future__ import annotations

import asyncio
import random
import time
from dataclasses import dataclass, field


@dataclass
class Bucket:
    """A single token bucket."""

    capacity: int
    refill_rate: float  # tokens per second
    tokens: float = 0.0
    updated_at: float = field(default_factory=time.monotonic)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    def __post_init__(self) -> None:
        self.tokens = float(self.capacity)
        self.updated_at = time.monotonic()

    def _refill(self) -> None:
        now = time.monotonic()
        elapsed = now - self.updated_at
        if elapsed <= 0:
            return
        self.tokens = min(self.capacity, self.tokens + elapsed * self.refill_rate)
        self.updated_at = now

    def take(self, amount: int = 1) -> float:
        """Consume one token; returns the seconds to wait if the bucket is empty."""

        self._refill()
        if self.tokens >= amount:
            self.tokens -= amount
            return 0.0
        deficit = amount - self.tokens
        return deficit / self.refill_rate if self.refill_rate > 0 else 3600.0

    async def acquire(self, amount: int = 1) -> float:
        waited = 0.0
        async with self._lock:
            wait = self.take(amount)
            while wait > 0:
                await asyncio.sleep(wait)
                waited += wait
                wait = self.take(amount)
        return waited


class CircuitBreaker:
    """Opens after ``threshold`` consecutive failures (e.g. HTTP 403)."""

    def __init__(self, threshold: int = 5, reset_after: float = 300.0) -> None:
        self.threshold = threshold
        self.reset_after = reset_after
        self.failures = 0
        self.opened_at: float | None = None

    @property
    def is_open(self) -> bool:
        if self.opened_at is None:
            return False
        if time.monotonic() - self.opened_at > self.reset_after:
            self._reset_after_state()
            return False
        return True

    def _reset_after_state(self) -> None:
        self.failures = 0
        self.opened_at = None

    def record_success(self) -> None:
        self.failures = 0
        self.opened_at = None

    def record_failure(self) -> None:
        self.failures += 1
        if self.failures >= self.threshold and self.opened_at is None:
            self.opened_at = time.monotonic()

    def remaining_cooldown(self) -> float:
        if self.opened_at is None:
            return 0.0
        return max(0.0, self.reset_after - (time.monotonic() - self.opened_at))


class RateLimitGovernor:
    """Owns one bucket and one breaker per source id (PRD FR-1.6)."""

    def __init__(self) -> None:
        self._buckets: dict[str, Bucket] = {}
        self._breakers: dict[str, CircuitBreaker] = {}

    def bucket_for(self, source_id: str, capacity: int, per_seconds: float) -> Bucket:
        bucket = self._buckets.get(source_id)
        if bucket is None:
            bucket = Bucket(capacity=capacity, refill_rate=capacity / per_seconds)
            self._buckets[source_id] = bucket
        return bucket

    def breaker_for(self, source_id: str) -> CircuitBreaker:
        breaker = self._breakers.get(source_id)
        if breaker is None:
            breaker = CircuitBreaker()
            self._breakers[source_id] = breaker
        return breaker

    async def acquire(self, source_id: str, capacity: int, per_seconds: float) -> float:
        """Block until a token is available. Returns seconds spent waiting."""

        bucket = self.bucket_for(source_id, capacity, per_seconds)
        return await bucket.acquire()

    @staticmethod
    def backoff_delay(attempt: int, base: float = 0.5, cap: float = 30.0) -> float:
        """Exponential backoff with full jitter (PRD FR-1.6)."""

        ceiling = min(cap, base * (2**attempt))
        return random.uniform(0, ceiling)  # noqa: S311 - jitter, not cryptography
