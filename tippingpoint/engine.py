"""Simulation runner wiring config, provider, policy, agents, and metrics."""

from typing import Any

import simpy

from tippingpoint.agents import task_arrival_process
from tippingpoint.config import Config, make_rng
from tippingpoint.metrics import MetricsCollector
from tippingpoint.policies import make_policy
from tippingpoint.provider import Provider


def run_simulation(config: Config) -> dict[str, Any]:
    """Run one full simulation and return config, summary, and 1 s series."""
    rng = make_rng(config)
    env = simpy.Environment()
    provider = Provider(config)
    policy = make_policy(config.policy, rng)
    metrics = MetricsCollector(config)

    env.process(task_arrival_process(env, config, provider, policy, rng, metrics))
    env.run(until=config.total_duration_s)

    return metrics.build_result(cooldown_time_s=provider.cooldown_time_s)
