"""Simulation runner wiring config, provider, policy, agents, and metrics."""

from collections.abc import Generator
from dataclasses import replace
from typing import Any

import simpy

from tippingpoint.agents import task_arrival_process
from tippingpoint.config import Config, make_rng_streams
from tippingpoint.metrics import MetricsCollector
from tippingpoint.policies import Policy, make_policy
from tippingpoint.provider import Provider

TOGGLES = ("failed_costs_quota", "key_cooldown", "context_inflation")


class PolicyHolder:
    """Policy that forwards to `current`, so it can be replaced mid-run."""

    def __init__(self, current: Policy) -> None:
        self.current = current

    def admit(self, now: float) -> bool:
        return self.current.admit(now)

    def next_delay(
        self, attempt: int, now: float, retry_after: float | None
    ) -> float | None:
        return self.current.next_delay(attempt, now, retry_after)

    def on_result(self, success: bool, now: float) -> None:
        self.current.on_result(success, now)


class Simulation:
    """One run that can be advanced in chunks and changed between chunks."""

    def __init__(self, config: Config) -> None:
        # Copied because the mid-run controls write to it.
        self.config = replace(config)
        self._streams = make_rng_streams(self.config)
        self._env = simpy.Environment()
        self.provider = Provider(self.config, rng=self._streams["provider_jitter"])
        self._policy = PolicyHolder(self._make_policy(self.config.policy))
        self.metrics = MetricsCollector(self.config)
        self._env.process(
            task_arrival_process(
                self._env,
                self.config,
                self.provider,
                self._policy,
                self._streams["arrivals"],
                self.metrics,
            )
        )
        if self.config.policy_switch_at is not None:
            self._env.process(self._switch_policy(*self.config.policy_switch_at))

    def _switch_policy(
        self, time_s: float, name: str
    ) -> Generator[simpy.Event, None, None]:
        yield self._env.timeout(time_s)
        self.set_policy(name)

    def _make_policy(self, name: str) -> Policy:
        rng = self._streams.get(name, self._streams["backoff_jitter"])
        cap_tasks = self.config.rpm_limit / 60.0 / self.config.calls_per_task
        return make_policy(
            name,
            rng,
            max_retries=self.config.max_retries,
            admission_cap=self.config.admission_cap,
            capacity_tasks_per_s=cap_tasks,
        )

    def run_until(self, t_s: float) -> None:
        """Advance the simulation clock to t_s."""
        self._env.run(until=t_s)

    def set_policy(self, name: str) -> None:
        """Switch to a fresh policy; tasks in flight use it from their next call."""
        self._policy.current = self._make_policy(name)
        self.config.policy = name

    def set_toggle(self, name: str, value: bool) -> None:
        """Flip one sustaining effect from now on."""
        if name not in TOGGLES:
            raise ValueError(f"Unknown toggle: {name!r}")
        setattr(self.config, name, value)

    def start_burst(self, fraction: float, duration_s: float) -> None:
        """Start a capacity burst now."""
        self.provider.start_burst(self._env.now, fraction, duration_s)

    def result(self) -> dict[str, Any]:
        """Return config, summary, and 1 s series."""
        return self.metrics.build_result(
            cooldown_time_s=self.provider.cooldown_time_s
        )


def run_simulation(config: Config) -> dict[str, Any]:
    """Run one full simulation and return config, summary, and 1 s series."""
    sim = Simulation(config)
    sim.run_until(config.total_duration_s)
    return sim.result()
