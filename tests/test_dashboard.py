"""Tests for the live run status and the dashboard API."""

import csv
import json
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from dashboard.server import app as app_module
from dashboard.server import live as live_module
from dashboard.server.live import LiveRun, live_config
from tippingpoint.config import Config
from tippingpoint.engine import run_simulation

TICK_FIELDS = {
    "type",
    "t",
    "goodput",
    "baseline",
    "requests_sent",
    "requests_accepted",
    "requests_rejected",
    "capacity",
    "rate_429",
    "amplification",
    "wasted_request_share",
    "status",
    "metastable_confirmed",
    "seconds_since_burst_end",
    "events",
}


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(app_module, "TICK_S", 0.1)
    return TestClient(app_module.app)


def _steps(run: LiveRun, until_s: int) -> list[dict[str, Any]]:
    return [run.step() for _ in range(until_s - run.now)]


def _event_types(ticks: list[dict[str, Any]]) -> list[str]:
    return [e["type"] for tick in ticks for e in tick["events"]]


def _run_without_quota_effect() -> LiveRun:
    run = LiveRun(live_config())
    run.set_toggle("failed_costs_quota", False)
    return run


def test_live_defaults_get_stuck_within_a_minute() -> None:
    run = LiveRun(live_config())
    settings = run.describe()
    assert settings["policy"] == "sdk_default"
    assert settings["toggles"] == {
        "failed_costs_quota": True,
        "key_cooldown": False,
        "context_inflation": False,
    }
    assert (settings["burst_fraction"], settings["burst_duration_s"]) == (0.2, 10.0)

    _steps(run, 120)
    run.inject_burst(settings["burst_fraction"], settings["burst_duration_s"])
    assert _steps(run, 180)[-1]["status"] == "stuck"


def test_live_goodput_and_metastable_flag_match_batch() -> None:
    run = LiveRun(live_config())
    ticks = _steps(run, 120)
    run.inject_burst(0.2, 30.0)
    ticks += _steps(run, 600)

    batch = run_simulation(Config(failed_costs_quota=True))
    assert batch["summary"]["metastable"] is True
    assert [t["goodput"] for t in ticks] == batch["series"]["rolling_goodput"]
    assert ticks[-1]["baseline"] == batch["summary"]["baseline_goodput"]

    # Burst ends at 150 s; bucket t ends at t + 1.
    confirmed = [tick["t"] for tick in ticks if tick["metastable_confirmed"]]
    assert confirmed == list(range(449, 600))
    assert _event_types(ticks) == ["burst_start", "burst_end"]
    capacity = [tick["capacity"] for tick in ticks]
    assert capacity[119:151] == [100.0] + [20.0] * 30 + [100.0]


def test_live_status_thresholds() -> None:
    """D28, driven with made-up goodput so each boundary is exact."""
    run = LiveRun(live_config())
    _steps(run, 120)
    run._baseline = 10.0

    def status_at(now: int, goodput: float) -> str:
        run.now = now
        run._update_status(goodput)
        return run._status

    assert status_at(121, 8.9) == "healthy"  # noise: no burst yet
    run.now = 130
    run.inject_burst(0.2, 10.0)  # ends at 140
    run._baseline = 10.0  # injecting measured it again
    assert status_at(131, 9.0) == "healthy"
    assert status_at(132, 8.9) == "degraded"
    assert status_at(135, 4.9) == "degraded"
    assert status_at(169, 4.9) == "degraded"
    assert status_at(170, 4.9) == "stuck"
    assert status_at(171, 5.0) == "degraded"  # climbing back, not healthy yet
    assert status_at(172, 4.9) == "degraded"  # the 30 s start again
    assert status_at(202, 4.9) == "stuck"
    assert status_at(203, 9.0) == "healthy"
    assert status_at(204, 8.0) == "healthy"  # noise: long after the burst
    assert status_at(205, 4.9) == "degraded"


def test_healthy_run_does_not_flicker() -> None:
    run = LiveRun(live_config())
    assert {tick["status"] for tick in _steps(run, 600)} == {"healthy"}


