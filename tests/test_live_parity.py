"""The live path must produce the same numbers as the batch engine (6.3h)."""

import csv
from typing import Any

import pytest
from fastapi.testclient import TestClient

from dashboard.server import app as app_module
from dashboard.server.live import LiveRun
from experiments.run_e4b import run_rescue
from tippingpoint.config import Config
from tippingpoint.engine import Simulation, run_simulation

FCQ = {"failed_costs_quota": True}
# Engine time at which the visible clock starts.
START_S = 120
END_S = 600


def _live_run(**settings: Any) -> LiveRun:
    """A live run as long as a batch run, so all series can be compared."""
    return LiveRun(Config(burst_enabled=False, **FCQ, **settings))


def _step_to(run: LiveRun, time_s: int) -> list[dict[str, Any]]:
    """Step to an engine time."""
    return [run.step() for _ in range(time_s - run.now)]


@pytest.mark.parametrize("policy", ["sdk_default", "retry_budget"])
@pytest.mark.parametrize(("seed", "burst_s"), [(1, 121), (2, 145), (3, 200)])
def test_live_burst_matches_batch_burst(policy: str, seed: int, burst_s: int) -> None:
    run = _live_run(seed=seed, policy=policy)
    _step_to(run, burst_s)
    run.inject_burst(0.2, 30.0)
    _step_to(run, END_S)

    # A batch burst starts right after the baseline window.
    batch = Config(seed=seed, policy=policy, baseline_window_s=burst_s - 60, **FCQ)
    assert batch.burst_start_s == burst_s
    assert run._sim.result()["series"] == run_simulation(batch)["series"]


def _stuck_run_with_switch(policy: str, seed: int) -> tuple[LiveRun, list[dict]]:
    """E4b on the live path: burst at 00:00, switch 60 s after it ends."""
    run = _live_run(seed=seed)
    run.inject_burst(0.2, 30.0)
    _step_to(run, 210)
    run.set_policy(policy)
    return run, _step_to(run, END_S)


@pytest.mark.parametrize("seed", [1, 2, 3])
@pytest.mark.parametrize("policy", ["retry_budget", "admission_control"])
def test_live_swap_matches_batch_swap(policy: str, seed: int) -> None:
    run, _ = _stuck_run_with_switch(policy, seed)
    batch = run_simulation(Config(seed=seed, policy_switch_at=(210, policy), **FCQ))
    assert run._sim.result()["series"] == batch["series"]


def test_swap_reproduces_the_saved_e4b_row() -> None:
    with open("results/E4b.csv", newline="", encoding="utf-8") as f:
        saved = next(
            row
            for row in csv.DictReader(f)
            if (row["policy"], row["seed"]) == ("retry_budget", "1")
        )
    batch = run_rescue("retry_budget", 1)
    assert {k: "" if v is None else str(v) for k, v in batch.items()} == saved

    run, ticks = _stuck_run_with_switch("retry_budget", 1)
    baseline = ticks[0]["baseline"]
    recovery_t = next(t["t"] for t in ticks if t["goodput"] >= 0.9 * baseline)
    assert recovery_t - 90 == int(saved["time_to_recover_s"])
    last_120s = run._sim.metrics.tasks_completed[390:510]
    assert sum(last_120s) / 120 / baseline == pytest.approx(
        float(saved["goodput_ratio_last_120s"])
    )


# What every websocket test below does, in seconds on the visible clock.
CONTROLS = [
    (0, {"type": "inject_burst", "fraction": 0.2, "duration": 30}),
    (90, {"type": "set_toggle", "name": "key_cooldown", "value": True}),
    (150, {"type": "set_policy", "name": "retry_budget"}),
    (210, {"type": "set_toggle", "name": "failed_costs_quota", "value": False}),
]
LAST_S = 300


@pytest.fixture(scope="module")
def straight() -> dict[str, list[float]]:
    """The same controls on the engine, with nothing in between them."""
    sim = Simulation(
        Config(policy_switch_at=(START_S + 150, "retry_budget"), **FCQ)
    )
    sim.run_until(START_S + 90)
    sim.set_toggle("key_cooldown", True)
    sim.run_until(START_S + 210)
    sim.set_toggle("failed_costs_quota", False)
    sim.run_until(START_S + LAST_S)
    return sim.result()["series"]


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(app_module, "TICK_S", 0.0)
    return TestClient(app_module.app)


