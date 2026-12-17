"""Tests for Phase A1 limiter modes, debt floor, reject cost, and admission cap."""

from tippingpoint.config import Config
from tippingpoint.engine import run_simulation
from tippingpoint.provider import Provider


def test_bucket_defaults_allow_debt_and_debit_on_reject() -> None:
    cfg = Config(failed_costs_quota=True, burst_enabled=False, total_duration_s=500.0)
    p = Provider(cfg)
    assert p._req_floor == -float(cfg.rpm_limit)
    assert p._tok_floor == -float(cfg.tpm_limit)

    # Drain bucket then trigger one rejection.
    p.req_tokens = 0.0
    resp = p.try_acquire(0.0, 500)
    assert not resp.accepted
    assert p.req_tokens == -1.0


def test_debt_floor_zero_prevents_negative_tokens() -> None:
    cfg = Config(
        failed_costs_quota=True,
        debt_floor_s=0.0,
        burst_enabled=False,
        total_duration_s=500.0,
    )
    p = Provider(cfg)
    p.req_tokens = 0.0
    p.tok_tokens = 0.0
    resp = p.try_acquire(0.0, 500)
    assert not resp.accepted
    assert p.req_tokens == 0.0
    assert p.tok_tokens == 0.0


def test_reject_cost_free_does_not_debit() -> None:
    cfg = Config(
        failed_costs_quota=True,
        reject_cost="free",
        burst_enabled=False,
        total_duration_s=500.0,
    )
    p = Provider(cfg)
    p.req_tokens = 0.5
    resp = p.try_acquire(0.0, 500)
    assert not resp.accepted
    assert p.req_tokens == 0.5


def test_sliding_window_debit_vs_free() -> None:
    for cost, expected_reqs in [("debit", 101), ("free", 100)]:
        cfg = Config(
            limiter="sliding",
            window_s=1.0,
            failed_costs_quota=True,
            reject_cost=cost,
            burst_enabled=False,
            total_duration_s=500.0,
        )
        p = Provider(cfg)
        for _ in range(100):
            assert p.try_acquire(0.1, 500).accepted
        resp = p.try_acquire(0.2, 500)
        assert not resp.accepted
        assert p._window_reqs == expected_reqs

        # After 1.0 s, old requests expire.
        assert p.try_acquire(1.21, 500).accepted


def test_admission_cap_limits_throughput() -> None:
    cfg = Config(
        policy="admission_control",
        admission_cap=0.25,
        burst_enabled=False,
        total_duration_s=450.0,
        seed=1,
    )
    res = run_simulation(cfg)
    # 25% of 20 tasks/s = 5 tasks/s (instead of 80% = 16 tasks/s).
    assert res["summary"]["baseline_goodput"] < 6.0
    assert res["summary"]["tasks_shed"] > 0