def test_live_recovery_time_matches_batch() -> None:
    run = _run_without_quota_effect()
    _steps(run, 120)
    run.inject_burst(0.2, 30.0)
    ticks = _steps(run, 600)

    batch = run_simulation(Config())
    down = next(i for i, t in enumerate(ticks) if t["status"] == "degraded")
    recovered = next(t for t in ticks[down:] if t["status"] == "healthy")
    assert recovered["seconds_since_burst_end"] == batch["summary"]["recovery_time_s"]
    assert not any(t["metastable_confirmed"] for t in ticks)


def test_policy_switch_rescues_stuck_run_and_is_reported() -> None:
    run = LiveRun(live_config())
    _steps(run, 120)
    run.inject_burst(0.2, 10.0)
    assert _steps(run, 180)[-1]["status"] == "stuck"
    run.set_policy("retry_budget")
    ticks = _steps(run, 280)
    assert ticks[-1]["status"] == "healthy"
    assert _event_types(ticks) == ["policy_switch"]


def test_burst_while_stuck_keeps_the_healthy_baseline() -> None:
    run = LiveRun(live_config())
    _steps(run, 120)
    run.inject_burst(0.2, 30.0)
    baseline = _steps(run, 460)[-1]["baseline"]
    run.inject_burst(0.2, 30.0)
    ticks = _steps(run, 520)
    assert ticks[-1]["baseline"] == baseline
    # The 30 s count restarts when the second burst ends at 490 s.
    assert [t["status"] for t in ticks[-2:]] == ["degraded", "stuck"]


def test_cooldown_trigger_is_reported() -> None:
    run = LiveRun(live_config())
    run.set_toggle("key_cooldown", True)
    _steps(run, 120)
    run.inject_burst(0.2, 30.0)
    assert "cooldown_trigger" in _event_types(_steps(run, 160))


def test_websocket_inject_burst_reaches_stuck(client: TestClient) -> None:
    with client.websocket_connect("/ws/live") as ws:
        start = ws.receive_json()
        assert start["type"] == "start"

        ws.send_json({"type": "set_speed", "speed": 20})
        ws.send_json(
            {
                "type": "inject_burst",
                "fraction": start["burst_fraction"],
                "duration": start["burst_duration_s"],
            }
        )

        statuses = []
        while "stuck" not in statuses:
            tick = ws.receive_json()
            assert set(tick) == TICK_FIELDS
            statuses.append(tick["status"])
            assert tick["t"] < start["duration_s"] - 1
        assert "degraded" in statuses


def test_websocket_reports_bad_messages_and_keeps_running(client: TestClient) -> None:
    def next_error(ws: Any) -> str:
        while (message := ws.receive_json())["type"] != "error":
            pass
        return message["message"]

    with client.websocket_connect("/ws/live") as ws:
        for bad in (
            "not json",
            '{"type": "set_speed", "speed": 3}',
            '{"type": "set_policy", "name": "nope"}',
            '{"type": "inject_burst", "fraction": 2, "duration": 30}',
        ):
            ws.send_text(bad)
            assert next_error(ws)
        ws.send_json({"type": "inject_burst", "fraction": 0.2, "duration": 30})
        ws.send_json({"type": "inject_burst", "fraction": 0.2, "duration": 30})
        assert "overlaps" in next_error(ws)


def test_websocket_reset_restarts_with_seed_and_keeps_controls(
    client: TestClient,
) -> None:
    with client.websocket_connect("/ws/live") as ws:
        start = ws.receive_json()
        assert start["type"] == "start"
        assert start["speed"] == 5
        ws.send_json({"type": "set_policy", "name": "retry_budget"})
        ws.send_json({"type": "set_speed", "speed": 20})
        ws.send_json({"type": "reset", "seed": 7})
        while (message := ws.receive_json())["type"] != "start":
            pass
        assert message["seed"] == 7
        assert message["policy"] == "retry_budget"
        assert message["speed"] == 20
        assert ws.receive_json()["t"] == 0


