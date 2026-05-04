from __future__ import annotations
import asyncio
import time
from enum import Enum
from functools import wraps
from typing import Any, Callable

import structlog
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

log = structlog.get_logger()


async def with_retry(fn: Callable, *args, max_attempts: int = 3, **kwargs) -> Any:
    @retry(
        stop=stop_after_attempt(max_attempts),
        wait=wait_exponential(multiplier=1, min=2, max=20),
        retry=retry_if_exception_type(Exception),
    )
    async def _inner():
        return await fn(*args, **kwargs)

    return await _inner()


class CBState(Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreaker:
    def __init__(self, failure_threshold: int = 3, recovery_timeout: int = 60):
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self._state = CBState.CLOSED
        self._failures = 0
        self._last_failure = 0.0

    @property
    def state(self) -> CBState:
        return self._state

    async def call(self, fn: Callable, *args, **kwargs) -> Any:
        if self._state == CBState.OPEN:
            if time.time() - self._last_failure > self.recovery_timeout:
                self._state = CBState.HALF_OPEN
                log.info("circuit_breaker.half_open")
            else:
                raise RuntimeError("Circuit breaker OPEN - service unavailable")

        try:
            result = await fn(*args, **kwargs)
            self._on_success()
            return result
        except Exception:
            self._on_failure()
            raise

    def _on_success(self):
        self._failures = 0
        self._state = CBState.CLOSED

    def _on_failure(self):
        self._failures += 1
        self._last_failure = time.time()
        if self._failures >= self.failure_threshold:
            self._state = CBState.OPEN
            log.error("circuit_breaker.opened", failures=self._failures)


def with_fallback(fallback_value: Any):
    def decorator(fn: Callable):
        @wraps(fn)
        async def wrapper(*args, **kwargs):
            try:
                return await fn(*args, **kwargs)
            except Exception as e:
                log.warning("fallback.triggered", fn=fn.__name__, error=str(e))
                return fallback_value

        return wrapper

    return decorator
