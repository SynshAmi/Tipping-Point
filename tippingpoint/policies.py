"""Clock-agnostic retry and admission control policies."""

from collections import deque
from typing import Protocol

import numpy as np


class Policy(Protocol):
    """Clock-agnostic retry and admission policy interface."""

    def admit(self, now: float) -> bool:
        """Return True if a newly arrived task should be admitted."""

    def next_delay(
        self, attempt: int, now: float, retry_after: float | None
    ) -> float | None:
        """Return delay in seconds before next retry, or None to give up."""

    def on_result(self, success: bool, now: float) -> None:
        """Notify policy of a call outcome."""


class _BasePolicy:
    """Default admit() behavior for policies without admission control."""

    def admit(self, now: float) -> bool:
        return True

    def on_result(self, success: bool, now: float) -> None:
        pass


class NoRetry(_BasePolicy):
    """Never retries failed calls."""

    def next_delay(
        self, attempt: int, now: float, retry_after: float | None
    ) -> float | None:
        return None


class Naive(_BasePolicy):
    """Retries immediately without limit (bounded by task deadline)."""

    def next_delay(
        self, attempt: int, now: float, retry_after: float | None
    ) -> float | None:
        return 0.0


class SdkDefault(_BasePolicy):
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


class BackoffJitter(_BasePolicy):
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


class RetryBudget(SdkDefault):
    """SdkDefault delays, capped so retries in last 10 s <= 10% of requests.

    min_retries is the number of retries always allowed per window, so that low
    traffic can still retry.
    """

    def __init__(
        self,
        max_retries: int = 2,
        window_s: float = 10.0,
        budget_fraction: float = 0.10,
        min_retries: int = 0,
    ) -> None:
        super().__init__(max_retries=max_retries)
        self._window_s = window_s
        self._budget_fraction = budget_fraction
        self._min_retries = min_retries
        self._request_times: deque[float] = deque()
        self._retry_times: deque[float] = deque()

    def _prune(self, now: float) -> None:
        cutoff = now - self._window_s
        while self._request_times and self._request_times[0] < cutoff:
            self._request_times.popleft()
        while self._retry_times and self._retry_times[0] < cutoff:
            self._retry_times.popleft()

    def on_result(self, success: bool, now: float) -> None:
        self._request_times.append(now)
        self._prune(now)

    def next_delay(
        self, attempt: int, now: float, retry_after: float | None
    ) -> float | None:
        delay = super().next_delay(attempt, now, retry_after)
        if delay is None:
            return None
        self._prune(now)
        allowed = max(
            self._min_retries, self._budget_fraction * len(self._request_times)
        )
        if len(self._retry_times) + 1 > allowed:
            return None
        self._retry_times.append(now)
        return delay


class CircuitBreaker(SdkDefault):
    """SdkDefault delays with closed/open/half-open circuit breaker."""

    def __init__(
        self,
        max_retries: int = 2,
        window_s: float = 10.0,
        failure_threshold: float = 0.5,
        min_results: int = 20,
        open_duration_s: float = 10.0,
        half_open_period: int = 10,
    ) -> None:
        super().__init__(max_retries=max_retries)
        self._window_s = window_s
        self._failure_threshold = failure_threshold
        self._min_results = min_results
        self._open_duration_s = open_duration_s
        self._half_open_period = half_open_period

        self.state: str = "closed"
        self._open_until_s: float = 0.0
        self._half_open_counter: int = 0
        self._results: deque[tuple[float, bool]] = deque()

    def _advance_state(self, now: float) -> None:
        if self.state == "open" and now >= self._open_until_s:
            self.state = "half_open"
            self._half_open_counter = 0

    def _prune(self, now: float) -> None:
        cutoff = now - self._window_s
        while self._results and self._results[0][0] < cutoff:
            self._results.popleft()

    def admit(self, now: float) -> bool:
        self._advance_state(now)
        if self.state == "open":
            return False
        if self.state == "half_open":
            self._half_open_counter += 1
            return (self._half_open_counter % self._half_open_period) == 1
        return True

    def next_delay(
        self, attempt: int, now: float, retry_after: float | None
    ) -> float | None:
        self._advance_state(now)
        if self.state == "open":
            return None
        return super().next_delay(attempt, now, retry_after)

    def on_result(self, success: bool, now: float) -> None:
        self._advance_state(now)
        if self.state == "half_open":
            if success:
                self.state = "closed"
                self._results.clear()
            else:
                self.state = "open"
                self._open_until_s = now + self._open_duration_s
            return
        if self.state == "open":
            return

        self._results.append((now, success))
        self._prune(now)
        if len(self._results) >= self._min_results:
            failures = sum(1 for _, ok in self._results if not ok)
            if failures / len(self._results) >= self._failure_threshold:
                self.state = "open"
                self._open_until_s = now + self._open_duration_s


class AdmissionControl(SdkDefault):
    """SdkDefault delays; sheds arrivals with probability = 10 s 429 rate."""

    def __init__(
        self,
        rng: np.random.Generator,
        max_retries: int = 2,
        window_s: float = 10.0,
        cap: float | None = None,
        capacity_tasks_per_s: float | None = None,
    ) -> None:
        super().__init__(max_retries=max_retries)
        self._rng = rng
        self._window_s = window_s
        self._cap = cap
        self._capacity_tasks_per_s = capacity_tasks_per_s
        self._results: deque[tuple[float, bool]] = deque()
        self._admitted: deque[float] = deque()

    def _prune(self, now: float) -> None:
        cutoff = now - self._window_s
        while self._results and self._results[0][0] < cutoff:
            self._results.popleft()

    def admit(self, now: float) -> bool:
        self._prune(now)
        if self._results:
            failures = sum(1 for _, ok in self._results if not ok)
            rate_429 = failures / len(self._results)
            if self._rng.random() < rate_429:
                return False
        if self._cap is not None and self._capacity_tasks_per_s is not None:
            cutoff = now - 1.0
            while self._admitted and self._admitted[0] <= cutoff:
                self._admitted.popleft()
            if len(self._admitted) >= self._cap * self._capacity_tasks_per_s:
                return False
            self._admitted.append(now)
        return True

    def on_result(self, success: bool, now: float) -> None:
        self._results.append((now, success))
        self._prune(now)


def make_policy(
    name: str,
    rng: np.random.Generator,
    max_retries: int = 2,
    admission_cap: float | None = None,
    capacity_tasks_per_s: float | None = None,
) -> Policy:
    """Instantiate a retry policy by name."""
    if name == "no_retry":
        return NoRetry()
    if name == "naive":
        return Naive()
    if name == "sdk_default":
        return SdkDefault(max_retries=max_retries)
    if name == "backoff_jitter":
        return BackoffJitter(rng=rng)
    if name == "retry_budget":
        return RetryBudget(max_retries=max_retries)
    if name == "circuit_breaker":
        return CircuitBreaker(max_retries=max_retries)
    if name == "admission_control":
        return AdmissionControl(
            rng=rng,
            max_retries=max_retries,
            cap=admission_cap,
            capacity_tasks_per_s=capacity_tasks_per_s,
        )
    raise ValueError(f"Unknown policy: {name!r}")
