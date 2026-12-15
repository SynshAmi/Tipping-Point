"""Single configuration dataclass and seeded RNG helper."""

from dataclasses import dataclass

import numpy as np


@dataclass
class Config:
    """All tunable simulation and policy parameters."""

    # Workload & baseline
    baseline_utilization: float = 0.8
    calls_per_task: int = 5
    base_context_tokens: int = 500
    context_tokens_per_step: int = 300

    # Provider limits & latency
    rpm_limit: int = 600
    tpm_limit: int = 1_000_000
    latency_base_s: float = 0.5
    latency_per_token_s: float = 0.0005
    retry_after_s: float = 5.0

    # Burst parameters
    burst_capacity_fraction: float = 0.2
    burst_duration_s: float = 30.0

    # Simulation timing & evaluation windows
    warmup_s: float = 60.0
    baseline_window_s: float = 60.0
    rolling_window_s: float = 10.0
    recovered_threshold: float = 0.9
    metastable_timeout_s: float = 300.0
    total_duration_s: float = 600.0

    # Sustaining-effect toggles
    failed_costs_quota: bool = False
    context_inflation: bool = False
    error_context_tokens: int = 100
    key_cooldown: bool = False
    key_cooldown_429_threshold: int = 10
    key_cooldown_window_s: float = 10.0
    key_cooldown_duration_s: float = 15.0

    # Determinism
    seed: int = 42


def make_rng(config: Config) -> np.random.Generator:
    """Return a NumPy random generator seeded from the config."""
    return np.random.default_rng(config.seed)
