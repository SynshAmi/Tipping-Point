"""Smoke tests for project setup and configuration."""

import numpy as np
import pytest

from tippingpoint.config import Config, make_rng


def test_config_loads_with_defaults() -> None:
    cfg = Config()
    assert cfg.baseline_utilization == 0.8
    assert cfg.baseline_window_s == 60.0
    assert cfg.rolling_window_s == 10.0
    assert cfg.recovered_threshold == 0.9
    assert cfg.metastable_timeout_s == 300.0
    assert cfg.failed_costs_quota is False
    assert cfg.context_inflation is False
    assert cfg.key_cooldown is False


def test_same_seed_produces_identical_random_numbers() -> None:
    cfg1 = Config(seed=123)
    cfg2 = Config(seed=123)
    rng1 = make_rng(cfg1)
    rng2 = make_rng(cfg2)

    draws1 = rng1.random(10)
    draws2 = rng2.random(10)
    assert np.array_equal(draws1, draws2)


def test_task_arrival_rate_derived_from_defaults() -> None:
    cfg = Config()
    assert cfg.task_arrival_rate == pytest.approx(16.0)
    assert cfg.burst_start_s == pytest.approx(120.0)


def test_invalid_timing_config_raises() -> None:
    with pytest.raises(ValueError):
        Config(total_duration_s=400.0)
