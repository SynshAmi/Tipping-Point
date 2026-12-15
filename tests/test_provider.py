"""Unit tests for the simulated LLM provider."""

import pytest

from tippingpoint.config import Config
from tippingpoint.provider import Provider


def test_accepted_rate_never_exceeds_limit_over_10s_window() -> None:
    cfg = Config(rpm_limit=600, tpm_limit=10_000_000)
    provider = Provider(cfg)
    max_per_s = cfg.rpm_limit / 60.0  # 10 req/s

    accepted_times: list[float] = []
    # Send 30 req/s (3x limit) for 20 seconds before burst starts (burst_start_s=120)
    t = 0.0
    while t < 20.0:
        resp = provider.try_acquire(t, n_tokens=500)
        if resp.accepted:
            accepted_times.append(t)
        t += 1.0 / 30.0

    # Check every 10 s sliding window: accepted count <= 10s * max_per_s + 1s initial bucket
    for start in range(11):
        end = start + 10.0
        count = sum(1 for ts in accepted_times if start <= ts < end)
        assert count <= 10.0 * max_per_s + max_per_s + 1e-9


def test_burst_reduces_accepted_rate_to_fraction() -> None:
    cfg = Config(
        rpm_limit=6000,
        tpm_limit=70_000_000,
        burst_capacity_fraction=0.2,
        burst_duration_s=30.0,
    )
    provider = Provider(cfg)

    # Probe during the steady middle of the burst window (avoiding initial bucket edge)
    b_start = cfg.burst_start_s
    # Drain initial bucket right at burst start
    for _ in range(200):
        provider.try_acquire(b_start, n_tokens=500)

    accepted = 0
    dt = 0.005  # 200 req/s offered
    t = b_start + 1.0
    while t < b_start + 21.0:
        if provider.try_acquire(t, n_tokens=500).accepted:
            accepted += 1
        t += dt

    expected_rate = (cfg.rpm_limit / 60.0) * cfg.burst_capacity_fraction  # 20 req/s
    observed_rate = accepted / 20.0
    assert observed_rate == pytest.approx(expected_rate, rel=0.05)


def test_failed_costs_quota_allows_negative_balance() -> None:
    cfg = Config(rpm_limit=600, tpm_limit=700_000, failed_costs_quota=True)
    provider = Provider(cfg)

    # Initial req_tokens = 10.0; send 15 requests at t=0.0
    rejected = 0
    for _ in range(15):
        resp = provider.try_acquire(0.0, n_tokens=500)
        if not resp.accepted:
            rejected += 1

    assert rejected == 5
    assert provider.req_tokens < 0.0
    assert provider.req_tokens == pytest.approx(-5.0)


def test_failed_costs_quota_respects_60s_debt_floor() -> None:
    cfg = Config(rpm_limit=60, tpm_limit=60_000, failed_costs_quota=True)
    provider = Provider(cfg)

    for _ in range(150):
        provider.try_acquire(0.0, n_tokens=1000)

    assert provider.req_tokens == pytest.approx(-60.0)
    assert provider.tok_tokens == pytest.approx(-60_000.0)


def test_failed_costs_quota_without_tokens_only_charges_requests() -> None:
    cfg = Config(
        rpm_limit=60,
        tpm_limit=60_000,
        failed_costs_quota=True,
        failed_costs_tokens=False,
    )
    provider = Provider(cfg)

    assert provider.try_acquire(0.0, n_tokens=500).accepted is True
    assert provider.try_acquire(0.0, n_tokens=500).accepted is False
    assert provider.req_tokens == pytest.approx(-1.0)
    assert provider.tok_tokens == pytest.approx(500.0)


def test_burst_disabled_keeps_full_capacity() -> None:
    cfg = Config(
        rpm_limit=6000,
        tpm_limit=70_000_000,
        burst_enabled=False,
        burst_capacity_fraction=0.2,
        burst_duration_s=30.0,
    )
    provider = Provider(cfg)
    b_start = cfg.burst_start_s

    t = b_start + 1.0
    for _ in range(200):
        provider.try_acquire(t, n_tokens=500)

    accepted = 0
    dt = 0.005
    while t < b_start + 11.0:
        if provider.try_acquire(t, n_tokens=500).accepted:
            accepted += 1
        t += dt

    expected_rate = cfg.rpm_limit / 60.0  # 100 req/s
    observed_rate = accepted / 10.0
    assert observed_rate == pytest.approx(expected_rate, rel=0.05)
