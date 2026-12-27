"""Tests for the probe's limiter classification."""

import csv
from pathlib import Path
from typing import Any

import httpx2
import pytest

from realhttp import probe
from tippingpoint.config import Config
from tippingpoint.provider import Provider

HAMMER_S = 6.0


def _recorded(path: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Rebuild the P1 and P2 results from a saved probe CSV."""
    with Path(path).open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    p1 = [r["status"] for r in rows if r["phase"] == "P1"]
    p2: dict[str, Any] = {
        "idle_times_s": [], "hammer_times_s": [], "hammer_200s": [], "hammer_s": HAMMER_S,
    }
    end = lambda r: float(r["t_s"]) + float(r["latency_s"])  # noqa: E731
    for rep in sorted({r["rep"] for r in rows if r["phase"] == "P2"}):
        for arm in ("idle", "hammer"):
            sent = [r for r in rows if (r["phase"], r["arm"], r["rep"]) == ("P2", arm, rep)]
            if not sent:  # cut off by the request cap
                continue
            if all(r["status"] == "200" for r in sent):
                p2[f"{arm}_times_s"].append(None)
                if arm == "hammer":
                    p2["hammer_200s"].append(None)
                continue
            first_429 = next(i for i, r in enumerate(sent) if r["status"] == "429")
            start, rest = end(sent[first_429]), sent[first_429 + 1 :]
            if arm == "hammer":
                # The probe's last hammer request goes out right at HAMMER_S.
                hammer = [r for r in rest if float(r["t_s"]) - start <= HAMMER_S + 0.1]
                p2["hammer_200s"].append(sum(r["status"] == "200" for r in hammer))
                start, rest = end(hammer[-1]), rest[len(hammer) :]
            ok = next(r for r in rest if r["status"] == "200")
            p2[f"{arm}_times_s"].append(end(ok) - start)
    return {"reqs_before_429": p1.index("429") if "429" in p1 else len(p1)}, p2


@pytest.mark.parametrize("rpm", [10, 30, 36])
def test_recorded_groq_data_is_bucket_free(rpm: int) -> None:
    p1, p2 = _recorded("results/e10_groq.csv")
    assert probe.rejections_count(p2) is False
    assert probe.classify_mode(p1, p2, rpm) == "bucket_free"


@pytest.mark.parametrize("name", ["e10_gemini", "e10b_gemini"])
def test_recorded_gemini_data_is_inconclusive(name: str) -> None:
    p1, p2 = _recorded(f"results/{name}.csv")
    assert probe.rejections_count(p2) is None
    assert probe.classify_mode(p1, p2, 15) == "inconclusive"


def test_pair_that_never_hit_the_limit_is_ignored() -> None:
    p2 = {
        "idle_times_s": [6.0, 6.0], "hammer_times_s": [None, 6.0],
        "hammer_200s": [None, 1], "hammer_s": 6.0,
    }
    assert probe.rejections_count(p2) is None
    p2 = {k: [*v, v[1]] if isinstance(v, list) else v for k, v in p2.items()}
    assert probe.rejections_count(p2) is False


def test_erratic_idle_times_are_inconclusive() -> None:
    p2 = {
        "idle_times_s": [3.5, 21.0], "hammer_times_s": [3.5, 3.5],
        "hammer_200s": [1, 1], "hammer_s": 6.0,
    }
    assert probe.rejections_count(p2) is None


def test_one_pair_is_not_enough() -> None:
    p2 = {"idle_times_s": [6.0], "hammer_times_s": [0.1], "hammer_200s": [0], "hammer_s": 5.0}
    assert probe.rejections_count(p2) is None


class _FakeTime:
    def __init__(self) -> None:
        self.now = 0.0

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


class _MockProber:
    """The probe's sender, with a Provider on a fake clock instead of HTTP."""

    def __init__(self, provider: Provider, clock: _FakeTime) -> None:
        self.provider, self.clock = provider, clock
        self.records: list[probe.ProbeRecord] = []

    def send_one(self, phase: str, arm: str = "", rep: int = 0) -> probe.ProbeRecord:
        t = self.clock.now
        resp = self.provider.try_acquire(t, 1)
        self.clock.sleep(resp.latency_s)
        status = 200 if resp.accepted else 429
        self.records.append(probe.ProbeRecord(phase, arm, rep, t, status, resp.latency_s, "", {}))
        return self.records[-1]


SLIDING_FREE = ("sliding_60s_free", dict(limiter="sliding", window_s=60.0, reject_cost="free"))


@pytest.mark.parametrize(("name", "kw"), [*probe.MOCK_MODES, SLIDING_FREE])
def test_mock_modes_are_identified(
    name: str, kw: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = _FakeTime()
    monkeypatch.setattr(probe, "time", clock)
    prober = _MockProber(Provider(probe.mock_config(kw)), clock)
    p1, p2 = probe.probe_mock_mode(prober, name)
    assert probe.classify_mode(p1, p2, probe.MOCK_RPM) == name


def test_request_cap_stops_before_an_extra_request() -> None:
    sent = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(200, json={})

    prober = probe.LimiterProber("http://mock.local", "k", "m", max_requests=2)
    prober.client = httpx2.Client(transport=httpx2.MockTransport(handler))
    p2 = probe.run_p2_debit(prober, rpm_limit=600, reps=5, gap_s=0.0)
    assert len(sent) == 2
    assert probe.rejections_count(p2) is None
