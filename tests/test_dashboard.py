"""Tests for the live run status and the dashboard API."""

import csv
import json
import time
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from dashboard.server import app as app_module
from dashboard.server import live as live_module
from dashboard.server.live import LiveRun, live_config
from tippingpoint.config import Config
from tippingpoint.engine import run_simulation

# Engine seconds a live run simulates before its visible clock starts.
WARMUP_S = 120

TICK_FIELDS = {
    "type",
    "mode",
    "t",
    "goodput",
    "baseline",
    "goodput_ratio",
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
    """Step to a time on the visible clock."""
    return [run.step() for _ in range(until_s - (run.now - WARMUP_S))]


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

    run.inject_burst(settings["burst_fraction"], settings["burst_duration_s"])
    assert _steps(run, 60)[-1]["status"] == "stuck"


def test_new_run_starts_at_zero_with_a_baseline() -> None:
    run = LiveRun(live_config())
    tick = run.tick()
    assert (tick["t"], tick["status"], tick["events"]) == (0, "ready", [])
    assert tick["baseline"] > 0
    assert run.describe()["duration_s"] == live_module.LIVE_DURATION_S


def test_live_goodput_and_metastable_flag_match_batch() -> None:
    run = LiveRun(live_config())
    run.inject_burst(0.2, 30.0)
    ticks = [run.tick(), *_steps(run, 480)]

    batch = run_simulation(Config(failed_costs_quota=True))
    assert batch["summary"]["metastable"] is True
    assert [t["goodput"] for t in ticks] == batch["series"]["rolling_goodput"][119:]
    assert ticks[-1]["baseline"] == batch["summary"]["baseline_goodput"]

    # Burst ends at 30 s.
    confirmed = [tick["t"] for tick in ticks if tick["metastable_confirmed"]]
    assert confirmed == list(range(330, 481))
    assert _event_types(ticks) == ["burst_start", "burst_end"]
    capacity = [tick["capacity"] for tick in ticks]
    assert capacity[1:32] == [20.0] * 30 + [100.0]


def test_live_status_thresholds(monkeypatch: pytest.MonkeyPatch) -> None:
    """D33, driven with made-up goodput so each boundary is exact."""
    run = LiveRun(live_config())

    def status_at(t: int, ratio: float) -> str:
        run.now = WARMUP_S + t
        monkeypatch.setattr(run, "_goodput_ratio", lambda: ratio)
        run._update_status()
        return run._status

    assert status_at(1, 0.4) == "healthy"  # no burst yet
    run.now = WARMUP_S + 10
    run.inject_burst(0.2, 10.0)  # ends at 20
    assert status_at(11, 0.9) == "healthy"
    assert status_at(12, 0.89) == "degraded"
    assert status_at(15, 0.49) == "degraded"
    assert status_at(49, 0.49) == "degraded"
    assert status_at(50, 0.49) == "stuck"
    assert status_at(51, 0.5) == "degraded"  # climbing back, not healthy yet
    assert status_at(52, 0.49) == "stuck"
    assert status_at(53, 0.9) == "healthy"
    assert status_at(54, 0.8) == "healthy"  # noise: long after the burst
    assert status_at(55, 0.49) == "stuck"


def test_healthy_run_does_not_flicker() -> None:
    run = LiveRun(live_config())
    assert {tick["status"] for tick in _steps(run, 480)} == {"healthy"}


def test_live_recovery_time_matches_batch() -> None:
    """The research definition keeps its own 10 s rule, apart from the status."""
    run = _run_without_quota_effect()
    run.inject_burst(0.2, 30.0)
    while not run._recovered:
        tick = run.step()

    batch = run_simulation(Config())
    assert tick["seconds_since_burst_end"] == batch["summary"]["recovery_time_s"]
    assert not any(t["metastable_confirmed"] for t in _steps(run, 480))


def test_policy_switch_rescues_stuck_run_and_is_reported() -> None:
    run = LiveRun(live_config())
    run.inject_burst(0.2, 10.0)
    assert _steps(run, 60)[-1]["status"] == "stuck"
    run.set_policy("retry_budget")
    ticks = _steps(run, 160)
    assert ticks[-1]["status"] == "healthy"
    assert _event_types(ticks) == ["policy_switch"]


def test_burst_while_stuck_keeps_the_healthy_baseline() -> None:
    run = LiveRun(live_config())
    run.inject_burst(0.2, 30.0)
    baseline = _steps(run, 340)[-1]["baseline"]
    run.inject_burst(0.2, 30.0)
    ticks = _steps(run, 400)
    assert ticks[-1]["baseline"] == baseline
    # The 30 s count restarts when the second burst ends at 370 s.
    assert [t["status"] for t in ticks[-2:]] == ["degraded", "stuck"]


def test_cooldown_trigger_is_reported() -> None:
    run = LiveRun(live_config())
    run.set_toggle("key_cooldown", True)
    run.inject_burst(0.2, 30.0)
    assert "cooldown_trigger" in _event_types(_steps(run, 40))


def _replies(ws: Any) -> list[dict[str, Any]]:
    """Send a bad message and list everything that arrives before its error."""
    ws.send_text("not json")
    messages = []
    while (message := ws.receive_json())["type"] != "error":
        messages.append(message)
    return messages


def _read_until(
    ws: Any, done: Callable[[dict[str, Any]], bool]
) -> list[dict[str, Any]]:
    messages = [ws.receive_json()]
    while not done(messages[-1]):
        messages.append(ws.receive_json())
    return messages


def _times(messages: list[dict[str, Any]]) -> list[int]:
    return [m["t"] for m in messages if m["type"] == "tick"]


def _modes(messages: list[dict[str, Any]]) -> list[str]:
    """Modes as reported by the answers to commands."""
    return [m["mode"] for m in messages if m["type"] in ("start", "state")]


def test_websocket_inject_burst_reaches_stuck(client: TestClient) -> None:
    with client.websocket_connect("/ws/live") as ws:
        start = ws.receive_json()
        assert (start["type"], start["mode"], start["speed"]) == ("start", "ready", 5)
        assert start["tick"]["t"] == 0

        # A burst set up before the start applies at 00:00.
        ws.send_json(
            {
                "type": "inject_burst",
                "fraction": start["burst_fraction"],
                "duration": start["burst_duration_s"],
            }
        )
        assert _times(_replies(ws)) == []
        ws.send_json({"type": "set_speed", "speed": 20})
        ws.send_json({"type": "play"})
        assert [ws.receive_json()["mode"] for _ in range(2)] == ["ready", "running"]

        statuses = []
        while "stuck" not in statuses:
            tick = ws.receive_json()
            assert set(tick) == TICK_FIELDS
            statuses.append(tick["status"])
            assert tick["t"] < start["duration_s"]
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


def test_websocket_sends_no_ticks_while_paused(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app_module, "TICK_S", 0.5)  # ten ticks a second at 5x
    with client.websocket_connect("/ws/live") as ws:
        ws.receive_json()
        time.sleep(1)
        assert _replies(ws) == []  # ready: nothing runs before play

        ws.send_json({"type": "play"})
        assert ws.receive_json()["mode"] == "running"
        assert ws.receive_json()["t"] == 1
        ws.send_json({"type": "pause"})
        assert _modes(_replies(ws)) == ["paused"]
        time.sleep(1)
        assert _replies(ws) == []


@pytest.mark.parametrize("paused", [True, False])
def test_websocket_reset_goes_to_ready_and_never_plays(
    client: TestClient, paused: bool
) -> None:
    with client.websocket_connect("/ws/live") as ws:
        ws.receive_json()
        ws.send_json({"type": "set_policy", "name": "retry_budget"})
        ws.send_json({"type": "set_speed", "speed": 20})
        ws.send_json({"type": "play"})
        while ws.receive_json()["type"] != "tick":
            pass
        if paused:
            ws.send_json({"type": "pause"})
        ws.send_json({"type": "reset", "seed": 7})
        start = _replies(ws)[-1]
        assert (start["type"], start["mode"]) == ("start", "ready")
        assert (start["tick"]["t"], start["tick"]["status"]) == (0, "ready")
        assert (start["seed"], start["policy"]) == (7, "retry_budget")
        assert start["speed"] == 20

        time.sleep(0.2)  # forty ticks at this speed, if it were running
        assert _replies(ws) == []


def test_websocket_step_advances_exactly_n_seconds(client: TestClient) -> None:
    with client.websocket_connect("/ws/live") as ws:
        ws.receive_json()
        now = 0
        for seconds in (1, 5, 30):
            ws.send_json({"type": "step", "seconds": seconds})
            end = now + seconds
            messages = _read_until(ws, lambda m: m["t"] == end)
            assert _times(messages) == list(range(now + 1, end + 1))
            assert _modes(messages) == ["paused"]
            assert _replies(ws) == []
            now = end


def test_websocket_step_while_running_pauses_first(client: TestClient) -> None:
    with client.websocket_connect("/ws/live") as ws:
        ws.receive_json()
        ws.send_json({"type": "play"})
        ws.send_json({"type": "step", "seconds": 5})
        paused = _read_until(ws, lambda m: m["mode"] == "paused")[-1]
        end = paused["t"] + 5
        assert len(_times(_read_until(ws, lambda m: m["t"] == end))) == 5
        time.sleep(0.1)
        assert _replies(ws) == []


def test_websocket_run_finishes_and_only_reset_leaves_that_state(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live_module, "LIVE_DURATION_S", 313.0)
    with client.websocket_connect("/ws/live") as ws:
        ws.receive_json()
        for _ in range(11):
            ws.send_json({"type": "step", "seconds": 30})
        messages = _read_until(ws, lambda m: m["mode"] == "finished")
        assert _times(messages) == list(range(1, 314))

        ws.send_json({"type": "play"})
        ws.send_json({"type": "pause"})
        ws.send_json({"type": "step", "seconds": 1})
        messages = _replies(ws)
        assert (_times(messages), _modes(messages)) == ([], ["finished"] * 3)
        ws.send_json({"type": "reset", "seed": 1})
        assert _modes(_replies(ws)) == ["ready"]


@pytest.mark.parametrize("command", ["pause", "play", "reset"])
def test_websocket_command_interrupts_a_long_step(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    """D36: a storm makes each second slow, and a step used to block every command."""
    step = LiveRun.step

    def slow_step(run: LiveRun) -> dict[str, Any]:
        time.sleep(0.05)
        return step(run)

    monkeypatch.setattr(LiveRun, "step", slow_step)
    with client.websocket_connect("/ws/live") as ws:
        ws.receive_json()
        ws.send_json({"type": "step", "seconds": 30})
        _read_until(ws, lambda m: m["t"] == 3)
        ws.send_json({"type": command, **({"seed": 1} if command == "reset" else {})})
        reply = _read_until(ws, lambda m: m["type"] != "tick")[-1]
        assert reply["t"] < 10
        assert reply["mode"] == {"pause": "paused", "play": "running"}.get(
            command, "ready"
        )
        if command != "play":
            assert _replies(ws) == []


def test_websocket_every_message_has_mode_and_time_and_sync_answers(
    client: TestClient,
) -> None:
    with client.websocket_connect("/ws/live") as ws:
        messages = [ws.receive_json()]
        ws.send_json({"type": "step", "seconds": 1})
        messages += _read_until(ws, lambda m: m["type"] == "tick")
        ws.send_json({"type": "sync"})
        messages.append(ws.receive_json())
        assert messages[-1]["type"] == "state"
        ws.send_text("not json")
        messages.append(ws.receive_json())
        assert {m["type"] for m in messages} == {"start", "state", "tick", "error"}
        assert all({"mode", "t"} <= set(m) for m in messages)
        assert (messages[-1]["mode"], messages[-1]["t"]) == ("paused", 1)


def test_websocket_reports_a_burst_that_waits_for_the_next_second(
    client: TestClient,
) -> None:
    with client.websocket_connect("/ws/live") as ws:
        assert ws.receive_json()["burst_pending"] is False
        ws.send_json({"type": "inject_burst", "fraction": 0.2, "duration": 30})
        assert ws.receive_json()["burst_pending"] is True
        ws.send_json({"type": "step", "seconds": 1})
        tick = _read_until(ws, lambda m: m["type"] == "tick")[-1]
        assert _event_types([tick]) == ["burst_start"]
        ws.send_json({"type": "sync"})
        assert ws.receive_json()["burst_pending"] is False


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
        {"seed": 1, "policy_switch_at": [210, "nope"]},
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


def test_health_endpoint(client: TestClient) -> None:
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_sessions_are_isolated_between_visitors(client: TestClient) -> None:
    with client.websocket_connect("/ws/live") as ws1, client.websocket_connect("/ws/live") as ws2:
        s1 = ws1.receive_json()
        s2 = ws2.receive_json()
        assert s1["policy"] == "sdk_default"
        assert s2["policy"] == "sdk_default"

        ws1.send_json({"type": "set_policy", "name": "retry_budget"})
        u1 = ws1.receive_json()
        assert u1["policy"] == "retry_budget"

        ws2.send_json({"type": "sync"})
        u2 = ws2.receive_json()
        assert u2["policy"] == "sdk_default"


def test_session_cap_rejects_excess_connections(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import dashboard.server.app as server_app

    monkeypatch.setattr(server_app, "MAX_SESSIONS", 1)
    with client.websocket_connect("/ws/live") as ws1:
        ws1.receive_json()
        with client.websocket_connect("/ws/live") as ws2:
            msg = ws2.receive_json()
            assert msg["type"] == "error"
            assert msg["message"] == "The lab is busy, try again in a minute"

