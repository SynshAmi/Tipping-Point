"""Tests for the E10c steady-rate decision rule."""

import httpx2
import pytest

from experiments.run_e10c import RPM, verdict
from realhttp.probe import LimiterProber, ProbeRecord, SafetyStop
from tippingpoint.config import Config
from tippingpoint.provider import Provider


def _records(statuses: list[int]) -> list[ProbeRecord]:
    return [ProbeRecord("steady", "", 0, i * 2.0, s, 0.1, "", {}) for i, s in enumerate(statuses)]


@pytest.mark.parametrize(("cost", "expected"), [("free", "free"), ("debit", "counted")])
def test_60s_window_is_identified(cost: str, expected: str) -> None:
    provider = Provider(Config(
        rpm_limit=RPM, limiter="sliding", window_s=60.0, reject_cost=cost,
        failed_costs_quota=True, burst_enabled=False,
    ))
    statuses = [200 if provider.try_acquire(i * 2.0, 1).accepted else 429 for i in range(90)]
    assert verdict(_records(statuses), recovered=True) == expected


def test_weak_evidence_is_inconclusive() -> None:
    half = [200, 429, 429, 429] * 23  # about 7 of 15 per minute
    assert verdict(_records(half[:90]), recovered=True) == "inconclusive"
    blocked = [200] * 15 + [429] * 75
    assert verdict(_records(blocked), recovered=True) == "counted"
    assert verdict(_records(blocked), recovered=False) == "inconclusive"  # daily limit
    assert verdict(_records([200] * 90), recovered=True) == "inconclusive"  # never limited
    assert verdict(_records(blocked[:60] + [503] * 30), recovered=True) == "inconclusive"


def test_daily_limit_stops_the_probe() -> None:
    prober = LimiterProber("http://mock.local", "k", "m")
    prober.client = httpx2.Client(transport=httpx2.MockTransport(
        lambda _: httpx2.Response(429, text="quotaId: GenerateRequestsPerDayPerProject")
    ))
    with pytest.raises(SafetyStop):
        prober.send_one("steady")
