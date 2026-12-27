"""Generate and verify Python reference fixtures for browser Pyodide parity."""

import json
from pathlib import Path
from typing import Any

from dashboard.server.live import LIVE_DURATION_S, PROVIDER_PRESETS, LiveRun
from tippingpoint.config import Config
from tippingpoint.policies import SdkDefault

FIXTURE_PATH = (
    Path(__file__).parents[1] / "dashboard" / "web" / "e2e" / "fixtures" / "parity.json"
)
STEPS = 120

SCENARIOS: list[dict[str, Any]] = [
    {
        "name": "sdk_quota_stuck",
        "replay": {"seed": 1, "policy": "sdk_default", "failed_costs_quota": True, "burst_enabled": False},
        "burst_at": 10,
        "burst_fraction": 0.2,
        "burst_duration": 10.0,
        "switch_at": None,
        "switch_policy": None,
    },
    {
        "name": "sdk_context_recovers",
        "replay": {
            "seed": 2,
            "policy": "sdk_default",
            "failed_costs_quota": False,
            "context_inflation": True,
            "burst_enabled": False,
        },
        "burst_at": 10,
        "burst_fraction": 0.2,
        "burst_duration": 10.0,
        "switch_at": None,
        "switch_policy": None,
    },
    {
        "name": "cooldown_switch_rescue",
        "replay": {
            "seed": 3,
            "policy": "sdk_default",
            "failed_costs_quota": True,
            "key_cooldown": True,
            "burst_enabled": False,
        },
        "burst_at": 10,
        "burst_fraction": 0.2,
        "burst_duration": 10.0,
        "switch_at": 40,
        "switch_policy": "retry_budget",
    },
    {
        "name": "preset_openai_documented",
        "replay": {
            "seed": 4,
            "policy": "sdk_default",
            "limiter": "bucket",
            "bucket_capacity_s": 1.0,
            "reject_cost": "debit",
            "failed_costs_quota": True,
            "debt_floor_s": -60.0,
            "retry_after_s": 5.0,
            "burst_enabled": False,
        },
        "burst_at": 10,
        "burst_fraction": 0.1,
        "burst_duration": 2.0,
        "switch_at": None,
        "switch_policy": None,
    },
    {
        "name": "preset_groq_measured",
        "replay": {
            "seed": 4,
            "policy": "sdk_default",
            "limiter": "bucket",
            "bucket_capacity_s": 60.0,
            "reject_cost": "free",
            "failed_costs_quota": False,
            "debt_floor_s": 0.0,
            "retry_after_s": 6.0,
            "burst_enabled": False,
        },
        "burst_at": 10,
        "burst_fraction": 0.1,
        "burst_duration": 10.0,
        "switch_at": None,
        "switch_policy": None,
    },
    {
        "name": "preset_gemini_measured",
        "replay": {
            "seed": 4,
            "policy": "sdk_default",
            "limiter": "sliding",
            "window_s": 60.0,
            "reject_cost": "free",
            "failed_costs_quota": False,
            "debt_floor_s": 0.0,
            "retry_after_s": None,
            "burst_enabled": False,
        },
        "burst_at": 10,
        "burst_fraction": 0.1,
        "burst_duration": 10.0,
        "switch_at": None,
        "switch_policy": None,
    },
]


def _run_scenario(sc: dict[str, Any]) -> list[dict[str, Any]]:
    cfg = Config(
        **sc["replay"],
        total_duration_s=Config().burst_start_s + LIVE_DURATION_S,
    )
    run = LiveRun(cfg)
    ticks = [run.tick()]
    for sec in range(1, STEPS + 1):
        if sec - 1 == sc["burst_at"]:
            run.inject_burst(sc["burst_fraction"], sc["burst_duration"])
        if sc["switch_at"] is not None and sec - 1 == sc["switch_at"]:
            run.set_policy(sc["switch_policy"])
        ticks.append(run.step())
    return ticks


def test_generate_and_verify_parity_fixtures() -> None:
    out = []
    for sc in SCENARIOS:
        ticks = _run_scenario(sc)
        assert len(ticks) == STEPS + 1
        assert ticks[0]["t"] == 0
        assert ticks[-1]["t"] == STEPS
        out.append({**sc, "ticks": ticks})

    FIXTURE_PATH.parent.mkdir(parents=True, exist_ok=True)
    FIXTURE_PATH.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    assert FIXTURE_PATH.exists()


def test_gemini_preset_uses_the_sdk_fallback_delays() -> None:
    preset = PROVIDER_PRESETS["gemini-measured"]
    replay = next(sc for sc in SCENARIOS if sc["name"] == "preset_gemini_measured")["replay"]
    assert {k: replay[k] for k in preset} == preset
    policy = SdkDefault()
    delays = [policy.next_delay(n, 0.0, preset["retry_after_s"]) for n in (1, 2)]
    assert delays == [0.5, 1.0]
