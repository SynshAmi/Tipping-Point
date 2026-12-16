"""Tests for the Findings page: its numbers, its claims and its replays."""

import csv
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from dashboard.server.app import app
from dashboard.server.findings import findings
from tippingpoint.config import Config
from tippingpoint.engine import run_simulation

FINDINGS = findings()
RETRYING = {"naive", "sdk_default", "backoff_jitter"}
RESCUE = FINDINGS["policies"]["replay"]
# End of a batch run on the visible clock.
BATCH_END_S = 480


def _cells(section: str, **position: Any) -> list[dict[str, Any]]:
    cells = FINDINGS[section]["cells"]
    return [c for c in cells if position.items() <= c.items()]


def _shares(section: str, **position: Any) -> list[float]:
    return [c["stuck"] / c["runs"] for c in _cells(section, **position)]


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def _open(client: TestClient, replay: Any) -> Any:
    return client.websocket_connect(
        "/ws/live", params={"replay": json.dumps(replay)}
    )


def _step(ws: Any, seconds: int) -> list[dict[str, Any]]:
    """Simulate a multiple of 30 s and return every message."""
    messages = []
    for _ in range(seconds // 30):
        ws.send_json({"type": "step", "seconds": 30})
        ticks = 0
        while ticks < 30:
            messages.append(ws.receive_json())
            ticks += messages[-1]["type"] == "tick"
    return messages


def _sync(ws: Any) -> dict[str, Any]:
    """Return the state, after anything that was still on its way."""
    ws.send_json({"type": "sync"})
    state = ws.receive_json()
    while state["type"] != "state":
        state = ws.receive_json()
    return state


def test_endpoint_serves_the_findings(client: TestClient) -> None:
    served = client.get("/api/findings").json()
    assert served == json.loads(json.dumps(FINDINGS))


@pytest.mark.parametrize(
    ("section", "result_id"), [("tipping", "E2_fcq"), ("boundary", "E2b")]
)
def test_heatmap_counts_add_up_to_the_csv(section: str, result_id: str) -> None:
    with open(f"results/{result_id}.csv", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    cells = _cells(section)
    assert sum(c["runs"] for c in cells) == len(rows)
    assert sum(c["stuck"] for c in cells) == sum(r["metastable"] == "True" for r in rows)
    assert {c["runs"] for c in cells} == {len(FINDINGS[section]["seeds"])}


def test_headline_claims_hold_in_the_data() -> None:
    # 01: retries alone never, the quota every time, a cooldown most of the time
    assert len(_cells("isolation", effect="none")) == 4
    assert not any(_shares("isolation", effect="none"))
    assert not any(_shares("isolation", effect="context_inflation"))
    for policy in RETRYING:
        quota = _shares("isolation", effect="failed_costs_quota", policy=policy)
        cooldown = _shares("isolation", effect="key_cooldown", policy=policy)
        assert quota == [1.0]
        assert cooldown[0] > 0.5
    assert not any(_shares("isolation", policy="no_retry"))

    # 02: two seconds were enough at 10% capacity, and never at 40% or more
    two_seconds = _cells("tipping", burst_duration_s=2.0)
    for cell in two_seconds:
        fraction = cell["burst_capacity_fraction"]
        if fraction == 0.1:
            assert cell["stuck"] == cell["runs"]
        if fraction >= 0.4:
            assert cell["stuck"] == 0

    # 03: the simple formula never misses a stuck cell, the fluid model never
    # expects one that recovered
    for cell in _cells("boundary"):
        mostly_stuck = 2 * cell["stuck"] > cell["runs"]
        assert cell["simple_formula"] or not mostly_stuck
        assert mostly_stuck or not cell["fluid_model"]

    # 04
    for policy in ("retry_budget", "circuit_breaker"):
        assert _shares("policies", policy=policy) == [0.0, 0.0]
    assert _shares("policies", policy="admission_control", test="prevent") == [0.0]
    assert _shares("policies", policy="admission_control", test="rescue") == [1.0]


@pytest.mark.parametrize("section", ["isolation", "tipping", "boundary"])
def test_featured_replay_ends_like_its_cell(client: TestClient, section: str) -> None:
    """The run in the Lab gives the verdict of the batch run behind the figure."""
    replay = FINDINGS[section]["replay"]
    batch = run_simulation(Config(**replay))["summary"]["metastable"]
    cell = next(c for c in _cells(section) if c["replay"] == replay)
    assert (2 * cell["stuck"] > cell["runs"]) is batch

    with _open(client, replay) as ws:
        ws.receive_json()
        ticks = [m for m in _step(ws, BATCH_END_S) if m["type"] == "tick"]
    assert ticks[-1]["metastable_confirmed"] is batch


def test_run_without_effects_is_replayed_as_recovered() -> None:
    cells = _cells("isolation", effect="none")
    assert len(cells) == 4
    for cell in cells:
        assert run_simulation(Config(**cell["replay"]))["summary"]["metastable"] is False


def test_replay_waits_in_ready_with_its_settings(client: TestClient) -> None:
    replay = FINDINGS["tipping"]["replay"]
    with _open(client, replay) as ws:
        start = ws.receive_json()
        assert (start["type"], start["mode"], start["t"]) == ("start", "ready", 0)
        assert start["replay"] == replay
        assert (start["seed"], start["policy"]) == (replay["seed"], replay["policy"])
        assert start["toggles"]["failed_costs_quota"] is True
        assert (start["burst_fraction"], start["burst_duration_s"]) == (0.1, 2.0)
        assert start["burst_pending"] is True
        assert start["scheduled_switch"] is None


def test_replay_switches_policy_on_schedule_and_reset_restores_it(
    client: TestClient,
) -> None:
    with _open(client, RESCUE) as ws:
        start = ws.receive_json()
        assert start["policy"] == "sdk_default"
        # 60 s after a 30 s burst.
        assert start["scheduled_switch"] == {"t": 90, "policy": "retry_budget"}

        messages = _step(ws, 120)
        events = [e for m in messages if m["type"] == "tick" for e in m["events"]]
        assert {"type": "policy_switch", "t": 90, "policy": "retry_budget"} in events
        switched = next(m for m in messages if m.get("policy") == "retry_budget")
        assert (switched["type"], switched["t"]) == ("state", 91)
        assert switched["scheduled_switch"] is None

        ws.send_json({"type": "set_toggle", "name": "key_cooldown", "value": True})
        ws.send_json({"type": "reset", "seed": 2})
        again = ws.receive_json()
        while again["type"] != "start":
            again = ws.receive_json()
        assert again["seed"] == 2
        for setting in ("mode", "policy", "toggles", "burst_pending", "scheduled_switch"):
            assert again[setting] == start[setting]


def test_default_run_has_no_replay(client: TestClient) -> None:
    with client.websocket_connect("/ws/live") as ws:
        start = ws.receive_json()
        assert start["replay"] is None
        assert start["burst_pending"] is False


@pytest.mark.parametrize(
    "replay",
    [
        "not a config",
        {"seed": 1, "policy": "nope"},
        {"seed": 1, "policy_switch_at": [210, "nope"]},
    ],
)
def test_bad_replay_falls_back_to_the_default_run(
    client: TestClient, replay: Any
) -> None:
    with _open(client, replay) as ws:
        start, error = ws.receive_json(), ws.receive_json()
        assert (start["type"], start["replay"]) == ("start", None)
        assert error["type"] == "error"
        assert error["message"].startswith("Replay not loaded.")
        assert _sync(ws)["mode"] == "ready"
