"""Tests for chunked stepping and mid-run controls."""

import pytest

from tippingpoint.config import Config
from tippingpoint.engine import Simulation, run_simulation

FCQ = {"failed_costs_quota": True}


def _run_in_chunks(sim: Simulation, start_s: int, end_s: int) -> None:
    for t in range(start_s + 1, end_s + 1):
        sim.run_until(t)


@pytest.mark.parametrize("policy", ["sdk_default", "admission_control"])
def test_chunked_run_is_identical_to_batch_run(policy: str) -> None:
    cfg = Config(policy=policy, key_cooldown=True, **FCQ)
    sim = Simulation(cfg)
    _run_in_chunks(sim, 0, int(cfg.total_duration_s))
    assert sim.result() == run_simulation(cfg)


def test_runtime_burst_is_identical_to_config_burst() -> None:
    cfg = Config(**FCQ)
    sim = Simulation(Config(burst_enabled=False, **FCQ))
    sim.run_until(cfg.burst_start_s)
    sim.start_burst(cfg.burst_capacity_fraction, cfg.burst_duration_s)
    sim.run_until(cfg.total_duration_s)
    assert sim.result()["series"] == run_simulation(cfg)["series"]


def test_overlapping_burst_is_rejected() -> None:
    sim = Simulation(Config(burst_enabled=False))
    sim.run_until(10.0)
    sim.start_burst(0.2, 30.0)
    sim.run_until(20.0)
    with pytest.raises(ValueError, match="overlaps"):
        sim.start_burst(0.5, 5.0)
    sim.run_until(40.0)
    sim.start_burst(0.5, 5.0)


def test_policy_switch_takes_effect_mid_run() -> None:
    sim = Simulation(Config(**FCQ))
    sim.run_until(300.0)
    sim.set_policy("no_retry")
    unique_before = sim.metrics.unique_calls
    sent_before = sum(sim.metrics.requests_sent)
    # Retries already scheduled before the switch still go out; let them pass.
    sim.run_until(310.0)
    unique_mid = sim.metrics.unique_calls
    sent_mid = sum(sim.metrics.requests_sent)
    sim.run_until(400.0)

    assert sent_mid - sent_before > unique_mid - unique_before
    assert (
        sum(sim.metrics.requests_sent) - sent_mid
        == sim.metrics.unique_calls - unique_mid
    )


def test_toggle_flip_changes_outcome_and_leaves_callers_config_alone() -> None:
    cfg = Config()
    sim = Simulation(cfg)
    sim.run_until(100.0)
    sim.set_toggle("failed_costs_quota", True)
    sim.run_until(cfg.total_duration_s)

    assert sim.result()["summary"]["metastable"] is True
    assert run_simulation(cfg)["summary"]["metastable"] is False
    assert cfg.failed_costs_quota is False


def test_unknown_controls_are_rejected() -> None:
    sim = Simulation(Config())
    with pytest.raises(ValueError):
        sim.set_policy("nope")
    with pytest.raises(ValueError):
        sim.set_toggle("seed", True)
