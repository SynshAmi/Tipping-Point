"""Tests for sustaining-effect toggles and their CLI flags."""

import json
from pathlib import Path

import simpy

from tippingpoint.agents import run_task
from tippingpoint.config import Config
from tippingpoint.engine import run_simulation
from tippingpoint.policies import Naive
from tippingpoint.provider import Provider
from tippingpoint.run import main as run_main


def test_key_cooldown_rate_based_baseline_vs_burst() -> None:
    no_burst = Config(
        policy="sdk_default",
        key_cooldown=True,
        burst_enabled=False,
        seed=42,
    )
    assert run_simulation(no_burst)["summary"]["cooldown_time_s"] == 0.0

    with_burst = Config(
        policy="sdk_default",
        key_cooldown=True,
        burst_enabled=True,
        seed=42,
    )
    assert run_simulation(with_burst)["summary"]["cooldown_time_s"] > 0.0


def test_context_inflation_raises_tokens_per_call() -> None:
    observed_tokens: list[int] = []

    class _RecordingProvider(Provider):
        def try_acquire(self, now: float, n_tokens: int):
            observed_tokens.append(n_tokens)
            return super().try_acquire(now, n_tokens)

    cfg = Config(
        rpm_limit=60,  # 1 req/s, capacity=1
        tpm_limit=1_000_000,
        calls_per_task=2,
        base_context_tokens=500,
        context_tokens_per_step=300,
        error_context_tokens=100,
        context_inflation=True,
        latency_base_s=0.6,
        latency_per_token_s=0.0,
        reject_latency_s=0.5,
    )
    env = simpy.Environment()
    provider = _RecordingProvider(cfg)
    # Drain initial bucket so first attempt at t=0 is rejected, then t=0.5 is rejected, t=1.0 succeeds
    provider.try_acquire(0.0, 100)
    observed_tokens.clear()

    env.process(run_task(env, cfg, provider, Naive()))
    env.run()

    # Step 1: 500 (rejected), 600 (rejected), 700 (accepted) -> Step 2: 500 + 300 + 2*100 = 1000
    assert observed_tokens[0] == 500
    assert observed_tokens[1] == 600
    assert observed_tokens[-1] > 800


def test_failed_costs_quota_creates_debt() -> None:
    cfg = Config(rpm_limit=60, tpm_limit=60_000, failed_costs_quota=True)
    provider = Provider(cfg)

    assert provider.try_acquire(0.0, 600).accepted is True
    assert provider.try_acquire(0.0, 600).accepted is False
    assert provider.req_tokens == -1.0
    assert provider.tok_tokens < 0.0


def test_cli_toggle_flags_wire_to_config(tmp_path: Path) -> None:
    out_json = tmp_path / "toggles.json"
    rc = run_main(
        [
            "--policy",
            "no_retry",
            "--failed-costs-quota",
            "--context-inflation",
            "--key-cooldown",
            "--no-burst",
            "--out",
            str(out_json),
        ]
    )
    assert rc == 0
    data = json.loads(out_json.read_text(encoding="utf-8"))
    cfg = data["config"]
    assert cfg["failed_costs_quota"] is True
    assert cfg["context_inflation"] is True
    assert cfg["key_cooldown"] is True
    assert cfg["burst_enabled"] is False


def test_e2_all_on_config_enables_all_three_toggles() -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("run_e2", "experiments/run_e2.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    by_name = dict(mod.CONFIGS)
    assert by_name["all_on"] == {
        "failed_costs_quota": True,
        "context_inflation": True,
        "key_cooldown": True,
    }
