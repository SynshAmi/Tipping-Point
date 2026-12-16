"""Simulation runner wiring config, provider, policy, agents, and metrics."""

from typing import Any

import simpy

from tippingpoint.agents import task_arrival_process
from tippingpoint.config import Config, make_rng_streams
from tippingpoint.metrics import MetricsCollector
from tippingpoint.policies import make_policy
from tippingpoint.provider import Provider


def run_simulation(config: Config) -> dict[str, Any]:
    """Run one full simulation and return config, summary, and 1 s series."""
    streams = make_rng_streams(config)
    env = simpy.Environment()
    provider = Provider(config, rng=streams["provider_jitter"])
    policy_rng = streams.get(config.policy, streams["backoff_jitter"])
    policy = make_policy(
        config.policy, policy_rng, max_retries=config.max_retries
    )
    metrics = MetricsCollector(config)

    env.process(
        task_arrival_process(
            env, config, provider, policy, streams["arrivals"], metrics
        )
    )
    env.run(until=config.total_duration_s)

    return metrics.build_result(cooldown_time_s=provider.cooldown_time_s)
