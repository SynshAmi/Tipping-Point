"""Unit tests for clock-agnostic retry policies."""

import ast
from pathlib import Path

import numpy as np
import pytest

from gateway.app import MIN_RETRIES_PER_WINDOW
from tippingpoint.config import Config
from tippingpoint.policies import (
    AdmissionControl,
    BackoffJitter,
    CircuitBreaker,
    Naive,
    NoRetry,
    RetryBudget,
    SdkDefault,
    make_policy,
)


def test_policies_do_not_import_simpy_or_time() -> None:
    src = Path("tippingpoint/policies.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert "simpy" not in imported
    assert "time" not in imported


def test_no_retry_and_naive() -> None:
    nr = NoRetry()
    assert nr.next_delay(1, 0.0, 5.0) is None

    nv = Naive()
    assert nv.next_delay(1, 0.0, 5.0) == 0.0
    assert nv.next_delay(20, 10.0, None) == 0.0


def test_sdk_default() -> None:
    p = SdkDefault()
    assert p.next_delay(1, 0.0, 5.0) == 5.0
    assert p.next_delay(1, 0.0, None) == 0.5
    assert p.next_delay(2, 0.0, None) == 1.0
    assert p.next_delay(3, 0.0, 5.0) is None


def test_backoff_jitter_deterministic_and_bounded() -> None:
    rng1 = np.random.default_rng(7)
    rng2 = np.random.default_rng(7)
    p1 = BackoffJitter(rng=rng1)
    p2 = BackoffJitter(rng=rng2)

    for attempt in range(1, 6):
        d1 = p1.next_delay(attempt, 0.0, None)
        d2 = p2.next_delay(attempt, 0.0, None)
        assert d1 is not None and d1 == d2
        assert 0.0 <= d1 <= min(1.0 * (2 ** (attempt - 1)), 30.0)

    assert p1.next_delay(6, 0.0, 5.0) is None
    d_floor = BackoffJitter(rng=np.random.default_rng(7)).next_delay(1, 0.0, 5.0)
    assert d_floor is not None and d_floor >= 5.0


def test_make_policy_selection() -> None:
    rng = np.random.default_rng(1)
    assert isinstance(make_policy("no_retry", rng), NoRetry)
    assert isinstance(make_policy("naive", rng), Naive)
    assert isinstance(make_policy("sdk_default", rng), SdkDefault)
    assert isinstance(make_policy("backoff_jitter", rng), BackoffJitter)
    assert isinstance(make_policy("retry_budget", rng), RetryBudget)
    assert isinstance(make_policy("circuit_breaker", rng), CircuitBreaker)
    assert isinstance(make_policy("admission_control", rng), AdmissionControl)
    with pytest.raises(ValueError):
        make_policy("unknown", rng)


def test_retry_budget_enforces_10_percent_cap() -> None:
    p = RetryBudget()
    assert p.admit(0.0) is True
    # Record 10 requests in window -> budget allows 1 retry (1 <= 0.1 * 10)
    for i in range(10):
        p.on_result(i < 9, 1.0)
    assert p.next_delay(1, 1.0, 5.0) == 5.0
    # 1 retry already used (1/10 = 10%); a 2nd retry would exceed 10% -> denied
    assert p.next_delay(1, 1.0, 5.0) is None


def test_retry_budget_minimum_allowance_at_low_traffic() -> None:
    p = RetryBudget(min_retries=3)
    p.on_result(False, 1.0)
    assert [p.next_delay(1, 1.0, 5.0) for _ in range(4)] == [5.0, 5.0, 5.0, None]
    # The allowance comes back when the 10 s window has passed.
    assert p.next_delay(1, 11.5, 5.0) == 5.0

    default = RetryBudget()
    default.on_result(False, 1.0)
    assert default.next_delay(1, 1.0, 5.0) is None


def test_retry_budget_minimum_stays_within_10_percent_at_e7d_load() -> None:
    # E7d: 80% of 6000 RPM = 80 requests/s. Worst case: every one fails and asks to retry.
    config = Config()
    rate_s = config.baseline_utilization * config.rpm_limit / 60.0
    p, default = RetryBudget(min_retries=MIN_RETRIES_PER_WINDOW), RetryBudget()
    requests: list[float] = []
    retries: list[float] = []
    default_retries: list[float] = []
    for i in range(int(rate_s * 60)):
        now = i / rate_s
        p.on_result(False, now)
        default.on_result(False, now)
        requests.append(now)
        if p.next_delay(1, now, None) is not None:
            retries.append(now)
        if default.next_delay(1, now, None) is not None:
            default_retries.append(now)
        # The first 30 requests (under 0.4 s) are still low traffic.
        if len(requests) >= 30:
            in_window = [sum(t >= now - 10.0 for t in ts) for ts in (retries, requests)]
            assert in_window[0] <= 0.10 * in_window[1]
    # Once the first window has passed, the allowance adds nothing.
    assert abs(len(retries) - len(default_retries)) <= MIN_RETRIES_PER_WINDOW


def test_circuit_breaker_lifecycle() -> None:
    cb = CircuitBreaker()
    assert cb.admit(0.0) is True
    assert cb.state == "closed"

    # 20 results with >= 50% failures opens the breaker for 10 s
    for _ in range(10):
        cb.on_result(True, 1.0)
    for _ in range(10):
        cb.on_result(False, 1.0)

    assert cb.state == "open"
    assert cb.admit(2.0) is False
    assert cb.next_delay(1, 2.0, 5.0) is None

    # After 10 s -> half-open, admits 1 in 10 tasks
    admitted = [cb.admit(11.5) for _ in range(10)]
    assert cb.state == "half_open"
    assert sum(admitted) == 1

    # A failed result in half-open reopens the breaker for open_duration_s
    cb.on_result(False, 11.6)
    assert cb.state == "open"
    assert cb.admit(12.0) is False

    # Wait another 10 s -> half-open again, then a success closes the breaker
    assert cb.admit(21.6) is True
    assert cb.state == "half_open"
    cb.on_result(True, 21.7)
    assert cb.state == "closed"
    assert cb.admit(21.8) is True


def test_admission_control_sheds_proportionally_to_429_rate() -> None:
    rng = np.random.default_rng(42)
    ac = AdmissionControl(rng=rng)
    assert ac.admit(0.0) is True

    # 50% 429 rate over last 10 s
    for _ in range(10):
        ac.on_result(True, 1.0)
        ac.on_result(False, 1.0)

    admitted = sum(1 for _ in range(200) if ac.admit(2.0))
    assert 70 <= admitted <= 130