def _assert_equal(ticks: list[dict[str, Any]], series: dict[str, list]) -> None:
    assert [tick["t"] for tick in ticks] == list(range(1, LAST_S + 1))
    window = slice(START_S, START_S + LAST_S)
    assert [t["requests_sent"] for t in ticks] == series["requests_sent"][window]
    assert [t["requests_accepted"] for t in ticks] == (
        series["requests_succeeded"][window]
    )
    assert [t["requests_rejected"] for t in ticks] == (
        series["requests_rejected"][window]
    )
    assert [t["goodput"] for t in ticks] == series["rolling_goodput"][window]


def _step(ws: Any, ticks: list[dict[str, Any]], seconds: int) -> None:
    ws.send_json({"type": "step", "seconds": seconds})
    end = len(ticks) + seconds
    while len(ticks) < end:
        message = ws.receive_json()
        if message["type"] == "tick":
            ticks.append(message)


@pytest.mark.parametrize("seconds", [1, 5, 30])
def test_step_size_does_not_change_the_run(
    client: TestClient, straight: dict[str, list[float]], seconds: int
) -> None:
    controls = dict(CONTROLS)
    ticks: list[dict[str, Any]] = []
    with client.websocket_connect("/ws/live") as ws:
        while len(ticks) < LAST_S:
            if len(ticks) in controls:
                ws.send_json(controls[len(ticks)])
            _step(ws, ticks, seconds)
    _assert_equal(ticks, straight)


def test_pausing_and_resuming_does_not_change_the_run(
    client: TestClient, straight: dict[str, list[float]]
) -> None:
    """Play in short stretches; a pause lands wherever it lands, also inside a storm."""
    ticks: list[dict[str, Any]] = []
    pauses = 0
    with client.websocket_connect("/ws/live") as ws:
        ws.receive_json()
        for time_s, control in [*CONTROLS, (LAST_S, None)]:
            while len(ticks) < time_s - 10:
                ws.send_json({"type": "play"})
                ws.send_json({"type": "pause"})
                pauses += 1
                while (message := ws.receive_json())["mode"] != "paused":
                    if message["type"] == "tick":
                        ticks.append(message)
                # Too close to the next control to play without passing it.
                if len(ticks) < time_s - 10:
                    _step(ws, ticks, 1)
            while len(ticks) < time_s:
                _step(ws, ticks, 1)
            assert len(ticks) == time_s  # not played past the control
            if control:
                ws.send_json(control)
                assert ws.receive_json()["t"] == time_s
    assert pauses > 20
    _assert_equal(ticks, straight)


def _controlled_run() -> dict[str, Any]:
    """A live run that uses every control."""
    run = _live_run(seed=7, retry_after_jitter_s=2.0)
    run.inject_burst(0.2, 30.0)
    _step_to(run, 200)
    run.set_toggle("key_cooldown", True)
    run.set_policy("admission_control")
    _step_to(run, 300)
    run.set_toggle("context_inflation", True)
    run.set_policy("backoff_jitter")
    run.inject_burst(0.5, 10.0)
    _step_to(run, END_S)
    return run._sim.result()


def test_conservation_and_determinism_on_a_live_run() -> None:
    result = _controlled_run()
    s = result["summary"]
    assert min(s["tasks_shed"], s["tasks_failed"], s["requests_rejected"]) > 0
    assert s["tasks_arrived"] == (
        s["tasks_completed"] + s["tasks_failed"] + s["tasks_shed"] + s["tasks_in_flight"]
    )
    assert s["requests_sent"] == (
        s["requests_succeeded"] + s["requests_rejected"] + s["requests_in_flight"]
    )
    assert min(result["series"]["in_flight_tasks"]) >= 0
    assert min(result["series"]["in_flight_requests"]) >= 0
    assert _controlled_run() == result
