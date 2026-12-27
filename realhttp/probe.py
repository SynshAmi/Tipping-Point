"""Probe a real OpenAI-compatible provider (or mock) to infer rate-limiter behavior."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from dataclasses import dataclass
import math
import os
from pathlib import Path
from statistics import median
import time
from typing import Any

import httpx2

from realhttp.run import _LocalMockServer
from tippingpoint.config import Config


def _load_dotenv(path: Path = Path(".env")) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


@dataclass
class ProbeRecord:
    phase: str
    arm: str
    rep: int
    t_s: float
    status: int
    latency_s: float
    retry_after: str
    rl_headers: dict[str, str]


class SafetyStop(RuntimeError):
    """Raised on non-rate-limit auth/billing errors or 5xx streaks."""


class RequestCapReached(RuntimeError):
    """Raised instead of sending a request over the cap."""


class LimiterProber:
    """Sends tiny chat-completion requests and logs status + rate-limit headers."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout_s: float = 15.0,
        max_requests: int | None = None,
    ) -> None:
        self.max_requests = max_requests
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self.client = httpx2.Client(
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            timeout=timeout_s,
        )
        self.records: list[ProbeRecord] = []
        self._t0 = time.monotonic()
        self._streak_5xx = 0
        self.n_sent = 0

    def close(self) -> None:
        self.client.close()

    def send_one(self, phase: str, arm: str = "", rep: int = 0) -> ProbeRecord:
        if self.max_requests is not None and self.n_sent >= self.max_requests:
            raise RequestCapReached(f"Stopping at the cap of {self.max_requests} requests")
        self.n_sent += 1
        t_req = time.monotonic() - self._t0
        resp = self.client.post(
            self.url,
            json={
                "model": self.model,
                "messages": [{"role": "user", "content": "hi"}],
                "max_tokens": 1,
            },
        )
        latency = (time.monotonic() - self._t0) - t_req
        status = resp.status_code

        if status in (401, 402, 403, 404):
            raise SafetyStop(f"Stopping on HTTP {status}: {resp.text[:200]}")
        if status == 429 and "limit: 0" in resp.text:
            raise SafetyStop(f"Stopping on 429 limit: 0: {resp.text[:200]}")
        if status == 429 and ("PerDay" in resp.text or "per day" in resp.text):
            raise SafetyStop(f"Stopping on a daily limit: {resp.text[:200]}")
        if status >= 500:
            self._streak_5xx += 1
            if self._streak_5xx >= 3:
                raise SafetyStop(f"Stopping on {self._streak_5xx} consecutive 5xx responses")
        else:
            self._streak_5xx = 0

        rl_headers = {
            k.lower(): v
            for k, v in resp.headers.items()
            if k.lower().startswith("x-ratelimit") or k.lower() == "retry-after"
        }
        rec = ProbeRecord(
            phase=phase,
            arm=arm,
            rep=rep,
            t_s=round(t_req, 4),
            status=status,
            latency_s=round(latency, 4),
            retry_after=rl_headers.get("retry-after", ""),
            rl_headers=rl_headers,
        )
        self.records.append(rec)
        return rec


def run_p1_window(
    prober: LimiterProber, rpm_limit: float, duration_s: float
) -> dict[str, Any]:
    """Send at 1.25x RPM limit for duration_s to observe when 429s start/stop."""
    rate_s = (rpm_limit / 60.0) * 1.25
    interval = 1.0 / rate_s
    start = time.monotonic()
    n_sent = 0
    first_429_at: float | None = None
    reqs_before_429 = 0

    while (time.monotonic() - start) < duration_s:
        target = start + n_sent * interval
        now = time.monotonic()
        if target > now:
            time.sleep(target - now)
        rec = prober.send_one("P1")
        n_sent += 1
        if rec.status == 429 and first_429_at is None:
            first_429_at = time.monotonic() - start
            reqs_before_429 = n_sent - 1
        elif rec.status == 200 and first_429_at is None:
            reqs_before_429 = n_sent

    return {
        "n_sent": n_sent,
        "reqs_before_429": reqs_before_429,
        "first_429_at_s": round(first_429_at, 2) if first_429_at is not None else None,
        "n_429": sum(1 for r in prober.records if r.phase == "P1" and r.status == 429),
    }


