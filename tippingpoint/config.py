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
    task_deadline_s: float = 60.0

    # Provider limits & latency
    rpm_limit: int = 6000
    tpm_limit: int = 7_000_000
    bucket_capacity_s: float = 1.0
    limiter: str = "bucket"
    window_s: float = 1.0
    reject_cost: str = "debit"
    debt_floor_s: float = -60.0
    latency_base_s: float = 0.5
    latency_per_token_s: float = 0.0005
    reject_latency_s: float = 0.05
    retry_after_s: float | None = 5.0
    retry_after_jitter_s: float = 0.0

    # Burst parameters
    burst_enabled: bool = True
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
    failed_costs_tokens: bool = True
    context_inflation: bool = False
    error_context_tokens: int = 100
    key_cooldown: bool = False
    key_cooldown_429_fraction: float = 0.5
    key_cooldown_min_requests: int = 50
    key_cooldown_window_s: float = 10.0
    key_cooldown_duration_s: float = 15.0

    # Policy & determinism
    policy: str = "sdk_default"
    max_retries: int = 2
    admission_cap: float | None = None
    # (time in s, new policy): change the policy mid-run. None = never.
    policy_switch_at: tuple[float, str] | None = None
    seed: int = 42

    def __post_init__(self) -> None:
        if self.reject_cost not in ("debit", "free"):
            raise ValueError(
                f"reject_cost must be 'debit' or 'free', got {self.reject_cost!r}"
            )
        if self.debt_floor_s > 0.0:
            raise ValueError(
                f"debt_floor_s must be <= 0, got {self.debt_floor_s}"
            )
        if self.limiter not in ("bucket", "sliding"):
            raise ValueError(
                f"limiter must be 'bucket' or 'sliding', got {self.limiter!r}"
            )
        if self.window_s <= 0.0:
            raise ValueError(f"window_s must be > 0, got {self.window_s}")
        if self.admission_cap is not None and not (0.0 < self.admission_cap <= 1.0):
            raise ValueError(
                f"admission_cap must be in (0, 1], got {self.admission_cap}"
            )
        required_duration = (
            self.burst_start_s + self.burst_duration_s + self.metastable_timeout_s
        )
        if required_duration > self.total_duration_s:
            raise ValueError(
                f"total_duration_s ({self.total_duration_s}) must be >= "
                f"burst_start_s + burst_duration_s + metastable_timeout_s ({required_duration})"
            )

    @property
    def task_arrival_rate(self) -> float:
        """Derived task arrival rate (tasks/s) from baseline utilization."""
        return self.baseline_utilization * self.rpm_limit / 60.0 / self.calls_per_task

    @property
    def burst_start_s(self) -> float:
        """Derived burst start time (seconds) after warmup and baseline window."""
        return self.warmup_s + self.baseline_window_s


def make_rng(config: Config) -> np.random.Generator:
    """Return a NumPy random generator seeded from the config."""
    return np.random.default_rng(config.seed)


def make_rng_streams(config: Config) -> dict[str, np.random.Generator]:
    """Return independent RNG streams spawned from config.seed."""
    ss = np.random.SeedSequence(config.seed)
    s_arrivals, s_jitter, s_admission, s_provider_jitter = ss.spawn(4)
    return {
        "arrivals": np.random.default_rng(s_arrivals),
        "backoff_jitter": np.random.default_rng(s_jitter),
        "admission_control": np.random.default_rng(s_admission),
        "provider_jitter": np.random.default_rng(s_provider_jitter),
    }
