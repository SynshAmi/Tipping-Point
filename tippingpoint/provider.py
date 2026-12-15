"""Simulated LLM provider with RPM/TPM token buckets, burst, and key cooldown."""

from collections import deque
from dataclasses import dataclass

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

    def __init__(self, config: Config) -> None:
        self.config = config
        self._req_rate = config.rpm_limit / 60.0
        self._tok_rate = config.tpm_limit / 60.0
        self._req_capacity = self._req_rate
        self._tok_capacity = self._tok_rate
        self._req_floor = -float(config.rpm_limit)
        self._tok_floor = -float(config.tpm_limit)

        self.req_tokens: float = self._req_capacity
        self.tok_tokens: float = self._tok_capacity
        self._last_refill_s: float = 0.0

        self._429_timestamps: deque[float] = deque()
        self.cooldown_until_s: float = 0.0
        self.cooldown_triggers: int = 0
        self.cooldown_time_s: float = 0.0

    def _burst_active_duration(self, t0: float, t1: float) -> float:
        """Return how many seconds of [t0, t1] overlap with the burst window."""
        if not self.config.burst_enabled or t1 <= t0:
            return 0.0
        b_start = self.config.burst_start_s
        b_end = b_start + self.config.burst_duration_s
        overlap_start = max(t0, b_start)
        overlap_end = min(t1, b_end)
        return max(0.0, overlap_end - overlap_start)

    def _refill(self, now: float) -> None:
        """Refill both token buckets from last_refill_s up to now."""
        if now <= self._last_refill_s:
            return
        dt = now - self._last_refill_s
        burst_dt = self._burst_active_duration(self._last_refill_s, now)
        normal_dt = dt - burst_dt
        effective_dt = normal_dt + burst_dt * self.config.burst_capacity_fraction

        self.req_tokens = min(
            self._req_capacity, self.req_tokens + self._req_rate * effective_dt
        )
        self.tok_tokens = min(
            self._tok_capacity, self.tok_tokens + self._tok_rate * effective_dt
        )
        self._last_refill_s = now

    def _record_429(self, now: float) -> None:
        """Record a 429 for sliding-window key cooldown tracking."""
        if not self.config.key_cooldown:
            return
        cutoff = now - self.config.key_cooldown_window_s
        while self._429_timestamps and self._429_timestamps[0] < cutoff:
            self._429_timestamps.popleft()
        self._429_timestamps.append(now)

        if (
            now >= self.cooldown_until_s
            and len(self._429_timestamps) >= self.config.key_cooldown_429_threshold
        ):
            self.cooldown_until_s = now + self.config.key_cooldown_duration_s
            self.cooldown_triggers += 1
            self.cooldown_time_s += max(
                0.0,
                min(self.cooldown_until_s, self.config.total_duration_s) - now,
            )

    def try_acquire(self, now: float, n_tokens: int) -> ProviderResponse:
        """Attempt to acquire quota for a request with n_tokens at time now."""
        self._refill(now)

        if self.cooldown_until_s > 0.0 and now >= self.cooldown_until_s:
            self.cooldown_until_s = 0.0
            if self.config.cooldown_resets_window:
                self._429_timestamps.clear()

        in_cooldown = self.config.key_cooldown and now < self.cooldown_until_s
        can_pay = self.req_tokens >= 1.0 and self.tok_tokens >= n_tokens

        if not in_cooldown and can_pay:
            self.req_tokens -= 1.0
            self.tok_tokens -= n_tokens
            latency = (
                self.config.latency_base_s
                + self.config.latency_per_token_s * n_tokens
            )
            return ProviderResponse(accepted=True, latency_s=latency, retry_after_s=None)

        if self.config.failed_costs_quota:
            self.req_tokens = max(self._req_floor, self.req_tokens - 1.0)
            self.tok_tokens = max(self._tok_floor, self.tok_tokens - n_tokens)

        self._record_429(now)
        return ProviderResponse(
            accepted=False,
            latency_s=self.config.reject_latency_s,
            retry_after_s=self.config.retry_after_s,
        )

    def call(self, env: simpy.Environment, n_tokens: int):
        """SimPy process generator for a single provider request."""
        resp = self.try_acquire(env.now, n_tokens)
        yield env.timeout(resp.latency_s)
        return resp
