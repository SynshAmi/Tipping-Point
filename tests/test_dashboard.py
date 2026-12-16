"""Tests for the live run status and the dashboard API."""

import csv
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from dashboard.server import app as app_module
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
    "rate_429",
    "amplification",
    "wasted_request_share",
    "status",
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


def test_live_status_matches_batch_definitions() -> None:
    run = LiveRun(live_config())
    run.set_toggle("failed_costs_quota", True)
    ticks = _steps(run, 120)
    run.inject_burst(0.2, 30.0)
    ticks += _steps(run, 600)

    batch = run_simulation(Config(failed_costs_quota=True))
    assert batch["summary"]["metastable"] is True
    assert [t["goodput"] for t in ticks] == batch["series"]["rolling_goodput"]
    assert ticks[-1]["baseline"] == batch["summary"]["baseline_goodput"]

    statuses = {tick["t"]: tick["status"] for tick in ticks}
    assert statuses[119] == "healthy"
    assert statuses[120] == "degraded"
    # Burst ends at 150 s; stuck once 300 s have passed, at the end of bucket 449.
    assert statuses[448] == "degraded"
    assert statuses[449] == "stuck"
    assert _event_types(ticks) == ["burst_start", "burst_end"]


def test_live_recovery_time_matches_batch() -> None:
    run = LiveRun(live_config())
    _steps(run, 120)
    run.inject_burst(0.2, 30.0)
    ticks = _steps(run, 600)

    batch = run_simulation(Config())
    recovered = next(t for t in ticks if t["status"] == "healthy")
    assert recovered["seconds_since_burst_end"] == batch["summary"]["recovery_time_s"]


def test_policy_switch_rescues_stuck_run_and_is_reported() -> None:
    run = LiveRun(live_config())
    run.set_toggle("failed_costs_quota", True)
    _steps(run, 120)
    run.inject_burst(0.2, 30.0)
    assert _steps(run, 460)[-1]["status"] == "stuck"
    run.set_policy("retry_budget")
    ticks = _steps(run, 560)
    assert ticks[-1]["status"] == "healthy"
    assert _event_types(ticks) == ["policy_switch"]


def test_burst_while_stuck_keeps_the_healthy_baseline() -> None:
    run = LiveRun(live_config())
    run.set_toggle("failed_costs_quota", True)
    _steps(run, 120)
    run.inject_burst(0.2, 30.0)
    baseline = _steps(run, 460)[-1]["baseline"]
    run.inject_burst(0.2, 30.0)
    last = _steps(run, 520)[-1]
    assert last["baseline"] == baseline
    assert last["status"] == "degraded"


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
        assert start["toggles"]["failed_costs_quota"] is False

        ws.send_json({"type": "set_speed", "speed": 20})
        ws.send_json({"type": "set_toggle", "name": "failed_costs_quota", "value": True})
        ws.send_json({"type": "inject_burst", "fraction": 0.2, "duration": 30})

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
        assert ws.receive_json()["type"] == "start"
        ws.send_json({"type": "set_policy", "name": "retry_budget"})
        ws.send_json({"type": "reset", "seed": 7})
        while (message := ws.receive_json())["type"] != "start":
            pass
        assert message["seed"] == 7
        assert message["policy"] == "retry_budget"
        assert ws.receive_json()["t"] == 0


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
