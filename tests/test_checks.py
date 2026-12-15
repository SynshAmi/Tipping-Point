"""Must-pass checks from MVP.md."""

import json

import pytest

from tippingpoint.config import Config
from tippingpoint.engine import run_simulation


def test_control_no_retry_recovers_after_burst() -> None:
    cfg = Config(policy="no_retry", burst_enabled=True)
    result = run_simulation(cfg)
    summary = result["summary"]
    assert summary["recovered"] is True
    assert summary["metastable"] is False


def test_sanity_no_burst_stays_healthy() -> None:
    cfg = Config(policy="sdk_default", burst_enabled=False)
    result = run_simulation(cfg)
    summary = result["summary"]
    series = result["series"]

    assert summary["metastable"] is False
    baseline = summary["baseline_goodput"]
    assert baseline > 0.0

    start = int(cfg.warmup_s + cfg.rolling_window_s)
    rolling = series["rolling_goodput"][start:]
    assert min(rolling) >= 0.70 * baseline
    assert max(rolling) <= 1.30 * baseline


@pytest.mark.parametrize(
    "policy",
    [
        "no_retry",
        "naive",
        "sdk_default",
        "backoff_jitter",
        "retry_budget",
        "circuit_breaker",
        "admission_control",
    ],
)
def test_conservation_tasks_and_requests(policy: str) -> None:
    cfg = Config(policy=policy)
    s = run_simulation(cfg)["summary"]

    assert s["tasks_arrived"] == (
        s["tasks_completed"]
        + s["tasks_failed"]
        + s["tasks_shed"]
        + s["tasks_in_flight"]
    )
    assert s["requests_sent"] == (
        s["requests_succeeded"] + s["requests_rejected"] + s["requests_in_flight"]
    )


def test_determinism_identical_summary_json() -> None:
    cfg1 = Config(policy="backoff_jitter", seed=99)
    cfg2 = Config(policy="backoff_jitter", seed=99)

    s1 = json.dumps(run_simulation(cfg1)["summary"], sort_keys=True)
    s2 = json.dumps(run_simulation(cfg2)["summary"], sort_keys=True)
    assert s1 == s2


def test_common_random_numbers_identical_arrivals_across_policies() -> None:
    r_no_retry = run_simulation(Config(policy="no_retry", seed=42))
    r_admission = run_simulation(Config(policy="admission_control", seed=42))
    assert (
        r_no_retry["series"]["tasks_arrived"]
        == r_admission["series"]["tasks_arrived"]
    )
