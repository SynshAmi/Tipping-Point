"""Clock-agnostic retry policies."""

from typing import Protocol

import numpy as np


class Policy(Protocol):
    """Clock-agnostic retry policy interface."""

    def next_delay(
        self, attempt: int, now: float, retry_after: float | None
    ) -> float | None:
        """Return delay in seconds before next retry, or None to give up."""

    def on_result(self, success: bool, now: float) -> None:
        """Notify policy of a call outcome."""


class NoRetry:
    """Never retries failed calls."""

    def next_delay(
        self, attempt: int, now: float, retry_after: float | None
    ) -> float | None:
        return None

    def on_result(self, success: bool, now: float) -> None:
        pass


class Naive:
    """Retries immediately without limit (bounded by task deadline)."""

    def next_delay(
        self, attempt: int, now: float, retry_after: float | None
    ) -> float | None:
        return 0.0

    def on_result(self, success: bool, now: float) -> None:
        pass


class SdkDefault:
    """Up to 2 retries; honors Retry-After or exponential backoff."""

    def __init__(self, max_retries: int = 2) -> None:
        self.max_retries = max_retries

    def next_delay(
        self, attempt: int, now: float, retry_after: float | None
    ) -> float | None:
        if attempt > self.max_retries:
            return None
        if retry_after is not None:
            return retry_after
        return min(0.5 * (2 ** (attempt - 1)), 8.0)

    def on_result(self, success: bool, now: float) -> None:
        pass


class BackoffJitter:
    """Up to 5 retries with full jitter exponential backoff and Retry-After floor."""

    def __init__(self, rng: np.random.Generator, max_retries: int = 5) -> None:
        self._rng = rng
        self.max_retries = max_retries

    def next_delay(
        self, attempt: int, now: float, retry_after: float | None
    ) -> float | None:
        if attempt > self.max_retries:
            return None
        cap = min(1.0 * (2 ** (attempt - 1)), 30.0)
        jittered = float(self._rng.uniform(0.0, cap))
        return max(retry_after or 0.0, jittered)

    def on_result(self, success: bool, now: float) -> None:
        pass


def make_policy(name: str, rng: np.random.Generator) -> Policy:
    """Instantiate a retry policy by name."""
    if name == "no_retry":
        return NoRetry()
    if name == "naive":
        return Naive()
    if name == "sdk_default":
        return SdkDefault()
    if name == "backoff_jitter":
        return BackoffJitter(rng=rng)
    raise ValueError(f"Unknown policy: {name!r}")
