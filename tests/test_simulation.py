"""Tests for chunked stepping and mid-run controls."""

import pytest

from tippingpoint.config import Config
from tippingpoint.engine import PolicyHolder, Simulation, run_simulation
from tippingpoint.policies import AdmissionControl, SdkDefault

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


class _RecordingPolicy:
    """Returns fixed answers and records every call."""

    def __init__(self, admits: bool, delay: float) -> None:
        self.admits = admits
        self.delay = delay
        self.calls: list[tuple] = []

    def admit(self, now: float) -> bool:
        self.calls.append(("admit", now))
        return self.admits

    def next_delay(
        self, attempt: int, now: float, retry_after: float | None
    ) -> float | None:
        self.calls.append(("next_delay", attempt, now, retry_after))
        return self.delay

    def on_result(self, success: bool, now: float) -> None:
        self.calls.append(("on_result", success, now))


def test_policy_holder_forwards_every_call_to_the_current_policy() -> None:
    first = _RecordingPolicy(admits=True, delay=1.0)
    second = _RecordingPolicy(admits=False, delay=2.0)
    holder = PolicyHolder(first)
    assert holder.admit(1.0) is True

    holder.current = second
    assert holder.admit(2.0) is False
    assert holder.next_delay(3, 2.5, 5.0) == 2.0
    holder.on_result(False, 3.0)

    assert first.calls == [("admit", 1.0)]
    assert second.calls == [
        ("admit", 2.0),
        ("next_delay", 3, 2.5, 5.0),
        ("on_result", False, 3.0),
    ]


def test_swapped_in_admission_control_sheds_using_its_own_rng_stream() -> None:
    sim = Simulation(Config(**FCQ))
    streams = sim._streams
    sim.run_until(210.0)
    assert isinstance(sim._policy.current, SdkDefault)
    states = {name: rng.bit_generator.state for name, rng in streams.items()}

    sim.set_policy("admission_control")
    policy = sim._policy.current
    assert isinstance(policy, AdmissionControl)
    assert policy._rng is streams["admission_control"]
    sim.run_until(260.0)

    # on_result reached it (it saw 429s) and admit used it (tasks were shed).
    assert sum(sim.metrics.tasks_shed) > 0
    assert streams["admission_control"].bit_generator.state != (
        states["admission_control"]
    )
    for other in ("backoff_jitter", "provider_jitter"):
        assert streams[other].bit_generator.state == states[other]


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