def test_websocket_step_advances_a_paused_run_by_exactly_that_much(
    client: TestClient,
) -> None:
    def ticks_until_error(ws: Any) -> list[int]:
        """Send a bad message and list the ticks that arrive before its reply."""
        ws.send_text("not json")
        ticks = []
        while (message := ws.receive_json())["type"] == "tick":
            ticks.append(message["t"])
        assert message["type"] == "error"
        return ticks

    with client.websocket_connect("/ws/live") as ws:
        assert ws.receive_json()["type"] == "start"
        ws.send_json({"type": "set_speed", "speed": 20})
        ws.send_json({"type": "set_paused", "paused": True})
        last = ticks_until_error(ws)[-1]

        time.sleep(0.05)  # ten ticks at this speed, if it were running
        assert ticks_until_error(ws) == []
        ws.send_json({"type": "step", "seconds": 1})
        assert ticks_until_error(ws) == [last + 1]
        ws.send_json({"type": "step", "seconds": 5})
        assert ticks_until_error(ws) == list(range(last + 2, last + 7))

        ws.send_json({"type": "set_paused", "paused": False})
        assert ws.receive_json()["t"] == last + 7


def test_websocket_step_stops_at_the_end_of_the_run(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app_module, "TICK_S", 100.0)  # only steps advance the run
    monkeypatch.setattr(live_module, "LIVE_DURATION_S", 433.0)
    with client.websocket_connect("/ws/live") as ws:
        for _ in range(63):
            ws.send_json({"type": "step", "seconds": 5})
        messages = []
        while (message := ws.receive_json())["type"] != "end":
            messages.append(message)
        assert messages[-1]["t"] == 432
        ws.send_text("not json")
        assert ws.receive_json()["type"] == "error"


def test_replay_matches_batch_run(client: TestClient) -> None:
    body = {
        "seed": 3,
        "policy": "sdk_default",
        "burst_capacity_fraction": 0.3,
        "burst_duration_s": 5.0,
        "failed_costs_quota": True,
    }
    response = client.post("/api/replay", json=body)
    assert response.status_code == 200
    batch = json.loads(json.dumps(run_simulation(Config(**body))))
    assert response.json() == batch


def test_replay_reproduces_a_committed_heatmap_row(client: TestClient) -> None:
    with open("results/E2_fcq.csv", newline="", encoding="utf-8") as f:
        row = next(csv.DictReader(f))
    body = {
        "seed": int(row["seed"]),
        "burst_capacity_fraction": float(row["burst_capacity_fraction"]),
        "burst_duration_s": float(row["burst_duration_s"]),
        "failed_costs_quota": True,
    }
    summary = client.post("/api/replay", json=body).json()["summary"]
    assert summary["tasks_completed"] == int(row["tasks_completed"])
    assert summary["requests_sent"] == int(row["requests_sent"])
    assert summary["final_goodput_ratio"] == float(row["final_goodput_ratio"])


@pytest.mark.parametrize(
    "body",
    [
        {"seed": 1, "policy": "nope"},
        {"seed": 1, "burst_duration_s": 400},
        {"seed": 1, "unknown_field": 1},
        {"seed": -1},
    ],
)
def test_replay_rejects_bad_config(client: TestClient, body: dict[str, Any]) -> None:
    assert client.post("/api/replay", json=body).status_code == 422


def test_results_endpoint_serves_json_and_csv(client: TestClient) -> None:
    assert client.get("/api/results/E1_stuck").json()["summary"]["metastable"] is True
    rows = client.get("/api/results/E4").json()
    assert rows[0]["policy"] == "sdk_default"
    assert rows[0]["median_recovery_time_s"] is None
    assert isinstance(rows[0]["fraction_metastable"], float)


@pytest.mark.parametrize("result_id", ["nope", "..%2Fpyproject", "..%5CCLAUDE"])
def test_results_endpoint_only_serves_result_files(
    client: TestClient, result_id: str
) -> None:
    assert client.get(f"/api/results/{result_id}").status_code == 404
