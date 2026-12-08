"""In-process token-bucket rate limiters."""
import time

_MAX_CLIENTS = 10_000


class RateLimiter:
    """Token bucket per key: `rate` requests per second, up to `burst` at once."""

    # ponytail: in-process on purpose. The VM runs one uvicorn worker, so one bucket map is the
    # whole limit, and stock Caddy has no rate limiter (it needs a third-party module).
    # Revisit with a second worker or process.
    def __init__(self, rate: float = 4.0, burst: int = 8) -> None:
        self.rate, self.burst = rate, burst
        self._buckets: dict[str, tuple[float, float]] = {}  # key -> (tokens, last time)

    def allow(self, key: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        if len(self._buckets) > _MAX_CLIENTS:
            # ponytail: drop every bucket that has refilled; an LRU if this ever runs hot
            self._buckets = {
                k: v for k, v in self._buckets.items()
                if v[0] + (now - v[1]) * self.rate < self.burst
            }
        tokens, last = self._buckets.get(key, (self.burst, now))
        tokens = min(self.burst, tokens + (now - last) * self.rate)
        allowed = tokens >= 1
        self._buckets[key] = (tokens - 1 if allowed else tokens, now)
        return allowed