def _exhaust_limit(prober: LimiterProber, rpm_limit: float, phase: str, arm: str, rep: int) -> bool:
    """Send rapidly until a 429 (at most 1.5 * rpm_limit requests). Return whether one came."""
    max_reqs = max(10, int(rpm_limit * 1.5))
    for _ in range(max_reqs):
        rec = prober.send_one(phase, arm=arm, rep=rep)
        if rec.status == 429:
            return True
    return False


def _poll_until_200(
    prober: LimiterProber,
    poll_interval_s: float,
    max_wait_s: float,
    phase: str,
    arm: str,
    rep: int,
) -> float | None:
    start = time.monotonic()
    while (time.monotonic() - start) < max_wait_s:
        time.sleep(poll_interval_s)
        rec = prober.send_one(phase, arm=arm, rep=rep)
        if rec.status == 200:
            return round(time.monotonic() - start, 2)
    return None


def run_p2_debit(
    prober: LimiterProber,
    rpm_limit: float,
    hammer_s: float = 5.0,
    reps: int = 3,
    gap_s: float = 2.0,
    max_wait_s: float = 70.0,
    poll_interval_s: float | None = None,
) -> dict[str, Any]:
    """Compare idle vs 2x-rate hammer while throttled, repeated `reps` times."""
    rate_s = rpm_limit / 60.0
    # Idle polls must stay well below the refill rate: where rejections count,
    # polling at that rate would itself keep the limit exhausted.
    idle_poll_s = poll_interval_s or max(0.5, 3.0 / rate_s)
    hammer_poll_s = poll_interval_s or max(0.5, 1.0 / rate_s)
    hammer_interval_s = 1.0 / (2.0 * rate_s)

    # None: no request was accepted within max_wait_s, or the limit was never reached.
    idle_times: list[float | None] = []
    hammer_times: list[float | None] = []
    hammer_200_counts: list[int | None] = []

    try:
        for rep in range(1, reps + 1):
            t_idle = None
            if _exhaust_limit(prober, rpm_limit, "P2", "idle", rep):
                t_idle = _poll_until_200(prober, idle_poll_s, max_wait_s, "P2", "idle", rep)
            idle_times.append(t_idle)
            time.sleep(gap_s)

            if not _exhaust_limit(prober, rpm_limit, "P2", "hammer", rep):
                hammer_200_counts.append(None)
                hammer_times.append(None)
                time.sleep(gap_s)
                continue
            h_start = time.monotonic()
            h_200 = 0
            h_n = 0
            while (time.monotonic() - h_start) < hammer_s:
                target = h_start + h_n * hammer_interval_s
                now = time.monotonic()
                if target > now:
                    time.sleep(target - now)
                rec = prober.send_one("P2", arm="hammer", rep=rep)
                h_n += 1
                if rec.status == 200:
                    h_200 += 1
            hammer_200_counts.append(h_200)
            t_ham = _poll_until_200(prober, hammer_poll_s, max_wait_s, "P2", "hammer", rep)
            hammer_times.append(t_ham)
            time.sleep(gap_s)
    except RequestCapReached as exc:
        print(exc, "- the last pair is incomplete", flush=True)

    return {
        "idle_times_s": idle_times,
        "hammer_times_s": hammer_times,
        "hammer_200s": hammer_200_counts,
        "hammer_s": hammer_s,
    }


# Idle waits further apart than this factor say the limiter itself is erratic.
MAX_IDLE_SPREAD = 3.0


