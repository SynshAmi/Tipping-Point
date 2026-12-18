"""Simulated LLM provider with RPM/TPM token buckets, burst, and key cooldown."""

from collections import deque
from dataclasses import dataclass

import numpy as np
import simpy

from tippingpoint.config import Config


@dataclass(frozen=True)
class ProviderResponse:
    """Outcome of a single provider call."""

    accepted: bool
    latency_s: float
    retry_after_s: float | None


class Provider:
    """Rate-limited LLM provider using RPM and TPM token buckets."""

    def __init__(
        self, config: Config, rng: np.random.Generator | None = None
    ) -> None:
        self.config = config
        self._rng = rng
        self._req_rate = config.rpm_limit / 60.0
        self._tok_rate = config.tpm_limit / 60.0
        self._req_capacity = self._req_rate * config.bucket_capacity_s
        self._tok_capacity = self._tok_rate * config.bucket_capacity_s
        floor_mult = config.debt_floor_s / 60.0
        self._req_floor = config.rpm_limit * floor_mult
        self._tok_floor = config.tpm_limit * floor_mult

        self.req_tokens: float = self._req_capacity
        self.tok_tokens: float = self._tok_capacity
        self._last_refill_s: float = 0.0

        self._window: deque[tuple[float, int]] = deque()
        self._window_reqs: int = 0
        self._window_toks: int = 0

        # (start_s, end_s, capacity fraction); windows never overlap.
        self._bursts: list[tuple[float, float, float]] = []
        if config.burst_enabled:
            self.start_burst(
                config.burst_start_s,
                config.burst_capacity_fraction,
                config.burst_duration_s,
            )

        self._outcomes: deque[tuple[float, bool]] = deque()
        self.cooldown_until_s: float = 0.0
        self.cooldown_triggers: int = 0
        self.cooldown_time_s: float = 0.0

    def start_burst(
        self, start_s: float, fraction: float, duration_s: float
    ) -> None:
        """Reduce capacity to fraction of normal for duration_s from start_s."""
        end_s = start_s + duration_s
        if any(start_s < e and s < end_s for s, e, _ in self._bursts):
            raise ValueError("Burst overlaps another burst")
        self._bursts.append((start_s, end_s, fraction))

    def _refill(self, now: float) -> None:
        """Refill both token buckets from last_refill_s up to now."""
        if now <= self._last_refill_s:
            return
        dt = now - self._last_refill_s
        burst_dt = 0.0
        reduced_dt = 0.0
        for start_s, end_s, fraction in self._bursts:
            overlap = max(0.0, min(now, end_s) - max(self._last_refill_s, start_s))
            burst_dt += overlap
            reduced_dt += overlap * fraction
        effective_dt = (dt - burst_dt) + reduced_dt

        self.req_tokens = min(
            self._req_capacity, self.req_tokens + self._req_rate * effective_dt
        )
        self.tok_tokens = min(
            self._tok_capacity, self.tok_tokens + self._tok_rate * effective_dt
        )
        self._last_refill_s = now

    def _record_outcome(self, now: float, is_429: bool) -> None:
        """Record request outcome for sliding-window rate-based key cooldown."""
        if not self.config.key_cooldown:
            return
        cutoff = now - self.config.key_cooldown_window_s
        while self._outcomes and self._outcomes[0][0] < cutoff:
            self._outcomes.popleft()
        self._outcomes.append((now, is_429))

        if not is_429 or now < self.cooldown_until_s:
            return

        total = len(self._outcomes)
        if total < self.config.key_cooldown_min_requests:
            return
        n_429 = sum(1 for _, rejected in self._outcomes if rejected)
        if (n_429 / total) >= self.config.key_cooldown_429_fraction:
            self.cooldown_until_s = now + self.config.key_cooldown_duration_s
            self.cooldown_triggers += 1
            self.cooldown_time_s += max(
                0.0,
                min(self.cooldown_until_s, self.config.total_duration_s) - now,
            )

    def _burst_fraction(self, now: float) -> float:
        for start_s, end_s, fraction in self._bursts:
            if start_s <= now < end_s:
                return fraction
        return 1.0

    def try_acquire(self, now: float, n_tokens: int) -> ProviderResponse:
        """Attempt to acquire quota for a request with n_tokens at time now."""
        if self.cooldown_until_s > 0.0 and now >= self.cooldown_until_s:
            self.cooldown_until_s = 0.0

        in_cooldown = self.config.key_cooldown and now < self.cooldown_until_s
        debit_on_reject = (
            self.config.failed_costs_quota
            and self.config.reject_cost == "debit"
        )

        if self.config.limiter == "sliding":
            cutoff = now - self.config.window_s
            while self._window and self._window[0][0] <= cutoff:
                _, old_toks = self._window.popleft()
                self._window_reqs -= 1
                self._window_toks -= old_toks

            frac = self._burst_fraction(now)
            req_limit = self._req_rate * self.config.window_s * frac
            tok_limit = self._tok_rate * self.config.window_s * frac
            can_pay = (
                self._window_reqs + 1 <= req_limit
                and self._window_toks + n_tokens <= tok_limit
            )
            accepted = not in_cooldown and can_pay
            if accepted:
                self._window.append((now, n_tokens))
                self._window_reqs += 1
                self._window_toks += n_tokens
            elif debit_on_reject:
                toks = n_tokens if self.config.failed_costs_tokens else 0
                self._window.append((now, toks))
                self._window_reqs += 1
                self._window_toks += toks
        else:
            self._refill(now)
            can_pay = self.req_tokens >= 1.0 and self.tok_tokens >= n_tokens
            accepted = not in_cooldown and can_pay
            if accepted:
                self.req_tokens -= 1.0
                self.tok_tokens -= n_tokens
            elif debit_on_reject:
                self.req_tokens = max(self._req_floor, self.req_tokens - 1.0)
                if self.config.failed_costs_tokens:
                    self.tok_tokens = max(
                        self._tok_floor, self.tok_tokens - n_tokens
                    )

        if accepted:
            self._record_outcome(now, is_429=False)
            latency = (
                self.config.latency_base_s
                + self.config.latency_per_token_s * n_tokens
            )
            return ProviderResponse(
                accepted=True, latency_s=latency, retry_after_s=None
            )

        self._record_outcome(now, is_429=True)
        jitter = (
            float(self._rng.uniform(0.0, self.config.retry_after_jitter_s))
            if (self._rng is not None and self.config.retry_after_jitter_s > 0.0)
            else 0.0
        )
        ra = (
            None
            if self.config.retry_after_s is None
            else self.config.retry_after_s + jitter
        )
        return ProviderResponse(
            accepted=False,
            latency_s=self.config.reject_latency_s,
            retry_after_s=ra,
        )

    def call(self, env: simpy.Environment, n_tokens: int):
        """SimPy process generator for a single provider request."""
        resp = self.try_acquire(env.now, n_tokens)
        yield env.timeout(resp.latency_s)
        return resp
