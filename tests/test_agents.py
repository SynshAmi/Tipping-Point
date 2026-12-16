"""Unit tests for agent task execution, context growth, and deadlines."""

from dataclasses import dataclass, field

import simpy

from tippingpoint.agents import run_task, task_arrival_process
from tippingpoint.config import Config, make_rng
from tippingpoint.provider import Provider


class _FixedRetryPolicy:
    def __init__(self, delay: float | None) -> None:
        self._delay = delay

    def admit(self, now: float) -> bool:
        return True

    def next_delay(
        self, attempt: int, now: float, retry_after: float | None
    ) -> float | None:
        return self._delay

    def on_result(self, success: bool, now: float) -> None:
        pass


@dataclass
class _TestSink:
    arrived: int = 0
    shed: int = 0
    completed: int = 0
    failed: int = 0
    wasted_tokens: int = 0
    sent: int = 0
    succeeded: int = 0
    rejected: int = 0
    tokens_used_calls: list[int] = field(default_factory=list)

    def on_task_arrived(self, now: float) -> None:
        self.arrived += 1

    def on_task_shed(self, now: float) -> None:
        self.shed += 1

    def on_task_completed(self, now: float, latency_s: float) -> None:
        self.completed += 1

    def on_task_failed(
        self, now: float, wasted_tokens: int, accepted_requests: int = 0
    ) -> None:
        self.failed += 1
        self.wasted_tokens += wasted_tokens

    def on_request_sent(self, now: float, is_retry: bool) -> None:
        self.sent += 1

    def on_request_finished(
        self, now: float, accepted: bool, tokens_used: int
    ) -> None:
        if accepted:
            self.succeeded += 1
        else:
            self.rejected += 1
        self.tokens_used_calls.append(tokens_used)


def test_task_makes_sequential_calls_with_growing_context() -> None:
    cfg = Config(
        calls_per_task=3,
        base_context_tokens=500,
        context_tokens_per_step=300,
    )
    env = simpy.Environment()
    provider = Provider(cfg)
    sink = _TestSink()
    env.process(run_task(env, cfg, provider, _FixedRetryPolicy(None), sink))
    env.run()

    assert sink.arrived == 1
    assert sink.completed == 1
    assert sink.failed == 0
    assert sink.tokens_used_calls == [500, 800, 1100]


def test_task_abandoned_past_deadline_counts_wasted_tokens() -> None:
    cfg = Config(
        rpm_limit=60,  # 1 req/s
        calls_per_task=5,
        task_deadline_s=2.0,
        latency_base_s=1.5,
        latency_per_token_s=0.0,
    )
    env = simpy.Environment()
    provider = Provider(cfg)
    sink = _TestSink()
    env.process(run_task(env, cfg, provider, _FixedRetryPolicy(None), sink))
    env.run()

    assert sink.arrived == 1
    assert sink.completed == 0
    assert sink.failed == 1
    assert sink.wasted_tokens > 0


def test_poisson_arrivals_run_for_duration() -> None:
    cfg = Config(total_duration_s=500.0)
    env = simpy.Environment()
    provider = Provider(cfg)
    sink = _TestSink()
    rng = make_rng(cfg)
    env.process(
        task_arrival_process(env, cfg, provider, _FixedRetryPolicy(None), rng, sink)
    )
    env.run(until=20.0)

    assert sink.arrived > 0
    assert sink.sent >= sink.arrived