def _pair_counts(
    idle_s: float | None, hammer_s: float, hammer_200s: int | None, after_s: float | None
) -> bool | None:
    """Say whether rejections counted in one idle/hammer pair, or None if unusable."""
    if idle_s is None or hammer_200s is None:
        return None
    if hammer_200s > 0:
        return False  # quota came back while hammering
    if idle_s <= hammer_s:
        return True  # idle got access back within this time, hammering did not
    if after_s is None:
        return True
    # Free: the hammer time is part of the wait (idle_s - hammer_s is left).
    # Counted: the full wait starts again. Split the two halfway.
    return after_s >= idle_s - hammer_s / 2


def rejections_count(p2: dict[str, Any]) -> bool | None:
    """Return whether rejections use up quota, or None when the pairs don't settle it."""
    idle = [t for t in p2["idle_times_s"] if t is not None]
    if not idle or max(idle) > MAX_IDLE_SPREAD * min(idle):
        return None  # too noisy to say what hammering changed
    pairs = [
        _pair_counts(t_idle, p2["hammer_s"], n_200, after)
        for t_idle, n_200, after in zip(
            p2["idle_times_s"], p2["hammer_200s"], p2["hammer_times_s"]
        )
    ]
    usable = [counts for counts in pairs if counts is not None]
    if len(usable) < 2 or len(set(usable)) != 1:
        return None
    return usable[0]


def classify_mode(p1: dict[str, Any], p2: dict[str, Any], rpm_limit: float) -> str:
    """Name the closest limiter mode, or "inconclusive" when the evidence is weak."""
    counts = rejections_count(p2)
    idle_times = [t for t in p2["idle_times_s"] if t is not None]
    if counts is None or not idle_times:
        return "inconclusive"
    rate_s = rpm_limit / 60.0
    reqs_before = p1["reqs_before_429"]

    # A drained bucket gives one request back after about 1 / rate. A full window
    # gives nothing back until its oldest requests expire.
    if reqs_before >= rate_s * 4.0 and median(idle_times) * rate_s >= reqs_before / 2:
        window = "60s" if reqs_before >= rate_s * 25.0 else "10s"
        return f"sliding_{window}_{'debit' if counts else 'free'}"
    if not counts:
        return "bucket_free"
    after = median(t if t is not None else math.inf for t in p2["hammer_times_s"])
    if after > max(4.0, 3.0 / rate_s):
        return "bucket_debit_floor60"
    return "bucket_debit_floor0"


def _count_text(counts: bool | None) -> str:
    return "inconclusive" if counts is None else "yes" if counts else "no"


def save_records(records: list[ProbeRecord], out_csv: Path) -> None:
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    header_keys = sorted({k for r in records for k in r.rl_headers})
    fieldnames = ["phase", "arm", "rep", "t_s", "status", "latency_s", "retry_after", *header_keys]
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in records:
            row: dict[str, Any] = {
                "phase": r.phase,
                "arm": r.arm,
                "rep": r.rep,
                "t_s": r.t_s,
                "status": r.status,
                "latency_s": r.latency_s,
                "retry_after": r.retry_after,
            }
            for k in header_keys:
                row[k] = r.rl_headers.get(k, "")
            w.writerow(row)


MOCK_RPM = 60
MOCK_MODES: list[tuple[str, dict[str, Any]]] = [
    ("bucket_debit_floor60", dict(limiter="bucket", reject_cost="debit", debt_floor_s=-60.0)),
    ("bucket_debit_floor0", dict(limiter="bucket", reject_cost="debit", debt_floor_s=0.0)),
    ("bucket_free", dict(limiter="bucket", reject_cost="free", debt_floor_s=-60.0)),
    ("sliding_10s_debit", dict(limiter="sliding", window_s=10.0, reject_cost="debit")),
    ("sliding_60s_debit", dict(limiter="sliding", window_s=60.0, reject_cost="debit")),
]


