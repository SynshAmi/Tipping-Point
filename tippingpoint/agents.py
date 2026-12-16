"""Agent workload generator and per-task execution loop."""

from typing import Protocol

import numpy as np
import simpy

from tippingpoint.config import Config
from tippingpoint.provider import Provider, ProviderResponse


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


class MetricsSink(Protocol):
    """Hook interface for recording simulation events."""

    def on_task_arrived(self, now: float) -> None: ...
    def on_task_shed(self, now: float) -> None: ...
    def on_task_completed(self, now: float, latency_s: float) -> None: ...
    def on_task_failed(
        self, now: float, wasted_tokens: int, accepted_requests: int = 0
    ) -> None: ...
    def on_request_sent(self, now: float, is_retry: bool) -> None: ...
    def on_request_finished(
        self, now: float, accepted: bool, tokens_used: int
    ) -> None: ...


class _NullMetrics:
    def on_task_arrived(self, now: float) -> None:
        pass

    def on_task_shed(self, now: float) -> None:
        pass

    def on_task_completed(self, now: float, latency_s: float) -> None:
        pass

    def on_task_failed(
        self, now: float, wasted_tokens: int, accepted_requests: int = 0
    ) -> None:
        pass

    def on_request_sent(self, now: float, is_retry: bool) -> None:
        pass

    def on_request_finished(
        self, now: float, accepted: bool, tokens_used: int
    ) -> None:
        pass


def run_task(
    env: simpy.Environment,
    config: Config,
    provider: Provider,
    policy: Policy,
    metrics: MetricsSink | None = None,
):
    """Execute one multi-step agent task until completion, failure, or deadline."""
    sink = metrics if metrics is not None else _NullMetrics()
    start_s = env.now
    deadline_s = start_s + config.task_deadline_s
    sink.on_task_arrived(start_s)
    if not policy.admit(start_s):
        sink.on_task_shed(start_s)
        return

    retries_in_task = 0
    task_tokens = 0
    task_accepted_requests = 0

    for step in range(1, config.calls_per_task + 1):
        attempt = 0
        while True:
            if env.now >= deadline_s:
                sink.on_task_failed(
                    env.now, task_tokens, task_accepted_requests
                )
                return

            n_tokens = (
                config.base_context_tokens
                + config.context_tokens_per_step * (step - 1)
            )
            if config.context_inflation:
                n_tokens += config.error_context_tokens * retries_in_task

            sink.on_request_sent(env.now, is_retry=(attempt > 0))
            resp: ProviderResponse = yield env.process(provider.call(env, n_tokens))
            paid_tokens = resp.accepted or (
                config.failed_costs_quota and config.failed_costs_tokens
            )
            used = n_tokens if paid_tokens else 0
            task_tokens += used
            if resp.accepted:
                task_accepted_requests += 1
            sink.on_request_finished(env.now, resp.accepted, used)
            policy.on_result(resp.accepted, env.now)

            if env.now >= deadline_s:
                sink.on_task_failed(
                    env.now, task_tokens, task_accepted_requests
                )
                return

            if resp.accepted:
                break

            attempt += 1
            delay = policy.next_delay(attempt, env.now, resp.retry_after_s)
            if delay is None:
                sink.on_task_failed(
                    env.now, task_tokens, task_accepted_requests
                )
                return

            retries_in_task += 1
            remaining = deadline_s - env.now
            if delay >= remaining:
                yield env.timeout(max(0.0, remaining))
                sink.on_task_failed(
                    env.now, task_tokens, task_accepted_requests
                )
                return
            yield env.timeout(delay)

    sink.on_task_completed(env.now, env.now - start_s)


def task_arrival_process(
    env: simpy.Environment,
    config: Config,
    provider: Provider,
    policy: Policy,
    rng: np.random.Generator,
    metrics: MetricsSink | None = None,
):
    """Generate tasks as a Poisson process at config.task_arrival_rate."""
    mean_interarrival = 1.0 / config.task_arrival_rate
    while True:
        yield env.timeout(float(rng.exponential(mean_interarrival)))
        env.process(run_task(env, config, provider, policy, metrics))