def mock_config(kw: dict[str, Any]) -> Config:
    """Return the mock provider config for one limiter mode."""
    return Config(
        rpm_limit=MOCK_RPM,
        tpm_limit=10_000_000,
        latency_base_s=0.01,
        latency_per_token_s=0.0,
        reject_latency_s=0.01,
        failed_costs_quota=True,
        burst_enabled=False,
        **kw,
    )


def probe_mock_mode(
    prober: LimiterProber, name: str
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run P1 and P2, with a gap that lets the mode's window clear before each arm."""
    gap_s = 60.5 if "60s" in name else 10.5 if "10s" in name else 2.0
    p1 = run_p1_window(prober, rpm_limit=MOCK_RPM, duration_s=55.0)
    time.sleep(gap_s)
    p2 = run_p2_debit(
        prober,
        rpm_limit=MOCK_RPM,
        hammer_s=5.0,
        reps=2,
        gap_s=gap_s,
        max_wait_s=70.0,
    )
    return p1, p2


def _validate_one_mode(name: str, kw: dict[str, Any]) -> dict[str, Any]:
    with _LocalMockServer(mock_config(kw)) as srv:
        prober = LimiterProber(srv.base_url, "mock-key", "mock-model")
        try:
            p1, p2 = probe_mock_mode(prober, name)
        finally:
            prober.close()
    inferred = classify_mode(p1, p2, rpm_limit=MOCK_RPM)
    print(
        f"mock={name:22s} -> inferred={inferred:22s} | p1_reqs={p1['reqs_before_429']} | {p2}",
        flush=True,
    )
    return {"true": name, "inferred": inferred, "p1": p1, "p2": p2}


def validate_mock() -> list[dict[str, Any]]:
    """Run P1+P2 against realhttp.mock configured as each of the 5 E9 modes."""
    with ThreadPoolExecutor(max_workers=len(MOCK_MODES)) as ex:
        return list(ex.map(lambda m: _validate_one_mode(*m), MOCK_MODES))


def main() -> None:
    _load_dotenv()
    parser = argparse.ArgumentParser(description="Probe real or mock rate limiter.")
    parser.add_argument("--validate-mock", action="store_true")
    parser.add_argument("--base-url", default="https://api.groq.com/openai/v1")
    parser.add_argument("--model", default="llama-3.1-8b-instant")
    parser.add_argument("--rpm", type=float, default=30.0)
    parser.add_argument("--p1-s", type=float, default=120.0)
    parser.add_argument("--reps", type=int, default=3)
    parser.add_argument("--pairs-only", action="store_true", help="skip P1")
    parser.add_argument("--max-requests", type=int, default=None)
    parser.add_argument("--api-key-env", default="GROQ_API_KEY")
    parser.add_argument("--out", type=Path, default=Path("results/e10_probe.csv"))
    args = parser.parse_args()

    if args.validate_mock:
        validate_mock()
        return

    api_key = os.environ.get(args.api_key_env, "")
    if not api_key:
        raise SystemExit(f"Missing {args.api_key_env} in environment or .env")

    prober = LimiterProber(
        args.base_url, api_key, args.model, max_requests=args.max_requests
    )
    try:
        p1 = None
        if not args.pairs_only:
            p1 = run_p1_window(prober, rpm_limit=args.rpm, duration_s=args.p1_s)
            print("P1:", p1, flush=True)
            time.sleep(65.0)
        p2 = run_p2_debit(
            prober,
            rpm_limit=args.rpm,
            hammer_s=6.0,
            reps=args.reps,
            gap_s=65.0,
            max_wait_s=65.0,
            poll_interval_s=3.0,
        )
        print("P2:", p2, "total_reqs:", len(prober.records), flush=True)
        print("Rejections count against the limit:", _count_text(rejections_count(p2)), flush=True)
        if p1 is not None:
            inferred = classify_mode(p1, p2, rpm_limit=args.rpm)
            print("Closest limiter mode:", inferred, flush=True)
    finally:
        save_records(prober.records, args.out)
        prober.close()


if __name__ == "__main__":
    main()
